"""``schemas.radius_search.normalize_request`` is Node's ``normalizeRequest`` (phase 2 slice 3), messages included.

The variants are those of the schema parity corpus (``tests/schema_parity/formats/radius-search.mjs``), which
records Node's message for every rejected request. ``tests/test_schema_parity.py`` and
``tests/test_schema_service.py`` already compare acceptance and canonical bytes through the registry; here the
messages, which the Node host returns from ``POST /api/local-compute/jobs`` and writes into failed tasks.

Plan 0005 slice 9: ``min_spacing_mm``, which Node refuses as an unknown field. The variants Python accepts are listed
in ``tests/schema_parity/divergences.json``; the refused ones (``min-spacing-*-refused``) give Python's
``SPACING_VALUE`` where Node gives ``UNKNOWN_FIELD``. Plan 0005 slice 12: ``seed_index`` likewise, the refused ones
(``seed-index-*-refused``) giving ``SEED_INDEX_VALUE``.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

from schema_parity_support import FORMATS, body_text, expected_outcome, is_divergent, needs_node, require

require('pydantic')

from eeglayoutlab.schemas import jsjson, radius_search  # noqa: E402
from eeglayoutlab.schemas.radius_search import in_catalog_order, normalize_request, submitted_request  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = FORMATS.get('radius-search', [])
MESSAGES = {value for name, value in vars(radius_search).items() if name.isupper() and isinstance(value, str)}
# Plan 0005 slice 9: the message of a min_spacing_mm both refuse, which Node gives as an unknown field.
SPACING_REFUSED = {variant['name']: radius_search.SPACING_VALUE for variant in VARIANTS
                   if variant['name'].startswith('min-spacing-') and variant['name'].endswith('-refused')}
# Plan 0005 slice 12: the message of a seed_index both refuse.
SEED_REFUSED = {variant['name']: radius_search.SEED_INDEX_VALUE for variant in VARIANTS
                if variant['name'].startswith('seed-index-') and variant['name'].endswith('-refused')}
PYTHON_REFUSED = {**SPACING_REFUSED, **SEED_REFUSED}


def _outcome(value):
    try:
        return jsjson.stringify(normalize_request(value)), None
    except ValueError as error:
        return None, str(error)


@needs_node
@pytest.mark.parametrize('variant', [v for v in VARIANTS if v['parsed']], ids=lambda v: v['name'])
def test_normalize_request_gives_node_canonical_or_node_message(variant):
    value = jsjson.parse(body_text(variant))
    before = copy.deepcopy(value)
    if is_divergent('radius-search', variant):
        assert _outcome(value) == (expected_outcome('radius-search', variant)['canonical'], None)
    elif variant['name'] in PYTHON_REFUSED:
        assert variant.get('error') == radius_search.UNKNOWN_FIELD
        assert _outcome(value) == (None, PYTHON_REFUSED[variant['name']])
    else:
        assert _outcome(value) == (variant['canonical'], variant.get('error'))
    assert value == before


@needs_node
def test_the_variants_reach_every_node_message():
    assert {variant['error'] for variant in VARIANTS if 'error' in variant} | set(PYTHON_REFUSED.values()) == MESSAGES


@needs_node
def test_the_spacing_departures_are_corpus_variants():
    """Plan 0005 slice 9: every allowed spacing, the dropped default and null, a free mode and an adaptive K search
    are listed departures; the refused spellings are refused by both."""
    divergent = {variant['name']: jsjson.parse(expected_outcome('radius-search', variant)['canonical'])
                 for variant in VARIANTS if is_divergent('radius-search', variant)}
    assert {request.get('min_spacing_mm') for request in divergent.values()} == {None, 6, 8, 10, 12}
    assert {request['mode'] for request in divergent.values()} == {'preset', 'whole_surface'}
    assert any(request.get('allocation_mode') == 'adaptive' for request in divergent.values())
    # The spacing is the last key, or the one before a seed index (plan 0005 slice 12).
    for request in divergent.values():
        if 'min_spacing_mm' in request:
            assert list(request)[-1] == 'min_spacing_mm' or list(request)[-2:] == ['min_spacing_mm', 'seed_index']
    assert len(SPACING_REFUSED) >= 5 and not set(SPACING_REFUSED) & set(divergent)


@needs_node
def test_the_seed_departures_are_corpus_variants():
    """Plan 0005 slice 12: seed indices 1 to 9 are kept as the last key, 0 and null are dropped, in preset and free
    modes, with a spacing and with an adaptive K search; the refused spellings are refused by both."""
    divergent = {variant['name']: jsjson.parse(expected_outcome('radius-search', variant)['canonical'])
                 for variant in VARIANTS if is_divergent('radius-search', variant) and variant['name'].startswith('seed-index-')}
    assert {request.get('seed_index') for request in divergent.values()} >= {None, 1, 2, 9}
    assert all(list(request)[-1] == 'seed_index' for request in divergent.values() if 'seed_index' in request)
    for name in ('seed-index-0-dropped', 'seed-index-null-dropped'):
        assert 'seed_index' not in divergent[name]
        assert divergent[name] == normalize_request(jsjson.parse(body_text(next(v for v in VARIANTS if v['name'] == 'base-preset'))))
    assert divergent['seed-index-float-1']['seed_index'] == 1
    assert divergent['seed-index-with-spacing-10']['min_spacing_mm'] == 10
    assert {request['mode'] for request in divergent.values()} == {'preset', 'whole_surface'}
    assert any(request.get('allocation_mode') == 'adaptive' for request in divergent.values())
    assert len(SEED_REFUSED) >= 6 and not set(SEED_REFUSED) & set(divergent)


@pytest.mark.parametrize('value, expected', [
    (None, None), (0, None), (-0.0, None), (1, 1), (9, 9), (1.0, 1), (True, ValueError), ('1', ValueError),
    (1.5, ValueError), (-1, ValueError), (10, ValueError), ([1], ValueError), (float('nan'), ValueError),
])
def test_the_seed_index_is_an_integer_0_to_9_and_0_is_the_request_of_before(value, expected):
    base = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 8,
            'min_spacing_mm': 10}
    if expected is ValueError:
        assert _outcome({**base, 'seed_index': value}) == (None, radius_search.SEED_INDEX_VALUE)
        assert _outcome({'seed_index': value, **base, 'radius_mm': 36}) == (None, radius_search.SEED_INDEX_VALUE)
        return
    request = normalize_request({**base, 'seed_index': value})
    if expected is None:
        assert request == normalize_request(base) and 'seed_index' not in request
    else:
        assert list(request)[-2:] == ['min_spacing_mm', 'seed_index'] and request['seed_index'] == expected
        assert type(request['seed_index']) is int
    # The schema's canonical form is the normalizer's.
    assert radius_search.RadiusSearchRequest.model_validate({**base, 'seed_index': value}).canonical() == request
    assert submitted_request({'seed_index': value, **base, 'mask_codes': ['AR', 'AL']}) == request


@needs_node
def test_canonical_requests_normalize_to_themselves():
    # As check-api-contracts.mjs asserts for Node: the canonical request is a fixed point.
    for variant in VARIANTS:
        if variant['accepted']:
            assert _outcome(jsjson.parse(variant['canonical'])) == (variant['canonical'], None)


def test_python_values_follow_javascript_values():
    request = {'region_count': 2, 'radius_mm': 30, 'mode': 'preset', 'mask_codes': ('PL', 'PL')}
    assert normalize_request(request) == {'region_count': 2, 'radius_mm': 30, 'mode': 'preset', 'mask_codes': ['PL', 'PL']}
    assert _outcome({**request, 'region_count': True}) == (None, radius_search.REGION_COUNT)
    assert _outcome({**request, 'radius_mm': 10**400}) == (None, radius_search.RADIUS)
    assert _outcome({**request, 'mode': 'whole_surface', 'mask_codes': None}) == (None, radius_search.FREE_MASKS)
    assert _outcome({**request, 'noise_model': {'kind': 'spatial', 'rho': 0.5, 'length_mm': True}}) == \
        (None, radius_search.NOISE_UNSUPPORTED)
    assert _outcome({**request, 1: 2}) == (None, radius_search.UNKNOWN_FIELD)


def test_a_deeply_nested_value_is_rejected_without_a_traceback(monkeypatch):
    require('fastapi')
    require('httpx')
    from .service_support import loopback_client, make_app

    caught = []
    monkeypatch.setattr(sys, 'unraisablehook', caught.append)
    client = loopback_client(make_app(ROOT), csrf=True)
    deep = '{"a":' * 3000 + '1' + '}' * 3000
    for field, body in (('noise_model', '{"kind":' + deep + '}'), ('mask_codes', '[' + deep + ']'), ('data_prior', deep)):
        text = '{"region_count":1,"radius_mm":30,"mode":"preset","mask_codes":["PL"],"' + field + '":' + body + '}'
        response = client.post('/api/normalize/radius-search', content=text.encode(),
                               headers={'content-type': 'application/json'})
        assert response.status_code == 400 and response.json()['code'] == 'invalid_request'
        assert response.json()['error'].endswith(_outcome(jsjson.parse(text))[1])
    assert caught == []


def test_submitted_requests_list_their_masks_in_catalog_order():
    """Plan 0005, decision K6: the service keys PR+PL as PL+PR; repeats stay, the key order stays, a request in
    catalog order or without masks is returned as it is, and Node's checks still come first."""
    base = {'region_count': 3, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['OR', 'PR', 'PR'], 'electrode_count': 16}
    assert jsjson.stringify(submitted_request(base)) == jsjson.stringify({**base, 'mask_codes': ['PR', 'PR', 'OR']})
    assert normalize_request(base)['mask_codes'] == ['OR', 'PR', 'PR']
    ordered = normalize_request({**base, 'mask_codes': ['PL', 'AR', 'FM']})
    assert in_catalog_order(ordered) is ordered
    free = normalize_request({'region_count': 2, 'radius_mm': 35, 'mode': 'low_hair', 'mask_codes': []})
    assert in_catalog_order(free) is free
    assert [radius_search.MASK_CODES.index(code) for code in submitted_request(
        {**base, 'region_count': 6, 'mask_codes': list(reversed(radius_search.MASK_CODES[:6]))})['mask_codes']] == list(range(6))
    with pytest.raises(ValueError, match=radius_search.PRESET_MASKS):
        submitted_request({**base, 'mask_codes': ['PR', 'XX', 'PL']})


@needs_node
def test_every_accepted_variant_is_submitted_in_catalog_order():
    for variant in VARIANTS:
        if variant['accepted']:
            request = submitted_request(jsjson.parse(variant['canonical']))
            masks = request.get('mask_codes', [])
            assert masks == sorted(masks, key=radius_search.MASK_CODES.index)
            assert sorted(masks) == sorted(jsjson.parse(variant['canonical']).get('mask_codes', []))
