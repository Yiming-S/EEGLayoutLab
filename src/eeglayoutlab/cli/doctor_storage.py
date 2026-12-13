"""Read-only storage and workspace diagnostics for ``eeglayoutlab doctor``.

Inspects three storage locations without mutating files, creating directories,
taking workspace ``flock`` locks, or exposing sensitive runtime credentials:

1. User package store (``D/packages``): installed model/head archives and sizes.
2. Shared computation record trees (``<data dir>/results/<kind>`` since phase 4,
   slice 11): cached job counts and disk usage across all five computation kinds.
3. Workspace directory (``W``): workspace marker validity, live runtime process
   status (strictly redacting ``runtime.json``'s launch ``token``), saved asset
   counts (projects, robustness studies, radius sweeps, personal heads,
   electrode-name annotations, record labels), and ``.eeglayoutlab/queue.json``
   task / interrupted-recovery state (reusing ``jobs.queue._check_state`` and
   ``WorkspaceQueue._restart`` directly).

No stdlib ``json`` import: ``test_guards.py`` enforces ``eeglayoutlab.schemas.jsjson`` across ``cli/``.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
import re
import shutil
import stat
import time
from typing import Any, Callable, Optional

from ..data import cli as data_cli
from ..jobs import personal_heads
from ..jobs.queue import (
    STATUSES as QUEUE_STATUSES,
    WorkspaceQueue,
    _check_state,
    boot_id,
)
from ..schemas import jsjson
from ..server.workspace import MARKER, STATE, WORKSPACE_SCHEMA, is_workspace, read_runtime
from ..server.workspace_files import valid_project_id

__all__ = [
    'format_bytes',
    'inspect_package_store',
    'inspect_record_cache',
    'resolve_doctor_workspace',
    'inspect_workspace_readonly',
]

_HEX64 = re.compile(r'^[a-f0-9]{64}$')
_HEX64_JSON = re.compile(r'^[a-f0-9]{64}\.json$')
_TMP_SUFFIX = re.compile(r'\.[a-f0-9-]{36}\.tmp$')


def format_bytes(num_bytes: int) -> str:
    """Formats a non-negative byte count using human-readable IEC binary units."""
    size = max(0, int(num_bytes))
    if size < 1024:
        return f'{size} B'
    if size < 1024 * 1024:
        return f'{size / 1024:.1f} KiB'
    if size < 1024 * 1024 * 1024:
        return f'{size / (1024 * 1024):.1f} MiB'
    return f'{size / (1024 * 1024 * 1024):.2f} GiB'


def _is_regular_no_symlink(path: str) -> Optional[os.stat_result]:
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return None
    return info


def _is_dir_no_symlink(path: str) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return (not stat.S_ISLNK(info.st_mode)) and stat.S_ISDIR(info.st_mode)


def _tree_regular_bytes(directory: str) -> int:
    """Sums sizes of non-symlink regular files (excluding ``*.<uuid>.tmp``) under ``directory``."""
    if not _is_dir_no_symlink(directory):
        return 0
    total = 0
    stack = [directory]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISLNK(info.st_mode):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        stack.append(entry.path)
                    elif stat.S_ISREG(info.st_mode) and not _TMP_SUFFIX.search(entry.name):
                        total += int(info.st_size)
        except OSError:
            continue
    return total


def _read_json_readonly(path: str, max_bytes: int = 4 * 1024 * 1024) -> Any:
    """Reads and parses a regular non-symlink UTF-8 JSON file using ``jsjson`` without modifying anything."""
    info = _is_regular_no_symlink(path)
    if info is None or info.st_size > max_bytes:
        raise ValueError('not a readable regular file within size bound')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_CLOEXEC', 0)
    fd = os.open(path, flags)
    try:
        actual = os.fstat(fd)
        if not stat.S_ISREG(actual.st_mode) or actual.st_size > max_bytes:
            raise ValueError('file changed or exceeded size bound')
        chunks: list[bytes] = []
        read_bytes = 0
        while read_bytes <= max_bytes:
            chunk = os.read(fd, max_bytes + 1 - read_bytes)
            if not chunk:
                break
            chunks.append(chunk)
            read_bytes += len(chunk)
    finally:
        os.close(fd)
    if read_bytes > max_bytes:
        raise ValueError('file exceeded size bound')
    return jsjson.parse(jsjson.decode_body(b''.join(chunks)))


def inspect_package_store(data_dir: Optional[str] = None) -> dict[str, Any]:
    """Read-only summary of installed packages in the user package cache ``D``."""
    store_root = Path(data_dir).expanduser() if data_dir else data_cli.data_dir()
    resolved = os.path.abspath(str(store_root))
    exists = os.path.isdir(resolved)
    store = data_cli.Store(Path(resolved))
    error: Optional[str] = None
    installed = []
    if exists:
        try:
            installed = store.installed()
        except OSError as err:
            error = f'{err.filename or resolved}: {err.strerror or err}'
    packages = []
    total_bytes = 0
    for item in sorted(installed, key=lambda x: (x.manifest.name, x.manifest.version)):
        pkg_bytes = int(item.manifest.total_size)
        total_bytes += pkg_bytes
        packages.append({
            'name': item.manifest.name,
            'version': item.manifest.version,
            'stem': item.manifest.stem,
            'file_count': len(item.manifest.files),
            'total_bytes': pkg_bytes,
        })
    return {
        'path': resolved,
        'exists': exists,
        'error': error,
        'package_count': len(packages),
        'total_bytes': total_bytes,
        'packages': packages,
    }


def inspect_record_cache(root: str, legacy: bool = False) -> dict[str, Any]:
    """Read-only count and byte summary of the five record trees of the installation whose scientific root is
    ``root``: those of the data directory (``<data dir>/results/<kind>``; phase 4, slice 11), or with ``legacy`` those
    of 0.x (``results/v2/<kind>_jobs``), which the service only reads (slice 12), below the folder 0.x left them in
    (``runtime.legacy_root``: the root, or in the installed form ``P/share/eeglayoutlab/root``; slice 13). Where there
    is none every tree counts nothing."""
    from ..jobs.records import LEGACY_LAYOUT, RecordStore
    from ..jobs.runtime import legacy_root
    folder = legacy_root(root) if legacy else root
    store = RecordStore(root if folder is None else folder, LEGACY_LAYOUT if legacy else None)
    root = store.root
    kinds: dict[str, dict[str, Any]] = {}
    total_records = 0
    total_bytes = 0
    for kind, rel_dir in store.layout.directories.items():
        tree_path = os.path.join(root, rel_dir)
        kind_records = 0
        kind_bytes = 0
        if folder is not None and _is_dir_no_symlink(tree_path):
            try:
                with os.scandir(tree_path) as entries:
                    for entry in entries:
                        if not _HEX64.fullmatch(entry.name):
                            continue
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                            continue
                        cache_file = os.path.join(entry.path, 'cache.json')
                        if _is_regular_no_symlink(cache_file) is None:
                            continue
                        kind_records += 1
                        kind_bytes += _tree_regular_bytes(entry.path)
            except OSError:
                pass
        kinds[kind] = {
            'directory': rel_dir,
            'records': kind_records,
            'bytes': kind_bytes,
        }
        total_records += kind_records
        total_bytes += kind_bytes
    return {
        'total_records': total_records,
        'total_bytes': total_bytes,
        'kinds': kinds,
    }


def resolve_doctor_workspace(
    cwd: str,
    explicit: Optional[str] = None,
    home: Optional[str] = None,
    default_name: str = 'eeglayoutlab-workspace',
) -> tuple[Optional[str], str]:
    """Selects a workspace to inspect without creating one.

    Returns ``(path, source)`` where ``source`` is ``'explicit'``, ``'cwd'``,
    ``'default_home'``, or ``'none'``.
    """
    if explicit:
        return os.path.abspath(os.path.expanduser(explicit)), 'explicit'
    abs_cwd = os.path.abspath(cwd)
    if is_workspace(abs_cwd):
        return abs_cwd, 'cwd'
    base_home = home if home is not None else os.path.expanduser('~')
    candidate = os.path.abspath(os.path.join(base_home, default_name))
    if is_workspace(candidate):
        return candidate, 'default_home'
    return None, 'none'


def _count_uuid_records(folder: str, marker_filename: str) -> tuple[int, int]:
    """Counts ``<uuid4>/<marker_filename>`` records and total regular bytes under ``folder``."""
    if not _is_dir_no_symlink(folder):
        return 0, 0
    count = 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if not valid_project_id(entry.name):
                    continue
                if not _is_dir_no_symlink(entry.path):
                    continue
                if _is_regular_no_symlink(os.path.join(entry.path, marker_filename)) is not None:
                    count += 1
    except OSError:
        pass
    return count, _tree_regular_bytes(folder)


def _count_personal_heads(folder: str) -> tuple[int, int, int]:
    """Returns ``(total_heads, ready_heads, total_bytes)`` under ``W/heads``."""
    if not _is_dir_no_symlink(folder):
        return 0, 0, 0
    total_heads = 0
    ready_heads = 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if not personal_heads.is_personal(entry.name):
                    continue
                if not _is_dir_no_symlink(entry.path):
                    continue
                if _is_regular_no_symlink(os.path.join(entry.path, personal_heads.RECORD)) is None:
                    continue
                total_heads += 1
                try:
                    record = personal_heads.read_record(entry.path, entry.name)
                    if record.get('status') == 'ready':
                        ready_heads += 1
                except Exception:  # noqa: BLE001
                    pass
    except OSError:
        pass
    return total_heads, ready_heads, _tree_regular_bytes(folder)


def _count_hex_json_files(folder: str) -> tuple[int, int]:
    """Counts ``<64-hex>.json`` regular files and bytes under an annotation directory."""
    if not _is_dir_no_symlink(folder):
        return 0, 0
    count = 0
    total_bytes = 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if not _HEX64_JSON.fullmatch(entry.name):
                    continue
                info = _is_regular_no_symlink(entry.path)
                if info is not None:
                    count += 1
                    total_bytes += int(info.st_size)
    except OSError:
        pass
    return count, total_bytes


class _QueueRestartProbe:
    """In-memory stand-in allowing ``WorkspaceQueue._restart`` to evaluate recovery rules read-only."""

    def __init__(self, tasks: list[dict[str, Any]], current_boot: Optional[str]) -> None:
        self.tasks = tasks
        self.boot = current_boot
        self.blocked_pids: list[int] = []
        self.unconfirmed = False
        self._recoverable: list[str] = []
        self.now: Callable[[], float] = lambda: time.time() * 1000.0


def _inspect_queue_readonly(
    workspace_path: str,
    server_running: bool,
    *,
    boot_id_fn: Callable[[], Optional[str]] = boot_id,
) -> dict[str, Any]:
    """Read-only inspection of ``W/.eeglayoutlab/queue.json`` reusing ``queue.py``'s ``_check_state`` and ``_restart``."""
    state_dir = os.path.join(workspace_path, STATE)
    if os.path.lexists(state_dir) and not _is_dir_no_symlink(state_dir):
        return {
            'present': True,
            'valid': False,
            'task_count': 0,
            'status_counts': {status: 0 for status in QUEUE_STATUSES},
            'interrupted_count': 0,
            'unconfirmed_starting_count': 0,
            'blocked_pids': [],
            'recovery_blocked': False,
            'needs_attention': True,
            'clear_hint': None,
            'error': f'{state_dir} exists and is not a plain directory',
        }
    queue_path = os.path.join(state_dir, 'queue.json')
    if not os.path.lexists(queue_path):
        return {
            'present': False,
            'valid': True,
            'task_count': 0,
            'status_counts': {status: 0 for status in QUEUE_STATUSES},
            'interrupted_count': 0,
            'unconfirmed_starting_count': 0,
            'blocked_pids': [],
            'recovery_blocked': False,
            'needs_attention': False,
            'clear_hint': None,
            'error': None,
        }
    try:
        parsed = _read_json_readonly(queue_path, max_bytes=16 * 1024 * 1024)
    except Exception as err:  # noqa: BLE001
        return {
            'present': True,
            'valid': False,
            'task_count': 0,
            'status_counts': {status: 0 for status in QUEUE_STATUSES},
            'interrupted_count': 0,
            'unconfirmed_starting_count': 0,
            'blocked_pids': [],
            'recovery_blocked': False,
            'needs_attention': True,
            'clear_hint': None,
            'error': f'queue.json cannot be read: {err}',
        }
    try:
        _, checked_tasks, booted = _check_state(parsed)
    except ValueError as err:
        return {
            'present': True,
            'valid': False,
            'task_count': 0,
            'status_counts': {status: 0 for status in QUEUE_STATUSES},
            'interrupted_count': 0,
            'unconfirmed_starting_count': 0,
            'blocked_pids': [],
            'recovery_blocked': False,
            'needs_attention': True,
            'clear_hint': None,
            'error': f'queue.json is invalid ({err})',
        }

    counts = {status: 0 for status in QUEUE_STATUSES}
    active_without_server = 0
    for item in checked_tasks:
        status = item['status']
        counts[status] += 1
        if not server_running and status in ('running', 'cancelling'):
            active_without_server += 1

    blocked_pids: list[int] = []
    unconfirmed_starting = 0
    recovery_blocked = False
    if not server_running:
        probe = _QueueRestartProbe(copy.deepcopy(checked_tasks), boot_id_fn())
        WorkspaceQueue._restart(probe, booted, False)  # type: ignore[arg-type]
        blocked_pids = list(probe.blocked_pids)
        recovery_blocked = bool(blocked_pids) or probe.unconfirmed
        if probe.unconfirmed:
            unconfirmed_starting = sum(
                1 for t in probe.tasks if t.get('starting') and t.get('worker_pid') is None
            )

    needs_attention = (not server_running) and (recovery_blocked or active_without_server > 0)
    if recovery_blocked:
        pid_note = (
            f' (live worker PIDs: {", ".join(str(p) for p in blocked_pids)})'
            if blocked_pids
            else ''
        )
        clear_hint: Optional[str] = (
            f'First confirm that no worker from an earlier run is still computing{pid_note}, '
            f'then run: eeglayoutlab serve "{workspace_path}" --clear-interrupted'
        )
    else:
        clear_hint = None

    return {
        'present': True,
        'valid': True,
        'task_count': len(checked_tasks),
        'status_counts': counts,
        'interrupted_count': active_without_server,
        'unconfirmed_starting_count': unconfirmed_starting,
        'blocked_pids': blocked_pids,
        'recovery_blocked': recovery_blocked,
        'needs_attention': needs_attention,
        'clear_hint': clear_hint,
        'error': None,
    }


def _disk_free_bytes(path: str) -> Optional[int]:
    probe = path
    while not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            return None
        probe = parent
    try:
        return int(shutil.disk_usage(probe).free)
    except OSError:
        return None


def inspect_workspace_readonly(
    workspace_path: str,
    *,
    source: str = 'explicit',
    boot_id_fn: Callable[[], Optional[str]] = boot_id,
) -> dict[str, Any]:
    """Inspects workspace ``workspace_path`` strictly read-only.

    Follows symlinks on the top-level ``workspace_path`` itself (matching
    ``Workspace.open``), while refusing symlinks inside ``.eeglayoutlab/``.
    Never opens ``.eeglayoutlab/lock``, never creates or mutates files, and
    redacts ``runtime.json`` so the launch ``token`` never enters reports.
    """
    resolved = os.path.abspath(workspace_path)
    free_bytes = _disk_free_bytes(resolved)
    if not os.path.lexists(resolved):
        return {
            'path': resolved,
            'source': source,
            'exists': False,
            'valid': False,
            'error': 'workspace directory does not exist',
            'disk_free_bytes': free_bytes,
        }
    if not os.path.isdir(resolved):
        return {
            'path': resolved,
            'source': source,
            'exists': True,
            'valid': False,
            'error': f'{resolved} is not a directory',
            'disk_free_bytes': free_bytes,
        }

    marker_path = os.path.join(resolved, MARKER)
    try:
        marker = _read_json_readonly(marker_path, max_bytes=65536)
    except Exception as err:  # noqa: BLE001
        return {
            'path': resolved,
            'source': source,
            'exists': True,
            'valid': False,
            'error': f'{MARKER} is missing or unreadable ({err})',
            'disk_free_bytes': free_bytes,
        }
    if not (
        isinstance(marker, dict)
        and marker.get('schema') == WORKSPACE_SCHEMA
        and isinstance(marker.get('id'), str)
        and isinstance(marker.get('created_at'), str)
    ):
        return {
            'path': resolved,
            'source': source,
            'exists': True,
            'valid': False,
            'error': f'{MARKER} is not a valid {WORKSPACE_SCHEMA} marker',
            'disk_free_bytes': free_bytes,
        }

    # Strict token redaction: extract only non-sensitive process metadata and drop the runtime dict immediately.
    raw_runtime = read_runtime(resolved)
    if raw_runtime is not None:
        runtime_info = {
            'running': True,
            'pid': int(raw_runtime['pid']),
            'port': int(raw_runtime['port']),
            'started_at': raw_runtime['started_at'] if isinstance(raw_runtime.get('started_at'), str) else None,
        }
    else:
        runtime_info = {
            'running': False,
            'pid': None,
            'port': None,
            'started_at': None,
        }
    del raw_runtime

    projects_count, projects_bytes = _count_uuid_records(os.path.join(resolved, 'projects'), 'project.json')
    studies_count, studies_bytes = _count_uuid_records(os.path.join(resolved, 'studies'), 'study.json')
    sweeps_count, sweeps_bytes = _count_uuid_records(os.path.join(resolved, 'sweeps'), 'sweep.json')
    heads_total, heads_ready, heads_bytes = _count_personal_heads(os.path.join(resolved, 'heads'))
    ann_count, ann_bytes = _count_hex_json_files(os.path.join(resolved, 'annotations', 'electrode-names'))
    labels_count, labels_bytes = _count_hex_json_files(os.path.join(resolved, 'annotations', 'record-labels'))

    assets_bytes = projects_bytes + studies_bytes + sweeps_bytes + heads_bytes + ann_bytes + labels_bytes
    queue_info = _inspect_queue_readonly(
        resolved,
        server_running=bool(runtime_info['running']),
        boot_id_fn=boot_id_fn,
    )

    return {
        'path': resolved,
        'source': source,
        'exists': True,
        'valid': queue_info['valid'],
        'error': queue_info['error'],
        'workspace_id': marker['id'],
        'created_at': marker['created_at'],
        'disk_free_bytes': free_bytes,
        'runtime': runtime_info,
        'assets': {
            'total_bytes': assets_bytes,
            'projects': {'count': projects_count, 'bytes': projects_bytes},
            'studies': {'count': studies_count, 'bytes': studies_bytes},
            'sweeps': {'count': sweeps_count, 'bytes': sweeps_bytes},
            'personal_heads': {'count': heads_total, 'ready_count': heads_ready, 'bytes': heads_bytes},
            'electrode_annotations': {'count': ann_count, 'bytes': ann_bytes},
            'record_labels': {'count': labels_count, 'bytes': labels_bytes},
        },
        'queue': queue_info,
    }
