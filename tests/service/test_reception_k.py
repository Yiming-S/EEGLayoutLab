"""Signal simulation of layouts of 8 to 63 electrodes (plan 0005 slice 8, decision K2): Python only.

Node's reception service takes 64-point layouts; the Python service's v2 also takes a completed radius search with an
``electrode_count`` of 8 to 63 and that many points, and a saved coordinate evaluation of 8 to 63 points, under
Node's other rules (independent noise, no data prior or evaluation condition; the legacy multi-source protocol for
evaluations only). Here, on a reception root (``reception_support.reception_root``) with the K radius caches of the
editor's tests (``test_editor_k.k_parents``) and K-point evaluations added (``k_designs``): the layouts listing
(64-point rows and their order unchanged), the count rule, the context, the result check (K received candidate
channels, 64 reconstructed and standard64 ones), a job on the stand-in worker and its saved result, and the routes:
listing, jobs, refusals with their messages, the original download and project entries of a K layout and of its
signal result. The 64-electrode behaviour is Node's and is compared with Node in test_source.py, test_key_parity.py
and test_compute_routes.py.
"""
from __future__ import annotations

import asyncio
import copy
from pathlib import Path
from typing import Any

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs.identity import request_key  # noqa: E402
from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.reception import (  # noqa: E402
    K_WAVEFORMS, LEGACY_MULTI, NOISE, V2_LAYOUT, ReceptionError, ReceptionJobs, ReceptionResultError,
    reception_electrode_count, validate_reception_result,
)
from eeglayoutlab.jobs.reception_records import reception_layouts  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.jobs.slot import ExecutionSlot  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.source_reception import normalize_reception_request  # noqa: E402

from .key_parity_support import PRIOR, SPATIAL  # noqa: E402
from .library_support import GRID, design_record, k_robustness_block  # noqa: E402
from .radius_support import SETTLE, until  # noqa: E402
from .reception_support import (  # noqa: E402
    cross, fixture, multi, parent_records, reception_root, single, v1,
)
from .test_editor_k import K_REQUESTS, k_parents  # noqa: E402
from .key_parity_support import SOURCE_V2_JOBS  # the record trees, by the layout in force

# The K-point coordinate evaluations by name: the point count and the request's other members.
K_DESIGNS: dict[str, tuple[int, dict]] = {
    'design-k16': (16, {}),
    'design-k8': (8, {}),
    'design-k16-robust': (16, {'robustness': 'standard/2'}),  # a summary, not a condition
    'design-k16-noise': (16, {'noise_model': SPATIAL}),
    'design-k16-prior': (16, {'data_prior': PRIOR}),
}
# What signal simulation takes: the K searches under independent noise without a data prior (region patches are
# the editor's concern, not the reception's), the K evaluations under the default protocol.
K_SEARCHES = ('k8', 'k16', 'k24-three', 'k8-unpatched')
K_EVALUATIONS = ('design-k16', 'design-k8', 'design-k16-robust')
K_TAKEN = K_SEARCHES + K_EVALUATIONS
K_NOISE = ('k16-prior', 'k16-spatial', 'k8-prior-iid')  # searched under a data prior or correlated noise
K_CONDITIONS = ('design-k16-noise', 'design-k16-prior')  # evaluated under another condition


def k_design_request(name: str, count: int, **extra: Any) -> dict:
    from eeglayoutlab.jobs.design_result import normalize_design_request

    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': name,
              'xyz_mm': GRID[:count], 'region_indices': [float(i >= count // 2) for i in range(count)]}
    return normalize_design_request({'action': 'evaluate', 'radius_mm': 6.0, 'seed': 42.0, 'design': design, **extra})


def k_designs(tree: Path) -> dict[str, str]:
    """Writes the K-point evaluations (``library_support.design_record`` with ``count`` evaluated points) into
    ``tree``; returns their keys by name."""
    keys = {}
    for index, (name, (count, extra)) in enumerate(K_DESIGNS.items()):
        def change(cache: dict, count: int = count, robust: bool = 'robustness' in extra) -> None:
            result = cache['result']
            result['evaluated_xyz_mm'] = result['evaluated_xyz_mm'][:count]
            if robust:
                result['robustness'] = k_robustness_block(count)
            cache['result_sha256'] = jsjson.sha256_hex(result)
        keys[name] = design_record(tree, k_design_request(name, count, **extra),
                                   finished_at=f'2026-11-{10 + index:02d}T00:00:00Z', change=change)
    return keys


def _config(built: dict):
    return runtime_config(built['root'], None, env={})


def _library(built: dict) -> Library:
    config = _config(built)
    return Library(config.repository_root, config)


def _service(built: dict, **options: Any) -> ReceptionJobs:
    config = _config(built)
    options.setdefault('execution_slot', ExecutionSlot())
    return ReceptionJobs(config.repository_root, config.native_python, Library(config.repository_root, config),
                         compute_python=config.python, **options)


def _outcome(built: dict, request: dict) -> Any:
    """The context of ``request`` (normalized), or the refusal's message."""
    async def run() -> Any:
        service = _service(built)
        try:
            return await service.context(service.normalize(request))
        except ReceptionError as error:
            return str(error)
        finally:
            await service.aclose()
    return asyncio.run(run())


@pytest.fixture(scope='module')
def k_root(tmp_path_factory):
    """A reception root with its 64-point parents and the K searches and evaluations; ``before`` is its layouts
    listing before the K records were written."""
    built = reception_root(tmp_path_factory.mktemp('reception-k'))
    before = reception_layouts(_library(built))
    ids = {**built['ids'], **k_parents(built['tree']), **k_designs(Path(built['tree']))}
    return {**built, 'ids': ids, 'before': before, 'records': parent_records(built['root'], ids)}


# --- The listing and the count rule -----------------------------------------------------------------------------

def test_the_layouts_add_k_searches_and_evaluations_and_keep_the_64_electrode_rows_in_their_order(k_root):
    ids, records = k_root['ids'], k_root['records']
    listed = reception_layouts(_library(k_root))
    k_ids = {ids[name] for name in (*K_REQUESTS, *K_DESIGNS)}
    rows = listed['records']
    assert [row for row in rows if row['id'] not in k_ids] == k_root['before']['records']
    assert listed['warnings'] == k_root['before']['warnings']
    # The library's own members (its dataset counts include the K records).
    assert {key: value for key, value in listed.items() if key != 'records'} == \
        {key: value for key, value in _library(k_root).list().items() if key != 'records'}
    assert {row['id'] for row in rows if row['id'] in k_ids} == {ids[name] for name in K_TAKEN}
    # The searches among the library's radius and strict-area rows, in its order; the evaluations after them.
    library = [row['id'] for row in _library(k_root).list()['records']]
    searches = [row['id'] for row in rows if row['dataset_id'] != 'design_evaluation']
    assert searches == [id for id in library if id in set(searches)]
    kinds = [row['dataset_id'] == 'design_evaluation' for row in rows]
    assert kinds == sorted(kinds)
    for name in K_SEARCHES:
        row = next(row for row in rows if row['id'] == ids[name])
        assert row['request']['electrode_count'] == K_REQUESTS[name]['electrode_count'] == \
            len(records[name]['layout']['xyzMm'])
    for name in K_EVALUATIONS:
        row = next(row for row in rows if row['id'] == ids[name])
        # The library's row of a K evaluation: its summary, then its electrode count.
        assert list(row)[-1] == 'electrode_count' and row['electrode_count'] == K_DESIGNS[name][0]
        assert {key: value for key, value in row.items() if key != 'electrode_count'} == \
            {key: value for key, value in records[name].items() if key not in ('layout', 'provenance')}
    assert all('electrode_count' not in row for row in rows if row['dataset_id'] == 'design_evaluation'
               and row['id'] not in k_ids)


def test_the_count_rule():
    def record(count: int, dataset: str = 'cache', electrode_count: Any = 'same') -> dict:
        value = {'dataset_id': dataset, 'layout': {'xyzMm': GRID[:count]}}
        if dataset == 'cache':
            value['request'] = {'electrode_count': count if electrode_count == 'same' else electrode_count}
        elif electrode_count != 'same':
            value['request'] = {'electrode_count': electrode_count}
        return value
    assert [reception_electrode_count(record(n)) for n in (8, 16, 63)] == [8, 16, 63]
    assert [reception_electrode_count(record(n, 'design_evaluation')) for n in (8, 16, 63)] == [8, 16, 63]
    # 64 points and every other record are Node's to decide.
    assert reception_electrode_count(record(64)) is None
    assert reception_electrode_count({'dataset_id': 'cache', 'layout': {'xyzMm': GRID + GRID[:1]},
                                      'request': {'electrode_count': 65}}) is None
    assert reception_electrode_count(record(7)) is None and reception_electrode_count(record(7, 'design_evaluation')) is None
    assert reception_electrode_count(record(16, electrode_count=15)) is None
    assert reception_electrode_count(record(16, electrode_count='16')) is None
    assert reception_electrode_count(record(16, electrode_count=None)) is None
    assert reception_electrode_count(record(16, 'design_evaluation', electrode_count=16)) is None
    assert reception_electrode_count(record(16, 'strict_area')) is None
    assert reception_electrode_count(record(16, 'offline_radius')) is None
    assert reception_electrode_count({'dataset_id': 'cache', 'layout': {'xyzMm': {'length': 16}},
                                      'request': {'electrode_count': 16}}) is None
    for value in (None, {}, [], 'cache', {'layout': None}):
        assert reception_electrode_count(value) is None
    assert K_WAVEFORMS.format(16) == '16通道波形无效'


def test_a_project_summary_says_whether_signal_simulation_takes_a_k_layout(tmp_path):
    """The layout summary's ``simulation`` (check-project-workflow.mjs:96 for 64 points): ``true`` for a layout of 8
    to 63 electrodes that the reception context takes (a K search or a K-point evaluation without a noise model,
    data prior or evaluation condition), ``false`` for the others; 64 points and the other records keep Node's
    rule."""
    from eeglayoutlab.server.workspace_projects import ProjectService

    def search(id: str, count: int, **request: Any) -> dict:
        return {'id': id, 'status': 'completed', 'dataset_id': 'cache', 'layout': {'xyzMm': GRID[:count]},
                'region_count': 2, 'request': {'region_count': 2, 'electrode_count': count, **request}}

    def evaluation(id: str, count: int, **extra: Any) -> dict:
        return {'id': id, 'status': 'completed', 'dataset_id': 'design_evaluation', 'layout': {'xyzMm': GRID[:count]},
                'region_count': 2, 'request': None, **extra}
    cases = [
        (search('1' * 64, 16), True), (search('2' * 64, 8), True),
        (search('3' * 64, 16, noise_model=SPATIAL), False), (search('4' * 64, 16, data_prior=PRIOR), False),
        (evaluation('5' * 64, 16), True), (evaluation('6' * 64, 63), True),
        (evaluation('7' * 64, 16, evaluation_condition={'noise_model': SPATIAL}), False),
        # Not K layouts, so Node's rule (64 points of a compared dataset, no noise model).
        ({**search('8' * 64, 16), 'request': {'region_count': 2, 'electrode_count': 15}}, False),
        (evaluation('9' * 64, 7), False), (evaluation('a' * 64, 64), True),
        ({**search('b' * 64, 16), 'dataset_id': 'strict_area'}, False),
    ]
    records = {record['id']: record for record, _ in cases}

    class Stand:
        root = '/unused'

        async def get(self, id, *, include_geometry=False):
            return records.get(id)

    async def bundle(root, value, python):
        return {'record': value}

    service = ProjectService(directory=str(tmp_path / 'projects'), library=Stand(), python='unused', bundle=bundle,
                             delivery=object())

    async def summary(record_id: str) -> dict:
        return (await service.resolve_snapshot({'kind': 'layout', 'record_id': record_id}))['summary']
    for record, taken in cases:
        found = asyncio.run(summary(record['id']))
        assert found['simulation'] is taken, record['id']
        assert found['electrode_count'] == len(record['layout']['xyzMm'])
        assert list(found) == ['protocol', 'electrode_count', 'region_count', 'simulation']


# --- The context ------------------------------------------------------------------------------------------------

def _requests(id: str) -> dict[str, dict]:
    """v2's requests of the reception page and the API: with the atlas definition and without it."""
    return {'single': single(id), 'single-atlas': single(id, region_definition='dk40-six-roi-v1'),
            'multi': multi(id), 'multi-legacy': multi(id, definition=False),
            'cross': cross(id, ['frontal', 'occipital']), 'cross-legacy': cross(id, ['frontal'], definition=False)}


def test_a_k_layout_has_a_v2_context_under_nodes_other_rules(k_root):
    ids, records = k_root['ids'], k_root['records']
    keys = set()
    for name in K_TAKEN:
        evaluation = name.startswith('design-')
        for kind, request in _requests(ids[name]).items():
            outcome = _outcome(k_root, request)
            if kind == 'multi-legacy' and not evaluation:  # a library layout's multi_source needs the atlas
                assert outcome == LEGACY_MULTI, (name, kind)
                continue
            assert isinstance(outcome, dict), (name, kind, outcome)
            assert outcome['record'] == records[name], (name, kind)
            identity = outcome['identity']
            assert identity['layout'] == records[name]['layout'] and len(identity['layout']['xyzMm']) < 64
            assert outcome['key'] == request_key(normalize_reception_request(request), identity)
            keys.add(outcome['key'])
    assert len(keys) == 4 * 5 + 3 * 6
    # The noise rule, as for 64 points and before the multi-source protocol.
    for name in (*K_NOISE, *K_CONDITIONS):
        for kind, request in _requests(ids[name]).items():
            assert _outcome(k_root, request) == NOISE, (name, kind)
    # The same evaluation's 64-point twin and a 64-point search keep Node's context (compared with Node elsewhere).
    for name in ('design', 'cache'):
        assert isinstance(_outcome(k_root, single(ids[name])), dict), name


def test_v1_keeps_its_64_point_context(k_root):
    """v1 is Node's: its context reads no point count (Node's ``sourceContext``), and its worker refuses a K layout
    (test_source_reception_k.py); the reception page sends v2 only."""
    ids = k_root['ids']
    for name in ('k16', 'k8'):
        outcome = _outcome(k_root, v1(ids[name]))
        assert isinstance(outcome, dict) and len(outcome['record']['layout']['xyzMm']) < 64, name
    assert _outcome(k_root, v1(ids['k16-spatial'])) == NOISE


# --- The result check -----------------------------------------------------------------------------------------------

K_LAYOUT = {'xyzMm': [[i * 5, 0, 0] for i in range(16)], 'referenceXyzMm': [[i * 5, 1, 0] for i in range(64)],
            'regionIndices': [i % 2 for i in range(16)]}
K_RECORD = {'id': 'a' * 64, 'layout': K_LAYOUT}


def _set(result: dict, side: str, trace: str, rows: int) -> dict:
    changed = copy.deepcopy(result)
    changed['waveforms'][side][trace] = [[1] * 400 for _ in range(rows)]
    return changed


def _refusal(result: Any, request: dict, record: dict) -> str:
    with pytest.raises(ReceptionResultError) as caught:
        validate_reception_result(result, request, record)
    return str(caught.value)


def test_a_k_result_has_k_received_candidate_channels_and_64_reconstructed_and_standard64_ones():
    requests = [normalize_reception_request(request) for request in _requests('a' * 64).values()]
    for request in requests:
        result = fixture(request, K_LAYOUT)
        assert [len(result['waveforms']['candidate'][name]) for name in ('brain_uv', 'reconstructed_brain_uv')] == [16, 64]
        validate_reception_result(result, request, K_RECORD)
        for trace in ('brain_uv', 'ecg_uv', 'eog_uv', 'noise_uv'):
            for rows in (64, 15, 17):
                assert _refusal(_set(result, 'candidate', trace, rows), request, K_RECORD) == '16通道波形无效'
            assert _refusal(_set(result, 'baseline', trace, 16), request, K_RECORD) == '64通道波形无效'
        for trace in ('reconstructed_brain_uv', 'reconstructed_ecg_uv', 'reconstructed_eog_uv', 'reconstructed_noise_uv'):
            for side in ('candidate', 'baseline'):
                assert _refusal(_set(result, side, trace, 16), request, K_RECORD) == '64通道波形无效'
        bad = copy.deepcopy(result)
        bad['waveforms']['candidate']['brain_uv'][3] = [1] * 399
        assert _refusal(bad, request, K_RECORD) == '16通道波形无效'
        # A 64-channel result is not one of this layout, and the frozen points are still the record's.
        assert _refusal(fixture(request, {**K_LAYOUT, 'xyzMm': [[i * 5, 0, 0] for i in range(64)],
                                          'regionIndices': [i % 2 for i in range(64)]}), request, K_RECORD) == \
            '源实验替换了冻结点位'
    # The v1 validator counts the same way (its worker never writes a K result).
    request = normalize_reception_request(v1('a' * 64))
    validate_reception_result(fixture(request, K_LAYOUT), request, K_RECORD)
    # A layout of 7 or 64 points is checked with Node's 64.
    for count in (7, 64):
        layout = {**K_LAYOUT, 'xyzMm': [[i * 5, 0, 0] for i in range(count)],
                  'regionIndices': [i % 2 for i in range(count)]}
        record = {'id': 'a' * 64, 'layout': layout}
        result = fixture(requests[0], layout)
        assert len(result['waveforms']['candidate']['brain_uv']) == 64
        validate_reception_result(result, requests[0], record)
        assert _refusal(_set(result, 'candidate', 'brain_uv', count if count < 64 else 16), requests[0], record) == \
            '64通道波形无效'


# --- A job ------------------------------------------------------------------------------------------------------

def test_a_k_job_runs_on_the_stand_in_worker_and_its_saved_result_reads_back(tmp_path):
    built = reception_root(tmp_path / 'root')
    ids = {**built['ids'], **k_parents(built['tree']), **k_designs(Path(built['tree']))}
    records = parent_records(built['root'], ids)

    async def scenario():
        service = _service(built, execution_slot=None, timeout_ms=60000)
        try:
            for name, request in (('k16', single(ids['k16'])), ('design-k8', multi(ids['design-k8'], definition=False)),
                                  ('k24-three', cross(ids['k24-three'], ['frontal', 'occipital']))):
                started = await service.submit(request)
                await until(lambda: service.active is None, SETTLE)
                job = service.jobs[started['job']['id']]
                assert (job.status, job.message) == ('completed', '源—接收对照已计算并保存'), (name, job.message)
                normalized = normalize_reception_request(request)
                assert job.result == fixture(normalized, records[name]['layout'])
                count = len(records[name]['layout']['xyzMm'])
                assert len(job.result['waveforms']['candidate']['brain_uv']) == count < 64
                cache = Path(built['tree']) / SOURCE_V2_JOBS / job.key / 'cache.json'
                assert cache.is_file()
                assert await service.saved_result(job.key, request) == job.result
                hit = await service.lookup(request)
                assert hit['hit'] is True, name
            # The saved layout is checked with its own count: K distinct points and K labels.
            stored = jsjson.parse(cache.read_text(encoding='utf-8'))
            stored['result']['layout']['regionIndices'] = stored['result']['layout']['regionIndices'][:-1]
            from eeglayoutlab.jobs.reception import _hash
            stored['result_sha256'] = _hash(stored['result'])
            cache.write_bytes(jsjson.stringify(stored).encode('utf-8'))
            with pytest.raises(ReceptionError):
                await service.saved_result(job.key, request)
        finally:
            await asyncio.wait_for(service.aclose(), SETTLE)
    asyncio.run(scenario())


# --- The routes -------------------------------------------------------------------------------------------------

SR = '/api/source-reception'


def test_the_routes_list_run_download_and_save_a_k_simulation(tmp_path):
    require('fastapi')
    require('httpx')
    from eeglayoutlab.server.delivery import validate_research_delivery

    from .compute_support import RUNTIME_LOCK, data_manifest, json_body, poll, post, serving
    from .library_support import write

    built = reception_root(tmp_path / 'root')
    root = Path(built['tree'])
    ids = {**built['ids'], **k_parents(str(root)), **k_designs(root)}
    write(root, 'data/manifest.json', data_manifest(root))  # what a delivery reads (compute_support.project_compute_root)
    write(root, 'configs/runtime/manifest.json', RUNTIME_LOCK)
    records = parent_records(str(root), ids)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()

    def error(response) -> tuple[int, str]:
        return response.status_code, json_body(response)['error']

    with serving(root, workspace) as (app, client):
        listed = {row['id'] for row in json_body(client.get(f'{SR}/layouts'))['records']}
        assert {ids[name] for name in K_TAKEN} <= listed
        assert not listed & {ids[name] for name in (*K_NOISE, *K_CONDITIONS)}

        request = single(ids['k16'], region_definition='dk40-six-roi-v1')
        job = json_body(post(client, f'{SR}/jobs', request))['job']
        done = poll(client, job['id'], kind='source-reception')
        assert (done['status'], done['message']) == ('completed', '源—接收对照已计算并保存'), done['message']
        waves = done['result']['waveforms']
        assert [len(waves['candidate'][name]) for name in ('brain_uv', 'noise_uv', 'reconstructed_brain_uv')] == \
            [16, 16, 64]
        assert all(len(rows) == 64 for rows in waves['baseline'].values())
        lookup = json_body(post(client, f'{SR}/lookup', request))
        assert lookup['hit'] is True
        saved = client.get(f'/api/community/records/{job["id"]}/result')
        assert saved.status_code == 200, saved.text

        evaluation = json_body(post(client, f'{SR}/jobs', cross(ids['design-k16'], ['occipital', 'frontal'])))['job']
        assert poll(client, evaluation['id'], kind='source-reception')['status'] == 'completed'

        for path in (f'{SR}/lookup', f'{SR}/jobs'):
            assert error(post(client, path, multi(ids['k16'], definition=False))) == (400, LEGACY_MULTI)
            for name in K_NOISE:
                assert error(post(client, path, single(ids[name]))) == (400, NOISE), name
            for name in K_CONDITIONS:
                assert error(post(client, path, single(ids[name]))) == (400, NOISE), name
            assert error(post(client, path, single('f' * 64))) == (400, V2_LAYOUT)

        # Saved in a project: the K layouts say they take signal simulation; the signal result is an entry of 16.
        created = json_body(post(client, '/api/projects', {'title': 'K signal', 'owner_name': 'Researcher'}))
        project = created['project']['id']
        summaries = {}
        for revision, name in enumerate(('k16', 'design-k8', 'k16-spatial', 'k16-prior', 'cache'), start=1):
            attached = post(client, f'/api/projects/{project}/entries',
                            {'revision': revision, 'kind': 'layout', 'record_id': ids[name]})
            assert attached.status_code == 201, attached.text
            summaries[name] = json_body(attached)['entry']['summary']
        assert {name: summary.get('simulation') for name, summary in summaries.items()} == {
            'k16': True, 'design-k8': True, 'k16-spatial': False, 'k16-prior': False, 'cache': True}
        assert (summaries['k16']['electrode_count'], summaries['design-k8']['electrode_count']) == (16, 8)
        attached = post(client, f'/api/projects/{project}/entries',
                        {'revision': 6, 'kind': 'source', 'receipt_id': job['id']})
        assert attached.status_code == 201, attached.text
        entry = json_body(attached)['entry']
        assert entry['kind'] == 'source'
        assert entry['summary'] == {'protocol': 'source-reception/2', 'electrode_count': 16, 'parent_id': ids['k16'],
                                    'mode': 'single_source', 'source_index': 2, 'seed': 2026}

        # Its delivery carries the saved K-channel result as it is, and verifies.
        exported = client.get(f'/api/projects/{project}/export')
        assert exported.status_code == 200, exported.text
        delivery = json_body(exported)
        assert validate_research_delivery(delivery) is True
        signal = next(record for record in delivery['records'] if record['kind'] == 'source')
        payload = jsjson.parse(next(file['content'] for file in delivery['files'] if file['path'] == signal['path']))
        assert payload['payload'] == done['result']
    assert len(records['k16']['layout']['xyzMm']) == 16
