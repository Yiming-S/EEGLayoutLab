"""The canonical form of a plugin's options (plan 0006, slice 2; ``eeglayoutlab.adapters.extensions.options``).

- Every declared option is written out, its default where it was not given, by name in ASCII order; ``text`` is the
  canonical JSON, numbers as ``JSON.stringify`` writes them, ``-0`` as ``0``.
- The result is an immutable mapping of plain values, ``int`` for an integer and ``float`` for a number whatever was
  given, ``str`` and ``bool``: nothing sets, deletes or adds an item or an attribute, and a copy, a deep copy and a
  pickle are as immutable and as typed. Two are equal when their canonical texts are, and hash so; ``true`` is not
  ``1``, and no plain mapping equals one.
- Each refusal has its code and the option's name: strings and booleans given as numbers, numbers as booleans,
  non-finite values, fractions and unsafe integers for an integer, bounds, decimals, enum, unknown names (first in
  UTF-16 order, before any value), and options that are no object. The Python interface's own values (``NaN``, a
  Python ``int`` no double holds, numpy scalars, a surrogate pair held as two characters) are read as JavaScript
  would read the same JSON, or refused.
- Within the bounds an option with ``x-decimals`` must declare, a value is judged by its decimals exactly (the
  review of slice 2 found ``4105.81`` refused with 12 decimals, past those bounds).

The corpus holds the cases a JSON text can carry, in Python and TypeScript alike (test_options_corpus.py).
"""
from __future__ import annotations

import copy
from decimal import Decimal
from fractions import Fraction
import math
import pickle
import random
import types

import numpy as np
import pytest

from eeglayoutlab.adapters.extensions.options import (CanonicalOptions, OptionError, canonical_options,
                                                       check_declaration, check_option)
from eeglayoutlab.plugins import PluginOptionError

DECLARATION = check_declaration('noise_models', 'example.options', {
    'api': '>=1.0.0,<2.0.0',
    'label': {'en': 'Options'},
    'description': {'en': 'One option of each type.'},
    'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
        'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                'x-label': {'en': 'Fraction'}},
        'scale': {'type': 'number', 'default': 1, 'x-label': {'en': 'Scale'}},
        'terms': {'type': 'integer', 'minimum': -3, 'maximum': 9007199254740991, 'default': 2,
                  'x-label': {'en': 'Terms'}},
        'mode': {'type': 'string', 'enum': ['chord', 'geodesic', '😀'], 'default': 'chord',
                 'x-label': {'en': 'Mode'}},
        'flag': {'type': 'boolean', 'default': False, 'x-label': {'en': 'Flag'}},
    }},
    'capabilities': {},
    'calibration': 'marginal',
})


def _refused(code: str, at: str, options) -> OptionError:
    with pytest.raises(OptionError) as raised:
        canonical_options(DECLARATION, options)
    assert (raised.value.code, raised.value.at) == (code, at), raised.value
    return raised.value


def test_every_option_is_written_out_with_its_default_in_name_order():
    options = canonical_options(DECLARATION, {'terms': 3.0, 'rho': -0.0})
    assert list(options) == ['flag', 'mode', 'rho', 'scale', 'terms']
    assert dict(options) == {'flag': False, 'mode': 'chord', 'rho': 0.0, 'scale': 1.0, 'terms': 3}
    assert options.text == '{"flag":false,"mode":"chord","rho":0,"scale":1,"terms":3}'
    assert math.copysign(1, options['rho']) == 1  # -0 is 0
    assert repr(options) == f'CanonicalOptions({options.text})'
    assert canonical_options(DECLARATION, {}).text == DECLARATION.defaults.text == \
           '{"flag":false,"mode":"chord","rho":0.5,"scale":1,"terms":2}'
    # Numbers as JSON.stringify writes them.
    for scale, text in ((1e21, '1e+21'), (1e-7, '1e-7'), (0.000001, '0.000001'), (123456789012345680000.0,
                        '123456789012345680000'), (5e-324, '5e-324'), (-1.5e-10, '-1.5e-10'),
                        (float(2**53), '9007199254740992'), (2**53, '9007199254740992'),
                        (2**60, '1152921504606847000')):
        assert canonical_options(DECLARATION, {'scale': scale}).text.endswith(f'"scale":{text},"terms":2}}')
    # A Python int is a number when a double holds it exactly, as the same JSON number is; else it is refused.
    _refused('unsafe_integer', 'scale', {'scale': 2**53 + 1})
    _refused('not_finite', 'scale', {'scale': 10**400})


def test_the_values_are_plain_and_typed_whatever_was_given():
    options = canonical_options(DECLARATION, {'scale': 3, 'terms': 4.0, 'rho': np.float64(0.25), 'mode': 'geodesic',
                                              'flag': True})
    assert [type(options[name]) for name in options] == [bool, str, float, float, int]
    assert options['scale'] == 3.0 and options['terms'] == 4 and options['rho'] == 0.25
    # A mapping of another kind is read as an object; a str subclass as its text.
    class Text(str):
        pass
    given = canonical_options(DECLARATION, types.MappingProxyType({'mode': Text('chord')}))
    assert type(given['mode']) is str
    # A surrogate pair held as two characters is the character JavaScript reads, and is written as one.
    two = chr(0xD83D) + chr(0xDE00)
    assert len(two) == 2 and two != '😀'
    pair = canonical_options(DECLARATION, {'mode': two})
    assert pair['mode'] == '😀' and len(pair['mode']) == 1 and pair.text.startswith('{"flag":false,"mode":"😀"')


def test_the_mapping_is_immutable():
    options = canonical_options(DECLARATION, {'rho': 0.25})
    with pytest.raises(TypeError):
        options['rho'] = 0.5  # type: ignore[index]
    with pytest.raises(TypeError):
        del options['rho']  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        options.rho = 0.5  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        options._values = {}  # type: ignore[misc]
    with pytest.raises(AttributeError):
        del options._text
    with pytest.raises(TypeError):
        options._values['rho'] = 0.5  # type: ignore[index]
    for method in ('update', 'pop', 'popitem', 'clear', 'setdefault', '__setitem__', '__delitem__'):
        assert not hasattr(options, method), method
    assert not hasattr(options, '__dict__')
    assert options['rho'] == 0.25 and options.text.endswith('"rho":0.25,"scale":1,"terms":2}')
    # A copy, a deep copy and a pickle are equal to it, and as immutable.
    for made in (copy.copy(options), copy.deepcopy(options), pickle.loads(pickle.dumps(options))):
        assert type(made) is CanonicalOptions and made == options and made.text == options.text
        assert hash(made) == hash(options)
        with pytest.raises(TypeError):
            made['rho'] = 0.5  # type: ignore[index]
    # A plugin is constructed with it and may keep it as it is.
    class Plugin:
        def __init__(self, options):
            self.options = options
    assert Plugin(options).options is options


def test_canonical_options_are_equal_when_their_texts_are():
    """Python's ``True == 1``, and a mapping's equality by items, would make two canonical forms with different texts
    equal; they are compared, and hashed, by the text."""
    assert CanonicalOptions({'a': True}) != CanonicalOptions({'a': 1})
    assert CanonicalOptions({'a': False}) != CanonicalOptions({'a': 0.0})
    assert len({CanonicalOptions({'a': True}), CanonicalOptions({'a': 1})}) == 2
    assert CanonicalOptions({'a': 1, 'b': 'x'}) == CanonicalOptions({'a': 1, 'b': 'x'})
    assert hash(CanonicalOptions({'a': 1, 'b': 'x'})) == hash(CanonicalOptions({'a': 1, 'b': 'x'}))
    assert CanonicalOptions({'a': 1}) == CanonicalOptions({'a': 1.0})  # the same text, {"a":1}
    options = canonical_options(DECLARATION, {'rho': 0.25})
    assert options == canonical_options(DECLARATION, {'rho': 0.25, 'scale': 1})
    assert options != canonical_options(DECLARATION, {'rho': 0.5})
    # No plain mapping equals it, even one with its items; its items compare as a dict.
    assert options != dict(options) and options != types.MappingProxyType(dict(options))
    assert dict(options) == {'flag': False, 'mode': 'chord', 'rho': 0.25, 'scale': 1.0, 'terms': 2}


def test_canonical_options_are_made_of_canonical_values_only():
    for values in ({'a': np.float64(1)}, {'a': np.int64(1)}, {'a': math.nan}, {'a': math.inf}, {'a': 2**53},
                   {'a': None}, {'a': [1]}, {1: 1}):
        with pytest.raises(TypeError):
            CanonicalOptions(values)
    with pytest.raises(ValueError):
        CanonicalOptions({'b': 1, 'a': 2})
    assert CanonicalOptions({'a': 1, 'b': 'x'}).text == '{"a":1,"b":"x"}'


def test_each_refusal_has_its_code_and_the_options_name():
    for value, code in (
            ('0.5', 'type'), (True, 'type'), (None, 'type'), ([0.5], 'type'), ({'value': 0.5}, 'type'),
            (Decimal('0.5'), 'type'), (np.int64(1), 'type'),
            (math.nan, 'not_finite'), (math.inf, 'not_finite'), (-math.inf, 'not_finite'),
            (-0.01, 'minimum'), (0.96, 'maximum'), (0.125, 'decimals'), (0.1 + 0.2, 'decimals'),
            (2**53, 'maximum'), (2**53 + 1, 'unsafe_integer'), (10**400, 'not_finite'),
    ):
        error = _refused(code, 'rho', {'rho': value})
        assert isinstance(error, ValueError) and not isinstance(error, PluginOptionError)
    for value, code in ((2.5, 'not_integer'), (2**53, 'unsafe_integer'), (float(2**53), 'unsafe_integer'),
                        (2**53 + 1, 'unsafe_integer'), (-(2**53), 'unsafe_integer'), (1e300, 'unsafe_integer'),
                        (10**400, 'not_finite'), (-4, 'minimum'), ('3', 'type'), (False, 'type'),
                        (math.nan, 'not_finite')):
        _refused(code, 'terms', {'terms': value})
    assert canonical_options(DECLARATION, {'terms': 2**53 - 1})['terms'] == 2**53 - 1
    for value, code in (('Chord', 'enum'), ('chord ', 'enum'), ('\ud83d', 'enum'), (1, 'type'), (None, 'type')):
        _refused(code, 'mode', {'mode': value})
    for value in (0, 1, 'true', None, np.bool_(True)):
        _refused('type', 'flag', {'flag': value})


def test_unknown_names_are_refused_first_in_utf16_order():
    _refused('unknown', 'Rho', {'Rho': 0.5})
    _refused('unknown', 'zzz', {'rho': 'not a number', 'zzz': 1})
    _refused('unknown', '__proto__', {'__proto__': 1})
    # U+FFFF comes after a surrogate pair in UTF-16, before it in code points.
    _refused('unknown', '😀', {'￿': 1, '😀': 1})
    # Then the first option in name order that fails.
    _refused('minimum', 'rho', {'terms': -5, 'rho': -1})


def test_options_that_are_no_object_are_refused():
    for options in ([], None, 'rho=0.5', 1, ('rho', 0.5), {('rho',): 0.5}, {1: 0.5}):
        _refused('options', '', options)


def _has_decimals_exactly(value: float, decimals: int) -> bool:
    """Whether ``value`` is the double nearest a decimal of at most ``decimals`` places, in exact arithmetic."""
    nearest = round(Fraction(value) * 10**decimals)
    return float(Fraction(nearest, 10**decimals)) == value


def test_a_value_within_the_bounds_is_judged_exactly_by_its_decimals():
    """With bounds at the edge of the range x-decimals allows, +/-2^51 / 10**d, every value of at most ``d`` decimals
    is taken (the double nearest ``k / 10**d``, ``k`` up to 2^51), and its neighbours a unit in the last place away,
    which have more, are refused."""
    rng = random.Random(2)
    for decimals in range(13):
        edge = 2**51 / 10**decimals
        declaration = check_declaration('noise_models', 'example.decimals', {
            'api': '>=1.0.0,<2.0.0', 'label': {'en': 'Decimals'}, 'description': {'en': 'One option.'},
            'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
                'rate': {'type': 'number', 'minimum': -edge, 'maximum': edge, 'x-decimals': decimals, 'default': 0,
                         'x-label': {'en': 'Rate'}}}},
            'capabilities': {}, 'calibration': 'marginal'})
        [rate] = declaration.options
        whole = [2**51, -(2**51), 1, 0] + [rng.randint(-(2**51), 2**51) for _ in range(150)] + \
                [rng.randint(-10**6, 10**6) * 10**rng.randint(0, 9) for _ in range(150)]
        for k in whole:
            if abs(k) > 2**51:
                continue
            value = k / 10**decimals  # the nearest double, as Python divides two ints
            assert check_option(rate, value) == value, (decimals, k)
            for neighbour in (math.nextafter(value, math.inf), math.nextafter(value, -math.inf)):
                assert not _has_decimals_exactly(neighbour, decimals)
                with pytest.raises(OptionError) as raised:
                    check_option(rate, neighbour)
                assert raised.value.code in ('decimals', 'minimum', 'maximum'), (decimals, k, neighbour)
    # The value the review found refused is taken within bounds that keep the rule exact.
    narrow = check_declaration('noise_models', 'example.decimals', {
        'api': '>=1.0.0,<2.0.0', 'label': {'en': 'Decimals'}, 'description': {'en': 'One option.'},
        'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
            'rate': {'type': 'number', 'minimum': 0, 'maximum': 5000, 'x-decimals': 11, 'default': 0,
                     'x-label': {'en': 'Rate'}}}},
        'capabilities': {}, 'calibration': 'marginal'})
    assert check_option(narrow.options[0], 4105.81) == 4105.81


def test_one_value_is_checked_against_its_option():
    rho = DECLARATION.options[2]
    assert rho.name == 'rho' and check_option(rho, 0.25) == 0.25
    with pytest.raises(OptionError) as raised:
        check_option(rho, 0.255)
    assert (raised.value.code, raised.value.at) == ('decimals', 'rho')
