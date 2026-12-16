"""The Python interface's surface as plan 0007's slice 3 settled it (S3, S7, S12).

- **S3.** The seven refusal classes the use cases raise are public in ``eeglayoutlab.api`` under their names, each
  the class itself, imported only when it is asked for; two of them renamed (``PluginSelectionError``,
  ``FormatPluginError``), their old names kept as internal aliases. ``CapacityRefusal`` has a ``reason``
  (``CapacityRefusal.REASONS``). ``MissingDataPackage`` and ``NeedsFEM`` survive a pickle, as separate processes need.
- **S7.** A boolean is refused wherever a function of ``api.__all__`` asks for a number, with the exception type the
  function gives a value of the wrong type there.
- **S12.** ``api.__version__`` is what ``eeglayoutlab --version`` prints; it is not in ``__all__`` and not in the
  package's ``__init__``.
- **The whole-surface round of 1.0** (plan 0007, slice 7): NumPy's booleans (a scalar, an array of no dimension) are
  refused as ``True`` is; coordinates are numbers, never text, in every form; an integer no double holds, a landmark
  that is not three finite numbers, a peak that is not a mapping and a ``baseline_floor`` outside 0 to 1 are
  ``ValueError``; a plugin outside the bounds of every plugin is ``PluginSelectionError`` ``bounds``, as on the command
  line; a run of another shape or of an unknown schema is refused by ``rank_results`` and ``export_coordinates`` as
  its file is; a root that is a file is refused, and an empty one is the default root.

What importing the module loads and sets, the names resolved included, is ``tests/test_api.py``'s first test.
"""
from __future__ import annotations

import importlib
import json
import pickle
from pathlib import Path

import numpy as np
import pytest

import eeglayoutlab
from eeglayoutlab import api

ROOT = Path(__file__).resolve().parents[1]
PRIOR_SUMMARIES = ROOT / 'tests/regression/prior-summaries'

REFUSALS = {
    'PluginSelectionError': 'eeglayoutlab.jobs.extensions',
    'FormatPluginError': 'eeglayoutlab.jobs.formats',
    'PluginRunError': 'eeglayoutlab.adapters.extensions.running',
    'FormatRunError': 'eeglayoutlab.adapters.extensions.formats',
    'MappedLayoutRefusal': 'eeglayoutlab.workflows.design_evaluation',
    'HeadSearchRefusal': 'eeglayoutlab.workflows.head_search',
    'CapacityRefusal': 'eeglayoutlab.jobs.radius_capacity',
}


# --- S3: the refusal classes ------------------------------------------------------------------------------------

@pytest.mark.parametrize('name', sorted(REFUSALS))
def test_each_refusal_class_is_public_as_itself(name):
    assert name in api.__all__ and name in dir(api)
    kind = getattr(api, name)
    assert kind is getattr(importlib.import_module(REFUSALS[name]), name)
    assert kind.__name__ == name and kind.__module__ == REFUSALS[name]
    assert issubclass(kind, ValueError)


def test_the_two_renamed_classes_keep_their_old_names_as_aliases():
    from eeglayoutlab.jobs import extensions, formats

    assert extensions.SelectionError is api.PluginSelectionError
    assert formats.FormatError is api.FormatPluginError
    assert issubclass(api.FormatRunError, api.PluginRunError)
    assert issubclass(api.NeedsFEM, api.MissingDataPackage) and issubclass(api.MissingDataPackage, RuntimeError)
    with pytest.raises(AttributeError):
        api.SelectionError  # noqa: B018 - only the public names resolve
    with pytest.raises(AttributeError):
        api.FormatError  # noqa: B018


def test_the_refusal_classes_carry_their_attributes():
    selection = api.PluginSelectionError('missing', 'metrics:s8.spread', 'api', 'given')
    assert (selection.reason, selection.key, selection.detail) == ('missing', 'metrics:s8.spread', 'given')
    plugin_format = api.FormatPluginError('not_a_reader', 'coordinate_formats:fx.names')
    assert (plugin_format.reason, plugin_format.key) == ('not_a_reader', 'coordinate_formats:fx.names')
    run = api.FormatRunError('invalid_points', 'coordinate_formats:fx.names', 'x')
    assert (run.reason, run.key, run.detail) == ('invalid_points', 'coordinate_formats:fx.names', 'x')
    refusal = api.HeadSearchRefusal({'code': 'head_region_capacity', 'site': 'PL', 'kept': 3})
    assert refusal.event == {'code': 'head_region_capacity', 'site': 'PL', 'kept': 3}


def capacity_table(lower: int, upper: int) -> dict:
    """A table whose sites hold ``lower`` and ``upper`` electrodes at 35 mm and every spacing (``assess`` reads only
    ``radii_mm`` and ``sites``; ``read_table`` checks the rest)."""
    cell = {'lower': [lower], 'upper': [upper]}
    return {'radii_mm': [35], 'sites': {site: {str(s): cell for s in (6, 8, 10, 12)}
                                        for site in ('PL', 'PR', 'whole_surface')}}


def search(**members) -> dict:
    return {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR'], 'min_spacing_mm': 10,
            **members}


CAPACITY_CASES = [
    # One region of a preset mask over its upper bound.
    (search(), capacity_table(0, 1), 'region_capacity', ('region_message', 10, 35, 'PL', 1, 32)),
    # Each region of a free mode, the mode's own bound.
    (search(mode='whole_surface', mask_codes=None), capacity_table(0, 1), 'each_region_capacity',
     ('each_region_message', 10, 35, 1, 32)),
    # Adaptive: a region below the four electrodes it needs is still a region's refusal.
    (search(allocation_mode='adaptive'), capacity_table(0, 3), 'region_capacity',
     ('region_message', 10, 35, 'PL', 3, 4)),
    # Adaptive: the regions together hold fewer than the electrodes.
    (search(allocation_mode='adaptive'), capacity_table(0, 20), 'total_capacity', ('total_message', 10, 35, 40, 64)),
]


@pytest.mark.parametrize('request_, table, reason, message', CAPACITY_CASES)
def test_a_capacity_refusal_names_its_reason(request_, table, reason, message):
    from eeglayoutlab.jobs import radius_capacity

    request_ = {name: value for name, value in request_.items() if value is not None}
    assert api.CapacityRefusal.REASONS == ('region_capacity', 'each_region_capacity', 'total_capacity')
    with pytest.raises(api.CapacityRefusal) as caught:
        radius_capacity.check(request_, table)
    refusal = caught.value
    text = getattr(radius_capacity, message[0])(*message[1:])
    assert refusal.reason == reason and refusal.reason in api.CapacityRefusal.REASONS
    assert refusal.message == str(refusal) == text and refusal.status == 400
    # The endpoint's body is as it was: the reason is the exception's, not a member of the answer.
    answer = radius_capacity.assess(request_, table)
    assert answer['verdict'] == 'refused' and answer['message'] == text and 'reason' not in answer
    again = pickle.loads(pickle.dumps(refusal))
    assert type(again) is api.CapacityRefusal
    assert (again.reason, again.message, str(again)) == (reason, text, text)


@pytest.mark.parametrize('kind', ['MissingDataPackage', 'NeedsFEM'])
def test_a_missing_package_survives_a_pickle(kind):
    error = getattr(api, kind)('scalp-node-table', 'The data package scalp-node-table is not installed.')
    again = pickle.loads(pickle.dumps(error))
    assert type(again) is type(error)
    assert again.package == 'scalp-node-table'
    assert str(again) == 'The data package scalp-node-table is not installed.' and again.args == error.args


@pytest.mark.parametrize('kind', ['PluginSelectionError', 'FormatPluginError'])
def test_a_plugin_refusal_survives_a_pickle(kind):
    """The two refusal classes outside every closure keep their class, attributes and message through a pickle; the
    four in closure modules wait for a slice that moves their keys anyway (``docs/python-api.md``)."""
    if kind == 'PluginSelectionError':
        error = api.PluginSelectionError('disabled', 'metrics:a.b', 'api', 'detail')
        members = ('reason', 'key', 'role', 'detail')
    else:
        error = api.FormatPluginError('not_a_reader', 'coordinate_formats:a.b')
        members = ('reason', 'key')
    again = pickle.loads(pickle.dumps(error))
    assert type(again) is type(error) and str(again) == str(error) and again.args == error.args
    assert [getattr(again, name) for name in members] == [getattr(error, name) for name in members]


# --- S12: __version__ -------------------------------------------------------------------------------------------

def test_the_version_is_what_the_command_line_prints(capsys):
    from eeglayoutlab.cli.main import main

    assert main(['--version']) == 0
    assert capsys.readouterr().out == f'eeglayoutlab {api.__version__}\n'
    assert isinstance(api.__version__, str) and api.__version__
    assert '__version__' not in api.__all__
    assert '__version__' not in vars(eeglayoutlab)


# --- S7: booleans are no numbers --------------------------------------------------------------------------------

SIXTEEN = [[float(10 * i), float(20 * (i % 4)), 50.5] for i in range(16)]
REGIONS = [0] * 8 + [1] * 8
NINE = [[-2.9, 11.7, 4.0], [3.2, 11.9, 3.7], [-6.7, 1.4, 10.5], [0.2, 1.3, 13.6], [7.1, 1.2, 9.8],
        [-3.4, -9.2, 3.4], [2.7, -9.2, 3.1], [-8.3, 0.8, 2.8], [8.3, 0.7, 2.2]]
LANDMARKS = {'NAS': [0.0, 11.3, 0.0], 'LPA': [-8.2, 0.0, 0.0], 'RPA': [8.2, 0.0, 0.0]}
PEAKS = [{'mni_mm': [40, -20, 50], 'stat': 6, 'fwhm_mm': 12}]
WHOLE = {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}


def design(**members) -> dict:
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
            'xyz_mm': SIXTEEN, 'region_indices': REGIONS, **members}


def flipped(points: list, row: int, column: int, to: object = True) -> list:
    return [[to if (i, j) == (row, column) else value for j, value in enumerate(point)]
            for i, point in enumerate(points)]


def with_volume(keywords: dict) -> dict:
    """``keywords`` with ``volume`` 'volume' replaced by a valid statistical map's bytes."""
    if keywords.get('volume') != 'volume':
        return keywords
    from eeglayoutlab.adapters.formats.nifti import build_synthetic_fmri_nifti

    return {**keywords, 'volume': build_synthetic_fmri_nifti(PEAKS)}


@pytest.fixture
def empty_root(tmp_path, monkeypatch) -> str:
    """A root that holds no code and no data, with an empty data directory: a request that passes its checks is
    refused for the package ``base`` before anything is computed."""
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(tmp_path / 'data'))
    (tmp_path / 'root').mkdir()
    return str(tmp_path / 'root')


# (function, keywords, the exception, a word of its message). Each was taken as 1 or 0 before (S7).
COERCED = [
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': [True] * 8 + [False] * 8}, TypeError, 'region_indices'),
    ('evaluate_design', {'xyz_mm': flipped(SIXTEEN, 3, 2), 'region_indices': REGIONS}, TypeError, 'xyz_mm'),
    ('evaluate_design', {'design': design(region_indices=[0] * 7 + [True] + [1] * 8)}, ValueError, 'region_indices'),
    ('evaluate_design', {'design': design(xyz_mm=flipped(SIXTEEN, 0, 0))}, ValueError, 'xyz_mm'),
    ('search_layout', {**WHOLE, 'seed_index': False}, ValueError, 'seed_index'),
    ('summarize_recording', {'path': 'missing.vhdr', 'epoch_s': True}, ValueError, 'epoch_s must be'),
    ('summarize_recording', {'path': 'missing.vhdr', 'band_hz': (True, 40)}, ValueError, 'band_hz must be'),
    ('place_on_ernie', {'xyz': flipped(NINE, 2, 1), 'landmarks': LANDMARKS, 'unit': 'cm'}, TypeError, 'xyz'),
    ('place_on_ernie', {'xyz': NINE, 'landmarks': {**LANDMARKS, 'NAS': [0.0, 11.3, False]}, 'unit': 'cm'},
     TypeError, 'landmarks'),
    ('project_fmri_peaks', {'peaks': PEAKS, 'baseline_floor': True}, ValueError, 'baseline_floor'),
    ('project_fmri_peaks', {'peaks': [{'mni_mm': [40, True, 50]}]}, ValueError, 'mni_mm'),
    ('project_fmri_peaks', {'peaks': [{**PEAKS[0], 'stat': True}]}, ValueError, 'stat'),
    ('project_fmri_peaks', {'peaks': [{**PEAKS[0], 'fwhm_mm': False}]}, ValueError, 'fwhm_mm'),
    ('project_fmri_volume', {'volume': 'volume', 'stat_threshold': True}, ValueError, 'stat_threshold'),
]

# Booleans the functions refused already, by their own checks; kept here so that every number is covered.
REFUSED_BEFORE = [
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': REGIONS, 'radius_mm': True}, ValueError),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': REGIONS, 'seed': False}, ValueError),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': REGIONS, 'min_spacing_mm': True}, ValueError),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': REGIONS, 'min_spacing_mm': False}, ValueError),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': REGIONS,
                         'noise_model': {'kind': 'spatial', 'rho': True, 'length_mm': 20}}, ValueError),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': REGIONS,
                         'data_prior': {'region_gain': [1.0] * 7, 'rho': True, 'length_mm': 20}}, ValueError),
    ('search_layout', {**WHOLE, 'region_count': True}, ValueError),
    ('search_layout', {**WHOLE, 'radius_mm': True}, ValueError),
    ('search_layout', {**WHOLE, 'electrode_count': True}, ValueError),
    ('search_layout', {**WHOLE, 'min_spacing_mm': True}, ValueError),
    ('search_layout', {**WHOLE, 'seed_index': True}, ValueError),
    ('search_layout', {**WHOLE, 'time_limit_seconds': True}, ValueError),
    ('read_coordinates', {'files': 'missing.tsv', 'region_count': True}, ValueError),
    ('export_coordinates', {'layout': design(xyz_mm=flipped(SIXTEEN, 0, 0)), 'format': 'bids'}, ValueError),
    ('project_fmri_peaks', {'peaks': PEAKS, 'rho': True}, ValueError),
    ('project_fmri_peaks', {'peaks': PEAKS, 'length_mm': True}, ValueError),
    ('project_fmri_volume', {'volume': 'volume', 'rho': True}, ValueError),
    ('select_channels', {'training': str(PRIOR_SUMMARIES), 'draws': True}, ValueError),
    ('select_channels', {'training': str(PRIOR_SUMMARIES), 'seed': True}, ValueError),
    ('select_channels', {'training': str(PRIOR_SUMMARIES), 'counts': [True]}, ValueError),
]


@pytest.mark.parametrize('function, keywords, kind, word', COERCED)
def test_a_boolean_given_for_a_number_is_refused(function, keywords, kind, word, empty_root):
    keywords = {**with_volume(keywords),
                **({'root': empty_root} if function in ('evaluate_design', 'search_layout') else {})}
    with pytest.raises(kind) as caught:
        getattr(api, function)(**keywords)
    assert type(caught.value) is kind and word in str(caught.value), caught.value


@pytest.mark.parametrize('function, keywords, kind', REFUSED_BEFORE)
def test_booleans_the_functions_refused_already_stay_refused(function, keywords, kind, empty_root):
    keywords = {**with_volume(keywords),
                **({'root': empty_root} if function in ('evaluate_design', 'search_layout') else {})}
    with pytest.raises(kind) as caught:
        getattr(api, function)(**keywords)
    assert type(caught.value) is kind, caught.value


@pytest.mark.parametrize('peak, index, shown', [
    ({'fwhm_mm': 0}, 1, 'fwhm_mm is 0.0'), ({'fwhm_mm': 1}, 2, 'fwhm_mm is 1.0'),
    ({'fwhm_mm': 120.5}, 1, 'fwhm_mm is 120.5'), ({'fwhm_mm': -12}, 1, 'fwhm_mm is -12.0'),
    ({'fwhm_mm': float('nan')}, 1, 'fwhm_mm is nan'), ({'stat': float('inf')}, 1, 'stat is inf'),
    ({'mni_mm': [40, float('nan'), 50]}, 1, r'mni_mm is \[40.0, nan, 50.0\]'),
])
def test_a_peak_a_table_would_refuse_is_refused_as_a_mapping(peak, index, shown, empty_root):
    """Plan 0007, slice 6: a kernel of 0 divided by zero, and other kernels and numbers a peak table refuses gave a
    prior; each is refused, naming its peak and the value."""
    peaks = [{**PEAKS[0], **peak}] if index == 1 else [PEAKS[0], {**PEAKS[0], **peak}]
    with pytest.raises(ValueError, match=f'^peak {index}: {shown}; mni_mm and stat must be finite and fwhm_mm above 1'):
        api.project_fmri_peaks(peaks, root=empty_root)


def test_a_kernel_of_120_mm_the_largest_a_table_takes_is_taken():
    assert api.project_fmri_peaks([{**PEAKS[0], 'fwhm_mm': 120}], root=ROOT)['summary']['peak_count'] == 1


# --- The whole-surface round of 1.0 (plan 0007, slice 7) ----------------------------------------------------------

def run_api(function: str, keywords: dict, root: str):
    """``function`` of the API with ``keywords``; an evaluation and a search on ``root``, which holds no data."""
    keywords = {**with_volume(keywords),
                **({'root': root} if function in ('evaluate_design', 'search_layout') else {})}
    return getattr(api, function)(**keywords)


# (function, keywords, the exception, a word of its message): a boolean of NumPy's, a scalar or an array of no
# dimension, is refused as ``True`` is (T6, T22). Each was taken as 1 or 0, or gave another exception, before.
NUMPY_BOOLEANS = [
    ('read_coordinates', {'files': 'missing.tsv', 'region_count': np.bool_(True)}, ValueError, 'region_count'),
    ('read_coordinates', {'files': 'missing.tsv', 'region_count': np.array(True)}, ValueError, 'region_count'),
    ('evaluate_design', {'xyz_mm': flipped(SIXTEEN, 0, 0, np.array(True)), 'region_indices': REGIONS}, TypeError,
     'xyz_mm'),
    ('evaluate_design', {'design': design(xyz_mm=flipped(SIXTEEN, 0, 0, np.array(True)))}, ValueError, 'xyz_mm'),
    ('evaluate_design', {'design': design(region_indices=[np.array(False), *REGIONS[1:]])}, ValueError,
     'region_indices'),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'seed': np.True_}, ValueError, 'seed'),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'radius_mm': np.array(True)}, ValueError, 'radius_mm'),
    ('evaluate_design', {'xyz_mm': SIXTEEN, 'min_spacing_mm': np.True_}, ValueError, 'min_spacing_mm'),
    ('search_layout', {**WHOLE, 'seed_index': np.array(False)}, ValueError, 'seed_index'),
    ('search_layout', {**WHOLE, 'region_count': np.array(True)}, ValueError, 'region_count'),
    ('search_layout', {**WHOLE, 'electrode_count': np.True_}, ValueError, 'electrode_count'),
    ('place_on_ernie', {'xyz': flipped(NINE, 2, 1, np.array(True)), 'landmarks': LANDMARKS, 'unit': 'cm'},
     TypeError, 'xyz'),
    ('place_on_ernie', {'xyz': NINE, 'landmarks': {**LANDMARKS, 'LPA': [-8.2, np.array(False), 0.0]}, 'unit': 'cm'},
     TypeError, 'landmarks'),
    ('project_fmri_peaks', {'peaks': PEAKS, 'baseline_floor': np.array(True)}, ValueError, 'baseline_floor'),
    ('project_fmri_peaks', {'peaks': PEAKS, 'baseline_floor': np.True_}, ValueError, 'baseline_floor'),
    ('project_fmri_peaks', {'peaks': [{**PEAKS[0], 'stat': np.array(True)}]}, ValueError, 'stat'),
    ('summarize_recording', {'path': 'missing.vhdr', 'epoch_s': np.True_}, ValueError, 'epoch_s'),
    ('summarize_recording', {'path': 'missing.vhdr', 'band_hz': (np.True_, 40)}, ValueError, 'band_hz'),
]


@pytest.mark.parametrize('function, keywords, kind, word', NUMPY_BOOLEANS)
def test_a_numpy_boolean_given_for_a_number_is_refused_as_a_boolean_is(function, keywords, kind, word, empty_root):
    with pytest.raises(kind) as caught:
        run_api(function, keywords, empty_root)
    assert type(caught.value) is kind and word in str(caught.value), caught.value


HUGE = 10 ** 400

# (function, keywords, a word of the message): an integer that no double holds (T11).
TOO_LARGE = [
    ('evaluate_design', {'xyz_mm': [[HUGE, 0.0, 50.5], *SIXTEEN[1:]], 'region_indices': REGIONS}, 'xyz_mm'),
    ('place_on_ernie', {'xyz': [[HUGE, 11.7, 4.0], *NINE[1:]], 'landmarks': LANDMARKS, 'unit': 'cm'}, 'xyz'),
    ('place_on_ernie', {'xyz': NINE, 'landmarks': {**LANDMARKS, 'RPA': [HUGE, 0.0, 0.0]}, 'unit': 'cm'}, 'RPA'),
    ('select_channels', {'training': [], 'draws': HUGE}, 'draws'),
    ('select_channels', {'training': [], 'seed': HUGE}, 'seed'),
    ('select_channels', {'training': [], 'counts': [4, HUGE]}, 'counts'),
    ('project_fmri_peaks', {'peaks': PEAKS, 'rho': HUGE}, 'rho'),
    ('project_fmri_peaks', {'peaks': PEAKS, 'baseline_floor': HUGE}, 'baseline_floor'),
    ('project_fmri_volume', {'volume': 'volume', 'rho': HUGE}, 'rho'),
]


@pytest.mark.parametrize('function, keywords, word', TOO_LARGE)
def test_an_integer_no_double_holds_is_a_value_error_naming_its_argument(function, keywords, word, empty_root):
    with pytest.raises(ValueError, match=word):
        run_api(function, keywords, empty_root)


# (function, keywords, a word of the message): a coordinate written as text, which the command line refuses (T21).
TEXT = [
    ('evaluate_design', {'xyz_mm': [[' 12 ', 0.0, 50.5], *SIXTEEN[1:]], 'region_indices': REGIONS}, 'xyz_mm'),
    ('evaluate_design', {'xyz_mm': [['１２', 0.0, 50.5], *SIXTEEN[1:]], 'region_indices': REGIONS}, 'xyz_mm'),
    ('evaluate_design', {'design': design(xyz_mm=[['0.0', 0.0, 50.5], *SIXTEEN[1:]])}, 'xyz_mm'),
    ('place_on_ernie', {'xyz': [['-2.9', 11.7, 4.0], *NINE[1:]], 'landmarks': LANDMARKS, 'unit': 'cm'}, 'xyz'),
    ('place_on_ernie', {'xyz': NINE, 'landmarks': {**LANDMARKS, 'NAS': ['0', 11.3, 0.0]}, 'unit': 'cm'}, 'NAS'),
]


@pytest.mark.parametrize('function, keywords, word', TEXT)
def test_a_coordinate_given_as_text_is_refused(function, keywords, word, empty_root):
    with pytest.raises(ValueError, match=word) as caught:
        run_api(function, keywords, empty_root)
    assert type(caught.value) is ValueError


@pytest.mark.parametrize('member, value', [
    ('region_indices', [True, *REGIONS[1:]]),
    ('xyz_mm', flipped(SIXTEEN, 4, 1)),
    ('xyz_mm', [['0.0', 0.0, 50.5], *SIXTEEN[1:]]),
])
def test_a_design_file_is_held_to_the_checks_of_a_mapping(member, value, tmp_path, empty_root):
    """A boolean (T24) or text (T21) in a design file was computed: ``true`` as region 1."""
    path = tmp_path / 'design.json'
    path.write_text(json.dumps(design(**{member: value})), encoding='utf-8')
    for given in (path, str(path)):
        with pytest.raises(ValueError, match=member) as caught:
            api.evaluate_design(given, root=empty_root)
        assert type(caught.value) is ValueError


@pytest.mark.parametrize('floor', [float('nan'), float('inf'), float('-inf'), -0.01, 1.01, -1, 2, '0.5', '', [0.5]])
def test_a_baseline_floor_that_is_no_number_from_0_to_1_is_refused(floor, empty_root):
    """T23: NaN, an infinity or a number outside 0 to 1 gave a prior (NaN and infinities every gain 0.1, -1 the
    active region the lowest), and so did text."""
    with pytest.raises(ValueError, match='baseline_floor'):
        api.project_fmri_peaks(PEAKS, baseline_floor=floor, root=empty_root)


def test_a_baseline_floor_from_0_to_1_gives_a_prior_an_evaluation_takes():
    """0 and 1 are the ends: a region without activation keeps no gain of its own at 0 (the gains' lower limit, 0.1,
    holds it) and every region the same at 1."""
    for floor in (0, 0.0, 0.2, 1, 1.0, np.float64(0.5)):
        prior = api.project_fmri_peaks(PEAKS, baseline_floor=floor, root=ROOT)['prior']
        assert api._data_prior(prior) == prior, floor
    assert api.project_fmri_peaks(PEAKS, baseline_floor=1, root=ROOT)['prior']['region_gain'] == [1] * 7


@pytest.mark.parametrize('mark, value', [
    ('NAS', [0.0, 11.3]), ('LPA', []), ('RPA', [8.2, 0.0, 0.0, 1.0]), ('NAS', [[0.0], [11.3], [0.0]]),
    ('LPA', [float('nan'), 0.0, 0.0]), ('RPA', [8.2, float('inf'), 0.0]), ('NAS', 11.3), ('LPA', None),
    ('RPA', 'abc'), ('NAS', np.array([[0.0], [11.3], [0.0]])), ('LPA', np.array(1.5)),
])
def test_a_landmark_that_is_not_three_finite_numbers_is_refused_naming_it(mark, value):
    """T26: fewer than three values raised ``IndexError``, and a fourth was dropped."""
    with pytest.raises(ValueError, match=mark) as caught:
        api.place_on_ernie(NINE, {**LANDMARKS, mark: value}, unit='cm')
    assert type(caught.value) is ValueError


@pytest.mark.parametrize('peaks', [[5], [None], [PEAKS[0], 'peak'], b'x,y,z\n40,-20,50\n',
                                   bytearray(b'40,-20,50\n'), PEAKS[0], 5])
def test_peaks_that_are_not_mappings_are_refused(peaks, empty_root):
    """T29: each raised ``AttributeError`` (or ``TypeError``)."""
    with pytest.raises(ValueError, match='peak') as caught:
        api.project_fmri_peaks(peaks, root=empty_root)
    assert type(caught.value) is ValueError


def test_peaks_of_any_sequence_or_iterable_of_mappings_give_one_prior():
    expected = api.project_fmri_peaks(PEAKS, root=ROOT)
    assert api.project_fmri_peaks(tuple(PEAKS), root=ROOT) == expected
    assert api.project_fmri_peaks((peak for peak in PEAKS), root=ROOT) == expected


# --- A plugin outside the bounds of every plugin (T8) ---

METRIC = {'id': 'qa.count', 'options': {}}
NOISE = {'kind': 'plugin', 'id': 'qa.noise'}
PRIOR = {'region_gain': [1.0] * 7, 'rho': 0.25, 'length_mm': 20}

BOUNDS = [
    ({'extension_metrics': [METRIC], 'action': 'perturb'}, 'metrics:qa.count', 'action'),
    ({'extension_metrics': [METRIC], 'robustness': 'standard/1'}, 'metrics:qa.count', 'robustness'),
    ({'extension_metrics': [METRIC], 'head_id': 'ernie_xh'}, 'metrics:qa.count', 'head_id'),
    ({'extension_metrics': [METRIC], 'conductivity_scenario': 'skull_x2'}, 'metrics:qa.count',
     'conductivity_scenario'),
    ({'extension_metrics': [METRIC], 'data_prior': PRIOR}, 'metrics:qa.count', 'data_prior'),
    ({'extension_metrics': [METRIC], 'robustness': True, 'conductivity_scenario': 'skull_x2'}, 'metrics:qa.count',
     'conductivity_scenario'),
    ({'extension_metrics': [{'id': f'qa.m{index}'} for index in range(9)]}, 'metrics:qa.m0', 'extension_metrics'),
    ({'extension_metrics': [{'id': f'qa.m{index}'} for index in range(9)], 'action': 'perturb'}, 'metrics:qa.m0',
     'action'),
    ({'noise_model': NOISE, 'action': 'perturb'}, 'noise_models:qa.noise', 'action'),
    ({'noise_model': NOISE, 'head_id': 'ernie_xh'}, 'noise_models:qa.noise', 'head_id'),
    ({'noise_model': NOISE, 'extension_metrics': [METRIC], 'robustness': True}, 'metrics:qa.count', 'robustness'),
]


@pytest.mark.parametrize('keywords, key, detail', BOUNDS)
def test_a_plugin_outside_the_bounds_of_every_plugin_is_refused_as_the_command_line_refuses_it(keywords, key, detail,
                                                                                                empty_root):
    """The command line's refusal (``cli.run._normalized``) for the same request: ``bounds``, the first plugin in key
    order, the interpreter's role and the member, before any plugin is looked up (none is installed here)."""
    from eeglayoutlab.cli.run import _normalized

    with pytest.raises(api.PluginSelectionError) as caught:
        api.evaluate_design(design(), root=empty_root, **keywords)
    refusal = caught.value
    assert (refusal.reason, refusal.key, refusal.detail) == ('bounds', key, detail)
    with pytest.raises(api.PluginSelectionError) as cli:
        _normalized(api._design_request(design(), **keywords))
    assert (refusal.reason, refusal.key, refusal.role, refusal.detail, str(refusal)) == \
        (cli.value.reason, cli.value.key, cli.value.role, cli.value.detail, str(cli.value))


def test_a_plugin_within_the_bounds_of_every_plugin_goes_on_to_its_selection(empty_root):
    """Evaluate on Ernie, with at most eight metrics: the request is not refused for its bounds, and the selection
    looks the plugins up (none is installed in this interpreter: ``missing``)."""
    for keywords in ({'extension_metrics': [{'id': f'qa.m{index}'} for index in range(8)]},
                     {'noise_model': {**NOISE, 'options': {'scale': 2}}, 'extension_metrics': [METRIC]}):
        with pytest.raises(api.PluginSelectionError) as caught:
            api.evaluate_design(design(), root=empty_root, **keywords)
        assert caught.value.reason == 'missing', caught.value


def test_a_plugin_selection_of_another_shape_is_refused_before_its_bounds(empty_root):
    with pytest.raises(ValueError, match='of kind "plugin" must be') as caught:
        api.evaluate_design(design(), noise_model={**NOISE, 'other': 1}, action='perturb', root=empty_root)
    assert type(caught.value) is ValueError
    with pytest.raises(ValueError, match='extension_metrics must be') as caught:
        api.evaluate_design(design(), extension_metrics=[{**METRIC, 'other': 1}], head_id='ernie_xh', root=empty_root)
    assert type(caught.value) is ValueError


# --- Runs of another shape, results of an unknown schema (T19, T13) ---

def evaluation_result(name: str, schema: str = 'design-evaluation/2') -> dict:
    """An ``evaluate_design`` result with what the Pareto report reads."""
    request = {'action': 'evaluate', 'design': design(name=name), 'radius_mm': 6, 'seed': 42}
    return {'schema': schema, 'status': 'completed', 'request': request, 'forward_mode': 'cached_fem',
            'nominal': {'field_relative': 0.9, 'sensitivity_tail': 0.4, 'localization_relative': 0.5, 'p90_mm': 12.5}}


def search_result(**members) -> dict:
    """A completed ``search_layout`` result of 16 electrodes, as the Pareto report and the exports read it."""
    return {'status': 'completed',
            'request': {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface', 'electrode_count': 16},
            'layout': {'xyzMm': SIXTEEN, 'regionIndices': REGIONS},
            'metrics': {'field_relative': 0.85, 'sensitivity_tail': 0.3, 'localization_relative': 0.6, 'p90_mm': 15.0},
            'geometry': {'union_area_cm2': 22.5}, **members}


EVALUATION_REQUEST = {'action': 'evaluate', 'design': design(name='a'), 'radius_mm': 6, 'seed': 42}
SEARCH_RESULT = {'status': 'completed', 'metrics': {'field_relative': 0.9}}


@pytest.mark.parametrize('run', [
    {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'result': SEARCH_RESULT},
    {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'request': {}, 'result': SEARCH_RESULT},
    {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'request': [], 'result': SEARCH_RESULT},
    {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'request': {'region_count': 2},
     'result': SEARCH_RESULT},
    {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'request': {'region_count': '2', 'radius_mm': 30},
     'result': SEARCH_RESULT},
    *[{'schema': 'eeglayoutlab-cli-run/2', 'service': 'design-evaluation', 'request': EVALUATION_REQUEST,
       'result': result} for result in (None, [], {})],
])
def test_a_run_of_another_shape_is_refused_by_rank_results_as_the_command_line_refuses_it(run, tmp_path):
    """T19: a search run without its request, or with one of another shape, raised ``KeyError`` or ``TypeError``;
    ``eeglayoutlab pareto`` refuses it (exit status 2)."""
    path = tmp_path / 'run.json'
    path.write_text(json.dumps(run), encoding='utf-8')
    for results in ([run, run], [path, path]):
        with pytest.raises(ValueError):
            api.rank_results(results)


def test_results_of_the_versions_read_are_ranked():
    report = api.rank_results([evaluation_result('a'), evaluation_result('b', 'design-evaluation/1'),
                               search_result()])
    assert [row['name'] for row in sorted(report['rows'], key=lambda row: row['name'])] == \
        ['a', 'b', 'search 2 regions, 30 mm, whole_surface']


@pytest.mark.parametrize('alien', [
    search_result(schema='eeglayoutlab-cli-run/999'),
    search_result(schema='design-evaluation/2'),
    evaluation_result('a', 'design-evaluation/999'),
    evaluation_result('a', 'design-evaluation/garbage'),
    evaluation_result('a', 'eeglayoutlab-cli-run/999'),
])
def test_a_result_of_an_unknown_schema_is_refused_by_rank_results_as_its_file_is(alien, tmp_path):
    """T13: a mapping whose schema is none of the versions read was ranked as a current result."""
    path = tmp_path / 'alien.json'
    path.write_text(json.dumps(alien), encoding='utf-8')
    for results in ([alien, evaluation_result('b')], [path, path]):
        with pytest.raises(ValueError):
            api.rank_results(results)


def test_a_search_result_without_a_schema_is_exported_as_its_run():
    files = api.export_coordinates(search_result(), 'bids')
    assert [item['name'] for item in files] == ['electrodes.tsv', 'coordsystem.json', 'electrodes.json']


@pytest.mark.parametrize('schema', ['eeglayoutlab-cli-run/999', 'eeglayoutlab-cli-run/garbage', 'design-evaluation/2'])
def test_a_search_result_of_an_unknown_schema_is_refused_by_export_as_its_file_is(schema, tmp_path):
    """T13: a search result that names a schema was relabelled ``eeglayoutlab-cli-run/2`` and exported;
    ``eeglayoutlab export`` refuses its file (exit status 2)."""
    alien = search_result(schema=schema)
    path = tmp_path / 'alien.json'
    path.write_text(json.dumps(alien), encoding='utf-8')
    for layout in (alien, path):
        with pytest.raises(ValueError):
            api.export_coordinates(layout, 'bids')


# --- The root and the head (fmt D7 and D9; T15 of the command line's report) ---

def test_a_root_that_is_a_file_is_refused_as_a_missing_root_is(tmp_path, monkeypatch):
    regular = tmp_path / 'root.txt'
    regular.write_text('', encoding='utf-8')
    with pytest.raises(ValueError, match='does not exist'):
        api.read_coordinates('missing.tsv', root=str(tmp_path / 'missing'))
    for root in (regular, str(regular)):
        with pytest.raises(ValueError, match='not a directory'):
            api.read_coordinates('missing.tsv', root=root)
    monkeypatch.setenv('EEG_REPOSITORY_ROOT', str(regular))
    with pytest.raises(ValueError, match='not a directory'):
        api.read_coordinates('missing.tsv')


def test_an_empty_root_is_the_default_root(tmp_path, monkeypatch, empty_root):
    """As an empty ``--root`` and an empty ``EEG_REPOSITORY_ROOT`` are: never the working directory."""
    (tmp_path / 'elsewhere').mkdir()
    monkeypatch.chdir(tmp_path / 'elsewhere')
    monkeypatch.setenv('EEG_REPOSITORY_ROOT', empty_root)
    assert api._root('') == api._root(None) == empty_root
    with pytest.raises(api.MissingDataPackage):
        api.evaluate_design(design(), root='')


@pytest.mark.parametrize('function, keywords', [
    ('evaluate_design', {'design': design(), 'head_id': ''}),
    ('evaluate_design', {'design': design(), 'head_id': '   '}),
    ('evaluate_design', {'design': design(), 'head_id': 'Ernie XH'}),
    ('search_layout', {**WHOLE, 'head_id': ''}),
    ('search_layout', {**WHOLE, 'objective_mode': 'field', 'design_head_ids': ['', 'ixi002']}),
])
def test_a_head_id_that_names_no_head_is_a_value_error(function, keywords, empty_root):
    """The use case's check raises a class of its own, which is not public: the interface refuses the id first."""
    with pytest.raises(ValueError, match='head_id') as caught:
        getattr(api, function)(root=empty_root, **keywords)
    assert type(caught.value) is ValueError


@pytest.mark.parametrize('text', ['null', '[]', '5', '"prior"'])
def test_a_prior_file_that_is_no_object_is_refused_by_select_channels(tmp_path, text):
    """Review of plan 0007, slice 7: ``channels --prior`` refuses a file that is no JSON object (exit 2, T39); the
    API read ``null`` as no prior."""
    path = tmp_path / 'prior.json'
    path.write_text(text, encoding='utf-8')
    with pytest.raises(ValueError, match='eeg-data-prior/1'):
        api.select_channels(ROOT / 'tests/regression/prior-summaries', counts=[4], draws=2, seed=1, prior=path)
