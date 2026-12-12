"""Where a worker finds its data: under one root, or in the directory of each data package (phase 4 plan, slice 9;
design 0003, sections 2 and 5). The standard library only.

A scientific root holds every data file at a root-relative path (``results/v2/current_multiregion_bank.json``,
``results/v2/heads/<id>/scalp.npz``, ``data/external/...``). An installed data package holds its files at the same
paths under its own directory (``<data dir>/packages/<name>/<version>/``). ``DataFiles`` is a root together with
the directory of each package the service gave: where a reader wrote ``root / relative`` for a plain root, the same
expression on a ``DataFiles`` is the file in the package that holds it, and otherwise the file under the root.

Which package a relative path belongs to is read from the path, by the rule the packages are built by
(``eeglayoutlab.data.catalog``):

- ``results/v2/heads/<id>/...`` is of ``head-<id>``;
- ``results/v2/current_scalp_node_table.json`` and ``results/v2/scalp_node_table/...`` are of ``scalp-node-table``;
- ``results/v2/scalp_node_table_scenarios/<scenario>/...`` is of ``scalp-node-table-<scenario>``;
- any other path is of ``base`` when the directory given for ``base`` has a file there, and of the root when it
  has none or has a directory: the configurations, the model inputs of the interface, and everything a worker
  writes (the records, the forward caches, the bank's mapped copy) are under the root. A directory is never taken
  from ``base``, so nothing is written into the package.

A package whose directory was not given is read under the root, so a ``DataFiles`` without directories reads what
the plain root reads. A worker never looks for a package: the service says where each one is
(``from_environment``), and names it in the key by its content.

Every reader takes a plain root (a ``str`` or a path) or a ``DataFiles``. The functions below do for either what
the ``pathlib`` expressions did for a plain root: ``resolved(root)`` for ``Path(root).resolve()``,
``relative(root, path)`` for ``path.relative_to(root)``, ``inside(root, path)`` for ``path.is_relative_to(root)``,
``plain(root)`` for the root itself, where a worker writes. A ``DataFiles`` is no path (it has no ``__fspath__``),
so a reader that was not written for it fails at once instead of reading under the root.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Optional, Union

__all__ = ['ENVIRONMENT', 'BASE', 'NOMINAL', 'DataFiles', 'package_of', 'from_environment', 'environment_value',
           'resolved', 'plain',
           'relative', 'inside', 'directory']

# The environment variable the service gives a worker: one line ``<package name>=<absolute directory>`` a package.
ENVIRONMENT = 'EEGLAYOUTLAB_DATA_PACKAGES'
BASE = 'base'
NOMINAL = 'scalp-node-table'
_HEADS = ('results', 'v2', 'heads')
_NOMINAL_POINTER = ('results', 'v2', 'current_scalp_node_table.json')
_NOMINAL_TABLES = ('results', 'v2', 'scalp_node_table')
_SCENARIOS = ('results', 'v2', 'scalp_node_table_scenarios')

Root = Union[str, 'os.PathLike[str]', 'DataFiles']


def package_of(relative_path: Any) -> str:
    """The package a root-relative path belongs to (the module's rule); ``base`` for every path that is of no head
    and of no table."""
    parts = PurePosixPath(str(relative_path).replace(os.sep, '/')).parts
    if parts[:3] == _HEADS and len(parts) > 3:
        return f'head-{parts[3]}'
    if parts[:3] == _NOMINAL_POINTER or parts[:3] == _NOMINAL_TABLES:
        return NOMINAL
    if parts[:3] == _SCENARIOS and len(parts) > 3:
        return f'{NOMINAL}-{parts[3]}'
    return BASE


def _is_file(path: Path) -> bool:
    """Whether something that is not a directory is at ``path`` (a link counts, whatever it leads to)."""
    return os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path))


class DataFiles:
    """A root and the directory of each data package that is not read under it (the module's text). ``root`` and
    the directories are absolute, resolved paths."""

    def __init__(self, root: Union[str, 'os.PathLike[str]'], packages: Optional[Mapping[str, Any]] = None):
        self.root = Path(root).resolve()
        self.packages = {str(name): Path(path).resolve() for name, path in (packages or {}).items()}

    def directory(self, package: str) -> Path:
        """The directory that holds package ``package`` at its root-relative paths: the one given, else the root."""
        return self.packages.get(package, self.root)

    def at(self, relative_path: Any) -> Path:
        """The file at the root-relative path ``relative_path``; an absolute path is itself, as ``root / path``
        gives it for a plain root."""
        relative_path = Path(relative_path)
        if relative_path.is_absolute():
            return relative_path
        # The package is read off the path as it is after ``.`` and ``..`` are taken out, as the service reads it.
        normal = os.path.normpath(relative_path.as_posix())
        package = BASE if normal == '.' else package_of(normal)
        directory = self.packages.get(package)
        if directory is None:
            return self.root / relative_path
        if package != BASE or _is_file(directory / relative_path):
            return directory / relative_path
        return self.root / relative_path

    __truediv__ = at

    def resolve(self) -> 'DataFiles':
        return self

    def directories(self) -> list[Path]:
        """The root, then the directories of the packages, each once."""
        found = [self.root]
        for path in self.packages.values():
            if path not in found:
                found.append(path)
        return found

    def relative(self, path: Any) -> PurePosixPath:
        """The root-relative path of ``path``, which is under the directory of a package or under the root;
        ``ValueError`` when it is under neither, as ``Path.relative_to`` raises."""
        path = Path(path)
        for base in sorted(self.directories(), key=lambda item: -len(item.parts)):
            if path.is_relative_to(base):
                return PurePosixPath(path.relative_to(base).as_posix())
        raise ValueError(f'{str(path)!r} is not under the root or a data package')

    def inside(self, path: Any) -> bool:
        return any(Path(path).is_relative_to(base) for base in self.directories())

    def __repr__(self) -> str:
        return f'DataFiles({str(self.root)!r}, {({name: str(path) for name, path in self.packages.items()})!r})'


def from_environment(root: Root, environ: Optional[Mapping[str, str]] = None) -> Root:
    """``root`` as the worker was started with it: itself when the service gave no package directories
    (``ENVIRONMENT`` is not set or empty), else a ``DataFiles`` of ``root`` with them. The variable holds one line
    ``<package name>=<absolute directory>`` a package (a name has no ``=``); anything else is a ``ValueError``."""
    if isinstance(root, DataFiles):
        return root
    text = (os.environ if environ is None else environ).get(ENVIRONMENT, '')
    if not text:
        return root
    packages: dict[str, str] = {}
    for line in text.split('\n'):
        name, separator, path = line.partition('=')
        if not name or not separator or not os.path.isabs(path) or name in packages:
            raise ValueError(f'{ENVIRONMENT} must hold one line <package name>=<absolute directory> a package')
        packages[name] = path
    return DataFiles(root, packages)


def environment_value(packages: Mapping[str, Any]) -> str:
    """The value of ``ENVIRONMENT`` for ``{package name: directory}``, by name."""
    return '\n'.join(f'{name}={os.fspath(packages[name])}' for name in sorted(packages))


def resolved(root: Root) -> Any:
    """``Path(root).resolve()`` for a plain root; a ``DataFiles`` is itself."""
    return root if isinstance(root, DataFiles) else Path(root).resolve()


def plain(root: Root) -> Path:
    """The root itself, resolved: where a worker writes, and where the code tree and the configurations are."""
    return root.root if isinstance(root, DataFiles) else Path(root).resolve()


def relative(root: Root, path: Any) -> PurePosixPath:
    """``path.relative_to(root)``, also for a file in the directory of a package."""
    if isinstance(root, DataFiles):
        return root.relative(path)
    return PurePosixPath(Path(path).relative_to(root).as_posix())


def inside(root: Root, path: Any) -> bool:
    """``path.is_relative_to(root)``, also for a file in the directory of a package."""
    return root.inside(path) if isinstance(root, DataFiles) else Path(path).is_relative_to(root)


def directory(root: Root, package: str) -> Path:
    """The directory that holds ``package`` at its root-relative paths, for a reader of one package that takes a
    plain root (``head_package``, ``surface_admissibility``): the package's own, else the root."""
    return root.directory(package) if isinstance(root, DataFiles) else Path(root)
