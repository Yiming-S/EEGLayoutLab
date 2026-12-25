"""A coordinate that overflows in a BIDS, ``.sfp`` or ``.elc`` file whose points are Ernie's own: refused before the
balanced assignment of regions, which never ends on infinity (``1e400``) and overflows from about ``1e155``. Python
only: the TypeScript importers do not answer such a file, so ``tests/cli/parity/coordinates.mjs`` has no such case.
What answered before answers the same."""
from __future__ import annotations

import math
from typing import Any, Callable

import pytest

from eeglayoutlab.adapters.formats.montage_files import read_montage_file
from eeglayoutlab.adapters.model_data import load_mapping, verified_surface
from eeglayoutlab.core.geometry import registration
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.workflows.coordinates import parse_bids_electrodes, parse_montage_file

MAPPING = load_mapping()
NAMES: list[str] = list(MAPPING['golden']['standard64']['names'])[:16]
XYZ: list[list[float]] = [[float(v) for v in p] for p in MAPPING['golden']['standard64']['xyz_mm']][:16]
LANDMARKS = {'NAS': MAPPING['landmarks']['native_mm']['Nz'], 'LPA': MAPPING['landmarks']['native_mm']['LPA'],
             'RPA': MAPPING['landmarks']['native_mm']['RPA']}
OUT_OF_RANGE = '坐标超出Ernie毫米坐标输入范围，请检查单位和配准。'
NOT_FINITE = '坐标必须是有限的三维数值。'
OVERFLOWS = ('1e400', '-1e400', '1e200', '-1e308')


def _rows(bad: str | None, shift: float = 0.0) -> list[list[str]]:
    rows = [[repr(v + shift) for v in p] for p in XYZ]
    if bad is not None:
        rows[3][0] = bad
    return rows


def _pair(lines: list[str], system: dict[str, Any]) -> list[dict[str, str]]:
    return [{'name': 'electrodes.tsv', 'text': '\n'.join(lines) + '\n'},
            {'name': 'coordsystem.json', 'text': jsjson.stringify(system)}]


def _native(bad: str | None, *, regions: bool = False) -> list[dict[str, str]]:
    system = {'EEGCoordinateSystem': 'Other', 'EEGCoordinateUnits': 'mm',
              'EEGLayoutLabCoordinateSystem': 'ernie_native_mm', 'EEGCoordinateSystemDescription': 'Ernie, mm.'}
    if regions:
        system.update(EEGLayoutLabRegionIndexBase=0, EEGLayoutLabRegionDescription='Regions from zero.')
    return _pair(['name\tx\ty\tz' + ('\tregion' if regions else ''),
                  *('\t'.join([n, *r] + ([str(i % 2)] if regions else [])) for i, (n, r) in enumerate(zip(NAMES, _rows(bad))))],
                 system)


def _head(bad: str | None, shift: float = 0.0) -> list[dict[str, str]]:
    return _pair(['name\tx\ty\tz', *('\t'.join([n, *r]) for n, r in zip(NAMES, _rows(bad, shift)))],
                 {'EEGCoordinateSystem': 'CapTrak', 'EEGCoordinateUnits': 'mm',
                  'AnatomicalLandmarkCoordinates': {k: [v + shift for v in p] for k, p in LANDMARKS.items()}})


def _sfp(bad: str | None, shift: float = 0.0) -> dict[str, str]:
    marks = [[label, *(repr(float(v) + shift) for v in LANDMARKS[k])]
             for label, k in (('FidNz', 'NAS'), ('FidT9', 'LPA'), ('FidT10', 'RPA'))]
    return {'name': 'cap.sfp', 'text': '\n'.join('\t'.join(r) for r in [*marks, *([n, *r] for n, r in zip(NAMES, _rows(bad, shift)))]) + '\n'}


def _elc(bad: str | None) -> dict[str, str]:
    points = [*_rows(bad), *([repr(float(v)) for v in LANDMARKS[k]] for k in ('NAS', 'LPA', 'RPA'))]
    return {'name': 'cap.elc', 'text': '\n'.join(['UnitPosition\tmm', f'NumberPositions=\t{len(points)}', 'Positions',
                                                   *('\t'.join(r) for r in points), 'Labels', *NAMES, 'Nz', 'LPA', 'RPA', ''])}


@pytest.fixture(scope='module')
def surface() -> Any:
    return verified_surface()


# The imports whose points are Ernie's own and get balanced regions: no registration or MNI mapping checks them first.
IMPORTS: dict[str, Callable[[str | None, Any], dict[str, Any]]] = {
    'bids-native': lambda bad, surface: parse_bids_electrodes(_native(bad), None, region_count=2),
    'bids-ernie-landmarks': lambda bad, surface: parse_bids_electrodes(_head(bad), surface, region_count=2),
    'sfp-ernie-landmarks': lambda bad, surface: parse_montage_file(_sfp(bad), surface, unit='mm', region_count=2),
    'elc-ernie-landmarks': lambda bad, surface: parse_montage_file(_elc(bad), surface, region_count=2),
}


@pytest.mark.parametrize('bad', OVERFLOWS)
@pytest.mark.parametrize('importer', sorted(IMPORTS))
def test_an_overflowing_coordinate_is_refused_before_the_regions(importer, bad, surface, monkeypatch) -> None:
    def never(points, count):  # the assignment does not end on infinity: a failure, not a test that hangs
        raise AssertionError('the balanced assignment was reached')

    monkeypatch.setattr(registration, 'assign_balanced_regions', never)
    with pytest.raises(ValueError) as refusal:
        IMPORTS[importer](bad, surface)
    assert str(refusal.value) == OUT_OF_RANGE


@pytest.mark.parametrize('importer', sorted(IMPORTS))
def test_files_that_answered_answer_the_same(importer, surface) -> None:
    design = IMPORTS[importer](None, surface)
    assert design['xyz_mm'] == XYZ and design['electrode_names'] == NAMES
    assert design['region_indices'] == registration.assign_balanced_regions(XYZ, 2)
    assert design['source_metadata']['conversion'] is None
    assert design['source_metadata']['region_assignment'] == {'method': registration.REGION_ASSIGNMENT_METHOD, 'region_count': 2}
    # A large finite coordinate still reaches the assignment and is refused by the design, as before.
    for bad in ('501', '-1e150'):
        with pytest.raises(ValueError) as refusal:
            IMPORTS[importer](bad, surface)
        assert str(refusal.value) == OUT_OF_RANGE


def test_the_refusals_that_came_first_still_do(surface) -> None:
    def message(call: Callable[[], Any]) -> str:
        with pytest.raises(ValueError) as refusal:
            call()
        return str(refusal.value)

    # A registration and the MNI mapping refuse infinity themselves; a file's own regions leave it to the design.
    assert message(lambda: parse_bids_electrodes(_head('1e400', 3.0), surface, region_count=2)) == NOT_FINITE
    assert message(lambda: parse_montage_file(_sfp('1e400', 3.0), surface, unit='mm', region_count=2)) == NOT_FINITE
    mni = _pair(_head('1e400')[0]['text'].rstrip('\n').split('\n'), {'EEGCoordinateSystem': 'MNI152NLin6Asym', 'EEGCoordinateUnits': 'mm'})
    assert message(lambda: parse_bids_electrodes(mni, surface, region_count=2)) == NOT_FINITE
    assert message(lambda: parse_bids_electrodes(_native('1e400', regions=True), None)) == '需要16行有限数值坐标，每行包含x、y、z。'
    assert message(lambda: parse_bids_electrodes(_native('1e400'), None)) == (
        'electrodes.tsv须包含name、x、y、z和明确分配的region列；没有region列时请选择区域数，由软件按空间位置均衡分区。')
    # Reading a file alone refuses nothing new: the number is the file's.
    assert read_montage_file(_sfp('1e400'))['points'][3][0] == math.inf
    registered = parse_bids_electrodes(_head(None, 3.0), surface, region_count=2)
    assert registered['source_metadata']['conversion']['method'] == registration.HEAD_REGISTRATION_METHOD


@pytest.mark.parametrize('bad', (math.inf, -math.inf, math.nan, 1e200))
def test_the_assignment_itself_refuses_such_points(bad, monkeypatch) -> None:
    # Every caller passes here, the points of a coordinate-format plugin after their unit's scale among them.
    monkeypatch.setattr(registration, 'assign_balanced_regions', lambda points, count: pytest.fail('reached'))
    points = [list(p) for p in XYZ]
    points[3][0] = bad
    with pytest.raises(ValueError) as refusal:
        registration.imported_regions(points, None, 2)
    assert str(refusal.value) == OUT_OF_RANGE
    assert registration.imported_regions(points, [i % 2 for i in range(16)], None)['region_assignment'] == {'method': 'file'}
