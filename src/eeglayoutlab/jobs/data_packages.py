"""The data packages a request uses, named and identified by their content (phase 4 plan, slice 9, step 1; design
0003, section 2). Nothing builds an identity with this module yet.

A key of 1.0 names its data as ``{package name: content_sha256}``. This module gives the two halves:

- **The names.** ``BASE``, ``NOMINAL_TABLE``, ``scenario_table(scenario)`` (``scalp-node-table-<scenario>``) and
  ``head(head_id)`` (``head-<id>``). A personal head's id is ``personal-`` and 12 hexadecimal digits, so its
  package reads ``head-personal-<12 digits>``; no published head has such an id, because the service reads every
  head of that form from the workspace (``jobs.personal_heads.is_personal``).
- **The identification.** ``from_root(root, name)`` and ``from_store(data_dir, name)`` give a ``PackageIdentity``:
  the package's ``content_sha256``, its files with their sizes and SHA-256, and the directory that holds them at
  their root-relative paths.

One formula, two places (the plan's decision 3). The digest is the manifest's own
(``eeglayoutlab.data.manifest.content_sha256``: the SHA-256 of the sorted lines ``<sha256> <size> <path>``), so a
root that holds the published bytes, the installed package and the published manifest give one value, and a version
label is no part of it.

- **From a root** (a checkout's or a composed scientific root; for a personal head, its folder
  ``W/heads/<id>``, which holds the head at the paths a root does): the files that the catalog's rule names for the
  package (``eeglayoutlab.data.catalog.package_files``, the rule ``eeglayoutlab data build`` publishes by), each
  hashed as it is found. Nothing is compared with what a pointer or a ``package.json`` records of another file:
  a bank or a head built locally gets the digest of what it is, and the checks of consistency stay with the
  identity that reads those files.
- **From the store** (``<data dir>/packages/<name>/<version>/``): the installed manifest, after
  ``Store.verify([name])``, the code of ``eeglayoutlab data verify NAME``, has found every file with the size and
  SHA-256 the manifest gives and no file the manifest does not list.

Absent or refused. A request can do without one package, the nominal scalp-node table: today's identity adds its
rows "when the pointer exists" (``jobs.identity.design_context``), and new coordinates are then solved by FEM. So
``OPTIONAL`` holds that name alone, and for it "not there" is the answer ``None``: no pointer
``results/v2/current_scalp_node_table.json`` in a root, no directory ``packages/scalp-node-table/<version>`` in the
store. A nominal table that is there in part is refused like any other. Every other package is named because a
request needs it, so whatever keeps it from being identified is a ``DataPackageError`` (an ``IdentityError``) that
says which package and what is wrong: no ``data/manifest.json`` for ``base``, no pointer for a scenario's table, a
file of a head that is not there (``missing`` holds the paths), a file that is a link or changes while it is read,
an installed package that ``verify`` finds a problem with.

The memo. Hashing a table reads 1.4 GB, so a ``PackageIdentities`` remembers each package it identified by the real
path of its root (or of its installed directory) and by the stamp of every file the answer depends on: device,
inode, size, modification time and change time in nanoseconds (``integrity._stamp``, the stamp ``InputIntegrity``
keeps for single files; the change time tells a file rewritten under its old modification time). In a root those
files are the package's own and the ones that decide which they are (``catalog.defining_files``:
``data/manifest.json`` for ``base``, and that a head has no ``stages.json``); in the store they are everything
under the installed directory, so a file added there is seen. While every stamp is what it was, the answer is given
again and no file is opened; otherwise the package is read again as the first time: another digest from a root, a
refusal from the store. Each stamp is taken before its file is read and compared after, and a file that changed
meanwhile is refused. An absent package and a refusal are not remembered. One lock a package: of two threads that
ask at once, one reads and the other is given its answer. Nothing is dropped from the memo but by a new reading
of the same package; it holds a few hundred bytes a file. ``IDENTITIES`` is the process's own, which ``from_root``
and ``from_store`` use.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import pathlib
import threading
from typing import Any, Optional, Union

from ..adapters import resources
from ..data import catalog
from ..data.manifest import FileEntry, PackageError, content_sha256, loads, sha256_file
from ..data.store import MANIFEST, Store, data_dir
from . import nodepath
from .identity import IdentityError
from .integrity import _stamp

__all__ = ['BASE', 'NOMINAL_TABLE', 'OPTIONAL', 'scenario_table', 'head', 'DataPackageError', 'PackageIdentity',
           'PackageIdentities', 'IDENTITIES', 'from_root', 'from_store', 'Locations', 'locations', 'marker', 'path']

BASE = catalog.BASE
NOMINAL_TABLE = catalog.NOMINAL
# The packages a request can do without: "not there" is an answer for them, not a refusal.
OPTIONAL = (NOMINAL_TABLE,)

# Messages. The first two are those of today's identity for the same values (``jobs.identity``); a ``{1}`` that is
# not a path is the line of the data commands (``eeglayoutlab.data``), which speak English.
SCENARIO_NAME = '电导率情景名称无效'
HEAD_ID = '头模编号无效'
NAME = '数据包名称无效：{0}'
INCOMPLETE = '数据包 {0} 不完整：缺少 {1}'
INVALID = '数据包 {0} 无法识别：{1}'
SHAPE = '{0} 的格式无效'
UNREADABLE = '数据包 {0} 无法读取：{1}'
CHANGING = '数据包 {0} 的文件正在变化：{1}'
NOT_INSTALLED = '数据包 {0} 尚未安装'
SEVERAL = '数据包 {0} 安装了多个版本（{1}），只能保留一个'
DAMAGED = '数据包 {0} 的已安装文件与其清单不符：{1}；可运行 eeglayoutlab data verify {0} 查看'
MORE = '（共 {0} 项）'
# For the identities (``jobs.identity.DataRules``): a pointer of the package, or a file that names another, names a
# file the package does not hold; and a package whose rows were read is no longer there.
OUTSIDE = '数据包 {0} 不含其指针所指的文件：{1}'
NOT_THERE = '数据包 {0} 已不在原处'

PathLike = Union[str, 'os.PathLike[str]']
# What ``_seen`` gives for one path: a file's stamp, or ``None`` where nothing is.
Seen = Optional[tuple]


class DataPackageError(IdentityError):
    """A data package that cannot be identified. ``package`` is its name and ``missing`` the root-relative paths of
    the files that are not there, when that is the reason (empty otherwise)."""

    def __init__(self, message: str, package: Any, missing: tuple[str, ...] = ()):
        super().__init__(message)
        self.package = package
        self.missing = tuple(missing)


@dataclass(frozen=True)
class PackageIdentity:
    """A package as it was found. ``content_sha256`` is what a key names; ``files`` are its files in the order of
    its manifest, each with its root-relative path, size and SHA-256; ``directory`` is the real path of the
    directory that holds them at those paths (the root, a personal head's folder, or the installed directory), and
    ``source`` is ``'root'`` or ``'store'``."""

    name: str
    content_sha256: str
    files: tuple[FileEntry, ...]
    directory: str
    source: str

    def digests(self) -> dict[str, str]:
        """``{root-relative path: sha256}`` of the files."""
        return {entry.path: entry.sha256 for entry in self.files}


def scenario_table(scenario: Any) -> str:
    """The package of a conductivity scenario's table, ``scalp-node-table-<scenario>``; a value that is no scenario
    name is refused with today's message."""
    if not isinstance(scenario, str) or not catalog.SCENARIO.fullmatch(scenario):
        raise IdentityError(SCENARIO_NAME)
    return catalog.scenario_name(scenario)


def head(head_id: Any) -> str:
    """The package of a head, ``head-<id>``: for a personal head, ``head-personal-<12 hexadecimal digits>``. A value
    that is no head id is refused with today's message."""
    if not isinstance(head_id, str) or not catalog.HEAD_ID.fullmatch(head_id):
        raise IdentityError(HEAD_ID)
    return catalog.head_name(head_id)


def _named(name: Any) -> None:
    try:
        catalog.parse_name(name)
    except PackageError:
        raise DataPackageError(NAME.format(name), name) from None


def _seen(path: str) -> Seen:
    """The stamp of the file at ``path``, a link followed to what it leads to (the list of the bundle may be one,
    and its bytes are there); ``None`` when nothing can be seen."""
    try:
        return _stamp(os.stat(path))
    except OSError:
        return None


def _tree(directory: str) -> dict[str, Seen]:
    """``{relative path: stamp}`` of everything under ``directory`` that is not a directory. A link is an entry
    whatever it leads to, and is not gone into."""
    found: dict[str, Seen] = {}
    pending = [directory]
    while pending:
        current = pending.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                else:
                    found[entry.path[len(directory) + 1:]] = _seen(entry.path)
    return found


class PackageIdentities:
    """Identifies packages and remembers them (see the module). Safe to call from several threads."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[tuple, threading.Lock] = {}
        # {key: (what was seen, the identity)}; in a root what was seen is {root-relative path: stamp}, in the store
        # (the installed directory, its tree). A key is read and written under its own lock.
        self._known: dict[tuple, tuple[Any, PackageIdentity]] = {}

    def _lock(self, key: tuple) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def from_root(self, root: PathLike, name: str) -> Optional[PackageIdentity]:
        """Package ``name`` as ``root`` holds it; ``None`` for a package of ``OPTIONAL`` whose pointer is not there.
        ``root`` is a scientific root, or for a personal head (``head(id)``) the head's folder. Raises
        ``DataPackageError``."""
        _named(name)
        directory = os.path.realpath(os.fspath(root))
        key = ('root', directory, name)
        with self._lock(key):
            known = self._known.get(key)
            if known is not None and all(_seen(os.path.join(directory, path)) == seen
                                         for path, seen in known[0].items()):
                return known[1]
            self._known.pop(key, None)
            seen, identity = self._read_root(directory, name)
            if identity is not None:
                self._known[key] = (seen, identity)
            return identity

    def _read_root(self, directory: str, name: str) -> tuple[dict[str, Seen], Optional[PackageIdentity]]:
        root = pathlib.Path(directory)
        defining = catalog.defining_files(name)
        seen: dict[str, Seen] = {path: _seen(os.path.join(directory, path)) for path in defining}

        def changing(path: str) -> DataPackageError:
            return DataPackageError(CHANGING.format(name, path), name)

        def digest(file: pathlib.Path) -> tuple[str, int]:
            path = file.relative_to(root).as_posix()
            before = _stamp(os.stat(file))
            value, size = sha256_file(file)
            if _stamp(os.stat(file)) != before or seen.setdefault(path, before) != before:
                raise changing(path)
            return value, size

        try:
            try:
                paths = catalog.package_files(root, name)
            except (AttributeError, KeyError, TypeError):
                # The catalog reads a list of another shape as far as its first absent member.
                raise PackageError(SHAPE.format(defining[0])) from None
            files = catalog.hash_files(root, paths, digest=digest)
        except catalog.MissingFile as error:
            if name in OPTIONAL and error.paths == tuple(defining[:1]):
                return seen, None
            raise DataPackageError(INCOMPLETE.format(name, '、'.join(error.paths)), name, error.paths) from None
        except PackageError as error:
            raise DataPackageError(INVALID.format(name, error), name) from None
        except OSError as error:
            raise DataPackageError(UNREADABLE.format(name, f'{error.filename or directory}: {error.strerror}'),
                                   name) from None
        for path in defining:
            if _seen(os.path.join(directory, path)) != seen[path]:
                raise changing(path)
        return seen, PackageIdentity(name, content_sha256(files), files, directory, 'root')

    def from_store(self, data_dir: PathLike, name: str) -> Optional[PackageIdentity]:
        """Package ``name`` as it is installed under ``data_dir`` (``eeglayoutlab.data.store.data_dir()``), checked
        as ``eeglayoutlab data verify`` checks it; ``None`` for a package of ``OPTIONAL`` that is not installed.
        Raises ``DataPackageError``."""
        _named(name)
        store = Store(pathlib.Path(os.path.realpath(os.fspath(data_dir))))
        key = ('store', str(store.packages), name)
        with self._lock(key):
            directories = store.directories(name)
            if not directories:
                self._known.pop(key, None)
                if name in OPTIONAL:
                    return None
                raise DataPackageError(NOT_INSTALLED.format(name), name)
            if len(directories) > 1:
                raise DataPackageError(SEVERAL.format(name, '、'.join(item.name for item in directories)), name)
            directory = os.path.realpath(directories[0])
            try:
                seen = (directory, _tree(directory))
                known = self._known.get(key)
                if known is not None and known[0] == seen:
                    return known[1]
                self._known.pop(key, None)
                # The checks of ``eeglayoutlab data verify NAME``: the manifest can be read and is this directory's,
                # every file has its size and SHA-256, and no other file is there.
                problems = [f'{label}: {problem}' for label, found in store.verify([name]).items() for problem in found]
                if problems:
                    more = MORE.format(len(problems)) if len(problems) > 1 else ''
                    raise DataPackageError(DAMAGED.format(name, problems[0] + more), name)
                manifest = loads((directories[0] / MANIFEST).read_text('utf-8'))
                if (directory, _tree(directory)) != seen:
                    raise DataPackageError(CHANGING.format(name, directory), name)
            except PackageError as error:
                raise DataPackageError(INVALID.format(name, error), name) from None
            except OSError as error:
                raise DataPackageError(UNREADABLE.format(name, f'{error.filename or directory}: {error.strerror}'),
                                       name) from None
            identity = PackageIdentity(name, manifest.content_sha256, manifest.files, directory, 'store')
            self._known[key] = (seen, identity)
            return identity


# The memo of the process.
IDENTITIES = PackageIdentities()


def from_root(root: PathLike, name: str) -> Optional[PackageIdentity]:
    """``IDENTITIES.from_root``."""
    return IDENTITIES.from_root(root, name)


def from_store(data_dir: PathLike, name: str) -> Optional[PackageIdentity]:
    """``IDENTITIES.from_store``."""
    return IDENTITIES.from_store(data_dir, name)


# --- Where a package is (step 5) ----------------------------------------------------------------------------------

# What the service tells a worker, and the rule a worker reads a path by, are those of
# ``eeglayoutlab.adapters.data_files``, which the task system does not import (a worker's module is code of keys):
# the variable's name and form and the rule are written here again, and a test holds the two together.
WORKER_ENVIRONMENT = 'EEGLAYOUTLAB_DATA_PACKAGES'
RESULTS_ENVIRONMENT = 'EEGLAYOUTLAB_RESULTS'  # the records' directory (``adapters.data_files.RESULTS``)
CACHE_ENVIRONMENT = 'EEGLAYOUTLAB_CACHE'      # the worker caches' directory (``adapters.data_files.CACHE``)


def package_of(relative: str) -> str:
    """The package the root-relative path ``relative`` belongs to: a head's, a table's, a scenario's table by its
    place, else ``base`` (``adapters.data_files.package_of``)."""
    parts = pathlib.PurePosixPath(relative).parts
    if parts[:3] == ('results', 'v2', 'heads') and len(parts) > 3:
        return catalog.head_name(parts[3])
    if parts[:3] in (('results', 'v2', 'current_scalp_node_table.json'), ('results', 'v2', 'scalp_node_table')):
        return NOMINAL_TABLE
    if parts[:3] == ('results', 'v2', 'scalp_node_table_scenarios') and len(parts) > 3:
        return catalog.scenario_name(parts[3])
    return BASE


def worker_environment(packages: dict[str, str]) -> str:
    """The value of ``WORKER_ENVIRONMENT`` for ``{package name: directory}``: one line ``<name>=<directory>`` a
    package, by name (``adapters.data_files.environment_value``)."""
    return '\n'.join(f'{name}={packages[name]}' for name in sorted(packages))


def marker(name: str) -> str:
    """The file of package ``name`` whose presence under a root says the root holds the package: the bank pointer
    for ``base`` (the list ``data/manifest.json`` is a file of the code tree, there without the data), the pointer
    of a table, a head's ``package.json``."""
    kind, argument = catalog.parse_name(name)
    if kind == 'base':
        return 'results/v2/current_multiregion_bank.json'
    if kind == 'scalp-node-table':
        return catalog.NOMINAL_POINTER
    if kind == 'conductivity-scenario-table':
        return catalog.scenario_pointer(argument)
    return f'{catalog.head_directory(argument)}/package.json'


class Locations:
    """Where the data packages of a scientific root are (the plan's decision 7). A checkout, and any root given by
    hand, takes a package from the root when the root holds it (``marker``), else from the store; the installed
    form takes the store alone, since its root is the code's. A package that is in neither is looked for under the
    root, where reading it fails as it always did.

    ``path(relative)`` is where the service reads the file at a root-relative path, by the rule a worker reads it
    (``adapters.data_files``): in the directory of its package, and for a path of ``base`` that the base directory
    does not hold (a configuration, a record) under the root. ``worker_packages()`` is what a worker is told."""

    def __init__(self, root: str, store_directory: Optional[PathLike] = None, installed: bool = False):
        self.root = root
        self.installed = installed
        self.store = Store(pathlib.Path(os.path.realpath(os.fspath(store_directory if store_directory is not None
                                                                   else data_dir()))))

    def _installed(self, name: str) -> Optional[str]:
        """The installed directory of ``name`` when there is exactly one; ``None`` when there is none, and when
        there are several: no version is chosen, a read then fails under the root, and ``identify`` refuses."""
        try:
            found = self.store.directories(name)
        except OSError:  # a store that cannot be listed has no package to read; ``identify`` says why
            return None
        return os.path.realpath(found[0]) if len(found) == 1 else None

    def in_root(self, name: str) -> bool:
        return not self.installed and os.path.lexists(nodepath.join(self.root, marker(name)))

    def directory(self, name: str) -> str:
        """The directory that holds package ``name`` at its root-relative paths: the root, or its installed
        directory."""
        if self.in_root(name):
            return self.root
        return self._installed(name) or self.root

    def base_of(self, relative: Any) -> str:
        """The directory the file at ``relative`` is under: the package's resources for one of them (the checkout's
        path of a configuration or a model input, phase 4 slice 13: ``adapters.resources``), else the root, or the
        installed directory of its package. A value that is not a relative string is of the root, as before."""
        if not isinstance(relative, str) or not relative or nodepath.is_absolute(relative):
            return self.root
        if os.path.normpath(relative) in resources.RESOURCES:
            base = resources.base(self.root)  # the root itself under the frozen Node rules
            return base if base == self.root else os.path.realpath(base)
        try:
            normal = os.path.normpath(relative)
            name = BASE if normal == '.' else package_of(normal)
            catalog.parse_name(name)
        except (PackageError, ValueError):
            return self.root
        directory = self.directory(name)
        if directory != self.root and name == BASE:
            # A path of base is the package's only where the package has a file: never a directory (a worker
            # writes its caches and records under the root), and not what the package does not hold.
            there = os.path.join(directory, relative)
            if not os.path.lexists(there) or (os.path.isdir(there) and not os.path.islink(there)):
                return self.root
        return directory

    def path(self, relative: Any) -> str:
        """The absolute path of the file at ``relative``: ``join(base_of(relative), relative)``."""
        return nodepath.join(self.base_of(relative), relative)

    def identify(self, name: str) -> Optional[PackageIdentity]:
        """Package ``name`` where it is: ``from_root`` or ``from_store``."""
        if self.in_root(name):
            return IDENTITIES.from_root(self.root, name)
        try:
            installed = self.store.directories(name)
        except OSError as error:
            raise DataPackageError(UNREADABLE.format(name, f'{error.filename or self.store.packages}: '
                                                           f'{error.strerror}'), name) from None
        if not installed:
            return IDENTITIES.from_root(self.root, name)
        return IDENTITIES.from_store(self.store.root, name)

    def names(self) -> list[str]:
        """The names of the installed packages, sorted."""
        packages = self.store.packages
        try:
            return sorted(entry.name for entry in os.scandir(packages) if entry.is_dir())
        except OSError:
            return []

    def worker_packages(self) -> dict[str, str]:
        """``{package name: directory}`` of the installed packages a worker reads from the store: every one the
        root does not hold."""
        found = {}
        for name in self.names():
            try:
                catalog.parse_name(name)
            except PackageError:
                continue
            directory = self._installed(name)
            if directory is not None and not self.in_root(name):
                found[name] = directory
        return found

    def heads(self) -> list[str]:
        """The ids of the installed heads the root does not hold."""
        return [name[len('head-'):] for name in self.worker_packages() if name.startswith('head-')]


def path(root: str, relative: Any) -> str:
    """``locations(root).path(relative)``: where the service reads the file at a root-relative path."""
    return locations(root).path(relative)


_INSTALLED: dict[str, bool] = {}


def locations(root: str, store_directory: Optional[PathLike] = None) -> Locations:
    """The ``Locations`` of ``root`` in this process: the store ``store_directory``, else that of
    ``EEGLAYOUTLAB_DATA_DIR`` or the platform's data directory, read now, and whether ``root`` is the installed
    root, decided once a root."""
    from .runtime import installed_form  # here: runtime is imported by the modules this one serves

    if root not in _INSTALLED:
        _INSTALLED[root] = installed_form(root)
    return Locations(root, store_directory, _INSTALLED[root])

