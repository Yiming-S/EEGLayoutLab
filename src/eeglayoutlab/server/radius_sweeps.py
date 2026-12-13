"""The radius sweeps of a workspace (plan 0005, slice 11; Python only, the Node host has none).

A sweep runs the combinations of a ``schemas.radius_sweep`` input one after another through the workspace queue, as
radius-search tasks (``local-compute``) of the local user. The store, the scheduling and the HTTP answers are here;
``routes.sweeps`` routes ``/api/radius-sweeps`` to ``SweepService.handle``.

Store. One file per sweep, ``W/sweeps/<uuid4>/sweep.json`` (at most 2 MiB; at most 100 sweep directories, unreadable
ones included), written with ``WorkspaceFiles`` and ``records.atomic_bytes`` (a temporary, fsync, rename); temporaries
left by an interrupted write are removed at start, and entries that are not sweep directories are ignored. The
record is ``{schema: 'eeglayoutlab-radius-sweep/2', id, title, notes, status, created_at, updated_at, finished_at,
revision, input, last_error, runs}`` (0.x's ``/1`` is read too, and saved as ``/2`` when it is written: the runs hold
keys; phase 4, slice 14), ``input`` the canonical input without its title and notes and each run
``{index, axes, request, key, capacity, status, message, receipt_id, cached, worker_reused, summary, submitted_at,
finished_at, wall_seconds}``. A record is checked whenever it is read: its members, statuses and indices, and that
normalizing its input gives the input back and expanding it gives each run's axes and request (or, for an invalid
run, the same message); one that fails is listed as ``{id, status: 'unreadable'}``, read as 409 ``DAMAGED`` and can be
deleted. Every write increments ``revision``; the serialized runs are kept per run, so a write of a 500-run sweep
stringifies only what changed.

Creation. The keys are computed once per expansion as a lookup reads them (``identity_for``) and
the capacity table is read once (only for a non-default spacing) and asked per run (``radius_capacity.assess``; its
``unavailable`` answer is kept as it is). A refused verdict makes the run ``refused`` with the answer's message, a
combination the radius search refuses ``invalid``; neither is submitted. A sweep starts at once (``running``); the
preview (``POST /api/radius-sweeps/preview``) answers the same expansion and whether each key's ``cache.json``
exists, and writes nothing.

Scheduling. At most one sweep runs (``running`` or ``cancelling``) at a time; its pump polls every 0.2 s from the
sweep's state and the queue's receipts. It submits the lowest pending run only when no run of the sweep is
submitted, so a user's task waits for at most one sweep run. A submission writes the run as ``submitted`` first,
adds its key to the radius search's ``serve_keys`` (its job runs in the warm worker) and asks the queue with the
run's key as the expected key and an admission guard that holds while the sweep runs. A stored result ends the run
at once (``cached``); a new receipt, or a pending one of the same key, is followed until it ends: ``completed`` and
``no_layout`` keep a summary of the result, ``failed``, ``timeout`` and ``cancelled`` the receipt's message, and a run
the service's restart interrupted is submitted again. A changed code identity fails the run and every pending one
(``IDENTITY``) and completes the sweep; a queue that is full is asked again 5 s later; a queue that refuses work
(503) pauses the sweep with its message, any other failure with ``UNCONFIRMED`` (a resume then asks the queue by key
first), and so does a failed write (``WRITE_FAILED``; a resume writes again). A sweep that a failed write left
``running`` or ``cancelling`` in its record on disk, which a restart would resume, counts as running until a write of
it succeeds: the creation or resume of another sweep writes it again first and is refused (``ACTIVE``) while that
fails. When no sweep runs any more the warm worker is released (``RadiusJobs.release_serve``).

Time limit (batch 3). A sweep whose input has ``time_limit_seconds`` submits each run's request with that member
added (the queue keeps it as the receipt's ``run``; the key, and so the expected key, is the request's alone). A run's
summary has ``deadline_reached``: true when the limit cut the search before its work budget, a result that is kept in
the run's summary (its message is ``DEADLINE_MESSAGE``, which a cut ``no_layout`` run, whose summary is null, also
carries) but not saved to the result library. Such a run is finished and stays so marked; only a later submission of
its request (another sweep, or the design page, best with a higher limit) looks it up, misses and computes it again.
Summaries written before batch 3 have no such member and stay valid.

Restart. The service is built after the queue has started (its restart rules have failed or promoted the receipts
of the last run): a running or cancelling sweep resumes by itself, a paused one stays paused; a submitted run follows
its receipt, or, without one, is looked up by key (a hit is followed or ends the run, a miss makes it pending again).
``stop()`` ends the pumps (they write nothing more), ``aclose()`` also waits for them and the writes; afterwards every
request is answered 503 ``计算服务正在重启``.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import shutil
import stat
import uuid
from typing import Any, AsyncIterator, Callable, Optional

from ..jobs import nodepath, records
from ..jobs.kinds import DEADLINE_MESSAGE, deadline_flagged
from ..jobs.queue import (INTERRUPTED_MESSAGE, IDENTITY_CHANGED, MAINTENANCE, PENDING, QueueError, _parse_date,
                          iso)
from ..jobs.radius_capacity import CapacityRefusal, assess, read_table
from ..schemas import jsjson
from ..schemas.radius_sweep import FIELDS_MESSAGE, expand, normalize_sweep, run_count
from .app import ERROR_CODES, NOT_JSON, NOT_JSON_MEDIA, TOO_LARGE
from .workspace_files import ProjectError, WorkspaceFiles, valid_project_id

__all__ = ['SweepService', 'SweepError', 'SCHEMA', 'SCHEMAS', 'LIST_SCHEMA', 'SWEEPS', 'RECORD', 'MAX_SWEEPS',
           'MAX_RECORD_BYTES', 'BODY_LIMIT', 'KIND', 'validate_record']

SCHEMA = 'eeglayoutlab-radius-sweep/2'
SCHEMAS = ('eeglayoutlab-radius-sweep/1', SCHEMA)  # the versions read, 0.x's first
LIST_SCHEMA = 'eeglayoutlab-radius-sweeps/1'
SWEEPS = 'sweeps'
RECORD = 'sweep.json'
PREFIX = '/api/radius-sweeps'
KIND = 'local-compute'
MAX_SWEEPS = 100
MAX_RECORD_BYTES = 2 * 1024 * 1024
BODY_LIMIT = 65536
POLL_SECONDS = 0.2
RETRY_SECONDS = 5.0

SWEEP_STATUSES = ('running', 'paused', 'cancelling', 'completed', 'cancelled')
RUNNING = ('running', 'cancelling')
RUN_STATUSES = ('invalid', 'refused', 'pending', 'submitted', 'completed', 'no_layout', 'failed', 'timeout',
                'cancelled')
DONE = ('completed', 'no_layout')
FINISHED_STATUSES = ('completed', 'cancelled')
ENDED = ('failed', 'timeout', 'cancelled')
RECORD_KEYS = ('schema', 'id', 'title', 'notes', 'status', 'created_at', 'updated_at', 'finished_at', 'revision',
               'input', 'last_error', 'runs')
RUN_KEYS = ('index', 'axes', 'request', 'key', 'capacity', 'status', 'message', 'receipt_id', 'cached',
            'worker_reused', 'summary', 'submitted_at', 'finished_at', 'wall_seconds')
SUMMARY_KEYS = ('layout_id', 'electrode_count', 'field_relative', 'sensitivity_tail', 'localization_relative',
                'conditional_global', 'median_mm', 'p90_mm', 'union_area_cm2', 'common_graph_radius_mm',
                'minimum_chord_distance_mm', 'elapsed_seconds', 'deadline_reached')
# The summary of a record written before batch 3, which had no deadline_reached.
LEGACY_SUMMARY_KEYS = SUMMARY_KEYS[:-1]
_METRICS = ('field_relative', 'sensitivity_tail', 'localization_relative', 'conditional_global', 'median_mm', 'p90_mm')
_GEOMETRY = ('union_area_cm2', 'common_graph_radius_mm', 'minimum_chord_distance_mm')
_TEMPORARY = re.compile(re.escape(RECORD) + r'\.[a-f0-9-]{36}\.tmp')
_SHA = re.compile('[a-f0-9]{64}')

# Messages (webapp/lib/i18n/catalog.json translates them).
NONE_RUNNABLE = '所有组合都无法计算（配置无效或超出容量）；请调整取值'
ACTIVE = '另一个扫描正在运行；请等待它完成或取消后再新建'
LIMIT = '工作区最多保存100个扫描；请先删除不需要的扫描'
MISSING = '扫描不存在'
DAMAGED = '扫描记录未通过完整性检查'
DELETE_RUNNING = '正在运行的扫描不能删除；请先取消'
RESUME_STATE = '只有已暂停的扫描可以继续'
FINISHED = '扫描已结束'
UNSUPPORTED = '不支持的扫描操作'
IDENTITY = '扫描建立后模型或代码已更新；请新建扫描'
UNCONFIRMED = '提交结果未确认；继续时会先核对队列记录'
WRITE_FAILED = '扫描记录写入失败，扫描已暂停；请检查工作区后继续'
STOPPING = '计算服务正在重启'
INTERNAL = '服务器内部错误，已记录；请稍后重试'

_log = logging.getLogger(__name__)


class SweepError(Exception):
    """A refused request: its status and message are the answer."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


class _Damaged(Exception):
    pass


# --- Values --------------------------------------------------------------------------------------------------------

def _number(value: Any) -> Optional[float]:
    return value if jsjson.is_number(value) and math.isfinite(jsjson.to_number(value)) else None


def _member(value: Any, key: str) -> Any:
    return value.get(key) if isinstance(value, dict) else None


def summary_of(result: Any) -> dict:
    """The summary of a ``completed`` result; batch 3: ``deadline_reached`` says whether the run's time limit cut the
    search (``deadline_flagged``)."""
    layout, metrics, geometry = _member(result, 'layout'), _member(result, 'metrics'), _member(result, 'geometry')
    xyz = _member(layout, 'xyzMm')
    layout_id = _member(layout, 'id')
    return {'layout_id': layout_id if isinstance(layout_id, str) else None,
            'electrode_count': len(xyz) if isinstance(xyz, list) else None,
            **{name: _number(_member(metrics, name)) for name in _METRICS},
            **{name: _number(_member(geometry, name)) for name in _GEOMETRY},
            'elapsed_seconds': _number(_member(result, 'total_elapsed_seconds')),
            'deadline_reached': deadline_flagged(result)}


def _summary_valid(summary: Any) -> bool:
    """A run's summary: none, or the members of ``SUMMARY_KEYS`` (``deadline_reached`` a boolean), or those of a
    summary written before batch 3 (``LEGACY_SUMMARY_KEYS``)."""
    if summary is None:
        return True
    if not isinstance(summary, dict):
        return False
    if set(summary) == set(SUMMARY_KEYS) and len(summary) == len(SUMMARY_KEYS):
        return isinstance(summary['deadline_reached'], bool)
    return set(summary) == set(LEGACY_SUMMARY_KEYS) and len(summary) == len(LEGACY_SUMMARY_KEYS)


def _counts(runs: list[dict]) -> dict:
    counts = {'total': len(runs), **{status: 0 for status in RUN_STATUSES}}
    for run in runs:
        counts[run['status']] += 1
    return counts


def _same_json(a: Any, b: Any) -> bool:
    return jsjson.stringify(a) == jsjson.stringify(b)


def _date(value: Any) -> bool:
    return _parse_date(value) is not None


def _check_run(run: Any, index: int, expected: dict) -> dict:
    if not isinstance(run, dict) or set(run) != set(RUN_KEYS) or len(run) != len(RUN_KEYS):
        raise _Damaged()
    status = run['status']
    if (not jsjson.is_integer(run['index']) or jsjson.to_number(run['index']) != index
            or not _same_json(run['axes'], expected['axes']) or status not in RUN_STATUSES):
        raise _Damaged()
    if expected['request'] is None:
        if (status != 'invalid' or run['request'] is not None or run['key'] is not None
                or run['capacity'] is not None or run['message'] != expected['message']):
            raise _Damaged()
    elif (status == 'invalid' or not _same_json(run['request'], expected['request'])
          or not (isinstance(run['key'], str) and _SHA.fullmatch(run['key'])) or not isinstance(run['capacity'], dict)):
        raise _Damaged()
    summary = run['summary']
    if (not (run['message'] is None or isinstance(run['message'], str))
            or not (run['receipt_id'] is None or isinstance(run['receipt_id'], str))
            or not isinstance(run['cached'], bool)
            or not (run['worker_reused'] is None or isinstance(run['worker_reused'], bool))
            or not _summary_valid(summary)
            or not (run['submitted_at'] is None or _date(run['submitted_at']))
            or not (run['finished_at'] is None or _date(run['finished_at']))
            or not (run['wall_seconds'] is None or _number(run['wall_seconds']) is not None)):
        raise _Damaged()
    return {**{key: run[key] for key in RUN_KEYS}, 'index': index}


def validate_record(value: Any, id: str) -> dict:
    """The record with its members in order, or ``_Damaged`` (see the module docstring)."""
    if not isinstance(value, dict) or set(value) != set(RECORD_KEYS) or len(value) != len(RECORD_KEYS):
        raise _Damaged()
    if (not (isinstance(value['schema'], str) and value['schema'] in SCHEMAS) or value['id'] != id
            or value['status'] not in SWEEP_STATUSES
            or not isinstance(value['title'], str) or not isinstance(value['notes'], str)
            or not _date(value['created_at']) or not _date(value['updated_at'])
            or not (value['finished_at'] is None or _date(value['finished_at']))
            or not jsjson.is_integer(value['revision']) or jsjson.to_number(value['revision']) < 1):
        raise _Damaged()
    error = value['last_error']
    if not (error is None or (isinstance(error, dict) and set(error) == {'code', 'message'}
                              and isinstance(error['code'], str) and isinstance(error['message'], str))):
        raise _Damaged()
    given = value['input']
    if not isinstance(given, dict) or 'title' in given or 'notes' in given:
        raise _Damaged()
    try:
        canonical = normalize_sweep({**given, 'title': value['title'], 'notes': value['notes']})
    except ValueError:
        raise _Damaged() from None
    if canonical['title'] != value['title'] or canonical['notes'] != value['notes']:
        raise _Damaged()
    expected_input = {key: item for key, item in canonical.items() if key not in ('title', 'notes')}
    if not _same_json(expected_input, given):
        raise _Damaged()
    runs = value['runs']
    expansion = expand(given)
    if not isinstance(runs, list) or len(runs) != run_count(given) or len(runs) != len(expansion):
        raise _Damaged()
    checked = [_check_run(run, index, expected) for index, (run, expected) in enumerate(zip(runs, expansion))]
    return {**{key: value[key] for key in RECORD_KEYS if key != 'runs'}, 'revision': int(value['revision']),
            'runs': checked}


# --- One sweep in memory ---------------------------------------------------------------------------------------------

class _Sweep:
    """A sweep the service holds: its record (``runs`` last), the JSON text of each run, and the status of its
    record on disk (``saved_status``, which can differ from the record's after a failed write, ``unsaved``)."""

    def __init__(self, record: dict):
        self.record = record
        self.texts: list[Optional[str]] = [None] * len(record['runs'])
        self.retry_at = 0.0
        self.unsaved = False
        self.saved_status = record['status']

    @property
    def id(self) -> str:
        return self.record['id']

    def touch(self, run: dict) -> None:
        self.texts[run['index']] = None

    def runs_text(self) -> str:
        runs = self.record['runs']
        for index, text in enumerate(self.texts):
            if text is None:
                self.texts[index] = jsjson.stringify(runs[index])
        return '[' + ','.join(self.texts) + ']'  # type: ignore[arg-type]

    def head_text(self) -> str:
        """``JSON.stringify`` of the record without ``runs``, its closing brace left out."""
        return jsjson.stringify({key: item for key, item in self.record.items() if key != 'runs'})[:-1]

    def record_bytes(self) -> bytes:
        return (self.head_text() + ',"runs":' + self.runs_text() + '}').encode('utf-8')


def _run_record(run: dict, key: Optional[str], capacity: Optional[dict], status: str,
                message: Optional[str]) -> dict:
    return {'index': run['index'], 'axes': run['axes'], 'request': run['request'], 'key': key, 'capacity': capacity,
            'status': status, 'message': message, 'receipt_id': None, 'cached': False, 'worker_reused': None,
            'summary': None, 'submitted_at': None, 'finished_at': None, 'wall_seconds': None}


def _error_bytes(status: int, message: str) -> bytes:
    return jsjson.stringify({'error': message, 'code': ERROR_CODES.get(status, 'request_failed')}).encode('utf-8')


# --- The service -----------------------------------------------------------------------------------------------------

class SweepService:
    """The sweeps of one workspace over its queue and radius search (``jobs.radius.RadiusJobs``).

    Built on a running event loop once the queue has started: the restart recovery starts at once (``ready()`` waits
    for it). ``clock`` gives milliseconds (the queue's by default), ``random_uuid`` a sweep's identifier,
    ``poll_seconds`` and ``retry_seconds`` the pump's poll and its wait after a full queue, ``limits`` replaces
    ``sweeps`` (100) or ``record_bytes`` (2 MiB) for tests."""

    def __init__(self, queue: Any, radius: Any, directory: str, *, poll_seconds: float = POLL_SECONDS,
                 retry_seconds: float = RETRY_SECONDS, clock: Optional[Callable[[], float]] = None,
                 random_uuid: Optional[Callable[[], str]] = None, limits: Optional[dict] = None):
        self.queue = queue
        self.radius = radius
        self.io = WorkspaceFiles(directory)
        self.poll_seconds = poll_seconds
        self.retry_seconds = retry_seconds
        self.clock = clock or queue.now
        self.random_uuid = random_uuid or (lambda: str(uuid.uuid4()))
        limits = limits or {}
        self.max_sweeps = int(limits.get('sweeps', MAX_SWEEPS))
        self.max_record_bytes = int(limits.get('record_bytes', MAX_RECORD_BYTES))
        self.memory: dict[str, _Sweep] = {}
        self.pumps: dict[str, asyncio.Task] = {}
        self.closed = False
        self._lock = asyncio.Lock()
        self._listing: dict[str, tuple[tuple, Optional[dict]]] = {}
        loop = asyncio.get_running_loop()
        self.initialization = loop.create_task(self.recover())
        self.initialization.add_done_callback(_retrieve)

    # --- State -----------------------------------------------------------------------------------------------------

    @property
    def directory(self) -> str:
        return self.io.directory

    @property
    def inflight(self) -> int:
        """Pumps still running (``ComputeHost`` writes the queue after them)."""
        return sum(1 for task in self.pumps.values() if not task.done())

    @property
    def pending_writes(self) -> int:
        return self.io.pending_writes

    def _now(self) -> str:
        return iso(self.clock())

    def _active(self, other_than: Optional[str] = None, *, recorded: bool = False) -> Optional[_Sweep]:
        """The sweep that runs; with ``recorded``, also one whose record on disk says it runs after a failed write
        (a restart would resume it)."""
        return next((sweep for sweep in self.memory.values() if sweep.id != other_than and (
            sweep.record['status'] in RUNNING
            or (recorded and sweep.unsaved and sweep.saved_status in RUNNING))), None)

    async def _write_unsaved(self, other_than: Optional[str] = None) -> None:
        """Each sweep that no longer runs but whose record on disk says it does, written again (the lock is held)."""
        for sweep in list(self.memory.values()):
            if self.closed:
                return
            if (sweep.id != other_than and sweep.unsaved and sweep.saved_status in RUNNING
                    and sweep.record['status'] not in RUNNING):
                await self._write(sweep)

    # --- Files (worker threads) -------------------------------------------------------------------------------------

    def _exists_sync(self) -> bool:
        try:
            self.io.safe_directory(self.io.directory)
            return True
        except OSError as error:
            if records.error_code(error) == 'ENOENT':
                return False
            raise

    def _ids_sync(self) -> list[str]:
        if not self._exists_sync():
            return []
        return [name for name, is_directory in records.scandir(self.directory)
                if is_directory and valid_project_id(name)]

    def _signature(self, path: str) -> tuple:
        info = os.lstat(path)
        return (info.st_ino, info.st_dev, info.st_size, info.st_mtime_ns, info.st_mode)

    def _load_sync(self, id: str) -> dict:
        """The checked record of ``id``: 404 ``MISSING`` when its directory is not there, ``_Damaged`` else."""
        folder = nodepath.join(self.directory, id)
        try:
            self.io.record_directory(id)
        except ProjectError:
            raise _Damaged() from None
        except OSError as error:
            if records.error_code(error) == 'ENOENT':
                raise SweepError(MISSING, 404) from None
            raise
        path = nodepath.join(folder, RECORD)
        try:
            signature = self._signature(path)
        except OSError:
            raise _Damaged() from None
        cached = self._listing.get(id)
        if cached is not None and cached[0] == signature:
            if cached[1] is None:
                raise _Damaged()
            return cached[1]
        try:
            record = validate_record(jsjson.parse(jsjson.decode_body(self.io.file(path, self.max_record_bytes))), id)
        except (_Damaged, ProjectError, ValueError, OSError):
            self._listing[id] = (signature, None)
            raise _Damaged() from None
        self._listing[id] = (signature, record)
        return record

    def _write_sync(self, id: str, data: bytes) -> None:
        folder = self.io.record_directory(id)
        path = nodepath.join(folder, RECORD)
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ProjectError(DAMAGED, 409)
        except FileNotFoundError:
            pass
        records.atomic_bytes(path, data)
        self._listing.pop(id, None)

    def _create_sync(self, id: str, data: bytes) -> None:
        self.io.ready()
        if len(self._ids_sync()) >= self.max_sweeps:
            raise SweepError(LIMIT, 409)
        os.mkdir(nodepath.join(self.directory, id), 0o700)
        try:
            self._write_sync(id, data)
        except BaseException:
            shutil.rmtree(nodepath.join(self.directory, id), ignore_errors=True)
            raise

    def _delete_sync(self, id: str) -> None:
        try:
            folder = self.io.record_directory(id)
        except OSError as error:
            if records.error_code(error) == 'ENOENT':
                raise SweepError(MISSING, 404) from None
            raise
        shutil.rmtree(folder)
        self._listing.pop(id, None)

    def _scan_sync(self) -> list[dict]:
        """Start: the temporaries of interrupted writes removed, then every readable record."""
        found = []
        for id in self._ids_sync():
            folder = nodepath.join(self.directory, id)
            try:
                for name, is_directory in records.scandir(folder):
                    if not is_directory and _TEMPORARY.fullmatch(name):
                        os.unlink(nodepath.join(folder, name))
                found.append(self._load_sync(id))
            except (_Damaged, SweepError, OSError):
                continue
        return found

    # --- Lifecycle --------------------------------------------------------------------------------------------------

    async def recover(self) -> None:
        for record in await asyncio.to_thread(self._scan_sync):
            if self.closed:
                return
            if record['status'] in ('running', 'cancelling') and record['id'] not in self.memory:
                sweep = _Sweep(_clone(record))
                self.memory[sweep.id] = sweep
                self._run(sweep)

    async def ready(self) -> None:
        await asyncio.shield(self.initialization)

    def stop(self) -> None:
        """No new pump, submission or write from a pump; the pumps leave at their next step."""
        self.closed = True

    async def flush(self) -> None:
        try:
            await self.ready()
        except Exception:  # noqa: BLE001 - logged by _retrieve
            pass
        while any(not task.done() for task in self.pumps.values()):
            await asyncio.wait([task for task in self.pumps.values() if not task.done()])
        await self.io.flush()

    async def aclose(self) -> None:
        self.stop()
        await self.flush()
        self.io.close()

    # --- Writes ----------------------------------------------------------------------------------------------------

    async def _write(self, sweep: _Sweep) -> bool:
        """The sweep written as it is now (its revision incremented); ``False`` after a failed write, which pauses
        a running sweep in memory with ``WRITE_FAILED``."""
        record = sweep.record
        record['schema'] = SCHEMA  # a sweep of 0.x is saved in the version written now
        record['revision'] += 1
        record['updated_at'] = self._now()
        data, status = sweep.record_bytes(), record['status']
        try:
            if len(data) > self.max_record_bytes:
                raise SweepError(WRITE_FAILED, 507)
            await self.io.serialize(lambda: asyncio.to_thread(self._write_sync, sweep.id, data))
            sweep.unsaved, sweep.saved_status = False, status
            return True
        except Exception:  # noqa: BLE001 - the sweep pauses; resume writes again
            _log.warning('radius sweep %s could not be written', sweep.id, exc_info=True)
            sweep.unsaved = True
            if record['status'] == 'running':
                record['status'] = 'paused'
            record['last_error'] = {'code': 'write_failed', 'message': WRITE_FAILED}
            return False

    # --- Expansion ---------------------------------------------------------------------------------------------------

    def _expand_sync(self, canonical: dict) -> list[tuple[dict, bool]]:
        """The run records of a canonical input and whether each key's ``cache.json`` exists."""
        radius = self.radius
        code = radius.get_identity()
        fixed = radius.get_inputs()
        identity_for = radius.identity_for  # the key a lookup reads, as the queue's
        table = read_table(radius.root) if 'min_spacing_mm' in canonical else None
        out = []
        for run in expand(canonical):
            request = run['request']
            if request is None:
                out.append((_run_record(run, None, None, 'invalid', run['message']), False))
                continue
            key = identity_for(request, code, fixed)[1]
            capacity = assess(request, table)
            refused = capacity.get('verdict') == 'refused'
            record = _run_record(run, key, capacity, 'refused' if refused else 'pending',
                                 capacity.get('message') if refused else None)
            out.append((record, os.path.exists(radius.store.path('radius', key, 'cache.json'))))
        return out

    # --- Requests ----------------------------------------------------------------------------------------------------

    async def preview(self, raw: Any) -> dict:
        canonical = normalize_sweep(raw)
        runs = await asyncio.to_thread(self._expand_sync, canonical)
        counts = {'total': len(runs), 'invalid': 0, 'refused': 0, 'pending': 0, 'stored': 0}
        listed = []
        for run, stored in runs:
            counts[run['status']] += 1
            counts['stored'] += int(stored)
            listed.append({'index': run['index'], 'axes': run['axes'], 'request': run['request'], 'key': run['key'],
                           'capacity': run['capacity'], 'status': run['status'], 'message': run['message'],
                           'stored': stored})
        return {'preview': {'input': canonical, 'counts': counts, 'runs': listed}}

    async def create(self, raw: Any) -> bytes:
        canonical = normalize_sweep(raw)
        if self.queue.cache_only:
            raise SweepError(MAINTENANCE, 503)
        await self.ready()
        if self._active() is not None:
            raise SweepError(ACTIVE, 409)
        runs = [run for run, _ in await asyncio.to_thread(self._expand_sync, canonical)]
        if not any(run['status'] == 'pending' for run in runs):
            raise SweepError(NONE_RUNNABLE, 400)
        async with self._lock:
            if self.closed:
                raise SweepError(STOPPING, 503)
            await self._write_unsaved()
            if self._active(recorded=True) is not None:
                raise SweepError(ACTIVE, 409)
            at = self._now()
            id = self.random_uuid()
            record = {'schema': SCHEMA, 'id': id, 'title': canonical['title'], 'notes': canonical['notes'],
                      'status': 'running', 'created_at': at, 'updated_at': at, 'finished_at': None, 'revision': 1,
                      'input': {key: item for key, item in canonical.items() if key not in ('title', 'notes')},
                      'last_error': None, 'runs': runs}
            sweep = _Sweep(record)
            data = sweep.record_bytes()
            if len(data) > self.max_record_bytes:
                raise SweepError(TOO_LARGE, 413)
            await self.io.serialize(lambda: asyncio.to_thread(self._create_sync, id, data))
            self.memory[id] = sweep
            self._run(sweep)
            return await self._view_bytes(sweep)

    async def _sweep(self, id: str) -> _Sweep:
        """The sweep of ``id`` as the service holds it, else as read (404 ``MISSING``, 409 ``DAMAGED``)."""
        if not valid_project_id(id):
            raise SweepError(MISSING, 404)
        await self.ready()
        held = self.memory.get(id)
        if held is not None:
            return held
        try:
            record = await asyncio.to_thread(self._load_sync, id)
        except _Damaged:
            raise SweepError(DAMAGED, 409) from None
        return _Sweep(_clone(record))

    async def get(self, id: str) -> bytes:
        return await self._view_bytes(await self._sweep(id))

    async def list(self) -> dict:
        await self.ready()

        def read() -> list[dict]:
            rows = []
            for id in self._ids_sync():
                held = self.memory.get(id)
                if held is not None:
                    rows.append(held.record)
                    continue
                try:
                    rows.append(self._load_sync(id))
                except (_Damaged, SweepError):
                    rows.append({'id': id, 'status': 'unreadable'})
            return rows

        rows = await asyncio.to_thread(read)
        readable = sorted((row for row in rows if row['status'] != 'unreadable'),
                          key=lambda row: (_parse_date(row['created_at']) or 0, row['id']), reverse=True)
        listed = [{'id': row['id'], 'title': row['title'], 'status': row['status'], 'created_at': row['created_at'],
                   'updated_at': row['updated_at'], 'finished_at': row['finished_at'], 'counts': _counts(row['runs']),
                   'last_error': row['last_error']} for row in readable]
        listed += [row for row in rows if row['status'] == 'unreadable']
        return {'schema': LIST_SCHEMA, 'sweeps': listed}

    async def cancel(self, id: str) -> bytes:
        async with self._lock:
            sweep = await self._sweep(id)
            record = sweep.record
            status = record['status']
            if status in FINISHED_STATUSES:
                raise SweepError(FINISHED, 409)
            if status == 'cancelling':
                return await self._view_bytes(sweep)
            now = self._now()
            for run in record['runs']:
                if run['status'] == 'pending':
                    run['status'], run['finished_at'] = 'cancelled', now
                    sweep.touch(run)
            pumped = id in self.pumps and not self.pumps[id].done()
            submitted = [run for run in record['runs'] if run['status'] == 'submitted']
            if submitted and pumped:
                record['status'] = 'cancelling'
            else:
                for run in submitted:
                    run['status'], run['finished_at'] = 'cancelled', now
                    sweep.touch(run)
                    self._release_key(run)
                record['status'], record['finished_at'] = 'cancelled', now
            self.memory[id] = sweep
            await self._write(sweep)
            if record['status'] == 'cancelled':
                self._release()
            return await self._view_bytes(sweep)

    async def resume(self, id: str) -> bytes:
        async with self._lock:
            sweep = await self._sweep(id)
            record = sweep.record
            if record['status'] != 'paused':
                raise SweepError(RESUME_STATE, 409)
            await self._write_unsaved(other_than=id)
            if self._active(other_than=id, recorded=True) is not None:
                raise SweepError(ACTIVE, 409)
            if self.closed:
                raise SweepError(STOPPING, 503)
            if self.queue.cache_only:
                raise SweepError(MAINTENANCE, 503)
            record['status'], record['last_error'] = 'running', None
            sweep.retry_at = 0.0
            self.memory[id] = sweep
            if await self._write(sweep):
                self._run(sweep)
            return await self._view_bytes(sweep)

    async def delete(self, id: str) -> dict:
        async with self._lock:
            if not valid_project_id(id):
                raise SweepError(MISSING, 404)
            await self.ready()
            held = self.memory.get(id)
            pump = self.pumps.get(id)
            if held is not None and pump is not None and not pump.done() and held.record['status'] in FINISHED_STATUSES:
                # An ended sweep's pump is writing its last state: it ends without waiting on anything else.
                await asyncio.wait({pump})
            if held is not None and (held.record['status'] in ('running', 'cancelling')
                                     or (id in self.pumps and not self.pumps[id].done())):
                raise SweepError(DELETE_RUNNING, 409)
            if held is None:
                try:
                    record = await asyncio.to_thread(self._load_sync, id)
                    if record['status'] in ('running', 'cancelling'):
                        raise SweepError(DELETE_RUNNING, 409)
                except _Damaged:
                    pass
            await self.io.serialize(lambda: asyncio.to_thread(self._delete_sync, id))
            self.memory.pop(id, None)
            return {'deleted': id}

    # --- Views -------------------------------------------------------------------------------------------------------

    async def _current(self, sweep: _Sweep) -> Optional[dict]:
        run = next((run for run in sweep.record['runs'] if run['status'] == 'submitted' and run['receipt_id']), None)
        if run is None:
            return None
        try:
            task = self.queue.own(run['receipt_id'])
        except QueueError:
            return None
        if task['status'] not in PENDING:
            return None
        view = await self.queue.view(task, False)
        job = self.radius.jobs.get(task.get('backend_id')) if task.get('backend_id') else None
        return {'index': run['index'], 'receipt_id': run['receipt_id'], 'status': view['status'],
                'stage': job.stage if job is not None else view.get('stage'), 'progress': view.get('progress'),
                'message': view.get('message')}

    async def _view_bytes(self, sweep: _Sweep) -> bytes:
        """``{sweep: {...record, counts, current}}`` as ``JSON.stringify`` writes it."""
        current = await self._current(sweep)
        text = ('{"sweep":' + sweep.head_text() + ',"runs":' + sweep.runs_text() + ',"counts":'
                + jsjson.stringify(_counts(sweep.record['runs'])) + ',"current":' + jsjson.stringify(current) + '}}')
        return text.encode('utf-8')

    # --- The pump ----------------------------------------------------------------------------------------------------

    def _run(self, sweep: _Sweep) -> None:
        if self.closed or (sweep.id in self.pumps and not self.pumps[sweep.id].done()):
            return
        task = asyncio.ensure_future(self._pump(sweep))
        self.pumps[sweep.id] = task

        def settled(done: asyncio.Future) -> None:
            if self.pumps.get(sweep.id) is done:
                del self.pumps[sweep.id]
            if not done.cancelled() and done.exception() is not None:
                _log.error('radius sweep %s stopped', sweep.id, exc_info=done.exception())
            self._release()

        task.add_done_callback(settled)

    def _release(self) -> None:
        """No sweep runs: the warm worker is not needed (an idle one is retired now, a busy one after its job)."""
        if self._active() is None and not any(not task.done() for task in self.pumps.values()):
            release = getattr(self.radius, 'release_serve', None)
            if release is not None:
                release()

    def _release_key(self, run: dict) -> None:
        if run.get('key'):
            self.radius.serve_keys.discard(run['key'])

    async def _pump(self, sweep: _Sweep) -> None:
        record = sweep.record
        while not self.closed:
            try:
                run = next((run for run in record['runs'] if run['status'] == 'submitted'), None)
                if run is not None:
                    if run['receipt_id'] is None:
                        if record['status'] == 'paused':
                            return
                        moved = await self._reconcile(sweep, run)
                    else:
                        moved = await self._follow(sweep, run)
                    if not moved and not self.closed:
                        await asyncio.sleep(self.poll_seconds)
                    continue
                status = record['status']
                if status == 'cancelling':
                    await self._finish(sweep, 'cancelled')
                    return
                if status != 'running':
                    return
                pending = next((run for run in record['runs'] if run['status'] == 'pending'), None)
                if pending is None:
                    await self._finish(sweep, 'completed')
                    return
                wait = sweep.retry_at - self.clock() / 1000
                if wait > 0:
                    await asyncio.sleep(min(self.poll_seconds, wait))
                    continue
                await self._submit(sweep, pending)
            except Exception:  # noqa: BLE001 - paused; a resume asks the queue again
                _log.exception('radius sweep %s paused after an unexpected failure', sweep.id)
                if self.closed:
                    return
                if record['status'] in ('running', 'cancelling'):
                    record['status'] = 'paused'
                    record['last_error'] = {'code': 'unconfirmed', 'message': UNCONFIRMED}
                    await self._write(sweep)
                return

    async def _finish(self, sweep: _Sweep, status: str) -> None:
        record = sweep.record
        record['status'], record['finished_at'] = status, self._now()
        await self._write(sweep)

    async def _pause(self, sweep: _Sweep, code: str, message: str) -> None:
        record = sweep.record
        if record['status'] == 'running':
            record['status'] = 'paused'
        record['last_error'] = {'code': code, 'message': message}
        await self._write(sweep)

    def _back_to_pending(self, sweep: _Sweep, run: dict) -> None:
        run.update(status='pending', receipt_id=None, submitted_at=None, message=None)
        sweep.touch(run)
        self._release_key(run)

    async def _submit(self, sweep: _Sweep, run: dict) -> None:
        record = sweep.record
        run.update(status='submitted', receipt_id=None, submitted_at=self._now(), message=None)
        sweep.touch(run)
        if not await self._write(sweep):
            run.update(status='pending', submitted_at=None)
            sweep.touch(run)
            return
        self.radius.serve_keys.add(run['key'])
        # Batch 3: the sweep's time limit goes with each run's submission; the key is the request's alone.
        limit = record['input'].get('time_limit_seconds')
        body = run['request'] if limit is None else {**run['request'], 'time_limit_seconds': limit}
        try:
            answer = await self.queue.submit(
                KIND, body, False, expected_key=run['key'],
                can_accept=lambda: record['status'] == 'running' and run['status'] == 'submitted')
        except CapacityRefusal as error:
            capacity = await asyncio.to_thread(self.radius.capacity.assess, run['request'])
            self._release_key(run)
            run.update(status='refused', capacity=capacity, message=error.args[0] if error.args else str(error),
                       submitted_at=None)
            sweep.touch(run)
            await self._write(sweep)
            return
        except QueueError as error:
            if self.closed:
                return
            if error.status == 409 and error.message == IDENTITY_CHANGED:
                await self._identity_changed(sweep, run)
            elif error.status == 409 and error.study_admission_cancelled:
                self._release_key(run)
                run.update(status='cancelled', finished_at=self._now())
                sweep.touch(run)
                await self._write(sweep)
            elif error.status == 429:
                self._back_to_pending(sweep, run)
                sweep.retry_at = self.clock() / 1000 + self.retry_seconds
                await self._write(sweep)
            elif error.status == 503:
                self._back_to_pending(sweep, run)
                await self._pause(sweep, 'queue_unavailable', error.message)
            else:
                self._release_key(run)
                await self._pause(sweep, 'unconfirmed', UNCONFIRMED)
            return
        except Exception:  # noqa: BLE001 - its outcome is unknown: the receipt is looked up by key on resume
            if self.closed:
                return
            _log.warning('radius sweep %s: submission of run %s not confirmed', sweep.id, run['index'], exc_info=True)
            self._release_key(run)
            await self._pause(sweep, 'unconfirmed', UNCONFIRMED)
            return
        job = answer.get('job') or {}
        if answer.get('hit') and job.get('status') in DONE:
            run['receipt_id'] = job.get('id') if isinstance(job.get('id'), str) else None
            await self._terminal(sweep, run, job, cached=True)
            return
        run['receipt_id'] = job.get('id')
        sweep.touch(run)
        await self._write(sweep)

    async def _identity_changed(self, sweep: _Sweep, run: dict) -> None:
        """The code identity changed since the sweep was created: this run and every pending one fail."""
        record, now = sweep.record, self._now()
        for item in record['runs']:
            if item is run or item['status'] == 'pending':
                self._release_key(item)
                item.update(status='failed', message=IDENTITY, finished_at=now)
                sweep.touch(item)
        record['status'], record['finished_at'] = 'completed', now
        record['last_error'] = {'code': 'identity_changed', 'message': IDENTITY}
        await self._write(sweep)

    def _owned(self, run: dict, task: dict) -> bool:
        """Whether the receipt is the sweep's own (not another task of the same key that it joined)."""
        created, submitted = _parse_date(task.get('created_at')), _parse_date(run.get('submitted_at'))
        return created is not None and submitted is not None and created >= submitted - 0.001

    async def _follow(self, sweep: _Sweep, run: dict) -> bool:
        """One look at the run's receipt; ``True`` once the run is no longer submitted."""
        try:
            task = self.queue.own(run['receipt_id'])
        except QueueError:
            return await self._reconcile(sweep, run)
        if task['status'] in PENDING:
            if (sweep.record['status'] == 'cancelling' and task['status'] != 'cancelling'
                    and self._owned(run, task)):
                await self.queue.cancel(task['id'])
            return False
        view = await self.queue.view(task, True)
        await self._terminal(sweep, run, view, cached=bool(view.get('cached')), backend=task.get('backend_id'))
        return True

    async def _reconcile(self, sweep: _Sweep, run: dict) -> bool:
        """A submitted run without a receipt the queue still has: looked up by key."""
        try:
            answer = await self.queue.submit(KIND, run['request'], True, expected_key=run['key'])
        except QueueError as error:
            if self.closed:
                return True
            if error.status == 409 and error.message == IDENTITY_CHANGED:
                await self._identity_changed(sweep, run)
            elif error.status == 503:
                await self._pause(sweep, 'queue_unavailable', error.message)
            else:
                await self._pause(sweep, 'unconfirmed', UNCONFIRMED)
            return True
        if self.closed:
            return True
        job = answer.get('job') or {}
        if not answer.get('hit'):
            if sweep.record['status'] == 'cancelling':
                self._release_key(run)
                run.update(status='cancelled', finished_at=self._now())
                sweep.touch(run)
            else:
                self._back_to_pending(sweep, run)
            await self._write(sweep)
            return True
        run['receipt_id'] = job.get('id') if isinstance(job.get('id'), str) else None
        if job.get('status') in DONE:
            await self._terminal(sweep, run, job, cached=True)
            return True
        sweep.touch(run)
        await self._write(sweep)
        return run['receipt_id'] is None

    async def _terminal(self, sweep: _Sweep, run: dict, view: dict, *, cached: bool,
                        backend: Any = None) -> None:
        status, message = view.get('status'), view.get('message')
        if status == 'failed' and message == INTERRUPTED_MESSAGE:
            if sweep.record['status'] == 'cancelling':
                self._release_key(run)
                run.update(status='cancelled', finished_at=self._now())
                sweep.touch(run)
            else:
                self._back_to_pending(sweep, run)
            await self._write(sweep)
            return
        now = self.clock()
        started = _parse_date(run.get('submitted_at'))
        run['finished_at'] = iso(now)
        run['wall_seconds'] = None if started is None else max(0.0, round(now / 1000 - started, 3))
        run['cached'] = cached
        if status in DONE:
            result = view.get('result')
            run['status'] = status
            run['summary'] = summary_of(result) if status == 'completed' else None
            run['message'] = (DEADLINE_MESSAGE if deadline_flagged(result)
                              else None if status == 'completed'
                              else _member(result, 'message') if isinstance(_member(result, 'message'), str)
                              else message if isinstance(message, str) else None)
            info = None if cached else self.radius.serve_info(backend)
            run['worker_reused'] = None if cached else bool(info['reused']) if info else False
        else:
            run['status'] = status if status in ENDED else 'failed'
            run['message'] = message if isinstance(message, str) else None
            run['summary'] = None
            run['worker_reused'] = None
        sweep.touch(run)
        self._release_key(run)
        await self._write(sweep)

    # --- HTTP --------------------------------------------------------------------------------------------------------

    async def handle(self, method: str, path: str, *, query: bool, content_type: Optional[str],
                     body: AsyncIterator[bytes]) -> tuple[int, bytes]:
        """The answer to one request under ``/api/radius-sweeps``: its status and ``JSON.stringify`` bytes."""
        try:
            status, value = await self._dispatch(method, path, query, content_type, body)
        except SweepError as error:
            return error.status, _error_bytes(error.status, error.message)
        except ValueError as error:
            return 400, _error_bytes(400, str(error)[:500])
        except Exception:  # noqa: BLE001 - logged; the answer says nothing more
            _log.exception('radius sweep request failed: %s %s', method, path)
            return 500, _error_bytes(500, INTERNAL)
        if isinstance(value, bytes):
            return status, value
        return status, await asyncio.to_thread(lambda: jsjson.stringify(value).encode('utf-8'))

    async def _dispatch(self, method: str, path: str, query: bool, content_type: Optional[str],
                        body: AsyncIterator[bytes]) -> tuple[int, Any]:
        if self.closed:
            raise SweepError(STOPPING, 503)
        if query:
            raise SweepError(UNSUPPORTED, 400)
        parts = path[len(PREFIX):].split('/')[1:] if path != PREFIX else []
        if not parts:
            if method == 'GET':
                return 200, await self.list()
            if method == 'POST':
                return 201, await self.create(await _read_json(content_type, body))
            raise SweepError(UNSUPPORTED, 405)
        if len(parts) == 1 and parts[0] == 'preview':
            if method != 'POST':
                raise SweepError(UNSUPPORTED, 405)
            return 200, await self.preview(await _read_json(content_type, body))
        id = parts[0]
        if not valid_project_id(id) or len(parts) > 2:
            raise SweepError(MISSING, 404)
        if len(parts) == 1:
            if method == 'GET':
                return 200, await self.get(id)
            if method == 'DELETE':
                return 200, await self.delete(id)
            raise SweepError(UNSUPPORTED, 405)
        operation = parts[1]
        if operation not in ('cancel', 'resume') or method != 'POST':
            raise SweepError(UNSUPPORTED, 405)
        value = await _read_json(content_type, body)
        if not isinstance(value, dict) or value:
            raise SweepError(FIELDS_MESSAGE, 400)
        return 200, await (self.cancel(id) if operation == 'cancel' else self.resume(id))


async def _read_json(content_type: Optional[str], body: AsyncIterator[bytes]) -> Any:
    """The parsed body: 415 not JSON, 413 more than 64 KiB as received, 400 text that does not parse."""
    if not (content_type or '').startswith('application/json'):
        raise SweepError(NOT_JSON_MEDIA, 415)
    data = bytearray()
    async for chunk in body:
        data += chunk
        if len(data) > BODY_LIMIT:
            raise SweepError(TOO_LARGE, 413)
    try:
        return jsjson.parse(jsjson.decode_body(bytes(data)))
    except ValueError:
        raise SweepError(NOT_JSON, 400) from None


def _clone(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _clone(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone(item) for item in value]
    return value


def _retrieve(task: asyncio.Future) -> None:
    if not task.cancelled() and task.exception() is not None:
        _log.error('radius sweep recovery failed', exc_info=task.exception())
