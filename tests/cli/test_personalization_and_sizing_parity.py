"""Unit and cross-language byte-for-byte parity tests for ``core.fmri_prior``, ``core.head_personalization``,
and ``core.hardware_sizing`` against ``webapp/lib/*.ts``."""
from __future__ import annotations

import gzip
import hashlib
import math
from pathlib import Path
import struct

import pytest

from eeglayoutlab.core.ernie_mni import load_mapping
from eeglayoutlab.core.fmri_prior import (
    NIFTI_DECOMPRESSED_TOO_LARGE,
    NIFTI_GZIP_CORRUPTED,
    SCENARIO_PRIOR_PRESETS,
    build_synthetic_fmri_nifti,
    data_prior_from_file,
    decompress_gzip_if_needed,
    dictionary_roi_shares,
    ernie_cortical_to_mni,
    exact_scenario_preset,
    export_scenario_data_prior_json,
    nifti_volume_to_data_prior,
    normalize_data_prior,
    parse_fmri_peak_table,
    parse_nifti_header,
    project_mni_peaks_to_data_prior,
    scenario_preset_for,
    scores_to_region_gains,
)
from eeglayoutlab.core.hardware_sizing import (
    DEFAULT_HARDWARE_PARAMETERS,
    HARDWARE_PARAMETER_FIELDS,
    analyze_hardware_sizing,
    classify_pod_mount,
    electrode_local_frame,
    export_hardware_cad_csv,
    export_hardware_cad_json,
    export_hardware_openscad,
    hardware_cad_filename,
    validate_hardware_parameters,
    with_hardware_parameter,
)
from eeglayoutlab.core.head_personalization import (
    PHOTO_FRONT_CROWN_BELOW_TRAGI,
    PHOTO_SIDE_CROWN_BELOW_TRAGUS,
    calibrate_from_photo_landmarks,
    dimensions_from_circumference_and_ci,
    ellipse_circumference_mm,
    ernie_cranial_frame,
    ernie_fit_reference,
    ernie_head_measurements,
    export_personalized_montage_csv,
    export_personalized_montage_json,
    morph_layout_to_subject,
    subject_head_presets,
)
from eeglayoutlab.schemas import jsjson

from .cli_support import ROOT, needs_node, run_node_driver

DRIVER = Path(__file__).resolve().parent / 'parity/personalization_and_sizing.mjs'

EAR_8_XYZ = [
    [-74.5, 42.8, 6.8],
    [-74.5, 35.8, 6.8],
    [-78.2, -18.2, -7.5],
    [-71.1, -46.5, -9.9],
    [79.7, 43.6, -1.0],
    [80.4, 9.9, -9.2],
    [81.2, -19.6, -15.4],
    [68.4, -46.3, -15.8],
]
EAR_8_REGIONS = [0, 0, 0, 0, 1, 1, 1, 1]
TRICKY_NAMES_8 = ['Ear_L, "top"', 'Ear\\L_2', 'Ear_L_3', 'Ear_L_4', 'Ear_R, "top"', 'Ear_R_2', 'Ear_R_3', 'Ear_R_4']

WEARABLE_12_XYZ = [
    [-49.8, 96.9, 20.8],
    [-25.5, 111.1, 26.3],
    [3.3, 116.0, 31.3],
    [32.6, 112.6, 23.6],
    [56.6, 97.5, 14.8],
    [5.4, 71.6, 86.7],
    [-74.5, 42.8, 6.8],
    [-77.2, 10.5, -1.9],
    [-78.2, -18.2, -7.5],
    [79.7, 43.6, -1.0],
    [80.4, 9.9, -9.2],
    [81.2, -19.6, -15.4],
]
WEARABLE_12_REGIONS = [0, 0, 0, 0, 0, 0, 1, 1, 1, 2, 2, 2]


def test_scenario_presets_and_fmri_nifti_guards_work_in_pure_python():
    assert len(SCENARIO_PRIOR_PRESETS) == 4
    for preset in SCENARIO_PRIOR_PRESETS:
        recomputed = scores_to_region_gains(preset['scores'], preset['floor'], root=str(ROOT))
        assert recomputed == preset['prior']['region_gain']
        assert normalize_data_prior(preset['prior']) == preset['prior']
        assert exact_scenario_preset(preset['prior'], preset['id'])['id'] == preset['id']
        assert scenario_preset_for(preset['prior'])['id'] == preset['id']
        exported = export_scenario_data_prior_json(preset['prior'], preset['id'])
        assert data_prior_from_file(jsjson.parse(exported)) == preset['prior']

    occ_peaks = parse_fmri_peak_table('# MNI table\nlabel,x,y,z,t,fwhm\nL_V1,-12,-88,2,6.5,18\nR_V1,14,-86,4,6.2,18')
    assert len(occ_peaks) == 2
    occ_proj = project_mni_peaks_to_data_prior(occ_peaks, root=str(ROOT))
    occ_gain = occ_proj['prior']['region_gain'][3]
    assert all(occ_gain > g for idx, g in enumerate(occ_proj['prior']['region_gain']) if idx != 3)

    # Zero-correlation option sets length_mm to None cleanly.
    iid_proj = project_mni_peaks_to_data_prior(occ_peaks, rho=0.0, length_mm=None, root=str(ROOT))
    assert iid_proj['prior']['rho'] == 0.0 and iid_proj['prior']['length_mm'] is None

    # Binary NIfTI-1 + streaming gzip cap + 4D multi-frame guard
    nifti_bytes = build_synthetic_fmri_nifti(occ_peaks)
    hdr = parse_nifti_header(nifti_bytes)
    assert hdr['dims'] == [46, 55, 46, 1]

    gz_bytes = gzip.compress(nifti_bytes)
    assert decompress_gzip_if_needed(gz_bytes) == nifti_bytes
    with pytest.raises(ValueError, match=NIFTI_DECOMPRESSED_TOO_LARGE):
        decompress_gzip_if_needed(gz_bytes, max_bytes=1024)
    with pytest.raises(ValueError, match=NIFTI_GZIP_CORRUPTED):
        decompress_gzip_if_needed(b'\x1f\x8b\x08\x00\xff\xfe\xfd\xfc')

    from_nifti = nifti_volume_to_data_prior(nifti_bytes, stat_threshold=1.5, root=str(ROOT))
    assert from_nifti['summary']['active_sources'] > 0
    assert from_nifti['prior']['region_gain'][3] > from_nifti['prior']['region_gain'][0]

    # 4D with dim[4] == 1 is accepted; dim[4] == 5 is rejected.
    nifti_4d_one = bytearray(nifti_bytes)
    struct.pack_into('<2h', nifti_4d_one, 40, 4, 46)
    struct.pack_into('<h', nifti_4d_one, 48, 1)
    assert nifti_volume_to_data_prior(nifti_4d_one, stat_threshold=1.5, root=str(ROOT))['summary']['active_sources'] > 0

    nifti_4d_five = bytearray(nifti_bytes * 2)
    struct.pack_into('<h', nifti_4d_five, 40, 4)
    struct.pack_into('<h', nifti_4d_five, 48, 5)
    with pytest.raises(ValueError, match='检测到4D多帧NIfTI图像（共5帧）'):
        nifti_volume_to_data_prior(nifti_4d_five, root=str(ROOT))

    with pytest.raises(ValueError, match='未检测到覆盖皮层源的激活体素'):
        nifti_volume_to_data_prior(nifti_bytes, stat_threshold=15.0, root=str(ROOT))


def test_head_personalization_invariants_and_photo_orientation_gates():
    dims = dimensions_from_circumference_and_ci(570.0, 78.0)
    assert abs(ellipse_circumference_mm(dims['length_mm'], dims['breadth_mm']) - 570.0) < 1e-6
    assert abs((100.0 * dims['breadth_mm']) / dims['length_mm'] - 78.0) < 1e-6

    front_a = {'left_tragus': [0.24, 0.6], 'right_tragus': [0.76, 0.6], 'vertex_top': [0.5, 0.16]}
    side_a = {'nasion': [0.16, 0.54], 'inion': [0.84, 0.58], 'tragus': [0.5, 0.6], 'vertex_top': [0.5, 0.12]}
    front_zoomed = {
        'leftTragus': [0.5 + (0.24 - 0.5) * 0.7, 0.5 + (0.6 - 0.5) * 0.7],
        'rightTragus': [0.5 + (0.76 - 0.5) * 0.7, 0.5 + (0.6 - 0.5) * 0.7],
        'vertexTop': [0.5, 0.5 + (0.16 - 0.5) * 0.7],
    }
    cal1 = calibrate_from_photo_landmarks(front_a, side_a, 582.0, root=str(ROOT))
    cal2 = calibrate_from_photo_landmarks(front_zoomed, side_a, 582.0, root=str(ROOT))
    assert cal1 == cal2

    with pytest.raises(ValueError, match=PHOTO_FRONT_CROWN_BELOW_TRAGI):
        calibrate_from_photo_landmarks({**front_a, 'vertex_top': [0.5, 0.9]}, side_a, 582.0, root=str(ROOT))
    with pytest.raises(ValueError, match=PHOTO_SIDE_CROWN_BELOW_TRAGUS):
        calibrate_from_photo_landmarks(front_a, {**side_a, 'vertex_top': [0.5, 0.95]}, 582.0, root=str(ROOT))

    presets = subject_head_presets(str(ROOT))
    ernie_preset = next(p for p in presets if p['id'] == 'ernie_reference')
    ref_morphed = morph_layout_to_subject(EAR_8_XYZ, EAR_8_REGIONS, ernie_preset, root=str(ROOT))
    assert ref_morphed['max_shift_mm'] < 0.05

    compact_preset = next(p for p in presets if p['id'] == 'compact_brachy')
    strict_morphed = morph_layout_to_subject(
        EAR_8_XYZ, EAR_8_REGIONS, compact_preset, TRICKY_NAMES_8, min_spacing_mm=10.0, root=str(ROOT)
    )
    assert strict_morphed['spacing_safe'] is False
    parsed_json = jsjson.parse(export_personalized_montage_json(strict_morphed, 'Dry-8'))
    assert parsed_json['summary']['spacing_safe'] is False
    assert parsed_json['summary']['spacing_safe_4mm'] is True


def test_hardware_sizing_validation_and_orthonormal_openscad_frames():
    assert validate_hardware_parameters(DEFAULT_HARDWARE_PARAMETERS) == []
    assert hardware_cad_filename('three_size_sml', 'scad') == 'eeg-hardware-jig-three_size_sml.scad'
    assert classify_pod_mount(3.5, 2.5) == 'rigid_pod'
    assert classify_pod_mount(9.0, 6.5) == 'spring_plunger'
    assert classify_pod_mount(9.1, 6.5) == 'slotted_rail'

    # Both snake_case and TypeScript camelCase parameter IDs work identically.
    p_snake = with_hardware_parameter(DEFAULT_HARDWARE_PARAMETERS, 'sizes.L.circumference_mm', 625)
    p_camel = with_hardware_parameter(DEFAULT_HARDWARE_PARAMETERS, 'sizes.L.circumferenceMm', 625)
    assert p_snake == p_camel

    bad = with_hardware_parameter(DEFAULT_HARDWARE_PARAMETERS, 'three_size_tier_factor', 0)
    assert [p['message'] for p in validate_hardware_parameters(bad)] == ['三尺码覆盖系数须大于0且不超过1']
    with pytest.raises(ValueError, match='三尺码覆盖系数须大于0且不超过1'):
        analyze_hardware_sizing(EAR_8_XYZ, EAR_8_REGIONS, parameters=bad, root=str(ROOT))

    sml = analyze_hardware_sizing(WEARABLE_12_XYZ, WEARABLE_12_REGIONS, sizing_mode='three_size_sml', root=str(ROOT))
    one = analyze_hardware_sizing(WEARABLE_12_XYZ, WEARABLE_12_REGIONS, sizing_mode='one_size_universal', root=str(ROOT))
    assert sml['summary']['max_radial_stroke_mm'] < one['summary']['max_radial_stroke_mm']

    full_factor = with_hardware_parameter(DEFAULT_HARDWARE_PARAMETERS, 'three_size_tier_factor', 1.0)
    sml_at_1 = analyze_hardware_sizing(
        WEARABLE_12_XYZ, WEARABLE_12_REGIONS, sizing_mode='three_size_sml', parameters=full_factor, root=str(ROOT)
    )
    assert [e['radial_stroke_mm'] for e in sml_at_1['electrodes']] == [e['radial_stroke_mm'] for e in one['electrodes']]

    for e in one['electrodes']:
        fr = electrode_local_frame(e, one, root=str(ROOT))
        t, b, n = fr['tangent'], fr['binormal'], fr['normal']
        det = (
            t[0] * (b[1] * n[2] - b[2] * n[1])
            - b[0] * (t[1] * n[2] - t[2] * n[1])
            + n[0] * (t[1] * b[2] - t[2] * b[1])
        )
        assert abs(det - 1.0) < 1e-10
        assert abs(t[0] * n[0] + t[1] * n[1] + t[2] * n[2]) < 1e-10


@needs_node
def test_fmri_personalization_and_hardware_sizing_match_typescript_byte_for_byte(tmp_path: Path):
    mapping = load_mapping(str(ROOT))
    std64 = mapping['golden']['standard64']
    std64_xyz = std64['xyz_mm']
    std64_names = std64['names']
    std64_regions = [(0 if p[0] < 0 else 1) + (2 if p[1] < 0 else 0) for p in std64_xyz]

    all_user_edits = {
        'rigidPod.strokeMm': 1.5,
        'rigidPod.driftMm': 1.2,
        'springPlunger.strokeMm': 6.5,
        'springPlunger.driftMm': 4.8,
        'sizes.S.percentile': 5,
        'sizes.S.circumferenceMm': 532,
        'sizes.S.cephalicIndex': 79.2,
        'sizes.S.vertexHeightMm': 121.0,
        'sizes.M.percentile': 52,
        'sizes.M.circumferenceMm': 575,
        'sizes.M.cephalicIndex': 78.0,
        'sizes.M.vertexHeightMm': 131.0,
        'sizes.L.percentile': 95,
        'sizes.L.circumferenceMm': 618,
        'sizes.L.cephalicIndex': 76.8,
        'sizes.L.vertexHeightMm': 140.0,
        'shapes.dolicho.cephalicIndex': 72.0,
        'shapes.dolicho.vertexHeightMm': 132.5,
        'shapes.brachy.cephalicIndex': 85.2,
        'shapes.brachy.vertexHeightMm': 128.5,
        'threeSizeTierFactor': 0.45,
    }

    spec = {
        'sample_native_points': [[-28.5, -72.4, 18.2], [36.1, 44.0, 52.5], [0.0, 0.0, 80.0]],
        'fmri_peak_tables': [
            {
                'name': 'occipital-csv',
                'text': 'label,x,y,z,t,fwhm\nL_V1,-12,-88,2,6.5,18\nR_V1,14,-86,4,6.2,18',
                'rho': 0.25,
                'length_mm': 20,
                'baseline_floor': 0.2,
                'stat_threshold': 1.5,
            },
            {
                'name': 'motor-json',
                'text': jsjson.stringify({
                    'peaks': [
                        {'label': 'L_M1', 'mni_mm': [-38, -22, 56], 'stat': 7.4, 'fwhm_mm': 22},
                        {'label': 'SMA', 'x': -2, 'y': -6, 'z': 62, 't': 5.8},
                    ],
                }),
                'rho': 0.3,
                'length_mm': 30,
                'baseline_floor': 0.22,
                'stat_threshold': 2.0,
            },
        ],
        'photo_case': {
            'front': {'leftTragus': [0.24, 0.6], 'rightTragus': [0.76, 0.6], 'vertexTop': [0.5, 0.16]},
            'side': {'nasion': [0.16, 0.54], 'inion': [0.84, 0.58], 'tragus': [0.5, 0.6], 'vertexTop': [0.5, 0.12]},
            'circumference_mm': 582.5,
            'label': 'Photo-Subject-A',
        },
        'personalization_cases': [
            {
                'name': 'ear8-compact-tricky',
                'profile_kind': 'preset',
                'preset_id': 'compact_brachy',
                'xyz_mm': EAR_8_XYZ,
                'region_indices': EAR_8_REGIONS,
                'electrode_names': TRICKY_NAMES_8,
                'min_spacing_mm': 10.0,
                'base_name': 'Ear-8-Dry',
            },
            {
                'name': 'wearable12-photo',
                'profile_kind': 'photo',
                'xyz_mm': WEARABLE_12_XYZ,
                'region_indices': WEARABLE_12_REGIONS,
                'electrode_names': None,
                'min_spacing_mm': 4.0,
                'base_name': 'Wearable-12',
            },
            {
                'name': 'std64-large-dolicho',
                'profile_kind': 'preset',
                'preset_id': 'large_dolicho',
                'xyz_mm': std64_xyz,
                'region_indices': std64_regions,
                'electrode_names': std64_names,
                'min_spacing_mm': 4.0,
                'base_name': 'Standard-64',
            },
        ],
        'hardware_cases': [
            {
                'name': 'ear8-sml-defaults-tricky',
                'design_name': 'Ear "Custom"\nSet',
                'sizing_mode': 'three_size_sml',
                'xyz_mm': EAR_8_XYZ,
                'region_indices': EAR_8_REGIONS,
                'electrode_names': TRICKY_NAMES_8,
                'edits': {},
                'min_spacing_mm': 10.0,
            },
            {
                'name': 'wearable12-universal-partial',
                'design_name': 'Wearable-12',
                'sizing_mode': 'one_size_universal',
                'xyz_mm': WEARABLE_12_XYZ,
                'region_indices': WEARABLE_12_REGIONS,
                'electrode_names': None,
                'edits': {'springPlunger.strokeMm': 11.5, 'sizes.L.circumferenceMm': 620, 'sizes.L.percentile': 95},
                'min_spacing_mm': 4.0,
            },
            {
                'name': 'std64-sml-all-user',
                'design_name': 'Std64',
                'sizing_mode': 'three_size_sml',
                'xyz_mm': std64_xyz,
                'region_indices': std64_regions,
                'electrode_names': std64_names,
                'edits': all_user_edits,
                'min_spacing_mm': 4.0,
            },
            {
                'name': 'std64-universal-defaults',
                'design_name': 'Std64',
                'sizing_mode': 'one_size_universal',
                'xyz_mm': std64_xyz,
                'region_indices': std64_regions,
                'electrode_names': std64_names,
                'edits': {},
                'min_spacing_mm': 4.0,
            },
        ],
    }

    node = run_node_driver(DRIVER, spec, tmp_path)

    # 1. fMRI & scenario prior byte-for-byte parity
    assert list(dictionary_roi_shares(str(ROOT))) == node['roi_shares']
    for pt, expected_mni in zip(spec['sample_native_points'], node['cortical_sample_mni'], strict=True):
        assert ernie_cortical_to_mni(pt, root=str(ROOT)) == expected_mni

    for py_preset, ts_preset in zip(SCENARIO_PRIOR_PRESETS, node['scenario_presets'], strict=True):
        assert py_preset['id'] == ts_preset['id']
        assert py_preset['prior'] == ts_preset['prior']
        assert export_scenario_data_prior_json(py_preset['prior'], py_preset['id']) == ts_preset['exported_json']

    for entry, ts_case in zip(spec['fmri_peak_tables'], node['fmri_cases'], strict=True):
        peaks = parse_fmri_peak_table(entry['text'])
        assert peaks == ts_case['peaks'], entry['name']
        proj = project_mni_peaks_to_data_prior(
            peaks,
            rho=entry['rho'],
            length_mm=entry['length_mm'],
            baseline_floor=entry['baseline_floor'],
            root=str(ROOT),
        )
        assert proj['prior'] == ts_case['projected_prior'], entry['name']
        assert proj['summary']['active_sources'] == ts_case['projected_active_sources'], entry['name']
        assert proj['summary']['raw_region_scores'] == pytest.approx(
            ts_case['projected_raw_scores'], rel=1e-14, abs=1e-15
        ), entry['name']
        assert export_scenario_data_prior_json(proj['prior'], entry['name']) == ts_case['projected_json']

        nifti_buf = build_synthetic_fmri_nifti(peaks)
        assert len(nifti_buf) == ts_case['nifti_byte_length']
        assert hashlib.sha256(nifti_buf).hexdigest() == ts_case['nifti_sha256'], 'binary NIfTI bytes identical'

        from_nifti = nifti_volume_to_data_prior(
            nifti_buf,
            stat_threshold=entry['stat_threshold'],
            rho=entry['rho'],
            length_mm=entry['length_mm'],
            root=str(ROOT),
        )
        assert from_nifti['prior'] == ts_case['nifti_prior'], entry['name']
        assert from_nifti['summary']['active_sources'] == ts_case['nifti_active_sources'], entry['name']
        assert from_nifti['summary']['raw_region_scores'] == pytest.approx(
            ts_case['nifti_raw_scores'], rel=1e-14, abs=1e-15
        ), entry['name']
        assert export_scenario_data_prior_json(from_nifti['prior'], f"{entry['name']}-nifti") == ts_case['nifti_json']

    # 2. Head measurements, cranial frame, photo calibration & personalized montage byte-for-byte parity
    py_meas = ernie_head_measurements(str(ROOT))
    assert py_meas == {
        'circumference_mm': node['ernie_head_measurements']['circumferenceMm'],
        'cephalic_index': node['ernie_head_measurements']['cephalicIndex'],
        'length_mm': node['ernie_head_measurements']['lengthMm'],
        'breadth_mm': node['ernie_head_measurements']['breadthMm'],
    }
    py_fit = ernie_fit_reference(str(ROOT))
    assert py_fit == {
        'length_mm': node['ernie_fit_reference']['lengthMm'],
        'breadth_mm': node['ernie_fit_reference']['breadthMm'],
    }
    py_frame = ernie_cranial_frame(str(ROOT))
    ts_frame = node['ernie_cranial_frame']
    assert py_frame['origin'] == ts_frame['origin']
    assert py_frame['ex'] == ts_frame['ex']
    assert py_frame['ey'] == ts_frame['ey']
    assert py_frame['ez'] == ts_frame['ez']
    assert py_frame['vertex_height_mm'] == ts_frame['vertexHeightMm']

    py_photo = calibrate_from_photo_landmarks(
        spec['photo_case']['front'],
        spec['photo_case']['side'],
        spec['photo_case']['circumference_mm'],
        spec['photo_case']['label'],
        root=str(ROOT),
    )
    assert py_photo == {
        'id': node['photo_calibrated']['id'],
        'label': node['photo_calibrated']['label'],
        'circumference_mm': node['photo_calibrated']['circumferenceMm'],
        'cephalic_index': node['photo_calibrated']['cephalicIndex'],
        'vertex_height_mm': node['photo_calibrated']['vertexHeightMm'],
    }

    py_presets = {p['id']: p for p in subject_head_presets(str(ROOT))}
    for c, ts_case in zip(spec['personalization_cases'], node['personalization_cases'], strict=True):
        prof = py_photo if c['profile_kind'] == 'photo' else py_presets[c['preset_id']]
        morphed = morph_layout_to_subject(
            c['xyz_mm'],
            c['region_indices'],
            prof,
            c['electrode_names'],
            c['min_spacing_mm'],
            root=str(ROOT),
        )
        assert export_personalized_montage_csv(morphed) == ts_case['csv'], c['name']
        assert export_personalized_montage_json(morphed, c['base_name']) == ts_case['json'], c['name']

    # 3. Hardware sizing & parametric OpenSCAD byte-for-byte parity
    assert len(HARDWARE_PARAMETER_FIELDS) == 21
    for c, ts_case in zip(spec['hardware_cases'], node['hardware_cases'], strict=True):
        params = DEFAULT_HARDWARE_PARAMETERS
        for pid, val in c['edits'].items():
            params = with_hardware_parameter(params, pid, val)
        report = analyze_hardware_sizing(
            c['xyz_mm'],
            c['region_indices'],
            design_name=c['design_name'],
            sizing_mode=c['sizing_mode'],
            electrode_names=c['electrode_names'],
            parameters=params,
            min_spacing_mm=c['min_spacing_mm'],
            root=str(ROOT),
        )
        assert export_hardware_cad_csv(report) == ts_case['csv'], c['name']
        assert export_hardware_cad_json(report) == ts_case['json'], c['name']
        assert export_hardware_openscad(report, root=str(ROOT)) == ts_case['scad'], c['name']
        py_frames = [electrode_local_frame(e, report, root=str(ROOT)) for e in report['electrodes']]
        for pf, tf in zip(py_frames, ts_case['frames'], strict=True):
            for axis_key in ('tangent', 'binormal', 'normal'):
                for a_val, b_val in zip(pf[axis_key], tf[axis_key], strict=True):
                    assert math.isclose(a_val, b_val, rel_tol=0.0, abs_tol=1e-15)
