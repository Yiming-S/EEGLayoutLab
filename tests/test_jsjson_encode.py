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


def test_pre_encoded_dict_splices_byte_for_byte_and_skips_re_serialization(monkeypatch):
    import tracemalloc

    from eeglayoutlab.jobs import records

    waveforms = {
        'time_s': [i * 0.0025 for i in range(400)],
        'candidate': {
            'brain_uv': [[(ch + 1) * 1e-5 + t * 0.125 - 0.0 for t in range(400)] for ch in range(64)],
            'reconstructed_brain_uv': [[(ch + 1) * 2e17 if t == 0 else t * 1.0 for t in range(400)]
                                       for ch in range(64)],
        },
        'meta': {'10': 'ten', '2': 'two', '01': 'zero-one', 'note': '中文 "波形" 64.0 e-05'},
    }
    raw_result = {'schema_version': 'source-reception/2', 'status': 'completed', 'waveforms': waveforms}
    expected_result_bytes = jsjson.stringify(raw_result).encode('utf-8')
    expected_sha = jsjson.sha256_hex(raw_result)

    encoded = jsjson.pre_encode(raw_result)
    assert isinstance(encoded, jsjson.PreEncodedDict) and isinstance(encoded, dict)
    assert jsjson.raw_bytes(encoded) == expected_result_bytes
    assert jsjson.pre_encode(encoded) is encoded
    assert jsjson.sha256_pre_encoded(encoded) == expected_sha

    envelopes = [
        encoded,
        {'result': encoded},
        {'key': 'a' * 64, 'result': encoded, 'result_sha256': expected_sha, 'finished_at': '2026-12-08T00:00:00.000Z'},
        {'id': 'job-1', 'status': 'completed', 'result': encoded, 'stderr': 'warning: 中文\n'},
        {'job': {'id': 'job-1', 'status': 'completed', 'result': encoded, 'cached': True}},
        {'hit': True, 'job': {'id': 'job-1', 'status': 'completed', 'result': encoded, 'cached': True}},
    ]
    plain_envelopes = [
        raw_result,
        {'result': raw_result},
        {'key': 'a' * 64, 'result': raw_result, 'result_sha256': expected_sha,
         'finished_at': '2026-12-08T00:00:00.000Z'},
        {'id': 'job-1', 'status': 'completed', 'result': raw_result, 'stderr': 'warning: 中文\n'},
        {'job': {'id': 'job-1', 'status': 'completed', 'result': raw_result, 'cached': True}},
        {'hit': True, 'job': {'id': 'job-1', 'status': 'completed', 'result': raw_result, 'cached': True}},
    ]

    orig_c_encoded = jsjson._c_encoded
    orig_stringify = jsjson.stringify

    def guard_c_encoded(value):
        if isinstance(value, dict) and 'waveforms' in value:
            raise AssertionError('pre-encoded result tree was re-serialized by _c_encoded')
        return orig_c_encoded(value)

    def guard_stringify(value, indent=None):
        if isinstance(value, dict) and 'waveforms' in value:
            raise AssertionError('pre-encoded result tree was re-serialized by stringify')
        return orig_stringify(value, indent)

    expected_blobs = [orig_stringify(plain).encode('utf-8') for plain in plain_envelopes]
    monkeypatch.setattr(jsjson, '_c_encoded', guard_c_encoded)
    monkeypatch.setattr(jsjson, 'stringify', guard_stringify)

    for env, expected in zip(envelopes, expected_blobs):
        assert jsjson.encode_with_raw(env) == expected
    assert records.json_bytes(envelopes[2]) == expected_blobs[2]
    assert records.json_bytes(envelopes[3]) == expected_blobs[3]

    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        out = jsjson.encode_with_raw({'result': encoded})
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert out == expected_blobs[1]
    # Single-allocation b''.join((head, raw, tail)) allocates only 1x output bytes (plus tiny Python object header).
    assert peak_bytes < len(expected_result_bytes) + 65536


def test_pre_encoded_dict_invalidates_on_mutation_and_unwraps_on_copy_and_pickle():
    import copy
    import pickle

    from eeglayoutlab.jobs import records

    base = {'a': 1.0, 'nested': [1, 2, 3]}
    shallow = copy.copy(jsjson.pre_encode(base))
    deep = copy.deepcopy(jsjson.pre_encode(base))
    unpickled = pickle.loads(pickle.dumps(jsjson.pre_encode(base)))
    assert type(shallow) is dict and type(deep) is dict and type(unpickled) is dict
    deep['nested'].append(4)
    assert jsjson.encode_with_raw({'result': deep}) == b'{"result":{"a":1,"nested":[1,2,3,4]}}'

    mutations = [
        lambda d: d.__setitem__('b', 2.0),
        lambda d: d.__delitem__('a'),
        lambda d: d.pop('a'),
        lambda d: d.popitem(),
        lambda d: d.setdefault('c', 3.0),
        lambda d: d.update({'d': 4.0}),
        lambda d: d.__ior__({'e': 5.0}),
        lambda d: d.clear(),
    ]
    for mutate in mutations:
        item = jsjson.pre_encode({'a': 1.0, 'x': [10.0]})
        assert jsjson.raw_bytes(item) is not None
        mutate(item)
        assert jsjson.raw_bytes(item) is None
        assert jsjson.encode_with_raw({'result': item}) == jsjson.stringify({'result': dict(item)}).encode('utf-8')

    # Outer envelope circular reference check in records.json_bytes still raises V8's TypeError.
    encoded = jsjson.pre_encode({'ok': True})
    cyclic: dict = {'result': encoded}
    cyclic['self'] = cyclic
    with pytest.raises(TypeError, match='Converting circular structure to JSON'):
        records.json_bytes(cyclic)
