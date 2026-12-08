"""The computation permit: Node's ``jobs/execution-slot.mjs``, and a lock for the installation.

``ExecutionSlot`` is one permit per workspace (design 0001, decision 6). A run path takes it after its cache lookup
(a hit never takes it), hands it to the job and releases it only when the worker's process group has exited, the
result is validated and the durable records are written. ``acquire(owner)`` returns the release function, or
``None`` while the permit is held or the slot is paused (the service's cache-only mode); a release takes effect once,
and one that has gone stale (the permit has passed to another owner) does nothing. Releasing still works while
paused. Lookups take no permit and no lock.

Node had one slot per checkout. Two workspaces of one installation share its record trees, so a slot built with an
``InstallationLock`` also holds ``flock(2)`` on ``R/results/v2/.eeglayoutlab-execution.lock`` with its permit: two
workspaces then compute one at a time, and two never publish the same ``cache.json`` at once. The lock is taken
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
temporary and renamed or linked into place. A lane's slot starts a job while the other lane computes only when
``CONCURRENT_MEMORY_BYTES`` are available (``squeezed`` otherwise): a direct-FEM evaluation or a v2 signal
simulation peaks at about 9.5 GiB, a search at 1 to 3 GiB, and memory is measured when the second job starts, so a
first job still loading its inputs is counted at what it holds then.
"""
from __future__ import annotations

import errno
import fcntl
import os
import stat
from typing import Any, Callable, Optional

from . import nodepath
from .records import RecordError, realpath

__all__ = ['LOCK_DIRECTORY', 'LOCK_NAME', 'EVALUATE_LOCK_NAME', 'LANES', 'KIND_LANES', 'CONCURRENT_MEMORY_BYTES',
           'LockError', 'execution_lock_path', 'InstallationLock', 'ExecutionSlot', 'lane_slots']

LOCK_DIRECTORY = 'results/v2'
LOCK_NAME = '.eeglayoutlab-execution.lock'
# The two lanes: the radius search computes in one, the coordinate evaluation, the electrode editor and signal
# reception in the other; one job per lane at a time, each lane with its permit and its installation lock (the
# search keeps the lock file it always had).
EVALUATE_LOCK_NAME = '.eeglayoutlab-execution-evaluate.lock'
LANES = ('search', 'evaluate')
KIND_LANES = {'local-compute': 'search', 'design-evaluation': 'evaluate', 'electrode-editor': 'evaluate',
              'source-reception': 'evaluate'}
# A lane starts a job while the other computes only when the machine has this much memory available: a direct-FEM
# evaluation or a v2 signal simulation peaks at about 9.5 GiB, a search at 1 to 3 GiB.
CONCURRENT_MEMORY_BYTES = 8 << 30
_FLAGS = os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, 'O_CLOEXEC', 0)
# flock(2): on NFS an exclusive lock needs a file open for writing; read-only is the fallback for a lock file this
# user may not write (another user's 0644 file) or a read-only file system.
_OPEN = os.O_RDWR | _FLAGS
_OPEN_READ_ONLY = os.O_RDONLY | _FLAGS
_ATTEMPTS = 3


class LockError(OSError):
    """The execution lock cannot be used: a link or not a regular file."""


def execution_lock_path(root: str, name: str = LOCK_NAME) -> str:
    """``R/results/v2/.eeglayoutlab-execution.lock`` (``name`` another lock of that directory)."""
    return nodepath.join(nodepath.resolve(root), LOCK_DIRECTORY, name)


class InstallationLock:
    """``flock(2)`` on the installation's execution lock, taken without waiting.

    ``root`` is the scientific root; ``path`` defaults to ``execution_lock_path(root)``. Missing directories between
    the root and the file are created one at a time, each resolved (``realpath(3)``) inside the real root before
    the next, as ``RecordStore.create_batch`` creates a batch. Two locks of one file conflict also within one process.
    """

    def __init__(self, root: str, path: Optional[str] = None):
        self.root = nodepath.resolve(root)
        self.path = nodepath.resolve(path) if path is not None else execution_lock_path(self.root)
        self._fd: Optional[int] = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def _parent(self) -> None:
        parent = nodepath.dirname(self.path)
        relative = nodepath.relative(self.root, parent)
        if not relative or relative == '..' or relative.startswith('../'):
            return  # outside the root (a path given for tests): the directory must exist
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


class ExecutionSlot:
    """``new ExecutionSlot()``: one process permit; held through result verification and storage.

    A lane's slot (``lane_slots``) has a ``partner``, the other lane's slot, and ``memory``, which gives the bytes of
    available memory (``None`` when unknown). While the partner computes (its permit is held in this process, or its
    installation lock by another process), this slot is ``available`` and ``acquire`` succeeds only when ``memory()``
    gives at least ``CONCURRENT_MEMORY_BYTES``; else ``squeezed`` is set and the job waits, as for a held permit."""

    def __init__(self, lock: Optional[InstallationLock] = None, *,
                 memory: Optional[Callable[[], Optional[int]]] = None):
        self._owner: Optional[list] = None
        self._paused = False
        self.lock = lock
        self.partner: Optional['ExecutionSlot'] = None
        self.memory = memory
        self.contended = False
        """The last ``acquire`` was refused because another process holds the installation lock."""
        self.squeezed = False
        """The last ``acquire`` was refused because the other lane computes and memory is short."""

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

    def memory_short(self) -> bool:
        """Less than ``CONCURRENT_MEMORY_BYTES`` available, or unknown."""
        available = self.memory() if self.memory is not None else None
        return available is None or available < CONCURRENT_MEMORY_BYTES

    def _squeezed(self) -> bool:
        """The partner computes and memory is short (sets ``squeezed``)."""
        self.squeezed = self.partner is not None and self.partner.computing() and self.memory_short()
        return self.squeezed


def lane_slots(root: str, memory: Optional[Callable[[], Optional[int]]]) -> dict[str, ExecutionSlot]:
    """The two lanes' slots of the installation at ``root``, partners of each other: ``search`` with the installation
    lock ``LOCK_NAME``, ``evaluate`` with ``EVALUATE_LOCK_NAME``. ``memory`` gives the available bytes."""
    search = ExecutionSlot(InstallationLock(root), memory=memory)
    evaluate = ExecutionSlot(InstallationLock(root, execution_lock_path(root, EVALUATE_LOCK_NAME)), memory=memory)
    search.partner, evaluate.partner = evaluate, search
    return {'search': search, 'evaluate': evaluate}
