"""Every request format in eeglayoutlab.schemas gives exactly Node's outcome (design 0001, decision 4).

For each variant of the recorded corpus (tests/schema_parity/formats.json.gz: what the Node host's normalizers
answered), Python must parse it as JSON.parse does, accept or reject it as the Node normalizer did, and write the
same canonical bytes.
"""
import copy
import gzip
import json
import math
from pathlib import Path
import struct
import sys

import pytest

from schema_parity_support import (
    CASES, CORPUS, DIVERGENCES_PATH, FORMATS, body_text, case_id, divergence_problems, expected_outcome,
    load_divergences, needs_node, require,
)

require('pydantic')

from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.design_evaluation import canonical_json  # noqa: E402
from eeglayoutlab.schemas.registry import REQUEST_FORMATS  # noqa: E402


RECORDED_VARIANTS = {'coordinate-source': 1430, 'design-evaluation': 1466, 'electrode-editor': 1224, 'project-create': 189,
                     'project-entry': 379, 'project-entry-delete': 33, 'project-entry-patch': 159, 'project-patch': 238,
                     'radius-search': 1332, 'robustness-study': 1206, 'source-reception': 2686}


def test_the_recording_holds_every_format_and_variant():
    """The file check, without Node: the recorded corpus is whole. 10,342 variants of 11 formats, each with its
    request and the host's outcome, accepted and rejected ones in every format."""
    path = Path(__file__).resolve().parent / 'schema_parity/formats.json.gz'
    recorded = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    assert set(recorded) == {'node', 'formats'} and recorded['node'].startswith('v')
    assert {name: len(entry['variants']) for name, entry in recorded['formats'].items()} == RECORDED_VARIANTS
    assert set(recorded['formats']) == set(REQUEST_FORMATS)
    for name, entry in recorded['formats'].items():
        names = [variant['name'] for variant in entry['variants']]
        assert len(set(names)) == len(names), name
        accepted = 0
        for variant in entry['variants']:
            assert ('text' in variant) != ('bytes' in variant), (name, variant['name'])
            assert isinstance(variant['parsed'], bool) and isinstance(variant['accepted'], bool)
            assert (variant['canonical'] is not None) == variant['accepted'] and (variant['accepted'] <= variant['parsed'])
            assert ('error' in variant) == (variant['parsed'] and not variant['accepted']), (name, variant['name'])
            accepted += variant['accepted']
        assert 0 < accepted < len(names), name
    if CORPUS is not None:  # what the tests of this session compare with is this file
        assert CORPUS['formats'] == recorded['formats'] and CORPUS['formats_node'] == recorded['node']


@needs_node
def test_the_recorded_formats_are_the_hosts():
    """While the Node host is in the repository: its normalizers, run now, give the recorded bytes. The recording
    cannot drift before the host leaves, and a variant added to ``formats/*.mjs`` must be recorded
    (``python tests/schema_parity/record_formats.py``). This test leaves with the host (phase 4 plan, slice 2)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / 'schema_parity'))
    import record_formats
    generated, recorded = record_formats.generated(), record_formats.recorded()
    if generated == recorded:
        return
    # Another Node than the one the file was recorded with may word a message differently; everything else, the
    # variants, what is parsed and accepted and every canonical text, is the same under any Node.
    now, then = json.loads(generated.decode('utf-8')), json.loads(recorded.decode('utf-8'))
    assert now['node'].split('.')[0] != then['node'].split('.')[0], 'the same Node gives other bytes than recorded'

    def without_messages(corpus):
        return {name: {**entry, 'variants': [{key: value for key, value in variant.items() if key != 'error'}
                                             for variant in entry['variants']]} for name, entry in corpus['formats'].items()}

    assert without_messages(now) == without_messages(then)


def python_outcome(format_name, text):
    """(parsed, accepted, canonical) as the Python service sees a request text."""
    try:
        value = jsjson.parse(text)
    except ValueError:
        return False, False, None
    try:
        return True, True, jsjson.stringify(REQUEST_FORMATS[format_name].normalize(value))
    except ValueError:
        return True, False, None


class _Key(str):
    pass


def iterative_repr(value):
    """repr() without recursion, for values nested deeper than the recursion limit."""
    out, stack = [], [value]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            out.append(f'[{len(item)}')
            stack.extend(reversed(item))
        elif isinstance(item, dict):
            out.append(f'{{{len(item)}')
            for key, child in reversed(item.items()):
                stack += [child, _Key(key)]
        elif isinstance(item, _Key):
            out.append('key ' + repr(str(item)))
        else:
            out.append(repr(item))
    return ' '.join(out)


def _double(hex_bits):
    return struct.unpack('>d', bytes.fromhex(hex_bits))[0]


@needs_node
def test_every_format_has_a_node_generator():
    assert sorted(FORMATS) == sorted(REQUEST_FORMATS)


@needs_node
@pytest.mark.parametrize('case', CASES, ids=case_id)
def test_variant_parity(case):
    format_name, variant = case
    expected = expected_outcome(format_name, variant)
    parsed, accepted, canonical = python_outcome(format_name, body_text(variant))
    assert (parsed, accepted) == (expected['parsed'], expected['accepted']), variant.get('error')
    assert canonical == expected['canonical']


def test_divergence_list_is_well_formed():
    load_divergences(DIVERGENCES_PATH)


def _divergence(**changes):
    entry = {'format': 'design-evaluation', 'variant': 'k8', 'slice': 3, 'reason': 'K-channel designs',
             'node': {'parsed': True, 'accepted': False, 'canonical_sha256': None},
             'python': {'parsed': True, 'accepted': True, 'canonical': '{"request":{}}'}}
    entry.update(changes)
    return entry


def _write_divergences(tmp_path, entries):
    path = tmp_path / 'divergences.json'
    path.write_text(json.dumps({'schema': 'eeglayoutlab-parity-divergences/1', 'divergences': entries}),
                    encoding='utf-8')
    return path


@pytest.mark.parametrize('entry, message', [
    (_divergence(slice='3'), 'slice'),
    (_divergence(reason=''), 'non-empty'),
    (_divergence(python={'parsed': True, 'accepted': True, 'canonical': None}), 'exactly when'),
    (_divergence(node={'parsed': True, 'accepted': False}), 'needs exactly'),
    (_divergence(python={'parsed': True, 'accepted': False, 'canonical': None}), 'not a divergence'),
])
def test_divergence_list_rejects_malformed_entries(tmp_path, entry, message):
    with pytest.raises(ValueError, match=message):
        load_divergences(_write_divergences(tmp_path, [entry]))


def test_divergence_list_rejects_a_variant_listed_twice(tmp_path):
    with pytest.raises(ValueError, match='twice'):
        load_divergences(_write_divergences(tmp_path, [_divergence(), _divergence(reason='again')]))


def test_divergence_problems_name_unknown_variants_and_changed_node_outcomes(tmp_path):
    listed = load_divergences(_write_divergences(tmp_path, [_divergence(), _divergence(variant='gone')]))
    corpus = {'formats': {'design-evaluation': {'variants': [
        {'name': 'k8', 'parsed': True, 'accepted': False, 'canonical': None}]}}}
    assert divergence_problems(corpus, listed) == ['design-evaluation/gone: no such variant in the Node corpus']
    corpus['formats']['design-evaluation']['variants'][0].update(accepted=True, canonical='{}')
    assert divergence_problems(corpus, listed)[0].startswith('design-evaluation/gone')
    assert divergence_problems(corpus, listed)[1].startswith('design-evaluation/k8: Node now answers')


@needs_node
def test_divergences_still_describe_node():
    # Node is frozen, so a listed variant whose Node outcome changed means the corpus changed under the list.
    assert divergence_problems() == []


@needs_node
@pytest.mark.parametrize('format_name', sorted(REQUEST_FORMATS))
def test_variants_cover_both_outcomes(format_name):
    variants = FORMATS[format_name]
    accepted = sum(expected_outcome(format_name, variant)['accepted'] for variant in variants)
    assert 0 < accepted < len(variants)


@needs_node
@pytest.mark.parametrize('format_name', sorted(REQUEST_FORMATS))
def test_option_lists_match_node(format_name):
    # The variants send every value of Node's lists (formats/*.mjs), so a value added on one side fails parity;
    # this names the list that differs. The Python schemas build their allowed values from the same lists.
    node = CORPUS['formats'][format_name].get('options', {})
    assert node == {key: list(values) for key, values in REQUEST_FORMATS[format_name].options.items()}


@needs_node
def test_design_variants_cover_every_option():
    names = {variant['name'].split('-')[0] for variant in FORMATS['design-evaluation']}
    assert {'spacing', 'noise', 'prior', 'robustness', 'head', 'scenario', 'combo', 'name', 'bytes', 'envelope', 'fixture'} <= names


@needs_node
def test_canonical_design_requests_normalize_to_themselves():
    for variant in FORMATS['design-evaluation']:
        expected = expected_outcome('design-evaluation', variant)
        if expected['accepted']:
            request = jsjson.stringify(json.loads(expected['canonical'])['request'])
            assert canonical_json(jsjson.parse(request)) == request


@needs_node
@pytest.mark.parametrize('case', CASES, ids=case_id)
def test_iterative_parser_matches_json_loads(case):
    # jsjson.parse falls back to _parse_iterative for nesting deeper than Python's recursion limit.
    text = body_text(case[1])
    try:
        expected = iterative_repr(jsjson.parse(text))
    except ValueError:
        expected = 'error'
    try:
        actual = iterative_repr(jsjson._parse_iterative(text))
    except ValueError:
        actual = 'error'
    assert actual == expected


def _as_parsed(value):
    """A json.loads value as jsjson.parse holds it: every number a double."""
    if isinstance(value, dict):
        return {key: _as_parsed(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_as_parsed(child) for child in value]
    return jsjson.to_number(value) if jsjson.is_number(value) else value


def _no_constants(name):
    raise ValueError(name)


@needs_node
@pytest.mark.parametrize('case', [case for case in CASES if 'text' in case[1]], ids=case_id)
def test_python_values_normalize_like_parsed_json(case):
    # Command-line and notebook callers pass Python values, in which integers stay int. The schemas must give
    # Node's outcome for them too, and must not change the value they are given.
    format_name, variant = case
    try:
        value = json.loads(variant['text'], parse_constant=_no_constants)
        if iterative_repr(_as_parsed(value)) != iterative_repr(jsjson.parse(variant['text'])):
            return  # json.loads reads this text differently (a byte order mark, for example)
        before = copy.deepcopy(value)
    except (ValueError, RecursionError):
        return
    try:
        canonical = jsjson.stringify(REQUEST_FORMATS[format_name].normalize(value))
    except ValueError:
        canonical = None
    assert canonical == expected_outcome(format_name, variant)['canonical']
    assert iterative_repr(value) == iterative_repr(before)


def test_deep_nesting_is_parsed_like_json_parse():
    depth = 30000
    value = jsjson.parse('{"a":' + '[' * depth + '1' + ']' * depth + ',"a":2,"b":[{"c":-0}]}')
    assert value == {'a': 2.0, 'b': [{'c': 0.0}]} and list(value) == ['a', 'b']
    nested = jsjson.parse('[' * depth + ']' * depth)
    for _ in range(depth - 1):
        nested = nested[0]
    assert nested == []
    for text in ('[' * depth + ']' * (depth - 1), '[' * depth + ']' * depth + 'x', '[' * depth + 'NaN' + ']' * depth):
        with pytest.raises(ValueError):
            jsjson.parse(text)


@needs_node
def test_number_spelling_matches_json_stringify():
    mismatches = [(bits, text, jsjson.number_to_string(_double(bits))) for bits, text in CORPUS['numbers']
                  if jsjson.number_to_string(_double(bits)) != text]
    assert mismatches == []
    # Python's own spelling differs for many of the same values.
    assert sum(json.dumps(_double(bits)) != text for bits, text in CORPUS['numbers']) > len(CORPUS['numbers']) // 4


@needs_node
def test_hypot_matches_v8_bit_for_bit():
    rows = [([_double(b) for b in row[:3]], _double(row[3])) for row in CORPUS['hypot']]
    assert [d for d, expected in rows if struct.pack('>d', jsjson.hypot(*d)) != struct.pack('>d', expected)] == []
    # math.hypot differs from V8's Kahan sum in the last bit for some inputs.
    assert any(math.hypot(*d) != expected for d, expected in rows)


@needs_node
def test_significant_digit_and_rounding_rules_match():
    assert [b for b, expected in CORPUS['precision'] if jsjson.equals_to_precision(_double(b), 4) != expected] == []
    for b, expected, rounded in CORPUS['round2']:
        value = _double(b)
        assert jsjson.round_half_up(value * 100) == _double(rounded)
        assert (jsjson.round_half_up(value * 100) / 100 == value) == expected
    # Python's round() is half-even and so is not Math.round.
    assert round(0.5) != jsjson.round_half_up(0.5)


def test_utf16_slice_and_quote_follow_javascript():
    name = 'a' + '\U0001F600' * 60
    sliced = jsjson.slice_utf16(name, 100)
    assert len(sliced) == 51 and sliced[-1] == '\ud83d'  # 'a', 49 emoji, then the lone high surrogate of the 50th
    assert name[:100] != sliced
    assert jsjson.quote(sliced).endswith('\\ud83d"')
    assert jsjson.quote(' \x7f\x00\x1f"\\') == '" \x7f\\u0000\\u001f\\"\\\\"'
    with pytest.raises(ValueError):
        jsjson.parse('NaN')
    with pytest.raises(ValueError):
        jsjson.parse('﻿{}')
