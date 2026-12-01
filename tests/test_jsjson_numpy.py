"""``jsjson`` writes a ``numpy.float64`` (a ``float`` subclass whose ``repr()`` is ``np.float64(...)`` under numpy 2)
as V8 writes its double (optimization batch 3); before, its general path failed with ``decimal.InvalidOperation``.
Every other value is written as before: plain floats and ints (the V8 corpus of test_jsjson_shortcuts.py and random
doubles) byte for byte, and a numpy scalar of another type, a ``Decimal`` or a bool is still no JSON number
(``TypeError``).
"""
from decimal import Decimal
import math
import random
import struct

import pytest

from eeglayoutlab.schemas import jsjson

from test_jsjson_shortcuts import V8_NUMBERS

np = pytest.importorskip('numpy')


def _double(bits: str) -> float:
    return struct.unpack('>d', bytes.fromhex(bits))[0]


def test_a_float64_is_written_as_its_double():
    for bits, text in V8_NUMBERS:
        value = np.float64(_double(bits))
        assert type(value) is np.float64 and isinstance(value, float)
        assert jsjson.number_to_string(value) == jsjson._number_to_string_slow(value) == text, bits
        assert jsjson.stringify(value) == text
    for value in (math.nan, math.inf, -math.inf):
        assert jsjson.stringify(np.float64(value)) == 'null'
    rng = random.Random(20261201)
    for _ in range(20000):
        value = struct.unpack('>d', rng.getrandbits(64).to_bytes(8, 'big'))[0]
        assert jsjson.number_to_string(np.float64(value)) == jsjson.number_to_string(value), value.hex()


def test_documents_with_float64_members_are_those_with_floats():
    values = np.array([0.1, -2.5, 1e21, 1e-7, 0.0, -0.0, 123456789.125, 5e-324])
    document = {'b': [np.float64(x) for x in values], 'a': {'x': values.sum(), 'y': values[2] / 3}, 'n': 7}
    plain = {'b': [float(x) for x in values], 'a': {'x': float(values.sum()), 'y': float(values[2] / 3)}, 'n': 7}
    for indent in (None, 2):
        assert jsjson.stringify(document, indent) == jsjson.stringify(plain, indent)
    assert jsjson.sha256_hex(document) == jsjson.sha256_hex(plain)
    assert jsjson.stringify([np.float64(0.1), np.float64(1e21)]) == '[0.1,1e+21]'


@pytest.mark.parametrize('value', [np.float32(1.5), np.float32(0.1), np.int64(5), np.int32(-3), np.bool_(True),
                                   Decimal('1.5')], ids=repr)
def test_other_scalars_are_still_no_json_number(value):
    with pytest.raises(TypeError, match='not JSON data'):
        jsjson.stringify(value)
    with pytest.raises(TypeError):
        jsjson.number_to_string(value)
    with pytest.raises(TypeError):
        jsjson._number_to_string_slow(value)


def test_plain_numbers_are_written_as_before():
    for bits, text in V8_NUMBERS:
        assert jsjson.number_to_string(_double(bits)) == jsjson._number_to_string_slow(_double(bits)) == text
    for value in (0, 7, -42, 2**53, 2**53 + 1, 10**21, 10**400):
        assert jsjson._number_to_string_slow(value) == jsjson.number_to_string(value)
    with pytest.raises(TypeError, match='bool is not a number'):
        jsjson._number_to_string_slow(True)
