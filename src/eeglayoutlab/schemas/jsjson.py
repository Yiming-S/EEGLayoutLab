"""JavaScript JSON and number semantics needed to reproduce Node request keys byte for byte.

Node computes cache keys as SHA-256 of ``JSON.stringify(...)`` over values from
``JSON.parse``. Python's ``json`` differs in number spelling (``1.0`` vs ``1``,
``1e-07`` vs ``1e-7``, ``-0.0`` vs ``0``), accepts ``NaN``/``Infinity``, keeps
integers exact, keeps integer-like keys in insertion order, and slices strings by
code point rather than UTF-16 unit. The functions here follow ECMA-262 instead.
"""
from __future__ import annotations

import copy
import hashlib
import json
from json.decoder import scanstring
import math
import os
import re
from decimal import Decimal
from typing import Any, Optional

__all__ = [
    'JSONSyntaxError', 'PreEncodedDict', 'parse', 'stringify', 'stringify_bytes', 'encode', 'pre_encode', 'raw_bytes',
    'encode_with_raw', 'sha256_hex', 'sha256_pre_encoded', 'number_to_string', 'is_array_index',
    'is_number', 'to_number', 'is_integer', 'hypot', 'round_half_up',
    'equals_to_precision', 'slice_utf16', 'JS_TRIM', 'js_trim',
]


# --- JSON.parse -------------------------------------------------------------

class JSONSyntaxError(ValueError):
    """Text that ``JSON.parse`` refuses with a ``SyntaxError``. The message is Python's, not V8's."""

    name = 'SyntaxError'


def _reject_constant(name: str) -> Any:
    raise ValueError(f'JSON.parse rejects {name}')


def parse(text: str) -> Any:
    """``JSON.parse(text)``: every number is an IEEE double; NaN/Infinity literals are rejected.

    ``parse_int=float`` mirrors JavaScript, where ``2026`` and ``2026.0`` are the
    same value, and avoids Python's 4300-digit integer limit. A leading BOM is
    rejected by both parsers. Text that is not JSON raises ``JSONSyntaxError`` (a ``ValueError``).
    """
    if not isinstance(text, str):
        raise TypeError('parse expects str; decode bytes first')
    try:
        try:
            return json.loads(text, parse_constant=_reject_constant, parse_int=float)
        except RecursionError:
            # V8 parses any nesting depth; Python's scanner stops near the recursion limit (about 1,000 levels on
            # 3.11). Node ignores unknown design fields, so a deeply nested one can sit in an accepted request.
            return _parse_iterative(text)
    except JSONSyntaxError:
        raise
    except ValueError as error:
        raise JSONSyntaxError(str(error)) from None


_JSON_WHITESPACE = ' \t\n\r'
# ASCII digits only: JSON.parse, like Python's C scanner, rejects other Unicode digits.
_JSON_NUMBER = re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?')


def _skip(text: str, index: int) -> int:
    while index < len(text) and text[index] in _JSON_WHITESPACE:
        index += 1
    return index


def _key(text: str, index: int) -> tuple[str, int]:
    if not text.startswith('"', index):
        raise ValueError(f'JSON.parse expects a property name at {index}')
    key, index = scanstring(text, index + 1, True)
    index = _skip(text, index)
    if not text.startswith(':', index):
        raise ValueError(f'JSON.parse expects ":" at {index}')
    return key, _skip(text, index + 1)


def _parse_iterative(text: str) -> Any:
    """``JSON.parse`` without recursion, with the same results as the ``json.loads`` call in ``parse``."""
    stack: list[list[Any]] = []  # open containers: [list] or [dict, pending key]
    index = _skip(text, 0)
    while True:
        if index >= len(text):
            raise ValueError('JSON.parse: unexpected end of input')
        char = text[index]
        if char in '[{':
            index = _skip(text, index + 1)
            if text.startswith(']' if char == '[' else '}', index):
                value, index = ([] if char == '[' else {}), index + 1
            elif char == '[':
                stack.append([[]])
                continue
            else:
                key, index = _key(text, index)
                stack.append([{}, key])
                continue
        elif char == '"':
            value, index = scanstring(text, index + 1, True)
        elif match := _JSON_NUMBER.match(text, index):
            value, index = float(match.group()), match.end()
        elif text.startswith('true', index):
            value, index = True, index + 4
        elif text.startswith('false', index):
            value, index = False, index + 5
        elif text.startswith('null', index):
            value, index = None, index + 4
        else:
            raise ValueError(f'JSON.parse: unexpected character at {index}')
        # Attach the value to the open containers, closing every one that ends here.
        while True:
            index = _skip(text, index)
            if not stack:
                if index != len(text):
                    raise ValueError(f'JSON.parse: unexpected data at {index}')
                return value
            frame = stack[-1]
            container = frame[0]
            if isinstance(container, dict):
                container[frame[1]] = value  # a repeated key keeps its first position and takes the last value
                closing = '}'
            else:
                container.append(value)
                closing = ']'
            if text.startswith(',', index):
                index = _skip(text, index + 1)
                if isinstance(container, dict):
                    frame[1], index = _key(text, index)
                break
            if not text.startswith(closing, index):
                raise ValueError(f'JSON.parse expects "," or "{closing}" at {index}')
            stack.pop()
            value, index = container, index + 1


def decode_body(body: bytes) -> str:
    """Node's ``Buffer.toString()`` of a whole body: UTF-8 with U+FFFD replacement, BOM kept."""
    return body.decode('utf-8', errors='replace')


# --- String.prototype.trim ----------------------------------------------------

# ECMAScript WhiteSpace and LineTerminator, which String.prototype.trim removes.
# Python's str.strip differs: it removes U+0085 and U+001C-U+001F but keeps U+FEFF.
JS_TRIM = frozenset('\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a'
                    '\u2028\u2029\u202f\u205f\u3000\ufeff')


def js_trim(text: str) -> str:
    """``text.trim()``."""
    start, end = 0, len(text)
    while start < end and text[start] in JS_TRIM:
        start += 1
    while end > start and text[end - 1] in JS_TRIM:
        end -= 1
    return text[start:end]


# --- JSON.stringify ---------------------------------------------------------

_MAX_SAFE_INTEGER = 2**53


def number_to_string(value: float) -> str:
    """ECMA-262 Number::toString(10), with JSON.stringify's NaN/Infinity -> null."""
    # Exact shortcuts. repr() writes a float positionally only for 1e-4 <= |x| < 1e16, inside ECMAScript's positional
    # range 1e-6 <= |x| < 1e21, with the same shortest round-trip digits, so the text is repr() without a final '.0'.
    # type() rather than isinstance() leaves bools, int subclasses and numpy scalars to the general path.
    kind = type(value)
    if kind is float:
        text = repr(value)
        if 'e' not in text and 'n' not in text:  # not exponent form, not inf or nan
            if value == 0:
                return '0'  # also -0
            return text[:-2] if text.endswith('.0') else text
    elif kind is int and -_MAX_SAFE_INTEGER <= value <= _MAX_SAFE_INTEGER:
        return str(value)  # an exact double
    return _number_to_string_slow(value)


def _number_to_string_slow(value: float) -> str:
    """``number_to_string`` for every value, through ``Decimal``. A float subclass (``numpy.float64``) is written as
    its double; anything else that is not an ``int`` or a ``float`` (``numpy.float32``, ``numpy.int64``, ``Decimal``)
    raises ``TypeError``."""
    if isinstance(value, bool):
        raise TypeError('bool is not a number')
    if isinstance(value, int):
        try:
            value = float(value)
        except OverflowError:
            return 'null'
    elif isinstance(value, float):
        value = float(value)  # a float subclass (numpy.float64), whose repr() is not the shortest decimal
    else:
        raise TypeError(f'not a number: {type(value).__name__}')
    if not math.isfinite(value):
        return 'null'
    if value == 0:
        return '0'  # also -0
    sign = '-' if value < 0 else ''
    # repr() is the shortest round-trip decimal, the same digit string ECMAScript selects.
    _, digit_tuple, exponent = Decimal(repr(abs(value))).normalize().as_tuple()
    digits = ''.join(map(str, digit_tuple))
    k = len(digits)
    n = exponent + k  # value = 0.digits * 10**n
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


_SHORT_ESCAPES = {0x08: '\\b', 0x09: '\\t', 0x0A: '\\n', 0x0C: '\\f', 0x0D: '\\r', 0x22: '\\"', 0x5C: '\\\\'}


def _utf16_units(text: str) -> list[int]:
    data = text.encode('utf-16-le', errors='surrogatepass')
    return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]


# What QuoteJSONString changes: code units below U+0020, '"', '\\' and surrogates. A Python str holds a non-BMP
# character as one code point, so a surrogate here is a lone one or half of a pair stored as two code points.
_QUOTE_SPECIAL = re.compile(r'[\x00-\x1f"\\\ud800-\udfff]')


def quote(text: str) -> str:
    """ECMA-262 QuoteJSONString over UTF-16 code units (well-formed JSON.stringify)."""
    if _QUOTE_SPECIAL.search(text) is None:
        return '"' + text + '"'  # nothing to escape: U+007F, U+2028, U+2029, U+FEFF and non-BMP text are written as is
    return _quote_slow(text)


def _quote_slow(text: str) -> str:
    """``quote`` for every string, one UTF-16 code unit at a time."""
    units = _utf16_units(text)
    out: list[str] = ['"']
    i = 0
    while i < len(units):
        u = units[i]
        if 0xD800 <= u <= 0xDBFF and i + 1 < len(units) and 0xDC00 <= units[i + 1] <= 0xDFFF:
            out.append(chr(0x10000 + ((u - 0xD800) << 10) + (units[i + 1] - 0xDC00)))
            i += 2
            continue
        if u in _SHORT_ESCAPES:
            out.append(_SHORT_ESCAPES[u])
        elif u < 0x20 or 0xD800 <= u <= 0xDFFF:
            out.append(f'\\u{u:04x}')
        else:
            out.append(chr(u))
        i += 1
    out.append('"')
    return ''.join(out)


_MAX_ARRAY_INDEX = 2**32 - 2


def is_array_index(key: str) -> bool:
    """ECMA-262 array index: the canonical decimal string of an integer from 0 to 2**32 - 2.

    ``"0"`` and ``"17"`` are indices; ``"01"``, ``"-1"``, ``"1.5"``, ``"4294967295"`` and non-ASCII digits
    such as ``"²"`` or ``"٣"`` are ordinary keys.
    """
    # The length test comes first: 2**32 - 2 has 10 digits, and int() refuses more than 4300.
    return (0 < len(key) <= 10 and key.isascii() and key.isdigit() and (key == '0' or key[0] != '0')
            and int(key) <= _MAX_ARRAY_INDEX)


def _own_keys(value: dict) -> list[str]:
    """OrdinaryOwnPropertyKeys: array indices in ascending numeric order, then the other keys in insertion order."""
    for key in value:
        if not isinstance(key, str):
            raise TypeError('object keys must be strings')
    indices = sorted((key for key in value if is_array_index(key)), key=int)
    if not indices:
        return list(value)
    return indices + [key for key in value if not is_array_index(key)]


def _gap_string(indent: int | str | None) -> str:
    if indent is None or isinstance(indent, bool):
        return ''
    if isinstance(indent, int):
        return ' ' * min(max(indent, 0), 10)
    if isinstance(indent, str):
        return indent[:10]
    return ''


def stringify(value: Any, indent: int | str | None = None) -> str:
    """``JSON.stringify(value, null, indent)`` for JSON data: JavaScript own-key order, JS numbers.

    Keys are written in V8's order for ordinary objects (ECMA-262 OrdinaryOwnPropertyKeys): array-index keys
    (``is_array_index``) first in ascending numeric order, then every other key in insertion order. This is
    the order ``JSON.parse`` gives an object, so ``stringify(parse(text))`` equals Node's
    ``JSON.stringify(JSON.parse(text))``; worker results with keys such as ``"1"`` and ``"-1"`` hash as in Node.

    When ``indent`` is positive (or a non-empty string), non-empty objects and arrays are indented with ``gap``
    per nesting level and ``": "`` after each property name, while empty ``{}`` and ``[]`` remain compact,
    matching ``JSON.stringify(value, null, indent)`` byte for byte.

    Absent optional fields must be left out of the dict by the caller, as Node
    builds objects with conditional spreads; ``None`` is serialized as ``null``.

    It does not recurse, so like V8 it writes any nesting depth that ``parse`` accepts.
    """
    gap = _gap_string(indent)
    if not isinstance(value, (list, tuple, dict)):
        return _scalar(value)
    out: list[str] = []
    # Open containers: [iterator of (prefix, child), closing bracket, nothing written yet, depth].
    stack: list[list[Any]] = []
    child = value
    while True:
        depth = len(stack)
        if isinstance(child, dict):
            out.append('{')
            stack.append([_members(child, bool(gap)), '}', True, depth])
        elif isinstance(child, (list, tuple)):
            out.append('[')
            stack.append([_items(child), ']', True, depth])
        else:
            out.append(_scalar(child))
        while stack:
            frame = stack[-1]
            entry = next(frame[0], None)
            if entry is None:
                if not frame[2] and gap:
                    out.append('\n' + gap * frame[3])
                out.append(frame[1])
                stack.pop()
                continue
            step = ('\n' + gap * (frame[3] + 1)) if gap else ''
            if frame[2]:
                frame[2] = False
                if step:
                    out.append(step)
            else:
                out.append(',' + step)
            out.append(entry[0])
            child = entry[1]
            break
        else:
            return ''.join(out)


def _members(value: dict, spaced: bool = False):
    keys = _own_keys(value)  # checked before anything of the object is written
    sep = ': ' if spaced else ':'
    return ((quote(key) + sep, value[key]) for key in keys)


def _items(value):
    return (('', item) for item in value)


def _scalar(value: Any) -> str:
    if value is None:
        return 'null'
    if value is True:
        return 'true'
    if value is False:
        return 'false'
    if isinstance(value, (int, float)):
        return number_to_string(value)
    if isinstance(value, str):
        return quote(value)
    raise TypeError(f'not JSON data: {type(value).__name__}')


# --- encode: stringify's bytes through the standard library's C encoder ---------------------------------------
#
# json.dumps(value, ensure_ascii=False, separators=(',', ':')) writes JSON data as stringify does apart from:
# - numbers: a float is repr()'s text, which differs from Number::toString only by a final '.0' (integral values),
#   '-0.0' (ECMAScript writes 0) and the exponent forms repr() uses outside 1e-4 <= |x| < 1e16 (e-05 and e-06,
#   which ECMAScript writes positionally; e-07 to e-09, which it writes without the leading zero; e+16 to e+20,
#   positional again); an int past 2**53 is written exactly where ECMAScript writes its double;
# - keys: array-index keys stay in insertion order where V8 writes them first (``_v8_ordered``);
# - NaN and infinities (refused here: allow_nan=False) and lone surrogates (left in the text, so encoding to UTF-8
#   fails); strings are otherwise escaped as QuoteJSONString escapes them.
# ``encode`` orders such keys, rewrites the number tokens and leaves every other case to ``stringify``.
_NUMBER_END = rb'(?=[,\]}]|\Z)'
_STRING = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"')
_INDEX_KEY = re.compile(rb'"(?:0|[1-9][0-9]*)":')
_REPR_EXPONENT = re.compile(rb'e(?:-0[1-9]|\+(?:1[6-9]|20))' + _NUMBER_END)
_REPR_NEGATIVE_ZERO = re.compile(rb'-0\.0' + _NUMBER_END)
_REPR_POINT_ZERO = re.compile(rb'\.0' + _NUMBER_END)
_REPR_FIXES = (_REPR_EXPONENT, _REPR_NEGATIVE_ZERO, _REPR_POINT_ZERO)
# Digits and '-' as '0', the rest of a number as 'x', the delimiters before a value as 'D': an integer of 16 digits
# or more (past 2**53 or close to it) is then 'D' and sixteen '0's, or sixteen '0's at the start. A float has '.' or
# 'e' within its first 16 characters unless it is 1e15 or more, which is integral and written 'x.0': the check then
# sends it to stringify too, which costs time, never bytes.
_DIGIT_SHAPE = bytes.maketrans(b'0123456789-.eE+,[:', b'00000000000xxxxDDD')
_LONG_INTEGER = b'D' + b'0' * 16


def _repr_exponent(token: bytes) -> bytes:
    """Number::toString of a float that repr() wrote as ``token`` in exponent form (``1.5e-05``, ``2e+17``)."""
    text = token.decode('ascii')
    sign = '-' if text[0] == '-' else ''
    mantissa, exponent = text.lstrip('-').split('e')
    digits = mantissa.replace('.', '')
    n = int(exponent) + 1  # value = 0.digits * 10**n
    if -6 < n <= 0:
        return (sign + '0.' + '0' * -n + digits).encode('ascii')
    if len(digits) <= n <= 21:
        return (sign + digits + '0' * (n - len(digits))).encode('ascii')
    if 0 < n <= 21:
        return (sign + digits[:n] + '.' + digits[n:]).encode('ascii')
    return (sign + mantissa + 'e' + ('+' if n > 0 else '-') + str(abs(n - 1))).encode('ascii')


def _v8_ordered(value: Any) -> Any:
    """``value`` with each object's keys in ``_own_keys`` order (array indices first), sharing every array that holds
    no object or array. Raises ``TypeError`` for a key that is not a string, as ``stringify`` does."""
    if isinstance(value, dict):
        return {key: _v8_ordered(value[key]) for key in _own_keys(value)}
    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, (dict, list, tuple)):
                return [_v8_ordered(item) for item in value]
    return value


def _c_encoded(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def encode(value: Any) -> bytes:
    """``stringify(value).encode('utf-8')``: the same bytes, about twice as fast for large values.

    The standard library's C encoder writes the text, and its number tokens are rewritten in ECMAScript's form. A
    value whose text that cannot make right is written by ``stringify``: a non-finite number, a lone surrogate,
    nesting the encoder does not recurse into, an integer of 16 digits or more, a string holding text a rewrite would
    touch, and anything the encoder refuses. A value with an array-index key is encoded again with its objects' keys
    in V8's order. One difference is left: a key that is not a string, which ``stringify`` refuses with
    ``TypeError``, is written as the encoder writes it when it is a float, ``True``, ``False`` or ``None`` and the
    value has no array-index key (an int key is written as one, and then refused as ``stringify`` refuses it)."""
    try:
        data = _c_encoded(value)
        if _INDEX_KEY.search(data):
            data = _c_encoded(_v8_ordered(value))  # V8 writes array-index keys first
    except (TypeError, ValueError, RecursionError):  # UnicodeEncodeError is a ValueError
        return stringify(value).encode('utf-8')
    shape = data.translate(_DIGIT_SHAPE)
    if shape.startswith(_LONG_INTEGER[1:]) or _LONG_INTEGER in shape:
        return stringify(value).encode('utf-8')
    exponent = b'e-0' in data or b'e+1' in data or b'e+20' in data
    point = b'.0' in data
    if not (exponent or point):
        return data
    strings = b''.join(_STRING.findall(data))
    if any(fix.search(strings) for fix in _REPR_FIXES):
        return stringify(value).encode('utf-8')
    if exponent:
        pieces: list[bytes] = []
        last = 0
        for match in _REPR_EXPONENT.finditer(data):
            end = match.start()  # the number starts after the last delimiter before its exponent
            start = max(data.rfind(b',', last, end), data.rfind(b'[', last, end), data.rfind(b':', last, end),
                        last - 1) + 1
            pieces += (data[last:start], _repr_exponent(data[start:match.end()]))
            last = match.end()
        if pieces:
            pieces.append(data[last:])
            data = b''.join(pieces)
    if point:
        if b'-0.0' in data:
            data = _REPR_NEGATIVE_ZERO.sub(b'0', data)
        data = _REPR_POINT_ZERO.sub(b'', data)
    return data


def sha256_hex(value: Any) -> str:
    """Node's ``createHash('sha256').update(JSON.stringify(value)).digest('hex')``."""
    return hashlib.sha256(stringify(value).encode('utf-8')).hexdigest()


class PreEncodedDict(dict):
    """A ``dict`` paired with its verified canonical ``JSON.stringify`` UTF-8 bytes so large immutable results
    (such as 1–8 MiB signal-reception waveforms) can be hashed, stored and served over HTTP without re-encoding.

    In-place mutations clear ``_jsjson_bytes``; shallow/deep copies and pickling produce a plain ``dict`` so
    mutating nested containers of a copy can never serve stale bytes."""

    __slots__ = ('_jsjson_bytes',)

    def __init__(self, mapping: Any = (), raw: Optional[bytes] = None):
        super().__init__(mapping)
        self._jsjson_bytes: Optional[bytes] = raw

    def __setitem__(self, key: Any, value: Any) -> None:
        self._jsjson_bytes = None
        super().__setitem__(key, value)

    def __delitem__(self, key: Any) -> None:
        self._jsjson_bytes = None
        super().__delitem__(key)

    def clear(self) -> None:
        self._jsjson_bytes = None
        super().clear()

    def pop(self, *args: Any) -> Any:
        self._jsjson_bytes = None
        return super().pop(*args)

    def popitem(self) -> tuple[Any, Any]:
        self._jsjson_bytes = None
        return super().popitem()

    def setdefault(self, key: Any, default: Any = None) -> Any:
        self._jsjson_bytes = None
        return super().setdefault(key, default)

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._jsjson_bytes = None
        super().update(*args, **kwargs)

    def __ior__(self, other: Any) -> 'PreEncodedDict':
        self._jsjson_bytes = None
        return super().__ior__(other)

    def __copy__(self) -> dict:
        return dict(self)

    def __deepcopy__(self, memo: dict) -> dict:
        copied: dict = {}
        memo[id(self)] = copied
        for key, item in self.items():
            copied[copy.deepcopy(key, memo)] = copy.deepcopy(item, memo)
        return copied

    def __reduce__(self) -> tuple[Any, ...]:
        return (dict, (list(self.items()),))


def raw_bytes(value: Any) -> Optional[bytes]:
    """The verified canonical ``JSON.stringify`` UTF-8 bytes attached to ``value``, or ``None``."""
    if isinstance(value, PreEncodedDict):
        raw = value._jsjson_bytes
        if isinstance(raw, bytes):
            return raw
    return None


def pre_encode(value: Any, raw: Optional[bytes] = None) -> Any:
    """Wraps a JSON ``dict`` as a ``PreEncodedDict`` holding its canonical ``encode(value)`` UTF-8 bytes (reusing
    existing pre-encoded bytes when already present); non-dict values are returned unchanged."""
    if isinstance(value, PreEncodedDict):
        if raw is not None:
            value._jsjson_bytes = raw
            return value
        if isinstance(value._jsjson_bytes, bytes):
            return value
        value._jsjson_bytes = encode(value)
        return value
    if type(value) is dict:
        return PreEncodedDict(value, encode(value) if raw is None else raw)
    return value


def sha256_pre_encoded(value: Any) -> str:
    """``sha256_hex(value)``, hashing the attached pre-encoded UTF-8 bytes directly when available."""
    raw = raw_bytes(value)
    if raw is not None:
        return hashlib.sha256(raw).hexdigest()
    return sha256_hex(value)


def _find_splice_target(envelope: dict) -> Optional[tuple[dict, bytes, str]]:
    token = f'__jsjson_raw_{os.urandom(16).hex()}__'
    for key in ('result', 'payload'):
        direct = raw_bytes(envelope.get(key))
        if direct is not None:
            return {**envelope, key: token}, direct, token
    for outer_key, inner_key in (('job', 'result'), ('snapshot', 'payload')):
        nested = envelope.get(outer_key)
        if isinstance(nested, dict):
            raw = raw_bytes(nested.get(inner_key))
            if raw is not None:
                return {**envelope, outer_key: {**nested, inner_key: token}}, raw, token
    payload = envelope.get('payload')
    if isinstance(payload, dict):
        cache = payload.get('cache')
        if isinstance(cache, dict):
            raw = raw_bytes(cache.get('result'))
            if raw is not None:
                return {**envelope, 'payload': {**payload, 'cache': {**cache, 'result': token}}}, raw, token
    return None


def _splice_member(envelope: dict, *, via_stringify: bool = False) -> Optional[bytes]:
    target = _find_splice_target(envelope)
    if target is None:
        return None
    shallow, raw, token = target
    quoted = b'"' + token.encode('ascii') + b'"'
    outer = stringify(shallow).encode('utf-8') if via_stringify else encode(shallow)
    head, sep, tail = outer.partition(quoted)
    if not sep or quoted in tail:
        return None
    return b''.join((head, raw, tail))


def stringify_bytes(value: Any) -> bytes:
    """``stringify(value).encode('utf-8')``, splicing any pre-encoded member (``result``, ``payload``, or
    ``payload.cache.result``) directly without re-serializing its object tree."""
    raw = raw_bytes(value)
    if raw is not None:
        return raw
    if isinstance(value, dict):
        spliced = _splice_member(value, via_stringify=True)
        if spliced is not None:
            return spliced
    return stringify(value).encode('utf-8')


def encode_with_raw(value: Any) -> bytes:
    """``encode(value)``, splicing any pre-encoded member directly without re-serializing its object tree."""
    raw = raw_bytes(value)
    if raw is not None:
        return raw
    if isinstance(value, dict):
        if len(value) == 1:
            direct = raw_bytes(value.get('result'))
            if direct is not None:
                return b''.join((b'{"result":', direct, b'}'))
        spliced = _splice_member(value)
        if spliced is not None:
            return spliced
    return encode(value)


# --- Number predicates and Math -------------------------------------------

def is_number(value: Any) -> bool:
    """``typeof value === 'number'`` for parsed JSON (bool is not a number)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def to_number(value: Any) -> float:
    """The double JavaScript would hold; huge Python ints become +/-Infinity."""
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def is_integer(value: Any) -> bool:
    """``Number.isInteger(value)``."""
    if not is_number(value):
        return False
    number = to_number(value)
    return math.isfinite(number) and number.is_integer()


def hypot(*values: float) -> float:
    """V8's ``Math.hypot``: scale by the largest magnitude, Kahan-sum the squares.

    ``math.hypot`` and ``sqrt(x*x + y*y + z*z)`` round differently in the last
    bit, which matters at the 4 mm spacing threshold.
    """
    magnitudes = [abs(float(v)) for v in values]
    if not magnitudes:
        return 0.0
    if any(math.isinf(v) for v in magnitudes):
        return math.inf
    if any(math.isnan(v) for v in magnitudes):
        return math.nan
    largest = max(magnitudes)
    if largest == 0:
        return 0.0
    total = compensation = 0.0
    for v in magnitudes:
        n = v / largest
        summand = n * n - compensation
        preliminary = total + summand
        compensation = (preliminary - total) - summand
        total = preliminary
    return math.sqrt(total) * largest


def round_half_up(value: float) -> float:
    """``Math.round``: nearest integer, ties toward +Infinity (Python's round() is half-even)."""
    if not math.isfinite(value):
        return value
    floor = math.floor(value)
    return float(floor + 1 if value - floor >= 0.5 else floor)


def equals_to_precision(value: float, digits: int) -> bool:
    """``Number(value.toPrecision(digits)) === value``.

    JavaScript rounds exact ties up and Python rounds them to even; an exact tie
    has more than ``digits`` significant digits, so it fails either way.
    """
    return float(f'{value:.{digits - 1}e}') == value


def slice_utf16(text: str, end: int) -> str:
    """``text.slice(0, end)`` in UTF-16 code units; may leave a lone high surrogate."""
    data = text.encode('utf-16-le', errors='surrogatepass')[: 2 * end]
    return data.decode('utf-16-le', errors='surrogatepass')
