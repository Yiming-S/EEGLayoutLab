"""A plugin's entry in an identity's ``extensions`` member, its canonical text and its digests (design 0006, section 5;
plan 0006, slice 3). The standard library only: the readers of records and, from a later slice, the workers check an
entry with it, and neither may import the resolver or the service.

**The entry** of the plugin named ``name`` in ``group`` is ``extensions["<group>:<name>"]`` (``key``):

    {"distribution": "alpha-noise", "version": "0.1.0", "entry_point": "alpha_noise.model:Alpha",
     "code": {"alpha_noise": "<sha256>", "alpha_noise.model": "<sha256>", ...,
              "alpha-noise/alpha_noise/data/table.json": "<sha256>"},
     "distributions": {"dep-one": "1.0 py3-none-any", "dep-two": "1.0 pyh0_0", ...},
     "declaration_sha256": "<sha256>"}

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
- ``declaration_sha256`` (plan 0006, review of slice 7; a departure from design 0006, section 5, which the plan
  records) is the SHA-256 of the declaration document the loaded class gives, as the host reads it
  (``loader.declaration_document``: member by member, as JSON values), in its ``JSON.stringify`` text
  (``declaration_text``: every object's keys sorted in UTF-16 order, an array index first as ``JSON.stringify`` puts
  it, a list in its order, numbers as ``Number::toString`` writes them in a decimal context of the module's own,
  strings as ``JSON.stringify`` escapes them, a lone surrogate escaped, in UTF-8; so one declaration has one text in
  every process, whatever its hash seed: a declaration built from a set does not change with it). The probe reads it
  when it loads the plugin, and the process that runs the plugin reads it again from the class it loaded, before
  anything is computed: a different document is ``changed``. For a plugin whose code decides
  its declaration it adds nothing; for one whose declaration depends on anything else, a probe that reads another
  declaration forms another entry, and so another key.

The first five members are what the resolver reads from the files, before anything is imported (``resolved``,
``check_resolved``); the entry is that part and ``declaration_sha256`` (``entry``, ``check_entry``).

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

import decimal
import hashlib
import math
import re
from typing import Any, Mapping

__all__ = ['RESOLVED', 'MEMBERS', 'key', 'resolved', 'check_resolved', 'entry', 'check_entry', 'text', 'code_sha256',
           'identity_sha256', 'extensions', 'declaration_text', 'declaration_sha256']

# What the resolver reads from the files, and the entry: that and the digest of the declaration.
RESOLVED = ('distribution', 'version', 'entry_point', 'code', 'distributions')
MEMBERS = (*RESOLVED, 'declaration_sha256')

_IDENTIFIER = r'[A-Za-z_][A-Za-z0-9_]*'
_MODULE = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_ENTRY_POINT = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*:{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_DISTRIBUTION = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
# A resource's path below its distribution's name: printable ASCII without a backslash, parts neither empty nor
# ``.`` or ``..``.
_RESOURCE_PATH = re.compile(r'[ -\[\]-~]+')
_SHA256 = re.compile(r'[0-9a-f]{64}')
_MAX_ARRAY_INDEX = 2**32 - 2
# The deepest nesting ``declaration_text`` writes: the loader's (``loader.DEPTH``, deeper values are ``null``) and the
# document itself.
_DECLARATION_DEPTH = 66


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


def resolved(distribution: str, version: str, entry_point: str, modules: Mapping[str, str],
             resources: Mapping[str, str], distributions: Mapping[str, str]) -> dict:
    """What the resolver reads of an entry, in its canonical form, from its parts: ``modules`` and ``resources`` are
    ``{name: sha256}``, ``distributions`` ``{name: value}``. Raises ``ValueError`` for a part that no canonical entry
    holds (a name or a value outside the forms above, a module name with ``/``, a resource not under the
    distribution's name)."""
    if set(modules) & set(resources):
        raise ValueError('a name is both a module and a resource')
    if any('/' in name for name in modules) or any('/' not in name for name in resources):
        raise ValueError('a module name holds "/" or a resource name does not')
    return check_resolved({'distribution': distribution, 'version': version, 'entry_point': entry_point,
                           'code': {**modules, **resources}, 'distributions': dict(distributions)})


def entry(part: Mapping[str, Any], declaration_sha256: str) -> dict:
    """The entry, in its canonical form: what the resolver read (``resolved``) and the digest of the declaration."""
    return check_entry({**dict(part), 'declaration_sha256': declaration_sha256})


def _checked(value: Any, members: tuple[str, ...]) -> dict:
    if not isinstance(value, dict) or set(value) != set(members):
        raise ValueError(f'an entry has exactly the members {", ".join(members)}')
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
    found = {'distribution': distribution, 'version': version, 'entry_point': target,
             'code': {name: code[name] for name in (*modules, *resources)},
             'distributions': {name: depends[name] for name in _js_order(depends)}}
    if 'declaration_sha256' in members:
        digest = value['declaration_sha256']
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError('declaration_sha256 is a SHA-256 in lower-case hexadecimal')
        found['declaration_sha256'] = digest
    return found


def check_resolved(value: Any) -> dict:
    """``value``, what the resolver read of an entry (``RESOLVED``), in its canonical form; ``ValueError`` names what
    is not one."""
    return _checked(value, RESOLVED)


def check_entry(value: Any) -> dict:
    """``value``, an entry as a record stores it, in its canonical form; ``ValueError`` names what is not an entry."""
    return _checked(value, MEMBERS)


def text(value: Mapping) -> bytes:
    """The canonical text of an entry: ``JSON.stringify`` of its canonical form, in UTF-8."""
    return _stringify(check_entry(dict(value))).encode('utf-8')


def code_sha256(value: Mapping) -> str:
    """The SHA-256 of ``code`` as one value (of an entry, or of what the resolver read of one), by the host's formula
    (``adapters.code_identity.digest``): over the
    ``JSON.stringify`` text of ``code`` with all its names sorted, modules and resources together, which is not the
    order the entry stores ``code`` in (modules first) and so not the digest of the stored member's text."""
    code = _checked(dict(value), MEMBERS if 'declaration_sha256' in value else RESOLVED)['code']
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


# --- The declaration's digest ------------------------------------------------------------------------------------------

# The decimal context of ``_js_number``: precise beyond the 17 digits of a double, no trap.
_DECIMAL = decimal.Context(prec=40, rounding=decimal.ROUND_HALF_EVEN, Emin=-999999, Emax=999999, traps=[])


def _js_number(value: Any) -> str:
    """``Number::toString`` of an integer or a finite double (an integer is written as the double it is)."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('a number of a declaration is finite')
    if number == 0:
        return '0'  # also -0
    sign = '-' if number < 0 else ''
    # repr() is the shortest round-trip decimal, the digits ECMAScript selects; normalized in a context of this
    # module's own, never the process's (which a plugin may change).
    _, digit_tuple, exponent = decimal.Decimal(repr(abs(number))).normalize(_DECIMAL).as_tuple()
    digits = ''.join(map(str, digit_tuple))
    k = len(digits)
    n = exponent + k  # number = 0.digits * 10**n
    if k <= n <= 21:
        text = digits + '0' * (n - k)
    elif 0 < n <= 21:
        text = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        text = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        mantissa = digits if k == 1 else digits[0] + '.' + digits[1:]
        text = f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + text


def _js_quote(value: str) -> str:
    """A string as well-formed ``JSON.stringify`` writes it: ``_quote``, and a lone surrogate as ``\\uXXXX``."""
    data = value.encode('utf-16-le', 'surrogatepass')
    units = [data[index] | data[index + 1] << 8 for index in range(0, len(data), 2)]
    out = []
    index = 0
    while index < len(units):
        unit = units[index]
        if 0xD800 <= unit <= 0xDBFF and index + 1 < len(units) and 0xDC00 <= units[index + 1] <= 0xDFFF:
            out.append(chr(0x10000 + ((unit - 0xD800) << 10) + (units[index + 1] - 0xDC00)))
            index += 2
            continue
        if 0xD800 <= unit <= 0xDFFF:
            out.append(f'\\u{unit:04x}')
        else:
            character = chr(unit)
            out.append(_ESCAPES.get(character) or (f'\\u{unit:04x}' if unit < 0x20 else character))
        index += 1
    return '"' + ''.join(out) + '"'


def _declaration_text(value: Any, depth: int) -> str:
    if depth > _DECLARATION_DEPTH:
        raise ValueError('a declaration is nested too deeply')
    if value is None:
        return 'null'
    if value is True or value is False:
        return 'true' if value else 'false'
    if type(value) in (int, float):
        return _js_number(value)
    if type(value) is str:
        return _js_quote(value)
    if type(value) is dict:
        if not all(type(name) is str for name in value):
            raise ValueError('a key of a declaration is a string')
        # Keys sorted (UTF-16 order; an integer-like key first, as JSON.stringify puts it), so that a declaration
        # built from a set or a dict of another order has one text; a list keeps its order.
        names = sorted((name for name in value if _is_index(name)), key=int)
        names += sorted((name for name in value if not _is_index(name)), key=_utf16)
        return '{' + ','.join(f'{_js_quote(name)}:{_declaration_text(value[name], depth + 1)}' for name in names) + '}'
    if type(value) is list:
        return '[' + ','.join(_declaration_text(item, depth + 1) for item in value) + ']'
    raise ValueError('a declaration holds JSON values only')


def declaration_text(document: Any) -> bytes:
    """The ``JSON.stringify`` text of a declaration document as the host reads it (``loader.declaration_document``:
    plain dicts, lists, strings, integers, finite floats, booleans and ``None``) with every object's keys sorted, in
    UTF-8; ``ValueError`` for anything else (the module's ``declaration_sha256``). It is the same in every process
    whatever its hash seed or decimal context."""
    if type(document) is not dict:
        raise ValueError('a declaration is an object')
    return _declaration_text(document, 0).encode('utf-8')


def declaration_sha256(document: Any) -> str:
    """The entry's ``declaration_sha256`` of a declaration document: the SHA-256 of ``declaration_text``."""
    return hashlib.sha256(declaration_text(document)).hexdigest()
