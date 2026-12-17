"""The user side: packages installed in the user data directory.

Layout::

    <data dir>/packages/<name>/<version>/manifest.json
    <data dir>/packages/<name>/<version>/<the package files at their root-relative paths>

The data directory is ``EEGLAYOUTLAB_DATA_DIR`` when set, else ``~/Library/Application Support/EEGLayoutLab`` on
macOS, ``%LOCALAPPDATA%\\EEGLayoutLab`` on Windows and ``$XDG_DATA_HOME/eeglayoutlab`` (default
``~/.local/share/eeglayoutlab``) elsewhere. One version of a package is installed at a time, because two versions
hold the same root-relative paths.

An install writes into a staging directory beside its destination, checks the size and SHA-256 of every file (and of
the archive), makes the files read-only, writes the manifest last and renames the directory into place: a package
directory is complete or absent. A removal renames the directory away before deleting it. Archives are read as a stream, from a local file or
over HTTPS (redirects only to HTTPS), and never stored whole. An archive that cannot be read whole or does not match
its manifest fails the install with a message that names the package and the archive and the command that installs
it from another mirror (``ArchiveDamaged``).

An install and a removal hold an exclusive ``flock`` on the ``packages`` directory itself (``Store.lock``; no lock
file is written, so ``packages`` holds nothing but package directories): another process's install or removal
refuses at once (``StoreBusy``). The lock is reentrant within a thread, so that ``data install`` holds it for the
whole command while each package's install takes it again. Where ``flock`` is not available (Windows) or the file
system refuses it (some network ones), the work goes on without the lock (``lock_works`` says which, probed on the
data directory without taking the store's lock).

A staging directory (``.staging-<stem>-<host>-<pid>-<token>``) and a removal directory (``.removing-…``) name the
host (``host_tag``: 8 hex digits of the SHA-256 of its name, not the name) and the process that made them, so that
what an interrupted install or removal left (``leftovers``) is told from what one that is still running writes,
also by a process that takes no lock (1.0.0 and before, or another host where ``flock`` is local only). A leftover is
deletable when it is this host's and its process is gone, or when nothing in it changed for 24 hours (this also
covers the names of 1.0.0 and before, which name no process); any other may still be in use and is left alone.
Holding the lock, an install or removal first deletes the deletable ones; ``data list``, ``data verify`` and
``doctor`` report both kinds, with their size. ``size_problems`` is the cheap check of an installed package (each file
there, a regular file of its manifest size), which ``verify`` completes with SHA-256.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
import errno
import hashlib
import importlib.metadata
import os
import pathlib
import re
import secrets
import shutil
import socket
import stat
import sys
import threading
import time
from typing import Any, BinaryIO, Callable, Iterator, Mapping, Optional
import urllib.parse
import urllib.request

from .archive import Progress, extract_archive
from .manifest import CHUNK, Manifest, PackageError, accepts, loads, sha256_file

DISTRIBUTION = 'eeglayoutlab'
MANIFEST = 'manifest.json'
MAX_MANIFEST_BYTES = 16 << 20
# Room kept free beyond the package itself.
DISK_MARGIN = 256 << 20
TIMEOUT_SECONDS = 60
# The directories an interrupted install or removal leaves in ``packages`` (``Store.leftovers``).
LEFTOVER_PREFIXES = ('.staging-', '.removing-')
# A leftover in which nothing changed for this long is deleted whoever made it: no install or removal takes that long.
LEFTOVER_AGE_SECONDS = 24 * 3600
_WORK_NAME = re.compile(r'\.(?:staging|removing)-.+-(?P<host>[0-9a-f]{8})-(?P<pid>[0-9]+)-[0-9a-f]{8}')


class StoreBusy(PackageError):
    """Another install or removal holds the lock of the store; nothing was done."""


class ArchiveDamaged(PackageError):
    """The archive of a package cannot be read whole or does not match its manifest; the package was not installed.
    ``name``, ``stem``, ``location`` and ``detail`` say which package and archive and what was wrong; ``command`` is
    the command the message advises (``eeglayoutlab data install NAME --from <URL|DIR>``; the command line puts its
    own options in it); ``installed`` the packages the same command installed before it, which the message names
    instead of saying that nothing was installed."""

    def __init__(self, name: str, stem: str, location: str, detail: str, command: Optional[str] = None,
                 installed: tuple[str, ...] = ()):
        self.name, self.stem, self.location, self.detail = name, stem, location, detail
        self.command = command or f'eeglayoutlab data install {name} --from <URL|DIR>'
        self.installed = tuple(installed)
        done = (f'it was not installed (this command installed {", ".join(self.installed)} before it)'
                if self.installed else 'nothing was installed')
        super().__init__(f'{stem}: the archive {location} cannot be read whole or does not match its manifest '
                         f'({detail}); {done}. Download it again, or install it from another mirror: {self.command}')

    def __reduce__(self) -> tuple[Any, ...]:
        return (type(self), (self.name, self.stem, self.location, self.detail, self.command, self.installed))


def host_tag() -> str:
    """This host, as the names of staging and removal directories say it: the first 8 hex digits of the SHA-256 of
    its name (the name itself is never written)."""
    return hashlib.sha256(socket.gethostname().encode('utf-8', 'surrogateescape')).hexdigest()[:8]


def work_directory(packages: pathlib.Path, kind: str, stem: str) -> pathlib.Path:
    """A new staging (``kind`` ``staging``) or removal (``removing``) directory's path in ``packages``, naming this
    host and process."""
    return packages / f'.{kind}-{stem}-{host_tag()}-{os.getpid()}-{secrets.token_hex(4)}'


def process_running(pid: int) -> bool:
    """Whether process ``pid`` of this host is running: ``os.kill(pid, 0)`` finds it, or may not signal it. Where
    that cannot be asked (Windows, where signal 0 is CTRL_C_EVENT) it counts as running."""
    if os.name == 'nt' or pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # PermissionError: it exists and belongs to another user
        return True
    return True


@dataclass(frozen=True)
class Leftover:
    """A staging or removal directory in ``packages``: its ``size`` (the bytes of its files), and whether it is
    ``deletable`` (this host's and its process is gone, or nothing in it changed for ``LEFTOVER_AGE_SECONDS``) or may
    still be in use by an install or removal that is running."""
    path: pathlib.Path
    size: int
    deletable: bool


def data_dir(env: Mapping[str, str] = os.environ, platform: str = sys.platform) -> pathlib.Path:
    if env.get('EEGLAYOUTLAB_DATA_DIR'):
        return pathlib.Path(env['EEGLAYOUTLAB_DATA_DIR']).expanduser()
    home = pathlib.Path(env.get('HOME') or pathlib.Path.home())
    if platform == 'darwin':
        return home / 'Library/Application Support/EEGLayoutLab'
    if platform.startswith('win'):
        return pathlib.Path(env.get('LOCALAPPDATA') or home / 'AppData/Local') / 'EEGLayoutLab'
    xdg = env.get('XDG_DATA_HOME')
    base = pathlib.Path(xdg) if xdg and pathlib.PurePosixPath(xdg).is_absolute() else home / '.local/share'
    return base / 'eeglayoutlab'


def code_version() -> str:
    """The version of the running code: the checkout's ``pyproject.toml`` when the package runs from a checkout (an
    interpreter can hold an older installed copy), else the installed distribution's metadata."""
    import tomllib
    pyproject = pathlib.Path(__file__).resolve().parents[3] / 'pyproject.toml'
    if pyproject.is_file():
        project = tomllib.loads(pyproject.read_text('utf-8')).get('project', {})
        if project.get('name') == DISTRIBUTION and project.get('version'):
            return str(project['version'])
    return importlib.metadata.version(DISTRIBUTION)


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            raise PackageError(f'refusing a redirect to {newurl}')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _is_url(location: str) -> bool:
    return urllib.parse.urlsplit(location).scheme in ('https', 'http', 'file', 'ftp')


def _open_url(url: str, start_byte: int = 0) -> BinaryIO:
    scheme = urllib.parse.urlsplit(url).scheme
    if scheme not in ('https', 'file'):
        raise PackageError(f'only https:// and file:// addresses are accepted: {url}')
    opener = urllib.request.build_opener(_HttpsOnly)
    headers = [('User-Agent', 'eeglayoutlab-data')]
    if start_byte > 0 and scheme == 'https':
        headers.append(('Range', f'bytes={start_byte}-'))
    opener.addheaders = headers
    try:
        response = opener.open(url, timeout=TIMEOUT_SECONDS)
    except OSError as error:
        raise PackageError(f'cannot open {url}: {error}') from error
    if start_byte > 0 and scheme == 'https':
        status = getattr(response, 'status', None) or response.getcode()
        content_range = response.headers.get('Content-Range', '') if hasattr(response, 'headers') else ''
        if status != 206 or not content_range.startswith(f'bytes {start_byte}-'):
            response.close()
            raise PackageError(f'cannot resume download of {url} at byte {start_byte} (HTTP {status})')
    return response


class _ResumableHttpsStream:
    """Streams an ``https://`` archive with automatic retry and HTTP Range resumption on transient drops."""

    def __init__(self, url: str, expected_size: Optional[int], max_retries: int = 3):
        self._url = url
        self._expected_size = expected_size
        self._max_retries = max_retries
        self._offset = 0
        self._stream: Optional[BinaryIO] = _open_url(url, 0)

    def read(self, count: int = -1) -> bytes:
        retries = 0
        while True:
            if self._stream is None:
                self._stream = _open_url(self._url, self._offset)
            try:
                chunk = self._stream.read(count)
            except OSError as error:
                self._close_current()
                retries += 1
                if retries > self._max_retries or self._offset == 0:
                    raise PackageError(f'connection lost reading {self._url} at {self._offset} bytes: {error}') from error
                continue
            if chunk:
                self._offset += len(chunk)
                return chunk
            if self._expected_size is not None and self._offset < self._expected_size and retries < self._max_retries and self._offset > 0:
                self._close_current()
                retries += 1
                continue
            return b''

    def _close_current(self) -> None:
        if self._stream is not None:
            try:
                self._stream.close()
            except OSError:
                pass
            self._stream = None

    def close(self) -> None:
        self._close_current()

    def __enter__(self) -> '_ResumableHttpsStream':
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@dataclass(frozen=True)
class Source:
    """Where a manifest was read and how to open the archive beside it."""
    manifest: Manifest
    location: str
    raw_bytes: bytes = b''

    def archive_location(self) -> str:
        """Where the archive is read: its address beside the manifest's, or its path beside the manifest file."""
        archive = self.manifest.archive
        if archive is None:
            raise PackageError(f'{self.manifest.stem} is published without an archive; install it with --from-root')
        if _is_url(self.location):
            return urllib.parse.urljoin(self.location, archive['name'])
        return str(pathlib.Path(self.location).parent / archive['name'])

    def open_archive(self) -> BinaryIO:
        archive = self.manifest.archive
        target = self.archive_location()
        if _is_url(self.location):
            if urllib.parse.urlsplit(target).scheme == 'https':
                return _ResumableHttpsStream(target, int(archive['size']))  # type: ignore[index, return-value]
            return _open_url(target)
        return pathlib.Path(target).open('rb')


def read_source(location: str) -> Source:
    """The manifest at a local path or an https:// or file:// address."""
    if _is_url(location):
        with _open_url(location) as response:
            text = response.read(MAX_MANIFEST_BYTES + 1)
    else:
        try:
            with open(location, 'rb') as stream:
                text = stream.read(MAX_MANIFEST_BYTES + 1)
        except OSError as error:
            raise PackageError(f'cannot read {location}: {error.strerror}') from error
    if len(text) > MAX_MANIFEST_BYTES:
        raise PackageError(f'{location} is too large to be a manifest')
    try:
        return Source(loads(text.decode('utf-8')), location, text)
    except UnicodeDecodeError as error:
        raise PackageError(f'{location} is not UTF-8') from error


@dataclass(frozen=True)
class Installed:
    manifest: Manifest
    path: pathlib.Path


def read_only(path: pathlib.Path) -> None:
    """Removes the write permissions of an installed file (and of every hard link to it)."""
    mode = path.stat().st_mode
    if mode & 0o222:
        os.chmod(path, stat.S_IMODE(mode) & ~0o222)


def _rmtree_readonly(target: pathlib.Path, *, ignore_errors: bool = False) -> None:
    """Removes a directory tree that may hold read-only installed files without following symlinks."""
    def handle_error(func: Callable[..., Any], path: str, exc: Any) -> None:
        err: BaseException = exc[1] if isinstance(exc, tuple) else exc
        if isinstance(err, PermissionError) and func in (os.unlink, os.remove, os.rmdir):
            try:
                st = os.lstat(path)
                if not stat.S_ISLNK(st.st_mode):
                    parent = os.path.dirname(path)
                    if parent:
                        pst = os.lstat(parent)
                        if not stat.S_ISLNK(pst.st_mode) and not (pst.st_mode & stat.S_IWRITE):
                            os.chmod(parent, stat.S_IMODE(pst.st_mode) | stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                    mode = stat.S_IMODE(st.st_mode) | stat.S_IWRITE | stat.S_IREAD
                    if stat.S_ISDIR(st.st_mode):
                        mode |= stat.S_IEXEC
                    os.chmod(path, mode)
                else:
                    parent = os.path.dirname(path)
                    if parent:
                        pst = os.lstat(parent)
                        if not stat.S_ISLNK(pst.st_mode) and not (pst.st_mode & stat.S_IWRITE):
                            os.chmod(parent, stat.S_IMODE(pst.st_mode) | stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                func(path)
                return
            except OSError as retry_err:
                if ignore_errors:
                    return
                raise retry_err from err
        if ignore_errors:
            return
        raise err

    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=handle_error)
    else:
        shutil.rmtree(target, onerror=handle_error)


def tree_state(path: pathlib.Path) -> tuple[int, float]:
    """The bytes of the regular files under ``path`` and the latest modification time of ``path`` and of anything
    under it, links not followed; what cannot be read counts nothing."""
    total, latest = 0, 0.0
    for directory, _subdirectories, names in os.walk(path):
        for name in (None, *names):
            try:
                status = os.lstat(directory if name is None else os.path.join(directory, name))
            except OSError:
                continue
            latest = max(latest, status.st_mtime)
            if name is not None and stat.S_ISREG(status.st_mode):
                total += status.st_size
    return total, latest


# The stores whose lock a thread of this process holds: (the real path of ``packages``, the thread) -> [descriptor or
# None, depth].
_HELD: dict[tuple[str, int], list[Any]] = {}
_HELD_GUARD = threading.Lock()


def copy_checked(source: pathlib.Path, target: pathlib.Path, size: int, sha256: str,
                  progress: Optional[Progress]) -> None:
    digest, copied = hashlib.sha256(), 0
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open('rb') as stream, open(target, 'xb') as out:
        for block in iter(lambda: stream.read(CHUNK), b''):
            digest.update(block)
            copied += len(block)
            out.write(block)
            if progress:
                progress(len(block))
    if copied != size or digest.hexdigest() != sha256:
        raise PackageError(f'{source} does not match its SHA-256 in the manifest')


class Store:
    def __init__(self, root: pathlib.Path):
        self.root = root
        self.packages = root / 'packages'

    def installed(self) -> list[Installed]:
        """Every installed package; a directory whose manifest cannot be read is skipped (``verify`` reports it)."""
        found = []
        for directory in self._package_dirs():
            try:
                manifest = loads((directory / MANIFEST).read_text('utf-8'))
            except (OSError, PackageError):
                continue
            found.append(Installed(manifest, directory))
        return found

    def _package_dirs(self) -> Iterator[pathlib.Path]:
        if not self.packages.is_dir():
            return
        for name in sorted(self.packages.iterdir()):
            if name.name.startswith('.') or not name.is_dir():
                continue
            for version in sorted(name.iterdir()):
                if version.is_dir():
                    yield version

    def directories(self, name: str) -> list[pathlib.Path]:
        """The version directories under ``packages/<name>``, whatever they hold; no file is read."""
        return [directory for directory in self._package_dirs() if directory.parent.name == name]

    def find(self, name: str) -> Optional[Installed]:
        return next((item for item in self.installed() if item.manifest.name == name), None)

    def leftovers(self) -> list[Leftover]:
        """The staging and removal directories in ``packages`` (``Leftover``), by name: deletable when this host's
        process that made them is gone or nothing in them changed for ``LEFTOVER_AGE_SECONDS``, else possibly in use."""
        try:
            entries = sorted(self.packages.iterdir())
        except OSError:
            return []
        here, now, found = host_tag(), time.time(), []
        for entry in entries:
            if not entry.name.startswith(LEFTOVER_PREFIXES) or entry.is_symlink() or not entry.is_dir():
                continue
            size, latest = tree_state(entry)
            named = _WORK_NAME.fullmatch(entry.name)
            if now - latest > LEFTOVER_AGE_SECONDS:
                deletable = True
            elif named is not None and named['host'] == here:
                deletable = not process_running(int(named['pid']))
            else:  # another host's, or a name of 1.0.0 and before: it may be in use
                deletable = False
            found.append(Leftover(entry, size, deletable))
        return found

    def lock_works(self) -> bool:
        """Whether the lock of this store works here: ``flock`` exists and the file system of the data directory takes
        it. Probed with a shared lock on the data directory, released at once, never on ``packages`` (whose lock an
        install or removal holds): no install or removal is refused because of the probe. ``False`` while the data
        directory does not exist."""
        try:
            import fcntl
        except ImportError:
            return False
        try:
            descriptor = os.open(self.root, os.O_RDONLY)
        except OSError:
            return False
        try:
            fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            return True
        except BlockingIOError:  # held by another process: it works
            return True
        except OSError:
            return False
        finally:
            os.close(descriptor)

    def _acquire(self) -> Optional[int]:
        """The descriptor that holds the exclusive ``flock`` of ``packages``, or ``None`` where it cannot be taken
        (no ``flock``, or a file system that refuses it); ``StoreBusy`` when another process holds it."""
        try:
            import fcntl
        except ImportError:
            return None
        descriptor = os.open(self.packages, os.O_RDONLY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(descriptor)
            raise StoreBusy(f'another eeglayoutlab data install or remove is working in {self.packages}; '
                            'nothing was done. Run this again once it has finished.') from None
        except OSError:
            os.close(descriptor)
            return None
        return descriptor

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """Holds the exclusive lock of the store while the block runs (``flock`` on ``packages``, made when
        missing); ``StoreBusy`` at once when another process holds it. Taking it, the deletable leftovers are deleted.
        Reentrant within a thread: a block inside another one of the same store neither waits for itself (a second
        ``flock`` of one process conflicts with the first) nor deletes leftovers again; another thread is refused as
        another process is. Where the lock cannot be taken the block runs without it and deletes nothing."""
        self.packages.mkdir(parents=True, exist_ok=True)
        key = (os.path.realpath(self.packages), threading.get_ident())
        with _HELD_GUARD:
            held = _HELD.get(key)
            if held is not None:
                held[1] += 1
        if held is not None:
            try:
                yield
            finally:
                with _HELD_GUARD:
                    held[1] -= 1
            return
        descriptor = self._acquire()
        try:
            with _HELD_GUARD:
                _HELD[key] = [descriptor, 1]
            if descriptor is not None:
                for leftover in self.leftovers():
                    if leftover.deletable:
                        _rmtree_readonly(leftover.path, ignore_errors=True)
            yield
        finally:
            with _HELD_GUARD:
                _HELD.pop(key, None)
            if descriptor is not None:
                os.close(descriptor)

    def size_problems(self, installed: Installed) -> list[str]:
        """The cheap check of an installed package: each file of its manifest is there, a regular file of the
        manifest's size (``verify`` also compares the SHA-256 and looks for unlisted files)."""
        problems = []
        for entry in installed.manifest.files:
            try:
                status = (installed.path / entry.path).lstat()
            except OSError:
                problems.append(f'{entry.path}: missing')
                continue
            if not stat.S_ISREG(status.st_mode):
                problems.append(f'{entry.path}: not a regular file')
            elif status.st_size != entry.size:
                problems.append(f'{entry.path}: size {status.st_size}, manifest {entry.size}')
        return problems

    def install(self, source: Source, from_root: Optional[pathlib.Path] = None, check_code: bool = True,
                progress: Optional[Progress] = None) -> tuple[Installed, bool]:
        """Installs the package of ``source`` from its archive, or by copying its files from ``from_root``.
        Returns the installed package and whether anything was written."""
        manifest = source.manifest
        if check_code and not accepts(manifest.accepts_code, code_version()):
            raise PackageError(f'{manifest.stem} needs code {manifest.accepts_code}; this is {code_version()}')
        current = self._current(manifest)
        if current is not None:
            return current, False
        with self.lock():
            current = self._current(manifest)  # another process may have installed it before this one held the lock
            if current is not None:
                return current, False
            return self._install_locked(source, from_root, progress), True

    def _current(self, manifest: Manifest) -> Optional[Installed]:
        """The installed package of ``manifest``'s name when it is this one; ``None`` when none is installed."""
        current = self.find(manifest.name)
        if current is None:
            return None
        if current.manifest.version == manifest.version and current.manifest.content_sha256 == manifest.content_sha256:
            return current
        raise PackageError(f'{current.manifest.stem} is installed; remove it before installing {manifest.stem}')

    def _install_locked(self, source: Source, from_root: Optional[pathlib.Path],
                        progress: Optional[Progress]) -> Installed:
        manifest = source.manifest
        destination = self.packages / manifest.name / manifest.version
        if destination.exists():
            raise PackageError(f'{destination} exists but holds no readable package; remove it first')
        free = shutil.disk_usage(self.packages).free
        if free < manifest.total_size + DISK_MARGIN:
            raise PackageError(f'{manifest.stem} needs {manifest.total_size / 1e9:.2f} GB; '
                               f'{free / 1e9:.2f} GB are free in {self.packages}')
        staging = work_directory(self.packages, 'staging', manifest.stem)
        staging.mkdir()
        try:
            if from_root is not None:
                for entry in manifest.files:
                    copy_checked(from_root / entry.path, staging / entry.path, entry.size, entry.sha256, progress)
            else:
                with source.open_archive() as stream:
                    try:
                        extract_archive(stream, manifest, staging, progress)
                    except PackageError as error:
                        raise ArchiveDamaged(manifest.name, manifest.stem, source.archive_location(),
                                             str(error)) from error
            for entry in manifest.files:
                read_only(staging / entry.path)
            (staging / MANIFEST).write_text(manifest.dumps(), 'utf-8')
            destination.parent.mkdir(exist_ok=True)
            os.rename(staging, destination)
        except BaseException:
            _rmtree_readonly(staging, ignore_errors=True)
            raise
        return Installed(manifest, destination)

    def verify(self, names: Optional[list[str]] = None,
               on_file: Optional[Callable[[str], None]] = None) -> dict[str, list[str]]:
        """Problems of each installed package (an empty list when it is intact), keyed by ``name-version``."""
        results: dict[str, list[str]] = {}
        wanted = set(names) if names else None
        seen: set[str] = set()
        for directory in self._package_dirs():
            dir_name = directory.parent.name
            label = f'{dir_name}-{directory.name}'
            try:
                manifest = loads((directory / MANIFEST).read_text('utf-8'))
            except (OSError, PackageError) as error:
                if wanted is None or dir_name in wanted:
                    results[label] = [f'manifest: {error}']
                    seen.add(dir_name)
                continue
            if wanted is not None and dir_name not in wanted and manifest.name not in wanted:
                continue
            seen.add(dir_name)
            seen.add(manifest.name)
            if (manifest.name, manifest.version) != (dir_name, directory.name):
                results[label] = [f'directory holds {manifest.stem}']
                continue
            results[manifest.stem] = _check_files(directory, manifest, on_file)
        if wanted is not None:
            for name in sorted(wanted - seen):
                results[name] = ['not installed']
        return results

    def remove(self, name: str) -> Installed:
        if self.find(name) is None:
            raise PackageError(f'{name} is not installed')
        with self.lock():
            current = self.find(name)
            if current is None:  # removed meanwhile, by the process that held the lock
                raise PackageError(f'{name} is not installed')
            if current.path.is_symlink() or current.path.parent.is_symlink():
                raise OSError(errno.ELOOP, 'Cannot call rmtree on a symbolic link', str(current.path))
            trash = work_directory(self.packages, 'removing', current.manifest.stem)
            os.rename(current.path, trash)
            _rmtree_readonly(trash)
            try:
                current.path.parent.rmdir()
            except OSError:
                pass
            return current


def _check_files(directory: pathlib.Path, manifest: Manifest, on_file: Optional[Callable[[str], None]]) -> list[str]:
    problems = []
    listed = {entry.path for entry in manifest.files}
    for entry in manifest.files:
        path = directory / entry.path
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            problems.append(f'{entry.path}: missing')
            continue
        if not stat.S_ISREG(mode):
            problems.append(f'{entry.path}: not a regular file')
            continue
        if on_file:
            on_file(entry.path)
        digest, size = sha256_file(path)
        if size != entry.size:
            problems.append(f'{entry.path}: size {size}, manifest {entry.size}')
        elif digest != entry.sha256:
            problems.append(f'{entry.path}: SHA-256 differs from the manifest')
    for path in sorted(directory.rglob('*')):
        relative = path.relative_to(directory).as_posix()
        if relative != MANIFEST and relative not in listed and (path.is_symlink() or not path.is_dir()):
            problems.append(f'{relative}: not in the manifest')
    return problems
