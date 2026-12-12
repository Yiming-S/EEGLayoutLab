"""A layout fitted to a head, sized for hardware and ranked by coverage, in three parts.

``eeglayoutlab.core.geometry`` (``personalization``, ``sizing``, ``ranking``) computes on the parsed Ernie-MNI
mapping; ``eeglayoutlab.adapters.formats`` (``personalized_montage``, ``hardware_cad``) writes the results;
``eeglayoutlab.workflows.head_fit`` gives the functions that took a root the mapping of that root. The three modules
of ``core`` that gave these names before (``head_personalization``, ``hardware_sizing``, ``geometry_ranking``) left
in phase 4 (plan, slice 7, decision 6): every name they gave is defined in one of the three parts.

The interface comparisons (``test_personalization_and_sizing_parity.py``, ``test_geometry_ranking.py``) take each
name from the part that defines it; this file checks the parts and that the mapping given is the mapping used.
"""
from __future__ import annotations

import copy
import inspect
from pathlib import Path

import pytest

from eeglayoutlab.adapters import model_data
from eeglayoutlab.adapters.formats import hardware_cad, personalized_montage
from eeglayoutlab.core.geometry import personalization, ranking, sizing
from eeglayoutlab.workflows import head_fit

from .test_package_layers import defined_in

ROOT = Path(__file__).resolve().parents[2]
NOWHERE = str(ROOT / 'no-such-root')
MAPPING = model_data.load_mapping(str(ROOT))
XYZ = [list(point) for point in MAPPING['golden']['standard64']['xyz_mm']]
EIGHT = [XYZ[index] for index in range(0, 64, 8)]

ON_A_ROOT = {  # the functions that took a root: the part where each lives now, on the mapping
    'ernie_head_measurements': personalization, 'ernie_cranial_frame': personalization,
    'ernie_fit_reference': personalization,
    'photo_nasion_inion_per_fit_length': personalization,
    'subject_head_presets': personalization,
    'calibrate_from_photo_landmarks': personalization,
    'morph_layout_to_subject': personalization,
    'analyze_hardware_sizing': sizing, 'electrode_local_frame': sizing,
    'export_hardware_openscad': hardware_cad,
    'reference_targets': ranking, 'rank_layouts': ranking,
}
# Every other public name the three old modules gave, by the part that defines it.
WITHOUT_A_ROOT = (
    (personalization, ('PERSONALIZED_MONTAGE_SCHEMA', 'STANDARD64_EQUATOR', 'PHOTO_FRONT_CROWN_BELOW_TRAGI',
                       'PHOTO_SIDE_CROWN_BELOW_TRAGUS', 'equator_measurements', 'ellipse_circumference_mm',
                       'dimensions_from_circumference_and_ci', 'classify_cephalic_index', 'cephalic_class_label')),
    (personalized_montage, ('export_personalized_montage_csv', 'export_personalized_montage_json')),
    (sizing, ('HARDWARE_SIZING_SCHEMA', 'DEFAULT_HARDWARE_PARAMETERS', 'HARDWARE_PARAMETER_SOURCE_LABEL',
              'HARDWARE_PARAMETER_FIELDS', 'HARDWARE_PARAMETER_GROUPS', 'HARDWARE_GEOMETRY_PARAMETER_IDS',
              'HARDWARE_TIER_FACTOR_MESSAGE', 'coerce_hardware_parameters', 'hardware_parameter_value',
              'with_hardware_parameter', 'is_example_hardware_parameter', 'hardware_parameter_source',
              'hardware_parameter_sources', 'changed_hardware_parameter_keys', 'validate_hardware_parameters',
              'format_percentile_tag', 'format_circumference_cm', 'format_mount_limit_mm', 'hardware_archetypes',
              'size_outline_scale', 'classify_pod_mount', 'pod_mount_label', 'hardware_parameter_record')),
    (hardware_cad, ('export_hardware_cad_csv', 'export_hardware_cad_json', 'hardware_cad_filename')),
    (ranking, ('coverage_distance_mm', 'coordinate_key')),
)

MODULE = head_fit
SPECIAL = frozenset()
INNER = {name: getattr(home, name) for name, home in ON_A_ROOT.items()}  # before any test replaces one


def test_a_function_that_took_a_root_takes_the_mapping_and_the_use_case_takes_the_root():
    assert sorted(ON_A_ROOT) == sorted(head_fit.__all__)
    for name, home in ON_A_ROOT.items():
        inner = inspect.signature(getattr(home, name)).parameters
        outer = inspect.signature(getattr(head_fit, name)).parameters
        assert 'mapping' in inner and 'root' not in inner, name
        assert 'root' in outer and 'mapping' not in outer, name
        assert [key for key in outer if key != 'root'] == [key for key in inner if key != 'mapping'], name
        assert [(p.kind, p.default) for key, p in outer.items() if key != 'root'] == [
            (p.kind, p.default) for key, p in inner.items() if key != 'mapping'], name
        # The name the old module gave is the use case: the module's own function, not the part's passed on.
        assert defined_in(head_fit, name) and defined_in(home, name), name
        assert getattr(head_fit, name) is not getattr(home, name), name
    # Every other public name of an old module is a name of the part named here: listed by it and defined in it.
    for home, names in WITHOUT_A_ROOT:
        for name in names:
            assert name in home.__all__ and defined_in(home, name), (home.__name__, name)
    # All of them: the three old modules listed 18, 29 and 4 names.
    assert len(ON_A_ROOT) + sum(len(names) for _, names in WITHOUT_A_ROOT) == 18 + 29 + 4
    assert 'export_personalized_montage_csv' in personalized_montage.__all__ and 'export_hardware_cad_csv' in hardware_cad.__all__
    assert not hasattr(personalization, 'export_personalized_montage_csv') and not hasattr(sizing, 'export_hardware_cad_csv')
    assert 'export_personalized_montage_csv' not in personalization.__all__ and 'export_hardware_cad_csv' not in sizing.__all__


def test_the_measurements_are_those_of_the_mapping_given():
    frame = personalization.ernie_cranial_frame(MAPPING)
    assert frame == head_fit.ernie_cranial_frame(str(ROOT))
    assert personalization.ernie_head_measurements(MAPPING) == head_fit.ernie_head_measurements(str(ROOT))
    assert frame['breadth_mm'] == pytest.approx(156.6, abs=0.5) and frame['length_mm'] > frame['breadth_mm']
    # Another head: landmarks two per cent further out give a frame two per cent larger.
    larger = copy.deepcopy(MAPPING)
    larger['landmarks']['native_mm'] = {name: [1.02 * value for value in point]
                                        for name, point in MAPPING['landmarks']['native_mm'].items()}
    scaled = personalization.ernie_cranial_frame(larger)
    assert scaled['breadth_mm'] == pytest.approx(1.02 * frame['breadth_mm'], rel=1e-12)
    assert scaled['length_mm'] == pytest.approx(1.02 * frame['length_mm'], rel=1e-12)
    assert personalization.ernie_fit_reference(larger) == personalization.ernie_fit_reference(MAPPING)  # the layout's
    # Nothing is kept between calls: equal values, other objects, and the caller's changes stay the caller's.
    first, second = personalization._ernie_bundle(MAPPING), personalization._ernie_bundle(MAPPING)
    assert first == second and first is not second and not hasattr(personalization, '_FRAME_MEMO')
    frame['origin'][0] += 1.0
    assert personalization.ernie_cranial_frame(MAPPING)['origin'][0] == frame['origin'][0] - 1.0
    with pytest.raises(KeyError):
        personalization.ernie_cranial_frame({'golden': MAPPING['golden']})
    with pytest.raises(ValueError, match='Ernie标准64坐标缺少赤道电极'):
        personalization.ernie_cranial_frame({**MAPPING, 'golden': {'standard64': {'names': ['Cz'], 'xyz_mm': [XYZ[0]]}}})


def test_the_ranking_takes_targets_or_the_mapping():
    targets = ranking.reference_targets(MAPPING)
    assert targets == XYZ and targets[0] is not MAPPING['golden']['standard64']['xyz_mm'][0]
    pool = [{'id': 'a', 'xyz_mm': EIGHT, 'field_relative': 0.5}, {'id': 'b', 'xyz_mm': XYZ[:8], 'field_relative': 0.6}]
    by_mapping = ranking.rank_layouts(pool, mapping=MAPPING)
    assert by_mapping == ranking.rank_layouts(pool, targets) == head_fit.rank_layouts(pool, root=str(ROOT))
    assert [row['id'] for row in by_mapping['rows']] == ['b', 'a']
    with pytest.raises(TypeError, match="'targets' or 'mapping'"):
        ranking.rank_layouts(pool)
    fewer = {'golden': {'standard64': {'xyz_mm': XYZ[:4]}}}
    assert ranking.rank_layouts(pool, mapping=fewer) == ranking.rank_layouts(pool, XYZ[:4]) != by_mapping
    assert head_fit.rank_layouts(pool, targets, root=NOWHERE) == by_mapping  # targets given: no mapping, no root


def test_what_was_given_is_checked_before_a_root_that_is_not_there():
    preset = head_fit.subject_head_presets(str(ROOT))[0]
    for call, message in (
        (lambda: head_fit.morph_layout_to_subject([], [], preset, root=NOWHERE), '请先选择或导入至少一套电极布局'),
        (lambda: head_fit.calibrate_from_photo_landmarks('x', {}, 582.0, root=NOWHERE), '请提供正视图与侧视图标志点字典'),
        (lambda: head_fit.analyze_hardware_sizing(XYZ[:1], [0], root=NOWHERE), '至少需要2个电极坐标'),
        (lambda: head_fit.analyze_hardware_sizing(EIGHT, [0] * 8, parameters={'three_size_tier_factor': 'x'}, root=NOWHERE),
         '刚性壳体直装的法向行程上限须为有限数值'),
        (lambda: head_fit.rank_layouts([], [], root=NOWHERE), 'coverage distance needs at least one target'),
    ):
        with pytest.raises(ValueError, match=message) as raised:
            call()
        assert 'repository root' not in str(raised.value)
    for call in (lambda: head_fit.morph_layout_to_subject(EIGHT, [0] * 8, preset, root=NOWHERE),
                 lambda: head_fit.analyze_hardware_sizing(EIGHT, [0] * 8, root=NOWHERE),
                 lambda: head_fit.ernie_cranial_frame(NOWHERE), lambda: head_fit.subject_head_presets(NOWHERE),
                 lambda: head_fit.reference_targets(NOWHERE), lambda: head_fit.rank_layouts([], root=NOWHERE)):
        with pytest.raises(ValueError, match='repository root does not exist'):
            call()


def test_the_report_is_computed_in_core_and_written_by_the_format():
    # The parameter ids are known under both spellings: the table is filled when the module is loaded.
    for field in sizing.HARDWARE_PARAMETER_FIELDS:
        assert sizing._TS_TO_SNAKE_ID[field['ts_id']] == field['id'] and sizing._TS_TO_SNAKE_ID[field['id']] == field['id']
    defaults = sizing.coerce_hardware_parameters(None)
    assert sizing.validate_hardware_parameters(defaults) == []
    first = sizing.HARDWARE_PARAMETER_FIELDS[0]
    assert sizing.hardware_parameter_value(defaults, first['ts_id']) == sizing.hardware_parameter_value(defaults, first['id'])
    report = sizing.analyze_hardware_sizing(EIGHT, [0, 1] * 4, mapping=MAPPING)
    assert report == head_fit.analyze_hardware_sizing(EIGHT, [0, 1] * 4, root=str(ROOT)) and len(report['electrodes']) == 8
    local = sizing.electrode_local_frame(report['electrodes'][0], report, mapping=MAPPING)
    assert set(local) >= {'tangent', 'binormal', 'normal'}
    scad = hardware_cad.export_hardware_openscad(report, mapping=MAPPING)
    assert scad == head_fit.export_hardware_openscad(report, root=str(ROOT)) and 'module' in scad
    assert hardware_cad.export_hardware_cad_csv(report).count('\n') >= 8 and hardware_cad.export_hardware_cad_json(report).startswith('{')
    morphed = personalization.morph_layout_to_subject(EIGHT, [0, 1] * 4, personalization.subject_head_presets(MAPPING)[0], mapping=MAPPING)
    assert personalized_montage.export_personalized_montage_csv(morphed).count('\n') >= 8
    # On another head the report differs: the mapping is what the sizes are computed on.
    larger = copy.deepcopy(MAPPING)
    larger['landmarks']['native_mm'] = {name: [1.02 * value for value in point]
                                        for name, point in MAPPING['landmarks']['native_mm'].items()}
    assert sizing.analyze_hardware_sizing(EIGHT, [0, 1] * 4, mapping=larger) != report


def test_each_use_case_hands_on_what_it_was_given_and_the_mapping_of_its_root(monkeypatch):
    """Every argument reaches the function of the same name unchanged, with the mapping of the root that was named,
    and what that function returns is returned."""
    for name, home in ON_A_ROOT.items():
        if name in SPECIAL:
            continue
        outer = inspect.signature(getattr(MODULE, name)).parameters
        given = {key: object() for key in outer if key != 'root'}
        asked, seen, result, lazy = [], [], object(), object()
        monkeypatch.setattr(MODULE, 'mapping_of', lambda root=None: asked.append(root) or lazy)
        monkeypatch.setattr(home, name, lambda *args, **kwargs: seen.append((args, kwargs)) or result)
        positional = [given[key] for key, p in outer.items() if key != 'root' and p.kind is p.POSITIONAL_OR_KEYWORD]
        keywords = {key: given[key] for key, p in outer.items() if key != 'root' and p.kind is p.KEYWORD_ONLY}
        root_first = list(outer)[0] == 'root'
        got = getattr(MODULE, name)('R') if root_first and len(outer) == 1 else getattr(MODULE, name)(*positional, **keywords, root='R')
        assert got is result and asked == ['R'], name
        (args, kwargs), = seen
        bound = dict(zip([key for key in inspect.signature(INNER[name]).parameters], args)) | kwargs
        assert bound.pop('mapping') is lazy, name
        assert bound == given, name
        monkeypatch.undo()
