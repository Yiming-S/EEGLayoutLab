"""The members of the public results (plan 0007, slice 7; the 1.0 whole-surface test, T9).

``contracts/public-surface.json`` locks the surface's names: the Python names and signatures, the commands, their
options and exit codes, the reason codes and the format versions. It holds no member of what a function returns or a
command writes. Those members are documented on the reference pages, and this module holds them: a member that a
page names and a result no longer has fails here. A result may have more members than its page names (a 1.x version
may add one); the ones named must be there.

- ``docs/python-api.md`` (each function's **Returns**, and "Stability"): the placement's ``{xyz, conversion,
  description}``, the fMRI functions' ``{prior, summary}`` and the export's ``{name, text}`` files, which have no
  ``schema`` name; ``eeg-electrode-design/1``, ``eeg-covariance-summary/1``, ``eeg-channel-subset/1`` and
  ``eeglayoutlab-cli-pareto/1``, with the members ``contracts/api-formats.md`` names. These are computed here with no
  data package. The evaluation (``design-evaluation/2``) and the search need the base package (``REAL_BANK``: skipped
  without it, run in the data tier), and the data prior's fit the scalp-node table too.
- ``docs/command-line.md``, "Error files": ``<name>.error.json`` holds ``schema``, ``request``, ``error`` and, when
  the refusal has one, ``reason``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

import pytest

from eeglayoutlab import api
from plugins.noise_support import REAL_BANK

ROOT = Path(__file__).resolve().parents[1]
LABELS_TSV = ROOT / 'examples/01-standard64/standard64-labels.tsv'
PRIOR_SUMMARIES = ROOT / 'tests/regression/prior-summaries'
FAKE_WORKER = ROOT / 'tests/cli/fake_worker.py'
LOCK = json.loads((ROOT / 'contracts/public-surface.json').read_text(encoding='utf-8'))
# A data directory whose store has the scalp-node table, for the fit (as ``tests/test_api.py`` takes it).
TABLE_DATA = os.environ.get('EEGLAYOUTLAB_API_TEST_DATA_DIR') or None
TABLE = pytest.mark.skipif(
    not ((ROOT / 'results/v2/current_scalp_node_table.json').is_file()
         or TABLE_DATA and (Path(TABLE_DATA) / 'packages/scalp-node-table').is_dir()),
    reason='the scalp-node table is not installed: set EEGLAYOUTLAB_API_TEST_DATA_DIR to a data directory that has it')

# What the pages name.
DESIGN = ('schema', 'coordinate_system', 'unit', 'name', 'xyz_mm', 'region_indices')
CONVERSION = ('method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'landmark_source', 'scale',
              'rotation_deg', 'max_landmark_residual_mm', 'max_surface_distance_mm', 'iterations')
PRIOR = ('region_gain', 'rho', 'length_mm')
FMRI_SUMMARY = ('source_kind', 'title', 'active_sources', 'total_sources', 'threshold', 'raw_region_scores')
EXPORTS = {'bids': ['electrodes.tsv', 'coordsystem.json', 'electrodes.json'],
           'mni': ['space-MNI152NLin6Asym_electrodes.tsv', 'space-MNI152NLin6Asym_coordsystem.json',
                   'space-MNI152NLin6Asym_electrodes.json'],
           'mne': ['electrodes.elc'], 'eeglab': ['electrodes.sfp'], 'svg': ['layout.svg']}
COVARIANCE_SUMMARY = ('schema', 'channels', 'xyz_mm', 'skipped_channels', 'bad_channels', 'processing', 'epochs',
                      'unit', 'covariance', 'source')
CHANNEL_SUBSET = ('schema', 'universe', 'counts', 'training', 'test', 'methods', 'standard_10_20', 'random',
                  'definition')
PARETO_ROW = ('file', 'rank', 'dominated_by', 'values')
SCORES = ('field_relative', 'sensitivity_tail', 'localization_relative', 'p90_mm')
EVALUATION = ('schema', 'status', 'request', 'forward_mode', 'nominal', 'projection_max_mm', 'evaluated_xyz_mm',
              'trials', 'provenance', 'native_qa', 'elapsed_seconds')
SEARCH = ('status', 'request', 'layout', 'metrics', 'geometry', 'diagnostics', 'provenance', 'total_elapsed_seconds')
LAYOUT = ('id', 'xyzMm', 'regionIndices', 'referenceXyzMm', 'regionAreasCm2', 'regionPatchVertexIndices',
          'candidateBankIndices', 'electrodeVertexIndices', 'centerVertexIndices', 'centerXyzMm')
DATA_PRIOR = ('schema', 'id', 'request', 'regions', 'atlas', 'fit')
ERROR_FILE = ['schema', 'request', 'error']


def has(value: Any, members: Iterable[str]) -> None:
    """``value`` is a mapping with each of ``members``."""
    assert isinstance(value, Mapping), type(value)
    missing = [member for member in members if member not in value]
    assert not missing, (missing, list(value))


def locked(schema: str) -> bool:
    """Whether ``schema`` is a version the lock names."""
    return schema in LOCK['formats'].get(schema.rsplit('/', 1)[0], [])


def _marks() -> dict:
    from eeglayoutlab.adapters.model_data import load_mapping

    native = load_mapping(str(ROOT))['landmarks']['native_mm']
    return {'NAS': native['Nz'], 'LPA': native['LPA'], 'RPA': native['RPA']}


@pytest.fixture(scope='module')
def design() -> dict:
    return api.read_coordinates(LABELS_TSV, name='standard64', root=ROOT)


# --- Coordinates ------------------------------------------------------------------------------------------------------

def test_read_coordinates_gives_a_design_with_its_names_and_source(design, tmp_path):
    for read in (design, api.read_coordinates(_written(design, 'mne', tmp_path), region_count=4, root=ROOT)):
        has(read, (*DESIGN, 'electrode_names', 'source_metadata'))
        assert read['schema'] == 'eeg-electrode-design/1' and len(read['electrode_names']) == len(read['xyz_mm'])
        assert read['source_metadata']['schema'].startswith('electrode-coordinate-source/')
        assert locked(read['source_metadata']['schema']), read['source_metadata']['schema']


def _written(design: dict, fmt: str, directory: Path) -> Path:
    [item] = api.export_coordinates(design, fmt, root=ROOT)
    path = directory / item['name']
    path.write_text(item['text'], encoding='utf-8')
    return path


def test_place_on_ernie_gives_the_points_their_registration_and_a_description(design):
    marks = _marks()
    frame = [(1.08, 3.0), (1.08, -2.0), (1.08, 5.0)]  # a head frame of its own, in centimetres

    def moved(point):
        return [(scale * value + shift) / 10 for value, (scale, shift) in zip(point, frame)]

    points = design['xyz_mm'][:9]
    placed = api.place_on_ernie([moved(point) for point in points], {mark: moved(point) for mark, point in
                                                                     marks.items()}, unit='cm', root=ROOT)
    kept = api.place_on_ernie(points, marks, root=ROOT)
    for result in (placed, kept):
        has(result, ('xyz', 'conversion', 'description'))
        assert len(result['xyz']) == 9 and all(len(point) == 3 for point in result['xyz'])
        assert isinstance(result['description'], str) and result['description']
    has(placed['conversion'], CONVERSION)
    assert placed['conversion']['method'] == 'head-landmarks-surface/1'
    assert kept['conversion'] is None


def test_export_coordinates_gives_files_of_a_name_and_a_text(design):
    for fmt, names in EXPORTS.items():
        files = api.export_coordinates(design, fmt, root=ROOT)
        assert isinstance(files, list) and [item['name'] for item in files] == names, fmt
        for item in files:
            has(item, ('name', 'text'))
            assert isinstance(item['text'], str) and item['text'], (fmt, item['name'])


# --- Recorded EEG and priors ------------------------------------------------------------------------------------------

def test_the_fmri_functions_give_a_prior_and_a_summary():
    from eeglayoutlab.adapters.formats.nifti import build_synthetic_fmri_nifti

    peaks = [{'mni_mm': [40, -20, 50], 'stat': 6, 'fwhm_mm': 12}, {'mni_mm': [-30, 20, 40]}]
    from_peaks = api.project_fmri_peaks(peaks, root=ROOT)
    from_volume = api.project_fmri_volume(build_synthetic_fmri_nifti(peaks), stat_threshold=2, root=ROOT)
    for result, kind, member in ((from_peaks, 'mni_peaks', 'peak_count'), (from_volume, 'nifti_volume', 'dimensions')):
        has(result, ('prior', 'summary'))
        has(result['prior'], PRIOR)
        assert len(result['prior']['region_gain']) == 7
        has(result['summary'], (*FMRI_SUMMARY, member))
        assert result['summary']['source_kind'] == kind


def test_summarize_recording_gives_a_covariance_summary_with_its_members(tmp_path):
    from tests.test_eeg_recording import LABELS, signals, write_edf

    edf = tmp_path / 'recording.edf'
    write_edf(edf, LABELS, signals(seconds=40, seed=3))
    summary = api.summarize_recording(edf, root=ROOT)
    has(summary, COVARIANCE_SUMMARY)
    assert summary['schema'] == 'eeg-covariance-summary/1' and summary['unit'] == 'uV^2'
    has(summary['source'], ('files', 'recording_sha256'))


def test_select_channels_gives_a_channel_subset_with_its_members():
    subsets = api.select_channels(PRIOR_SUMMARIES, counts=[4, 8], draws=20, seed=3)
    has(subsets, CHANNEL_SUBSET)
    assert subsets['schema'] == 'eeg-channel-subset/1'


@REAL_BANK
@TABLE
def test_fit_data_prior_gives_a_data_prior_with_its_members(monkeypatch):
    if TABLE_DATA:
        monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', TABLE_DATA)
    prior = api.fit_data_prior(PRIOR_SUMMARIES, root=ROOT)
    has(prior, DATA_PRIOR)
    assert prior['schema'] == 'eeg-data-prior/1'
    has(prior['request'], PRIOR)


# --- Comparisons ------------------------------------------------------------------------------------------------------

def _evaluation(name: str, field: float, localization: float) -> dict:
    """An ``evaluate_design`` result with what the Pareto report reads."""
    xyz = [[float(10 * i), float(20 * (i % 4)), 50.5] for i in range(16)]
    request = {'action': 'evaluate', 'design': {'schema': 'eeg-electrode-design/1', 'coordinate_system':
                                                'ernie_native_mm', 'unit': 'mm', 'name': name, 'xyz_mm': xyz,
                                                'region_indices': [0] * 16},
               'radius_mm': 6, 'seed': 42}
    return {'schema': 'design-evaluation/2', 'status': 'completed', 'request': request, 'forward_mode': 'cached_fem',
            'nominal': {'field_relative': field, 'sensitivity_tail': 0.4, 'localization_relative': localization,
                        'p90_mm': 12.5}}


def test_rank_results_gives_the_pareto_report_with_its_members():
    report = api.rank_results([_evaluation('a', 0.9, 0.5), _evaluation('b', 0.8, 0.7), _evaluation('c', 0.7, 0.4)],
                              labels=['a', 'b', 'c'])
    has(report, ('schema', 'objectives', 'condition', 'rows', 'excluded'))
    assert report['schema'] == 'eeglayoutlab-cli-pareto/1' and len(report['rows']) == 3
    for row in report['rows']:
        has(row, PARETO_ROW)


# --- The evaluation and the search (the base package) -----------------------------------------------------------------

@REAL_BANK
def test_evaluate_design_gives_its_documented_members():
    """One evaluation of 16 allowed candidates of the real bank, 10 mm apart or more, in two regions."""
    import numpy as np
    from eeglayoutlab.forward.bank import load_bank

    data, _, _ = load_bank(ROOT, candidate_fields=False)
    ids = np.flatnonzero(data['_allowed_bank'])[::300][:16]
    result = api.evaluate_design(xyz_mm=data['candidate_xyz_mm'][ids].tolist(), region_indices=[0] * 8 + [1] * 8,
                                 root=ROOT)
    has(result, EVALUATION)
    assert result['schema'] == 'design-evaluation/2' and result['status'] == 'completed'
    has(result['nominal'], SCORES)
    assert isinstance(result['provenance'], Mapping) and isinstance(result['trials'], list)


@REAL_BANK
def test_search_layout_gives_its_documented_members():
    """A search of 8 electrodes, as ``tests/test_api.py`` runs one: a completed result, its layout's ten members, and
    the scores an evaluation also has, under ``metrics``."""
    result = api.search_layout(region_count=2, radius_mm=40, mode='preset', mask_codes=['PR', 'PL'], electrode_count=8,
                               seed_index=1, min_spacing_mm=6, root=ROOT)
    has(result, SEARCH)
    assert result['status'] == 'completed'
    has(result['layout'], LAYOUT)
    has(result['metrics'], SCORES)


# --- The command line's error file ------------------------------------------------------------------------------------

def test_an_error_file_holds_the_schema_the_request_the_error_and_a_refusals_reason(tmp_path, capsys, monkeypatch):
    """A batch of two requests: one the checks refuse, which has no reason, and one whose worker fails with a
    plugin's reason (``tests/cli/fake_worker.py``)."""
    from schema_parity_support import require

    require('pydantic')
    from eeglayoutlab.cli import main as cli_main
    from eeglayoutlab.schemas import jsjson
    from service.key_parity_support import design_root

    root = design_root(tmp_path / 'root', table=True)
    python = tmp_path / 'fake-python'
    python.write_text(f'#!/bin/sh\nif [ "$1" = "-u" ]; then shift; fi\nexec "{sys.executable}" "{FAKE_WORKER}" "$@"\n',
                      encoding='utf-8')
    python.chmod(0o755)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'error_code')
    monkeypatch.setenv('EEG_FAKE_WORKER_CODE', 'plugin_failed')
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'd',
              'xyz_mm': [[(i % 8) * 6.0, (i // 8) * 6.0, 20.0] for i in range(16)],
              'region_indices': [int(i >= 8) for i in range(16)]}
    refused, failed = tmp_path / 'refused.json', tmp_path / 'failed.json'
    refused.write_text('{}', encoding='utf-8')
    failed.write_text(json.dumps({'action': 'evaluate', 'design': design, 'radius_mm': 6, 'seed': 42}),
                      encoding='utf-8')
    out = tmp_path / 'out'
    code = cli_main.main(['evaluate', str(refused), str(failed), '--root', root, '--python', str(python), '--out-dir',
                          str(out)])
    assert code == 1, capsys.readouterr().err
    first, second = (jsjson.parse((out / name).read_text(encoding='utf-8'))
                     for name in ('refused.error.json', 'failed.error.json'))
    assert list(first) == ERROR_FILE and list(second) == [*ERROR_FILE, 'reason'], (first, second)
    for record in (first, second):
        assert record['schema'] == 'eeglayoutlab-cli-run/2' and locked(record['schema'])
        assert isinstance(record['request'], Mapping) and isinstance(record['error'], str) and record['error']
    assert first['request'] == {} and second['request']['design']['xyz_mm'] == design['xyz_mm']
    assert second['reason'] == 'plugin_failed'
