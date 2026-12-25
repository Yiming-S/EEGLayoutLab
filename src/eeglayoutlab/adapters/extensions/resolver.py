"""What a plugin runs, distribution by distribution, read from the installed files of the interpreter that runs it
(design 0006, section 5; plan 0006, slice 3). From it ``identity`` forms the plugin's entry of an identity's
``extensions`` member.

``resolve(distribution, group, name)`` takes the entry point ``name`` of the group ``eeglayoutlab.<group>`` that the
installed distribution ``distribution`` declares and gives a ``Resolution``: the plugin's modules and resources and
their digests, every import its code makes and what each is, the distributions it depends on, and what it refuses
or finds, each naming the file and the line. ``Resolution.resolved()`` is what the files give of the plugin's entry
(``identity.resolved``) when nothing is refused, and ``Resolution.entry(declaration_sha256)`` the entry, with the digest
of the declaration the loaded class gives (``identity.entry``; the probe and the runner of plugins read it). Nothing of
the plugin is imported or run: a module is found with ``importlib.util.find_spec``, a module of a
package with the package's search locations and the finders of ``sys.meta_path`` (so that the package's
``__init__`` does not run), and its source is read. What the reading sees is what the running interpreter would
import, so the resolver runs in the interpreter that computes (a probe started as a worker, slice 5; the conformance
kit, in the author's own). The distributions, their files and their values are ``installed``'s.

**The plugin's code.** From the entry point's module, the resolver follows what the plugin's own modules import, at
module level or in a function or a class:

- ``import a.b`` and ``from a import b``, absolute or relative; every package above a module imported (``a`` of
  ``a.b.c``, whatever owns ``c``), since its ``__init__`` runs, so a package file of the plugin's is in ``code``;
- ``importlib.import_module`` and ``__import__`` with literal arguments, by Python's rules: a relative name against a
  literal package or the module's own, ``__import__``'s ``fromlist`` (its names that are submodules are imported, and
  ``*`` is a star import) and ``level`` (against ``globals()``, the module's own package); the reading of
  ``import_reading.by_name``, which ``workers/closure.py`` reads the project's code by;
- the anchors of ``importlib.resources`` (``files``, ``read_text`` and the others), ``importlib_resources``,
  ``pkgutil.get_data`` and ``pkg_resources``'s ``resource_*``: a literal anchor is imported, so it is followed as an
  import (the plugin's own module is in ``code``, another distribution's enters ``distributions``); the module's own
  name (``__name__``, ``__package__``) is the module itself; any other anchor is a finding (``resource_anchor``), or
  a refusal when the plugin declares resources, whose reading it may bypass.

A module is the plugin's own when the plugin's distribution owns its file; its file must then be Python source at
its module's path below the directory it is imported from, at most ``installed.SOURCE_LIMIT`` bytes; it is read once,
and its digest, its imports and its declarations come from the same bytes. The resources a module declares
(``RESOURCES``, read by ``import_reading.declarations``, strictly: a tuple of string literals, or one, and no other
binding of the name) are regular files really inside the module's package directory (a link out of it is refused),
owned by the plugin's distribution; they are hashed as they are read, in pieces.

**The classification** of every module an import names (``KINDS``):

================ ========================================================= =========================================
kind             what                                                      in the entry
================ ========================================================= =========================================
``own``          a module of the plugin's distribution                     ``code``, followed
``namespace``    a namespace package (no file); the plugin's own may not   nothing
                 share one with another distribution
``stdlib``       the standard library: built in, frozen, or a file below   nothing
                 its directories (outside their ``site-packages``) that
                 no distribution's file list holds
``host``         ``eeglayoutlab.plugins``, the public interface            nothing: the worker's own code identity
``runtime``      a module of a distribution the runtime member names       nothing: the identity's ``runtime``
                 (``runtime_identity.DISTRIBUTIONS`` and
                 ``FEM_DISTRIBUTIONS``, since an evaluation's runtime
                 holds both)
``distribution`` a module of another installed distribution              ``distributions``, with its requirements
``missing``      a module the import system does not find, imported in a   nothing; ``missing`` lists it, for the
                 ``try`` whose handler catches ``ImportError`` (or under   freshness of an identity
                 ``if TYPE_CHECKING:``): optional, and it runs nothing;
                 so is a name an optional ``from`` takes from a package
                 of the plugin's or of a distribution that is no module
                 there (``from . import _fast``)
================ ========================================================= =========================================

**Refusals** (``REFUSALS``): the entry is not formed, and each names the place it was found.

- ``not_installed``: no distribution of that name on the import path.
- ``no_file_list``: the plugin's distribution has no file list and no source roots (an ``.egg-info`` without
  ``SOURCES.txt`` or ``top_level.txt``), or a module no list holds sits beside such a distribution.
- ``entry_point``: the distribution declares no entry point of that group and name, or two, or its entry points
  cannot be read; its target is not ``module:attribute`` in ASCII identifiers, or has extras; or its module is not
  the distribution's own.
- ``host``: an import of a module of ``eeglayoutlab`` other than ``eeglayoutlab.plugins`` (its kit included), or of a
  module of the host's distribution.
- ``missing_module``: a module that an import names and the import system does not find, outside a ``try`` that
  catches ``ImportError``.
- ``reserved_name``: a module under a top-level name of the standard library, of a distribution of the runtime or of
  the host's, that is not theirs (a plugin's own ``numpy/``, a ``json.py`` ahead of the standard library's).
- ``unowned`` and ``two_owners``: a module or resource file that no distribution owns, or that two own.
- ``shadowed``: a file of an installation of a distribution that an earlier one of the same name hides.
- ``shared_namespace``: a namespace package of the plugin that another distribution has files in too.
- ``compiled``: a module of the plugin that is not Python source (an extension module, bytecode without source);
  compiled code comes in distributions of its own.
- ``layout``: what the reading cannot map: a module not at its path below its import directory (a renamed package
  directory, an archive, a loader of its own), a module or resource name outside ASCII, resources declared by a
  module outside a package, a finder that fails.
- ``syntax``: a module of the plugin that is not UTF-8 Python source.
- ``too_large``: a module of the plugin larger than ``installed.SOURCE_LIMIT``.
- ``vanished``: a file that is gone, or cannot be read, while it is read.
- ``computed_import``: ``import_module`` or ``__import__`` with a name, a package, a ``fromlist`` or a ``level``
  computed at run time.
- ``aliased_import``: a function that imports or finds a module or reads a package's resources (``import_module``,
  ``__import__``, ``importlib.util``'s ``find_spec`` and ``*spec*``, the resource anchors) used other than by a call
  of it (``load = importlib.import_module``, ``getattr(importlib, 'import_module')``, passed as an argument), or one
  of the modules that hold them (``importlib``, ``importlib.util``, ``importlib.resources``, ``builtins``) used other
  than by its attributes (``getattr`` of a literal attribute that is none of those functions excepted). A name an
  import binds to it (``from importlib import import_module as load``) is called directly.
- ``star_import``: ``from <a module of the plugin> import *`` (or ``fromlist`` ``*``), whose ``__all__`` may name
  modules.
- ``relative_import``: a relative import beyond the top-level package.
- ``path_change``: code of the plugin that changes, or may change, where modules are imported from or which module
  an import gives: an assignment to or a change of ``__path__``, ``pkgutil.extend_path``, ``site.addsitedir``; any use
  of ``sys.path``, ``sys.meta_path``, ``sys.path_hooks``, ``sys.path_importer_cache`` or ``sys.modules`` other than a
  read the reading can tell (an item, ``in``, ``get``, ``keys`` and the like, ``len`` or ``list`` of it, a loop over
  it): ``search = sys.path`` is refused, as is ``sys`` itself used other than by its attributes.
- ``resources``: a ``RESOURCES`` the reading refuses, a declared resource that is not a regular file of the plugin's
  inside its package, or a computed resource anchor in a plugin that declares resources.
- ``requirement``: a requirement in a distribution's metadata that is not PEP 508, whose marker cannot be evaluated,
  or which is in effect here and names a distribution that is not installed.
- ``metadata``: metadata that cannot be read (``installed.Unreadable``) of a distribution the plugin needs (its own,
  one it depends on, one that may own a file it imports), or that no entry can hold (``identity.check_entry``).

**Findings** (``FINDINGS``) are reported and the entry is still formed: the contract's diagnostics for cooperative
plugins (design 0006, P7), which the kit fails on and a probe reports. ``dynamic_code``: a call of the built-in
``exec``, ``eval`` or ``compile``; ``loader_call``: a call that loads code from a path (``spec_from_file_location``,
``runpy.run_path``, a file loader, ``exec_module`` and the like); ``resource_anchor``: a resource anchor computed at
run time.

**Dependencies** (design 0006, "Dependencies", settled here). The graph starts at the plugin's distribution and at
every distribution whose module its code imports (``runtime`` and ``distribution``), and follows every requirement in
effect (``Requires-Dist``, an egg's ``requires.txt``):

- A requirement is in effect when its marker is true in the environment of the running interpreter
  (``packaging.markers.default_environment()``), evaluated once with ``extra`` empty and once with each extra its
  distribution is taken with; a requirement without a marker always is. A missing distribution it names is a
  ``requirement`` refusal; ``eeglayoutlab`` is the host's distribution, whatever its installed name.
- A distribution is taken with an extra only where a requirement names it (``dep[fast]``), however late in the graph
  (a cycle that names an extra of a distribution already read reads it again); the extras a user asked pip for are
  recorded nowhere, so the plugin's own are taken only where a requirement names them. Extra names are normalized
  (PEP 685).
- Every distribution reached enters ``distributions``, except the runtime's, the host's and the plugin's own, which
  are the identity's ``runtime``, the worker's code and the entry itself: their requirements are followed all the
  same, so a distribution that a runtime distribution requires and the runtime member does not name enters.
- Each enters with ``installed.Environment.value``: a conda record, ``files:<sha256>`` of the files of a distribution
  installed from a directory (editable or not) or an egg, ``sha256:<hash>`` of a local archive, ``vcs:<commit>``, the
  wheel's tag, ``pip``.

``allowed`` names every distribution reached: what the plugin's code may run, the runtime's included; the kit's audit
reads it.

**For the identity's freshness** (plan 0006, slice 5) a ``Resolution`` lists ``files``, every file whose bytes the
entry holds (the plugin's modules and resources, and every file a ``files:`` value of a dependency hashed), and each
link on the way to a module or a resource of the plugin's; ``directories``, those whose change can change the
resolution (the import path's, the plugin's packages' as imported and as they really are, those that hold such a
link, and those a ``files:`` value read, editable source roots among them); ``missing``, the optional imports not
found; and ``metadata``, the metadata of the plugin's distribution and of every distribution its requirements reach
(the runtime's and the host's included), and the conda records' directories.

**Bytecode.** The resolver reads sources and never bytecode. Whatever imports a plugin to run it, the kit's audit
here and the probe, the worker and the API of slices 5 and 7, does so with ``sys.pycache_prefix`` set to a fresh,
empty directory of its own, so that no bytecode cache beside the sources (``__pycache__``), stale or planted, runs in
place of what was hashed; the audit ignores the interpreter's own writes there.

Run as ``python -m eeglayoutlab.adapters.extensions.resolver DISTRIBUTION GROUP NAME [--json]``, it prints the report
(or its JSON document, written with ``identity``'s writer) and exits 0 when the entry is formed, 1 when it is refused.
"""
from __future__ import annotations

import argparse
import ast
import dataclasses
import hashlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import sys
import sysconfig
import types
from typing import Any, Iterable, Mapping, Optional, Sequence

from packaging.markers import InvalidMarker, UndefinedComparison, UndefinedEnvironmentName
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from .. import import_reading, runtime_identity
from . import identity, installed
from .installed import Environment, Installed, Unreadable

__all__ = ['GROUPS', 'KINDS', 'REFUSALS', 'FINDINGS', 'AUDIT_KINDS', 'RUNTIME', 'Refusal', 'Finding', 'Import',
           'Resolution', 'ResolutionError', 'Environment', 'resolve', 'audited', 'main']

# The entry-point groups, ``eeglayoutlab.<group>`` (``options.GROUPS``, which a test holds equal; this module does not
# import that one, which needs the service's schemas).
GROUPS = ('noise_models', 'metrics', 'coordinate_formats')
KINDS = ('own', 'namespace', 'stdlib', 'host', 'runtime', 'distribution', 'missing')
REFUSALS = ('not_installed', 'no_file_list', 'entry_point', 'host', 'missing_module', 'reserved_name', 'unowned',
            'two_owners', 'shadowed', 'shared_namespace', 'compiled', 'layout', 'syntax', 'too_large', 'vanished',
            'computed_import', 'aliased_import', 'star_import', 'relative_import', 'path_change', 'resources',
            'requirement', 'metadata')
FINDINGS = ('dynamic_code', 'loader_call', 'resource_anchor')
# What the kit's audit reports (``audited``).
AUDIT_KINDS = ('import', 'open', 'process', 'network', 'native', 'environment')

HOST = 'eeglayoutlab'
INTERFACE = 'eeglayoutlab.plugins'
# The distributions the runtime member of an evaluation's identity names, normalized.
RUNTIME = frozenset(canonicalize_name(name)
                    for name in (*runtime_identity.DISTRIBUTIONS, *runtime_identity.FEM_DISTRIBUTIONS))
# The host's package, and the modules of ``eeglayoutlab.plugins`` below the interface itself (the kit), which a plugin
# may not import.
_HOST_DIRECTORY = Path(__file__).resolve().parents[2]
_INTERFACE_DIRECTORY = _HOST_DIRECTORY / 'plugins'

_IMPORTERS = ('import_module', '__import__')
_DYNAMIC = ('exec', 'eval', 'compile')
_LOADERS = ('spec_from_file_location', 'spec_from_loader', 'module_from_spec', 'exec_module', 'load_module',
            'SourceFileLoader', 'SourcelessFileLoader', 'ExtensionFileLoader', 'run_path', 'run_module',
            'load_source', 'load_compiled', 'load_dynamic', 'load_package', 'zipimporter')
# The functions whose first argument (or the keyword named) is a package whose resources they read: its anchor.
_ANCHORS = {**{f'{package}.{function}': ('anchor', 'package')
               for package in ('importlib.resources', 'importlib_resources')
               for function in ('files', 'read_text', 'read_binary', 'open_text', 'open_binary', 'path', 'contents',
                                'is_resource')},
            'pkgutil.get_data': ('package',),
            **{f'pkg_resources.{function}': ('package_or_requirement',)
               for function in ('resource_filename', 'resource_string', 'resource_stream', 'resource_exists',
                                'resource_isdir', 'resource_listdir')}}
# What changes where modules are imported from, or which module an import gives (``path_change``): read only where a
# read can be told (``_READS``, ``_READING_CALLS``), else refused.
_PATH_LISTS = ('sys.path', 'sys.meta_path', 'sys.path_hooks', 'sys.path_importer_cache', 'sys.modules')
_PATH_CALLS = ('pkgutil.extend_path', 'site.addsitedir', 'site.addpackage', 'site.main')
_MUTATORS = ('append', 'extend', 'insert', 'remove', 'pop', 'clear', 'sort', 'reverse', 'update', 'setdefault',
             'popitem', '__setitem__', '__delitem__', '__iadd__')
_READS = ('get', 'keys', 'values', 'items', 'copy', 'index', 'count', '__contains__', '__getitem__', '__len__')
_READING_CALLS = ('len', 'list', 'tuple', 'sorted', 'set', 'frozenset', 'dict', 'enumerate', 'reversed', 'iter',
                  'str', 'repr', 'print', 'bool', 'any', 'all')
# The functions that import or find a module or read a package's resources, which a plugin calls directly or not at
# all (``aliased_import``), and the modules that hold them and the import path, which it uses by their attributes.
_GUARDED = frozenset({'importlib.import_module', 'importlib.__import__', '__import__', 'builtins.__import__',
                      *(f'importlib.util.{name}' for name in ('find_spec', 'spec_from_file_location',
                                                              'spec_from_loader', 'module_from_spec')),
                      *_ANCHORS})
_MODULES = {'sys': 'path_change', 'builtins': 'aliased_import', 'importlib': 'aliased_import',
            'importlib.util': 'aliased_import', 'importlib.resources': 'aliased_import',
            'importlib_resources': 'aliased_import'}
_CATCHING = ('ImportError', 'ModuleNotFoundError', 'Exception', 'BaseException')
_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*')
_TARGET = re.compile(r'([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*:\s*'
                     r'([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)')
_PLACE = re.compile(r'^(.*):(\d+): (.*)$', re.S)


# --- Values ----------------------------------------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Refusal:
    """Why the entry is not formed: ``code`` (of ``REFUSALS``), a message, and where (a file and its line, when the
    reason has one)."""
    code: str
    message: str
    file: Optional[str] = None
    line: Optional[int] = None

    def __str__(self) -> str:
        where = f'{self.file}:{self.line}: ' if self.file and self.line else f'{self.file}: ' if self.file else ''
        return f'{where}{self.message} ({self.code})'


@dataclasses.dataclass(frozen=True)
class Finding(Refusal):
    """A breach of the contract the resolver sees and reports (``FINDINGS``); the entry is still formed."""


@dataclasses.dataclass(frozen=True)
class Import:
    """A module the plugin's code imports: ``kind`` (of ``KINDS``), the distribution that owns it (for ``own``,
    ``runtime``, ``distribution`` and a namespace package with one owner), and the first place that imports it
    (``None`` for the entry point's module and the packages above it, which the metadata names)."""
    module: str
    kind: str
    distribution: Optional[str]
    file: Optional[str]
    line: Optional[int]


class ResolutionError(ValueError):
    """The entry of a refused plugin was asked for; ``refusals`` says why."""

    def __init__(self, refusals: Sequence[Refusal]):
        self.refusals = tuple(refusals)
        super().__init__('; '.join(str(refusal) for refusal in self.refusals))


def _json(value: Any) -> str:
    """A JSON value of the document as text (``identity``'s writer for objects of strings; lists and other values
    here)."""
    if isinstance(value, dict):
        return '{' + ','.join(f'{identity._quote(str(key))}:{_json(item)}' for key, item in value.items()) + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(_json(item) for item in value) + ']'
    if value is None or isinstance(value, bool):
        return {None: 'null', True: 'true', False: 'false'}[value]
    if isinstance(value, int):
        return str(value)
    return identity._quote(str(value))


@dataclasses.dataclass(frozen=True)
class Resolution:
    """What ``resolve`` read. ``modules`` and ``resources`` are ``{name: file}``, ``code`` their digests in the
    entry's order, ``distributions`` the dependencies' values; ``files``, ``directories``, ``missing`` and ``metadata``
    are the witnesses of its freshness (above)."""
    group: str
    name: str
    distribution: Optional[str]
    version: Optional[str]
    entry_point: Optional[str]
    modules: Mapping[str, str]
    resources: Mapping[str, str]
    code: Mapping[str, str]
    imports: tuple[Import, ...]
    distributions: Mapping[str, str]
    allowed: tuple[str, ...]
    missing: tuple[str, ...]
    findings: tuple[Finding, ...]
    refusals: tuple[Refusal, ...]
    files: tuple[str, ...]
    directories: tuple[str, ...]
    metadata: tuple[str, ...]

    @property
    def key(self) -> str:
        return identity.key(self.group, self.name)

    def resolved(self) -> dict:
        """What the files give of the plugin's entry (``identity.RESOLVED``) in its canonical form; ``ResolutionError``
        when anything is refused."""
        if self.refusals:
            raise ResolutionError(self.refusals)
        modules = {name: digest for name, digest in self.code.items() if '/' not in name}
        resources = {name: digest for name, digest in self.code.items() if '/' in name}
        return identity.resolved(self.distribution, self.version, self.entry_point, modules, resources,
                                 self.distributions)

    def entry(self, declaration_sha256: str) -> dict:
        """The plugin's entry in its canonical form, with the digest of the declaration its loaded class gave
        (``identity.declaration_sha256``); ``ResolutionError`` when anything is refused."""
        return identity.entry(self.resolved(), declaration_sha256)

    def document(self) -> dict:
        """Everything, as JSON values: what the files give of the entry (``resolved``, which the declaration's digest
        completes once the plugin is loaded) and the digest of its code, when nothing is refused."""
        formed = None if self.refusals else self.resolved()
        return {
            'key': self.key, 'distribution': self.distribution, 'version': self.version,
            'entry_point': self.entry_point,
            'resolved': formed,
            'code_sha256': identity.code_sha256(formed) if formed else None,
            'modules': dict(self.modules), 'resources': dict(self.resources),
            'imports': [dataclasses.asdict(found) for found in self.imports],
            'distributions': dict(self.distributions), 'allowed': list(self.allowed), 'missing': list(self.missing),
            'findings': [dataclasses.asdict(found) for found in self.findings],
            'refusals': [dataclasses.asdict(found) for found in self.refusals],
            'files': list(self.files), 'directories': list(self.directories), 'metadata': list(self.metadata),
        }

    def report(self) -> str:
        """The report as text: what the plugin is, its code, every import, its dependencies, findings, refusals."""
        lines = [f'{self.key} of {self.distribution or "?"} {self.version or "?"}: {self.entry_point or "?"}']
        lines.append(f'code: {len(self.modules)} module(s), {len(self.resources)} resource(s)')
        lines += [f'  {name}  {digest}' for name, digest in self.code.items()]
        lines.append('imports:')
        for found in self.imports:
            where = f'  ({found.file}:{found.line})' if found.file else ''
            owner = f' [{found.distribution}]' if found.distribution else ''
            lines.append(f'  {found.kind:<12} {found.module}{owner}{where}')
        lines.append('distributions:' + ('' if self.distributions else ' none'))
        lines += [f'  {name} {value}' for name, value in self.distributions.items()]
        if self.missing:
            lines.append('optional imports not found: ' + ', '.join(self.missing))
        for title, items in (('findings', self.findings), ('refusals', self.refusals)):
            if items:
                lines.append(f'{title}:')
                lines += [f'  {item}' for item in items]
        lines.append('refused' if self.refusals else 'resolved')
        return '\n'.join(lines)


# The standard library's directories, those of the installation a virtual environment stands on (in one, the
# environment's own ``lib/pythonX.Y`` holds its site-packages, not the standard library).
_BASE = {'installed_base': sys.base_prefix, 'base': sys.base_prefix, 'installed_platbase': sys.base_exec_prefix,
         'platbase': sys.base_exec_prefix}
_STDLIB = tuple(sorted({installed.physical(path) for path in (sysconfig.get_path(name, vars=_BASE)
                                                              for name in ('stdlib', 'platstdlib')) if path}))


def _in_stdlib(path: str) -> bool:
    key = installed.physical(path)
    for base in _STDLIB:
        if (key == base or key.startswith(base + os.sep)) and os.path.relpath(key, base).split(os.sep)[0] not in (
                'site-packages', 'dist-packages'):
            return True
    return False


def _interface_submodules() -> frozenset[str]:
    try:
        names = os.listdir(_INTERFACE_DIRECTORY)
    except OSError:
        return frozenset()
    return frozenset(name[:-3] if name.endswith('.py') else name for name in names
                     if (name.endswith('.py') and name != '__init__.py')
                     or (_INTERFACE_DIRECTORY / name / '__init__.py').is_file())


class _Specs:
    """The spec the import system would find for a name, without running any package: a top-level module by
    ``importlib.util.find_spec``, a module of a package by the finders of ``sys.meta_path`` with the package's search
    locations; for ``PathFinder``, the finders of those locations (``sys.path_hooks``) are asked here, as it asks
    them, since its namespace package needs the package above imported (a namespace directory inside a regular
    package is a spec with ``origin`` ``None`` and its portions). ``None`` when there is none; the exception when a
    finder raised."""

    def __init__(self) -> None:
        self.found: dict[str, Any] = {}

    def __call__(self, name: str) -> Any:
        if name not in self.found:
            parent = name.rpartition('.')[0]
            found = None
            try:
                if not parent:
                    found = importlib.util.find_spec(name)
                elif name in sys.modules:
                    found = getattr(sys.modules[name], '__spec__', None)
                else:
                    above = self(parent)
                    locations = getattr(above, 'submodule_search_locations', None)
                    if locations is not None and not isinstance(above, Exception):
                        for finder in sys.meta_path:
                            if finder is importlib.machinery.PathFinder:
                                found = self._by_path(name, list(locations))
                            else:
                                find = getattr(finder, 'find_spec', None)
                                found = find(name, list(locations), None) if find is not None else None
                            if found is not None:
                                break
            except Exception as error:  # a finder that raises would make the import fail: not a module to read
                found = error
            self.found[name] = found
        return self.found[name]

    @staticmethod
    def _by_path(name: str, locations: list[str]) -> Any:
        """``PathFinder.find_spec(name, locations)`` without its namespace path: each location's finder (from
        ``sys.path_importer_cache``, else the first of ``sys.path_hooks`` that takes it, not cached) in turn; the first
        spec with a loader, else the namespace portions found."""
        portions: list[str] = []
        for location in locations:
            finder = sys.path_importer_cache.get(location)
            if finder is None and location not in sys.path_importer_cache:
                for hook in sys.path_hooks:
                    try:
                        finder = hook(location)
                        break
                    except ImportError:
                        continue
            find = getattr(finder, 'find_spec', None)
            spec = find(name) if find is not None else None
            if spec is None:
                continue
            if spec.loader is not None:
                return spec
            portions += list(spec.submodule_search_locations or ())
        if portions:
            return types.SimpleNamespace(name=name, origin=None, loader=None, submodule_search_locations=portions)
        return None


# --- Reading a module ------------------------------------------------------------------------------------------------

@dataclasses.dataclass
class _Use:
    """One import of a statement, a call or a resource anchor: the names it may import (the first the module it
    imports, the others names taken from it, which are modules or attributes), the origin of a star import, whether it
    is optional (guarded by a handler of ``ImportError``), and its line."""
    line: int
    names: list[str]
    star: Optional[str] = None
    optional: bool = False


def _function_name(node: ast.AST) -> Optional[str]:
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None


def _importer(value: ast.AST, aliases: dict[str, str]) -> Optional[str]:
    """Which of ``import_module`` and ``__import__`` ``value`` is: by its name, an alias of it, or
    ``getattr(x, 'import_module')``."""
    if isinstance(value, ast.Name):
        return value.id if value.id in _IMPORTERS else aliases.get(value.id)
    if isinstance(value, ast.Attribute):
        return value.attr if value.attr in _IMPORTERS else None
    if (isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == 'getattr'
            and len(value.args) >= 2 and isinstance(value.args[1], ast.Constant) and value.args[1].value in _IMPORTERS):
        return value.args[1].value
    return None


def _aliases(tree: ast.AST) -> dict[str, str]:
    """The names bound to ``import_module`` or ``__import__`` other than their own, and which each is."""
    found: dict[str, str] = {}
    while True:
        before = len(found)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and not node.level and node.module in ('importlib', 'builtins'):
                found.update((alias.asname, alias.name) for alias in node.names
                             if alias.name in _IMPORTERS and alias.asname and alias.asname != alias.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
                function = _importer(node.value, found)
                if function:
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    found.update((target.id, function) for target in targets
                                 if isinstance(target, ast.Name) and target.id not in _IMPORTERS)
        if len(found) == before:
            return found


def _bound(tree: ast.AST) -> set[str]:
    """The names a module binds itself: by an import, a definition or an assignment (a call of such a name is no
    built-in's)."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((alias.asname or alias.name).split('.')[0] for alias in node.names)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
    return names


def _absolute(level: int, module: Optional[str], package: list[str]) -> Optional[str]:
    """The absolute name of ``from <level dots><module> import``, in ``package``; ``None`` beyond its top."""
    if level > len(package):
        return None
    base = package[:len(package) - level + 1] if level else []
    return '.'.join(base + ([module] if module else []))


def _qualified_names(tree: ast.AST, package: list[str]) -> dict[str, set[str]]:
    """What each name a module binds by an import stands for: ``{"np": {"numpy"}, "path": {"sys.path"}}``."""
    names: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names.setdefault(alias.asname, set()).add(alias.name)
                else:
                    names.setdefault(alias.name.split('.')[0], set()).add(alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            origin = _absolute(node.level, node.module, package)
            for alias in node.names:
                if origin and alias.name != '*':
                    names.setdefault(alias.asname or alias.name, set()).add(f'{origin}.{alias.name}')
    return names


def _qualified(node: ast.AST, names: dict[str, set[str]]) -> set[str]:
    if isinstance(node, ast.Name):
        return names.get(node.id, {node.id})
    if isinstance(node, ast.Attribute):
        return {f'{base}.{node.attr}' for base in _qualified(node.value, names)}
    return set()


def _catches_import_error(handler: ast.ExceptHandler) -> bool:
    caught = handler.type
    if caught is None:
        return True
    items = caught.elts if isinstance(caught, ast.Tuple) else [caught]
    return any(_function_name(item) in _CATCHING for item in items)


def _optional(node: ast.AST, parents: dict[int, ast.AST]) -> bool:
    """Whether an import at ``node`` is optional: inside the body of a ``try`` that catches ``ImportError`` (in the
    same function), or under ``if TYPE_CHECKING:``, which never runs."""
    child, parent = node, parents.get(id(node))
    while parent is not None:
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return False
        if isinstance(parent, ast.Try) and any(child is item for item in parent.body) \
                and any(_catches_import_error(handler) for handler in parent.handlers):
            return True
        if getattr(ast, 'TryStar', None) and isinstance(parent, ast.TryStar) \
                and any(child is item for item in parent.body) \
                and any(_catches_import_error(handler) for handler in parent.handlers):
            return True
        if isinstance(parent, ast.If) and _function_name(parent.test) == 'TYPE_CHECKING' \
                and any(child is item for item in parent.body):
            return True
        child, parent = parent, parents.get(id(parent))
    return False


class _Refused(Exception):
    def __init__(self, refusal: Refusal):
        super().__init__(str(refusal))
        self.refusal = refusal


# --- The resolution --------------------------------------------------------------------------------------------------

class _Resolver:
    def __init__(self, environment: Environment, plugin: Installed, module: str):
        self.environment = environment
        self.specs = _Specs()
        self.plugin = plugin
        self.entry_module = module
        self.host_names = environment.host(str(_HOST_DIRECTORY))
        self.kinds: dict[str, str] = {}
        self.not_modules: set[str] = set()
        self.owner_of: dict[str, Optional[Installed]] = {}
        self.imports: dict[str, Import] = {}
        self.modules: dict[str, str] = {}
        self.roots: dict[str, str] = {}
        self.resources: dict[str, str] = {}
        self.digests: dict[str, str] = {}
        self.hashed: list[str] = []
        self.directories: set[str] = set()
        self.missing: set[str] = set()
        self.anchors: list[tuple[str, int, str]] = []
        self.declares = False
        self.links: set[str] = set()
        self.findings: list[Finding] = []
        self.refusals: list[Refusal] = []
        self.pending: list[str] = []
        self.interface_submodules = _interface_submodules()

    def refuse(self, code: str, message: str, file: Optional[str] = None, line: Optional[int] = None) -> None:
        refusal = Refusal(code, message, file, line)
        if refusal not in self.refusals:
            self.refusals.append(refusal)

    def find(self, code: str, message: str, file: Optional[str], line: Optional[int]) -> None:
        finding = Finding(code, message, file, line)
        if finding not in self.findings:
            self.findings.append(finding)

    def note(self, module: str, kind: str, owner: Optional[Installed], place: tuple) -> None:
        if module not in self.imports:
            self.imports[module] = Import(module, kind, owner.name if owner else None, *place)

    # What a module is.

    def classify(self, module: str, place: tuple, statement: bool = True, optional: bool = False) -> Optional[str]:
        """The kind of ``module``, noted at its first place; a module of the plugin is queued to be read. A name that
        a ``from`` statement or a ``fromlist`` takes (``statement`` false) is a module only when the import system
        finds one: else ``None`` (and a later statement that imports it as a module still reads it); the packages
        above it run all the same (``__import__('p', fromlist=['sub.missing'])`` runs ``p.sub``), and when the import
        is optional and the name is under a package of the plugin's or of another distribution, it is ``missing``
        too (it may be a module yet). The packages above a module are classified first, whatever owns it, once each.
        A refusal is noted and gives ``'refused'``."""
        if not statement:
            if module in self.kinds:
                return self.classify(module, place, True, optional)
            if module in self.not_modules:
                return None
            parts = module.split('.')
            for count in range(1, len(parts)):
                if self.classify('.'.join(parts[:count]), place, True, optional) in ('refused', 'missing'):
                    return None
            spec = self.specs(module) if module.isascii() and _IDENTIFIER.fullmatch(module) else None
            if spec is None or isinstance(spec, Exception):
                self.not_modules.add(module)
                if spec is None and optional and self.kinds.get(module.rpartition('.')[0]) in (
                        'own', 'namespace', 'distribution'):
                    self.missing.add(module)
                    self.note(module, 'missing', None, place)
                return None
        if module in self.kinds:
            kind = self.kinds[module]
            if kind == 'missing' and not optional:
                self.refuse('missing_module', f'{module} is not found, and this import of it is not in a try that '
                                              'catches ImportError', *place)
                self.kinds[module] = kind = 'refused'
            elif kind not in ('refused', 'pending'):
                self.note(module, kind, self.owner_of.get(module), place)
            return kind
        parts = module.split('.')
        for count in range(1, len(parts)):
            above = self.classify('.'.join(parts[:count]), place, True, optional)
            if above in ('refused', 'missing'):
                return above
        if module in self.kinds:  # a package above imports it
            return self.classify(module, place, True, optional)
        self.kinds[module] = 'pending'
        kind, owner = self._classify(module, place, optional)
        self.kinds[module], self.owner_of[module] = kind, owner
        if kind == 'missing':
            self.missing.add(module)
        if kind != 'refused':
            self.note(module, kind, owner, place)
        return kind

    def _classify(self, module: str, place: tuple, optional: bool) -> tuple[str, Any]:
        if not module.isascii() or not _IDENTIFIER.fullmatch(module):
            self.refuse('layout', f'{module!r} is not a module name in ASCII', *place)
            return 'refused', None
        top = module.split('.')[0]
        if top == HOST:
            return self._host_module(module, place), None
        spec = self.specs(module)
        if isinstance(spec, Exception):
            self.refuse('layout', f'finding {module} raised {spec!r}', *place)
            return 'refused', None
        if spec is None:
            if optional:
                return 'missing', None
            self.refuse('missing_module', f'{module} is not found, and its import is not in a try that catches '
                                          'ImportError', *place)
            return 'refused', None
        origin = getattr(spec, 'origin', None)
        locations = getattr(spec, 'submodule_search_locations', None)
        if origin in ('built-in', 'frozen'):
            return 'stdlib', None
        if origin is None and locations is not None:
            return self._namespace(module, list(locations), place)
        if not isinstance(origin, str) or not os.path.isfile(origin):
            self.refuse('layout', f'{module} is not a file the reading can map ({origin!r})', *place)
            return 'refused', None
        owners = self.environment.owners(origin)
        reserved = self.environment.reserved(top, RUNTIME | self.host_names)
        if not owners and _in_stdlib(origin) and not reserved:
            return 'stdlib', None
        if top in sys.stdlib_module_names:
            self.refuse('reserved_name', f'{module} has a name of the standard library, but is {origin}, a file of '
                                         f'{" and ".join(o.name for o in owners) or "no distribution"}', *place)
            return 'refused', None
        owner = self._owner(module, origin, owners, place)
        if owner is None:
            return 'refused', None
        if reserved and owner.name not in reserved:
            self.refuse('reserved_name', f'{module} is {origin}, a file of {owner.name}, under the name {top} of '
                                         f'{" and ".join(sorted(reserved))}', *place)
            return 'refused', None
        if owner is self.plugin:
            return ('own' if self._own_module(module, spec, origin, place) else 'refused'), owner
        if owner.name in self.host_names:
            self.refuse('host', f'{module} is a module of {owner.name}, the host, which a plugin does not import',
                        *place)
            return 'refused', None
        return ('runtime' if owner.name in RUNTIME else 'distribution'), owner

    def _host_module(self, module: str, place: tuple) -> str:
        if module == HOST:
            return 'host'
        if module == INTERFACE:
            spec = self.specs(module)
            origin = getattr(spec, 'origin', None) if not isinstance(spec, Exception) else None
            if isinstance(origin, str) and installed.contained(origin, str(_HOST_DIRECTORY)):
                return 'host'
            self.refuse('host', f'{INTERFACE} is {origin!r}, not the host\'s', *place)
            return 'refused'
        self.refuse('host', f'{module} is of eeglayoutlab, which a plugin imports nothing of but '
                            'eeglayoutlab.plugins', *place)
        return 'refused'

    def _owner(self, module: str, path: str, owners: list[Installed], place: tuple) -> Optional[Installed]:
        """The one owner of the file ``path`` of ``module``, or ``None`` with the refusal noted."""
        if len(owners) > 1:
            self.refuse('two_owners', f'{path} ({module}) is a file of {" and ".join(o.name for o in owners)}', *place)
            return None
        if not owners:
            unreadable, unlisted = self.environment.near([os.path.dirname(os.path.realpath(path)),
                                                          self._import_root(module, path)])
            if unreadable:
                self.refuse('metadata', f'{path} ({module}) is in no file list, and the metadata of '
                                        f'{", ".join(found.name for found, _ in unreadable)} cannot be read: '
                                        f'{unreadable[0][1]}', *place)
            elif unlisted:
                self.refuse('no_file_list', f'{path} ({module}) is in no file list, and '
                                            f'{", ".join(found.name for found in unlisted)} has none', *place)
            else:
                self.refuse('unowned', f'{path} ({module}) is a file of no installed distribution', *place)
            return None
        owner = owners[0]
        if not owner.first or (owner is not self.plugin and owner.name == self.plugin.name):
            self.refuse('shadowed', f'{path} ({module}) is a file of an installation of {owner.name} that an '
                                    f'earlier one hides ({self.environment.first[owner.name].metadata})', *place)
            return None
        return owner

    @staticmethod
    def _import_root(module: str, path: str) -> Optional[str]:
        """The directory ``module`` is imported from, when its file is at the module's path below it."""
        package, plain = import_reading.module_path(module)
        real = os.path.realpath(path).replace(os.sep, '/')
        for relative in (package, plain):
            if real.endswith('/' + relative):
                return real[:-len(relative) - 1].replace('/', os.sep)
        return None

    def _namespace(self, module: str, locations: list[str], place: tuple) -> tuple[str, Any]:
        top = module.split('.')[0]
        owners = self.environment.portion_owners(locations)
        if not owners and all(_in_stdlib(location) for location in locations):
            return 'stdlib', None
        if top in sys.stdlib_module_names:
            self.refuse('reserved_name', f'the namespace package {module} has a name of the standard library, but is '
                                         f'{", ".join(locations)}', *place)
            return 'refused', None
        reserved = self.environment.reserved(top, RUNTIME | self.host_names)
        if reserved and any(owner.name not in reserved for owner in owners):
            self.refuse('reserved_name', f'the namespace package {module} has files of '
                                         f'{", ".join(o.name for o in owners if o.name not in reserved)}, under the '
                                         f'name {top} of {" and ".join(sorted(reserved))}', *place)
            return 'refused', None
        if self.plugin in owners and len(owners) > 1:
            others = ', '.join(owner.name for owner in owners if owner is not self.plugin)
            self.refuse('shared_namespace', f'the namespace package {module} of the plugin has files of {others} too '
                                            f'({", ".join(locations)})', *place)
            return 'refused', None
        if self.plugin in owners:
            self.directories.update(os.path.realpath(location) for location in locations)
        return 'namespace', owners[0] if len(owners) == 1 else None

    def _own_module(self, module: str, spec: Any, origin: str, place: tuple) -> bool:
        """Checks a module of the plugin's distribution and queues it; ``False`` with a refusal when it cannot be
        read."""
        if not isinstance(spec.loader, importlib.machinery.SourceFileLoader) or not origin.endswith('.py'):
            compiled = origin.endswith((*importlib.machinery.BYTECODE_SUFFIXES,
                                        *importlib.machinery.EXTENSION_SUFFIXES))
            self.refuse('compiled' if compiled else 'layout',
                        f'{module} of the plugin is not Python source ({origin})', *place)
            return False
        root = self._import_root(module, origin)
        package = spec.submodule_search_locations is not None
        if root is None or (os.path.basename(origin) == '__init__.py') != package:
            self.refuse('layout', f'{module} of the plugin is not at its module\'s path ({origin})', *place)
            return False
        self.modules[module] = os.path.realpath(origin)
        self.roots[module] = root
        self.directories.update({os.path.dirname(os.path.realpath(origin)), os.path.dirname(origin)})
        if os.path.islink(origin):
            self.links.add(origin)
        self.pending.append(module)
        return True

    # Reading the plugin's modules.

    def read(self, module: str) -> None:
        path = self.modules[module]
        try:
            data = installed.read_bounded(path, installed.SOURCE_LIMIT)
            if data is None:
                raise installed.Vanished(f'{path} is gone')
        except installed.TooLarge:
            self.refuse('too_large', f'{module} of the plugin is larger than {installed.SOURCE_LIMIT} bytes', path)
            return
        except installed.Unreadable as error:
            self.refuse('vanished', f'{module} of the plugin cannot be read: {error}', path)
            return
        self.digests[module] = hashlib.sha256(data).hexdigest()
        self.hashed.append(path)
        try:
            data.decode('utf-8')
            tree = ast.parse(data, path)
        except (SyntaxError, ValueError, UnicodeDecodeError) as error:
            self.refuse('syntax', f'{module} of the plugin is not UTF-8 Python source: {error}', path,
                        getattr(error, 'lineno', None))
            return
        package = module.split('.') if os.path.basename(path) == '__init__.py' else module.split('.')[:-1]
        for use in self.uses(tree, path, module, package):
            self.use(use, path)
        self.declared(module, path, package, tree)

    def uses(self, tree: ast.Module, path: str, module: str, package: list[str]) -> list[_Use]:
        aliases, bound = _aliases(tree), _bound(tree)
        names = _qualified_names(tree, package)
        parents = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        found: list[_Use] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                optional = _optional(node, parents)
                found += [_Use(node.lineno, [alias.name], optional=optional) for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                origin = _absolute(node.level, node.module, package)
                if origin is None:
                    self.refuse('relative_import', 'a relative import beyond the top-level package', path,
                                node.lineno)
                    continue
                star = origin if any(alias.name == '*' for alias in node.names) else None
                found.append(_Use(node.lineno, [origin, *(f'{origin}.{alias.name}' for alias in node.names
                                                         if alias.name != '*')], star, _optional(node, parents)))
            elif isinstance(node, ast.Call):
                use = self._call(node, path, module, package, aliases, bound, names, parents)
                if use is not None:
                    found.append(use)
        self._path_changes(tree, path, names)
        self._references(tree, path, names, bound, parents)
        return sorted(found, key=lambda use: use.line)

    def _call(self, node: ast.Call, path: str, module: str, package: list[str], aliases: dict[str, str],
              bound: set[str], names: dict[str, set[str]], parents: dict[int, ast.AST]) -> Optional[_Use]:
        by_name = import_reading.by_name(node)
        function = (_function_name(node.func) if by_name else None) or _importer(node.func, aliases)
        if function is not None:
            return self._import_call(node, function, path, module, package, _optional(node, parents))
        qualified = _qualified(node.func, names)
        anchors = [_ANCHORS[name] for name in qualified if name in _ANCHORS]
        if anchors:
            return self._anchor(node, anchors[0], path, module, package, _optional(node, parents))
        called = _function_name(node.func)
        builtin = (isinstance(node.func, ast.Name) and called not in bound) or (
            isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
            and node.func.value.id == 'builtins')
        if called in _DYNAMIC and builtin:
            self.find('dynamic_code', f'{called}() runs code the resolver cannot read', path, node.lineno)
        elif called in _LOADERS:
            self.find('loader_call', f'{ast.unparse(node.func)}() loads code from a path', path, node.lineno)
        return None

    def _import_call(self, node: ast.Call, function: str, path: str, module: str, package: list[str],
                     optional: bool) -> Optional[_Use]:
        """An ``import_module`` or ``__import__`` call, by Python's rules for its literal arguments."""
        line = node.lineno
        keywords = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
        if any(keyword.arg is None for keyword in node.keywords) or any(isinstance(item, ast.Starred)
                                                                        for item in node.args):
            self.refuse('computed_import', 'an import whose arguments are unpacked at run time', path, line)
            return None

        def argument(index: int, name: str) -> Optional[ast.AST]:
            return node.args[index] if len(node.args) > index else keywords.get(name)

        target = argument(0, 'name')
        literal = target.value if isinstance(target, ast.Constant) and isinstance(target.value, str) else None
        if literal is None:
            self.refuse('computed_import', 'an import by a computed name, which the resolver cannot follow', path, line)
            return None
        if function == 'import_module':
            if not literal.startswith('.'):
                return _Use(line, [literal], optional=optional) if _IDENTIFIER.fullmatch(literal) else \
                    self._computed(path, line, f'{literal!r} is not a module name')
            # ``importlib.util.resolve_name``: the dots count up from the package named.
            anchor = argument(1, 'package')
            if isinstance(anchor, ast.Constant) and isinstance(anchor.value, str) and _IDENTIFIER.fullmatch(
                    anchor.value):
                base = anchor.value.split('.')
            elif isinstance(anchor, ast.Name) and anchor.id in ('__package__', '__name__'):
                base = package if anchor.id == '__package__' else module.split('.')
            else:
                return self._computed(path, line, 'a relative import_module whose package is computed')
            level = len(literal) - len(literal.lstrip('.'))
            name = _absolute(level, literal[level:] or None, base)
            if name is None:
                self.refuse('relative_import', 'a relative import beyond the top-level package', path, line)
                return None
            return _Use(line, [name], optional=optional)
        level_node, fromlist_node = argument(4, 'level'), argument(3, 'fromlist')
        if level_node is None:
            level = 0
        elif isinstance(level_node, ast.Constant) and type(level_node.value) is int and level_node.value >= 0:
            level = level_node.value
        else:
            return self._computed(path, line, 'an __import__ whose level is computed')
        if fromlist_node is None or (isinstance(fromlist_node, ast.Constant) and fromlist_node.value is None):
            fromlist: list[str] = []
        elif isinstance(fromlist_node, (ast.Tuple, ast.List)) and all(
                isinstance(item, ast.Constant) and isinstance(item.value, str) for item in fromlist_node.elts):
            fromlist = [item.value for item in fromlist_node.elts]
        else:
            return self._computed(path, line, 'an __import__ whose fromlist is computed')
        if level:
            scope = argument(1, 'globals')
            if not (isinstance(scope, ast.Call) and isinstance(scope.func, ast.Name) and scope.func.id == 'globals'
                    and not scope.args):
                return self._computed(path, line, 'a relative __import__ whose package is not the module\'s own '
                                                  '(globals())')
            name = _absolute(level, literal or None, package)
            if name is None:
                self.refuse('relative_import', 'a relative import beyond the top-level package', path, line)
                return None
        elif not literal or not _IDENTIFIER.fullmatch(literal):
            return self._computed(path, line, f'{literal!r} is not a module name')
        else:
            name = literal
        return _Use(line, [name, *(f'{name}.{item}' for item in fromlist if item != '*')],
                    name if '*' in fromlist else None, optional)

    def _computed(self, path: str, line: int, why: str) -> None:
        self.refuse('computed_import', f'{why}, which the resolver cannot follow', path, line)
        return None

    def _anchor(self, node: ast.Call, keywords: tuple, path: str, module: str, package: list[str],
                optional: bool) -> Optional[_Use]:
        """A resource anchor: a literal one is an import of that module."""
        given = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
        anchor = node.args[0] if node.args else next((given[name] for name in keywords if name in given), None)
        if anchor is None:
            return None  # ``files()``: the calling module's own package
        if isinstance(anchor, ast.Name) and anchor.id in ('__name__', '__package__'):
            return None
        if isinstance(anchor, ast.Attribute) and isinstance(anchor.value, ast.Name) \
                and anchor.value.id == '__spec__' and anchor.attr in ('name', 'parent'):
            return None
        if isinstance(anchor, ast.Constant) and isinstance(anchor.value, str) and _IDENTIFIER.fullmatch(anchor.value):
            return _Use(node.lineno, [anchor.value], optional=optional)
        self.anchors.append((path, node.lineno, ast.unparse(anchor)))
        return None

    def _path_changes(self, tree: ast.AST, path: str, names: dict[str, set[str]]) -> None:
        """Refuses code that changes a package's ``__path__``, or calls what adds to the import path (the import
        path's own lists are ``_references``')."""
        def listed(node: ast.AST) -> Optional[str]:
            if isinstance(node, ast.Name) and node.id == '__path__':
                return '__path__'
            if isinstance(node, ast.Attribute) and node.attr == '__path__':
                return ast.unparse(node)
            return None

        for node in ast.walk(tree):
            what = None
            if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, (ast.Store, ast.Del)):
                what = listed(node)
            elif isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del)):
                what = listed(node.value)
            elif isinstance(node, ast.Call):
                function = node.func
                if isinstance(function, ast.Attribute) and function.attr in _MUTATORS:
                    what = listed(function.value)
                if what is None:
                    called = sorted(_qualified(function, names) & set(_PATH_CALLS))
                    what = f'{called[0]}()' if called else None
                if what is None and isinstance(function, ast.Name) and function.id in ('setattr', 'delattr') \
                        and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) \
                        and node.args[1].value == '__path__':
                    what = f'{ast.unparse(node.args[0])}.__path__'
            if what is not None:
                self.refuse('path_change', f'{what} is changed, which changes where modules are imported from',
                            path, getattr(node, 'lineno', None))

    def _references(self, tree: ast.AST, path: str, names: dict[str, set[str]], bound: set[str],
                    parents: dict[int, ast.AST]) -> None:
        """Refuses a use of an import function or of the import path that the reading cannot follow (``_GUARDED``,
        ``_MODULES``, ``_PATH_LISTS``): each reference to one, by a name an import binds (or the built-in
        ``__import__``), is a call of it, an attribute of it, or a read."""
        def qualified(node: ast.AST) -> set[str]:
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            if not isinstance(root, ast.Name):
                return set()
            if root.id not in names and not (root.id == '__import__' and root.id not in bound):
                return set()
            return _qualified(node, names)

        for node in ast.walk(tree):
            if not isinstance(node, (ast.Name, ast.Attribute)):
                continue
            parent = parents.get(id(node))
            grand = parents.get(id(parent)) if parent is not None else None
            line = getattr(node, 'lineno', None)
            what = qualified(node)
            if not what:
                continue
            attribute_of = isinstance(parent, ast.Attribute) and parent.value is node
            called = isinstance(parent, ast.Call) and parent.func is node
            literal = (isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name)
                       and parent.func.id in ('getattr', 'hasattr') and parent.func.id not in bound
                       and len(parent.args) >= 2 and parent.args[0] is node
                       and isinstance(parent.args[1], ast.Constant) and isinstance(parent.args[1].value, str))
            for name in sorted(what):
                if name in _MODULES and isinstance(node.ctx, ast.Load) and not attribute_of:
                    if literal and f'{name}.{parent.args[1].value}' not in (_GUARDED | set(_PATH_LISTS)):
                        continue
                    if _MODULES[name] == 'path_change':
                        self.refuse('path_change', f'{name} is used other than by its attributes, so its import path '
                                                   'may be changed', path, line)
                    else:
                        self.refuse('aliased_import', f'{name} is used other than by its attributes, so what it '
                                                      'imports cannot be followed', path, line)
                elif name in _GUARDED and not called:
                    self.refuse('aliased_import', f'{name} is used other than by a call of it, so what it imports '
                                                  'cannot be followed', path, line)
                elif name in _PATH_LISTS and not self._read_only(node, parent, grand, bound):
                    changed = (not isinstance(node.ctx, ast.Load)
                               or (isinstance(parent, ast.Subscript) and not isinstance(parent.ctx, ast.Load))
                               or (attribute_of and parent.attr in _MUTATORS)
                               or (isinstance(parent, ast.AugAssign) and parent.target is node))
                    self.refuse('path_change', f'{name} is changed, which changes where modules are imported from'
                                if changed else f'{name} is used other than by a read, so it may be changed', path,
                                line)

    @staticmethod
    def _read_only(node: ast.AST, parent: Optional[ast.AST], grand: Optional[ast.AST], bound: set[str]) -> bool:
        """Whether ``node`` (one of the import path's lists) is only read where it is: an item of it, ``in`` it,
        a reading method of it called, a reading built-in called on it, a loop over it."""
        if not isinstance(node.ctx, ast.Load):
            return False
        if isinstance(parent, ast.Subscript):
            return parent.value is node and isinstance(parent.ctx, ast.Load)
        if isinstance(parent, ast.Compare):
            return True
        if isinstance(parent, ast.Attribute):
            return parent.value is node and parent.attr in _READS and isinstance(grand, ast.Call) \
                and grand.func is parent
        if isinstance(parent, ast.Call):
            return isinstance(parent.func, ast.Name) and parent.func.id in _READING_CALLS \
                and parent.func.id not in bound and any(argument is node for argument in parent.args)
        if isinstance(parent, (ast.For, ast.AsyncFor, ast.comprehension)):
            return parent.iter is node
        return False

    def use(self, use: _Use, path: str) -> None:
        place = (path, use.line)
        if self.host(use, place):
            return
        kind = self.classify(use.names[0], place, True, use.optional)
        if kind in ('refused', 'missing'):
            return
        for name in use.names[1:]:
            self.classify(name, place, False, use.optional)
        if use.star is not None and kind == 'own':
            self.refuse('star_import', f'a star import of {use.star}, a module of the plugin, whose __all__ the '
                                       'resolver cannot follow', *place)

    def host(self, use: _Use, place: tuple) -> bool:
        """Imports of ``eeglayoutlab``: ``eeglayoutlab.plugins`` and the names it gives are the host's; any other
        module of the package is refused. ``True`` when ``use`` is of the package."""
        if use.names[0].split('.')[0] != HOST:
            return False
        origin = use.names[0]
        taken = [name[len(origin) + 1:] for name in use.names[1:]]
        if origin == HOST:
            # ``from eeglayoutlab import plugins``; any other name, or all of them, is more of the host.
            refused = [f'{HOST}.{name}' for name in taken if name != 'plugins'] if taken and use.star is None \
                else [HOST]
            interface = 'plugins' in taken
        elif origin == INTERFACE:
            refused = [f'{INTERFACE}.{name}' for name in taken
                       if name in self.interface_submodules or self.specs(f'{INTERFACE}.{name}') is not None]
            interface = True
        else:
            refused, interface = [origin], False
        if interface and self._host_module(INTERFACE, place) == 'host':
            self.note(INTERFACE, 'host', None, place)
        for module in refused:
            self.refuse('host', f'{module} is of eeglayoutlab, which a plugin imports nothing of but '
                                'eeglayoutlab.plugins', *place)
        return True

    def declared(self, module: str, path: str, package: list[str], tree: ast.Module) -> None:
        try:
            names = import_reading.declarations(tree, path, strict=True)
        except ValueError as error:
            match = _PLACE.match(str(error))
            if match:
                self.refuse('resources', match[3], match[1], int(match[2]))
            else:
                self.refuse('resources', f'the RESOURCES of {module} cannot be read: {error}', path)
            return
        if names:
            self.declares = True
        if names and not package:
            self.refuse('layout', f'{module} declares resources but is in no package', path)
            return
        directory = os.path.join(self.roots[module], *package)
        for name in names:
            if not (name.isascii() and name.isprintable()):
                self.refuse('layout', f'the resource {name!r} of {module} is not named in printable ASCII', path)
                continue
            file = os.path.join(directory, *name.split('/'))
            if not installed.contained(file, directory):
                self.refuse('resources', f'{name}, a resource {module} declares, leaves its package directory '
                                         f'({file} is {os.path.realpath(file)})', path)
                continue
            if not os.path.isfile(file):
                self.refuse('resources', f'{name}, a resource {module} declares, is not a file ({file})', path)
                continue
            owners = self.environment.owners(file)
            if owners != [self.plugin]:
                self.refuse('resources', f'{name}, a resource {module} declares, is not a file of '
                                         f'{self.plugin.name} alone ({file})', path)
                continue
            entry = f'{self.plugin.name}/{"/".join(package)}/{name}'
            if entry not in self.resources:
                self.resources[entry] = os.path.realpath(file)
                self._links(directory, name.split('/'))

    def _links(self, directory: str, parts: list[str]) -> None:
        """For the freshness of the resolution: each link on the way from ``directory`` to a resource, and the
        directory that holds it (a link changed changes what is read)."""
        current = directory
        for part in parts:
            current = os.path.join(current, part)
            if os.path.islink(current):
                self.links.add(current)
                self.directories.add(os.path.dirname(current))

    def run(self) -> None:
        place = (None, None)
        kind = self.classify(self.entry_module, place)
        if kind == 'refused':
            return
        if kind != 'own':
            self.refuse('entry_point', f'the entry point\'s module {self.entry_module} is not a module of '
                                       f'{self.plugin.name} ({kind})')
            return
        while self.pending:
            self.read(self.pending.pop(0))
        for entry, file in sorted(self.resources.items()):
            try:
                self.digests[entry] = installed.hash_file(file)
                self.hashed.append(file)
            except installed.Vanished as error:
                self.refuse('vanished', f'{entry}, a resource of the plugin, cannot be read: {error}', file)
        for path, line, anchor in self.anchors:
            if self.declares:
                self.refuse('resources', f'the resources of {anchor}, an anchor computed at run time, bypass those '
                                         'the plugin declares', path, line)
            else:
                self.find('resource_anchor', f'the resources of {anchor}, an anchor computed at run time, are read',
                          path, line)


def _requirements(source: Installed, extras: Iterable[str]) -> list[Requirement]:
    """The requirements of ``source`` in effect here, with ``extra`` empty or one of ``extras``."""
    taken = []
    try:
        written_all = source.requires()
    except Unreadable as error:
        raise _Refused(Refusal('metadata', f'the requirements of {source.name} cannot be read: {error}',
                               source.metadata)) from None
    for written in written_all:
        try:
            requirement = Requirement(written)
            marker = requirement.marker
            if marker is None or any(marker.evaluate({'extra': extra}) for extra in ('', *sorted(extras))):
                taken.append(requirement)
        except (InvalidRequirement, InvalidMarker, UndefinedComparison, UndefinedEnvironmentName) as error:
            raise _Refused(Refusal('requirement', f'{source.name} requires {written!r}, which cannot be read: '
                                                  f'{error}', source.metadata)) from None
    return taken


def _dependencies(environment: Environment, plugin: Installed, imported: Iterable[Installed],
                  host_names: frozenset[str]) -> tuple[dict[str, Installed], set[str], list[Refusal]]:
    """``(entering, allowed, refusals)``: the distributions that enter ``distributions``, every distribution reached
    (what the code may run), and the refusals of the graph (above, "Dependencies")."""
    extras: dict[str, set[str]] = {plugin.name: set()}
    host = next((environment.first[name] for name in sorted(host_names) if name in environment.first), None)
    reached: dict[str, Installed] = {}
    refusals: list[Refusal] = []
    done: dict[str, frozenset] = {}
    pending = [plugin.name]
    for found in imported:
        extras.setdefault(found.name, set())
        pending.append(found.name)
    while pending:
        name = pending.pop()
        state = frozenset(extras[name])
        if done.get(name) == state:
            continue
        done[name] = state
        source = environment.first[name]
        reached[name] = source
        why = environment.unreadable(source)
        if why:
            refusals.append(Refusal('metadata', f'{name} cannot be read: {why}', source.metadata))
            continue
        try:
            requirements = _requirements(source, state)
        except _Refused as error:
            refusals.append(error.refusal)
            continue
        for requirement in requirements:
            target = canonicalize_name(requirement.name)
            if target in host_names:
                if host is None:
                    continue  # the host imported from its source, installed under no name
                target = host.name
            if target not in environment.first:
                refusals.append(Refusal('requirement', f'{name} requires {requirement}, which is in effect here, and '
                                                       f'{target} is not installed', source.metadata))
                continue
            wanted = extras.setdefault(target, set())
            added = {canonicalize_name(extra) for extra in requirement.extras} - wanted
            wanted |= added
            if added or target not in done:
                pending.append(target)
    left_out = RUNTIME | host_names | {plugin.name}
    entering = {name: reached[name] for name in sorted(reached) if name not in left_out}
    return entering, set(reached), refusals


def resolve(distribution: str, group: str, name: str, *, environment: Optional[Environment] = None) -> Resolution:
    """The resolution of the entry point ``name`` of ``eeglayoutlab.<group>`` of the installed ``distribution``, in
    the running interpreter (``environment``: its import path as it is now, unless one is given)."""
    if group not in GROUPS:
        raise ValueError(f'a plugin\'s group is one of {", ".join(GROUPS)}')
    environment = Environment() if environment is None else environment
    plugin = environment.first.get(canonicalize_name(distribution))

    def refused(*refusals: Refusal, version: Optional[str] = None, target: Optional[str] = None) -> Resolution:
        return Resolution(group, name, plugin.name if plugin else canonicalize_name(distribution), version, target,
                          {}, {}, {}, (), {}, (), (), (), tuple(refusals), (), tuple(environment.directories),
                          (plugin.metadata,) if plugin else ())

    if plugin is None:
        return refused(Refusal('not_installed', f'no distribution {distribution} is installed on the import path'))
    why = environment.unreadable(plugin)
    if why:
        return refused(Refusal('metadata', f'the metadata of {plugin.name} cannot be read: {why}', plugin.metadata))
    if not identity._well_formed(plugin.version):
        return refused(Refusal('metadata', f'the version of {plugin.name} is not a well-formed string',
                               plugin.metadata))
    if plugin.paths() is None and not ((plugin.egg or plugin.editable()) and plugin.roots()):
        return refused(Refusal('no_file_list', f'{plugin.name} has no file list (RECORD, SOURCES.txt or '
                                               'installed-files.txt) and no source roots, so its files cannot be '
                                               'told from others\'', plugin.metadata), version=plugin.version)
    try:
        declared = plugin.entry_points()
    except Unreadable as error:
        return refused(Refusal('entry_point', f'the entry points of {plugin.name} cannot be read: {error}',
                               plugin.metadata), version=plugin.version)
    points = [value for found_group, found_name, value in declared
              if found_group == f'{HOST}.{group}' and found_name == name]
    if len(points) != 1:
        return refused(Refusal('entry_point', f'{plugin.name} declares {len(points) or "no"} entry point {name} of '
                                              f'{HOST}.{group}', plugin.metadata), version=plugin.version)
    match = _TARGET.fullmatch(points[0])
    if match is None or not points[0].isascii():
        return refused(Refusal('entry_point', f'the entry point {name} of {plugin.name} is not a class '
                                              f'"module:Class" without extras ({points[0]!r})', plugin.metadata),
                       version=plugin.version)
    module, attribute = match[1], match[2]
    target = f'{module}:{attribute}'
    resolver = _Resolver(environment, plugin, module)
    resolver.run()
    imported = {resolver.owner_of[found.module].name: resolver.owner_of[found.module]
                for found in resolver.imports.values() if found.kind in ('distribution', 'runtime')}
    entering, allowed, refusals = _dependencies(environment, plugin, imported.values(), resolver.host_names)
    resolver.refusals += [refusal for refusal in refusals if refusal not in resolver.refusals]
    distributions: dict[str, str] = {}
    hashed = list(resolver.hashed)
    directories = {*environment.directories, *resolver.directories}
    if (plugin.egg or plugin.editable()) and plugin.roots():
        directories.update(root for root in plugin.roots() if os.path.isdir(root))
    for dependency, source in entering.items():
        if environment.unreadable(source):
            continue  # refused already, where the requirements were followed
        try:
            value, files, read = environment.value(source)
        except installed.Vanished as error:
            resolver.refuse('vanished', f'a file of {dependency} cannot be read: {error}', source.metadata)
            continue
        except Unreadable as error:
            resolver.refuse('metadata', f'{dependency} cannot be entered: {error}', source.metadata)
            continue
        distributions[dependency] = value
        hashed += files
        directories.update(read)
    modules = {module_name: resolver.modules[module_name] for module_name in sorted(resolver.modules)}
    resources = {entry: resolver.resources[entry] for entry in sorted(resolver.resources)}
    code = {entry: resolver.digests[entry] for entry in (*modules, *resources) if entry in resolver.digests}
    if not resolver.refusals:
        try:
            identity.resolved(plugin.name, plugin.version, target, {module_name: code[module_name] for module_name
                                                                     in modules},
                              {entry: code[entry] for entry in resources}, distributions)
        except ValueError as error:
            resolver.refuse('metadata', f'what the metadata names cannot be entered: {error}', plugin.metadata)
    # Every distribution the requirements reached, the runtime's and the host's among them, and the conda records.
    metadata = [plugin.metadata, *(environment.first[found].metadata for found in sorted(allowed)
                                   if found in environment.first and found != plugin.name)]
    metadata += environment.conda_directories()
    return Resolution(
        group, name, plugin.name, plugin.version, target,
        types.MappingProxyType(modules), types.MappingProxyType(resources), types.MappingProxyType(code),
        tuple(sorted(resolver.imports.values(), key=lambda found: found.module)),
        types.MappingProxyType(distributions), tuple(sorted(allowed | {plugin.name})),
        tuple(sorted(resolver.missing)), tuple(resolver.findings), tuple(resolver.refusals),
        tuple(sorted({*hashed, *resolver.links})), tuple(sorted(directories)), tuple(metadata))


# --- What an audit saw -----------------------------------------------------------------------------------------------

def _bytecode_source(path: str) -> Optional[str]:
    """The source file whose bytecode cache ``path`` is, if it is one."""
    try:
        return os.path.realpath(importlib.util.source_from_cache(path))
    except (ValueError, NotImplementedError):
        return None


def audited(resolution: Resolution, modules: Iterable[tuple[str, Optional[str]]],
            events: Iterable[tuple[str, Any]], environment: Optional[Environment] = None,
            ignored: Iterable[str] = (), asked: Optional[Mapping[str, Sequence[str]]] = None) -> list[Finding]:
    """What the kit's audit hook saw while a plugin ran, outside what ``resolution`` found (design 0006, section 5;
    a diagnostic, not enforcement): ``modules`` are ``(name, file or None)`` of the modules loaded then, ``events``
    ``(kind, detail)`` with ``kind`` of ``AUDIT_KINDS`` (an ``open``'s detail an absolute path). A module is outside
    when it is a module of eeglayoutlab other than ``eeglayoutlab.plugins``, a module of the plugin that its code
    does not import (so not in ``code``), or a module of a distribution not in ``allowed``, unless a distribution the
    plugin may run imported it itself; a file opened is outside
    unless it is a file of ``files``, a bytecode cache of a module, below a directory of ``ignored`` (the bytecode
    the interpreter writes under the audit's own ``sys.pycache_prefix``, its temporary ``*.pyc.<n>`` files among
    them), the standard library's or a file of an allowed distribution other than the plugin's. Every process,
    socket, native library and change of the environment is outside.

    **A dependency's own import.** ``asked`` (``loader.Verifier.asked``) names, for a module loaded then, the files
    of the code that asked for it, nearest first. The first of them outside the standard library (through which a
    call such as ``importlib.import_module`` passes) is its asker. A module of a distribution not in ``allowed`` is
    not outside when its asker is a file of a distribution of ``allowed`` other than the plugin's, or of the
    runtime's, or the file of another module loaded then that is itself not outside by this rule: what such a
    distribution imports of its own accord and no requirement names (numpy's ``charset_normalizer``, tried where it
    is installed) is its code's, as the runtime's own imports are in every identity, and no metadata of the plugin
    could name it in every environment. What the plugin's own code asks for, in a module of its own or in code
    without a file, counts as before, and so do a module of the plugin's, a module of ``eeglayoutlab`` whoever asked,
    and a module nothing is recorded for (the kit's audit, which records no askers)."""
    environment = Environment() if environment is None else environment
    allowed = set(resolution.allowed) - {resolution.distribution}
    known = {os.path.realpath(path) for path in resolution.files}
    skipped = [os.path.realpath(directory) for directory in ignored]
    found: list[Finding] = []
    modules = list(modules)
    asked = asked or {}
    hosts = environment.host(str(_HOST_DIRECTORY)) if asked else frozenset()
    loaded = {os.path.realpath(file): name for name, file in modules
              if file is not None and name.split('.')[0] != HOST}

    def outside(kind: str, message: str) -> None:
        finding = Finding(kind, message)
        if finding not in found:
            found.append(finding)

    def owner(path: str) -> Optional[str]:
        owners = environment.owners(path)
        return owners[0].name if len(owners) == 1 else None

    def its_own(name: str, through: tuple[str, ...] = ()) -> bool:
        """Whether a distribution the plugin may run asked for the module ``name`` itself (above)."""
        asker = next((file for file in asked.get(name, ()) if not _in_stdlib(file)), None)
        if asker is None or os.path.realpath(asker) in known:
            return False
        holder = owner(asker)
        if holder == resolution.distribution or holder in hosts:
            return False
        if holder in allowed or holder in RUNTIME:
            return True
        via = loaded.get(os.path.realpath(asker))
        return via is not None and via not in through and its_own(via, (*through, name))

    for name, file in modules:
        if name.split('.')[0] == HOST:
            if name not in (HOST, INTERFACE):
                outside('import', f'{name}, a module of eeglayoutlab other than eeglayoutlab.plugins')
            continue
        if file is None or _in_stdlib(file):
            continue
        if os.path.realpath(file) in known:
            continue
        holder = owner(file)
        if holder == resolution.distribution:
            outside('import', f'{name}, a module of the plugin that its code does not import')
        elif holder not in allowed and not its_own(name):
            outside('import', f'{name}, a module of {holder or "no distribution"}, which its identity does not name')
    for kind, detail in events:
        if kind != 'open':
            outside(kind, str(detail))
            continue
        path = os.path.realpath(detail)
        if any(path == directory or path.startswith(directory + os.sep) for directory in skipped):
            continue
        # A bytecode cache, read or written, stands for its module's source.
        path = (_bytecode_source(path) if path.endswith('.pyc') else None) or path
        if path in known or _in_stdlib(path):
            continue
        holder = owner(path)
        if holder is None or holder == resolution.distribution or holder not in allowed:
            outside('open', f'{path}, a file of {holder or "no distribution"} that the identity does not name')
    return found


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m eeglayoutlab.adapters.extensions.resolver',
                                     description='What an installed plugin runs, and its entry of an identity.')
    parser.add_argument('distribution')
    parser.add_argument('group', choices=GROUPS)
    parser.add_argument('name')
    parser.add_argument('--json', action='store_true', help='print the whole document as JSON')
    args = parser.parse_args(argv)
    resolution = resolve(args.distribution, args.group, args.name)
    print(_json(resolution.document()) if args.json else resolution.report())
    return 1 if resolution.refusals else 0


if __name__ == '__main__':
    sys.exit(main())
