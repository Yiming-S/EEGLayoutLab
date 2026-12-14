"""A plugin's entry in an identity's ``extensions`` member, its canonical text and its digests (design 0006, section 5;
plan 0006, slice 3). The standard library only: the readers of records and, from a later slice, the workers check an
entry with it, and neither may import the resolver or the service.

**The entry** of the plugin named ``name`` in ``group`` is ``extensions["<group>:<name>"]`` (``key``):

    {"distribution": "alpha-noise", "version": "0.1.0", "entry_point": "alpha_noise.model:Alpha",
     "code": {"alpha_noise": "<sha256>", "alpha_noise.model": "<sha256>", ...,
              "alpha-noise/alpha_noise/data/table.json": "<sha256>"},
     "distributions": {"dep-one": "1.0 py3-none-any", "dep-two": "1.0 pyh0_0", ...}}

- ``distribution`` is the name of the plugin's distribution, normalized (PEP 503: lower case, each run of ``-``,
  ``_`` and ``.`` one ``-``), and ``version`` its version as its metadata states it.
- ``entry_point`` is the entry point's target, ``module:attribute``, as the metadata states it (without spaces).
- ``code`` is the SHA-256 of each of the plugin's own modules that its entry point reaches, by module name, sorted;
  then each resource those modules declare, named ``<distribution>/<path>``, where ``path`` is the file's path below
  the directory its package is imported from (``alpha_noise/data/table.json``), sorted. A namespace package has no
  file and no entry. No path of the machine is in it, so a wheel and an editable install of the same bytes have the
  same ``code``.
- ``distributions`` is ``{name: value}`` of the distributions the plugin's code depends on, sorted (the resolver says
  which, and each value is ``"<version> <build>"`` as design 0003, section 3 enters a distribution).

**The canonical form** (``check_entry``, ``text``). The members in the order above; ``code`` modules first, then
resources, each part sorted; ``distributions`` sorted. Sorted means in UTF-16 code-unit order, the order of
JavaScript's ``sort`` and of 0001 decision 4; the names an entry may hold are ASCII (module names are ASCII
identifiers joined by dots, resource paths printable ASCII, distribution names normalized), so that order is also the
order of their bytes and of Python's ``sorted``. One rule of ``JSON.stringify`` would reorder a name: an array index
(a decimal integer below 2^32 - 1 without a leading zero) comes first, in numeric order. No module or resource name
can be one; a distribution's normalized name can (``"123"``), so ``distributions`` holds such names first, in numeric
order, as ``JSON.stringify`` writes them. ``text`` is then the ``JSON.stringify`` text of the entry: no space, strings
as ``JSON.stringify`` escapes them, encoded in UTF-8, and every string well-formed (no lone surrogate). The text is
written here (``_stringify``), not by Python's ``json``, whose spelling is not ``JSON.stringify``'s, nor by
``schemas.jsjson``, a module of the service that the workers that will check an entry cannot import; an entry holds
strings and objects alone, and a test holds the text equal to ``jsjson``'s.

**The digests**, as ``adapters/code_identity.py`` computes ``provenance.code_sha256`` of an identity's own ``code``:

- ``code_sha256`` is the host's formula (``code_identity.digest``): the SHA-256 of the ``JSON.stringify`` text of
  ``code`` with all its names sorted together, modules and resources mixed (``alpha-noise/...`` sorts before
  ``alpha_noise``). It is not the digest of ``code`` as the entry stores and shows it, modules first and then
  resources: the two orders differ whenever a resource sorts before a module.
- ``identity_sha256`` is the SHA-256 of ``text``, the whole entry in its canonical form.

A record stores the entry itself, so both can be checked again from it (``check_entry`` puts a stored entry back in
the canonical form; JSON keeps every member and value, and only the order of members can be lost on the way).
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping

__all__ = ['MEMBERS', 'key', 'entry', 'check_entry', 'text', 'code_sha256', 'identity_sha256', 'extensions']

MEMBERS = ('distribution', 'version', 'entry_point', 'code', 'distributions')

_IDENTIFIER = r'[A-Za-z_][A-Za-z0-9_]*'
_MODULE = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_ENTRY_POINT = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*:{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_DISTRIBUTION = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
# A resource's path below its distribution's name: printable ASCII without a backslash, parts neither empty nor
# ``.`` or ``..``.
_RESOURCE_PATH = re.compile(r'[ -\[\]-~]+')
_SHA256 = re.compile(r'[0-9a-f]{64}')
_MAX_ARRAY_INDEX = 2**32 - 2


def _utf16(name: str) -> bytes:
    return name.encode('utf-16-be', 'surrogatepass')


def _is_index(name: str) -> bool:
    """Whether ``JSON.stringify`` holds ``name`` as an array index, first and in numeric order."""
    return (0 < len(name) <= 10 and name.isascii() and name.isdigit() and (name == '0' or name[0] != '0')
            and int(name) <= _MAX_ARRAY_INDEX)


def _js_order(names) -> list[str]:
    """``names`` in the order ``JSON.stringify`` writes the members of an object made in UTF-16 order."""
    names = list(names)
    return (sorted((name for name in names if _is_index(name)), key=int)
            + sorted((name for name in names if not _is_index(name)), key=_utf16))


# How ``JSON.stringify`` writes the control characters that have a short escape; the others are ``\u00xx``.
_ESCAPES = {'"': '\\"', '\\': '\\\\', '\b': '\\b', '\f': '\\f', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


def _quote(value: str) -> str:
    """A string as ``JSON.stringify`` writes it (well-formed: ``check_entry`` lets no lone surrogate in)."""
    return '"' + ''.join(_ESCAPES.get(char) or (f'\\u{ord(char):04x}' if char < ' ' else char) for char in value) + '"'


def _stringify(value: Mapping) -> str:
    """``JSON.stringify`` of an object whose values are strings or such objects, in its members' order (an entry's
    canonical order is the one ``JSON.stringify`` writes, ``_js_order``)."""
    return '{' + ','.join(f'{_quote(name)}:{_quote(item) if isinstance(item, str) else _stringify(item)}'
                          for name, item in value.items()) + '}'


def _well_formed(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:  # a lone surrogate, which no UTF-8 text holds
        return False
    return True


def _resource(name: str, distribution: str) -> bool:
    head, separator, path = name.partition('/')
    return (head == distribution and bool(separator) and bool(_RESOURCE_PATH.fullmatch(path))
            and not any(part in ('', '.', '..') for part in path.split('/')))


def key(group: str, name: str) -> str:
    """The name of a plugin's entry in ``extensions``: ``<group>:<name>``."""
    return f'{group}:{name}'


def entry(distribution: str, version: str, entry_point: str, modules: Mapping[str, str],
          resources: Mapping[str, str], distributions: Mapping[str, str]) -> dict:
    """The entry, in its canonical form, from its parts: ``modules`` and ``resources`` are ``{name: sha256}``,
    ``distributions`` ``{name: value}``. Raises ``ValueError`` for a part that no canonical entry holds (a name or a
    value outside the forms above, a module name with ``/``, a resource not under the distribution's name)."""
    if set(modules) & set(resources):
        raise ValueError('a name is both a module and a resource')
    if any('/' in name for name in modules) or any('/' not in name for name in resources):
        raise ValueError('a module name holds "/" or a resource name does not')
    return check_entry({'distribution': distribution, 'version': version, 'entry_point': entry_point,
                        'code': {**modules, **resources}, 'distributions': dict(distributions)})


def check_entry(value: Any) -> dict:
    """``value``, an entry as a record stores it, in its canonical form; ``ValueError`` names what is not an entry."""
    if not isinstance(value, dict) or set(value) != set(MEMBERS):
        raise ValueError(f'an entry has exactly the members {", ".join(MEMBERS)}')
    distribution, version, target = value['distribution'], value['version'], value['entry_point']
    if not isinstance(distribution, str) or not _DISTRIBUTION.fullmatch(distribution):
        raise ValueError('distribution is a normalized distribution name')
    if not _well_formed(version):
        raise ValueError('version is a nonempty, well-formed string')
    if not isinstance(target, str) or not _ENTRY_POINT.fullmatch(target):
        raise ValueError('entry_point is a target "module:attribute"')
    code, depends = value['code'], value['distributions']
    if not isinstance(code, dict) or not code:
        raise ValueError('code is a nonempty object')
    for name, digest in code.items():
        if not isinstance(name, str) or not (_MODULE.fullmatch(name) or _resource(name, distribution)):
            raise ValueError(f'code names a module or a resource of {distribution}: {name!r}')
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError(f'code gives a SHA-256 in lower-case hexadecimal for {name!r}')
    if not isinstance(depends, dict):
        raise ValueError('distributions is an object')
    for name, given in depends.items():
        if not isinstance(name, str) or not _DISTRIBUTION.fullmatch(name) or name == distribution:
            raise ValueError(f'distributions names other distributions by their normalized names: {name!r}')
        if not _well_formed(given):
            raise ValueError(f'distributions gives a nonempty, well-formed string for {name!r}')
    modules = sorted((name for name in code if '/' not in name), key=_utf16)
    resources = sorted((name for name in code if '/' in name), key=_utf16)
    return {'distribution': distribution, 'version': version, 'entry_point': target,
            'code': {name: code[name] for name in (*modules, *resources)},
            'distributions': {name: depends[name] for name in _js_order(depends)}}


def text(value: Mapping) -> bytes:
    """The canonical text of an entry: ``JSON.stringify`` of its canonical form, in UTF-8."""
    return _stringify(check_entry(dict(value))).encode('utf-8')


def code_sha256(value: Mapping) -> str:
    """The SHA-256 of ``code`` as one value, by the host's formula (``adapters.code_identity.digest``): over the
    ``JSON.stringify`` text of ``code`` with all its names sorted, modules and resources together, which is not the
    order the entry stores ``code`` in (modules first) and so not the digest of the stored member's text."""
    code = check_entry(dict(value))['code']
    return hashlib.sha256(_stringify({name: code[name] for name in sorted(code)}).encode('utf-8')).hexdigest()


def identity_sha256(value: Mapping) -> str:
    """The SHA-256 of the whole entry: of ``text``."""
    return hashlib.sha256(text(value)).hexdigest()


def extensions(entries: Mapping[str, Mapping]) -> dict:
    """The ``extensions`` member of an identity: ``{key: entry}``, each entry canonical, the keys in UTF-16 order."""
    for name in entries:
        if not isinstance(name, str) or name.count(':') != 1:
            raise ValueError(f'an entry of extensions is named "<group>:<name>": {name!r}')
    return {name: check_entry(dict(entries[name])) for name in sorted(entries, key=_utf16)}
