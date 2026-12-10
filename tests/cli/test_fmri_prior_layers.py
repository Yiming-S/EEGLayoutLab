"""The three parts of the fMRI and scenario prior: reading and writing, computing, and the use cases on a root.

``eeglayoutlab.adapters.formats`` parses and writes (NIfTI, peak tables, the ``eeg-data-prior/1`` file) and projects
nothing; ``eeglayoutlab.core.models.cortical_prior`` computes from parsed values and reads no file;
``eeglayoutlab.workflows.fmri_prior`` loads the model data of a root and puts the two together;
``eeglayoutlab.core.fmri_prior`` still gives every name it had. ``tests/cli/test_personalization_and_sizing_parity.py``
compares the whole with ``webapp/lib/fmri-prior.ts`` byte for byte; this file checks each part by its own definition
and that the parts stay apart, so a change of the projection is a change of the computation alone.
"""
from __future__ import annotations

import ast
import copy
import math
from pathlib import Path
import struct

import pytest

from eeglayoutlab.adapters.formats import data_prior_file, fmri_peaks, nifti
from eeglayoutlab.core import fmri_prior
from eeglayoutlab.core.models import cortical_prior
from eeglayoutlab.workflows import fmri_prior as workflow

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / 'src/eeglayoutlab'
NOWHERE = str(ROOT / 'no-such-root')


def _imports(path: Path, top_level_only: bool = True) -> set[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    found = set()
    for node in (tree.body if top_level_only else ast.walk(tree)):
        if isinstance(node, ast.ImportFrom):
            found.add('.' * node.level + (node.module or ''))
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def _reaches(path: Path, package: str) -> bool:
    """Whether the module at ``path`` imports ``eeglayoutlab.<package>``, anywhere in its text."""
    depth = len(path.relative_to(PACKAGE).parts)  # the dots that reach ``eeglayoutlab`` from this module
    for name in _imports(path, top_level_only=False):
        dots = len(name) - len(name.lstrip('.'))
        target = name.lstrip('.').split('.')
        if dots == depth and target[0] == package:
            return True
        if name.startswith('eeglayoutlab.' + package):
            return True
    return False


def test_each_part_imports_only_what_it_stands_on():
    core = _imports(PACKAGE / 'core/models/cortical_prior.py', top_level_only=False)
    assert core == {'__future__', 'math', 'typing', '...schemas', '..jsmath'}  # no file, no path, no format, no job
    formats = {name: _imports(PACKAGE / 'adapters/formats' / name, top_level_only=False)
               for name in ('nifti.py', 'fmri_peaks.py', 'data_prior_file.py')}
    assert formats['nifti.py'] == {'__future__', 'dataclasses', 'math', 'struct', 'typing', 'zlib', '...core.jsmath',
                                   '...jobs.identity', '.fmri_peaks'}
    assert formats['fmri_peaks.py'] == {'__future__', 'math', 're', 'typing', '...core.jsmath', '...jobs.identity',
                                        '...schemas'}
    assert formats['data_prior_file.py'] == {'__future__', 'typing', '...core.models.cortical_prior',
                                             '...jobs.identity', '...schemas'}
    use_cases = _imports(PACKAGE / 'workflows/fmri_prior.py', top_level_only=False)
    assert {'..adapters.formats.data_prior_file', '..adapters.formats.fmri_peaks', '..adapters.formats.nifti',
            '..core.models.cortical_prior', '..core.ernie_mni', '..jobs.runtime'} <= use_cases


def test_core_reaches_neither_formats_nor_use_cases_and_a_format_no_use_case():
    """The direction of the imports: use cases on formats and core, formats on core. The one module of ``core`` that
    looks up is the old home of the fMRI prior, which defines nothing and goes when its callers have moved."""
    old_homes = {'core/fmri_prior.py'}
    upward = {str(path.relative_to(PACKAGE)) for path in sorted((PACKAGE / 'core').rglob('*.py'))
              if _reaches(path, 'adapters') or _reaches(path, 'workflows')}
    assert upward == old_homes
    assert not [path for path in sorted((PACKAGE / 'adapters').rglob('*.py')) if _reaches(path, 'workflows')]
    # The reading itself: each form of import is seen, and a sibling of the same name is not taken for the package.
    assert _reaches(PACKAGE / 'core/fmri_prior.py', 'workflows') and _reaches(PACKAGE / 'core/fmri_prior.py', 'adapters')
    assert _reaches(PACKAGE / 'workflows/fmri_prior.py', 'adapters') and not _reaches(PACKAGE / 'workflows/fmri_prior.py', 'server')
    assert _reaches(PACKAGE / 'core/models/cortical_prior.py', 'schemas')  # three dots from ``core/models``


def test_the_old_home_gives_every_name_it_had():
    homes = {
        data_prior_file: ('DATA_PRIOR_SCHEMA', 'normalize_data_prior', 'data_prior_from_file',
                          'export_scenario_data_prior_json'),
        fmri_peaks: ('parse_fmri_peak_table',),
        nifti: ('NIFTI_DECOMPRESSED_MAX_BYTES', 'NIFTI_DECOMPRESSED_TOO_LARGE', 'NIFTI_GZIP_CORRUPTED',
                'decompress_gzip_if_needed', 'parse_nifti_header', 'build_synthetic_fmri_nifti'),
        cortical_prior: ('DATA_PRIOR_REGIONS', 'DATA_PRIOR_LENGTHS_MM', 'SCENARIO_PRIOR_PRESETS', 'scenario_preset_for',
                         'exact_scenario_preset'),
        workflow: ('load_roi_atlas', 'dictionary_roi_shares', 'scores_to_region_gains', 'ernie_cortical_to_mni',
                   'project_mni_peaks_to_data_prior', 'nifti_volume_to_data_prior'),
    }
    listed = [name for names in homes.values() for name in names]
    assert sorted(listed) == sorted(fmri_prior.__all__) and len(set(listed)) == 22
    for home, names in homes.items():
        for name in names:
            assert getattr(fmri_prior, name) is getattr(home, name), name
    source = (PACKAGE / 'core/fmri_prior.py').read_text(encoding='utf-8')
    assert 'def ' not in source  # the old home defines nothing


def _model():
    """A small mapping and atlas: native points mapped to MNI by a known affine, and five cortical sources."""
    affine = ((1.1, 0.0, 0.1, 2.0), (0.0, 0.9, -0.2, -3.0), (0.05, 0.1, 1.2, 4.0))
    native = {'Nz': [0.0, 90.0, -10.0], 'LPA': [-75.0, 0.0, -20.0], 'RPA': [75.0, 0.0, -20.0], 'Iz': [0.0, -100.0, -15.0]}
    cap = [[0.0, 0.0, 95.0], [30.0, 40.0, 70.0], [-45.0, -30.0, 60.0]]

    def to_mni(point):
        return [row[0] * point[0] + row[1] * point[1] + row[2] * point[2] + row[3] for row in affine]

    mapping = {'landmarks': {'native_mm': native, 'mni_mm': {name: to_mni(point) for name, point in native.items()}},
               'golden': {'surface_mapping': {'mni_cap_to_ernie_mm': cap, 'mni_cap_mm': [to_mni(point) for point in cap]}}}
    atlas = {'dictionary_roi_indices': [1, 1, 2, 4, 0, 0, 0, 7],
             'generation_sources': [{'roi_id': 'frontal', 'xyz_mm': [10.0, 60.0, 30.0]},
                                    {'roi_id': 'frontal', 'xyz_mm': [-10.0, 55.0, 35.0]},
                                    {'roi_id': 'occipital', 'xyz_mm': [5.0, -80.0, 10.0]},
                                    {'roi_id': None, 'xyz_mm': [0.0, 0.0, 0.0]},
                                    {'roi_id': 'temporal_right', 'xyz_mm': [60.0, -10.0, -5.0]}]}
    return mapping, atlas, affine, to_mni


def test_the_computation_takes_parsed_values_and_reads_no_file():
    mapping, atlas, affine, to_mni = _model()
    bundle = cortical_prior.calibration(mapping, atlas)
    assert bundle['shares'] == (2 / 8, 1 / 8, 0.0, 1 / 8, 0.0, 0.0, 4 / 8)  # index 0 and no region are "other"
    for got, want in zip(bundle['affine'], affine):
        assert got == pytest.approx(want, rel=0, abs=1e-9)
    assert [anchor['group_index'] for anchor in bundle['anchors']] == [0, 0, 3, 6, 5]
    for anchor, source in zip(bundle['anchors'], atlas['generation_sources']):
        assert anchor['native_mm'] == tuple(source['xyz_mm'])
        assert anchor['mni_mm'] == pytest.approx(to_mni(source['xyz_mm']), rel=0, abs=1e-8)
    assert cortical_prior.native_to_mni([10.0, 60.0, 30.0], bundle['affine']) == pytest.approx(to_mni([10.0, 60.0, 30.0]), abs=1e-8)
    # A function of its two arguments and nothing kept: the same again, and another mapping gives another affine.
    again = cortical_prior.calibration(mapping, atlas)
    assert again == bundle and again is not bundle
    moved = copy.deepcopy(mapping)
    moved['landmarks']['mni_mm']['Nz'][0] += 5.0
    assert cortical_prior.calibration(moved, atlas)['affine'] != bundle['affine']

    # Gains: every region keeps the floor, the largest score keeps the most, and the share-weighted mean is one.
    shares = bundle['shares']
    scores = [0.0, 1.0, 0.0, 4.0, 0.0, 0.0, 2.0]
    gains = cortical_prior.region_gains(scores, 0.2, shares)
    assert max(gains) == gains[3] and min(gains) == gains[0] == gains[2] and all(0.1 <= gain <= 10 for gain in gains)
    assert sum(gain * share for gain, share in zip(gains, shares)) == pytest.approx(1.0, abs=2e-3)  # 4 digits
    assert gains[0] / gains[3] == pytest.approx(0.2, abs=2e-3)  # the floor is the share of the largest gain kept
    default = cortical_prior.region_gains(scores, None, shares)
    assert default == cortical_prior.region_gains(scores, 0.22, shares) != gains
    assert default[0] / default[3] == pytest.approx(0.22, abs=2e-3)
    assert cortical_prior.region_gains([0.0] * 7, 0.2, shares) == [1.0] * 7
    assert cortical_prior.region_gains([float('nan'), -3, 'x', None, 0, 0, 0], None, shares) == [1.0] * 7
    with pytest.raises(ValueError, match='脑区激活得分数组长度须为7'):
        cortical_prior.region_gains(scores[:6], 0.2, shares)

    # Peaks: a peak on an anchor gives it the peak's statistic; the region's score is the mean over its anchors.
    target = bundle['anchors'][2]['mni_mm']
    peak = {'mni_mm': target, 'stat': 6.0, 'fwhm_mm': 12.0}
    scores, active = cortical_prior.project_peaks([peak], bundle['anchors'])
    sigma = 12.0 / 2.354820045
    expected = [0.0] * 7
    for anchor in bundle['anchors']:
        d2 = sum((a - b) ** 2 for a, b in zip(anchor['mni_mm'], target))
        expected[anchor['group_index']] += 6.0 * math.exp(-d2 / (2 * sigma * sigma)) / (2 if anchor['group_index'] == 0 else 1)
    assert scores == pytest.approx(expected, rel=1e-12, abs=1e-300) and scores[3] == 6.0 and active == 1
    # An anchor is active from the threshold on: a narrow peak of exactly that height on it, and one just under.
    assert cortical_prior.PEAK_ACTIVATION_THRESHOLD == 0.25
    assert cortical_prior.project_peaks([{'mni_mm': target, 'stat': 0.25, 'fwhm_mm': 1.0}], bundle['anchors'])[1] == 1
    assert cortical_prior.project_peaks([{'mni_mm': target, 'stat': 0.2499, 'fwhm_mm': 1.0}], bundle['anchors'])[1] == 0
    two = [{'mni_mm': target, 'stat': 0.125, 'fwhm_mm': 1.0}] * 2  # peaks add up at an anchor
    assert cortical_prior.project_peaks(two, bundle['anchors']) == ([0.0, 0.0, 0.0, 0.25, 0.0, 0.0, 0.0], 1)

    assert cortical_prior.noise_condition(None, None) == (0.25, 20)
    assert cortical_prior.noise_condition(0, 20) == (0, None) and cortical_prior.noise_condition(0.3, None) == (0.3, 20)


def test_a_volume_gives_each_anchor_the_largest_magnitude_around_its_voxel():
    """A 4 x 3 x 5 volume with three voxels set, on a grid that is neither centred nor isotropic."""
    dims = (4, 3, 5)
    values = {(3, 1, 4): -4.0, (0, 1, 3): 9.0, (0, 2, 0): 1.0}
    asked = []

    def read(index):
        asked.append(index)
        return values.get((index % 4, index // 4 % 3, index // 12), 0.0)

    mni_to_vox = [[0.5, 0.0, 0.0, 1.0], [0.0, 0.25, 0.0, 0.15], [0.0, 0.0, 0.5, 1.6], [0.0, 0.0, 0.0, 1.0]]
    anchors = [
        # (1, 1, 2) mm is voxel (1.5, 0.4, 2.6), rounded half up to (2, 0, 3): its 3 x 3 x 3 neighbourhood holds the
        # -4 at (3, 1, 4) and not the 9 at (0, 1, 3), two voxels away in x.
        {'group_index': 1, 'mni_mm': (1.0, 1.0, 2.0)},
        {'group_index': 1, 'mni_mm': (100.0, 100.0, 100.0)},  # outside the volume: nothing, and it counts in the mean
        {'group_index': 4, 'mni_mm': (-2.0, 7.4, -3.2)},      # voxel (0, 2, 0), at the corner: 1.0
    ]
    scores, active = cortical_prior.project_volume(dims, mni_to_vox, read, anchors, 1.5)
    assert scores == [0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0] and active == 1  # the magnitude 4 over two anchors
    assert all(0 <= index < 4 * 3 * 5 for index in asked)                 # no voxel outside the volume is asked for
    assert 3 + 4 * (1 + 3 * 4) in asked and 0 + 4 * (1 + 3 * 3) not in asked
    # From the threshold on: 1.0 counts at 1.0, the 4 still counts at 4.0, and above it nothing is left.
    assert cortical_prior.project_volume(dims, mni_to_vox, read, anchors, 1.0) == ([0.0, 2.0, 0.0, 0.0, 1.0, 0.0, 0.0], 2)
    assert cortical_prior.project_volume(dims, mni_to_vox, read, anchors, 4.0) == ([0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0], 1)
    with pytest.raises(ValueError, match='未检测到覆盖皮层源的激活体素'):
        cortical_prior.project_volume(dims, mni_to_vox, read, anchors, 4.5)
    # The grid's offset is used: without it the first anchor is voxel (1, 0, 1), away from every value.
    centred = [row[:3] + [0.0] for row in mni_to_vox[:3]] + [mni_to_vox[3]]
    with pytest.raises(ValueError, match='未检测到覆盖皮层源的激活体素'):
        cortical_prior.project_volume(dims, centred, read, anchors[:1], 1.5)


def test_the_rule_of_a_prior_takes_plain_values_and_the_format_reads_javascripts():
    from eeglayoutlab.jobs.identity import UNDEFINED
    prior = dict(cortical_prior.SCENARIO_PRIOR_PRESETS[0]['prior'])
    assert cortical_prior.checked_data_prior(prior) == prior
    assert cortical_prior.checked_data_prior({**prior, 'region_gain': tuple(prior['region_gain'])}) == prior
    for bad in (None, UNDEFINED, [], {'rho': 0}, {**prior, 'extra': 1}):  # the rule knows no absent value
        with pytest.raises(ValueError, match='数据先验格式无效'):
            cortical_prior.checked_data_prior(bad)
    for change, message in (({'region_gain': prior['region_gain'][:6]}, '区域增益'), ({'region_gain': [1.23456] + prior['region_gain'][1:]}, '区域增益'),
                            ({'rho': 0.255}, '噪声相关比例'), ({'rho': 0.96}, '噪声相关比例'),
                            ({'rho': 0.25, 'length_mm': 25}, '噪声相关长度'), ({'rho': 0, 'length_mm': 20}, '噪声相关长度')):
        with pytest.raises(ValueError, match=message):
            cortical_prior.checked_data_prior({**prior, **change})
    assert cortical_prior.checked_data_prior({**prior, 'rho': 0, 'length_mm': None})['length_mm'] is None
    # The format layer reads what is absent and what is truthy as JavaScript does, and holds the request's rule.
    assert data_prior_file.normalize_data_prior(None) is None and data_prior_file.normalize_data_prior(UNDEFINED) is None
    assert data_prior_file.normalize_data_prior(UNDEFINED, noise_model='iid', head='ixi002') is None
    assert data_prior_file.normalize_data_prior(prior, noise_model='', head=0) == prior
    with pytest.raises(ValueError, match='不能同时选择噪声模型'):
        data_prior_file.normalize_data_prior(prior, noise_model={}, head='ixi002')  # an empty object is truthy there
    with pytest.raises(ValueError, match='只定义在Ernie头模上'):
        data_prior_file.normalize_data_prior(prior, head='ixi002')
    with pytest.raises(ValueError, match='数据先验格式无效'):  # the value is checked before what else the request names
        data_prior_file.normalize_data_prior({'rho': 0}, noise_model='iid')


def test_what_the_caller_gave_is_checked_before_the_model_data_is_read(tmp_path):
    with pytest.raises(ValueError, match='脑区激活得分数组长度须为7'):
        workflow.scores_to_region_gains([1.0] * 6, root=NOWHERE)
    with pytest.raises(ValueError, match='坐标必须是有限的三维数值'):
        workflow.ernie_cortical_to_mni([1.0, 2.0], root=NOWHERE)
    with pytest.raises(TypeError):  # three finite numbers that cannot be read by position
        workflow.ernie_cortical_to_mni({1.0, 2.0, 3.0}, root=NOWHERE)
    with pytest.raises(ValueError, match='至少需要一个MNI激活峰值'):
        workflow.project_mni_peaks_to_data_prior([], root=NOWHERE)
    with pytest.raises(ValueError, match='峰值须包含三维mni_mm坐标'):
        workflow.project_mni_peaks_to_data_prior([{'mni_mm': [1, 2]}], root=NOWHERE)
    with pytest.raises(ValueError, match='文件过小'):
        workflow.nifti_volume_to_data_prior(b'short', root=NOWHERE)
    # With what the caller gave in order, the model data is asked for: a root that is not there, or one without it.
    peaks = [{'mni_mm': [0, 0, 0]}]
    volume = nifti.build_synthetic_fmri_nifti(peaks)
    empty = str(tmp_path)
    for root, error in ((NOWHERE, ValueError), (empty, OSError)):
        for call in (lambda: workflow.scores_to_region_gains([1.0] * 7, root=root),
                     lambda: workflow.ernie_cortical_to_mni([1.0, 2.0, 3.0], root=root),
                     lambda: workflow.project_mni_peaks_to_data_prior(peaks, root=root),
                     lambda: workflow.nifti_volume_to_data_prior(volume, root=root)):
            with pytest.raises(error) as raised:
                call()
            if error is ValueError:
                assert 'repository root does not exist' in str(raised.value)


def test_a_volume_is_read_voxel_by_voxel_and_a_peak_record_becomes_plain_numbers():
    from eeglayoutlab.jobs.identity import UNDEFINED
    assert fmri_peaks.normalized_peaks([{'mni_mm': ['1', 2, 3.5], 'stat': -4, 'fwhm_mm': None},
                                        {'mni_mm': (0, 0, 0), 'stat': UNDEFINED}]) == [
        {'mni_mm': (1.0, 2.0, 3.5), 'stat': 4.0, 'fwhm_mm': 20.0}, {'mni_mm': (0.0, 0.0, 0.0), 'stat': 5.0, 'fwhm_mm': 20.0}]
    data = nifti.build_synthetic_fmri_nifti([{'mni_mm': [-12, -88, 2], 'stat': 6.5, 'fwhm_mm': 18}])
    count = 46 * 55 * 46
    stored = struct.unpack_from(f'<{count}f', data, 352)
    top = max(range(count), key=stored.__getitem__)
    probes = [top, top - 1, top + 2, top + 3 * 46, 0, count - 1]  # the largest voxel, three around it, two corners
    assert 5.0 < stored[top] <= 6.5 and min(stored[index] for index in probes[:4]) > 0.5
    assert len({stored[index] for index in probes[:4]}) >= 3 and stored[0] == stored[count - 1] == 0.0
    volume = nifti.read_nifti_volume(data)
    assert volume.dims == (46, 55, 46) and volume.mni_to_vox is volume.header['mni_to_vox']
    for index in probes:
        assert volume.voxel(index) == stored[index]
    with pytest.raises(ValueError, match='outside the bounds'):
        volume.voxel(count)
    # The header's scaling is applied, and a value that is not finite reads as zero.
    scaled = bytearray(data)
    struct.pack_into('<2f', scaled, 112, 2.5, -1.0)
    struct.pack_into('<f', scaled, 352 + 4 * (top - 1), float('nan'))
    rescaled = nifti.read_nifti_volume(scaled)
    assert rescaled.voxel(top) == stored[top] * 2.5 - 1.0 and rescaled.voxel(0) == -1.0 and rescaled.voxel(top - 1) == 0.0
    with pytest.raises(ValueError, match='NIfTI体素数据不完整或文件已截断'):
        nifti.read_nifti_volume(data[:-4])
    with pytest.raises(ValueError, match='4D多帧'):
        four = bytearray(data)
        struct.pack_into('<h', four, 40, 4)
        struct.pack_into('<h', four, 48, 3)
        nifti.read_nifti_volume(four)


def test_the_calibration_of_a_root_is_computed_once_for_the_objects_it_was_computed_from(monkeypatch):
    bundle = workflow._calibration_bundle(str(ROOT))
    assert workflow._calibration_bundle(str(ROOT)) is bundle
    assert len(bundle['shares']) == 7 and sum(bundle['shares']) == pytest.approx(1.0)
    # An entry under the same two ids that was computed from other objects is not taken for theirs.
    mapping, atlas = workflow.load_mapping(str(ROOT)), workflow.load_roi_atlas(str(ROOT))
    stale = {'shares': (), 'affine': (), 'anchors': ()}
    monkeypatch.setitem(workflow._CALIB_MEMO, (id(mapping), id(atlas)), (dict(mapping), atlas, stale))
    fresh = workflow._calibration_bundle(str(ROOT))
    assert fresh is not stale and fresh == bundle
    assert workflow._CALIB_MEMO[(id(mapping), id(atlas))][0] is mapping


def test_a_change_of_the_projection_is_a_change_of_the_computation_alone(monkeypatch):
    """The use case hands parsed peaks and the calibration's anchors to the core and takes its regional scores."""
    seen = []

    def occipital_only(norm_peaks, anchors):
        seen.append((list(norm_peaks), len(anchors)))
        return [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0], 3

    monkeypatch.setattr(workflow, 'project_peaks', occipital_only)
    result = fmri_prior.project_mni_peaks_to_data_prior([{'mni_mm': [1, 2, 3], 'stat': -2}], root=str(ROOT))
    assert seen == [([{'mni_mm': (1.0, 2.0, 3.0), 'stat': 2.0, 'fwhm_mm': 20.0}], result['summary']['total_sources'])]
    gains = result['prior']['region_gain']
    assert gains[3] == max(gains) and len(set(gains) - {gains[3]}) == 1
    assert result['summary']['active_sources'] == 3 and result['summary']['raw_region_scores'][3] == 1.0
    assert result['summary']['threshold'] == cortical_prior.PEAK_ACTIVATION_THRESHOLD
    assert list(result['summary']) == ['source_kind', 'title', 'active_sources', 'total_sources', 'threshold', 'peak_count',
                                       'raw_region_scores']
