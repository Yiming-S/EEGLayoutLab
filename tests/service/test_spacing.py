"""The minimum electrode spacing in the service (plan 0005 slice 9, decision K8), Python alone: Node refuses the field
(the departures are listed in tests/schema_parity/divergences.json and compared in the parity tests).

- The normalizers of the radius search, the coordinate evaluation and the robustness study drop 4 and ``null`` (the
  request of before keeps its bytes), keep 6, 8, 10 and 12 as the last key (a study after ``design``, copied into
  every case request) and refuse anything else with ``SPACING_VALUE``; an evaluation or study whose points are closer
  than the spacing is refused with ``spacing_message``.
- The result checks take the request's spacing: a radius layout, an evaluation's coordinates and its completed offset
  trials, and an edit at its parent's spacing (``parent_spacing_mm``, ``EditorJobs.check_result``), with Node's
  messages; at 4 mm they are Node's checks.
- Capacity (``jobs.radius_capacity``): the verdicts and messages of ``assess`` on a synthetic table, ``check``'s 400,
  the table read only while it names the root's pointer digests; on the stored table no request at 4 mm is refused,
  a few refusals are pinned, and a request each region holds alone is ``regions_fit``, no promise of a layout.
- The library lists a 10 mm search and a 10 mm evaluation with ``spacing_mm`` 10 and the search's label ending in
  ``最小间距10 mm``.
- HTTP: ``POST /api/local-compute/capacity`` answers the capacity (200), a normalizer refusal (400) and 404 without
  the radius search; a submission the table refuses is a 400 with its message and queues nothing, a lookup is never
  refused, a 4 mm submission is never judged, and a 10 mm layout closer than 10 mm fails its result check.
- The command line: ``--min-spacing`` reaches both requests, and ``search_one`` refuses before the worker starts.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
from unittest import mock

import pytest

from .key_parity_support import require

require('fastapi')
require('httpx')
require('pydantic')

from eeglayoutlab.cli import run as cli_run  # noqa: E402
from eeglayoutlab.cli.science import parse_science_args  # noqa: E402
from eeglayoutlab.jobs import radius_capacity as capacity  # noqa: E402
from eeglayoutlab.jobs.design_result import DesignResultError, normalize_design_request, validate_design_result  # noqa: E402
from eeglayoutlab.jobs.editor import EditorJobs  # noqa: E402
from eeglayoutlab.jobs.editor_records import EditorResultError, parent_spacing_mm, validate_editor_result  # noqa: E402
from eeglayoutlab.jobs.integrity import InputIntegrity  # noqa: E402
from eeglayoutlab.jobs.library import Library, spacing_label  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusResultError, validate_worker_result  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.jobs.studies import StudyError, normalize_study_input  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.design_evaluation import spacing_message  # noqa: E402
from eeglayoutlab.schemas.options import SPACING_VALUE  # noqa: E402
from eeglayoutlab.schemas.radius_search import RadiusSearchRequest, normalize_request, submitted_request  # noqa: E402

from .compute_support import REQUESTS, compute_root, json_body, key_of, poll, post, serving  # noqa: E402
from .design_support import DESIGN, baseline_result, perturbation  # noqa: E402
from .key_parity_support import PRIOR  # noqa: E402
from .editor_support import evaluate as editor_request, evaluate_result  # noqa: E402
from .library_support import SPACING_GRID, forward_inputs, library_root, radius_result, spacing_layouts  # noqa: E402
from .studies_support import STUDY_DESIGN, study_input  # noqa: E402
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

REAL_TABLE = Path(__file__).resolve().parents[2] / capacity.TABLE
CAPACITY = '/api/local-compute/capacity'
LOOKUP = '/api/local-compute/lookup'
JOBS = '/api/local-compute/jobs'
BAD_SPACINGS = (14, 0, -4, 3.851, 0.001, 12.01, float('nan'), float('inf'), '10', True, False, [10], {})
GRID_12 = [[(i % 8) * 12.0, (i // 8) * 12.0, 0.0] for i in range(64)]


def outcome(normalize, value):
    try:
        return jsjson.stringify(normalize(value)), None
    except ValueError as error:
        return None, str(error)


# --- Normalizers ------------------------------------------------------------------------------------------------------

def test_the_radius_request_drops_the_default_keeps_the_others_last_and_refuses_the_rest():
    base = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PR', 'PL'], 'electrode_count': 16}
    for normalize in (normalize_request, submitted_request):
        plain = outcome(normalize, base)
        for default in (4, 4.0, None):
            assert outcome(normalize, {**base, 'min_spacing_mm': default}) == plain
        for spacing in (0.01, 3.8, 3.85, 4.5, 5, 6, 8, 10, 12, 10.0):
            text, error = outcome(normalize, {**base, 'min_spacing_mm': spacing})
            assert error is None and text == plain[0][:-1] + f',"min_spacing_mm":{spacing:g}}}'
            assert RadiusSearchRequest.model_validate(jsjson.parse(text)).canonical() == jsjson.parse(text)
        for bad in BAD_SPACINGS:
            assert outcome(normalize, {**base, 'min_spacing_mm': bad}) == (None, SPACING_VALUE)
    assert SPACING_VALUE == '最小电极间距须为0.01–12 mm，最多保留两位小数'


def test_joint_radius_request_normalizes_head_order_rejects_conflicts_and_preserves_spacing():
    base = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'min_spacing_mm': 3.85}
    heads = ['personal-0123456789ab', 'ixi002', 'ernie_xh']
    for normalize in (normalize_request, submitted_request):
        joint = normalize({**base, 'design_head_ids': heads, 'objective_mode': 'field'})
        assert joint == normalize({**base, 'design_head_ids': heads[::-1], 'objective_mode': 'field'})
        assert list(joint)[-1] == 'design_head_ids' and joint['design_head_ids'] == sorted(heads)
        assert joint['min_spacing_mm'] == 3.85
        assert RadiusSearchRequest.model_validate(joint).canonical() == joint
        for invalid in ([], ['ixi002'], ['ixi002', 'ixi002'], ['ixi002', 'IXI003'], ['ixi002', None], 'ixi002'):
            with pytest.raises(ValueError):
                normalize({**base, 'design_head_ids': invalid})
        for incompatible in ({'head_id': 'ixi002'}, {'data_prior': PRIOR}, {'objective_mode': 'composite'}):
            with pytest.raises(ValueError):
                normalize({**base, 'design_head_ids': heads, **incompatible})


def test_the_design_request_keeps_its_spacing_last_and_refuses_closer_points():
    request = {'action': 'evaluate', 'design': {**DESIGN, 'xyz_mm': GRID_12}, 'radius_mm': 6, 'seed': 42,
               'noise_model': {'kind': 'spatial', 'rho': .5, 'length_mm': 20}}
    plain = outcome(normalize_design_request, request)
    assert plain[1] is None
    for default in (4, None):
        assert outcome(normalize_design_request, {**request, 'min_spacing_mm': default}) == plain
    for spacing in (3.8, 3.85, 4.5, 6, 8, 10, 12):
        canonical = normalize_design_request({**request, 'min_spacing_mm': spacing})
        assert list(canonical)[-1] == 'min_spacing_mm' and canonical['min_spacing_mm'] == spacing
        assert {k: v for k, v in canonical.items() if k != 'min_spacing_mm'} == jsjson.parse(plain[0])
    for bad in BAD_SPACINGS:
        assert outcome(normalize_design_request, {**request, 'min_spacing_mm': bad}) == (None, SPACING_VALUE)
    pitch6 = {**request, 'design': DESIGN}  # 6 mm apart
    assert outcome(normalize_design_request, {**pitch6, 'min_spacing_mm': 6})[1] is None
    for spacing in (8, 10, 12):
        assert outcome(normalize_design_request, {**pitch6, 'min_spacing_mm': spacing}) == \
            (None, spacing_message(spacing))
    assert spacing_message(10) == '最小直线点距需达到10 mm'
    pitch385 = {**request, 'design': {**DESIGN, 'xyz_mm': [[(i % 8) * 3.85, (i // 8) * 3.85, 0] for i in range(64)]}}
    assert normalize_design_request({**pitch385, 'min_spacing_mm': 3.85})['min_spacing_mm'] == 3.85
    assert outcome(normalize_design_request, pitch385) == (None, spacing_message(4))
    assert outcome(normalize_design_request, {**pitch385, 'min_spacing_mm': 3.86}) == (None, spacing_message(3.86))


def test_the_study_copies_its_spacing_into_every_case():
    design = {**STUDY_DESIGN, 'xyz_mm': GRID_12}
    plain = outcome(normalize_study_input, study_input(design=design))
    for default in (4, None):
        assert outcome(normalize_study_input, study_input(design=design, min_spacing_mm=default)) == plain
    study = normalize_study_input(study_input(design=design, min_spacing_mm=12))
    assert list(study) == ['protocol', 'title', 'notes', 'design', 'min_spacing_mm', 'annotation', 'requests']
    assert study['min_spacing_mm'] == 12
    assert [list(r)[-1] for r in study['requests']] == ['min_spacing_mm'] * 2
    assert [r['min_spacing_mm'] for r in study['requests']] == [12, 12]
    for value, message in ((3.851, SPACING_VALUE), ('10', SPACING_VALUE)):
        with pytest.raises(StudyError) as caught:
            normalize_study_input(study_input(design=design, min_spacing_mm=value))
        assert (caught.value.status, caught.value.message) == (400, message)
    with pytest.raises(StudyError) as caught:
        normalize_study_input(study_input(min_spacing_mm=10))  # 6 mm apart
    assert (caught.value.status, caught.value.message) == (400, spacing_message(10))


# --- Result checks ----------------------------------------------------------------------------------------------------

def test_a_radius_result_keeps_the_requests_spacing():
    request = normalize_request({'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR']})
    result = radius_result(request)  # 6 mm apart
    validate_worker_result(result, request)
    spaced = normalize_request({**request, 'min_spacing_mm': 8})
    with pytest.raises(RadiusResultError, match='^电极间距不足$'):
        validate_worker_result(radius_result(spaced), spaced)
    wide = radius_result(spaced)
    wide['layout']['xyzMm'] = [list(p) for p in SPACING_GRID]  # 12 mm apart
    validate_worker_result(wide, spaced)
    validate_worker_result({**wide, 'request': request}, request)


def test_an_evaluation_keeps_the_requests_spacing():
    request = normalize_design_request({'action': 'evaluate', 'design': {**DESIGN, 'xyz_mm': GRID_12}, 'radius_mm': 6,
                                        'seed': 42, 'min_spacing_mm': 10})
    plain = {k: v for k, v in request.items() if k != 'min_spacing_mm'}
    validate_design_result(baseline_result(request, evaluated_xyz_mm=GRID_12), request)
    # Two points moved 1.5 mm towards each other are 9 mm apart: enough at 4 mm, not at 10 mm.
    moved = copy.deepcopy(GRID_12)
    moved[0][0] += 1.5
    moved[1][0] -= 1.5
    validate_design_result(baseline_result(plain, evaluated_xyz_mm=moved, projection_max_mm=1.5), plain)
    with pytest.raises(DesignResultError, match='^实际评价坐标点距不足$'):
        validate_design_result(baseline_result(request, evaluated_xyz_mm=moved, projection_max_mm=1.5), request)
    # Completed offset trials keep the spacing; a geometry failure carries no scores.
    perturb = {**request, 'action': 'perturb'}
    trial = {'xyz_mm': GRID_12, 'requested_xyz_mm': GRID_12, 'minimum_chord_distance_mm': 12}
    trials = [perturbation(i, **trial) for i in range(4)]
    validate_design_result(baseline_result(perturb, evaluated_xyz_mm=GRID_12, trials=trials), perturb)
    # Trial 2 moved two points 1.5 mm each, 9 mm apart (the offset is towards its requested points).
    close = {'xyz_mm': moved, 'requested_xyz_mm': moved, 'minimum_chord_distance_mm': 9, 'actual_max_mm': 1.5,
             'actual_mean_mm': 3 / 64, 'unchanged_fraction': 62 / 64}
    trials[2] = perturbation(2, **close)
    plain_perturb = {**plain, 'action': 'perturb'}
    validate_design_result(baseline_result(plain_perturb, evaluated_xyz_mm=GRID_12, trials=trials), plain_perturb)
    with pytest.raises(DesignResultError, match='^偏移评分或点距无效$'):
        validate_design_result(baseline_result(perturb, evaluated_xyz_mm=GRID_12, trials=trials), perturb)
    trials[2] = perturbation(2, **close, status='geometry_rejected', field_relative=None,
                             fixed_estimator_field_relative=None)
    validate_design_result(baseline_result(perturb, evaluated_xyz_mm=GRID_12, trials=trials), perturb)


def test_an_edit_keeps_its_parents_spacing():
    assert parent_spacing_mm({'dataset_id': 'cache', 'request': {'min_spacing_mm': 10}}) == 10
    for parent in ({'dataset_id': 'cache', 'request': {'region_count': 2}}, {'dataset_id': 'area'}, None, {}):
        assert parent_spacing_mm(parent) == 4
    request = editor_request('cache-x', 'a' * 64)
    result = evaluate_result(request)  # 6 mm apart
    validate_editor_result(result, request)
    validate_editor_result(result, request, 6)
    with pytest.raises(EditorResultError, match='^Invalid edited geometry$'):
        validate_editor_result(result, request, 8)
    jobs = object.__new__(EditorJobs)  # check_result reads only the context's parent
    jobs.check_result(result, request, {'parent': {'dataset_id': 'cache', 'request': {}}})
    jobs.check_result(result, request, None)
    with pytest.raises(EditorResultError, match='^Invalid edited geometry$'):
        jobs.check_result(result, request, {'parent': {'dataset_id': 'cache', 'request': {'min_spacing_mm': 10}}})


# --- Capacity -------------------------------------------------------------------------------------------------------

def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synthetic_table(root: Path, values: dict, radii=(30, 35)) -> dict:
    """A table whose every site of ``values`` has (lower, upper) at every radius and spacing, naming ``root``'s
    pointer digests."""
    bank = {'pointer_sha256': sha_file(root / capacity.BANK_POINTER), 'candidates_sha256': 'c' * 64,
            'admission_pointer_sha256': sha_file(root / capacity.ADMISSION_POINTER), 'admissibility_sha256': 'd' * 64}
    return {'schema': capacity.SCHEMA, 'bank': bank, 'radii_mm': list(radii), 'spacings_mm': [6, 8, 10, 12],
            'sites': {site: {str(s): {'lower': [low] * len(radii), 'upper': [up] * len(radii)} for s in (6, 8, 10, 12)}
                      for site, (low, up) in values.items()}}


def write_table(root: Path, table: dict) -> None:
    path = root / capacity.TABLE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(table), encoding='utf-8')


def preset(*codes: str, **extra) -> dict:
    return submitted_request({'region_count': len(codes), 'radius_mm': 35, 'mode': 'preset', 'mask_codes': list(codes),
                              'min_spacing_mm': 10, **extra})


def test_assess_gives_each_verdict_and_message(tmp_path):
    forward_inputs(tmp_path)
    table = synthetic_table(tmp_path, {'PL': (20, 30), 'PR': (40, None), 'AL': (33, 40), 'AR': (10, 20),
                                       'FL': (3, 3), 'whole_surface': (12, 20), 'low_hair': (30, None)})
    answer = capacity.assess(preset('PL', 'PR'), table)
    assert answer == {
        'spacing_mm': 10, 'radius_mm': 35, 'available': True, 'verdict': 'refused',
        'message': '最小间距10 mm、半径35 mm时，PL区最多容纳30个电极（容量上界），本次需要32个。请增大半径、减少电极总数或减小间距。',
        'regions': [{'site': 'PL', 'required': 32, 'lower': 20, 'upper': 30},
                    {'site': 'PR', 'required': 32, 'lower': 40, 'upper': None}],
        'total': {'required': 64, 'lower': 60, 'upper': None}}
    assert capacity.assess(preset('PR', 'AL'), table)['verdict'] == 'regions_fit'
    assert capacity.assess(preset('PL', 'PR', electrode_count=48), table)['verdict'] == 'uncertain'
    assert capacity.assess(preset('PL', 'PR', electrode_count=32), table)['verdict'] == 'regions_fit'
    # Balanced counts of 3 regions: 6, 5, 5 of 16; the first region over its bound names the message.
    three = capacity.assess(preset('AR', 'PL', 'PR', electrode_count=48), table)
    assert [r['required'] for r in three['regions']] == [16, 16, 16] and three['verdict'] == 'uncertain'
    uneven = capacity.assess(preset('PR', 'AL', 'AR', electrode_count=64), table)
    assert [r['required'] for r in uneven['regions']] == [22, 21, 21]
    assert uneven['message'] == capacity.region_message(10, 35, 'AR', 20, 21)
    free = capacity.assess(submitted_request({'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface',
                                              'min_spacing_mm': 12}), table)
    assert (free['verdict'], free['message']) == (
        'refused', '最小间距12 mm、半径30 mm时，每个区域最多容纳20个电极（容量上界），本次需要32个。请增大半径、减少电极总数或减小间距。')
    assert [r['site'] for r in free['regions']] == ['whole_surface', 'whole_surface']
    # Adaptive: a region below 4, the sum of the bounds below K, regions_fit, uncertain.
    adaptive = {'allocation_mode': 'adaptive', 'electrode_count': 48}
    short = capacity.assess(preset('PR', 'FL', **adaptive), table)
    assert (short['verdict'], short['message']) == ('refused', capacity.region_message(10, 35, 'FL', 3, 4))
    assert [r['required'] for r in short['regions']] == [None, None]
    assert capacity.assess(preset('PL', 'AR', **adaptive), table)['verdict'] == 'uncertain'  # 30 <= 48 <= 50
    narrow = capacity.assess(preset('AL', 'AR', allocation_mode='adaptive', electrode_count=64), table)
    assert (narrow['verdict'], narrow['message'], narrow['total']) == (
        'refused', capacity.total_message(10, 35, 60, 64), {'required': 64, 'lower': 43, 'upper': 60})
    assert capacity.total_message(10, 35, 60, 64) == \
        '最小间距10 mm、半径35 mm时，各区合计最多容纳60个电极（容量上界），本次需要64个。请增大半径、减少电极总数或减小间距。'
    assert capacity.assess(preset('PR', 'AL', **adaptive), table)['verdict'] == 'regions_fit'
    # Nothing is judged at 4 mm, without a table, or for a radius or site the table lacks.
    plain = submitted_request({'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR']})
    unavailable = {'spacing_mm': 4, 'radius_mm': 35, 'available': False, 'verdict': None, 'message': None,
                   'regions': [], 'total': None}
    assert capacity.assess(plain, table) == unavailable
    assert capacity.assess(preset('PL', 'PR'), None) == {**unavailable, 'spacing_mm': 10}
    assert capacity.assess(preset('PL', 'PR', radius_mm=40), table)['available'] is False
    assert capacity.assess(preset('PL', 'OR'), table)['available'] is False


def test_check_refuses_with_a_400_and_never_at_4_mm(tmp_path):
    forward_inputs(tmp_path)
    table = synthetic_table(tmp_path, {code: (0, 1) for code in ('PL', 'PR', 'whole_surface')})
    with pytest.raises(capacity.CapacityRefusal) as caught:
        capacity.check(preset('PL', 'PR'), table)
    assert caught.value.status == 400 and caught.value.message == str(caught.value)
    assert caught.value.message == capacity.region_message(10, 35, 'PL', 1, 32)
    for request in ({'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR']},
                    {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface', 'min_spacing_mm': 4},
                    {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface', 'min_spacing_mm': None}):
        capacity.check(submitted_request(request), table)
    capacity.check(preset('PL', 'PR'), None)


def test_the_table_is_read_only_while_it_names_the_roots_pointers(tmp_path):
    forward_inputs(tmp_path)
    reader = capacity.CapacityTable(str(tmp_path))
    assert capacity.read_table(str(tmp_path)) is None
    assert reader.assess(preset('PL', 'PR'))['available'] is False
    table = synthetic_table(tmp_path, {'PL': (0, 1), 'PR': (0, 1)})
    write_table(tmp_path, table)
    assert capacity.read_table(str(tmp_path)) == table
    assert reader.assess(preset('PL', 'PR'))['verdict'] == 'refused'
    with pytest.raises(capacity.CapacityRefusal):
        reader.check(preset('PL', 'PR'))
    reader.check(submitted_request({'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR']}))
    for change in (lambda t: t['bank'].update(pointer_sha256='0' * 64),
                   lambda t: t['bank'].update(admission_pointer_sha256='0' * 64),
                   lambda t: t.update(schema='eeglayoutlab-radius-capacity/2'),
                   lambda t: t['sites']['PL']['10']['lower'].pop(),
                   lambda t: t['sites']['PL']['10']['upper'].__setitem__(0, -1),
                   lambda t: t['sites']['PL']['10']['lower'].__setitem__(0, True),
                   lambda t: t['sites']['PL'].pop('12')):
        changed = copy.deepcopy(table)
        change(changed)
        write_table(tmp_path, changed)
        assert capacity.read_table(str(tmp_path)) is None
        reader.check(preset('PL', 'PR'))
    (tmp_path / capacity.TABLE).write_text('{', encoding='utf-8')
    assert capacity.read_table(str(tmp_path)) is None
    write_table(tmp_path, table)
    (tmp_path / capacity.BANK_POINTER).write_text('{"changed": true}', encoding='utf-8')
    assert capacity.read_table(str(tmp_path)) is None


def every_request(spacing=None):
    """Every radius request shape of the catalog: free modes and each preset combination order, balanced and
    adaptive, every electrode count."""
    from itertools import combinations

    from eeglayoutlab.schemas.radius_search import ELECTRODE_COUNTS, MASK_CODES
    extra = {} if spacing is None else {'min_spacing_mm': spacing}
    for radius in range(15, 81, 5):
        for regions in (1, 2, 3, 4, 6):
            shapes = [{'mode': mode} for mode in ('whole_surface', 'low_hair')]
            if regions <= 4:
                shapes += [{'mode': 'preset', 'mask_codes': list(codes)} for codes in combinations(MASK_CODES, regions)]
            for shape in shapes:
                for count in ELECTRODE_COUNTS:
                    for allocation in ({}, {'allocation_mode': 'adaptive'}):
                        if allocation and regions == 1:
                            continue
                        raw = {'region_count': regions, 'radius_mm': radius, **shape, **allocation, **extra,
                               **({} if count == 64 else {'electrode_count': count})}
                        try:
                            yield submitted_request(raw)
                        except ValueError:
                            continue


def test_the_stored_table_refuses_no_4_mm_request_and_pins_its_refusals():
    table = json.loads(REAL_TABLE.read_text(encoding='utf-8'))
    count = 0
    for request in every_request():
        capacity.check(request, table)
        count += 1
    assert count > 5000
    refusal = capacity.assess(preset('AL', 'AR', radius_mm=30), table)
    assert (refusal['verdict'], refusal['message']) == ('refused', capacity.region_message(10, 30, 'AL', 20, 32))
    assert refusal['regions'] == [{'site': 'AL', 'required': 32, 'lower': 14, 'upper': 20},
                                  {'site': 'AR', 'required': 32, 'lower': 12, 'upper': 21}]
    assert capacity.assess(preset('AL', 'AR', electrode_count=16), table)['verdict'] == 'regions_fit'
    assert capacity.assess(preset('AL', 'AR', electrode_count=48), table)['verdict'] == 'uncertain'
    free = submitted_request({'region_count': 1, 'radius_mm': 80, 'mode': 'whole_surface', 'min_spacing_mm': 12})
    assert capacity.assess(free, table)['regions'] == [{'site': 'whole_surface', 'required': 64, 'lower': 64,
                                                        'upper': None}]
    assert capacity.assess(free, table)['verdict'] == 'regions_fit'
    verdicts = {capacity.assess(request, table)['verdict'] for request in every_request(10)}
    assert verdicts == set(capacity.VERDICTS)


def test_no_verdict_of_the_stored_table_promises_a_layout():
    """Slice 9 review: the table's bounds are per site, so a verdict that each region holds its share is no promise
    that the search builds the layout. FL + FR at 60 mm and PL + PL at 80 mm, both at 10 mm with 64 electrodes, need
    32 per region within each region's lower bound, and the search constructs no layout for either
    (``tests/regression/test_k64_baseline.py`` runs them on a scratch root): the answer is ``regions_fit``, not a
    verdict named as a guarantee."""
    assert capacity.VERDICTS == ('regions_fit', 'uncertain', 'refused')
    table = json.loads(REAL_TABLE.read_text(encoding='utf-8'))
    answer = capacity.assess(submitted_request({'region_count': 2, 'radius_mm': 60, 'mode': 'preset',
                                                'mask_codes': ['FL', 'FR'], 'min_spacing_mm': 10}), table)
    assert (answer['verdict'], answer['message']) == ('regions_fit', None)
    assert answer['regions'] == [{'site': 'FL', 'required': 32, 'lower': 32, 'upper': 55},
                                 {'site': 'FR', 'required': 32, 'lower': 32, 'upper': 55}]
    repeated = capacity.assess(submitted_request({'region_count': 2, 'radius_mm': 80, 'mode': 'preset',
                                                  'mask_codes': ['PL', 'PL'], 'min_spacing_mm': 10}), table)
    assert repeated['verdict'] == 'regions_fit'
    assert [(r['required'], r['lower']) for r in repeated['regions']] == [(32, 41), (32, 41)]


# --- The library ------------------------------------------------------------------------------------------------------

def test_the_library_lists_spacing_records(tmp_path):
    root = tmp_path / 'root'
    built = library_root(root, runtime_config(str(root.parent)).python)
    ids = spacing_layouts(root, built['provenance'], runtime_config(str(root)).python)
    rows = {row['id']: row for row in Library(str(root), runtime_config(str(root))).list()['records']}
    search, evaluation = rows[ids['search']], rows[ids['evaluation']]
    assert (search['spacing_mm'], evaluation['spacing_mm']) == (10, 10)
    assert search['label'].endswith(' · 最小间距10 mm') and search['request']['min_spacing_mm'] == 10
    assert evaluation['dataset_id'] == 'design_evaluation'
    assert all(row['spacing_mm'] == 4 or row.get('dataset_id') not in ('cache', 'design_evaluation')
               for id, row in rows.items() if id not in ids.values())
    assert (spacing_label(10), spacing_label(4), spacing_label(None)) == ('最小间距10 mm', '', '')


# --- HTTP -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def site(tmp_path):
    root = tmp_path / 'root'
    compute_root(root)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    return root, workspace


def spaced(name: str, spacing: int = 10) -> dict:
    return {**REQUESTS[name], 'min_spacing_mm': spacing}


def test_the_capacity_endpoint_answers_and_a_refused_search_queues_nothing(site):
    root, workspace = site
    table = synthetic_table(root, {'PL': (20, 30), 'PR': (40, None), 'whole_surface': (0, 1)}, radii=(15, 35))
    write_table(root, table)
    with serving(root, workspace) as (app, client):
        answer = post(client, CAPACITY, spaced('done'))
        assert answer.status_code == 200
        assert json_body(answer) == capacity.assess(submitted_request(spaced('done')), table)
        assert json_body(answer)['verdict'] == 'refused'
        assert json_body(post(client, CAPACITY, REQUESTS['done'])) == capacity.unavailable(REQUESTS['done'])
        decimal = spaced('done', 3.85)
        assert json_body(post(client, CAPACITY, decimal)) == capacity.unavailable(decimal)
        for body, message in ((spaced('done', 3.851), SPACING_VALUE), ({**REQUESTS['done'], 'AR': 1}, None)):
            refused = post(client, CAPACITY, body)
            assert refused.status_code == 400
            assert message is None or json_body(refused)['error'] == message
        assert post(client, CAPACITY, '{').status_code == 400
        # A submission the table refuses: 400 with its message, nothing queued or written; a lookup is a miss.
        submitted = post(client, JOBS, spaced('done'))
        assert submitted.status_code == 400
        assert json_body(submitted)['error'] == json_body(answer)['message']
        assert json_body(post(client, LOOKUP, spaced('done'))) == {'hit': False}
        status = json_body(client.get('/api/community/status'))
        assert (status['queued_tasks'], status['running_tasks']) == (0, 0)
        assert not (root / RADIUS_JOBS / key_of(root, spaced('done'))).exists()
        # 4 mm is never judged: the same regions run, and the null and 4 spellings are that request.
        for body in (REQUESTS['none'], {**REQUESTS['none'], 'min_spacing_mm': 4}):
            job = json_body(post(client, JOBS, body))['job']
            assert poll(client, job['id'])['status'] == 'no_layout'
        assert key_of(root, {**REQUESTS['none'], 'min_spacing_mm': None}) == key_of(root, REQUESTS['none'])
        # A table that does not refuse: the 10 mm search runs, and its 6 mm layout fails the result check.
        write_table(root, synthetic_table(root, {'PL': (40, None), 'PR': (40, None)}, radii=(35,)))
        assert json_body(post(client, CAPACITY, spaced('done')))['verdict'] == 'regions_fit'
        job = poll(client, json_body(post(client, JOBS, spaced('done')))['job']['id'])
        assert (job['status'], job['message']) == ('failed', '计算结果校验失败：电极间距不足')


def test_the_capacity_endpoint_needs_the_radius_search(site):
    root, workspace = site
    with serving(root, workspace, lifespan=False) as (app, client):
        response = post(client, CAPACITY, spaced('done'))
        assert response.status_code == 404


# --- The command line -------------------------------------------------------------------------------------------------

def test_the_command_line_takes_min_spacing_and_refuses_before_the_worker(tmp_path):
    options = {'regions': '2', 'radius': '35', 'mode': 'preset', 'masks': 'PR,PL', 'min-spacing': '10'}
    assert cli_run.search_request_from_options(options)['min_spacing_mm'] == 10
    assert submitted_request(cli_run.search_request_from_options({**options, 'min-spacing': '3.85'}))['min_spacing_mm'] == 3.85
    plain = {key: value for key, value in options.items() if key != 'min-spacing'}
    assert submitted_request(cli_run.search_request_from_options({**options, 'min-spacing': '4'})) == \
        submitted_request(cli_run.search_request_from_options(plain))
    design = tmp_path / 'design.json'
    design.write_text(json.dumps({**DESIGN, 'xyz_mm': GRID_12}), encoding='utf-8')
    evaluation = cli_run.request_from_options({'design': str(design), 'min-spacing': '12'})
    assert evaluation['min_spacing_mm'] == 12
    assert normalize_design_request(evaluation)['min_spacing_mm'] == 12
    assert normalize_design_request(cli_run.request_from_options({'design': str(design), 'min-spacing': '4.5'}))['min_spacing_mm'] == 4.5
    assert 'min_spacing_mm' not in normalize_design_request(cli_run.request_from_options(
        {'design': str(design), 'min-spacing': '4'}))
    for command in (['search', '--regions', '2', '--radius', '35', '--mode', 'whole_surface', '--min-spacing', '8'],
                    ['evaluate', str(design), '--min-spacing', '8']):
        assert parse_science_args(command)[2]['min-spacing'] == '8'
    # search_one: the root's table refuses before the runtime identity is read or the worker starts.
    root = tmp_path / 'root'
    forward_inputs(root)
    write_table(root, synthetic_table(root, {'PL': (0, 1), 'PR': (0, 1)}))
    env = cli_run.CliEnvironment(str(root), sys.executable, InputIntegrity(str(root)))
    with mock.patch.object(cli_run, 'runtime_identity', side_effect=AssertionError('the worker started')):
        with pytest.raises(capacity.CapacityRefusal) as caught:
            cli_run.search_one(env, cli_run.search_request_from_options(options))
    assert caught.value.message == capacity.region_message(10, 35, 'PL', 1, 32)
    with pytest.raises(ValueError) as caught:
        cli_run.search_one(env, cli_run.search_request_from_options({**options, 'min-spacing': '3.851'}))
    assert str(caught.value) == SPACING_VALUE
