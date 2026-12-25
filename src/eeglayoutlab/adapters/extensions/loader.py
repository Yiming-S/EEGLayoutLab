"""The one loading boundary of plugins (design 0006, section 3; plan 0006, slice 5): the only call of
``EntryPoint.load()`` in the project, and what a loaded class declares, read as the host reads it.

A worker imports this module (the probe, ``eeglayoutlab.workers.extension_probe``; the workers that run plugins from
slice 7), so it stands on the standard library: it imports neither the service's schemas nor ``eeglayoutlab.plugins``,
which a plugin's own import brings in when it subclasses a protocol.

- ``fresh_bytecode()``: a block in which modules are imported with ``sys.pycache_prefix`` set to a fresh, empty
  directory of its own, removed at the end, so that no bytecode cache beside a plugin's sources (``__pycache__``),
  stale or planted, runs in place of what the resolver hashed (``resolver``, "Bytecode").
- ``load(group, name, target)``: the object the entry point ``name`` of ``eeglayoutlab.<group>`` names, ``target``
  (``module:attribute``, as the resolver read it from the installed metadata), through
  ``importlib.metadata.EntryPoint(...).load()``. Nothing else in the project loads an entry point
  (tests/plugins/test_loading_boundary.py).
- ``loaded_since(before)``: ``(name, file or None)`` of each module imported since ``before`` (a set of names of
  ``sys.modules``), sorted: what the probe checks the origins of and gives ``resolver.audited``.
- ``verified_sources(expected, namespaces)`` (plan 0006, review of slice 7): a block in which each module of
  ``expected``
  (``{name: (real path of its source, sha256[, path])}``, the source modules of a plugin's entry) is found by the
  block's finder alone, first on ``sys.meta_path``, at its witnessed file (``path``, else the real path), never by
  asking another finder: it is loaded by reading the file's bytes once, checking their SHA-256, and compiling exactly
  those bytes, no bytecode read or written (``VerifiedSource``). A module whose file is missing, cannot be read, or
  whose bytes are not the ones hashed is not loaded (``ImportError``) and is named in the block's ``changed``,
  whatever the plugin does with the error: an edit made between the hashing and the import, even one undone before
  the next hashing, is seen, and so is a file taken away and put back. ``loaded`` names the loader of each module the
  block verified; a module's ``__spec__.loader`` that is no longer that loader was not imported so (a reload, an
  import outside the block). Each namespace package above them (``namespaces``: ``{name: directories}``, the
  directories derived from the witnessed files below it) is found there too, by the same finder, at those
  directories alone: a directory that is missing is ``changed`` as a missing file is, so a module below it that
  cannot be imported is seen even though its own import is never asked for. A regular package is a source module of
  ``expected``. A resource the plugin reads, and an extension module, are not read through it. ``asked`` names, for
  every module the block's imports looked for, the files of the code that asked for it, nearest first (``_askers``):
  what ``resolver.audited`` tells a dependency's own import from the plugin's by. The probe, which verifies no
  source, opens the block with nothing expected for that alone.
- ``declaration_document(plugin, group)``: the declaration document of a class, member by member as
  ``options.declaration_document`` reads it (each member's class attribute, a property being no value; a noise
  model's and a metric's methods; a format's ``read`` and ``write``), as JSON values that a worker can write and the
  service checks with ``options.check_declaration``. It gives ``(document, None)``, or ``(None, (code, at))`` with
  ``code`` ``declaration`` (not a class, or a class whose attributes cannot be read) or ``method`` and ``at`` the
  method, as ``options`` refuses them. A value that JSON cannot hold (a set, an object, a number no double holds or
  that is not finite, an object with a key that is not a string, nesting deeper than ``DEPTH``) becomes ``null``,
  which the check refuses at the same place; a tuple is a list. ``tests/plugins/test_loading_boundary.py`` holds this
  reading equal to ``options.declaration_document`` on the same classes.
"""
from __future__ import annotations

from collections.abc import Mapping
import contextlib
import hashlib
import importlib.abc
import importlib.machinery
import importlib.metadata
import importlib.util
import math
import os
import shutil
import sys
import tempfile
import types
from typing import Any, Iterable, Iterator, Optional, Sequence

__all__ = ['GROUPS', 'MEMBERS', 'DEPTH', 'fresh_bytecode', 'load', 'loaded_since', 'declaration_document',
           'json_value', 'VerifiedSource', 'Verifier', 'verified_sources']

# The groups and the members of a declaration document in the order they are checked (``options.GROUPS`` and
# ``options.MEMBERS``, which a test holds equal; this module does not import that one, which needs the service's
# schemas).
GROUPS = ('noise_models', 'metrics', 'coordinate_formats')
_COMMON = ('api', 'label', 'description', 'option_schema', 'capabilities')
MEMBERS = types.MappingProxyType({
    'noise_models': (*_COMMON, 'calibration'),
    'metrics': (*_COMMON, 'outputs'),
    'coordinate_formats': (*_COMMON, 'suffixes', 'read', 'write'),
})
# The methods a class of a group must have, and the protocols whose empty methods a subclass inherits (by name in
# ``eeglayoutlab.plugins``, read from ``sys.modules``: a class can inherit from a protocol only once it is imported).
_METHODS = {'noise_models': ('covariance', 'describe'), 'metrics': ('compute', 'describe')}
_PROTOCOLS = {'noise_models': 'NoiseModel', 'metrics': 'LayoutMetric'}
_HALVES = (('read', 'CoordinateReader'), ('write', 'CoordinateWriter'))
_INTERFACE = 'eeglayoutlab.plugins'
# The deepest nesting of a declaration's values that is kept; deeper values are ``null``.
DEPTH = 64
_ABSENT = object()


@contextlib.contextmanager
def fresh_bytecode() -> Iterator[str]:
    """A block whose imports read and write bytecode only under a fresh, empty directory (its real path is given),
    removed at the end; ``sys.pycache_prefix`` is restored."""
    prefix = os.path.realpath(tempfile.mkdtemp(prefix='eeglayoutlab-load-'))
    saved = sys.pycache_prefix
    sys.pycache_prefix = prefix
    try:
        yield prefix
    finally:
        sys.pycache_prefix = saved
        shutil.rmtree(prefix, ignore_errors=True)


def load(group: str, name: str, target: str) -> Any:
    """The object that the entry point ``name`` of ``eeglayoutlab.<group>`` names by ``target``: the only
    ``EntryPoint.load()`` of the project. Whatever the import raises is raised."""
    if group not in GROUPS:
        raise ValueError(f'a plugin\'s group is one of {", ".join(GROUPS)}')
    point = importlib.metadata.EntryPoint(name=name, value=target, group=f'eeglayoutlab.{group}')
    return point.load()


def loaded_since(before: Iterable[str]) -> list[tuple[str, Optional[str]]]:
    """``(name, file)`` of each module in ``sys.modules`` that is not in ``before``, sorted by name; ``file`` is the
    module's ``__file__`` (``None`` for a namespace package, a built-in module or one without a file)."""
    known = set(before)
    found = []
    for name in sorted(set(sys.modules) - known):
        file = getattr(sys.modules.get(name), '__file__', None)
        found.append((name, file if isinstance(file, str) else None))
    return found


def _askers() -> tuple[str, ...]:
    """The files of the code that asked for the import a finder is answering, nearest first: the code file of each
    frame above the finder's, the interpreter's frozen modules (the import system's own frames) left out, a file once
    where frames follow each other in it."""
    files: list[str] = []
    frame = sys._getframe(2)
    while frame is not None:
        file = frame.f_code.co_filename
        if not file.startswith('<frozen ') and files[-1:] != [file]:
            files.append(file)
        frame = frame.f_back
    return tuple(files)


class VerifiedSource(importlib.machinery.SourceFileLoader):
    """The loader of a plugin's module whose source was hashed: its bytes are read once, checked against
    ``digest`` and compiled as read; no bytecode is read or written. Resources are read as ``SourceFileLoader``
    reads them (``importlib.resources``)."""

    def __init__(self, fullname: str, path: str, digest: str, verifier: Verifier):
        super().__init__(fullname, path)
        self.digest, self.verifier = digest, verifier

    def get_code(self, fullname: str) -> Any:
        try:
            data = self.get_data(self.path)
        except OSError:
            raise self.verifier.refuse(fullname, 'cannot be read') from None
        if hashlib.sha256(data).hexdigest() != self.digest:
            raise self.verifier.refuse(fullname, 'is not the source that was hashed')
        self.verifier.loaded[fullname] = self
        return self.source_to_code(data, self.path)


class Verifier(importlib.abc.MetaPathFinder):
    """The finder of ``verified_sources``, first on ``sys.meta_path``: a module of ``expected`` is found here alone,
    at its witnessed file, with a ``VerifiedSource``, and a namespace package of ``namespaces`` at its directories
    (no other finder is asked); ``changed`` names each module or namespace package whose file or directory was
    missing, unreadable or not the bytes hashed, ``loaded`` the loader of each module verified, ``asked`` who asked
    for each module looked for (``_askers``). The block that runs the plugin's code (``running._Loaded.running``) also
    sets ``held`` and ``found``."""

    def __init__(self, expected: Mapping[str, tuple], namespaces: Optional[Mapping[str, Sequence[str]]] = None):
        self.expected = dict(expected)
        self.namespaces = {name: tuple(places) for name, places in (namespaces or {}).items()}
        self.changed: list[str] = []
        self.loaded: dict[str, VerifiedSource] = {}
        self.asked: dict[str, tuple[str, ...]] = {}

    def refuse(self, fullname: str, why: str) -> ImportError:
        """Names ``fullname`` in ``changed`` (whatever the plugin then does with the error) and gives the error."""
        if fullname not in self.changed:
            self.changed.append(fullname)
        return ImportError(f'{fullname} {why}', name=fullname)

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> Any:
        self.asked[fullname] = _askers()
        wanted = self.expected.get(fullname)
        if wanted is None:
            places = self.namespaces.get(fullname)
            if places is None:
                return None
            if not all(os.path.isdir(place) for place in places):
                raise self.refuse(fullname, 'is missing')
            spec = importlib.machinery.ModuleSpec(fullname, None, is_package=True)
            spec.submodule_search_locations = list(places)
            return spec
        real, digest = wanted[0], wanted[1]
        origin = wanted[2] if len(wanted) > 2 else real
        if not real.endswith(tuple(importlib.machinery.SOURCE_SUFFIXES)):
            raise self.refuse(fullname, 'is not a source this loader verifies')
        if not os.path.isfile(real):
            raise self.refuse(fullname, 'is missing')
        return importlib.util.spec_from_file_location(fullname, origin,
                                                      loader=VerifiedSource(fullname, origin, digest, self))


@contextlib.contextmanager
def verified_sources(expected: Mapping[str, tuple],
                     namespaces: Optional[Mapping[str, Sequence[str]]] = None) -> Iterator[Verifier]:
    """A block whose imports of the modules of ``expected`` and of the namespace packages ``namespaces`` are verified
    (``Verifier``, above); the finder is removed at the end (wherever a plugin moved it)."""
    verifier = Verifier(expected, namespaces)
    sys.meta_path.insert(0, verifier)
    try:
        yield verifier
    finally:
        try:
            sys.meta_path.remove(verifier)
        except ValueError:  # a plugin took it off
            pass


def json_value(value: Any, depth: int = 0) -> Any:
    """``value`` as a JSON value (above): ``null`` for what JSON cannot hold, lists for tuples."""
    if depth > DEPTH:
        return None
    if value is None or value is True or value is False:
        return value
    if isinstance(value, str):
        return str(value)
    if isinstance(value, int):
        try:
            return int(value) if float(value) == value else None
        except OverflowError:
            return None
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, Mapping):
        keys = list(value)
        if not all(isinstance(key, str) for key in keys):
            return None
        return {str(key): json_value(value[key], depth + 1) for key in keys}
    if isinstance(value, (list, tuple)):
        return [json_value(item, depth + 1) for item in value]
    return None


def _protocol(name: str) -> Any:
    interface = sys.modules.get(_INTERFACE)
    return getattr(interface, name, None) if interface is not None else None


def _implements(plugin: type, method: str, protocol: str) -> bool:
    """Whether ``plugin`` has ``method``, other than the empty one of the protocol ``protocol`` it inherits by
    subclassing it (``options._implements``)."""
    found = getattr(plugin, method, None)
    interface = _protocol(protocol)
    return callable(found) and (interface is None or found is not getattr(interface, method, None))


def declaration_document(plugin: Any, group: str) -> tuple[Optional[dict], Optional[tuple[str, str]]]:
    """The declaration document of the class ``plugin`` of ``group`` as JSON values, or why there is none (above)."""
    if group not in GROUPS:
        raise ValueError(f'a plugin\'s group is one of {", ".join(GROUPS)}')
    if not isinstance(plugin, type):
        return None, ('declaration', '')
    try:
        for method in _METHODS.get(group, ()):
            if not _implements(plugin, method, _PROTOCOLS[group]):
                return None, ('method', method)
        document: dict[str, Any] = {}
        for member in MEMBERS[group]:
            if member in ('read', 'write'):
                continue
            value = getattr(plugin, member, _ABSENT)
            if value is not _ABSENT and not isinstance(value, property):
                document[member] = json_value(value)
        if group == 'coordinate_formats':
            for member, protocol in _HALVES:
                document[member] = _implements(plugin, member, protocol)
    except Exception:  # an attribute that raises when it is read (a descriptor, a metaclass)
        return None, ('declaration', '')
    return document, None
