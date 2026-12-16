"""The personal heads of a workspace: store, build and HTTP answers (plan 0005 slice 14; Python only, the Node host
has none). ``routes.personal_heads`` routes ``/api/personal-heads`` to ``PersonalHeadService.handle``; the record,
the upload check and the requirements are ``jobs.personal_heads``.

Store. One folder per head, ``W/heads/<id>/`` (P, mode 0700; at most 20 head folders, unreadable ones included),
with its record ``head.json`` (0600, at most 256 KiB, written with ``WorkspaceFiles`` and ``records.atomic_bytes``,
``revision`` incremented per write), the uploaded scans ``inputs/t1.nii[.gz]`` and ``inputs/t2.nii[.gz]`` (0600),
charm's folder ``charm/``, the package and table under ``results/v2/heads/<id>/`` and the logs of the build steps
``logs/<step>.log`` (appended per attempt). Every path the record holds is relative to P. The label and the original
file names live only in ``head.json``; nothing of P is copied into the scientific root R.

Upload. ``PUT .../scans/t1|t2`` takes a raw body (``application/octet-stream``, ``Content-Length`` required, at most
1 GiB) into ``inputs/.upload-<uuid4>.tmp``, checks it with ``jobs.personal_heads.inspect_scan`` in a worker thread
and renames it to the role's file (the other extension is removed first). Scans change only in a draft.

Build. One build per workspace and one per Mac (``fcntl.flock`` on ``user_data_dir()/head-build.lock``, held until
the build ends; the file names the running step's process, so an orphan of a crashed service refuses a build too).
The two builders are workers of the scientific root (``eeglayoutlab.workers.build_head_package`` and
``build_scalp_node_table``; phase 4 plan, slice 7), started as the other workers are (``jobs.launch``): as modules,
with ``R/src`` first on the import path and the working directory off it. Their import closures are recorded and
enter no key: a head package and a table are identified by their content.
The steps run in their own sessions with cwd P: the builder's preview (``check``: charm's qform/sform rule on each
scan; ``--charm-forceqform`` for rounding differences up to 1e-3, a refusal back to draft otherwise), the builder
with ``--execute`` (charm, then the package), the scalp-node table (``--method source-reciprocity``: one solve per
source, 3 jobs, blocks of 16) and the verification in a thread (``design_heads.heads`` and
``head_measurements.head_listing`` on P). Progress comes from charm's log markers (polled every 2 s), the builder's
emits and the table shards' ``sources`` emits (``nodes`` for a node-load build); the record is written at each step
change and at most every 2 s otherwise. A failure keeps every file (``failed``, resumable); cancel sends ``SIGTERM``
to the step's process group and ``SIGKILL`` 20 s later; a shutdown does the same and records ``interrupted``
(``cancelled`` when a cancel came first). At start, temporaries and ``.deleted-*`` folders are removed and a head left
``running`` or ``cancelling`` becomes ``failed`` (``interrupted``) or ``cancelled``, after its process group is killed
when it is still alive on this boot and names P. Builds never restart by themselves; a ready head never changes.

Memory (batch 2). A radius search's process stays warm for up to 2 minutes after the search (``jobs.radius``), about
1 to 2 GiB that the available memory then leaves out. A build retires such idle processes, and waits for their exit,
before it counts the memory (``release_memory``); a listing does so when the memory row is its only failing row and
their memory (``held_memory``) could make it pass, and counts again. Otherwise a listing leaves them for the next
search. While a build runs, a search keeps no warm process (``RadiusJobs.memory_wanted``, set by the host).

HTTP (``{error, code}`` with the application's codes; a query is 400, another method 405):
``GET /api/personal-heads`` (requirements, the active head and every head, newest first), ``POST`` (``{label}``),
``GET|PATCH|DELETE /<id>``, ``PUT /<id>/scans/t1|t2``, ``DELETE /<id>/scans/t2`` and ``POST /<id>/build|cancel|resume``
with a body that is exactly ``{}``. The view of a head is its record without ``revision`` and ``build.process``.
"""
from __future__ import annotations

import asyncio
import errno
import fcntl
import hashlib
import logging
import os
import re
import secrets
import shutil
import signal as signals
import stat
import subprocess
import sys
import time
import traceback
import urllib.parse
import uuid
from typing import Any, AsyncIterator, Awaitable, Callable, Mapping, Optional

from ..jobs import launch, nodepath, records
from ..jobs import personal_heads as ph
from ..jobs.queue import boot_id as kernel_boot_id, group_alive, iso
from ..schemas import jsjson
from .app import ERROR_CODES, NOT_JSON, NOT_JSON_MEDIA, TOO_LARGE
from .workspace import user_data_dir
from .workspace_files import ProjectError, WorkspaceFiles

__all__ = [
    'PersonalHeadService', 'PersonalHeadError', 'PREFIX', 'MAX_HEADS', 'BODY_LIMIT', 'LOCK_FILE', 'WEIGHTS',
    'CHARM_MARKERS', 'PACKAGE_EMITS', 'STAGE_NAMES', 'charm_marker', 'default_commands', 'step_environment',
    'group_commands',
]

_log = logging.getLogger('eeglayoutlab.server')

PREFIX = '/api/personal-heads'
MAX_HEADS = 20
BODY_LIMIT = 4096
POLL_SECONDS = 2.0
WRITE_SECONDS = 2.0
GRACE_SECONDS = 20.0
LOCK_FILE = 'head-build.lock'
DETAIL_LIMIT = 2048
TAIL_LINES = 40
TAIL_BYTES = 8192
FORCEQFORM_LIMIT = 1e-3
TABLE_JOBS = 3
TABLE_BLOCK_SIZE = 16
TABLE_METHOD = 'source-reciprocity'
DATASET = 'personal MRI'
# The two builders by the name of their command: the workers' files, relative to the scientific root.
SCRIPTS = {'builder': launch.worker('build_head_package'), 'table': launch.worker('build_scalp_node_table')}
# What every step's process gets beside the service's environment.
STEP_ENV = {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1'}
_LINE_LIMIT = 1 << 20
_BUFFER = 4 << 20
_CHARM_READ = 4 << 20

# The share of the whole build each stage takes (charm and the package measured on the IXI heads and the personal
# rebuild of IXI002; the table built by reciprocity, a few minutes instead of 15 to 18 with node loads).
WEIGHTS = {'check': 0.01, 'charm': 0.82, 'package': 0.07, 'table': 0.09, 'verify': 0.01}
# charm's log markers: (text, fraction of the charm stage, step).
CHARM_MARKERS = (
    ('Starting affine registration', 0.01, 'registration'),
    ('Starting segmentation', 0.05, 'segmentation'),
    ('Writing out MNI warps', 0.35, 'segmentation'),
    ('Starting surface creation', 0.42, 'surfaces'),
    ('Starting mesh', 0.58, 'mesh'),
    ('Time to mesh', 0.66, 'mesh_postprocess'),
    ('Time to post-process mesh', 0.97, 'mesh_postprocess'),
    ('charm run finished', 1.0, 'mesh_postprocess'),
)
# The builder's emits: fraction of the package stage.
PACKAGE_EMITS = {'inputs': 0.0, 'scalp': 0.1, 'admissibility_start': 0.15, 'admissibility': 0.45,
                 'sources_start': 0.5, 'source_qa_start': 0.6, 'source_qa': 0.8, 'mapping_start': 0.85,
                 'published': 1.0}
# The interface's stage labels (message F7 names the stage with them).
STAGE_NAMES = {'check': '检查影像', 'charm': 'charm 分割与网格', 'package': '头模包', 'table': '头皮节点表',
               'verify': '核对'}
CHARM_PHASES = {'registration': '配准与分割', 'segmentation': '配准与分割', 'surfaces': '皮层表面', 'mesh': '网格',
                'mesh_postprocess': '网格'}
_STEP_OF_STAGE = {'check': 'check', 'charm': 'package', 'package': 'package', 'table': 'table', 'verify': 'verify'}
# The table shards' progress emits and the steps they name ('sources' already names the package stage's emits).
_TABLE_STEPS = {'sources': 'source_solves', 'nodes': 'nodes'}
_WORKER = re.compile(r'\[worker [0-9]+\] ')
_CHARM_EXIT = re.compile(r'charm failed with exit code (-?[0-9]+)')
_TEMPORARY = re.compile(re.escape(ph.RECORD) + r'\.[a-f0-9-]{36}\.tmp')
_LENGTH = re.compile('[0-9]{1,19}')

# Messages (webapp/lib/i18n/catalog.json translates them; ``{n}`` is filled in where the catalog has ``{{n}}``).
S1 = '另一个个人头模正在构建；请等待它完成或取消后再开始'
S2 = '本机另一个工作区正在构建个人头模；同一时间只能构建一个'
S3 = '个人头模不存在'
S4 = '个人头模记录未通过完整性检查'
S5 = '工作区最多保存20个个人头模；请先删除不需要的头模'
S6 = '只有草稿状态的个人头模可以开始构建'
S7 = '只有失败或已取消的构建可以继续'
S8 = '构建开始后不能更换影像；请删除该头模后重新创建'
S9 = '正在构建的个人头模不能删除；请先取消'
S10 = '请先上传 T1 影像'
S11 = '名称须为1至80个字符'
S12 = '不支持的个人头模操作'
S13 = '只有正在构建的个人头模可以取消'
S14 = '该头模正在上传影像；请等待上传完成'
U1 = '影像须以 application/octet-stream 上传'
U2 = '上传须带 Content-Length'
U3 = '影像文件不能超过 1 GiB'
U13 = '上传未完成'
C1 = '{0} 的 qform_code 为 0，charm 不接受；请在影像软件中修正头文件后重新上传'
C2 = '{0} 的 qform 与 sform 相差 {1}，超过舍入误差；请在影像软件中使两者一致后重新上传'
C3 = '无法读取影像 {0}'
F1 = 'charm 在{0}阶段失败（退出码 {1}）；文件已保留，可以继续构建或查看日志'
F2 = '皮层源点插值质量检查未通过（有源点距灰质超过 3 mm），该扫描的分割可能有误，不能发布为头模'
F3 = '映射到该头模的标准64导参考布局未通过布局筛选，不能发布为头模'
F4 = '头皮节点表构建失败；文件已保留，可以继续构建或查看日志'
F5 = '构建完成，但头模或其头皮节点表未通过完整性核对'
F6 = '服务重启时构建被中断；文件已保留，可以继续构建'
F7 = '构建在{0}阶段失败；文件已保留，可以继续构建或查看日志'
F11 = '构建进程被系统终止（信号 {0}），可能是内存不足；请关闭其他程序后继续构建'
# Shared with the other services (already in the catalog).
STOPPING = '计算服务正在重启'
INTERNAL = '服务器内部错误，已记录；请稍后重试'


class PersonalHeadError(Exception):
    """A refusal: ``message`` with ``status``."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


class _Failure(Exception):
    """A failed step: ``error`` is the record's ``error``; ``draft`` sends the head back to draft (the check)."""

    def __init__(self, error: dict, draft: bool = False):
        super().__init__(error['message'])
        self.error = error
        self.draft = draft


class _Stopped(Exception):
    """The build was cancelled, or the service stops."""


def _error(stage: str, code: str, message: str, detail: Optional[str] = None, log: Optional[str] = None) -> dict:
    return {'stage': stage, 'code': code, 'message': message, 'detail': detail, 'log': log}


def _error_bytes(status: int, message: str) -> bytes:
    return jsjson.stringify({'error': message, 'code': ERROR_CODES.get(status, 'request_failed')}).encode('utf-8')


def default_commands(root: str, python: str) -> dict[str, list[str]]:
    """The argv prefixes of the builder and the table builder under the native interpreter: each worker as its
    module, ``python -u -m eeglayoutlab.workers.<name>`` (``jobs.launch``). The module is the root's with the
    environment ``step_environment`` gives."""
    return {name: [python, '-u', *launch.target(nodepath.resolve(root), script)] for name, script in SCRIPTS.items()}


def step_environment(root: str, name: str, env: Mapping[str, str], given: bool = False) -> dict[str, str]:
    """The environment of a step that runs the command ``name`` (``builder`` or ``table``): ``env`` with ``STEP_ENV``
    and, for the root's own worker, what its start as a module needs (``launch.environment``: ``R/src`` first on
    ``PYTHONPATH``, the working directory, which is the head's folder P, off the import path). A command that was
    ``given`` in place of the worker (the ``commands`` option) is not a module of the root: it is started as it is
    written, with nothing added for the root."""
    out = {**env, **STEP_ENV}
    return out if given else launch.environment(root, SCRIPTS[name], out)


def charm_marker(line: str) -> Optional[tuple[float, str]]:
    """``(fraction, step)`` of a charm log line that carries a marker, else ``None``."""
    for text, fraction, step in CHARM_MARKERS:
        if text in line:
            return fraction, step
    return None


def group_commands(pgid: int) -> list[str]:
    """The command lines of the members of process group ``pgid`` (``ps``); empty when ``ps`` fails."""
    try:
        output = subprocess.run(['ps', '-A', '-ww', '-o', 'pid=,pgid=,command='], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=10).stdout.decode('utf-8', 'replace')
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in output.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) == pgid:
            found.append(parts[2] if len(parts) == 3 else '')
    return found


def _group_exists(pid: Optional[int]) -> bool:
    """Whether process group ``pid`` still has a member (a zombie leader included)."""
    if not pid:
        return False
    try:
        os.killpg(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _signal_group(pid: int, number: int) -> None:
    try:
        os.killpg(pid, number)
    except OSError:
        pass


def _clone(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _clone(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone(item) for item in value]
    return value


def _view(record: dict) -> dict:
    """The record as the API shows it: without ``revision`` and ``build.process``."""
    view = {key: _clone(value) for key, value in record.items() if key != 'revision'}
    if isinstance(view.get('build'), dict):
        view['build'] = {key: value for key, value in view['build'].items() if key != 'process'}
    return view


def _count(value: Any) -> Optional[int]:
    """A non-negative integer of parsed JSON (``jsjson`` numbers), else ``None``."""
    if not jsjson.is_integer(value):
        return None
    number = jsjson.to_number(value)
    return int(number) if number >= 0 else None


def _dig(value: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _write_fd(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def _read_json_file(path: str) -> Any:
    with open(path, 'rb') as handle:
        return jsjson.parse(jsjson.decode_body(handle.read()))


def _disk_bytes(folder: str) -> int:
    total = 0
    for directory, _directories, files in os.walk(folder):
        for name in files:
            try:
                info = os.lstat(os.path.join(directory, name))
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def _file_name(value: Optional[str]) -> Optional[str]:
    """The original file name from ``X-EEG-File-Name`` (``encodeURIComponent``), at most 255 characters."""
    if not value:
        return None
    try:
        name = urllib.parse.unquote(value, errors='strict')
    except UnicodeDecodeError:
        return None
    name = re.split(r'[/\\]', name)[-1].strip()
    if not name or any(ord(c) < 32 or ord(c) == 0x7f for c in name):
        return None
    return name[:255]


def _label(raw: Any) -> str:
    if not isinstance(raw, dict) or not set(raw) <= {'label'}:
        raise PersonalHeadError(S12, 400)
    label = raw.get('label')
    label = label.strip() if isinstance(label, str) else None
    if not ph.valid_label(label):
        raise PersonalHeadError(S11, 400)
    return label


class _Build:
    """The running build of one head: its record (the one written), process and progress state."""

    def __init__(self, id: str, folder: str, record: dict, lock_fd: int):
        self.id = id
        self.folder = folder
        self.record = record
        self.lock_fd = lock_fd
        self.task: Optional[asyncio.Task] = None
        self.process: Optional[asyncio.subprocess.Process] = None
        self.terminating: Optional[asyncio.Task] = None
        self.cancelled = False
        self.interrupted = False
        self.dirty = False
        self.last_write = 0.0
        self.stage_started = 0.0
        self.scans: Optional[list] = None
        self.published = False
        self.charm_offset = 0
        self.charm_partial = b''
        self.charm_step: Optional[str] = None
        self.table_total: Optional[int] = None
        self.shards: dict[Any, tuple[int, int]] = {}

    @property
    def build(self) -> dict:
        return self.record['build']


class PersonalHeadService:
    """The personal heads of the workspace ``workspace`` over the scientific root ``root`` and the native
    interpreter ``python``. Built on a running event loop; its restart recovery starts at once.

    Options for tests: ``probes`` (``jobs.personal_heads.Probes``) or ``requirements`` (any object with
    ``rows(cache_only)``); ``commands`` replaces the argv prefixes ``builder`` and ``table``, and a prefix it gives
    is started without the root's ``src`` on its import path (``step_environment``); ``lock_path`` the Mac
    lock; ``clock`` (milliseconds); ``ids`` (a head id); ``limits`` (``heads``, ``record_bytes``, ``upload_bytes``,
    ``decompressed_bytes``); ``poll_seconds``, ``write_seconds`` and ``grace_seconds``; ``boot_id`` and
    ``group_commands`` (the orphan probes). ``release_memory`` (a coroutine function) and ``held_memory`` (bytes) are
    the radius search's idle warm processes (the host passes ``RadiusJobs.retire_serve`` and ``idle_serve_bytes``);
    without them nothing is retired."""

    def __init__(self, root: str, python: str, workspace: str, *, cache_only: bool = False,
                 probes: Optional[ph.Probes] = None, requirements: Any = None,
                 commands: Optional[Mapping[str, list]] = None, lock_path: Optional[str] = None,
                 clock: Optional[Callable[[], float]] = None, ids: Optional[Callable[[], str]] = None,
                 limits: Optional[Mapping[str, int]] = None, poll_seconds: float = POLL_SECONDS,
                 write_seconds: float = WRITE_SECONDS, grace_seconds: float = GRACE_SECONDS,
                 boot_id: Optional[Callable[[], Optional[str]]] = None,
                 group_commands: Optional[Callable[[int], list]] = None,
                 release_memory: Optional[Callable[[], Awaitable[None]]] = None,
                 held_memory: Optional[Callable[[], int]] = None):
        self.root = root
        self.python = python
        self.workspace = nodepath.resolve(workspace)
        self.cache_only = cache_only
        self.io = WorkspaceFiles(nodepath.join(self.workspace, ph.HEADS))
        self.requirements = requirements if requirements is not None else ph.Requirements(
            root, python, self.workspace, probes)
        given = {k: list(v) for k, v in (commands or {}).items()}
        self.commands = {**default_commands(root, python), **given}
        # The commands that are not the root's workers: their steps get no module environment.
        self.given_commands = frozenset(given)
        self.lock_path = lock_path or os.path.join(user_data_dir(), LOCK_FILE)
        self.clock = clock or (lambda: time.time() * 1000)
        self.new_id = ids or (lambda: 'personal-' + secrets.token_hex(6))
        limits = dict(limits or {})
        self.max_heads = int(limits.get('heads', MAX_HEADS))
        self.max_record_bytes = int(limits.get('record_bytes', ph.MAX_RECORD_BYTES))
        self.upload_limit = int(limits.get('upload_bytes', ph.UPLOAD_LIMIT))
        self.decompressed_limit = int(limits.get('decompressed_bytes', ph.DECOMPRESSED_LIMIT))
        self.poll_seconds = poll_seconds
        self.write_seconds = write_seconds
        self.grace_seconds = grace_seconds
        self.boot_id = boot_id or kernel_boot_id
        self.group_commands = group_commands or globals()['group_commands']
        self.release_memory = release_memory
        self.held_memory = held_memory
        self.active: Optional[_Build] = None
        # Builds that have ended (lock released) whose last record write is still pending: served from memory.
        self._finishing: dict[str, _Build] = {}
        self.uploading: set[str] = set()
        self.closed = False
        self._lock = asyncio.Lock()
        self._background: set[asyncio.Future] = set()
        loop = asyncio.get_running_loop()
        self.initialization = loop.create_task(self.recover())
        self.initialization.add_done_callback(_retrieve)

    # --- State -------------------------------------------------------------------------------------------------------

    @property
    def directory(self) -> str:
        """``W/heads``, spelled through the real path of W once W exists."""
        return self.io.directory

    def _now(self) -> str:
        return iso(self.clock())

    def _background_thread(self, function: Callable, *args: Any) -> None:
        task = asyncio.ensure_future(asyncio.to_thread(function, *args))
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        task.add_done_callback(_retrieve)

    # --- Files (worker threads) ----------------------------------------------------------------------------------------

    def _resolve_sync(self) -> bool:
        """Whether ``W/heads`` exists; W's real path is taken first (nothing is created)."""
        try:
            real = records.realpath(self.workspace)
        except OSError as error:
            if records.error_code(error) == 'ENOENT':
                return False
            raise
        if self.io._initialized is None:
            self.io.directory = nodepath.join(real, ph.HEADS)
        try:
            self.io.safe_directory(self.io.directory)
            return True
        except OSError as error:
            if records.error_code(error) == 'ENOENT':
                return False
            raise

    def _ids_sync(self) -> list[str]:
        if not self._resolve_sync():
            return []
        return [name for name, is_directory in records.scandir(self.directory)
                if is_directory and ph.is_personal(name)]

    def _folder_sync(self, id: str) -> str:
        """The head's folder (a plain directory inside a plain ``W/heads``): 404 when missing, 409 when unsafe."""
        try:
            if not self._resolve_sync():
                raise PersonalHeadError(S3, 404)
            folder = nodepath.join(self.directory, id)
            self.io.safe_directory(folder)
        except ProjectError:
            raise PersonalHeadError(S4, 409) from None
        except OSError as error:
            if records.error_code(error) == 'ENOENT':
                raise PersonalHeadError(S3, 404) from None
            raise
        return folder

    def _load_sync(self, id: str) -> tuple[str, dict]:
        folder = self._folder_sync(id)
        try:
            return folder, ph.read_record(folder, id, self.max_record_bytes)
        except (ph.Damaged, OSError, ValueError):
            raise PersonalHeadError(S4, 409) from None

    def _write_sync(self, id: str, data: bytes) -> None:
        folder = self._folder_sync(id)
        path = nodepath.join(folder, ph.RECORD)
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise PersonalHeadError(S4, 409)
        except FileNotFoundError:
            pass
        records.atomic_bytes(path, data)

    def _create_sync(self, id: str, data: bytes) -> None:
        self.io.ready()
        if len(self._ids_sync()) >= self.max_heads:
            raise PersonalHeadError(S5, 409)
        folder = nodepath.join(self.directory, id)
        os.mkdir(folder, 0o700)
        try:
            self._write_sync(id, data)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def _subfolder_sync(self, folder: str, name: str) -> str:
        path = nodepath.join(folder, name)
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            pass
        info = os.lstat(path)
        if not stat.S_ISDIR(info.st_mode):
            raise PersonalHeadError(S4, 409)
        return path

    def _list_sync(self, memory: dict[str, dict]) -> list[dict]:
        heads = []
        for id in self._ids_sync():
            if id in memory:
                heads.append(memory[id])
                continue
            try:
                heads.append(_view(self._load_sync(id)[1]))
            except PersonalHeadError:
                heads.append({'id': id, 'status': 'unreadable'})
        heads.sort(key=lambda head: (head.get('created_at') or '', head['id']), reverse=True)
        return heads

    def _log_tail_sync(self, folder: str, record: dict) -> Optional[str]:
        error, build = record.get('error'), record.get('build')
        name = error.get('log') if isinstance(error, dict) else None
        if name is None and record['status'] in ph.RUNNING and isinstance(build, dict) and build.get('stage'):
            name = f'logs/{_STEP_OF_STAGE[build["stage"]]}.log'
        if not name:
            return None
        path = nodepath.join(folder, name)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0))
        except OSError:
            return None
        try:
            size = os.fstat(fd).st_size
            start = max(0, size - TAIL_BYTES)
            data = os.pread(fd, TAIL_BYTES, start)
        finally:
            os.close(fd)
        lines = data.decode('utf-8', 'replace').splitlines()
        if start > 0 and lines:
            lines = lines[1:]  # the first line was cut
        return '\n'.join(lines[-TAIL_LINES:])

    # --- The Mac lock ---------------------------------------------------------------------------------------------------

    def _orphan(self, head_dir: Any, pid: Any, boot: Any) -> bool:
        """Whether ``pid``'s process group, started on this boot, is alive and names ``head_dir``."""
        current = self.boot_id()
        pid = _count(pid)
        if current is None or boot != current or not isinstance(head_dir, str) or not head_dir or not pid:
            return False
        if not group_alive(pid):
            return False
        return any(head_dir in command for command in self.group_commands(pid))

    def _acquire_sync(self) -> int:
        os.makedirs(os.path.dirname(self.lock_path), 0o700, exist_ok=True)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            os.close(fd)
            if error.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
                raise PersonalHeadError(S2, 409) from None
            raise
        try:
            try:
                note = jsjson.parse(jsjson.decode_body(os.pread(fd, 4096, 0)))
            except ValueError:
                note = None
            if isinstance(note, dict) and self._orphan(note.get('head_dir'), note.get('pid'), note.get('boot_id')):
                raise PersonalHeadError(S2, 409)
            os.ftruncate(fd, 0)
        except BaseException:
            self._release_sync(fd)
            raise
        return fd

    def _note_sync(self, fd: int, pid: int, folder: str) -> None:
        data = jsjson.stringify({'pid': pid, 'boot_id': self.boot_id(), 'head_dir': folder,
                                 'started_at': self._now()}).encode('utf-8')
        os.ftruncate(fd, 0)
        os.pwrite(fd, data, 0)

    @staticmethod
    def _release_sync(fd: Optional[int]) -> None:
        if fd is None:
            return
        try:
            os.ftruncate(fd, 0)
        except OSError:
            pass
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    # --- Lifecycle ----------------------------------------------------------------------------------------------------

    def _recover_scan_sync(self) -> tuple[list[str], list[tuple[str, dict]]]:
        """Temporaries removed; the ``.deleted-*`` folders to remove and the heads a stopped service left building."""
        if not self._resolve_sync():
            return [], []
        deleted = [nodepath.join(self.directory, name) for name, is_directory in records.scandir(self.directory)
                   if is_directory and name.startswith('.deleted-')]
        found = []
        for id in self._ids_sync():
            folder = nodepath.join(self.directory, id)
            try:
                for name, is_directory in records.scandir(folder):
                    if not is_directory and _TEMPORARY.fullmatch(name):
                        os.unlink(nodepath.join(folder, name))
                inputs = nodepath.join(folder, 'inputs')
                if os.path.isdir(inputs) and not os.path.islink(inputs):
                    for name, is_directory in records.scandir(inputs):
                        if not is_directory and name.startswith('.upload-'):
                            os.unlink(nodepath.join(inputs, name))
                _, record = self._load_sync(id)
            except (PersonalHeadError, OSError):
                continue
            if record['status'] in ph.RUNNING:
                found.append((folder, record))
        return deleted, found

    async def recover(self) -> None:
        deleted, found = await asyncio.to_thread(self._recover_scan_sync)
        for path in deleted:
            self._background_thread(shutil.rmtree, path, True)
        for folder, record in found:
            build = record['build']
            process = build.get('process')
            if process is not None and await asyncio.to_thread(self._orphan, folder, process['pid'],
                                                              process['boot_id']):
                await self._terminate(_count(process['pid']))
            if record['status'] == 'cancelling':
                record['status'], record['error'] = 'cancelled', None
            else:
                record['status'] = 'failed'
                record['error'] = _error(build.get('stage') or 'check', 'interrupted', F6)
            build['process'] = None
            record['finished_at'] = self._now()
            try:
                await self._save(record)
            except Exception:  # noqa: BLE001 - the head stays as it was; the next start tries again
                self._report(folder, logging.WARNING, 'personal head %s could not be recovered', record['id'])

    async def ready(self) -> None:
        await asyncio.shield(self.initialization)

    def stop(self) -> None:
        """No new request; a running build's process group gets ``SIGTERM`` and the build ends ``interrupted``
        (``cancelled`` when a cancel was asked for first, as a restart makes a ``cancelling`` head)."""
        self.closed = True
        build = self.active
        if build is not None:
            build.interrupted = True
            self._signal(build)

    async def aclose(self) -> None:
        """``stop()``, then the build's end (its group killed after the grace period) and the last writes."""
        self.stop()
        try:
            await self.ready()
        except Exception:  # noqa: BLE001 - logged by _retrieve
            pass
        build = self.active
        if build is not None and build.task is not None:
            await asyncio.wait([build.task])
        await self.io.flush()
        self.io.close()

    # --- Writes --------------------------------------------------------------------------------------------------------

    async def _save(self, record: dict) -> None:
        record['revision'] += 1
        record['updated_at'] = self._now()
        data = jsjson.stringify(record).encode('utf-8')
        if len(data) > self.max_record_bytes:
            raise PersonalHeadError(INTERNAL, 500)
        id = record['id']
        await self.io.serialize(lambda: asyncio.to_thread(self._write_sync, id, data))

    async def _touch(self, build: _Build, force: bool = False) -> None:
        """The running build's record written now (``force``), or when 2 s have passed since the last write."""
        if not force and time.monotonic() - build.last_write < self.write_seconds:
            build.dirty = True
            return
        build.dirty = False
        build.last_write = time.monotonic()
        try:
            await self._save(build.record)
        except Exception:  # noqa: BLE001 - written again at the next change
            build.dirty = True
            self._report(build.folder, logging.WARNING, 'personal head %s could not be written', build.id)

    # --- Reads ---------------------------------------------------------------------------------------------------------

    async def _record(self, id: str) -> tuple[str, dict]:
        """The head's folder and record: the running build's in memory, else the one on disk."""
        build = self.active
        if build is not None and build.id == id:
            return build.folder, build.record
        build = self._finishing.get(id)
        if build is not None:
            return build.folder, build.record
        return await asyncio.to_thread(self._load_sync, id)

    async def _rows(self, cache_only: bool, build: bool = False) -> list[dict]:
        """``requirements.rows(cache_only)`` without the idle warm search processes where they decide it: a build
        retires them first; a listing whose only failing row is the memory, which their memory could make pass,
        retires them and counts again (the row's value is rounded down to 0.1 GiB)."""
        if build and self.release_memory is not None:
            await self.release_memory()
        rows = await asyncio.to_thread(self.requirements.rows, cache_only)
        if build or self.release_memory is None or self.held_memory is None:
            return rows
        failing = [row for row in rows if not row.get('ok')]
        if len(failing) != 1 or failing[0].get('id') != 'memory' or not isinstance(failing[0].get('value'), float):
            return rows
        held = self.held_memory()
        if held <= 0 or (failing[0]['value'] + 0.1) * ph.GIB + held < ph.MEMORY_REQUIRED_GIB * ph.GIB:
            return rows
        await self.release_memory()
        return await asyncio.to_thread(self.requirements.rows, cache_only)

    async def list(self) -> dict:
        rows = await self._rows(self.cache_only)
        build = self.active
        memory = {item.id: _view(item.record) for item in (*self._finishing.values(), build) if item is not None}
        heads = await asyncio.to_thread(self._list_sync, memory)
        return {'schema': ph.LIST_SCHEMA, 'requirements': rows, 'active': build.id if build is not None else None,
                'heads': heads}

    async def get(self, id: str) -> dict:
        folder, record = await self._record(id)
        view = _view(record)
        tail = await asyncio.to_thread(self._log_tail_sync, folder, view)
        return {'head': view, 'log_tail': tail}

    # --- Changes -------------------------------------------------------------------------------------------------------

    async def create(self, raw: Any) -> dict:
        label = _label(raw)
        async with self._lock:
            for _ in range(16):
                id = self.new_id()
                if not ph.is_personal(id):
                    raise ValueError(f'not a personal head id: {id!r}')
                now = self._now()
                record = {'schema': ph.SCHEMA, 'id': id, 'label': label, 'status': 'draft', 'created_at': now,
                          'updated_at': now, 'finished_at': None, 'revision': 1, 'scans': {'t1': None, 't2': None},
                          'build': None, 'error': None, 'package': None, 'measurements': None, 'disk_bytes': None}
                data = jsjson.stringify(record).encode('utf-8')
                try:
                    await self.io.serialize(lambda: asyncio.to_thread(self._create_sync, id, data))
                except FileExistsError:
                    continue
                return {'head': _view(record)}
            raise PersonalHeadError(INTERNAL, 500)

    async def patch(self, id: str, raw: Any) -> dict:
        label = _label(raw)
        async with self._lock:
            # The record ``_record`` serves: a build that has ended but whose last write is pending is renamed in
            # memory, since the disk still says ``running`` then (a write of that copy would undo the build's end).
            _, record = await self._record(id)
            record['label'] = label
            await self._save(record)
            return {'head': _view(record)}

    async def _draft(self, id: str) -> tuple[str, dict]:
        """A draft head that no upload is changing (the lock is held)."""
        folder, record = await self._record(id)
        if record['status'] != 'draft':
            raise PersonalHeadError(S8, 409)
        if id in self.uploading:
            raise PersonalHeadError(S14, 409)
        return folder, record

    def _open_upload_sync(self, folder: str) -> tuple[str, int]:
        inputs = self._subfolder_sync(folder, 'inputs')
        path = nodepath.join(inputs, f'.upload-{uuid.uuid4()}.tmp')
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0)
        return path, os.open(path, flags, 0o600)

    @staticmethod
    def _append_sync(fd: int, data: bytes, digest: Any) -> None:
        digest.update(data)
        _write_fd(fd, data)

    def _store_scan_sync(self, folder: str, role: str, temporary: str, file: str) -> None:
        inputs = self._subfolder_sync(folder, 'inputs')
        for name in ph.SCAN_FILES[role]:
            if name != file:
                try:
                    os.unlink(nodepath.join(inputs, name))
                except FileNotFoundError:
                    pass
        os.replace(temporary, nodepath.join(inputs, file))

    async def upload(self, id: str, role: str, content_type: Optional[str], headers: Mapping[str, str],
                     body: AsyncIterator[bytes]) -> dict:
        async with self._lock:
            folder, _ = await self._draft(id)
            media_type = (content_type or '').split(';', 1)[0].strip().lower()
            if media_type != 'application/octet-stream':
                raise PersonalHeadError(U1, 415)
            declared = headers.get('content-length')
            if declared is None or not _LENGTH.fullmatch(declared.strip()):
                raise PersonalHeadError(U2, 400)
            length = int(declared.strip())
            if length > self.upload_limit:
                raise PersonalHeadError(U3, 413)
            self.uploading.add(id)
        temporary: Optional[str] = None
        fd: Optional[int] = None
        try:
            name = _file_name(headers.get('x-eeg-file-name'))
            temporary, fd = await asyncio.to_thread(self._open_upload_sync, folder)
            digest = hashlib.sha256()
            count, buffer = 0, bytearray()
            try:
                async for chunk in body:
                    count += len(chunk)
                    if count > length:
                        raise PersonalHeadError(U13, 400)
                    buffer += chunk
                    if len(buffer) >= _BUFFER:
                        data = bytes(buffer)
                        buffer.clear()
                        await asyncio.to_thread(self._append_sync, fd, data, digest)
            except PersonalHeadError:
                raise
            except Exception:  # noqa: BLE001 - a disconnected client or a broken stream
                raise PersonalHeadError(U13, 400) from None
            if buffer:
                await asyncio.to_thread(self._append_sync, fd, bytes(buffer), digest)
            if count != length:
                raise PersonalHeadError(U13, 400)
            await asyncio.to_thread(os.fsync, fd)
            os.close(fd)
            fd = None
            try:
                scan = await asyncio.to_thread(ph.inspect_scan, temporary, self.decompressed_limit)
            except ph.ScanError as error:
                raise PersonalHeadError(error.message, 400) from None
            file = f'{role}.nii.gz' if scan['gzip'] else f'{role}.nii'
            async with self._lock:
                folder, record = await self._record(id)
                if record['status'] != 'draft':
                    raise PersonalHeadError(S8, 409)
                await asyncio.to_thread(self._store_scan_sync, folder, role, temporary, file)
                temporary = None
                record['scans'][role] = {'file': file, 'name': name, 'bytes': count, 'sha256': digest.hexdigest(),
                                         'format': scan['format'], 'gzip': scan['gzip'], 'shape': scan['shape'],
                                         'voxel_mm': scan['voxel_mm'], 'datatype': scan['datatype']}
                record['error'] = None
                await self._save(record)
                return {'head': _view(record)}
        finally:
            if fd is not None:
                os.close(fd)
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
            self.uploading.discard(id)

    def _remove_t2_sync(self, folder: str) -> None:
        for name in ph.SCAN_FILES['t2']:
            try:
                os.unlink(nodepath.join(folder, 'inputs', name))
            except FileNotFoundError:
                pass

    async def remove_t2(self, id: str) -> dict:
        async with self._lock:
            folder, record = await self._draft(id)
            await asyncio.to_thread(self._remove_t2_sync, folder)
            record['scans']['t2'] = None
            record['error'] = None
            await self._save(record)
            return {'head': _view(record)}

    async def delete(self, id: str) -> dict:
        async with self._lock:
            build = self.active
            if build is not None and build.id == id:
                raise PersonalHeadError(S9, 409)
            if id in self.uploading:
                raise PersonalHeadError(S14, 409)
            if id in self._finishing:
                await self.io.flush()  # the build's last write
            folder = await asyncio.to_thread(self._folder_sync, id)
            try:
                _, record = await asyncio.to_thread(self._load_sync, id)
            except PersonalHeadError:
                record = None  # an unreadable head can be deleted
            if record is not None and record['status'] in ph.RUNNING:
                raise PersonalHeadError(S9, 409)
            target = nodepath.join(self.directory, f'.deleted-{id}-{uuid.uuid4()}')
            await asyncio.to_thread(os.rename, folder, target)
            self._background_thread(shutil.rmtree, target, True)
            return {'deleted': id}

    # --- Build, resume, cancel ------------------------------------------------------------------------------------------

    async def _start(self, id: str, resume: bool) -> dict:
        if self.cache_only:
            raise PersonalHeadError(ph.R7, 503)
        async with self._lock:
            folder, record = await self._record(id)
            if resume:
                if record['status'] not in ('failed', 'cancelled'):
                    raise PersonalHeadError(S7, 409)
            else:
                if record['status'] != 'draft':
                    raise PersonalHeadError(S6, 409)
                if record['scans']['t1'] is None:
                    raise PersonalHeadError(S10, 409)
                if id in self.uploading:
                    raise PersonalHeadError(S14, 409)
            if self.active is not None:
                raise PersonalHeadError(S1, 409)
            fd = await asyncio.to_thread(self._acquire_sync)
            try:
                rows = await self._rows(False, build=True)
                refusal = ph.first_refusal(rows)
                if refusal is not None:
                    raise PersonalHeadError(refusal['message'], 409)
                build = self._begin(id, folder, record, fd, resume)
                try:
                    await self._save(record)
                except BaseException:
                    self.active = None
                    raise
            except BaseException:
                self._release_sync(fd)
                raise
            build.last_write = time.monotonic()
            build.task = asyncio.get_running_loop().create_task(self._run(build))
            build.task.add_done_callback(_retrieve)
            return {'head': _view(record)}

    def _begin(self, id: str, folder: str, record: dict, fd: int, resume: bool) -> _Build:
        previous = record['build'] if resume else None
        now = self._now()
        check = previous.get('check') if previous else None
        forceqform = previous.get('forceqform') if previous else None
        skip = check is not None and forceqform is not None and self._same_scans(check, record['scans'])
        stages = {'check': previous['stages']['check']} if skip and 'check' in previous['stages'] else {}
        record['build'] = {
            'attempt': int(previous['attempt']) + 1 if previous else 1, 'stage': 'charm' if skip else 'check',
            'step': None, 'step_detail': None, 'stage_progress': 0, 'progress': WEIGHTS['check'] if skip else 0,
            'started_at': now, 'stage_started_at': now, 'forceqform': forceqform if skip else None,
            'check': check if skip else None, 'stages': stages, 'process': None}
        record.update(status='running', error=None, finished_at=None, package=None, measurements=None,
                      disk_bytes=None)
        build = _Build(id, folder, record, fd)
        build.stage_started = self.clock()
        self.active = build
        return build

    @staticmethod
    def _same_scans(check: Any, scans: dict) -> bool:
        return (isinstance(check, dict)
                and check.get('t1_sha256') == _dig(scans, 't1', 'sha256')
                and check.get('t2_sha256') == _dig(scans, 't2', 'sha256'))

    async def build(self, id: str) -> dict:
        return await self._start(id, False)

    async def resume(self, id: str) -> dict:
        return await self._start(id, True)

    async def cancel(self, id: str) -> dict:
        async with self._lock:
            build = self.active
            if build is not None and build.id == id:
                if build.record['status'] == 'running':
                    build.cancelled = True
                    build.record['status'] = 'cancelling'
                    await self._touch(build, force=True)
                    self._signal(build)
                return {'head': _view(build.record)}
            # A build that has just ended is read from memory while its final record is written (``_record``): read
            # from the disk then, the rename could land between its lstat and its open, a 409 S4 for a head whose
            # record is whole (plan 0007, slice 4; 0006's known limit).
            await self._record(id)
            raise PersonalHeadError(S13, 409)

    # --- Processes ----------------------------------------------------------------------------------------------------

    def _signal(self, build: _Build) -> None:
        """Termination of the running step's process group, once."""
        process = build.process
        if process is None or process.returncode is not None or build.terminating is not None:
            return
        build.terminating = asyncio.ensure_future(self._terminate(process.pid))
        build.terminating.add_done_callback(_retrieve)

    async def _terminate(self, pid: int) -> None:
        """``SIGTERM`` to the group, ``SIGKILL`` once ``grace_seconds`` have passed with a member alive; returns
        when the group is gone (or 5 s after the ``SIGKILL``)."""
        _signal_group(pid, signals.SIGTERM)
        deadline = time.monotonic() + self.grace_seconds
        while _group_exists(pid) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        if _group_exists(pid):
            _signal_group(pid, signals.SIGKILL)
            deadline = time.monotonic() + 5.0
            while _group_exists(pid) and time.monotonic() < deadline:
                await asyncio.sleep(0.05)

    def _check_stop(self, build: _Build) -> None:
        if build.cancelled or build.interrupted:
            raise _Stopped()

    def _open_log_sync(self, folder: str, step: str) -> int:
        logs = self._subfolder_sync(folder, 'logs')
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0)
        return os.open(nodepath.join(logs, f'{step}.log'), flags, 0o600)

    async def _process(self, build: _Build, step: str, command: str, arguments: list[str],
                       on_event: Callable[[_Build, dict], Awaitable[None]],
                       on_tick: Optional[Callable[[_Build, bool], Awaitable[None]]] = None) -> tuple[int, Optional[str]]:
        """Runs one step's process, the command ``command`` (``builder`` or ``table``) with ``arguments``, in its own
        session with cwd P and the environment of ``step_environment``; returns its exit status (negative: the
        signal) and the last line it wrote to stderr. stdout and stderr are appended to ``logs/<step>.log``."""
        self._check_stop(build)
        log = await asyncio.to_thread(self._open_log_sync, build.folder, step)
        try:
            _write_fd(log, f'--- attempt {build.build["attempt"]}: {step} at {self._now()}\n'.encode('utf-8'))
            argv = self.commands[command] + arguments
            env = step_environment(self.root, command, os.environ, command in self.given_commands)
            # umask 077: charm's folder, the package and the table (face-identifying) are 0700/0600 like the scans.
            process = await asyncio.create_subprocess_exec(
                *argv, cwd=build.folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, start_new_session=True, umask=0o077)
            build.process, build.terminating = process, None
            pid = process.pid
            state: dict[str, Optional[str]] = {'stderr': None}
            pumps = [asyncio.ensure_future(self._pump(build, process.stdout, log, on_event, state, True)),
                     asyncio.ensure_future(self._pump(build, process.stderr, log, on_event, state, False))]
            ticker = asyncio.ensure_future(self._tick(build, on_tick))
            try:
                build.build['process'] = {'pid': pid, 'boot_id': self.boot_id(), 'step': step,
                                          'started_at': self._now()}
                try:
                    await asyncio.to_thread(self._note_sync, build.lock_fd, pid, build.folder)
                except OSError:
                    self._report(build.folder, logging.WARNING, 'the head build lock could not name its process')
                await self._touch(build, force=True)
                if build.cancelled or build.interrupted:
                    self._signal(build)
                # The leader's exit, not process.wait(): on Python 3.11 that also waits for the pipes, which a
                # surviving member of the group may hold.
                while process.returncode is None:
                    await asyncio.sleep(0.05)
                code = process.returncode
                if build.terminating is not None:
                    await build.terminating
                _, pending = await asyncio.wait(pumps, timeout=2.0)
                if pending or _group_exists(pid):
                    await self._terminate(pid)
                    await asyncio.wait(pumps, timeout=2.0)
                try:
                    await asyncio.wait_for(process.wait(), 2.0)
                except asyncio.TimeoutError:
                    # A process that left the group still holds an output: the pipes are closed here.
                    transport = getattr(process, '_transport', None)
                    if transport is not None:
                        transport.close()
            finally:
                ticker.cancel()
                for task in pumps:
                    task.cancel()
                await asyncio.gather(ticker, *pumps, return_exceptions=True)
                build.process = None
                build.build['process'] = None
            return code, state['stderr']
        finally:
            os.close(log)

    async def _pump(self, build: _Build, stream: Any, log: int, on_event: Callable, state: dict,
                    stdout: bool) -> None:
        pending = b''
        while True:
            chunk = await stream.read(65536)
            if not chunk:
                break
            try:
                _write_fd(log, chunk)
            except OSError:
                pass
            pending += chunk
            if b'\n' in pending:
                *lines, pending = pending.split(b'\n')
                for line in lines:
                    await self._line(build, line, on_event, state, stdout)
            if len(pending) > _LINE_LIMIT:
                pending = b''
        if pending:
            await self._line(build, pending, on_event, state, stdout)

    async def _line(self, build: _Build, line: bytes, on_event: Callable, state: dict, stdout: bool) -> None:
        text = line.decode('utf-8', 'replace').strip()
        if not text:
            return
        if not stdout:
            state['stderr'] = text
            return
        prefix = _WORKER.match(text)
        if prefix is not None:
            text = text[prefix.end():]
        try:
            event = jsjson.parse(text)
        except ValueError:
            return
        if isinstance(event, dict):
            try:
                await on_event(build, event)
            except Exception:  # noqa: BLE001 - progress only
                self._report(build.folder, logging.WARNING, 'personal head %s: an emit could not be read', build.id)

    async def _tick(self, build: _Build, on_tick: Optional[Callable]) -> None:
        while True:
            await asyncio.sleep(self.poll_seconds)
            try:
                if on_tick is not None:
                    await on_tick(build, False)
                if build.dirty:
                    await self._touch(build)
            except Exception:  # noqa: BLE001 - progress only
                self._report(build.folder, logging.WARNING, 'personal head %s: progress not updated', build.id)

    # --- Progress ------------------------------------------------------------------------------------------------------

    def _enter(self, build: _Build, stage: str) -> None:
        record = build.build
        record.update(stage=stage, stage_progress=0, step=None, step_detail=None, stage_started_at=self._now())
        build.stage_started = self.clock()
        self._progress(build)

    def _finish_stage(self, build: _Build, stage: str) -> None:
        record = build.build
        record['stage_progress'] = 1
        self._progress(build)
        record['stages'][stage] = {'seconds': round(max(0.0, self.clock() - build.stage_started) / 1000, 3),
                                   'finished_at': self._now()}

    def _progress(self, build: _Build) -> None:
        record = build.build
        index = ph.STAGES.index(record['stage'])
        value = sum(WEIGHTS[stage] for stage in ph.STAGES[:index]) + WEIGHTS[record['stage']] * record['stage_progress']
        value = min(1.0, round(value, 6))
        if value > record['progress']:
            record['progress'] = value

    async def _advance(self, build: _Build, fraction: float, step: Optional[str],
                       detail: Optional[dict] = None) -> None:
        """The current stage at ``fraction`` (never lower) and ``step``; a new step is written at once."""
        record = build.build
        changed = step != record['step']
        record['stage_progress'] = max(record['stage_progress'], min(1.0, max(0.0, fraction)))
        record['step'] = step
        record['step_detail'] = detail
        self._progress(build)
        await self._touch(build, force=changed)

    def _sanitize(self, build: _Build, text: Optional[str]) -> Optional[str]:
        """``text`` without the absolute paths of P, W and R, at most 2 KiB."""
        if text is None:
            return None
        bases = {build.folder, self.workspace, nodepath.resolve(self.root)}
        try:
            bases.add(os.path.realpath(self.root))
            bases.add(os.path.realpath(self.workspace))
        except OSError:
            pass
        for base in sorted(bases, key=len, reverse=True):
            text = text.replace(base + '/', '').replace(base, '.')
        encoded = text.encode('utf-8')
        if len(encoded) > DETAIL_LIMIT:
            text = encoded[:DETAIL_LIMIT].decode('utf-8', 'ignore')
        return text

    # --- The steps ------------------------------------------------------------------------------------------------------

    def _builder_args(self, build: _Build) -> list[str]:
        scans = build.record['scans']
        args = ['--repository-root', self.root, '--package-root', build.folder, '--head-id', build.id,
                '--t1', nodepath.join(build.folder, 'inputs', scans['t1']['file'])]
        if scans['t2'] is not None:
            args += ['--t2', nodepath.join(build.folder, 'inputs', scans['t2']['file'])]
        return args + ['--dataset', DATASET, '--subject', build.id]

    async def _run(self, build: _Build) -> None:
        """The steps, then the end state: ``ready``, ``failed``, ``cancelled``, or ``draft`` after a refused check.
        The end state, the lock's release and the end of ``active`` happen together (no request sees one without the
        others); the record is written after them."""
        record = build.record
        try:
            try:
                try:
                    summary, measurements, disk = await self._steps(build)
                except (_Stopped, _Failure):
                    raise
                except Exception as error:  # noqa: BLE001 - recorded as a failure of the current stage
                    if build.cancelled or build.interrupted:
                        raise _Stopped() from None
                    self._report(build.folder, logging.ERROR, 'personal head %s: the build failed', build.id)
                    stage = build.build['stage']
                    raise _Failure(_error(stage, 'internal', F7.format(STAGE_NAMES[stage]),
                                          self._sanitize(build, str(error) or type(error).__name__)),
                                   draft=stage == 'check') from None
                self._finish_stage(build, 'verify')
                build.build['progress'] = 1
                record.update(status='ready', finished_at=self._now(), package=summary, measurements=measurements,
                              disk_bytes=disk)
            except _Failure as failure:
                if build.cancelled or build.interrupted:
                    raise _Stopped() from None
                record['error'] = failure.error
                if failure.draft:
                    record['status'], record['build'], record['finished_at'] = 'draft', None, None
                else:
                    build.build['process'] = None
                    record['status'], record['finished_at'] = 'failed', self._now()
        except _Stopped:
            build.build['process'] = None
            record['finished_at'] = self._now()
            if build.interrupted and not build.cancelled:
                record['status'] = 'failed'
                record['error'] = _error(build.build['stage'], 'interrupted', F6)
            else:
                record['status'], record['error'] = 'cancelled', None
        finally:
            self._release_sync(build.lock_fd)
            build.lock_fd = None
            if self.active is build:
                self.active = None
            self._finishing[build.id] = build
        try:
            await self._save(record)
        except Exception:  # noqa: BLE001 - the next start makes the head interrupted
            self._report(build.folder, logging.WARNING, 'personal head %s: the end of the build could not be written',
                         build.id)
        finally:
            if self._finishing.get(build.id) is build:
                del self._finishing[build.id]

    async def _steps(self, build: _Build) -> tuple[dict, dict, int]:
        if build.build['stage'] == 'check':
            await self._check(build)
        await self._package(build)
        await self._table(build)
        return await self._verify(build)

    # check

    async def _check_event(self, build: _Build, event: dict) -> None:
        if event.get('stage') == 'scans' and isinstance(event.get('scans'), list):
            build.scans = event['scans']

    async def _check(self, build: _Build) -> None:
        self._enter(build, 'check')
        await self._touch(build, force=True)
        build.scans = None
        code, detail = await self._process(build, 'check', 'builder', self._builder_args(build), self._check_event)
        self._check_stop(build)
        log = 'logs/check.log'
        if code < 0:
            raise _Failure(_error('check', 'killed', F11.format(-code), self._sanitize(build, detail), log), True)
        if code != 0 or build.scans is None:
            raise _Failure(_error('check', 'check', F7.format(STAGE_NAMES['check']), self._sanitize(build, detail),
                                  log), True)
        rows = {row.get('role'): row for row in build.scans if isinstance(row, dict)}
        forceqform = False
        for role in ('t1', 't2'):
            if build.record['scans'][role] is None:
                continue
            row, name = rows.get(role), role.upper()
            if row is None or 'error' in row:
                raise _Failure(_error('check', 'unreadable', C3.format(name),
                                      self._sanitize(build, _dig(row, 'error')), log), True)
            difference = row.get('qform_sform_max_abs_difference')
            if row.get('qform_code') == 0:
                raise _Failure(_error('check', 'qform_code', C1.format(name), None, log), True)
            if row.get('allclose') is True:
                continue
            if isinstance(difference, (int, float)) and not isinstance(difference, bool) \
                    and difference <= FORCEQFORM_LIMIT:
                forceqform = True
                continue
            shown = f'{difference:.3g}' if isinstance(difference, (int, float)) else 'NaN'
            raise _Failure(_error('check', 'qform_sform', C2.format(name, shown), None, log), True)
        scans = build.record['scans']
        build.build['check'] = {
            't1_sha256': _dig(scans, 't1', 'sha256'), 't2_sha256': _dig(scans, 't2', 'sha256'),
            'scans': [{key: self._sanitize(build, value) if isinstance(value, str) else value
                       for key, value in row.items()} for row in build.scans if isinstance(row, dict)]}
        build.build['forceqform'] = forceqform
        self._finish_stage(build, 'check')

    # charm and package

    def _charm_read_sync(self, build: _Build) -> bytes:
        path = nodepath.join(build.folder, 'charm', 'charm.log')
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0))
        except OSError:
            return b''
        try:
            size = os.fstat(fd).st_size
            if size < build.charm_offset:
                build.charm_offset, build.charm_partial = 0, b''
            data = os.pread(fd, min(_CHARM_READ, size - build.charm_offset), build.charm_offset)
        finally:
            os.close(fd)
        build.charm_offset += len(data)
        return data

    async def _charm_tick(self, build: _Build, final: bool) -> None:
        while True:
            data = await asyncio.to_thread(self._charm_read_sync, build)
            text = build.charm_partial + data
            lines = text.split(b'\n')
            build.charm_partial = b'' if final else lines.pop()
            marker = None
            for line in lines:
                found = charm_marker(line.decode('utf-8', 'replace'))
                if found is not None:
                    marker = found
                    build.charm_step = found[1]
            if marker is not None and build.build['stage'] == 'charm':
                await self._advance(build, marker[0], marker[1])
            if len(data) < _CHARM_READ:
                return

    async def _package_event(self, build: _Build, event: dict) -> None:
        stage = event.get('stage')
        record = build.build
        if stage == 'charm_start' and event.get('action') == 'run':
            build.charm_offset, build.charm_partial = 0, b''  # the builder starts charm.log afresh
        elif stage == 'charm_adopted' and record['stage'] == 'charm':
            await self._advance(build, 1.0, record['step'])
        elif stage == 'inputs':
            if record['stage'] == 'charm':
                self._finish_stage(build, 'charm')
                self._enter(build, 'package')
            await self._advance(build, PACKAGE_EMITS['inputs'], 'inputs')
        elif stage in PACKAGE_EMITS and record['stage'] == 'package':
            if stage == 'published':
                build.published = True
            await self._advance(build, PACKAGE_EMITS[stage], stage)

    def _package_failure(self, build: _Build, code: int, detail: Optional[str]) -> _Failure:
        stage = build.build['stage']
        log = 'logs/package.log'
        detail = self._sanitize(build, detail)
        text = detail or ''
        if code < 0:
            return _Failure(_error(stage, 'killed', F11.format(-code), detail, log))
        if 'Rosetta 2' in text:
            return _Failure(_error(stage, 'rosetta', ph.R2, detail, log))
        exit_code = _CHARM_EXIT.search(text)
        if exit_code is not None:
            phase = CHARM_PHASES.get(build.charm_step or '', CHARM_PHASES['registration'])
            return _Failure(_error('charm', 'charm', F1.format(phase, exit_code.group(1)), detail, log))
        if 'Native source interpolation QA failed' in text:
            return _Failure(_error('package', 'source_qa', F2, detail, log))
        if text.startswith('Not published:'):
            return _Failure(_error('package', 'reference_screen', F3, detail, log))
        return _Failure(_error(stage, 'package', F7.format(STAGE_NAMES[stage]), detail, log))

    async def _package(self, build: _Build) -> None:
        self._enter(build, 'charm')
        await self._touch(build, force=True)
        build.published, build.charm_step, build.charm_partial = False, None, b''
        path = nodepath.join(build.folder, 'charm', 'charm.log')
        try:
            build.charm_offset = os.lstat(path).st_size
        except OSError:
            build.charm_offset = 0
        arguments = self._builder_args(build) + ['--execute']
        if build.build['forceqform']:
            arguments.append('--charm-forceqform')
        code, detail = await self._process(build, 'package', 'builder', arguments, self._package_event,
                                           self._charm_tick)
        await self._charm_tick(build, True)
        self._check_stop(build)
        if code != 0:
            raise self._package_failure(build, code, detail)
        if not build.published or build.build['stage'] != 'package':
            raise _Failure(_error(build.build['stage'], 'package', F7.format(STAGE_NAMES[build.build['stage']]),
                                  self._sanitize(build, detail), 'logs/package.log'))
        self._finish_stage(build, 'package')

    # table

    def _table_ready_sync(self, build: _Build) -> bool:
        """``table/.staging-*`` removed; whether a published table of this head is already listed."""
        from ..jobs import design_heads
        from ..jobs.integrity import InputIntegrity

        head = nodepath.join(build.folder, 'results', 'v2', 'heads', build.id)
        table = nodepath.join(head, 'table')
        if os.path.isdir(table) and not os.path.islink(table):
            for name, is_directory in records.scandir(table):
                if name.startswith('.staging-'):
                    path = nodepath.join(table, name)
                    if is_directory:
                        shutil.rmtree(path, ignore_errors=True)
                    else:
                        os.unlink(path)
        if not os.path.isfile(nodepath.join(head, 'table.json')):
            return False
        try:
            listed = design_heads.heads(build.folder, InputIntegrity(build.folder))
        except Exception:  # noqa: BLE001 - the table is built again
            return False
        return [row['head_id'] for row in listed] == [build.id]

    async def _table_event(self, build: _Build, event: dict) -> None:
        """The shards' solves: per source (``sources``, step ``source_solves``) or per table node (``nodes``)."""
        stage = event.get('stage')
        if stage == 'start' and 'shard' not in event:
            total = _count(event.get('sources' if event.get('method') == TABLE_METHOD else 'vertices'))
            if total:
                build.table_total = total
        elif stage in _TABLE_STEPS and 'shard' in event:
            completed, total, shard = (_count(event.get(key)) for key in ('completed', 'total', 'shard'))
            if completed is None or total is None or shard is None:
                return
            build.shards[shard] = (completed, total)
            done = sum(value[0] for value in build.shards.values())
            whole = build.table_total or sum(value[1] for value in build.shards.values())
            if whole > 0:
                await self._advance(build, done / whole, _TABLE_STEPS[stage], {'completed': done, 'total': whole})

    async def _table(self, build: _Build) -> None:
        self._enter(build, 'table')
        await self._touch(build, force=True)
        if await asyncio.to_thread(self._table_ready_sync, build):
            self._finish_stage(build, 'table')
            return
        build.table_total, build.shards = None, {}
        arguments = ['--repository-root', build.folder, '--head', build.id, '--jobs', str(TABLE_JOBS),
                     '--block-size', str(TABLE_BLOCK_SIZE), '--method', TABLE_METHOD, '--execute']
        code, detail = await self._process(build, 'table', 'table', arguments, self._table_event)
        self._check_stop(build)
        detail = self._sanitize(build, detail)
        if code < 0:
            raise _Failure(_error('table', 'killed', F11.format(-code), detail, 'logs/table.log'))
        if code != 0:
            raise _Failure(_error('table', 'table', F4, detail, 'logs/table.log'))
        self._finish_stage(build, 'table')

    # verify

    def _verify_sync(self, folder: str, id: str) -> tuple[dict, dict, int]:
        from ..jobs import design_heads, head_measurements
        from ..jobs.integrity import InputIntegrity

        inputs = InputIntegrity(folder)
        listed = [row['head_id'] for row in design_heads.heads(folder, inputs)]
        if listed != [id]:
            raise ValueError(f'the head folder lists the packages {listed} instead of this head alone')
        rows = head_measurements.head_listing(folder, inputs)
        measurements = rows[0]['measurements'] if rows else None
        if measurements is None:
            raise ValueError('the head measurements cannot be computed from mapping.npz')
        head = nodepath.join(folder, 'results', 'v2', 'heads', id)
        with open(nodepath.join(head, 'package.json'), 'rb') as handle:
            data = handle.read()
        package = jsjson.parse(jsjson.decode_body(data))
        table = _read_json_file(nodepath.join(head, 'table.json'))
        manifest_path = _dig(table, 'manifest_path')
        manifest = _read_json_file(nodepath.join(folder, manifest_path)) if isinstance(manifest_path, str) else None
        shape = _dig(manifest, 'rows', 'shape')
        summary = {
            'package_sha256': hashlib.sha256(data).hexdigest(),
            'table_id': _dig(table, 'table_id'),
            'table_manifest_sha256': _dig(table, 'manifest_sha256'),
            'gauge_node_one_based': _dig(package, 'gauge_node_one_based'),
            'eligible_vertices': _dig(package, 'admission', 'eligible_vertices'),
            'vertices': _dig(package, 'admission', 'vertices'),
            'table_rows': shape[0] if isinstance(shape, list) and shape else None,
            'source_qa_fallback_max_mm': _dig(package, 'source_qa', 'fallback_distance_mm', 'maximum'),
            'reference_projection_max_mm': _dig(package, 'mapping', 'reference_projection_mm', 'maximum'),
            'reference_minimum_spacing_mm': _dig(package, 'mapping', 'reference_minimum_spacing_mm'),
            'same_subject_as_ernie': _dig(package, 'mapping', 'same_subject_as_ernie'),
            'charm_forceqform': bool(_dig(package, 'inputs', 'charm_forceqform')),
            'simnibs': _dig(package, 'simnibs'),
        }
        return summary, {key: measurements[key] for key in ph.MEASUREMENT_KEYS}, _disk_bytes(folder)

    def _report(self, folder: Optional[str], level: int, message: str, *args: Any) -> None:
        """Logs the current exception without its text (``_log_withheld``) and appends its whole traceback to
        ``logs/service.log`` in the head's folder, the one log that may name the head's files."""
        error = sys.exc_info()[1]
        _log_withheld(level, message, *args, error=error)
        if folder is None or error is None:
            return
        try:
            fd = self._open_log_sync(folder, 'service')
            try:
                text = ''.join(traceback.format_exception(type(error), error, error.__traceback__))
                _write_fd(fd, f'--- {message % args} at {self._now()}\n{text}'.encode('utf-8', 'replace'))
            finally:
                os.close(fd)
        except (OSError, PersonalHeadError):
            pass

    def _verify_log_sync(self, folder: str, attempt: Any, text: str) -> None:
        fd = self._open_log_sync(folder, 'verify')
        try:
            _write_fd(fd, f'--- attempt {attempt}: verify at {self._now()}\n{text}\n'.encode('utf-8'))
        finally:
            os.close(fd)

    async def _verify(self, build: _Build) -> tuple[dict, dict, int]:
        self._enter(build, 'verify')
        await self._touch(build, force=True)
        try:
            summary, measurements, disk = await asyncio.to_thread(self._verify_sync, build.folder, build.id)
        except Exception as error:  # noqa: BLE001 - F5 with the reason
            detail = self._sanitize(build, str(error) or type(error).__name__)
            try:
                await asyncio.to_thread(self._verify_log_sync, build.folder, build.build['attempt'], detail or '')
            except OSError:
                pass
            raise _Failure(_error('verify', 'verify', F5, detail, 'logs/verify.log')) from None
        self._check_stop(build)
        return summary, measurements, disk

    # --- HTTP -----------------------------------------------------------------------------------------------------------

    async def handle(self, method: str, path: str, *, query: bool, content_type: Optional[str],
                     body: AsyncIterator[bytes], headers: Optional[Mapping[str, str]] = None) -> tuple[int, bytes]:
        """The answer to one request under ``/api/personal-heads``: its status and ``JSON.stringify`` bytes.
        ``headers`` gives ``content-length`` and ``x-eeg-file-name`` (lower-case names) for an upload."""
        try:
            status, value = await self._dispatch(method, path, query, content_type, body, headers or {})
        except PersonalHeadError as error:
            return error.status, _error_bytes(error.status, error.message)
        except ProjectError:
            return 409, _error_bytes(409, S4)
        except Exception:  # noqa: BLE001 - logged; the answer says nothing more
            _log_withheld(logging.ERROR, 'personal head request failed: %s %s', method, path)
            return 500, _error_bytes(500, INTERNAL)
        return status, await asyncio.to_thread(lambda: jsjson.stringify(value).encode('utf-8'))

    async def _dispatch(self, method: str, path: str, query: bool, content_type: Optional[str],
                        body: AsyncIterator[bytes], headers: Mapping[str, str]) -> tuple[int, Any]:
        if self.closed:
            raise PersonalHeadError(STOPPING, 503)
        if query:
            raise PersonalHeadError(S12, 400)
        try:
            await self.ready()
        except Exception:  # noqa: BLE001 - logged by _retrieve; the heads are served as they are
            pass
        parts = path[len(PREFIX):].split('/')[1:] if path != PREFIX else []
        if not parts:
            if method == 'GET':
                return 200, await self.list()
            if method == 'POST':
                return 201, await self.create(await _read_json(content_type, body))
            raise PersonalHeadError(S12, 405)
        id = parts[0]
        if not ph.is_personal(id) or len(parts) > 3:
            raise PersonalHeadError(S3, 404)
        if len(parts) == 1:
            if method == 'GET':
                return 200, await self.get(id)
            if method == 'PATCH':
                return 200, await self.patch(id, await _read_json(content_type, body))
            if method == 'DELETE':
                return 200, await self.delete(id)
            raise PersonalHeadError(S12, 405)
        if len(parts) == 2:
            operation = parts[1]
            if operation not in ('build', 'cancel', 'resume') or method != 'POST':
                raise PersonalHeadError(S12, 405)
            value = await _read_json(content_type, body)
            if not isinstance(value, dict) or value:
                raise PersonalHeadError(S12, 400)
            return 200, await {'build': self.build, 'cancel': self.cancel, 'resume': self.resume}[operation](id)
        if parts[1] != 'scans' or parts[2] not in ('t1', 't2'):
            raise PersonalHeadError(S3, 404)
        if method == 'PUT':
            return 200, await self.upload(id, parts[2], content_type, headers, body)
        if method == 'DELETE' and parts[2] == 't2':
            return 200, await self.remove_t2(id)
        raise PersonalHeadError(S12, 405)


async def _read_json(content_type: Optional[str], body: AsyncIterator[bytes]) -> Any:
    """The parsed body: 415 not JSON, 413 more than 4,096 bytes as received, 400 text that does not parse."""
    if not (content_type or '').startswith('application/json'):
        raise PersonalHeadError(NOT_JSON_MEDIA, 415)
    data = bytearray()
    async for chunk in body:
        data += chunk
        if len(data) > BODY_LIMIT:
            raise PersonalHeadError(TOO_LARGE, 413)
    try:
        return jsjson.parse(jsjson.decode_body(bytes(data)))
    except ValueError:
        raise PersonalHeadError(NOT_JSON, 400) from None


def _log_withheld(level: int, message: str, *args: Any, error: Optional[BaseException] = None) -> None:
    """``_log.log`` with the exception's type and stack frames but not its text: an error's text (an OSError's file
    name, a process's output) can name the scans or the head's folder, which never go into a log outside it
    (spec 1c)."""
    error = error if error is not None else sys.exc_info()[1]
    if error is None:
        _log.log(level, message, *args)
        return
    frames = ''.join(traceback.format_tb(error.__traceback__)).rstrip()
    _log.log(level, message + ': %s (text withheld)\n%s', *args, type(error).__name__, frames)


def _retrieve(task: asyncio.Future) -> None:
    if not task.cancelled() and task.exception() is not None:
        _log_withheld(logging.ERROR, 'personal head task failed', error=task.exception())
