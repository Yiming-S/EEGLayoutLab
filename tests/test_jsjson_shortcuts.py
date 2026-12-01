"""``jsjson.number_to_string`` and ``jsjson.quote`` take exact shortcuts for plain floats, safe integers and strings
with nothing to escape. They must give the bytes of the general code (``_number_to_string_slow``, ``_quote_slow``) for
every value, and the bytes of V8.

``V8_NUMBERS`` (IEEE-754 bit patterns, big-endian hex) and ``V8_STRINGS`` are ``JSON.stringify`` outputs recorded
from Node 26.5.0.
"""
import math
import random
import struct

import pytest

from eeglayoutlab.schemas import jsjson

V8_NUMBERS = [
    ('0000000000000000', '0'), ('8000000000000000', '0'), ('3ff0000000000000', '1'), ('bff0000000000000', '-1'),
    ('3f1a36e2eb1c432d', '0.0001'), ('3f1a36e2eb1c432c', '0.00009999999999999999'), ('3ee4f8b588e368f1', '0.00001'),
    ('3eb0c6f7a0b5ed8d', '0.000001'), ('3e7ad7f29abcaf48', '1e-7'), ('430c6bf526340000', '1000000000000000'),
    ('4341c37937e08000', '10000000000000000'), ('4341c37937e07fff', '9999999999999998'),
    ('441ac53a7e04bcda', '123456789012345680000'), ('444b1ae4d6e2ef50', '1e+21'), ('0000000000000001', '5e-324'),
    ('7fefffffffffffff', '1.7976931348623157e+308'), ('3fd3333333333334', '0.30000000000000004'),
    ('4340000000000000', '9007199254740992'), ('4340000000000001', '9007199254740994'),
    ('c340000000000000', '-9007199254740992'), ('3fe0000000000000', '0.5'), ('4004000000000000', '2.5'),
    ('4059000000000000', '100'), ('40934a0000000000', '1234.5'), ('3f201f31f46ed246', '0.000123'),
    ('3f23a92a30553261', '0.00015'), ('4415af1d78b58c40', '100000000000000000000'), ('3eef75104d551d69', '0.000015'),
    ('4011666666666666', '4.35'), ('3fd3333333333333', '0.3'), ('3fd5555555555555', '0.3333333333333333'),
    ('3fe5555555555555', '0.6666666666666666'), ('405edd2f1a9fbe77', '123.456'), ('3f50624dd2f1a9fc', '0.001'),
    ('3f847ae147ae147b', '0.01'), ('3f1a36e2eb1c432e', '0.00010000000000000002'),
    ('3ee4f8b588e368f0', '0.000009999999999999999'), ('3ee4f8b588e368f2', '0.000010000000000000003'),
    ('3eb0c6f7a0b5ed8c', '9.999999999999997e-7'), ('3eb0c6f7a0b5ed8e', '0.0000010000000000000002'),
    ('3e7ad7f29abcaf47', '9.999999999999998e-8'), ('3e7ad7f29abcaf49', '1.0000000000000001e-7'),
    ('430c6bf52633ffff', '999999999999999.9'), ('430c6bf526340001', '1000000000000000.1'),
    ('4341c37937e08001', '10000000000000002'), ('4376345785d89fff', '99999999999999980'),
    ('4376345785d8a001', '100000000000000020'), ('444b1ae4d6e2ef4f', '999999999999999900000'),
    ('444b1ae4d6e2ef51', '1.0000000000000001e+21'), ('4480f0cf064dd591', '9.999999999999998e+21'),
    ('4480f0cf064dd593', '1.0000000000000002e+22'), ('bf1a36e2eb1c432d', '-0.0001'),
    ('bf1a36e2eb1c432c', '-0.00009999999999999999'), ('bee4f8b588e368f1', '-0.00001'),
    ('beb0c6f7a0b5ed8d', '-0.000001'), ('be7ad7f29abcaf48', '-1e-7'), ('c30c6bf526340000', '-1000000000000000'),
    ('c341c37937e08000', '-10000000000000000'), ('c341c37937e07fff', '-9999999999999998'),
    ('c41ac53a7e04bcda', '-123456789012345680000'), ('c44b1ae4d6e2ef50', '-1e+21'), ('8000000000000001', '-5e-324'),
    ('ffefffffffffffff', '-1.7976931348623157e+308'), ('bfd3333333333334', '-0.30000000000000004'),
    ('c340000000000001', '-9007199254740994'), ('bfe0000000000000', '-0.5'), ('c004000000000000', '-2.5'),
    ('c059000000000000', '-100'), ('c0934a0000000000', '-1234.5'), ('bf201f31f46ed246', '-0.000123'),
    ('bf23a92a30553261', '-0.00015'), ('c415af1d78b58c40', '-100000000000000000000'),
    ('beef75104d551d69', '-0.000015'), ('c011666666666666', '-4.35'), ('bfd3333333333333', '-0.3'),
    ('bfd5555555555555', '-0.3333333333333333'), ('bfe5555555555555', '-0.6666666666666666'),
    ('c05edd2f1a9fbe77', '-123.456'), ('bf50624dd2f1a9fc', '-0.001'), ('bf847ae147ae147b', '-0.01'),
    ('bf1a36e2eb1c432e', '-0.00010000000000000002'), ('bee4f8b588e368f0', '-0.000009999999999999999'),
    ('bee4f8b588e368f2', '-0.000010000000000000003'), ('beb0c6f7a0b5ed8c', '-9.999999999999997e-7'),
    ('beb0c6f7a0b5ed8e', '-0.0000010000000000000002'), ('be7ad7f29abcaf47', '-9.999999999999998e-8'),
    ('be7ad7f29abcaf49', '-1.0000000000000001e-7'), ('c30c6bf52633ffff', '-999999999999999.9'),
    ('c30c6bf526340001', '-1000000000000000.1'), ('c341c37937e08001', '-10000000000000002'),
    ('c376345785d89fff', '-99999999999999980'), ('c376345785d8a001', '-100000000000000020'),
    ('c44b1ae4d6e2ef4f', '-999999999999999900000'), ('c44b1ae4d6e2ef51', '-1.0000000000000001e+21'),
    ('c480f0cf064dd591', '-9.999999999999998e+21'), ('c480f0cf064dd593', '-1.0000000000000002e+22'),
    ('0010000000000000', '2.2250738585072014e-308'), ('7ff8000000000000', 'null'), ('7ff0000000000000', 'null'),
    ('fff0000000000000', 'null'), ('3fb999999999999a', '0.1'), ('3fc999999999999a', '0.2'),
    ('4376345785d8a000', '100000000000000000'), ('4480f0cf064dd592', '1e+22'), ('3f1a302cee759401', '0.0000999'),
    ('3ee9e3abe16fc70d', '0.000012345'), ('3eb4b6231abfd271', '0.0000012345'), ('3e8091b5aeffdb8e', '1.2345e-7'),
    ('0000000000000002', '1e-323'), ('01a56e1fc2f8f358', '9.999999999999999e-301'), ('06d62884f31e93ff', '1e-275'),
    ('0c06e93f5da2824b', '9.999999999999999e-251'), ('1137b08617a104ed', '9.999999999999998e-226'),
    ('16687e92154ef7ab', '9.999999999999998e-201'), ('1b99539e3a40dfb7', '9.999999999999999e-176'),
    ('20ca2fe76a3f9473', '9.999999999999997e-151'), ('25fb13ac9aaf4c0d', '9.999999999999997e-126'),
    ('2b2bff2ee48e052f', '9.999999999999999e-101'), ('305cf2b1970e7256', '9.999999999999997e-76'),
    ('358dee7a4ad4b81e', '9.999999999999999e-51'), ('3abef2d0f5da7dd7', '9.999999999999998e-26'),
    ('3e112e0be826d694', '9.999999999999999e-10'), ('3e112e0be826d695', '1e-9'), ('be112e0be826d695', '-1e-9'),
    ('3e45798ee2308c39', '9.999999999999999e-9'), ('3e45798ee2308c3a', '1e-8'), ('be45798ee2308c3a', '-1e-8'),
    ('3e8421f5f40d8376', '1.5e-7'), ('3e90c6f7a0b5ed8d', '2.5e-7'), ('3eafe07017c01026', '9.5e-7'),
    ('3eb92a737110e454', '0.0000015'), ('3ec4f8b588e368f0', '0.0000024999999999999998'),
    ('3ee3ec460ed80a17', '0.000009499999999999999'), ('3ee4f8b588e368ef', '0.000009999999999999997'),
    ('3eef75104d551d6a', '0.000015000000000000002'), ('3efa36e2eb1c432d', '0.000025'),
    ('3f23a92a30553262', '0.00015000000000000001'), ('3f30624dd2f1a9fc', '0.00025'), ('3f4f212d77318fc5', '0.00095'),
    ('3f50624dd2f1a9fb', '0.0009999999999999998'), ('bf50624dd2f1a9fb', '-0.0009999999999999998'),
    ('3f50624dd2f1a9fd', '0.0010000000000000002'), ('3f847ae147ae147a', '0.009999999999999998'),
    ('bf847ae147ae147a', '-0.009999999999999998'), ('3f847ae147ae147c', '0.010000000000000002'),
    ('3fb9999999999998', '0.09999999999999998'), ('bfb999999999999a', '-0.1'),
    ('3fb9999999999999', '0.09999999999999999'), ('3ff0000000000001', '1.0000000000000002'),
    ('bff0000000000001', '-1.0000000000000002'), ('3ff8000000000000', '1.5'), ('4024000000000000', '10'),
    ('c024000000000000', '-10'), ('4024000000000001', '10.000000000000002'), ('4058ffffffffffff', '99.99999999999999'),
    ('c058ffffffffffff', '-99.99999999999999'), ('4059000000000001', '100.00000000000001'),
    ('408f3ffffffffffe', '999.9999999999998'), ('408f400000000000', '1000'), ('c08f400000000000', '-1000'),
    ('40c387ffffffffff', '9999.999999999998'), ('40c3880000000000', '10000'), ('c0c3880000000000', '-10000'),
    ('40f869ffffffffff', '99999.99999999999'), ('40f86a0000000000', '100000'), ('c0f86a0000000000', '-100000'),
    ('412e847ffffffffe', '999999.9999999998'), ('412e848000000000', '1000000'), ('c12e848000000000', '-1000000'),
    ('416312cfffffffff', '9999999.999999998'), ('416312d000000000', '10000000'), ('c16312d000000000', '-10000000'),
    ('4197d783ffffffff', '99999999.99999999'), ('4197d78400000000', '100000000'), ('c197d78400000000', '-100000000'),
    ('41cdcd64ffffffff', '999999999.9999999'), ('41cdcd6500000000', '1000000000'), ('c1cdcd6500000000', '-1000000000'),
    ('4202a05f1fffffff', '9999999999.999998'), ('4202a05f20000000', '10000000000'),
    ('c202a05f20000000', '-10000000000'), ('42374876e7ffffff', '99999999999.99998'),
    ('42374876e8000000', '100000000000'), ('c2374876e8000000', '-100000000000'),
    ('426d1a94a1ffffff', '999999999999.9999'), ('426d1a94a2000000', '1000000000000'),
    ('c26d1a94a2000000', '-1000000000000'), ('42a2309ce53fffff', '9999999999999.998'),
    ('42a2309ce5400000', '10000000000000'), ('c2a2309ce5400000', '-10000000000000'),
    ('42d6bcc41e8fffff', '99999999999999.98'), ('42d6bcc41e900000', '100000000000000'),
    ('c2d6bcc41e900000', '-100000000000000'), ('431550f7dca70000', '1500000000000000'),
    ('4321c37937e08000', '2500000000000000'), ('4340e0198eaee000', '9500000000000000'),
    ('434aa535d3d0c000', '15000000000000000'), ('4356345785d8a000', '25000000000000000'),
    ('4375181ff25a9800', '95000000000000000'), ('c376345785d8a000', '-100000000000000000'),
    ('4380a741a4627800', '150000000000000000'), ('438bc16d674ec800', '250000000000000000'),
    ('43abc16d674ec7ff', '999999999999999900'), ('43abc16d674ec800', '1000000000000000000'),
    ('c3abc16d674ec800', '-1000000000000000000'), ('43e158e460913cff', '9999999999999998000'),
    ('43e158e460913d00', '10000000000000000000'), ('c3e158e460913d00', '-10000000000000000000'),
    ('4415af1d78b58c3f', '99999999999999980000'), ('c415af1d78b58c3f', '-99999999999999980000'),
    ('4415af1d78b58c41', '100000000000000020000'), ('4454542ba12a337c', '1.5e+21'), ('4460f0cf064dd592', '2.5e+21'),
    ('448017f7df96be18', '9.5e+21'), ('c480f0cf064dd592', '-1e+22'), ('448969368974c05b', '1.5e+22'),
    ('44952d02c7e14af6', '2.5e+22'), ('44b52d02c7e14af5', '9.999999999999997e+22'),
    ('45208b2a2c280290', '9.999999999999999e+24'), ('4a511b0ec57e6499', '9.999999999999999e+49'),
    ('4f81afd6ec0e1410', '9.999999999999997e+74'), ('54b249ad2594c37c', '9.999999999999998e+99'),
    ('59e2e8bd69aa19cb', '9.999999999999997e+124'), ('5f138d352e5096ae', '9.999999999999998e+149'),
    ('6444374374f3c2c6', '1e+175'), ('6974e718d7d7625a', '1e+200'), ('6ea59ce797fb817e', '9.999999999999998e+224'),
    ('73d658e3ab795203', '9.999999999999998e+249'), ('79071b42cc5cf600', '9.999999999999998e+274'),
    ('7e37e43c8800759b', '9.999999999999999e+299'),
]
V8_STRINGS = [
    ('', '""'),
    ('abc', '"abc"'),
    ('a"b', '"a\\"b"'),
    ('a\\b', '"a\\\\b"'),
    ('\u2028', '"\u2028"'),
    ('\u2029', '"\u2029"'),
    ('x\u2028y\u2029z', '"x\u2028y\u2029z"'),
    ('\ufeff', '"\ufeff"'),
    ('\x7f', '"\x7f"'),
    ('\x80', '"\x80"'),
    ('\xa0', '"\xa0"'),
    ('\xe9', '"\xe9"'),
    ('\U0001f600', '"\U0001f600"'),
    ('\U00010000', '"\U00010000"'),
    ('\U0010ffff', '"\U0010ffff"'),
    ('a\U0001f600b', '"a\U0001f600b"'),
    ('\ud800', '"\\ud800"'),
    ('\udbff', '"\\udbff"'),
    ('\udc00', '"\\udc00"'),
    ('\udfff', '"\\udfff"'),
    ('a\ud800', '"a\\ud800"'),
    ('\ud800a', '"\\ud800a"'),
    ('\udc00\ud800', '"\\udc00\\ud800"'),
    ('\ud800\U00010000', '"\\ud800\U00010000"'),
    ('\U0001f600', '"\U0001f600"'),
    ('\U0001f600\ud83d', '"\U0001f600\\ud83d"'),
    ('\u4e2d\u6587\u7535\u6781\u540d', '"\u4e2d\u6587\u7535\u6781\u540d"'),
    ('Fp1', '"Fp1"'),
    ('/', '"/"'),
    ('</script>', '"</script>"'),
    ("'", '"\'"'),
    ('`', '"`"'),
    ('\x00', '"\\u0000"'),
    ('\x1f', '"\\u001f"'),
    ('\x08', '"\\b"'),
    ('\t', '"\\t"'),
    ('\n', '"\\n"'),
    ('\x0b', '"\\u000b"'),
    ('\x0c', '"\\f"'),
    ('\r', '"\\r"'),
    ('"', '"\\""'),
    ('qe5q-t~+3|\u2028;^["9>\u4e2di"ma', '"qe5q-t~+3|\u2028;^[\\"9>\u4e2di\\"ma"'),
    ('f4[` 2$i\x11sh&\x0eHK&G+', '"f4[` 2$i\\u0011sh&\\u000eHK&G+"'),
    ('V<Q(', '"V<Q("'),
    ('?rKS1,U|*\x01PQ', '"?rKS1,U|*\\u0001PQ"'),
    ('*', '"*"'),
    ('IM\x17k@R$^Xp9]\x05O', '"IM\\u0017k@R$^Xp9]\\u0005O"'),
    ('!)', '"!)"'),
    (']iHDk9Ow\x14B0XVLIYV=p~hq', '"]iHDk9Ow\\u0014B0XVLIYV=p~hq"'),
]


def _double(bits: str) -> float:
    return struct.unpack('>d', bytes.fromhex(bits))[0]


def _outcome(function, value):
    """The text, or the exception type and message."""
    try:
        return function(value)
    except Exception as error:  # noqa: BLE001 - the comparison covers every failure
        return type(error), str(error)


def _same_number(value):
    assert _outcome(jsjson.number_to_string, value) == _outcome(jsjson._number_to_string_slow, value), repr(value)


def _same_quote(text):
    assert jsjson.quote(text) == jsjson._quote_slow(text), ascii(text)


EDGE_FLOATS = [
    0.0, -0.0, 1.0, 1e-4, 9.999999999999999e-05, 1e-5, 1e-6, 1e-7, 1e15, 1e16, 1e16 - 2, 123456789012345680000.0,
    1e21, 1e22, 5e-324, 2.2250738585072014e-308, 1.7976931348623157e308, 0.1 + 0.2, 1 / 3, float(2**53),
    float(2**53 + 2), 9007199254740993.0, 0.5, 2.5, 100.0, 1234.5, 0.000123, 0.00015, 1e20, 9.999999999999998e15,
    math.nan, math.inf,
] + [math.nextafter(b, d) for b in (1e-4, 1e-6, 1e-7, 1e16, 1e21) for d in (0, math.inf)]
EDGE_INTS = [0, 1, 7, 2**31, 2**53 - 1, 2**53, 2**53 + 1, 2**53 + 3, 2**63, 10**21 - 1, 10**21, 10**22 + 1, 10**308,
             10**309, 10**400]


def test_number_edge_cases_match_the_general_path():
    for value in EDGE_FLOATS + EDGE_INTS:
        _same_number(value)
        _same_number(-value)
    assert [jsjson.number_to_string(v) for v in (0.0, -0.0, 1.0, -1.5, 1e-4, 1e-7, 1e16, 1e21)] == [
        '0', '0', '1', '-1.5', '0.0001', '1e-7', '10000000000000000', '1e+21']
    assert [jsjson.number_to_string(v) for v in (math.nan, math.inf, -math.inf, 10**400)] == ['null'] * 4
    assert [jsjson.number_to_string(v) for v in (2**53, 2**53 + 1, -(2**53) - 1, 10**21)] == [
        '9007199254740992', '9007199254740992', '-9007199254740992', '1e+21']
    for value in (True, False):
        _same_number(value)
        with pytest.raises(TypeError):
            jsjson.number_to_string(value)


def test_number_subclasses_and_numpy_scalars_keep_the_general_path():
    np = pytest.importorskip('numpy')

    class Int(int):  # a shortcut through str() or repr() would write these spellings
        def __str__(self):
            return 'Int'

        __repr__ = __str__

    class Float(float):
        def __repr__(self):
            return 'Float'

        __str__ = __repr__

    for value in (Int(5), Int(2**60), Float(1.5), Float(-0.0), Float(1e-7), Float(math.nan), np.float64(1.5),
                  np.float64(0.0), np.float64(-0.0), np.float64(1e-7), np.float64(math.inf), np.float32(0.1),
                  np.int64(5), np.int64(0), np.bool_(True)):
        _same_number(value)


def test_common_values_take_the_shortcut(monkeypatch):
    def general(value):
        raise AssertionError(f'general path for {value!r}')

    monkeypatch.setattr(jsjson, '_number_to_string_slow', general)
    monkeypatch.setattr(jsjson, '_quote_slow', general)
    assert [jsjson.number_to_string(v) for v in (0.0, -0.0, 12.5, -3.0, 0.0001, 9007199254740992, -42)] == [
        '0', '0', '12.5', '-3', '0.0001', '9007199254740992', '-42']
    assert [jsjson.quote(t) for t in ('', 'Fp1', '\x7f  ﻿\U0001f600', "'</script>`")] == [
        '""', '"Fp1"', '"\x7f  ﻿\U0001f600"', '"\'</script>`"']


def _random_doubles(rng: random.Random, count: int) -> list[float]:
    values = []
    for _ in range(count // 4):
        # Any bit pattern, including NaNs, infinities, subnormals and the extremes.
        values.append(struct.unpack('>d', rng.getrandbits(64).to_bytes(8, 'big'))[0])
        # A random significand at binary exponents 2**-40 to 2**75, across both forms' boundaries (1e-7, 1e-6,
        # 1e-4, 1e16, 1e21).
        bits = rng.getrandbits(1) << 63 | (1023 + rng.randint(-40, 75)) << 52 | rng.getrandbits(52)
        values.append(struct.unpack('>d', bits.to_bytes(8, 'big'))[0])
        # Short decimals and integer-valued doubles, where the trailing '.0' and zero padding matter.
        values.append(round(rng.uniform(-1e6, 1e6), rng.randint(0, 9)))
        values.append(rng.randint(-10**17, 10**17) / 10 ** rng.randint(0, 24))
    return values


def test_random_numbers_match_the_general_path():
    rng = random.Random(20261130)
    doubles = _random_doubles(rng, 100_000)
    assert len(doubles) == 100_000
    shortcut = sum(type(v) is float and 'e' not in repr(v) and 'n' not in repr(v) for v in doubles)
    assert shortcut > 40_000  # both paths are well covered
    for value in doubles:
        _same_number(value)
    for _ in range(20_000):
        _same_number(rng.randint(-2 ** rng.randint(0, 80), 2 ** rng.randint(0, 80)))
    for value in range(2**53 - 50, 2**53 + 50):
        _same_number(value)
        _same_number(-value)


SPECIAL = ['\x00', '\x01', '\x08', '\t', '\n', '\x0b', '\x0c', '\r', '\x1f', '"', '\\', '\ud800', '\udbff', '\udc00',
           '\udfff']
PLAIN = list('aZ09 ~/<>\'`:{}[],.-') + ['\x7f', '\x80', '\xa0', '\xe9', ' ', ' ', '﻿', '￿',
                                          '', '中', '\U0001f600', '\U00010000', '\U0010ffff']


def test_string_edge_cases_match_the_general_path():
    for text in ['', 'abc', ' ', ' ', '\x7f', '﻿', '\U0001f600', '\ud800', '\x00', '\x1f', '"', '\\',
                 '😀', '\ude00\ud83d', 'a😀b\ud800', 'x"y\\z\n \U0001f600\x7f']:
        _same_quote(text)
    assert jsjson.quote('😀') == '"\U0001f600"'  # a pair held as two code points is one character
    assert jsjson.quote('\ud800') == '"\\ud800"'


def test_every_code_point_matches_the_general_path():
    for code in list(range(0x10000)) + list(range(0x10000, 0x110000, 251)) + [0x10FFFF]:
        _same_quote(chr(code))


def test_random_strings_match_the_general_path():
    rng = random.Random(1130)
    for alphabet in (PLAIN, PLAIN + SPECIAL):
        for _ in range(20_000):
            _same_quote(''.join(rng.choice(alphabet) for _ in range(rng.randint(0, 12))))


def test_object_keys_and_whole_documents_match_the_general_path(monkeypatch):
    rng = random.Random(30)
    alphabet = PLAIN + SPECIAL

    def scalar():
        return rng.choice([
            lambda: None, lambda: rng.random() < 0.5, lambda: rng.randint(-2**60, 2**60),
            lambda: _random_doubles(rng, 4)[rng.randrange(4)],
            lambda: ''.join(rng.choice(alphabet) for _ in range(rng.randint(0, 6))),
        ])()

    def document(depth):
        if depth == 0 or rng.random() < 0.3:
            return scalar()
        if rng.random() < 0.5:
            return [document(depth - 1) for _ in range(rng.randint(0, 4))]
        keys = [''.join(rng.choice(alphabet) for _ in range(rng.randint(0, 5))) for _ in range(rng.randint(0, 4))]
        return {key: document(depth - 1) for key in keys + [str(rng.randint(0, 20))]}

    documents = [document(4) for _ in range(2_000)]
    shortcut = [[jsjson.stringify(d, indent) for indent in (None, 2, '\t')] for d in documents]
    monkeypatch.setattr(jsjson, 'number_to_string', jsjson._number_to_string_slow)
    monkeypatch.setattr(jsjson, 'quote', jsjson._quote_slow)
    general = [[jsjson.stringify(d, indent) for indent in (None, 2, '\t')] for d in documents]
    assert shortcut == general


def test_numbers_match_v8():
    assert [(bits, jsjson.number_to_string(_double(bits))) for bits, _ in V8_NUMBERS] == V8_NUMBERS
    assert [(bits, jsjson._number_to_string_slow(_double(bits))) for bits, _ in V8_NUMBERS] == V8_NUMBERS


def test_strings_match_v8():
    assert [(text, jsjson.quote(text)) for text, _ in V8_STRINGS] == V8_STRINGS
    assert [(text, jsjson._quote_slow(text)) for text, _ in V8_STRINGS] == V8_STRINGS
