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
import importlib.metadata
import math
import os
import shutil
import sys
import tempfile
import types
from typing import Any, Iterable, Iterator, Optional

__all__ = ['GROUPS', 'MEMBERS', 'DEPTH', 'fresh_bytecode', 'load', 'loaded_since', 'declaration_document',
           'json_value']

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
