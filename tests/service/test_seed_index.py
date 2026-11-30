"""The search seed index in the service (plan 0005 slice 12, decisions S1 to S5), Python alone: Node refuses the field
(the departures are listed in tests/schema_parity/divergences.json; test_radius_search.py has the normalizer table).

- The result check compares the worker's echo with the canonical request, seed index included.
- The library labels a search at seed index N with `` · 搜索种子N`` and keeps the index in its request alone: the
  record has the members of a seed-0 record (a new member would change every radius parent's digest).
- A search at another seed index is an editor parent and a signal-simulation layout like the seed-0 one: an 8-electrode
  search at seed index 1 (v2) and a 64-electrode one at seed index 2 (v1 and v2).
- Sweeps: ``seed_indices`` (1 to 10 values of 0 to 9, deduplicated and sorted, ``[0]`` when absent); the expansion
  gives each seed its run, the seed-0 run's request without ``seed_index``; a slice 11 record (``seed_indices`` ``[0]``)
  reads with the same runs and keys; over HTTP, a sweep of 2 counts x 3 seeds runs 6 searches through one warm worker
  and its seed-0 runs are the stored results of an earlier one-seed sweep.
- The command line: ``--seed-index 0`` is the request without it, ``--seed-index 3`` puts ``seed_index`` last and
  ``--seed-index 10`` and an empty or blank value are refused before the worker starts.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from unittest import mock

import pytest

from .key_parity_support import require

require('fastapi')
require('httpx')
require('pydantic')

from eeglayoutlab.cli import run as cli_run  # noqa: E402
from eeglayoutlab.cli.science import parse_science_args  # noqa: E402
from eeglayoutlab.jobs.editor import EditorJobs  # noqa: E402
from eeglayoutlab.jobs.editor_records import parents as editor_parents  # noqa: E402
from eeglayoutlab.jobs.integrity import InputIntegrity  # noqa: E402
from eeglayoutlab.jobs.library import Library, seed_label  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache, RadiusResultError, validate_worker_result  # noqa: E402
from eeglayoutlab.jobs.reception import ReceptionError, ReceptionJobs  # noqa: E402
from eeglayoutlab.jobs.reception_records import reception_layouts  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.jobs.slot import ExecutionSlot  # noqa: E402
from eeglayoutlab.schemas import jsjson, radius_sweep as sweep  # noqa: E402
from eeglayoutlab.schemas.options import SEED_INDEX_VALUE  # noqa: E402
from eeglayoutlab.schemas.radius_search import normalize_request, submitted_request  # noqa: E402
from eeglayoutlab.server import radius_sweeps as sweeps  # noqa: E402

from .editor_support import _provenance, evaluate as editor_evaluate, prepare  # noqa: E402
from .library_support import forward_inputs, grid, radius_result, write_cache  # noqa: E402
from .reception_support import reception_root, single, v1  # noqa: E402
from .sweep_support import SWEEPS, body, post, sweep_body, sweep_root, sweep_serving, wait_sweep, worker_log  # noqa: E402
from .test_editor_k import evaluate as k_evaluate, k_result  # noqa: E402

AL_AR = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']}
# The seed searches by name: the request (normalized here) and its electrode count.
SEED_REQUESTS = {
    'k8-seed0': {**AL_AR, 'electrode_count': 8},
    'k8-seed1': {**AL_AR, 'electrode_count': 8, 'seed_index': 1},
    'seed0': dict(AL_AR),
    'seed2': {**AL_AR, 'seed_index': 2},
}


# --- The result check -------------------------------------------------------------------------------------------

def test_the_result_check_compares_the_echoed_seed_index():
    plain, seeded = normalize_request(AL_AR), normalize_request({**AL_AR, 'seed_index': 2})
    assert list(seeded)[-1] == 'seed_index'
    validate_worker_result(radius_result(seeded), seeded)
    validate_worker_result({**radius_result(seeded), 'request': {**seeded, 'seed_index': 2.0}}, seeded)
    for echo, request in ((plain, seeded), ({**plain, 'seed_index': 1}, seeded), (seeded, plain)):
        with pytest.raises(RadiusResultError, match='^结果配置不一致$'):
            validate_worker_result({**radius_result(request), 'request': echo}, request)
    # A worker echo of seed index 0 normalizes to the request of before.
    validate_worker_result({**radius_result(plain), 'request': {**plain, 'seed_index': 0}}, plain)


# --- The library, the editor and signal simulation --------------------------------------------------------------

def seed_parents(tree: str) -> dict[str, str]:
    """Writes the seed searches (with region patches) into the root ``tree``; returns their ids by name."""
    radius = RadiusCache(tree, 'python3')
    code, provenance = radius.get_identity(), _provenance(Path(tree))
    ids = {}
    for index, (name, raw) in enumerate(SEED_REQUESTS.items()):
        request = normalize_request(raw)
        ids[name] = radius.identity_for(request, code)[1]
        if 'electrode_count' in request:
            result = k_result(request, provenance, True)
        else:
            result = radius_result(request, provenance)
            result['layout'].update(regionPatchVertexIndices=[[k * 10 + j for j in range(3)] for k in range(2)],
                                    regionAreasCm2=[12.5, 12.5])
        write_cache(Path(tree), ids[name], request, result, f'2026-11-{25 + index:02d}T09:00:00Z')
    return ids


@pytest.fixture(scope='module')
def seed_root(tmp_path_factory):
    built = reception_root(tmp_path_factory.mktemp('seed-index'))
    return {**built, 'seeds': seed_parents(built['tree'])}


def _library(built: dict) -> Library:
    config = runtime_config(built['root'], 'python3', env={})
    return Library(config.repository_root, config)


def test_the_library_labels_a_seed_search_and_keeps_the_index_in_its_request(seed_root):
    library, seeds = _library(seed_root), seed_root['seeds']
    assert len(set(seeds.values())) == 4  # the seed index is in the key
    records = {name: library.get(id) for name, id in seeds.items()}
    assert records['k8-seed1']['label'] == '2区 · AL + AR · 半径≤35 mm · 8导 · 搜索种子1'
    assert records['seed2']['label'] == '2区 · AL + AR · 半径≤35 mm · 搜索种子2'
    assert records['seed0']['label'] == '2区 · AL + AR · 半径≤35 mm'
    for seeded, plain in (('k8-seed1', 'k8-seed0'), ('seed2', 'seed0')):
        assert list(records[seeded]) == list(records[plain])  # no member of its own
        assert records[seeded]['compatible'] is records[plain]['compatible'] is True
        assert records[seeded]['spacing_mm'] == 4 and list(records[seeded]['request'])[-1] == 'seed_index'
    rows = {row['id']: row for row in library.list()['records']}
    assert rows[seeds['seed2']]['label'].endswith(' · 搜索种子2') and rows[seeds['seed2']]['request']['seed_index'] == 2
    assert [seed_label(value) for value in (1, 9, 2.0, 0, None, 10, True, '3')] == [
        '搜索种子1', '搜索种子9', '搜索种子2', '', '', '', '', '']


def _editor(built: dict) -> EditorJobs:
    config = runtime_config(built['root'], 'python3', env={})
    return EditorJobs(config.repository_root, config.native_python, Library(config.repository_root, config))


def test_a_seed_search_is_an_editor_parent(seed_root):
    service, seeds = _editor(seed_root), seed_root['seeds']
    listed = {row['id'] for row in editor_parents(service.library)}
    assert set(seeds.values()) <= listed
    for name, count in (('k8-seed1', 8), ('seed2', 64)):
        prepared = asyncio.run(service.context(prepare(seeds[name])))
        assert prepared['parent']['request'] == normalize_request(SEED_REQUESTS[name])
        digest = prepared['parent_digest']
        request = k_evaluate(seeds[name], digest, 8, (0,)) if count == 8 else editor_evaluate(seeds[name], digest, (0,))
        evaluated = asyncio.run(service.context(request))
        assert evaluated['identity'] == prepared['identity'] and evaluated['key'] != prepared['key']


def _reception_context(built: dict, request: dict):
    config = runtime_config(built['root'], None, env={})

    async def run():
        service = ReceptionJobs(config.repository_root, config.native_python, Library(config.repository_root, config),
                                compute_python=config.python, execution_slot=ExecutionSlot())
        try:
            return await service.context(service.normalize(request))
        except ReceptionError as error:
            return str(error)
        finally:
            await service.aclose()
    return asyncio.run(run())


def test_a_seed_search_is_a_signal_simulation_layout(seed_root):
    seeds = seed_root['seeds']
    listed = {row['id'] for row in reception_layouts(_library(seed_root))['records']}
    assert set(seeds.values()) <= listed
    for name, requests in (('k8-seed1', (single,)), ('seed2', (single, v1))):
        for make in requests:
            outcome = _reception_context(seed_root, make(seeds[name]))
            assert isinstance(outcome, dict), (name, make.__name__, outcome)
            assert outcome['record']['request'] == normalize_request(SEED_REQUESTS[name])
    keys = {_reception_context(seed_root, single(seeds[name]))['key'] for name in seeds}
    assert len(keys) == 4


# --- Sweeps -----------------------------------------------------------------------------------------------------

BASE = {'electrode_counts': [8], 'radii_mm': [35], 'regions': [{'mode': 'preset', 'mask_codes': ['AL', 'AR']}]}


def test_the_seed_indices_are_deduplicated_sorted_and_bounded():
    assert sweep.normalize_sweep(BASE)['seed_indices'] == [0]
    assert sweep.normalize_sweep({**BASE, 'seed_indices': None})['seed_indices'] == [0]
    assert sweep.normalize_sweep({**BASE, 'seed_indices': [2, 0, 2]})['seed_indices'] == [0, 2]
    assert sweep.normalize_sweep({**BASE, 'seed_indices': [1.0, 0.0]})['seed_indices'] == [0, 1]
    assert sweep.normalize_sweep({**BASE, 'seed_indices': list(range(9, -1, -1))})['seed_indices'] == list(range(10))
    for seeds in ([], [10], [-1], [0.5], ['1'], [True], [None], 0, '0', list(range(10)) + [0]):
        with pytest.raises(ValueError) as caught:
            sweep.normalize_sweep({**BASE, 'seed_indices': seeds})
        assert str(caught.value) == sweep.SEEDS == '种子编号列表须为0–9中的1–10个值', seeds
    # The 500 limit counts the seeds: 2 counts x 9 radii x 9 sets x 3 seeds = 486 runs, 10 radii 540.
    sets = [{'mode': 'preset', 'mask_codes': [code]} for code in ('PL', 'PR', 'AL', 'AR', 'FL', 'FM', 'FR', 'OL', 'OR')]
    three = {'electrode_counts': [8, 16], 'radii_mm': list(range(15, 65, 5)), 'regions': sets, 'seed_indices': [0, 1, 2]}
    assert sweep.run_count(sweep.normalize_sweep({**three, 'radii_mm': list(range(15, 60, 5))})) == 486
    with pytest.raises(ValueError) as caught:
        sweep.normalize_sweep(three)
    assert str(caught.value) == sweep.TOO_MANY.format(n=540)
    assert sweep.run_count(sweep.normalize_sweep({**three, 'seed_indices': [0]})) == 180


def test_each_seed_has_its_run_and_seed_0_is_the_request_of_before():
    runs = sweep.expand(sweep.normalize_sweep({**BASE, 'electrode_counts': [16, 8], 'seed_indices': [1, 0]}))
    assert [(run['axes']['electrode_count'], run['axes']['seed_index']) for run in runs] == [
        (8, 0), (8, 1), (16, 0), (16, 1)]
    assert runs[0]['request'] == {**AL_AR, 'electrode_count': 8}
    assert runs[1]['request'] == {**AL_AR, 'electrode_count': 8, 'seed_index': 1}
    assert list(runs[1]['request'])[-1] == 'seed_index'
    for run in runs:
        assert jsjson.stringify(submitted_request(run['request'])) == jsjson.stringify(run['request'])
    spaced = sweep.expand(sweep.normalize_sweep({**BASE, 'seed_indices': [3], 'min_spacing_mm': 10}))
    assert list(spaced[0]['request'])[-2:] == ['min_spacing_mm', 'seed_index']


@pytest.fixture
def site(tmp_path):
    root, workspace = tmp_path / 'root', tmp_path / 'workspace'
    root.mkdir()
    workspace.mkdir()
    sweep_root(root)
    return root, workspace


def _record(workspace: Path, id: str) -> dict:
    return jsjson.parse((workspace / 'sweeps' / id / 'sweep.json').read_text(encoding='utf-8'))


def _create(client, value) -> dict:
    response = post(client, SWEEPS, value)
    assert response.status_code == 201, response.text
    return body(response)['sweep']


def test_a_three_seed_sweep_runs_each_seed_and_reuses_the_seed_0_results(site):
    root, workspace = site
    one = sweep_body(radii_mm=[35])
    with sweep_serving(root, workspace) as (app, client):
        first = wait_sweep(client, _create(client, one)['id'])
        # The record of a one-seed sweep is the slice 11 one: seed_indices [0], requests and keys without the index.
        assert first['input']['seed_indices'] == [0] and first['counts']['completed'] == 2
        record = _record(workspace, first['id'])
        assert sweeps.validate_record(record, first['id']) == record
        for run in record['runs']:
            assert run['axes']['seed_index'] == 0 and 'seed_index' not in run['request']
            assert run['key'] == app.compute.radius.identity_for(submitted_request(run['request']))[1]
        done = wait_sweep(client, _create(client, {**one, 'seed_indices': [2, 0, 1]})['id'])
        assert done['input']['seed_indices'] == [0, 1, 2]
        assert done['status'] == 'completed' and done['counts']['total'] == 6 and done['counts']['completed'] == 6
        assert [(run['axes']['electrode_count'], run['axes']['seed_index'], run['cached']) for run in done['runs']] == [
            (8, 0, True), (8, 1, False), (8, 2, False), (16, 0, True), (16, 1, False), (16, 2, False)]
        assert [run['key'] for run in done['runs'] if run['axes']['seed_index'] == 0] == [
            run['key'] for run in first['runs']]
        assert len({run['key'] for run in done['runs']}) == 6
        requests = [entry['request'] for entry in worker_log(root) if entry['event'] == 'request']
        assert len(requests) == 2 + 4
        assert [request.get('seed_index') for request in requests[2:]] == [1, 2, 1, 2]
        assert all(list(request)[-1] == 'seed_index' for request in requests[2:])
        # The completed seed runs read back from the record as written.
        assert _record(workspace, done['id'])['input']['seed_indices'] == [0, 1, 2]


# --- The command line -------------------------------------------------------------------------------------------

def test_the_command_line_takes_the_seed_index_and_refuses_before_the_worker(tmp_path):
    options = {'regions': '2', 'radius': '35', 'mode': 'preset', 'masks': 'AL,AR', 'electrodes': '8'}
    plain = submitted_request(cli_run.search_request_from_options(options))
    for zero in ('0', '0.0', '-0'):
        assert submitted_request(cli_run.search_request_from_options({**options, 'seed-index': zero})) == plain
    seeded = submitted_request(cli_run.search_request_from_options({**options, 'seed-index': '3'}))
    assert seeded == {**plain, 'seed_index': 3} and list(seeded)[-1] == 'seed_index'
    spaced = submitted_request(cli_run.search_request_from_options({**options, 'seed-index': '3', 'min-spacing': '10'}))
    assert list(spaced)[-2:] == ['min_spacing_mm', 'seed_index']
    command = ['search', '--regions', '2', '--radius', '35', '--mode', 'whole_surface', '--seed-index', '3']
    assert parse_science_args(command)[2]['seed-index'] == '3'
    root = tmp_path / 'root'
    forward_inputs(root)
    env = cli_run.CliEnvironment(str(root), sys.executable, InputIntegrity(str(root)))
    # An empty or blank value is refused too (JavaScript's Number('') is 0, which would run seed 0 without a word).
    for bad in ('10', '-1', '1.5', 'one', '', ' ', '\t'):
        with mock.patch.object(cli_run, 'runtime_identity', side_effect=AssertionError('the worker started')):
            with pytest.raises(ValueError) as caught:
                cli_run.search_one(env, cli_run.search_request_from_options({**options, 'seed-index': bad}))
        assert str(caught.value) == SEED_INDEX_VALUE == '搜索种子编号只支持0–9的整数', bad
