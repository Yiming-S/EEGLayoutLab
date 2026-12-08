"""``jsjson.encode`` gives ``stringify``'s bytes: the standard library's C encoder writes the text and its number
tokens are rewritten in ECMAScript's form, and every value whose text that cannot make right goes to ``stringify``.

Checked byte for byte against ``stringify`` (fixed values, random values) and against Node's ``JSON.stringify`` (the
schema parity corpora: 40,000 doubles and 2,000 texts with array-index keys). The rewrite itself, not the
fallback, is checked by values written with ``stringify`` unavailable.
"""
from __future__ import annotations

from decimal import Decimal
import math
import random
import struct

import pytest

from eeglayoutlab.jobs.identity import UNDEFINED
from eeglayoutlab.schemas import jsjson
from schema_parity_support import CORPUS, needs_node

KEYS = ['10', '2', '0', '-1', '01', '1.5', '4294967294', '4294967295', 'a', '', '中文', 'e-05', '-0.0']
NUMBERS = [
    0, 1, -1, 0.0, -0.0, 1.0, 64.0, -5.0, 0.5, 0.1, 0.30000000000000004, 1e-4, 9.9e-5, 1e-5, 1.5e-5, -2.5e-5, 1e-6,
    -1e-6, 1.25e-6, 9.99e-7, 1e-7, 1.5e-8, -3e-9, 1e-10, 1.5e-100, 5e-324, -5e-324, 2.2250738585072014e-308, 1e15,
    1234567890123456.0, 123456789012345.6, 9.999999999999998e15, 1e16, 2e17, -1.2345e18, 1.2345678901234567e19,
    9.999999999999999e20, 1e21, 1.5e21, -1e22, 1e100, 1.7976931348623157e308, 2 ** 53, 2 ** 53 + 1, -(2 ** 53) - 1,
    2 ** 70, 10 ** 15, 999999999999999, 123456789012345, -123456789012345,
]
STRINGS = ['', 'a"b\\c', '中文 · 头模', '😀 \U0001f9e0', '  ﻿', ''.join(map(chr, range(32))) + '\x7f',
           'x.0,', '64.0]', '-0.0}', '1e-05,', '1.5e+16]', '"1":', 'a,1234567890123456', '\\', '\\"']
VALUES = [None, True, False, *NUMBERS, *STRINGS, [], {}, [[]], [{}], (1.0, 'x'), NUMBERS, STRINGS,
          {key: index + 0.5 for index, key in enumerate(KEYS)}, {key: [key, -0.0, 1e-5] for key in KEYS if key != '0'},
          {'a': [1.0, {'b': None, 'c': [2e17, 1e-7]}], 'd': True, 'e': '-0.0'}]


def _same(value) -> None:
    assert jsjson.encode(value) == jsjson.stringify(value).encode('utf-8')


@pytest.mark.parametrize('value', VALUES, ids=range(len(VALUES)))
def test_fixed_values(value):
    _same(value)


@pytest.mark.parametrize('value', [math.nan, math.inf, -math.inf, [1.0, math.nan], {'a': -math.inf}, '\ud800',
                                   ['a', '\udc00b'], {'\ud83d': 1.0}, '😀'], ids=range(9))
def test_values_the_encoder_cannot_write(value):
    _same(value)


def test_deep_nesting():
    value: list = [1.0]
    for _ in range(50_000):
        value = [value]
    _same(value)


@pytest.mark.parametrize('value', [object(), UNDEFINED, Decimal('1.5'), {1.0}, [b'bytes'], {1: 'int key'}],
                         ids=range(6))
def test_what_stringify_refuses_is_refused(value):
    with pytest.raises(TypeError):
        jsjson.stringify(value)
    with pytest.raises(TypeError):
        jsjson.encode(value)


def test_the_documented_difference_a_key_that_is_not_a_string():
    with pytest.raises(TypeError):
        jsjson.stringify({1.5: 'x'})
    assert jsjson.encode({1.5: 'x', True: 1.0, None: 2.0}) == b'{"1.5":"x","true":1,"null":2}'


def test_numpy_doubles():
    np = pytest.importorskip('numpy')
    for value in (np.float64(1.5), np.float64(64.0), np.float64(1e-5), np.float64(2e17), np.float64(-0.0),
                  np.float64(math.nan), [np.float64(2.0), np.float64(1e-7)]):
        _same(value)


def test_the_rewrite_runs_without_stringify(monkeypatch):
    def refused(value, indent=None):
        raise AssertionError('stringify was called')

    value = {'n': [64.0, -0.0, 0.0, 1.5e-5, -1e-6, 1e-7, 2e17, 1.5e21, 0.25, 3, 'text 64.0 kept'], 'k': {'01': 1.0}}
    expected = jsjson.stringify(value).encode('utf-8')
    monkeypatch.setattr(jsjson, 'stringify', refused)
    assert jsjson.encode(value) == expected
    assert expected == (b'{"n":[64,0,0,0.000015,-0.000001,1e-7,200000000000000000,1.5e+21,0.25,3,"text 64.0 kept"],'
                        b'"k":{"01":1}}')


def _random_value(rng: random.Random, depth: int = 0):
    kind = rng.randrange(10 if depth < 5 else 7)
    if kind == 0:
        return rng.choice([None, True, False, 0.0, -0.0])
    if kind == 1:
        while True:
            value = struct.unpack('>d', rng.getrandbits(64).to_bytes(8, 'big'))[0]
            if math.isfinite(value):
                return value
    if kind == 2:
        return rng.choice([1, -1, 1.5, 3.0]) * 10.0 ** rng.randrange(-12, 25)
    if kind == 3:
        return rng.choice([rng.randrange(-1000, 1000), rng.randrange(-(2 ** 60), 2 ** 60)])
    if kind in (4, 5, 6):
        alphabet = STRINGS + ['a', 'Z', '\n', '中', '.0', ',', ']', 'e-0', '5', '"', ':']
        return ''.join(rng.choice(alphabet) for _ in range(rng.randrange(5)))
    if kind in (7, 8):
        keys = KEYS + [str(rng.randrange(100)) for _ in range(3)]
        return {rng.choice(keys): _random_value(rng, depth + 1) for _ in range(rng.randrange(6))}
    return [_random_value(rng, depth + 1) for _ in range(rng.randrange(8))]


def test_random_values():
    rng = random.Random(20261208)
    for _ in range(5000):
        _same(_random_value(rng))


def _double(bits: str) -> float:
    return struct.unpack('>d', bytes.fromhex(bits))[0]


@needs_node
def test_node_numbers():
    corpus = CORPUS['numbers']
    assert len(corpus) > 20000
    mismatches = [(bits, text) for bits, text in corpus
                  if jsjson.encode([_double(bits), 1.0]) != f'[{text},1]'.encode('ascii')]
    assert mismatches == []


@needs_node
def test_node_key_order():
    corpus = CORPUS['keyorder']
    assert len(corpus) > 2000
    mismatches = [text for text, expected in corpus if jsjson.encode(jsjson.parse(text)) != expected.encode('utf-8')]
    assert mismatches == []
