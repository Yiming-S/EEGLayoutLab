"""The radius-sweep input (plan 0005 slice 11, ``schemas.radius_sweep``): normalization, its limits and messages, the
canonical form the OpenAPI document describes, and the expansion into radius requests. Slice 12's seed indices are
in test_seed_index.py.

Python only: the Node host has no sweep, so the format is in ``registry.SERVICE_FORMATS`` and the parity corpus has
no variants of it.
"""
from __future__ import annotations

import pytest

from schema_parity_support import require

require('pydantic')

from pydantic import TypeAdapter  # noqa: E402

from eeglayoutlab.schemas import jsjson, radius_search, radius_sweep as sweep  # noqa: E402
from eeglayoutlab.schemas.options import SPACING_VALUE  # noqa: E402
from eeglayoutlab.schemas.registry import REQUEST_FORMATS, SERVICE_FORMATS  # noqa: E402

from .key_parity_support import PRIOR, SPATIAL  # noqa: E402

AL_AR = {'mode': 'preset', 'mask_codes': ['AL', 'AR']}
BASE = {'electrode_counts': [16], 'radii_mm': [35], 'regions': [AL_AR]}


def refused(value) -> str:
    with pytest.raises(ValueError) as caught:
        sweep.normalize_sweep(value)
    return str(caught.value)


def test_the_canonical_input_has_its_defaults_order_and_no_repeats():
    canonical = sweep.normalize_sweep({
        'title': '  K by radius  ', 'notes': ' kept as written ', 'electrode_counts': [16, 8, 8.0, 64],
        'radii_mm': [40, 30, 40], 'regions': [{'mode': 'preset', 'mask_codes': ['AR', 'AL']}, AL_AR,
                                              {'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'region_count': 2},
                                              {'mode': 'whole_surface', 'region_count': 3, 'mask_codes': []},
                                              {'mode': 'whole_surface', 'region_count': 3},
                                              {'mode': 'preset', 'mask_codes': ['PL', 'PL', 'FM']}],
        'data_priors': [None, PRIOR, None, dict(PRIOR)], 'seed_indices': [0, 0.0],
        'allocation_mode': 'balanced', 'objective_mode': 'composite', 'min_spacing_mm': 4})
    assert list(canonical) == ['title', 'notes', 'electrode_counts', 'radii_mm', 'regions', 'data_priors',
                               'seed_indices', 'objective_mode']
    assert canonical['title'] == 'K by radius' and canonical['notes'] == ' kept as written '
    assert canonical['electrode_counts'] == [8, 16, 64] and canonical['radii_mm'] == [30, 40]
    assert canonical['regions'] == [{'mode': 'preset', 'region_count': 2, 'mask_codes': ['AL', 'AR']},
                                    {'mode': 'whole_surface', 'region_count': 3},
                                    {'mode': 'preset', 'region_count': 3, 'mask_codes': ['PL', 'PL', 'FM']}]
    assert canonical['data_priors'] == [None, {**PRIOR, 'length_mm': 20}] and canonical['seed_indices'] == [0]
    assert sweep.normalize_sweep(canonical) == canonical
    assert sweep.normalize_sweep({**BASE, 'title': ' \t'})['title'] == sweep.DEFAULT_TITLE == '布局扫描'
    shared = sweep.normalize_sweep({**BASE, 'noise_model': SPATIAL, 'allocation_mode': 'adaptive',
                                    'min_spacing_mm': 10, 'objective_mode': 'min'})
    assert list(shared)[7:] == ['noise_model', 'allocation_mode', 'min_spacing_mm']
    assert shared['noise_model'] == {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}
    assert 'noise_model' not in sweep.normalize_sweep({**BASE, 'noise_model': {'kind': 'iid'}})


def test_field_objective_survives_sweep_validation_and_expansion():
    request = {**BASE, 'objective_mode': 'field', 'seed_indices': [0, 1], 'min_spacing_mm': 3.85}
    normalized = sweep.normalize_sweep(request)
    assert sweep.RadiusSweepInput.model_validate(request).canonical() == normalized
    assert [run['request']['objective_mode'] for run in sweep.expand(normalized)] == ['field', 'field']
    assert [run['request']['min_spacing_mm'] for run in sweep.expand(normalized)] == [3.85, 3.85]


def test_every_rule_refuses_with_its_message():
    assert refused([BASE]) == refused(None) == sweep.BODY
    for member in ('data_prior', 'electrode_count', 'radius_mm', 'mode', 'seed_index', 'name'):
        assert refused({**BASE, member: None}) == sweep.FIELDS_MESSAGE
    # Plan 0005 slice 15: a sweep runs on the Ernie template head only.
    assert refused({**BASE, 'head_id': 'ixi002'}) == sweep.FIELDS_MESSAGE
    assert refused({**BASE, 'design_head_ids': ['ernie_xh', 'ixi002']}) == sweep.FIELDS_MESSAGE
    for title, notes in ((1, ''), ('a' * 201, ''), ('😀' * 101, ''), ('t', 'n' * 2001), ('t', 4), (None, 3)):
        value = {**BASE, 'title': title, 'notes': notes}
        if title is None:
            del value['title']
        if notes is None:
            del value['notes']
        assert refused(value) == sweep.TEXT, (title, notes)
    assert sweep.normalize_sweep({**BASE, 'title': '😀' * 100, 'notes': 'n' * 2000})['title'] == '😀' * 100
    for counts in ([], [10], [True], ['8'], [8] * 8, 8, None):
        assert refused({**BASE, 'electrode_counts': counts}) == sweep.COUNTS, counts
    for radii in ([], [12], [85], [35.5], list(range(15, 81, 5)) + [35]):
        assert refused({**BASE, 'radii_mm': radii}) == sweep.RADII, radii
    bad_sets = ({'mode': 'preset', 'mask_codes': ['AL'] * 5}, {'mode': 'preset', 'mask_codes': []},
                {'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'region_count': 3},
                {'mode': 'preset', 'mask_codes': ['AL', 'XX']}, {'mode': 'preset'},
                {'mode': 'whole_surface', 'region_count': 5}, {'mode': 'low_hair'},
                {'mode': 'low_hair', 'region_count': 2, 'mask_codes': ['AL', 'AR']},
                {'mode': 'whole_surface', 'region_count': 2, 'extra': 1}, {'mode': 'spiral', 'region_count': 2},
                'AL', None)
    for region_set in bad_sets:
        assert refused({**BASE, 'regions': [region_set]}) == sweep.REGIONS, region_set
    assert refused({**BASE, 'regions': []}) == refused({**BASE, 'regions': [AL_AR] * 37}) == sweep.REGIONS
    assert refused({**BASE, 'data_priors': []}) == refused({**BASE, 'data_priors': [None] * 5}) == sweep.PRIORS
    assert refused({**BASE, 'data_priors': [{'rho': 0}]}) == radius_search.PRIOR_FORMAT
    # Plan 0005 slice 12: 1 to 10 seed indices of 0 to 9 (test_seed_index.py has the accepted ones).
    for seeds in ([], [10], [-1], [0.5], ['0'], [True], 0, list(range(10)) + [0]):
        assert refused({**BASE, 'seed_indices': seeds}) == sweep.SEEDS, seeds
    assert refused({**BASE, 'noise_model': {'kind': 'brain_background', 'fraction': 0.5}}) == \
        radius_search.NOISE_BRAIN_BACKGROUND
    assert refused({**BASE, 'allocation_mode': 'greedy'}) == radius_search.ALLOCATION_MODE
    assert refused({**BASE, 'min_spacing_mm': 3.851}) == SPACING_VALUE
    assert refused({**BASE, 'noise_model': SPATIAL, 'data_priors': [None, PRIOR]}) == radius_search.PRIOR_WITH_NOISE
    assert sweep.normalize_sweep({**BASE, 'noise_model': SPATIAL, 'data_priors': [None]})['noise_model']


def test_at_most_500_combinations_counted_after_deduplication():
    sets = [{'mode': 'preset', 'mask_codes': [code]} for code in radius_search.MASK_CODES] + [
        {'mode': 'whole_surface', 'region_count': 1}]
    five_hundred = {'electrode_counts': [8, 12, 16, 24, 32], 'radii_mm': list(range(15, 65, 5)), 'regions': sets}
    assert sweep.run_count(sweep.normalize_sweep(five_hundred)) == 500
    # Repeats do not count; 4 x 9 x 2 x 7 = 504 is the smallest product over 500 the axes can form.
    assert sweep.run_count(sweep.normalize_sweep({**five_hundred, 'regions': sets + sets[:3]})) == 500
    over = {'electrode_counts': [8, 12], 'radii_mm': list(range(15, 50, 5)), 'regions': sets[:9],
            'data_priors': [None, PRIOR, {**PRIOR, 'rho': 0.3}, {**PRIOR, 'rho': 0.4}]}
    assert refused(over) == sweep.TOO_MANY.format(n=504) == '组合数为504，超过500个上限；请减少取值'


def test_the_model_accepts_what_the_rules_accept_and_describes_the_canonical_input():
    raw = {'electrode_counts': [64, 8], 'radii_mm': [35], 'regions': [{'mode': 'preset', 'mask_codes': ['AR', 'AL']}],
           'min_spacing_mm': 10}
    adapter = TypeAdapter(sweep.RadiusSweepInput)
    canonical = sweep.canonical(adapter.validate_python(raw))
    assert canonical == sweep.normalize_sweep(raw)
    assert sweep.canonical(adapter.validate_python(canonical)) == canonical
    with pytest.raises(ValueError):
        adapter.validate_python({**raw, 'regions': []})
    format = SERVICE_FORMATS['radius-sweep']
    assert format.schema_name == 'RadiusSweepInput' and format.node == '' and 'radius-sweep' not in REQUEST_FORMATS
    assert format.normalize(raw) == canonical
    schema = adapter.json_schema()
    assert schema['required'] == ['electrode_counts', 'radii_mm', 'regions']


def test_the_expansion_order_requests_and_invalid_combinations():
    canonical = sweep.normalize_sweep({
        'electrode_counts': [64, 8], 'radii_mm': [35, 30],
        'regions': [{'mode': 'preset', 'mask_codes': ['AR', 'AL']}, {'mode': 'whole_surface', 'region_count': 6}],
        'data_priors': [None, PRIOR], 'allocation_mode': 'adaptive'})
    runs = sweep.expand(canonical)
    assert [run['index'] for run in runs] == list(range(16))
    assert [tuple(run['axes'].values()) for run in runs[:8]] == [
        (8, 30, 0, 0, 0), (8, 35, 0, 0, 0), (64, 30, 0, 0, 0), (64, 35, 0, 0, 0),
        (8, 30, 1, 0, 0), (8, 35, 1, 0, 0), (64, 30, 1, 0, 0), (64, 35, 1, 0, 0)]
    assert all(run['axes']['data_prior'] == 1 for run in runs[8:])
    assert runs[0]['request'] == {'region_count': 2, 'radius_mm': 30, 'mode': 'preset', 'mask_codes': ['AL', 'AR'],
                                  'allocation_mode': 'adaptive', 'electrode_count': 8}
    assert runs[2]['request'] == {'region_count': 2, 'radius_mm': 30, 'mode': 'preset', 'mask_codes': ['AL', 'AR'],
                                  'allocation_mode': 'adaptive'}
    assert runs[10]['request']['data_prior'] == {**PRIOR, 'length_mm': 20}
    # 8 electrodes cannot give 6 regions 4 each.
    assert (runs[4]['request'], runs[4]['message']) == (None, radius_search.ELECTRODE_COUNT_ADAPTIVE)
    assert runs[6]['request'] == {'region_count': 6, 'radius_mm': 30, 'mode': 'whole_surface',
                                  'allocation_mode': 'adaptive'}
    for run in runs:
        if run['request'] is not None:
            assert run['message'] is None
            assert jsjson.stringify(radius_search.submitted_request(run['request'])) == jsjson.stringify(run['request'])
    single = sweep.expand(sweep.normalize_sweep({**BASE, 'regions': [{'mode': 'preset', 'mask_codes': ['FM']}],
                                                 'allocation_mode': 'adaptive'}))
    assert single[0]['message'] == radius_search.ALLOCATION_SINGLE
