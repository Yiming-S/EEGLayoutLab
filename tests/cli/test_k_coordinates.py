"""Plan 0005 slice 4: designs of 8 to 64 electrodes in the validator, the CSV parser, the BIDS, MNE, EEGLAB and
10-05 name-list importers, balanced region assignment and default electrode names, against the TypeScript mirrors
(``tests/cli/parity/coordinates.mjs``). 64-electrode files keep their results and messages."""
from __future__ import annotations

import math
from pathlib import Path
import random
from typing import Any, Callable

import pytest

from eeglayoutlab.adapters.formats.bids_electrodes import SPARSE_REGION_DESCRIPTION, export_mni_bids_electrodes
from eeglayoutlab.workflows.coordinates import export_bids_electrodes, parse_bids_electrodes, parse_electrode_labels
from eeglayoutlab.adapters.formats.design_file import design_csv, parse_design
from eeglayoutlab.core.geometry.electrode_design import validate_design
from eeglayoutlab.workflows.coordinates import default_electrode_names, nearest_cap_labels
from eeglayoutlab.adapters.model_data import load_mapping, verified_surface
from eeglayoutlab.core.geometry.registration import assign_balanced_regions, region_sizes
from eeglayoutlab.workflows.coordinates import export_eeglab_sfp, export_mne_elc, parse_montage_file
from eeglayoutlab.schemas import jsjson

from .cli_support import ROOT, needs_node, run_node_driver, run_python_cli_inproc

COORDINATES_DRIVER = ROOT / 'tests/cli/parity/coordinates.mjs'
MAPPING = load_mapping()
GOLDEN = MAPPING['golden']['standard64']
NAMES: list[str] = list(GOLDEN['names'])
XYZ: list[list[float]] = [list(p) for p in GOLDEN['xyz_mm']]
# A 10-05 label outside standard64, for a 65th electrode.
EXTRA = next(str(label) for label, *_ in MAPPING['labels']['positions_mm'] if str(label) not in NAMES
             and str(label).upper() not in MAPPING['labels']['aliases'])
EXTRA_XYZ = next([float(v) for v in rest] for label, *rest in MAPPING['labels']['positions_mm'] if str(label) == EXTRA)
# Spread subsets of standard64 (every 8th, every 4th, all but the last).
SUBSETS = {8: list(range(0, 64, 8)), 16: list(range(0, 64, 4)), 63: list(range(63))}


def _design(indices: list[int], regions: list[int], **extra: Any) -> dict[str, Any]:
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'k',
            'xyz_mm': [XYZ[i] for i in indices], 'region_indices': regions, **extra}


def _alternating(count: int, regions: int = 2) -> list[int]:
    return [i % regions for i in range(count)]


def _labels(names: list[str], regions: list[int] | None = None) -> dict[str, str]:
    if regions is None:
        return {'name': 'labels.tsv', 'text': 'name\n' + '\n'.join(names) + '\n'}
    return {'name': 'labels.tsv', 'text': 'name\tregion\n' + '\n'.join(f'{n}\t{r}' for n, r in zip(names, regions)) + '\n'}


_ANGLE = 0.18


def _xform(pt: list[float]) -> list[float]:
    """A CapTrak-like frame in cm: rotated about z, scaled by 1.12 and shifted."""
    ca, sa = math.cos(_ANGLE), math.sin(_ANGLE)
    x, y, z = pt
    return [0.112 * (ca * x - sa * y) + 1.4, 0.112 * (sa * x + ca * y) - 2.1, 0.112 * z + 0.8]


def _digitized(names: list[str], points: list[list[float]], seed: int) -> tuple[list[tuple[str, list[float]]], dict]:
    rng = random.Random(seed)
    lm = MAPPING['landmarks']['native_mm']
    landmarks = {'NAS': _xform(lm['Nz']), 'LPA': _xform(lm['LPA']), 'RPA': _xform(lm['RPA'])}
    rows = [(n, _xform([v + rng.uniform(-0.4, 0.4) for v in p])) for n, p in zip(names, points)]
    return rows, landmarks


def _sfp(names: list[str], points: list[list[float]], seed: int) -> dict[str, str]:
    rows, lm = _digitized(names, points, seed)
    lines = [('FidNz', lm['NAS']), ('FidT9', lm['LPA']), ('FidT10', lm['RPA']), *rows]
    return {'name': 'digitized.sfp', 'text': '\n'.join(f'{n}\t{p[0]:.6f}\t{p[1]:.6f}\t{p[2]:.6f}' for n, p in lines) + '\n'}


def _captrak(names: list[str], points: list[list[float]], seed: int, *, bad_row: bool = False) -> list[dict[str, str]]:
    rows, lm = _digitized(names, points, seed)
    lines = ['name\tx\ty\tz\ttype', *(f'{n}\t{p[0]:.6f}\t{p[1]:.6f}\t{p[2]:.6f}\tEEG' for n, p in rows),
             'ECG1\t0\t0\t0\tECG', 'REF\tn/a\tn/a\tn/a\tEEG']
    if bad_row:
        lines[1] = lines[1].split('\t', 1)[0] + '\tn/a\t1\t2\tEEG'
    return [
        {'name': 'sub-01_electrodes.tsv', 'text': '\n'.join(lines) + '\n'},
        {'name': 'sub-01_coordsystem.json', 'text': jsjson.stringify({
            'EEGCoordinateSystem': 'CapTrak', 'EEGCoordinateUnits': 'cm', 'AnatomicalLandmarkCoordinates': lm})},
    ]


def _cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    add = lambda case_id, op, **fields: cases.append({'id': case_id, 'op': op, **fields})  # noqa: E731
    # Design validation: 8, 16 and 63 points under K4, refusals and the unchanged 64-point messages.
    for k, idx in SUBSETS.items():
        add(f'design-{k}', 'validateDesign', input=_design(idx, _alternating(k), electrode_names=[NAMES[i] for i in idx]))
        add(f'design-{k}-adaptive', 'validateDesign', input=_design(idx, [0, 0] + [1] * (k - 2)))
        add(f'design-{k}-lonely', 'validateDesign', input=_design(idx, [0] * (k - 1) + [1]))
        add(f'design-{k}-labels', 'validateDesign', input=_design(idx, _alternating(k - 1)))
        add(f'design-{k}-duplicate', 'validateDesign', input=_design(idx[:-1] + idx[:1], _alternating(k)))
        add(f'design-{k}-names', 'validateDesign', input=_design(idx, _alternating(k), electrode_names=['A'] * k))
        add(f'design-{k}-short-names', 'validateDesign', input=_design(idx, _alternating(k), electrode_names=NAMES[:k - 1]))
    add('design-7', 'validateDesign', input=_design(list(range(7)), _alternating(7)))
    add('design-65', 'validateDesign', input={**_design(list(range(64)), _alternating(65)), 'xyz_mm': XYZ + [EXTRA_XYZ]})
    add('design-64-unbalanced', 'validateDesign', input=_design(list(range(64)), [0] * 40 + [1] * 24))
    add('design-64-duplicate', 'validateDesign', input=_design(list(range(63)) + [0], _alternating(64)))
    add('design-64-names', 'validateDesign', input=_design(list(range(64)), _alternating(64), electrode_names=['A'] * 64))
    add('design-64-bad-row', 'validateDesign', input={**_design(list(range(64)), _alternating(64)),
                                                       'xyz_mm': XYZ[:63] + [[0, 0]]})
    # The layout CSV.
    for k, idx in SUBSETS.items():
        design = _design(idx, _alternating(k, 4 if k >= 8 else 2), electrode_names=[NAMES[i] for i in idx])
        add(f'csv-{k}', 'parseDesign', text=design_csv(design), name=f'csv{k}')
        add(f'csv-{k}-duplicate', 'parseDesign', text=design_csv({**design, 'electrode_names': [NAMES[idx[0]]] * k}), name='d')
    full = _design(list(range(64)), _alternating(64), electrode_names=NAMES)
    add('csv-7', 'parseDesign', text='\n'.join(design_csv(full).split('\n')[:9]), name='x')
    add('csv-65', 'parseDesign', text=design_csv(full) + f'\n{EXTRA},0,1,2,3', name='x')
    add('csv-64-duplicate', 'parseDesign', text=design_csv({**full, 'electrode_names': ['A'] * 64}), name='x')
    # 10-05 name lists, with regions or with a region count (balanced, at least 2 electrodes per region).
    for k, idx in SUBSETS.items():
        names = [NAMES[i] for i in idx]
        add(f'labels-{k}', 'parseElectrodeLabels', file=_labels(names, _alternating(k, 3)))
        add(f'labels-{k}-names-4', 'parseElectrodeLabels', file=_labels(names), options={'regionCount': 4})
        add(f'labels-{k}-names-6', 'parseElectrodeLabels', file=_labels(names), options={'regionCount': 6})
        add(f'labels-{k}-lonely', 'parseElectrodeLabels', file=_labels(names, [0] * (k - 1) + [1]))
        add(f'labels-{k}-repeat', 'parseElectrodeLabels', file=_labels(names[:-1] + names[:1], _alternating(k)))
    add('labels-16-alias-repeat', 'parseElectrodeLabels', file=_labels(['T7', 'T3'] + NAMES[1:15], _alternating(16)))
    add('labels-7', 'parseElectrodeLabels', file=_labels(NAMES[:7], _alternating(7)))
    add('labels-7-names', 'parseElectrodeLabels', file=_labels(NAMES[:7]), options={'regionCount': 2})
    add('labels-65', 'parseElectrodeLabels', file=_labels(NAMES + [EXTRA], _alternating(65)))
    add('labels-64-bad-region', 'parseElectrodeLabels', file=_labels(NAMES, ['x'] + _alternating(63)))
    # BIDS pairs: Ernie native (with and without regions), MNI and a CapTrak head frame.
    for k, idx in SUBSETS.items():
        design = validate_design(_design(idx, _alternating(k), electrode_names=[NAMES[i] for i in idx]))
        native = export_bids_electrodes(design)
        add(f'bids-{k}-export', 'exportBIDSElectrodes', design=design)
        add(f'bids-{k}-native', 'parseBIDSElectrodes', files=native)
        stripped = [{**native[0], 'text': '\n'.join('\t'.join(line.split('\t')[:4]) for line in native[0]['text'].split('\n'))},
                    native[1]]
        add(f'bids-{k}-native-regions-3', 'parseBIDSElectrodes', files=stripped, options={'regionCount': 3})
        add(f'bids-{k}-native-regions-6', 'parseBIDSElectrodes', files=stripped, options={'regionCount': 6})
        add(f'bids-{k}-mni', 'parseBIDSElectrodes', files=export_mni_bids_electrodes(design, verified_surface()),
            withSurface=True)
        names, points = [NAMES[i] for i in idx], [XYZ[i] for i in idx]
        add(f'bids-{k}-captrak', 'parseBIDSElectrodes', files=_captrak(names, points, 7 + k), withSurface=True,
            options={'regionCount': 2})
        add(f'bids-{k}-captrak-repeat', 'parseBIDSElectrodes', files=_captrak(names[:-1] + [names[0].lower()], points, 3),
            withSurface=True, options={'regionCount': 2})
        add(f'bids-{k}-captrak-bad-row', 'parseBIDSElectrodes', files=_captrak(names, points, 3, bad_row=True),
            withSurface=True, options={'regionCount': 2})
    full_design = validate_design(full)
    native64 = export_bids_electrodes(full_design)
    rows64 = native64[0]['text'].split('\n')
    add('bids-7-native', 'parseBIDSElectrodes', files=[{**native64[0], 'text': '\n'.join(rows64[:8]) + '\n'}, native64[1]])
    add('bids-65-native', 'parseBIDSElectrodes', files=[{**native64[0], 'text': '\n'.join(rows64[:65] + [
        f'{EXTRA}\t{EXTRA_XYZ[0]}\t{EXTRA_XYZ[1]}\t{EXTRA_XYZ[2]}\t1']) + '\n'}, native64[1]])
    add('bids-64-native-na', 'parseBIDSElectrodes', files=[{**native64[0], 'text': native64[0]['text'].replace(
        rows64[1].split('\t')[1], 'n/a', 1)}, native64[1]])
    add('bids-7-captrak', 'parseBIDSElectrodes', files=_captrak(NAMES[:7], XYZ[:7], 3), withSurface=True,
        options={'regionCount': 2})
    add('bids-65-captrak', 'parseBIDSElectrodes', files=_captrak(NAMES + [EXTRA], XYZ + [EXTRA_XYZ], 3),
        withSurface=True, options={'regionCount': 2})
    add('bids-64-captrak-bad-row', 'parseBIDSElectrodes', files=_captrak(NAMES, XYZ, 3, bad_row=True), withSurface=True,
        options={'regionCount': 2})
    # MNE .elc (EEGLayoutLab exports read back unchanged) and digitized EEGLAB .sfp (registered).
    for k, idx in SUBSETS.items():
        design = validate_design(_design(idx, _alternating(k), electrode_names=[NAMES[i] for i in idx]))
        add(f'elc-{k}-export', 'exportMneElc', design=design)
        add(f'sfp-{k}-export', 'exportEeglabSfp', design=design)
        add(f'elc-{k}', 'parseMontageFile', file=export_mne_elc(design), options={'regionCount': 4})
        add(f'sfp-{k}', 'parseMontageFile', file=_sfp([NAMES[i] for i in idx], [XYZ[i] for i in idx], 11 + k),
            options={'unit': 'cm', 'regionCount': 3})
        add(f'sfp-{k}-regions-6', 'parseMontageFile', file=_sfp([NAMES[i] for i in idx], [XYZ[i] for i in idx], 5),
            options={'unit': 'cm', 'regionCount': 6})
    add('sfp-7', 'parseMontageFile', file=_sfp(NAMES[:7], XYZ[:7], 5), options={'unit': 'cm', 'regionCount': 2})
    add('sfp-65', 'parseMontageFile', file=_sfp(NAMES + [EXTRA], XYZ + [EXTRA_XYZ], 5), options={'unit': 'cm', 'regionCount': 2})
    add('sfp-repeat', 'parseMontageFile', file=_sfp(NAMES[:15] + [NAMES[0].upper()], XYZ[:16], 5),
        options={'unit': 'cm', 'regionCount': 2})
    # Balanced spatial regions of 8 to 64 points.
    rng = random.Random(20261129)
    for k in (8, 9, 12, 16, 63, 64):
        points = [[rng.uniform(-70, 70), rng.uniform(-90, 80), rng.uniform(-20, 95)] for _ in range(k)]
        for count in (1, 2, 3, 4, 6):
            add(f'assign-{k}-{count}', 'assignBalancedRegions', points=points, count=count)
    add('assign-7', 'assignBalancedRegions', points=XYZ[:7], count=2)
    add('assign-65', 'assignBalancedRegions', points=XYZ + [EXTRA_XYZ], count=2)
    # Default names: cap positions, shuffled and spread over the whole cap, random points and 64 points.
    cap = [[float(v) for v in rest] for label, *rest in MAPPING['labels']['positions_mm']
           if str(label).upper() not in MAPPING['labels']['aliases']]
    picked = rng.sample(range(len(cap)), 63)
    add('names-cap-63', 'nearestCapLabels', points=[cap[i] for i in picked])
    add('names-random-40', 'nearestCapLabels', points=[[rng.uniform(-80, 80), rng.uniform(-110, 90), rng.uniform(-40, 100)]
                                                       for _ in range(40)])
    add('names-crowded-12', 'nearestCapLabels', points=[[XYZ[0][0] + 0.5 * i, XYZ[0][1], XYZ[0][2]] for i in range(12)])
    for k, idx in SUBSETS.items():
        add(f'names-default-{k}', 'defaultElectrodeNames', points=[XYZ[i] for i in idx])
    add('names-default-64', 'defaultElectrodeNames', points=XYZ)
    add('names-bad', 'nearestCapLabels', points=[[0, 0]])
    return cases


def _python(case: dict[str, Any], surface: Any) -> dict[str, Any]:
    op = case['op']
    options = case.get('options', {})
    calls: dict[str, Callable[[], Any]] = {
        'validateDesign': lambda: jsjson.stringify(validate_design(case['input']), indent=2),
        'parseDesign': lambda: jsjson.stringify(parse_design(case['text'], case['name']), indent=2),
        'parseElectrodeLabels': lambda: jsjson.stringify(
            parse_electrode_labels(case['file'], region_count=options.get('regionCount')), indent=2),
        'parseBIDSElectrodes': lambda: jsjson.stringify(parse_bids_electrodes(
            case['files'], surface if case.get('withSurface') else None, region_count=options.get('regionCount')), indent=2),
        'parseMontageFile': lambda: jsjson.stringify(parse_montage_file(
            case['file'], surface, unit=options.get('unit'), region_count=options.get('regionCount')), indent=2),
        'exportBIDSElectrodes': lambda: export_bids_electrodes(case['design']),
        'exportMneElc': lambda: export_mne_elc(case['design']),
        'exportEeglabSfp': lambda: export_eeglab_sfp(case['design']),
        'assignBalancedRegions': lambda: assign_balanced_regions(case['points'], case['count']),
        'nearestCapLabels': lambda: nearest_cap_labels(case['points']),
        'defaultElectrodeNames': lambda: default_electrode_names(case['points']),
    }
    try:
        return {'id': case['id'], 'ok': True, 'value': calls[op]()}
    except ValueError as error:
        return {'id': case['id'], 'ok': False, 'message': str(error)}


@pytest.fixture(scope='module')
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    cases = _cases()
    node = {row['id']: row for row in run_node_driver(COORDINATES_DRIVER, {'cases': cases},
                                                      tmp_path_factory.mktemp('k-coordinates'))['results']}
    surface = verified_surface()
    return {case['id']: (_python(case, surface), node[case['id']]) for case in cases}


@needs_node
def test_every_k_point_case_matches_the_typescript_mirror(outcomes) -> None:
    for case_id, (python, node) in outcomes.items():
        assert python == node, case_id


@needs_node
def test_k_point_files_import_with_their_own_counts_and_regions(outcomes) -> None:
    def value(case_id: str) -> Any:
        python, _ = outcomes[case_id]
        assert python['ok'], (case_id, python)
        return python['value'] if not isinstance(python['value'], str) else jsjson.parse(python['value'])

    for k, idx in SUBSETS.items():
        names = [NAMES[i] for i in idx]
        for case_id in (f'design-{k}', f'csv-{k}', f'labels-{k}', f'bids-{k}-native', f'bids-{k}-mni',
                        f'bids-{k}-captrak', f'elc-{k}', f'sfp-{k}'):
            design = value(case_id)
            assert len(design['xyz_mm']) == len(design['region_indices']) == k, case_id
            assert design['electrode_names'] == names, case_id
        assert value(f'design-{k}-adaptive')['region_indices'] == [0, 0] + [1] * (k - 2)
        # Without a region column, regions are balanced over the K points, at least 2 in each.
        for case_id, count in ((f'labels-{k}-names-4', 4), (f'bids-{k}-native-regions-3', 3), (f'sfp-{k}', 3)):
            regions = value(case_id)['region_indices']
            assert sorted((regions.count(r) for r in range(count)), reverse=True) == region_sizes(count, k), case_id
        # An Ernie-native or .elc export reads back unchanged.
        assert value(f'bids-{k}-native')['xyz_mm'] == value(f'design-{k}')['xyz_mm']
        assert value(f'elc-{k}')['xyz_mm'] == value(f'design-{k}')['xyz_mm']
        assert value(f'elc-{k}')['source_metadata']['conversion'] is None
        # Registered head-frame coordinates land near the electrodes they were made from.
        for case_id in (f'bids-{k}-captrak', f'sfp-{k}'):
            design = value(case_id)
            assert design['source_metadata']['conversion']['method'] == 'head-landmarks-surface/1'
            assert max(math.dist(p, XYZ[i]) for p, i in zip(design['xyz_mm'], idx)) < 6, case_id
        # A K design without a source describes its regions as any allocation.
        assert value(f'bids-{k}-export')[2]['text'] == jsjson.stringify(
            {'region': {'Description': SPARSE_REGION_DESCRIPTION}}, indent=2) + '\n'
    assert value('labels-16-names-6')['region_indices'].count(5) >= 2


@needs_node
def test_k_point_refusals_and_the_64_point_messages(outcomes) -> None:
    def message(case_id: str) -> str:
        python, _ = outcomes[case_id]
        assert not python['ok'], (case_id, python)
        return python['message']

    for k in SUBSETS:
        assert message(f'design-{k}-lonely') == '每个区域至少需要2个电极。'
        assert message(f'design-{k}-labels') == f'需要{k}个区域标签，每个电极一个。'
        assert message(f'design-{k}-duplicate') == f'{k}个电极坐标必须互不重复。'
        for case_id in (f'design-{k}-names', f'design-{k}-short-names'):
            assert message(case_id) == f'需要{k}个不重复的电极名称，每个名称最多128个字符且不含控制字符。'
        assert message(f'csv-{k}-duplicate') == f'CSV需要{k}行不重复的电极名称和完整数值。'
        assert message(f'labels-{k}-lonely') == '每个区域至少需要2个电极。'
        assert message(f'labels-{k}-repeat') == '电极名称（含T3/T4/T5/T6的现名）不能重复。'
        assert message(f'bids-{k}-captrak-repeat') == '电极名称不能重复。'
        assert message(f'bids-{k}-captrak-bad-row') == \
            f'坐标导入需要8–64个电极；文件中有{k}个带坐标的EEG电极，且不接受n/a坐标。'
    for case_id in ('labels-8-names-6', 'bids-8-native-regions-6', 'sfp-8-regions-6'):
        assert message(case_id) == '8个电极不能分为6个区域：每个区域至少需要2个电极。'
    assert outcomes['labels-16-names-6'][0]['ok'] and outcomes['sfp-16-regions-6'][0]['ok']
    assert message('labels-16-alias-repeat') == '电极名称（含T3/T4/T5/T6的现名）不能重复。'
    for case_id in ('design-7', 'design-65'):
        assert message(case_id) == '需要8–64行有限数值坐标，每行包含x、y、z。'
    for case_id in ('csv-7', 'csv-65'):
        assert message(case_id) == 'CSV需要8–64行不重复的电极名称和完整数值。'
    assert message('labels-7') == message('labels-65') == '电极名称文件需要8–64行，每行一个电极名称和一个整数区域。'
    assert message('labels-7-names') == '电极名称文件需要8–64行，每行一个电极名称。'
    assert message('bids-7-native') == 'BIDS坐标文件需要8–64个命名电极和完整数值；文件中有7个电极，且不接受n/a坐标。'
    assert message('bids-65-native') == 'BIDS坐标文件需要8–64个命名电极和完整数值；文件中有65个电极，且不接受n/a坐标。'
    assert message('bids-7-captrak') == '坐标导入需要8–64个电极；文件中有7个带坐标的EEG电极，且不接受n/a坐标。'
    assert message('bids-65-captrak') == '坐标导入需要8–64个电极；文件中有65个带坐标的EEG电极，且不接受n/a坐标。'
    assert message('sfp-7') == '坐标导入需要8–64个电极；文件中有7个电极（不含基准点、参考和地线）。'
    assert message('sfp-65') == '坐标导入需要8–64个电极；文件中有65个电极（不含基准点、参考和地线）。'
    assert message('sfp-repeat') == '电极名称不能重复。'
    assert message('assign-7') == message('assign-65') == '需要8–64个电极。'
    assert message('assign-8-6') == '8个电极不能分为6个区域：每个区域至少需要2个电极。'
    assert message('assign-9-6') == '9个电极不能分为6个区域：每个区域至少需要2个电极。'
    # 64 points keep their messages.
    assert message('design-64-unbalanced') == '每区电极数须均衡分配，总数64。'
    assert message('design-64-duplicate') == '64个电极坐标必须互不重复。'
    assert message('design-64-names') == '需要64个不重复的电极名称，每个名称最多128个字符且不含控制字符。'
    assert message('design-64-bad-row') == '需要64行有限数值坐标，每行包含x、y、z。'
    assert message('csv-64-duplicate') == 'CSV需要64行不重复的电极名称和完整数值。'
    assert message('labels-64-bad-region') == '电极名称文件需要64行，每行一个电极名称和一个整数区域。'
    assert message('bids-64-native-na') == 'BIDS坐标文件需要64个命名电极和完整数值；不接受n/a坐标。'
    assert message('bids-64-captrak-bad-row') == ('固定64点坐标评价导入需要64个电极；文件中有64个带坐标的EEG电极，且不接受n/a坐标'
                                                 '（8–64导方案请使用场景搜索或个体化配准）。')


@needs_node
def test_balanced_regions_of_k_points_have_balanced_sizes_of_at_least_two(outcomes) -> None:
    for k in (8, 9, 12, 16, 63, 64):
        for count in (1, 2, 3, 4, 6):
            python, _ = outcomes[f'assign-{k}-{count}']
            if 2 * count > k:
                assert not python['ok']
                continue
            labels = python['value']
            sizes = sorted((labels.count(r) for r in range(count)), reverse=True)
            assert sizes == region_sizes(count, k) and min(sizes) >= 2, (k, count)
    assert region_sizes(4) == region_sizes(4, 64) == [16, 16, 16, 16]


@needs_node
def test_default_names_are_the_nearest_unused_cap_labels_without_repeats(outcomes) -> None:
    cap = [(str(label), [float(v) for v in rest]) for label, *rest in MAPPING['labels']['positions_mm']
           if str(label).upper() not in MAPPING['labels']['aliases']]
    for case_id in ('names-cap-63', 'names-random-40', 'names-crowded-12', 'names-default-8', 'names-default-16',
                    'names-default-63'):
        python, _ = outcomes[case_id]
        names = python['value']
        assert len(set(names)) == len(names) and all(name in dict(cap) for name in names), case_id
        assert not {'T3', 'T4', 'T5', 'T6'} & set(names)
    # Points placed exactly on cap positions are named by those positions; standard64 subsets by their own names.
    case = next(c for c in _cases() if c['id'] == 'names-cap-63')
    by_position = {tuple(xyz): label for label, xyz in cap}
    assert outcomes['names-cap-63'][0]['value'] == [by_position[tuple(p)] for p in case['points']]
    for k, idx in SUBSETS.items():
        assert outcomes[f'names-default-{k}'][0]['value'] == [NAMES[i] for i in idx]
    # 64 points keep E1 … E64, the names every 64-point export and annotation already uses.
    assert outcomes['names-default-64'][0]['value'] == [f'E{i + 1}' for i in range(64)]
    # Deterministic, and each point of a crowded cluster takes the nearest label still free.
    assert default_electrode_names(XYZ[:16]) == default_electrode_names(XYZ[:16]) == NAMES[:16]
    crowded = outcomes['names-crowded-12'][0]['value']
    assert crowded[0] == NAMES[0]
    assert outcomes['names-bad'][0] == {'id': 'names-bad', 'ok': False, 'message': '需要最多339个有限三维坐标。'}


def test_the_command_line_designs_and_exports_k_point_files(tmp_path: Path, capsys) -> None:
    """``design`` reads an 8-electrode name list and its BIDS, MNE and EEGLAB exports; an imported K design keeps its
    source's region description, so its BIDS export reads back."""
    names = [NAMES[i] for i in SUBSETS[8]]
    labels = tmp_path / 'eight.tsv'
    labels.write_text('name\n' + '\n'.join(names) + '\n', encoding='utf-8')
    design = tmp_path / 'design.json'
    code, _, err = run_python_cli_inproc(['design', str(labels), '--regions', '4', '--out', str(design)], capsys)
    assert code == 0, err
    base = jsjson.parse(design.read_text(encoding='utf-8'))
    assert base['electrode_names'] == names and len(base['xyz_mm']) == 8
    assert sorted((base['region_indices'].count(r) for r in range(4)), reverse=True) == [2, 2, 2, 2]
    code, _, err = run_python_cli_inproc(['design', str(labels), '--regions', '6', '--out', str(tmp_path / 'x.json')], capsys)
    assert code != 0 and '8 electrodes cannot be divided into 6 regions: each region needs at least 2 electrodes.' in err
    for fmt in ('bids', 'mne', 'eeglab'):
        code, _, err = run_python_cli_inproc(['export', str(design), '--format', fmt, '--out-dir', str(tmp_path)], capsys)
        assert code == 0, (fmt, err)
    description = jsjson.parse((tmp_path / 'electrodes.json').read_text(encoding='utf-8'))['region']['Description']
    assert description == base['source_metadata']['region_description']
    back = tmp_path / 'back.json'
    bids = [str(tmp_path / name) for name in ('electrodes.tsv', 'coordsystem.json', 'electrodes.json')]
    code, _, err = run_python_cli_inproc(['design', *bids, '--out', str(back)], capsys)
    assert code == 0, err
    assert {k: v for k, v in jsjson.parse(back.read_text(encoding='utf-8')).items() if k != 'name'} == \
        {k: v for k, v in base.items() if k != 'name'}
    code, _, err = run_python_cli_inproc(['design', str(tmp_path / 'electrodes.elc'), '--regions', '2', '--out', str(back)],
                                         capsys)
    assert code == 0, err
    assert jsjson.parse(back.read_text(encoding='utf-8'))['xyz_mm'] == base['xyz_mm']
    code, _, err = run_python_cli_inproc(['design', str(tmp_path / 'electrodes.sfp'), '--regions', '2', '--unit', 'mm',
                                          '--out', str(back)], capsys)
    assert code == 0, err
    # A K design without a source exports the any-allocation region description.
    bare = tmp_path / 'bare.json'
    bare.write_text(jsjson.stringify({k: v for k, v in base.items() if k not in ('source_metadata', 'electrode_names')}),
                    encoding='utf-8')
    out = tmp_path / 'bare-bids'
    code, _, err = run_python_cli_inproc(['export', str(bare), '--format', 'bids', '--out-dir', str(out)], capsys)
    assert code == 0, err
    assert jsjson.parse((out / 'electrodes.json').read_text(encoding='utf-8'))['region']['Description'] == \
        SPARSE_REGION_DESCRIPTION


def _search_run(indices: list[int], regions: list[int], **request: Any) -> dict[str, Any]:
    return {'schema': 'eeglayoutlab-cli-run/1', 'service': 'radius-search',
            'request': {'region_count': len(set(regions)), 'radius_mm': 35, 'mode': 'preset', **request},
            'result': {'status': 'completed', 'layout': {'xyzMm': [XYZ[i] for i in indices], 'regionIndices': regions}}}


def test_the_command_line_designs_search_runs_of_8_to_63_channels_or_64_balanced_ones(tmp_path: Path, capsys) -> None:
    """``design`` takes a completed search run of 8 to 63 channels or a balanced 64-channel one, as its help and
    docs/command-line.md say; a 64-channel adaptive run, which ``export`` takes, is refused by the 64-point balanced
    rule. A K design from a run has no names, and ``export`` writes ``E1``…``EK`` for it: the nearest 10-05 labels
    are the interface's (docs/coordinate-file-interface.md, "Electrode names")."""
    from eeglayoutlab.cli.science import HELP

    runs = {'k8': _search_run(SUBSETS[8], [0] * 4 + [1] * 4, electrode_count=8, allocation_mode='adaptive'),
            'balanced64': _search_run(list(range(64)), [int(i >= 32) for i in range(64)]),
            'adaptive64': _search_run(list(range(64)), [0] * 40 + [1] * 24, allocation_mode='adaptive')}
    designs = {}
    for name, run in runs.items():
        path = tmp_path / f'{name}.json'
        path.write_text(jsjson.stringify(run), encoding='utf-8')
        out = tmp_path / f'{name}-bids'
        code, _, err = run_python_cli_inproc(['export', str(path), '--format', 'bids', '--out-dir', str(out)], capsys)
        assert code == 0, (name, err)
        code, _, err = run_python_cli_inproc(['design', str(path), '--out', str(tmp_path / f'{name}.design.json')], capsys)
        designs[name] = (code, err)
    assert designs['k8'][0] == 0 and designs['balanced64'][0] == 0
    assert designs['adaptive64'][0] != 0 and 'Distribute the 64 electrodes as evenly as possible across regions.' in designs['adaptive64'][1]
    k8 = jsjson.parse((tmp_path / 'k8.design.json').read_text(encoding='utf-8'))
    assert len(k8['xyz_mm']) == 8 and 'electrode_names' not in k8
    rows = (tmp_path / 'k8-bids' / 'electrodes.tsv').read_text(encoding='utf-8').splitlines()[1:]
    assert [row.split('\t')[0] for row in rows] == [f'E{i + 1}' for i in range(8)]
    assert 'a completed search run of 8–63 channels or of 64 balanced channels' in ' '.join(HELP.split())
    doc = (ROOT / 'docs/command-line.md').read_text(encoding='utf-8')
    assert 'of 8–63 channels or of 64 balanced channels (a 64-channel `adaptive` run is refused' in doc
