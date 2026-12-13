"""The Python interface (phase 4, slice 15): ``eeglayoutlab.api``, each entry from a fresh process.

- Importing the module changes no environment variable, flag of ``sys``, import path, working directory or thread
  limit, and loads nothing of the service (pydantic, FastAPI, Starlette, uvicorn, the server, the job modules).
- A call leaves its process as it found it: the same environment (threadpoolctl's variable undone), flags, path,
  working directory, logging, signal handlers and thread limits, nothing of the service loaded, and nothing written
  but the caches of the data directory (an audit hook records every write of the call).
- The requests are the command line's (``request_from_options`` and ``normalize_design_request``,
  ``search_request_from_options`` and ``submitted_request``), and the results its workers': the evaluation, the
  search and the EEG summary are compared, number for number, with the worker the command line starts for the same
  request on the same interpreter (times masked); the coordinate imports and exports, the Pareto report and the
  channel subsets with the command line's own functions, and the fMRI priors with the use case's.
- A request that needs FEM, or a package that is not installed, is refused before anything is computed.

The comparisons on the real bank need the base package in the checkout (the skip says so).
"""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from eeglayoutlab import api
from eeglayoutlab.schemas import jsjson

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'

BANK = ROOT / 'results/v2/current_multiregion_bank.json'
REAL_BANK = pytest.mark.skipif(not BANK.is_file(), reason='real bank not restored; the base package is needed to '
                                                          'compare the evaluation and the search with the workers')
NOMINAL_TABLE = ROOT / 'results/v2/current_scalp_node_table.json'
PRIOR_SUMMARIES = ROOT / 'tests/regression/prior-summaries'
LABELS_TSV = ROOT / 'examples/01-standard64/standard64-labels.tsv'
# What a process starts without, so that a change shows: the thread variables, threadpoolctl's own, and the
# variables the service gives a worker.
CLEARED = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS',
           'KMP_DUPLICATE_LIB_OK', 'PYTHONDONTWRITEBYTECODE', 'EEG_REPOSITORY_ROOT', 'EEGLAYOUTLAB_ROOT',
           'EEGLAYOUTLAB_CODE_TREE', 'EEGLAYOUTLAB_DATA_PACKAGES', 'EEGLAYOUTLAB_RESULTS', 'EEGLAYOUTLAB_CACHE')

# The fresh process: its state, an audit of what a call writes, and ``call``, which runs one call between two
# looks at the state.
HARNESS = r'''
import json, logging, os, signal, sys

ARGS = json.loads(sys.argv[1])
SERVICE = ('pydantic', 'fastapi', 'starlette', 'uvicorn', 'eeglayoutlab.server', 'eeglayoutlab.jobs.radius',
           'eeglayoutlab.jobs.design')
WRITES, RECORDING = [], [False]
CHANGES = ('os.mkdir', 'os.remove', 'os.rmdir', 'os.rename', 'os.truncate', 'os.chmod', 'os.utime', 'os.symlink',
           'os.link', 'shutil.copyfile', 'shutil.copytree', 'shutil.move', 'shutil.rmtree')
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def audit(event, args):
    if not RECORDING[0]:
        return
    if event == 'open':
        path, mode, flags = args
        if path is None or isinstance(path, int):
            return
        if (set(mode) & set('wax+')) if isinstance(mode, str) else bool(flags & WRITE_FLAGS):
            WRITES.append([event, os.fsdecode(path)])
    elif event in CHANGES:
        target = args[1] if event in ('os.rename', 'os.symlink', 'os.link', 'shutil.copyfile', 'shutil.copytree',
                                      'shutil.move') else args[0]
        WRITES.append([event, target if isinstance(target, int) else os.fsdecode(target)])


sys.addaudithook(audit)


def pools():
    module = sys.modules.get('threadpoolctl')
    if module is None:
        return None
    return sorted([pool['user_api'], pool['internal_api'], pool['num_threads']] for pool in module.threadpool_info())


def state():
    root = logging.getLogger()
    return {'env': dict(os.environ), 'flags': list(sys.flags), 'bytecode': sys.dont_write_bytecode,
            'path': list(sys.path), 'cwd': os.getcwd(),
            'logging': [root.level, [repr(handler) for handler in root.handlers], logging.root.manager.disable],
            'signals': {name: repr(signal.getsignal(getattr(signal, name)))
                        for name in ('SIGINT', 'SIGTERM', 'SIGHUP', 'SIGPIPE', 'SIGCHLD', 'SIGUSR1')},
            'pools': pools()}


def service():
    return sorted(name for name in sys.modules if any(name == s or name.startswith(s + '.') for s in SERVICE))


def call(function):
    """One call: its value or error, the state before and after, the writes, and what of the service it loaded."""
    before, loaded = state(), set(service())
    del WRITES[:]
    RECORDING[0] = True
    try:
        value, error = function(), None
    except Exception as exception:
        value = None
        error = {'type': type(exception).__name__, 'mro': [kind.__name__ for kind in type(exception).__mro__],
                 'message': str(exception), 'package': getattr(exception, 'package', None),
                 'event': getattr(exception, 'event', None)}
    RECORDING[0] = False
    return {'value': value, 'error': error, 'before': before, 'after': state(), 'writes': list(WRITES),
            'service': sorted(set(service()) - loaded)}


def finish(**out):
    print(json.dumps(out))
'''

CONTROL = r'''
import numpy, scipy.linalg, threadpoolctl
print(json.dumps(pools()))
'''


def environment(tmp: Path) -> dict[str, str]:
    env = {name: value for name, value in os.environ.items() if name not in CLEARED}
    env.update(PYTHONPATH=str(SRC), EEGLAYOUTLAB_DATA_DIR=str(tmp / 'data'), PYTHONPYCACHEPREFIX=str(tmp / 'pycache'))
    return env


def fresh(code: str, tmp: Path, args: object = None) -> dict:
    """``code`` after the harness in a new interpreter (this one), in an empty working directory, with a data
    directory of its own; the last line of its output, read."""
    for name in ('data', 'cwd', 'pycache'):
        (tmp / name).mkdir(exist_ok=True)
    done = subprocess.run([sys.executable, '-c', HARNESS + code, json.dumps(args)], cwd=tmp / 'cwd',
                          env=environment(tmp), capture_output=True, text=True, timeout=900)
    assert done.returncode == 0, done.stderr[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.fixture(scope='module')
def control_pools(tmp_path_factory) -> list:
    """The thread pools of a process that loads numpy, SciPy and threadpoolctl and limits nothing."""
    return fresh(CONTROL, tmp_path_factory.mktemp('control'))


def left_alone(record: dict, tmp: Path, control: list) -> None:
    """The call left its process as it found it and wrote nothing but the data directory's caches."""
    before, after = record['before'], record['after']
    for key in ('env', 'flags', 'bytecode', 'path', 'cwd', 'logging', 'signals'):
        assert after[key] == before[key], key
    if before['pools'] is not None:
        assert after['pools'] == before['pools']
    elif after['pools'] is not None:  # the call loaded the libraries: their limits are a fresh process's
        assert after['pools'] == control
    assert record['service'] == []
    allowed = [(tmp / 'data' / 'cache').resolve(), (tmp / 'pycache').resolve()]
    for event, path in record['writes']:
        assert isinstance(path, str) and any(Path(os.path.realpath(path)).is_relative_to(base) for base in allowed), \
            (event, path)


def data_files(tmp: Path) -> list[str]:
    return sorted(path.relative_to(tmp / 'data').as_posix() for path in (tmp / 'data').rglob('*') if path.is_file())


def only_caches(tmp: Path) -> None:
    assert all(name.startswith('cache/') for name in data_files(tmp)), data_files(tmp)


def masked(value):
    """``value`` with every member that is a time (``elapsed_seconds``, ``total_elapsed_seconds``, ...) blanked."""
    if isinstance(value, dict):
        return {key: None if 'elapsed' in key else masked(item) for key, item in value.items()}
    if isinstance(value, list):
        return [masked(item) for item in value]
    return value


def same_numbers(first, second) -> None:
    """Equal as the JSON the command line writes, every number to its last bit, times aside."""
    assert jsjson.stringify(masked(first)) == jsjson.stringify(masked(second))


def refused(record: dict, kind: str, package: str) -> None:
    error = record['error']
    assert error is not None and kind in error['mro'], error
    assert error['package'] == package and package in error['message'], error


# --- Importing --------------------------------------------------------------------------------------------------

def test_importing_the_api_sets_nothing_and_loads_nothing_of_the_service(tmp_path, control_pools):
    out = fresh(r'''
import importlib
record = call(lambda: importlib.import_module('eeglayoutlab.api') and None)
import eeglayoutlab.api as api
finish(record=record, public=sorted(name for name in api.__all__ if hasattr(api, name)), names=list(api.__all__),
       numerical=sorted(name for name in ('numpy', 'scipy', 'threadpoolctl') if name in sys.modules),
       ours=sorted(name for name in sys.modules if name.startswith('eeglayoutlab')))
''', tmp_path)
    record = out['record']
    assert record['error'] is None
    left_alone(record, tmp_path, control_pools)
    assert record['after']['pools'] is None and out['numerical'] == []
    assert not any(name in record['after']['env'] for name in CLEARED)
    assert out['ours'] == ['eeglayoutlab', 'eeglayoutlab.api']
    assert sorted(out['names']) == out['public'] and len(out['names']) == len(set(out['names']))
    assert data_files(tmp_path) == []


def test_no_worker_imports_the_api():
    from eeglayoutlab.workers import closure

    manifest = closure.recorded()
    assert manifest['workers'] and not any('eeglayoutlab.api' in modules for modules in manifest['workers'].values())


# --- Requests ---------------------------------------------------------------------------------------------------

def prior_document() -> dict:
    """An ``eeg-data-prior/1`` document, as the interface's fMRI import writes one."""
    from eeglayoutlab.adapters.formats.data_prior_file import export_scenario_data_prior_json
    from eeglayoutlab.workflows import fmri_prior

    prior = fmri_prior.project_mni_peaks_to_data_prior([{'mni_mm': [40, -20, 50]}, {'mni_mm': [-30, 20, 40]}],
                                                       root=str(ROOT))['prior']
    return json.loads(export_scenario_data_prior_json(prior))


SIXTEEN = [[float(10 * i), float(20 * (i % 4)), 50.5] for i in range(16)]
DESIGN_CASES = [
    ({}, {}),
    ({'action': 'perturb', 'radius': '3', 'seed': '7', 'noise': 'spatial_20', 'min-spacing': '6'},
     {'action': 'perturb', 'radius_mm': 3, 'seed': 7, 'noise_model': 'spatial_20', 'min_spacing_mm': 6}),
    ({'noise': 'brain_background', 'robustness': 'standard/2', 'min-spacing': '4.5'},
     {'noise_model': {'kind': 'brain_background', 'fraction': 0.5}, 'robustness': True, 'min_spacing_mm': 4.5}),
    ({'conductivity': 'skull_x2'}, {'conductivity_scenario': 'skull_x2'}),
    ({'head': 'ixi002', 'noise': 'iid', 'min-spacing': '4'}, {'head_id': 'ixi002', 'noise_model': 'iid',
                                                              'min_spacing_mm': 4}),
    ({'prior': True}, {'data_prior': 'document'}),
]


@pytest.mark.parametrize('options, keywords', DESIGN_CASES)
def test_the_evaluation_request_is_the_command_line_s(options, keywords, tmp_path):
    from eeglayoutlab.cli import run as cli_run
    from eeglayoutlab.jobs.annotations import design_submission
    from eeglayoutlab.jobs.design_result import normalize_design_request

    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
              'name': 'x' * 120, 'xyz_mm': SIXTEEN, 'region_indices': [0] * 8 + [1] * 8,
              'electrode_names': [f'E{i}' for i in range(16)], 'comment': 'not scientific'}
    path = tmp_path / 'design.json'
    path.write_text(json.dumps(design), encoding='utf-8')
    document = prior_document()
    raw = cli_run.request_from_options({'design': str(path), **{k: v for k, v in options.items() if k != 'prior'}})
    if options.get('prior'):
        raw = cli_run.with_data_prior(raw, api._data_prior(document))
    expected = json.loads(jsjson.stringify(normalize_design_request(design_submission(raw)['request'])))
    keywords = {**keywords, **({'data_prior': document} if keywords.get('data_prior') else {})}
    assert api._design_request(str(path), **keywords) == expected
    assert api._design_request(design, **keywords) == expected
    by_points = api._design_request(xyz_mm=SIXTEEN, region_indices=[0] * 8 + [1] * 8, name='x' * 120, **keywords)
    assert by_points == expected


SEARCH_CASES = [
    ({'regions': '2', 'radius': '30', 'mode': 'whole_surface'}, {'region_count': 2, 'radius_mm': 30,
                                                                  'mode': 'whole_surface', 'mask_codes': []}),
    ({'regions': '2', 'radius': '40', 'mode': 'preset', 'masks': 'PR,PL', 'electrodes': '8', 'seed-index': '1',
      'min-spacing': '6', 'noise': 'spatial_10', 'objective': 'composite'},
     {'region_count': 2, 'radius_mm': 40, 'mode': 'preset', 'mask_codes': ['PR', 'PL'], 'electrode_count': 8,
      'seed_index': 1, 'min_spacing_mm': 6, 'noise_model': 'spatial_10', 'objective_mode': 'composite'}),
    ({'regions': '2', 'radius': '35', 'mode': 'low_hair', 'allocation': 'adaptive', 'electrodes': '16'},
     {'region_count': 2, 'radius_mm': 35, 'mode': 'low_hair', 'allocation_mode': 'adaptive', 'electrode_count': 16}),
    ({'regions': '1', 'radius': '25', 'mode': 'whole_surface', 'electrodes': '64', 'seed-index': '0',
      'min-spacing': '4', 'noise': 'iid', 'objective': 'min', 'allocation': 'balanced', 'head': 'ixi002'},
     {'region_count': 1, 'radius_mm': 25, 'mode': 'whole_surface', 'electrode_count': 64, 'seed_index': 0,
      'min_spacing_mm': 4, 'noise_model': 'iid', 'objective_mode': 'min', 'allocation_mode': 'balanced',
      'head_id': 'ixi002'}),
    ({'regions': '2', 'radius': '30', 'mode': 'whole_surface', 'prior': True},
     {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface', 'data_prior': 'document'}),
    ({'regions': '2', 'radius': '30', 'mode': 'whole_surface', 'design_head_ids': ['ixi013', 'ixi002']},
     {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface', 'design_head_ids': ['ixi013', 'ixi002']}),
]


@pytest.mark.parametrize('options, keywords', SEARCH_CASES)
def test_the_search_request_is_the_command_line_s(options, keywords):
    from eeglayoutlab.cli import run as cli_run
    from eeglayoutlab.jobs.radius import submitted_request, worker_input

    document = prior_document()
    raw = cli_run.search_request_from_options({k: v for k, v in options.items()
                                               if k not in ('prior', 'design_head_ids')})
    if options.get('prior'):
        raw = cli_run.with_data_prior(raw, api._data_prior(document))
    if 'design_head_ids' in options:
        raw = {**raw, 'design_head_ids': options['design_head_ids']}
    expected = json.loads(jsjson.stringify(worker_input(submitted_request(raw), None)))
    keywords = {**keywords, **({'data_prior': document} if keywords.get('data_prior') else {})}
    assert api._search_request(**keywords) == expected


def test_the_presets_are_the_command_line_s():
    from eeglayoutlab.cli import run as cli_run
    from eeglayoutlab.schemas.radius_search import MASK_CODES

    assert api._NOISE_PRESETS == cli_run._NOISE_PRESETS and api._MASK_CODES == MASK_CODES
    assert api._data_prior(prior_document()) == api._data_prior(prior_document()['request'])


# --- The evaluation and the search ------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def bank_design(tmp_path_factory) -> Path:
    """16 allowed candidates of the real bank, 10 mm apart or more, in two regions, with electrode names."""
    import numpy as np
    from eeglayoutlab.forward.bank import load_bank

    data, _, _ = load_bank(ROOT, candidate_fields=False)
    ids = np.flatnonzero(data['_allowed_bank'])[::300][:16]
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
              'name': 'api16', 'xyz_mm': data['candidate_xyz_mm'][ids].tolist(), 'region_indices': [0] * 8 + [1] * 8,
              'electrode_names': [f'E{i + 1}' for i in range(16)]}
    path = tmp_path_factory.mktemp('bank-design') / 'api16.json'
    path.write_text(json.dumps(design), encoding='utf-8')
    return path


EVALUATE = r'''
import eeglayoutlab.api as api
progress = []
# Each report also notes threadpoolctl's variable, which the process started without (``CLEARED``).
record = call(lambda: api.evaluate_design(
    ARGS['design'], progress=lambda f, m: progress.append([f, m, os.environ.get('KMP_DUPLICATE_LIB_OK')]),
    **ARGS['keywords']))
# The command line's request and worker, on this interpreter.
from eeglayoutlab.cli import run as cli_run
from eeglayoutlab.jobs import design as design_jobs
from eeglayoutlab.jobs.annotations import design_submission
from eeglayoutlab.jobs.design_result import normalize_design_request
from eeglayoutlab.jobs.runtime import repository_root
request = normalize_design_request(design_submission(cli_run.request_from_options(ARGS['options']))['request'])
env = cli_run.CliEnvironment(root=repository_root(), python=sys.executable, inputs=None)
worker = cli_run.run_worker_sync(env, design_jobs.WORKER_SCRIPT, request, threads=1, timeout_ms=600000,
                                 label='evaluate')
finish(record=record, worker=worker, progress=progress)
'''


@REAL_BANK
@pytest.mark.parametrize('options, keywords', [
    ({'noise': 'spatial_20', 'min-spacing': '6'}, {'noise_model': 'spatial_20', 'min_spacing_mm': 6}),
    ({'action': 'perturb', 'radius': '3', 'seed': '7'}, {'action': 'perturb', 'radius_mm': 3, 'seed': 7}),
])
def test_evaluate_design_gives_the_worker_s_numbers(options, keywords, bank_design, tmp_path, control_pools):
    out = fresh(EVALUATE, tmp_path, {'design': str(bank_design), 'keywords': keywords,
                                     'options': {'design': str(bank_design), **options}})
    record = out['record']
    assert record['error'] is None, record['error']
    left_alone(record, tmp_path, control_pools)
    result = record['value']
    assert result['schema'] == 'design-evaluation/2' and result['forward_mode'] == 'cached_fem'
    same_numbers(result, out['worker'])
    assert out['progress'] and all(0 <= fraction <= 1 and message for fraction, message, _ in out['progress'])
    # While it computes, the environment has threadpoolctl's variable, as a worker has it (two OpenMP runtimes can
    # then start); ``left_alone`` holds that it is gone after.
    assert {variable for _, _, variable in out['progress']} == {'True'}
    assert 'KMP_DUPLICATE_LIB_OK' not in record['after']['env']
    only_caches(tmp_path)


SEARCH = r'''
import eeglayoutlab.api as api
from eeglayoutlab.schemas import jsjson
progress = []
record = call(lambda: api.search_layout(progress=lambda f, m: progress.append([f, m]), **ARGS['keywords']))
from eeglayoutlab.cli import run as cli_run, science
from eeglayoutlab.jobs import radius as radius_jobs
from eeglayoutlab.jobs.radius import submitted_request, worker_input
from eeglayoutlab.jobs.runtime import repository_root
request = submitted_request(cli_run.search_request_from_options(ARGS['options']))
env = cli_run.CliEnvironment(root=repository_root(), python=sys.executable, inputs=None)
worker = cli_run.run_worker_sync(env, radius_jobs.WORKER_SCRIPT, worker_input(request, None), threads=2,
                                 timeout_ms=600000, label='search')
# The layout found, read and exported as the command line reads and exports its run file.
run = os.path.join(ARGS['tmp'], 'search.result.json')
science.write_json(run, {'schema': science.RUN_SCHEMA, 'service': 'radius-search', 'request': request,
                         'result': worker})
result = record['value']
coordinates = call(lambda: [api.read_coordinates(run), api.export_coordinates(result, 'bids'),
                            api.export_coordinates(run, 'eeglab')])
cli = [json.loads(jsjson.stringify(science.design_from([run], {}))), science.export_files(run, 'bids'),
       science.export_files(run, 'eeglab')]
finish(record=record, worker=worker, progress=progress, coordinates=coordinates, cli=cli)
'''


@REAL_BANK
def test_search_layout_gives_the_worker_s_numbers(tmp_path, control_pools):
    keywords = {'region_count': 2, 'radius_mm': 40, 'mode': 'preset', 'mask_codes': ['PR', 'PL'],
                'electrode_count': 8, 'seed_index': 1, 'min_spacing_mm': 6}
    options = {'regions': '2', 'radius': '40', 'mode': 'preset', 'masks': 'PR,PL', 'electrodes': '8',
               'seed-index': '1', 'min-spacing': '6'}
    out = fresh(SEARCH, tmp_path, {'keywords': keywords, 'options': options, 'tmp': str(tmp_path)})
    record = out['record']
    assert record['error'] is None, record['error']
    left_alone(record, tmp_path, control_pools)
    result = record['value']
    assert result['status'] == 'completed' and result['request']['mask_codes'] == ['PL', 'PR']
    assert result['total_elapsed_seconds'] > 0
    same_numbers(result, out['worker'])
    assert out['progress'][-1] == [1.0, '本地计算完成']
    coordinates = out['coordinates']
    assert coordinates['error'] is None, coordinates['error']
    left_alone(coordinates, tmp_path, control_pools)
    assert coordinates['value'] == [json.loads(jsjson.stringify(value)) for value in out['cli']]
    only_caches(tmp_path)


REFUSE = r'''
import eeglayoutlab.api as api
progress = []
records = [call(lambda function=function, keywords=keywords: getattr(api, function)(
    progress=lambda f, m: progress.append([f, m]), **keywords)) for function, keywords in ARGS['calls']]
finish(records=records, progress=progress, fem=sorted(name for name in sys.modules if name.split('.')[0] == 'simnibs'))
'''


@REAL_BANK
@pytest.mark.skipif(NOMINAL_TABLE.is_file(), reason='the root holds the scalp-node table: new coordinates need no FEM')
def test_new_coordinates_without_the_table_are_refused_before_anything_is_computed(bank_design, tmp_path,
                                                                                     control_pools):
    design = json.loads(bank_design.read_text())
    moved = [[x + .5, y, z] for x, y, z in design['xyz_mm']]
    calls = [('evaluate_design', {'xyz_mm': moved, 'region_indices': design['region_indices']}),
             ('evaluate_design', {'xyz_mm': moved, 'region_indices': design['region_indices'], 'robustness': True})]
    out = fresh(REFUSE, tmp_path, {'calls': calls})
    for record in out['records']:
        refused(record, 'NeedsFEM', 'scalp-node-table')
        assert 'MissingDataPackage' in record['error']['mro'] and 'eeglayoutlab evaluate' in record['error']['message']
        left_alone(record, tmp_path, control_pools)
    assert out['progress'] == [] and out['fem'] == []
    assert data_files(tmp_path) == []


def test_packages_that_are_not_installed_are_refused_before_anything_is_computed(tmp_path, control_pools):
    for package in ('results/v2/heads/ixi002', 'results/v2/heads/ixi013', 'results/v2/scalp_node_table_scenarios'):
        if (ROOT / package).exists():
            pytest.skip(f'the root holds {package}')
    points = {'xyz_mm': SIXTEEN, 'region_indices': [0] * 8 + [1] * 8}
    search = {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface', 'electrode_count': 8}
    calls = [('evaluate_design', {**points, 'conductivity_scenario': 'skull_x2'}),
             ('evaluate_design', {**points, 'head_id': 'ixi002'}),
             ('search_layout', {**search, 'head_id': 'ixi002'}),
             ('search_layout', {**search, 'design_head_ids': ['ixi013', 'ixi002']}),
             ('fit_data_prior', {'summaries': str(PRIOR_SUMMARIES)})]
    out = fresh(REFUSE, tmp_path, {'calls': calls})
    packages = ['scalp-node-table-skull_x2', 'head-ixi002', 'head-ixi002', 'head-ixi002', 'scalp-node-table']
    for record, package in zip(out['records'], packages, strict=True):
        if package == 'scalp-node-table' and NOMINAL_TABLE.is_file():
            continue
        refused(record, 'MissingDataPackage', package)
        assert 'NeedsFEM' not in record['error']['mro']
        left_alone(record, tmp_path, control_pools)
    assert out['progress'] == []
    assert data_files(tmp_path) == []


def test_a_request_the_use_case_refuses_is_its_message(tmp_path, control_pools):
    calls = [('evaluate_design', {'xyz_mm': SIXTEEN, 'region_indices': [0] * 16, 'radius_mm': 5}),
             ('search_layout', {'region_count': 5, 'radius_mm': 30, 'mode': 'whole_surface'}),
             ('search_layout', {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface',
                                'time_limit_seconds': 10})]
    out = fresh(REFUSE, tmp_path, {'calls': calls})
    messages = [record['error']['message'] for record in out['records']]
    assert messages == ['Unsupported evaluation action, displacement or seed', 'region_count must be one of 1, 2, 3, 4, 6',
                        'time_limit_seconds must be an integer from 30 to 900']
    for record in out['records']:
        assert record['error']['type'] == 'ValueError'
        left_alone(record, tmp_path, control_pools)
    assert data_files(tmp_path) == []


# --- Coordinates ------------------------------------------------------------------------------------------------

COORDINATES = r'''
import eeglayoutlab.api as api
from eeglayoutlab.schemas import jsjson
labels, tmp = ARGS['labels'], ARGS['tmp']
formats = ('bids', 'mni', 'mne', 'eeglab', 'svg')
first = call(lambda: (lambda design: [design, {fmt: api.export_coordinates(design, fmt) for fmt in formats},
                                      api.export_coordinates(design, 'svg', labels=False)])(
    api.read_coordinates(labels, name='standard64')))
design, exports, unlabelled = first['value']
# The exports, written as the command line writes them, and read back.
for fmt in ('bids', 'mne'):
    os.makedirs(os.path.join(tmp, fmt), exist_ok=True)
    for item in exports[fmt]:
        with open(os.path.join(tmp, fmt, item['name']), 'w', encoding='utf-8') as handle:
            handle.write(item['text'])
bids = [os.path.join(tmp, 'bids', item['name']) for item in exports['bids']]
elc = os.path.join(tmp, 'mne', exports['mne'][0]['name'])
# Ernie's points in a head frame of its own (centimetres, scaled and moved), placed back on Ernie.
from eeglayoutlab.adapters.model_data import load_mapping
native = load_mapping(ARGS['root'])['landmarks']['native_mm']
marks = {'NAS': native['Nz'], 'LPA': native['LPA'], 'RPA': native['RPA']}
frame = lambda p: [(1.08 * p[0] + 3) / 10, (1.08 * p[1] - 2) / 10, (1.08 * p[2] + 5) / 10]
head = [frame(p) for p in design['xyz_mm']]
head_marks = {name: frame(p) for name, p in marks.items()}
second = call(lambda: [api.read_coordinates(bids), api.read_coordinates(elc, region_count=4),
                       api.place_on_ernie(head, head_marks, unit='cm', names=design['electrode_names']),
                       api.place_on_ernie(design['xyz_mm'], marks)])
# The command line's functions on the same files, and the use case's placement.
from eeglayoutlab.cli import science
from eeglayoutlab.adapters.model_data import verified_surface
from eeglayoutlab.workflows import coordinates
cli_design = science.design_from([labels], {'name': 'standard64'})
path = os.path.join(tmp, 'design.json')
science.write_json(path, cli_design)
mm = lambda p: [v * 10.0 for v in p]
inp = {'coordinate_system': 'head frame', 'unit': 'cm', 'landmark_source': 'file', 'names': design['electrode_names']}
cli = [[cli_design, {fmt: science.export_files(path, fmt) for fmt in formats}, science.export_files(path, 'svg', 'no')],
       [science.design_from(bids, {}), science.design_from([elc], {'regions': '4'}),
        coordinates.place_on_ernie([mm(p) for p in head], {k: mm(p) for k, p in head_marks.items()},
                                   verified_surface(root=ARGS['root']), inp, root=ARGS['root']),
        coordinates.place_on_ernie(design['xyz_mm'], marks, verified_surface(root=ARGS['root']),
                                   dict(inp, unit='mm'), root=ARGS['root'])]]
finish(records=[first, second], cli=json.loads(jsjson.stringify(cli)))
'''


def test_coordinates_are_read_placed_and_exported_as_the_command_line_does(tmp_path, control_pools):
    work = tmp_path / 'files'
    work.mkdir()
    out = fresh(COORDINATES, tmp_path, {'labels': str(LABELS_TSV), 'tmp': str(work), 'root': str(ROOT)})
    first, second = out['records']
    for record in (first, second):
        assert record['error'] is None, record['error']
        left_alone(record, tmp_path, control_pools)
    assert first['value'] == out['cli'][0]
    assert second['value'][:2] == out['cli'][1][:2]
    placed, kept = second['value'][2:]
    assert placed == out['cli'][1][2] and placed['conversion']['input_unit'] == 'cm'
    assert kept == out['cli'][1][3] and kept['conversion'] is None
    design = first['value'][0]
    assert max(sum((a - b) ** 2 for a, b in zip(p, q)) ** .5 for p, q in zip(placed['xyz'], design['xyz_mm'])) < 3
    assert first['value'][1]['svg'][0]['name'] == 'layout.svg'
    assert data_files(tmp_path) == []


# --- Recorded EEG and priors ------------------------------------------------------------------------------------

SUMMARY = r'''
import eeglayoutlab.api as api
progress = []
record = call(lambda: api.summarize_recording(ARGS['edf'], band_hz=(2, 30), epoch_s=1.5, label='api',
                                              progress=lambda f, m: progress.append([f, m])))
from eeglayoutlab.cli import run as cli_run
from eeglayoutlab.jobs.runtime import repository_root
env = cli_run.CliEnvironment(root=repository_root(), python=sys.executable, inputs=None)
worker = cli_run.run_worker_sync(env, cli_run.EEG_DATA_WORKER_SCRIPT,
                                 {'action': 'summary', 'path': ARGS['edf'], 'band_hz': [2, 30], 'epoch_s': 1.5,
                                  'label': 'api'}, threads=1, timeout_ms=600000, label='summary')
finish(record=record, worker=worker, progress=progress)
'''


def test_summarize_recording_gives_the_worker_s_numbers(tmp_path, control_pools):
    from tests.test_eeg_recording import LABELS, signals, write_edf

    edf = tmp_path / 'recording.edf'
    write_edf(edf, LABELS, signals(seconds=40, seed=3))
    out = fresh(SUMMARY, tmp_path, {'edf': str(edf)})
    record = out['record']
    assert record['error'] is None, record['error']
    left_alone(record, tmp_path, control_pools)
    assert record['value']['schema'] == 'eeg-covariance-summary/1' and record['value']['label'] == 'api'
    same_numbers(record['value'], out['worker'])
    assert out['progress'] and all(message == '读取、滤波并分段' for _, message in out['progress'])
    only_caches(tmp_path)


FMRI = r'''
import eeglayoutlab.api as api
from eeglayoutlab.schemas import jsjson
record = call(lambda: [api.project_fmri_peaks(ARGS['table'], rho=0.3, length_mm=30),
                       api.project_fmri_peaks(ARGS['peaks'], title='peaks'),
                       api.project_fmri_volume(ARGS['volume'], stat_threshold=2)])
from eeglayoutlab.adapters.formats.fmri_peaks import parse_fmri_peak_table
from eeglayoutlab.adapters.formats.nifti import decompress_gzip_if_needed
from eeglayoutlab.workflows import fmri_prior
with open(ARGS['volume'], 'rb') as handle:
    volume = decompress_gzip_if_needed(handle.read())
use_case = [fmri_prior.project_mni_peaks_to_data_prior(parse_fmri_peak_table(ARGS['table']), rho=0.3, length_mm=30,
                                                       root=ARGS['root']),
            fmri_prior.project_mni_peaks_to_data_prior(ARGS['peaks'], title='peaks', root=ARGS['root']),
            fmri_prior.nifti_volume_to_data_prior(volume, stat_threshold=2, root=ARGS['root'])]
finish(record=record, use_case=json.loads(jsjson.stringify(use_case)))
'''


def test_the_fmri_priors_are_the_use_case_s(tmp_path, control_pools):
    from eeglayoutlab.adapters.formats.nifti import build_synthetic_fmri_nifti

    peaks = [{'mni_mm': [40, -20, 50], 'stat': 6, 'fwhm_mm': 12}, {'mni_mm': [-30, 20, 40]}]
    volume = tmp_path / 'map.nii.gz'
    volume.write_bytes(gzip.compress(build_synthetic_fmri_nifti(peaks)))
    out = fresh(FMRI, tmp_path, {'table': 'x,y,z,stat\n40,-20,50,6\n-30,20,40,4\n', 'peaks': peaks,
                                 'volume': str(volume), 'root': str(ROOT)})
    record = out['record']
    assert record['error'] is None, record['error']
    left_alone(record, tmp_path, control_pools)
    assert record['value'] == out['use_case']
    assert [len(item['prior']['region_gain']) for item in record['value']] == [7, 7, 7]
    assert data_files(tmp_path) == []


# --- Comparisons ------------------------------------------------------------------------------------------------

def evaluation_result(name: str, field: float, localization: float) -> dict:
    """An ``evaluate_design`` result with what the Pareto report reads."""
    request = {'action': 'evaluate', 'design': {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm',
                                                'unit': 'mm', 'name': name, 'xyz_mm': SIXTEEN,
                                                'region_indices': [0] * 16},
               'radius_mm': 6, 'seed': 42}
    return {'schema': 'design-evaluation/2', 'status': 'completed', 'request': request, 'forward_mode': 'cached_fem',
            'nominal': {'field_relative': field, 'sensitivity_tail': 0.4, 'localization_relative': localization,
                        'p90_mm': 12.5}}


def search_result(field: float, localization: float, seed: int) -> dict:
    """A ``search_layout`` result (16 electrodes, free mode) with what the Pareto report reads."""
    request = {'region_count': 2, 'radius_mm': 35, 'mode': 'whole_surface', 'mask_codes': [], 'electrode_count': 16,
               **({'seed_index': seed} if seed else {})}
    return {'status': 'completed', 'request': request, 'layout': None,
            'metrics': {'field_relative': field, 'sensitivity_tail': 0.3, 'localization_relative': localization,
                        'p90_mm': 15.0},
            'geometry': {'union_area_cm2': 22.5}}


COMPARE = r'''
import eeglayoutlab.api as api
records = [call(lambda: api.rank_results(ARGS['results'], objectives=['field', 'localization', 'electrode_count'])),
           call(lambda: api.rank_results(ARGS['results'][:2], labels=['a', 'b'])),
           call(lambda: api.rank_results(ARGS['files'])),
           call(lambda: api.select_channels(ARGS['summaries'], counts=[4, 8], draws=20, seed=3)),
           call(lambda: api.select_channels([ARGS['summaries']], counts=[6], draws=10)),
           call(lambda: api.rank_results(ARGS['mixed']))]
from eeglayoutlab.cli import science
from eeglayoutlab.core.pareto import pareto_cli_report
from eeglayoutlab.core.recordings.channel_subset import channel_subsets
from eeglayoutlab.schemas import jsjson
files = ARGS['files']
runs = [(f'result {i + 1}', science.read_json(path)) for i, path in enumerate(files)]
summaries = [science.read_json(path) for path in science.summary_files([ARGS['summaries']])]
cli = [pareto_cli_report(runs, 'field,localization,electrode_count'),
       pareto_cli_report([('a', runs[0][1]), ('b', runs[1][1])]),
       pareto_cli_report([(path, science.read_json(path)) for path in files]),
       channel_subsets(training=summaries, test=[], prior=None, counts=[4.0, 8.0], draws=20.0, seed=3.0),
       channel_subsets(training=summaries, test=[], prior=None, counts=[6.0], draws=10.0, seed=None)]
finish(records=records, cli=json.loads(jsjson.stringify(cli)))
'''


def test_rank_results_and_select_channels_are_the_command_line_s(tmp_path, control_pools):
    results = [evaluation_result('a', 0.9, 0.5), evaluation_result('b', 0.8, 0.7), search_result(0.85, 0.6, 0),
               search_result(0.87, 0.62, 1), search_result(0.86, 0.58, 2)]
    files = []
    for i, result in enumerate(results):
        run = api._run_of(result, f'result {i + 1}')
        path = tmp_path / f'run-{i}.json'
        path.write_text(jsjson.stringify(run, indent=2) + '\n', encoding='utf-8')
        files.append(str(path))
    mixed = [results[0], {**results[1], 'request': {**results[1]['request'], 'noise_model': {
        'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}}}]
    out = fresh(COMPARE, tmp_path, {'results': results, 'files': files, 'summaries': str(PRIOR_SUMMARIES),
                                    'mixed': mixed})
    *records, mixed_record = out['records']
    for record in records:
        assert record['error'] is None, record['error']
        left_alone(record, tmp_path, control_pools)
    assert [record['value'] for record in records] == out['cli']
    merged = [row for row in records[0]['value']['rows'] if 'seeds' in row]
    assert merged and merged[0]['seeds'] == [0, 1, 2]
    assert mixed_record['error']['type'] == 'ValueError' and 'one condition at a time' in mixed_record['error']['message']
    left_alone(mixed_record, tmp_path, control_pools)
    assert data_files(tmp_path) == []
