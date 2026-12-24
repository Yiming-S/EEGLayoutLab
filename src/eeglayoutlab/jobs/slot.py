"""The computation permit: Node's ``jobs/execution-slot.mjs``, and a lock for the installation.

``ExecutionSlot`` is one permit per workspace (design 0001, decision 6). A run path takes it after its cache lookup
(a hit never takes it), hands it to the job and releases it only when the worker's process group has exited, the
result is validated and the durable records are written. ``acquire(owner)`` returns the release function, or
``None`` while the permit is held or the slot is paused (the service's cache-only mode); a release takes effect once,
and one that has gone stale (the permit has passed to another owner) does nothing. Releasing still works while
paused. Lookups take no permit and no lock.

Node had one slot per checkout. Two workspaces of one installation share its record trees, so a slot built with an
``InstallationLock`` also holds ``flock(2)`` on ``<data dir>/results/.eeglayoutlab-execution.lock`` with its permit
(``R/results/v2`` until phase 4, slice 11): two workspaces, and two installations of one data directory, then
compute one at a time, and two never publish the same ``cache.json`` at once. The lock is taken
without waiting (``LOCK_NB``), so the event loop never blocks on it: when another process holds it, ``acquire``
returns ``None`` and ``contended`` is set, and the caller tries again later (no release here tells it when).
``available()`` asks the same question without taking anything (the lock is tried and dropped at once), so the
queue can leave a task queued, and write nothing, while another workspace computes, as Node's tick reads
``executionSlot.busy`` before it writes a spawn intent. The kernel drops the lock when its holder exits, however it
exits. The file lives beside the record trees, never inside a ``*_jobs`` directory, whose listing must not see it;
the descriptor is not inherited by workers. It is opened for writing (read-only only when this user may not write
it): Linux NFS emulates ``flock`` with byte-range locks, and an exclusive one needs a descriptor open for writing.
A directory between the root and the file that resolves out of the root is refused with ``createBatch``'s
``RecordError`` (``Record directory leaves the repository.``), the message Node's run path gives on that root. The
root and each directory are resolved with ``realpath(3)`` (``records.realpath``), as ``createBatch`` resolves them:
on macOS it returns the on-disk case and Unicode normalization, so a link that spells the root another way still
resolves inside it, and a dangling link raises ``ENOENT``.

Two lanes (no Node counterpart): the service builds one slot per lane (``lane_slots``): ``search`` (the radius
search, with the lock file above) and ``evaluate`` (the coordinate evaluation, the electrode editor and signal
reception, with ``EVALUATE_LOCK_NAME``), so a search and an evaluation compute together, each lane one job at a time
across the installation. The lanes never publish into the same records (each kind has its own ``*_jobs`` tree), and
the files outside them that workers write (the sensor bank's memory map, the forward caches) are written to a
temporary and renamed or linked into place. A lane's slot starts a job while the other lane computes only when the
available memory covers the job and what the other job has still to take (``required_memory_bytes``; ``squeezed``
otherwise). Each job has a budget by its kind (``search_peak_bytes``, ``evaluate_peak_bytes``). Memory is read when
the second job asks, so what the first job's worker holds by then is already out of the reading; the rest of its
budget stays reserved until that job ends. A job that would run alone starts whatever the reading.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import fcntl
import os
import stat
import sys
from collections.abc import Iterator, Mapping
import contextlib
from typing import Any, Callable, Optional

from . import nodepath
from .records import RecordError, realpath

__all__ = ['LOCK_DIRECTORY', 'LOCK_NAME', 'EVALUATE_LOCK_NAME', 'SCALP_TABLE_POINTER', 'LANES', 'KIND_LANES',
           'CONCURRENT_MEMORY_BYTES', 'UNKNOWN_PARTNER_MEMORY_BYTES', 'FORMAT_CONCURRENT_MEMORY_BYTES',
           'SEARCH_PEAK_BYTES', 'SEARCH_PRIOR_PEAK_BYTES', 'SHARED_SEARCH_BASE_BYTES', 'SHARED_SEARCH_HEAD_BYTES',
           'EVALUATE_PEAK_BYTES', 'EVALUATE_TABLE_PEAK_BYTES', 'FORMAT_PEAK_BYTES', 'LANE_PEAK_BYTES', 'LockError',
           'execution_lock_path', 'has_scalp_node_table', 'search_peak_bytes', 'evaluate_peak_bytes', 'process_rss',
           'InstallationLock', 'ExecutionSlot', 'lane_slots']

LOCK_DIRECTORY = 'results/v2'
LOCK_NAME = '.eeglayoutlab-execution.lock'
# The two lanes: the radius search computes in one, the coordinate evaluation, the electrode editor and signal
# reception in the other; one job per lane at a time, each lane with its permit and its installation lock (the
# search keeps the lock file it always had).
EVALUATE_LOCK_NAME = '.eeglayoutlab-execution-evaluate.lock'
SCALP_TABLE_POINTER = 'results/v2/current_scalp_node_table.json'
LANES = ('search', 'evaluate')
KIND_LANES = {'local-compute': 'search', 'design-evaluation': 'evaluate', 'electrode-editor': 'evaluate',
              'source-reception': 'evaluate'}
# Memory. A lane starts a job while the other lane computes only when the available memory is at least
# ``max(CONCURRENT_MEMORY_BYTES, the job's budget)`` plus the part of the other job's budget that its worker does not
# hold yet (``max(0, budget - held)``), for as long as that job holds its permit: two jobs submitted moments apart
# must not both count the same free memory, and a direct solve or a shared-layout search takes about a minute to
# reach its peak, longer on a slower machine.
#
# The budgets are each worker's peak memory in use with a margin of about a quarter or more. The peaks, measured on
# 2026-12-24 with version 1.1.0 on one Apple Silicon Mac (GiB): an Ernie search 0.72, 0.90 after 60 searches in the
# warm worker, and 1.11 to 1.14 with a data prior, whose scoring engine is a second one in the process (1.63 after
# 100 searches); a search on another head 0.88 to 1.11; a shared-layout search 0.8 and 0.32 for each design head
# (1.43 with 2 heads, 4.31 with 11); table-, bank- and editor-backed work, with or without robustness checks, at
# most 0.29; a direct finite-element solve 3.9 to 4.3, reached 85 to 95 s after its start (its resident size, 6.6 to
# 9.1 GiB, also counts memory the solver has freed and the system has not taken back; the budget was that, 9.5 GiB).
#
# They are physical footprints, and on macOS a footprint leaves out a large block that the process has freed and
# uses again (seen on macOS 27.2; ``MallocLargeCache=0`` in the process's environment makes it count them). A
# shared-layout search reads every head through such a block, so its footprint shows about 0.7 GiB less than it
# uses: its figures above, and the solve's upper one, are from runs with that cache off. Measure a new peak so.
# For the same reason what a worker holds (``process_rss``) is a lower bound there, which reserves more, not less.
#
# ``CONCURRENT_MEMORY_BYTES`` is the least that must be available before a second job starts at all: the two workers
# of table-backed work hold about 1 GiB together, and the rest is for what the reading cannot foresee (a browser tab
# that starts drawing, the first copy of the sensor bank, the service's own share, a reading up to a second old).
# When the other lane computes in another process (another workspace on this data directory) nothing is known of
# its job: ``UNKNOWN_PARTNER_MEMORY_BYTES``, the largest budget of an ordinary job, is set aside for it, which for a
# search or a table-backed evaluation comes to the 8 GiB every second job needed before. A format conversion has a
# lower floor of its own, and beside another process's job asks that alone, as before.
CONCURRENT_MEMORY_BYTES = 2 << 30
UNKNOWN_PARTNER_MEMORY_BYTES = 6 << 30
FORMAT_CONCURRENT_MEMORY_BYTES = 1536 << 20
SEARCH_PEAK_BYTES = 3 << 29  # 1.5 GiB: an Ernie search, or a search on another head
SEARCH_PRIOR_PEAK_BYTES = 2 << 30  # an Ernie search with a data prior
SHARED_SEARCH_BASE_BYTES = 1 << 30  # a shared-layout search: this, and
SHARED_SEARCH_HEAD_BYTES = 410 << 20  # this for each design head (1.8 GiB for 2 heads, 5.4 GiB for 11)
EVALUATE_PEAK_BYTES = 6 << 30  # a direct finite-element solve may run, or a plugin's code
EVALUATE_TABLE_PEAK_BYTES = 1 << 30  # table-, bank- and editor-backed work
FORMAT_PEAK_BYTES = 256 << 20
LANE_PEAK_BYTES = {'search': SEARCH_PEAK_BYTES, 'evaluate': EVALUATE_PEAK_BYTES}
_FLAGS = os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, 'O_CLOEXEC', 0)
# flock(2): on NFS an exclusive lock needs a file open for writing; read-only is the fallback for a lock file this
# user may not write (another user's 0644 file) or a read-only file system.
_OPEN = os.O_RDWR | _FLAGS
_OPEN_READ_ONLY = os.O_RDONLY | _FLAGS
_ATTEMPTS = 3


class _RUsageInfoV2(ctypes.Structure):
    _fields_ = [
        ('ri_uuid', ctypes.c_uint8 * 16),
        ('ri_user_time', ctypes.c_uint64),
        ('ri_system_time', ctypes.c_uint64),
        ('ri_pkg_idle_wkups', ctypes.c_uint64),
        ('ri_interrupt_wkups', ctypes.c_uint64),
        ('ri_pageins', ctypes.c_uint64),
        ('ri_wired_size', ctypes.c_uint64),
        ('ri_resident_size', ctypes.c_uint64),
        ('ri_phys_footprint', ctypes.c_uint64),
        ('ri_proc_start_abstime', ctypes.c_uint64),
        ('ri_proc_exit_abstime', ctypes.c_uint64),
        ('ri_child_user_time', ctypes.c_uint64),
        ('ri_child_system_time', ctypes.c_uint64),
        ('ri_child_pkg_idle_wkups', ctypes.c_uint64),
        ('ri_child_interrupt_wkups', ctypes.c_uint64),
        ('ri_child_pageins', ctypes.c_uint64),
        ('ri_child_elapsed_abstime', ctypes.c_uint64),
        ('ri_diskio_bytesread', ctypes.c_uint64),
        ('ri_diskio_byteswritten', ctypes.c_uint64),
    ]


def _statm_held(text: str, page_size: int) -> Optional[int]:
    """``/proc/<pid>/statm`` (pages: size, resident, shared, ...) as the bytes no file backs; ``None`` when the line
    has no such fields or they leave nothing."""
    parts = text.split()
    if len(parts) < 3:
        return None
    held = (int(parts[1]) - int(parts[2])) * page_size
    return held if held > 0 else None


def process_rss(pid: Any) -> Optional[int]:
    """The bytes process ``pid`` holds that ``available_memory()`` has already left out: its physical footprint on
    macOS (``proc_pid_rusage``), its resident pages that no file backs on Linux (``/proc/<pid>/statm``: resident less
    shared), or ``None`` when it cannot be read. Pages of a memory-mapped file (a head's table rows, the sensor bank)
    are in neither: the system can drop them, and both readings of available memory count them as available. On
    macOS it is a lower bound (seen on macOS 27.2): the footprint leaves out a large block the process has freed and
    uses again, while the reading of available memory still counts a freed block as taken until the system has it
    back. Both errors make a second job wait longer, never start sooner."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        if sys.platform == 'darwin':
            libc = ctypes.CDLL(ctypes.util.find_library('c'), use_errno=True)
            info = _RUsageInfoV2()
            if libc.proc_pid_rusage(pid, 2, ctypes.byref(info)) != 0:
                return None
            footprint = int(info.ri_phys_footprint or info.ri_resident_size)
            return footprint if footprint > 0 else None
        with open(f'/proc/{pid}/statm', encoding='ascii') as handle:
            return _statm_held(handle.read(), int(os.sysconf('SC_PAGE_SIZE')))
    except (OSError, AttributeError, ValueError):
        return None


class LockError(OSError):
    """The execution lock cannot be used: a link or not a regular file."""


def execution_lock_path(root: str, name: str = LOCK_NAME) -> str:
    """The execution lock ``name`` of the installation whose scientific root is ``root``: a file of the records'
    directory (``records.LAYOUT.lock_directory``; ``<data dir>/results`` since phase 4, slice 11, where it was
    ``R/results/v2``), so that every installation that shares the records shares the lock."""
    from .records import LAYOUT

    return nodepath.join(LAYOUT.lock_directory(nodepath.resolve(root)), name)


class InstallationLock:
    """``flock(2)`` on the installation's execution lock, taken without waiting.

    ``root`` is the scientific root; ``path`` defaults to ``execution_lock_path(root)``. Missing directories between
    the root and the file are created one at a time, each resolved (``realpath(3)``) inside the real root before
    the next, as ``RecordStore.create_batch`` creates a batch. Two locks of one file conflict also within one process.
    """

    def __init__(self, root: str, path: Optional[str] = None):
        self.root = nodepath.resolve(root)
        self.path = nodepath.resolve(path) if path is not None else execution_lock_path(self.root)
        # Whether the lock is one of the installation's own, in the records' directory.
        self._default = nodepath.dirname(self.path) == nodepath.dirname(execution_lock_path(self.root))
        self._fd: Optional[int] = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def _parent(self) -> None:
        from .records import LAYOUT

        parent = nodepath.dirname(self.path)
        relative = nodepath.relative(self.root, parent)
        if (self._default and not LAYOUT.in_root) or not relative or relative == '..' or relative.startswith('../'):
            # The installation's own lock is in the records' directory (the data directory since phase 4, slice 11,
            # wherever that is, also below the root through a link), which is made when it is not there; a path a
            # caller gave outside the root must exist.
            if self._default:
                os.makedirs(parent, exist_ok=True)
            return
        root = realpath(self.root)
        cursor = self.root
        for part in relative.split('/'):
            cursor = nodepath.join(cursor, part)
            try:
                os.mkdir(cursor)
            except FileExistsError:
                pass
            if not realpath(cursor).startswith(root + '/'):
                raise RecordError('Record directory leaves the repository.')

    def _open(self) -> int:
        self._parent()
        try:
            fd = os.open(self.path, _OPEN, 0o644)
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EROFS):
                raise
            fd = os.open(self.path, _OPEN_READ_ONLY, 0o644)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise LockError(errno.EINVAL, 'The execution lock is not a regular file', self.path)
        except BaseException:
            os.close(fd)
            raise
        return fd

    def try_acquire(self) -> bool:
        """``True`` when this object now holds the lock; ``False`` when another holder has it. Other failures
        (a file system without locks, a link in place of the file) raise ``OSError``, and a directory out of the
        root ``RecordError``; the descriptor is closed then, so no lock is left that nothing refers to."""
        if self._fd is not None:
            raise RuntimeError('The execution lock is already held by this object.')
        for _ in range(_ATTEMPTS):
            fd = self._open()
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # The file locked must still be the one the path names (it may have been removed and created again).
                try:
                    same = os.path.samestat(os.stat(self.path, follow_symlinks=False), os.fstat(fd))
                except FileNotFoundError:
                    same = False
            except BlockingIOError:  # EWOULDBLOCK: another holder
                os.close(fd)
                return False
            except BaseException:
                os.close(fd)
                raise
            if same:
                self._fd = fd
                return True
            os.close(fd)
        return False

    def release(self) -> None:
        """Drops the lock (no-op when not held)."""
        fd, self._fd = self._fd, None
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)


def has_scalp_node_table(root: str) -> bool:
    """Whether the installation at ``root`` publishes a nominal Ernie scalp-node superposition table."""
    from . import data_packages  # the pointer is the nominal table's, under the root or in its installed package
    return os.path.isfile(data_packages.path(nodepath.resolve(root), SCALP_TABLE_POINTER))


def _design_request_peak(root: str, request: Any) -> int:
    if isinstance(request, Mapping):
        from .design_result import selects_plugin

        if selects_plugin(request):
            # A plugin's code runs in the evaluation's worker and nothing bounds its memory: the larger budget.
            return EVALUATE_PEAK_BYTES
        if request.get('action') == 'perturb' or bool(request.get('head_id')):
            return EVALUATE_TABLE_PEAK_BYTES
    return EVALUATE_TABLE_PEAK_BYTES if has_scalp_node_table(root) else EVALUATE_PEAK_BYTES


def _reception_peak(root: str, request: Any, ctx: Any) -> int:
    if isinstance(request, Mapping) and not bool(request.get('mode')):
        return EVALUATE_TABLE_PEAK_BYTES
    if isinstance(ctx, Mapping):
        record = ctx.get('record')
        if isinstance(record, Mapping):
            dataset = record.get('dataset_id')
            if dataset in ('cache', 'strict_area'):
                return EVALUATE_TABLE_PEAK_BYTES
            if dataset == 'design_evaluation':
                provenance = record.get('provenance')
                forward_mode = provenance.get('forward_mode') if isinstance(provenance, Mapping) else None
                if forward_mode == 'cached_fem':
                    return EVALUATE_TABLE_PEAK_BYTES
                if forward_mode == 'scalp_node_table' and has_scalp_node_table(root):
                    return EVALUATE_TABLE_PEAK_BYTES
                return EVALUATE_PEAK_BYTES
    return EVALUATE_TABLE_PEAK_BYTES if has_scalp_node_table(root) else EVALUATE_PEAK_BYTES


def evaluate_peak_bytes(root: str, *, design: Any = None, editor: Any = None, reception: Any = None,
                        probing: Optional[tuple[str, Any]] = None) -> int:
    """The budget of the ``evaluate`` lane's job (the one active, being submitted or, else, probed by the queue):
    ``EVALUATE_TABLE_PEAK_BYTES`` for table-backed, cross-head, editor and bank-backed runs, ``EVALUATE_PEAK_BYTES``
    when a direct finite-element solve may run or the request selects a plugin; without a job, the budget of an
    evaluation on Ernie (by whether the scalp-node table is installed)."""
    if editor is not None and (editor.active is not None or getattr(editor, '_submitting_request', None) is not None):
        return EVALUATE_TABLE_PEAK_BYTES
    if design is not None and (design.active is not None or getattr(design, '_submitting_request', None) is not None):
        req = design.active.request if design.active is not None else getattr(design, '_submitting_request', None)
        return _design_request_peak(root, req)
    if reception is not None and (
            reception.active is not None or getattr(reception, '_submitting_request', None) is not None):
        req = (reception.active.request if reception.active is not None
               else getattr(reception, '_submitting_request', None))
        ctx = reception.active.ctx if reception.active is not None else getattr(reception, '_submitting_ctx', None)
        return _reception_peak(root, req, ctx)
    if probing is not None:
        kind, payload = probing
        req = payload.get('request') if isinstance(payload, Mapping) and 'request' in payload else payload
        ctx = payload.get('ctx') if isinstance(payload, Mapping) else None
        if kind == 'coordinate-format':
            return FORMAT_PEAK_BYTES
        if kind == 'electrode-editor':
            return EVALUATE_TABLE_PEAK_BYTES
        if kind == 'design-evaluation':
            return _design_request_peak(root, req)
        if kind == 'source-reception':
            return _reception_peak(root, req, ctx)
    return EVALUATE_TABLE_PEAK_BYTES if has_scalp_node_table(root) else EVALUATE_PEAK_BYTES


def _search_request_peak(request: Any) -> int:
    if isinstance(request, Mapping):
        heads = request.get('design_head_ids')
        if isinstance(heads, (list, tuple)) and heads:
            # A shared layout: every design head keeps a scoring engine of its own for the whole search.
            return max(SEARCH_PEAK_BYTES, SHARED_SEARCH_BASE_BYTES + SHARED_SEARCH_HEAD_BYTES * len(heads))
        if request.get('data_prior'):
            return SEARCH_PRIOR_PEAK_BYTES
    return SEARCH_PEAK_BYTES


def search_peak_bytes(*, radius: Any = None, probing: Optional[tuple[str, Any]] = None) -> int:
    """The budget of the ``search`` lane's job (the one active, being submitted or, else, probed by the queue):
    ``SEARCH_PEAK_BYTES`` for a search on Ernie or on another head, ``SEARCH_PRIOR_PEAK_BYTES`` with a data prior,
    and for a shared layout ``SHARED_SEARCH_BASE_BYTES`` and ``SHARED_SEARCH_HEAD_BYTES`` for each design head (at
    least ``SEARCH_PEAK_BYTES``); without a job, ``SEARCH_PEAK_BYTES``. ``radius`` is the search service."""
    if radius is not None:
        active = getattr(radius, 'active', None)
        request = active.request if active is not None else getattr(radius, '_submitting_request', None)
        if request is not None:
            return _search_request_peak(request)
    if probing is not None:
        payload = probing[1]
        return _search_request_peak(
            payload.get('request') if isinstance(payload, Mapping) and 'request' in payload else payload)
    return SEARCH_PEAK_BYTES


class ExecutionSlot:
    """``new ExecutionSlot()``: one process permit; held through result verification and storage.

    A lane's slot (``lane_slots``) has a ``partner``, the other lane's slot, ``memory``, which gives the bytes of
    available memory (``None`` when unknown), and its job's budget: ``peak_fn()`` when given, else ``peak_bytes``,
    of which ``held_bytes()`` gives what the job's worker holds already (``None`` when unknown: nothing). While the
    partner computes (its permit is held in this process, or its installation lock by another process), this slot is
    ``available`` and ``acquire`` succeeds only when ``memory()`` gives at least ``required_memory_bytes()``; else
    ``squeezed`` is set and the job waits, as for a held permit."""

    def __init__(self, lock: Optional[InstallationLock] = None, *,
                 memory: Optional[Callable[[], Optional[int]]] = None,
                 peak_bytes: int = 0,
                 peak_fn: Optional[Callable[[], int]] = None,
                 held_bytes: Optional[Callable[[], Optional[int]]] = None):
        self._owner: Optional[list] = None
        self._paused = False
        self.lock = lock
        self.partner: Optional['ExecutionSlot'] = None
        self.memory = memory
        self.peak_bytes = peak_bytes
        self.peak_fn = peak_fn
        self.held_bytes = held_bytes
        self.probing: Optional[tuple[str, Any]] = None
        self.contended = False
        """The last ``acquire`` was refused because another process holds the installation lock."""
        self.squeezed = False
        """The last ``acquire`` was refused because the other lane computes and memory is short."""

    @contextlib.contextmanager
    def probe(self, kind: str, payload: Any = None) -> Iterator[None]:
        """Temporarily exposes the queued ``(kind, payload)`` being checked by ``available()`` to ``peak_fn``."""
        previous = self.probing
        self.probing = (kind, payload)
        try:
            yield
        finally:
            self.probing = previous

    @property
    def busy(self) -> bool:
        return self._owner is not None

    @property
    def paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def available(self) -> bool:
        """Whether ``acquire`` would succeed now, taking nothing: ``False`` while the permit is held, the slot is
        paused or (``contended``) another process holds the installation lock, which is tried and dropped at once.
        Raises what ``InstallationLock.try_acquire`` raises."""
        if self.busy or self.paused:
            return False
        if self.lock is not None:
            if not self.lock.try_acquire():
                self.contended = True
                return False
            self.lock.release()
        self.contended = False
        return not self._squeezed()

    def acquire(self, owner: Any) -> Optional[Callable[[], None]]:
        """The release function, or ``None`` when busy, paused, (``contended``) locked by another process or
        (``squeezed``) kept while the partner computes and memory is short."""
        if owner is None:
            raise TypeError('Execution permit requires an owner.')
        if self.busy or self.paused:
            return None
        probe_kind = owner[0] if isinstance(owner, tuple) and len(owner) >= 1 and owner[0] == 'coordinate-format' else None
        with (self.probe(probe_kind) if probe_kind is not None and self.probing is None else contextlib.nullcontext()):
            if self._squeezed():
                return None
        if self.lock is not None:
            if not self.lock.try_acquire():
                self.contended = True
                return None
        self.contended = False
        token = [owner]
        self._owner = token

        def release() -> None:
            if self._owner is token:
                self._owner = None
                if self.lock is not None:
                    self.lock.release()
        return release

    def computing(self) -> bool:
        """Whether this lane computes: its permit is held here or its installation lock by another process (a probe
        that takes nothing). A lock that cannot be used counts as computing."""
        if self.busy:
            return True
        if self.lock is None:
            return False
        try:
            if not self.lock.try_acquire():
                return True
        except OSError:
            return True
        self.lock.release()
        return False

    def _is_format_conversion(self) -> bool:
        if self.probing is not None and self.probing[0] == 'coordinate-format':
            return True
        owner = self._owner[0] if self._owner is not None else None
        return isinstance(owner, tuple) and len(owner) >= 1 and owner[0] == 'coordinate-format'

    def effective_peak_bytes(self) -> int:
        """The budget of this lane's job: ``peak_fn()`` when wired, else ``peak_bytes``."""
        if self._is_format_conversion():
            return FORMAT_PEAK_BYTES
        if self.peak_fn is not None:
            value = self.peak_fn()
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                return value
        return self.peak_bytes

    def reserved_bytes(self) -> int:
        """The part of ``effective_peak_bytes()`` that the job holding this permit has not taken yet: the budget less
        what ``held_bytes()`` gives, for as long as the permit is held here; 0 without a job."""
        peak = self.effective_peak_bytes()
        if not self.busy or peak <= 0:
            return 0
        held = self.held_bytes() if self.held_bytes is not None else None
        used = held if isinstance(held, int) and not isinstance(held, bool) and held > 0 else 0
        return max(0, peak - used)

    def required_memory_bytes(self) -> int:
        """Available bytes required to run alongside a computing partner: the larger of the floor and this job's
        budget, plus what the partner's job has still to take. A partner that does not hold its permit here computes,
        if it does, in another process: nothing is known of its job, so ``UNKNOWN_PARTNER_MEMORY_BYTES`` are set
        aside for it (a format conversion asks its own floor alone there, as it always did)."""
        partner = self.partner
        conversion = self._is_format_conversion()
        base = max(FORMAT_CONCURRENT_MEMORY_BYTES if conversion else CONCURRENT_MEMORY_BYTES,
                   self.effective_peak_bytes())
        if partner is None:
            return base
        if partner.busy or conversion:
            return base + partner.reserved_bytes()
        return base + UNKNOWN_PARTNER_MEMORY_BYTES

    def memory_short(self) -> bool:
        """Less than ``required_memory_bytes()`` available, or unknown."""
        available = self.memory() if self.memory is not None else None
        return available is None or available < self.required_memory_bytes()

    def _squeezed(self) -> bool:
        """The partner computes and memory is short (sets ``squeezed``)."""
        self.squeezed = self.partner is not None and self.partner.computing() and self.memory_short()
        return self.squeezed


def lane_slots(root: str, memory: Optional[Callable[[], Optional[int]]], *,
               held: Optional[Mapping[str, Callable[[], Optional[int]]]] = None,
               evaluate_peak: Optional[Callable[[], int]] = None) -> dict[str, ExecutionSlot]:
    """The two lanes' slots of the installation at ``root``, partners of each other: ``search`` with the installation
    lock ``LOCK_NAME`` and the budget of the search the queue probes (``search_peak_bytes``), ``evaluate`` with
    ``EVALUATE_LOCK_NAME`` and the budget of an evaluation on Ernie (``evaluate_peak_bytes``:
    ``EVALUATE_TABLE_PEAK_BYTES`` when ``current_scalp_node_table.json`` exists, else ``EVALUATE_PEAK_BYTES``). The
    service then gives each lane the budget of its own job (the slots' ``peak_fn``) and what its worker holds
    (``held_bytes``; ``held`` here). ``memory`` gives the available bytes."""
    held_map = held or {}
    resolved = nodepath.resolve(root)
    search = ExecutionSlot(InstallationLock(resolved), memory=memory, peak_bytes=SEARCH_PEAK_BYTES,
                           held_bytes=held_map.get('search'))
    search.peak_fn = lambda: search_peak_bytes(probing=search.probing)
    evaluate = ExecutionSlot(
        InstallationLock(resolved, execution_lock_path(resolved, EVALUATE_LOCK_NAME)),
        memory=memory,
        peak_bytes=EVALUATE_PEAK_BYTES,
        peak_fn=evaluate_peak if evaluate_peak is not None else (lambda: evaluate_peak_bytes(resolved)),
        held_bytes=held_map.get('evaluate'),
    )
    search.partner, evaluate.partner = evaluate, search
    return {'search': search, 'evaluate': evaluate}
