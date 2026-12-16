"""The Python interface's surface as plan 0007's slice 3 settled it (S3, S7, S12).

- **S3.** The seven refusal classes the use cases raise are public in ``eeglayoutlab.api`` under their names, each
  the class itself, imported only when it is asked for; two of them renamed (``PluginSelectionError``,
  ``FormatPluginError``), their old names kept as internal aliases. ``CapacityRefusal`` has a ``reason``
  (``CapacityRefusal.REASONS``). ``MissingDataPackage`` and ``NeedsFEM`` survive a pickle, as separate processes need.
- **S7.** A boolean is refused wherever a function of ``api.__all__`` asks for a number, with the exception type the
  function gives a value of the wrong type there.
- **S12.** ``api.__version__`` is what ``eeglayoutlab --version`` prints; it is not in ``__all__`` and not in the
  package's ``__init__``.

What importing the module loads and sets, the names resolved included, is ``tests/test_api.py``'s first test.
"""
from __future__ import annotations

import importlib
import pickle
from pathlib import Path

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


def flipped(points: list, row: int, column: int) -> list:
    return [[True if (i, j) == (row, column) else value for j, value in enumerate(point)]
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
