"""Electrode coordinates in three parts: the formats, the geometry, and the use cases on a root.

``eeglayoutlab.adapters.formats`` reads and writes BIDS pairs, label lists, ``.elc``/``.sfp`` montages and design
files; ``eeglayoutlab.core.geometry`` holds the rule of a design, the names of the cap and the registration of head
points; both take the parsed Ernie-MNI mapping as a value. ``eeglayoutlab.workflows.coordinates`` gives them the
mapping of a root, read when it is first needed. The four modules of ``core`` that gave these names before
(``bids``, ``montage``, ``design_file``, ``head_registration``) left in phase 4 (plan, slice 7, decision 6): every
name they gave is defined in one of the three parts.

The interface comparisons (``test_design_export.py``, ``test_k_coordinates.py``) take each name from the part that
defines it; this file checks the parts by their own definitions, on small mappings written here, without a file.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from eeglayoutlab.adapters import model_data
from eeglayoutlab.adapters.formats import bids_electrodes, design_file as design_format, montage_files
from eeglayoutlab.core.geometry import electrode_design, registration
from eeglayoutlab.workflows import coordinates

from .test_package_layers import defined_in

ROOT = Path(__file__).resolve().parents[2]
NOWHERE = str(ROOT / 'no-such-root')
LANDMARKS = {'Nz': [0.0, 90.0, 1.0], 'LPA': [-70.0, 0.0, 2.0], 'RPA': [70.0, 0.0, 3.0]}
MAPPING = {
    'landmarks': {'native_mm': LANDMARKS},
    'labels': {'aliases': {'T3': 'T7'},
               'positions_mm': [['Cz', 0.0, 0.0, 100.0], ['T3', -80.0, 0.0, 0.0], ['T7', -80.0, 0.0, 0.0], ['Fz', 0.0, 60.0, 80.0]]},
}
POINTS = [[float(index), 2.0 * index, 50.0 - index] for index in range(8)]
LOOSE = {'xyz_mm': POINTS, 'electrode_names': [f'A{index}' for index in range(8)]}  # for ``validate=False``

ON_A_ROOT = {  # the functions that took a root: the part where each lives now, on the mapping
    'nearest_cap_labels': electrode_design, 'default_electrode_names': electrode_design,
    'export_mne_elc': montage_files, 'export_eeglab_sfp': montage_files,
    'parse_montage_file': montage_files, 'parse_bids_electrodes': bids_electrodes,
    'export_bids_electrodes': bids_electrodes, 'parse_electrode_labels': bids_electrodes,
    'ernie_landmarks': registration, 'landmark_similarity': registration,
    'place_on_ernie': registration,
}

MODULE = coordinates
SPECIAL = frozenset({'export_bids_electrodes'})  # it checks the design and reads the mapping itself
INNER = {name: getattr(home, name) for name, home in ON_A_ROOT.items()}  # before any test replaces one


def test_a_function_that_took_a_root_takes_the_mapping_and_the_use_case_takes_the_root():
    assert sorted(ON_A_ROOT) == sorted(coordinates.__all__)
    for name, home in ON_A_ROOT.items():
        inner = inspect.signature(getattr(home, name)).parameters
        outer = inspect.signature(getattr(coordinates, name)).parameters
        assert 'mapping' in inner and 'root' not in inner, name
        assert 'root' in outer and 'mapping' not in outer, name
        assert [key for key in outer if key != 'root'] == [key for key in inner if key != 'mapping'], name
        # The name the old module gave is the use case: the module's own function, not the part's passed on.
        assert defined_in(coordinates, name) and defined_in(home, name), name
        assert getattr(coordinates, name) is not getattr(home, name), name
    # What needed no root is defined in its part, which lists what the old module listed; the constants that came
    # through an old module beside its ``__all__`` are the last entry of a row.
    without_a_root = (
        (electrode_design, ('validate_design', 'scientific_design'),
         ('ELECTRODES', 'MIN_ELECTRODES', 'MIN_REGION_ELECTRODES')),
        (design_format, ('design_csv', 'parse_design'), ()),
        (montage_files, ('read_mne_elc', 'read_eeglab_sfp', 'read_montage_file'), ()),
        (bids_electrodes, ('POSITION_PROVENANCE', 'REGION_DESCRIPTION', 'SPARSE_REGION_DESCRIPTION',
                           'bids_needs_mni_surface', 'export_mni_bids_electrodes'),
         ('COORDINATE_DESCRIPTION', 'HEAD_COLUMNS', 'MNI_DESCRIPTION', 'PAIR_ERROR')),
        (registration, ('LANDMARK_WEIGHT', 'REGION_ASSIGNMENT_METHOD', 'UNIT_MM', 'BALANCED_REGION_DESCRIPTION',
                        'region_sizes', 'assign_balanced_regions', 'similarity_fit', 'register_head_points',
                        'imported_regions'),
         ('MAX_ITERATIONS', 'TOLERANCE_MM')),
    )
    for home, listed, beside in without_a_root:
        for name in (*listed, *beside):
            assert hasattr(home, name) and defined_in(home, name), name
        assert set(listed) <= set(home.__all__), home.__name__
    # All of them: the four old modules listed 6, 6, 8 and 12 names.
    assert len(ON_A_ROOT) + sum(len(listed) for _, listed, _ in without_a_root) == 6 + 6 + 8 + 12


def test_the_mapping_of_a_root_is_read_when_it_is_first_used(monkeypatch):
    absent = model_data.mapping_of(NOWHERE)  # nothing is read, so nothing is missed yet
    with pytest.raises(ValueError, match='repository root does not exist'):
        absent['labels']
    with pytest.raises(ValueError, match='repository root does not exist'):
        len(absent)
    real = model_data.mapping_of(str(ROOT))
    assert real['landmarks'] is model_data.load_mapping(str(ROOT))['landmarks']  # the loader's own object
    reads = []
    monkeypatch.setattr(model_data, 'load_mapping', lambda root=None: reads.append(root) or MAPPING)
    lazy = model_data.mapping_of('R')
    assert reads == []
    assert lazy['labels'] is MAPPING['labels'] and reads == ['R']
    assert list(lazy) == ['landmarks', 'labels'] and len(lazy) == 2 and 'labels' in lazy and 'golden' not in lazy
    assert lazy.get('golden') is None and dict(lazy) == MAPPING and lazy == MAPPING
    assert reads == ['R']  # once
    with pytest.raises(KeyError):
        lazy['golden']
    model_data.mapping_of()['landmarks']
    assert reads == ['R', None]  # no root given is the root in force, the loader's rule


def test_what_was_given_is_checked_before_a_root_that_is_not_there():
    """The order of before: each function met the root where it loaded the mapping, after its own checks."""
    assert coordinates.default_electrode_names([[0.0, 0.0, 0.0]] * 64, root=NOWHERE) == [f'E{i + 1}' for i in range(64)]
    for call in (lambda: coordinates.export_mne_elc({'xyz_mm': []}, root=NOWHERE),
                 lambda: coordinates.export_eeglab_sfp({'xyz_mm': []}, root=NOWHERE),
                 lambda: coordinates.export_bids_electrodes({'xyz_mm': []}, root=NOWHERE),
                 lambda: coordinates.parse_electrode_labels({'name': 'labels.json', 'text': ''}, root=NOWHERE),
                 lambda: coordinates.parse_montage_file({'name': 'x.sfp', 'text': 'A 1 2 3\n'}, None, root=NOWHERE)):
        with pytest.raises(ValueError) as raised:
            call()
        assert 'repository root' not in str(raised.value)
    # With what was given in order, the mapping is asked for and the root is missed.
    for call in (lambda: coordinates.export_mne_elc(LOOSE, root=NOWHERE, validate=False),
                 lambda: coordinates.export_eeglab_sfp(LOOSE, root=NOWHERE, validate=False),
                 lambda: coordinates.export_bids_electrodes(LOOSE, root=NOWHERE, validate=False),
                 lambda: coordinates.nearest_cap_labels(POINTS, root=NOWHERE),
                 lambda: coordinates.default_electrode_names(POINTS, root=NOWHERE),
                 lambda: coordinates.parse_electrode_labels({'name': 'labels.tsv', 'text': 'name\nCz\n'}, root=NOWHERE),
                 lambda: coordinates.ernie_landmarks(NOWHERE),
                 lambda: coordinates.landmark_similarity({'NAS': [0, 9, 0], 'LPA': [-7, 0, 0], 'RPA': [7, 0, 0]}, root=NOWHERE),
                 lambda: coordinates.place_on_ernie(POINTS, {}, None, {'unit': 'mm'}, root=NOWHERE)):
        with pytest.raises(ValueError, match='repository root does not exist'):
            call()
    # The BIDS export read the mapping before it looked at an unchecked design, and still does.
    with pytest.raises(ValueError, match='repository root does not exist'):
        coordinates.export_bids_electrodes('not a design', root=NOWHERE, validate=False)
    with pytest.raises(AttributeError):
        coordinates.export_bids_electrodes('not a design', root=str(ROOT), validate=False)
    # A similarity onto landmarks that were given needs no mapping, so no root.
    lm = {'NAS': [0.0, 9.0, 0.0], 'LPA': [-7.0, 0.0, 0.0], 'RPA': [7.0, 0.0, 0.0]}
    assert coordinates.landmark_similarity(lm, lm, root=NOWHERE)['scale'] == pytest.approx(1.0)


def test_the_names_of_the_cap_are_those_of_the_mapping_given():
    cap = electrode_design.nearest_cap_labels([[0.0, 0.0, 90.0], [0.0, 0.0, 95.0]], mapping=MAPPING)
    assert cap == ['Fz', 'Cz']  # the nearer point takes Cz; the other the next unused label; T3 is an alias, not a label
    assert electrode_design.nearest_cap_labels([[-80.0, 0.0, 0.0]], mapping=MAPPING) == ['T7']
    with pytest.raises(ValueError, match='需要最多3个有限三维坐标'):
        electrode_design.nearest_cap_labels([[0.0, 0.0, 0.0]] * 4, mapping=MAPPING)
    assert electrode_design.default_electrode_names([[0.0, 0.0, 0.0]] * 64, mapping={}) == [f'E{i + 1}' for i in range(64)]
    assert electrode_design.default_electrode_names([[0.0, 0.0, 99.0]], mapping=MAPPING) == ['Cz']
    other = {'labels': {'aliases': {}, 'positions_mm': [['Q1', 0.0, 0.0, 99.0]]}}
    assert electrode_design.default_electrode_names([[0.0, 0.0, 99.0]], mapping=other) == ['Q1']


def test_the_montage_files_carry_the_landmarks_of_the_mapping_given():
    elc = montage_files.export_mne_elc(LOOSE, mapping=MAPPING, validate=False)
    rows = elc['text'].split('\n')
    start = rows.index('Positions')
    assert rows[start - 1] == 'NumberPositions=\t11' and rows[start + 9:start + 12] == ['0\t90\t1', '-70\t0\t2', '70\t0\t3']
    assert rows[rows.index('Labels') + 1:][:11] == [*LOOSE['electrode_names'], 'Nz', 'LPA', 'RPA']
    sfp = montage_files.export_eeglab_sfp(LOOSE, mapping=MAPPING, validate=False)
    assert sfp['text'].split('\n')[:4] == ['FidNz\t0\t90\t1', 'FidT9\t-70\t0\t2', 'FidT10\t70\t0\t3', 'A0\t0\t0\t50']
    # What was written is read back by the reader, which needs no mapping.
    read = montage_files.read_montage_file(sfp)
    assert read['names'] == LOOSE['electrode_names'] and read['points'] == POINTS
    assert read['landmarks'] == {'NAS': LANDMARKS['Nz'], 'LPA': LANDMARKS['LPA'], 'RPA': LANDMARKS['RPA']}


def test_the_registration_takes_the_landmarks_of_the_mapping_or_of_the_surface():
    ernie = registration.ernie_landmarks(MAPPING)
    assert ernie == {'NAS': LANDMARKS['Nz'], 'LPA': LANDMARKS['LPA'], 'RPA': LANDMARKS['RPA']}
    assert ernie['NAS'] is not LANDMARKS['Nz']  # copies: a caller may change them
    lm = {'NAS': [0.0, 9.0, 0.1], 'LPA': [-7.0, 0.0, 0.2], 'RPA': [7.0, 0.0, 0.3]}
    assert registration.landmark_similarity(lm, mapping=MAPPING) == registration.landmark_similarity(lm, ernie)
    assert registration.landmark_similarity(lm, mapping=MAPPING)['scale'] == pytest.approx(10.0, rel=1e-6)
    with pytest.raises(TypeError, match="'to_lm' or 'mapping'"):
        registration.landmark_similarity(lm)
    meta = {'unit': 'mm', 'names': LOOSE['electrode_names']}
    with pytest.raises(TypeError, match="'surface' or 'mapping'"):
        registration.place_on_ernie(POINTS, ernie, None, meta)
    # A file that carries Ernie's landmarks, in millimetres, is in Ernie's frame as it is.
    placed = registration.place_on_ernie(POINTS, ernie, None, meta, mapping=MAPPING)
    assert placed['xyz'] is POINTS and placed['conversion'] is None
    # Other landmarks need the scalp; so do Ernie's in another unit.
    for landmarks, unit in ((lm, 'mm'), (ernie, 'cm')):
        with pytest.raises(ValueError, match='头坐标配准需要先读取Ernie头皮数据'):
            registration.place_on_ernie(POINTS, landmarks, None, {**meta, 'unit': unit}, mapping=MAPPING)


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
