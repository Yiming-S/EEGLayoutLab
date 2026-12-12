"""The run's time limit (optimization batch 3, decision 2) through the Python service.

The radius search stops at a fixed work budget; the run's wall-clock limit, ``time_limit_seconds`` (an integer from
30 to 900, 135 by default), is only a safety net. It is a run option: never part of a request, its key or a stored
request. Checked here:

- the option's values and the ``radius-submission`` format (``schemas.radius_search``), equal to the compute side's
  constants (``eeglayoutlab.workflows.local_radius_compute``);
- ``RadiusJobs`` (driven through ``radius_support.FakeChild`` and ``test_serve_worker.FakeServeChild``): the adapter
  splits the option off and the key is the one without it; the worker's input carries it only when it is not the
  default; the timeout of a one-shot worker and of the warm worker's request grows by the excess over 135 s;
- a result the limit cut (``diagnostics.search_stop.deadline_reached``) completes with ``DEADLINE_MESSAGE``, keeps its
  ``job.json`` and is never published to ``cache.json``; a later complete result is; a flagged ``cache.json`` (one
  the frozen Node host may write) reads as a miss and is replaced;
- the workspace queue: a receipt's ``run`` member is validated (``_check_task``), written to ``queue.json`` and given
  back to the job at dispatch, also after a restart; a cut result's receipt is not reused and its view, once the job
  is gone, says ``VIEW_DEADLINE_UNSAVED``; a lookup and ``/api/local-compute/capacity`` ignore a valid limit, and
  every radius route refuses an invalid one with ``TIME_LIMIT``;
- sweeps: the sweep-level field reaches each run's worker and ``summary.deadline_reached`` marks a cut run; a
  summary written before batch 3 stays valid.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs import radius as radius_module  # noqa: E402
from eeglayoutlab.jobs.identity import request_key  # noqa: E402
from eeglayoutlab.jobs.kinds import DEADLINE_MESSAGE, RUN_MEMBERS, deadline_flagged, local_compute_adapter  # noqa: E402
from eeglayoutlab.jobs.queue import VIEW_DEADLINE_UNSAVED, _check_task  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache, job_timeout, worker_input  # noqa: E402
from eeglayoutlab.jobs.serve_worker import ServeWorker  # noqa: E402
from eeglayoutlab.schemas import jsjson, radius_search, registry  # noqa: E402
from eeglayoutlab.schemas.radius_search import (  # noqa: E402
    TIME_LIMIT, TIME_LIMIT_MEMBER, TIME_LIMIT_RANGE_SECONDS, TIME_LIMIT_SECONDS, UNKNOWN_FIELD, RadiusSearchSubmission,
    canonical_submission, normalize_request, split_submission, time_limit_or_none,
)

from .library_support import radius_result, write, write_cache  # noqa: E402
from .radius_support import REQUEST, Spawner, make_jobs, result_for, until  # noqa: E402
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

LIMIT = 300
STOP = {'work_units': 1000, 'work_budget_units': 12000000, 'budget_reached': False, 'deadline_reached': True,
        'time_limit_seconds': LIMIT}
REACHED_BUDGET = {**STOP, 'work_units': 12000000, 'budget_reached': True, 'deadline_reached': False}


def run(coroutine):
    return asyncio.run(coroutine)


def flagged(config: dict = REQUEST) -> dict:
    return result_for(config, diagnostics={'search_stop': dict(STOP)})


def cache_file(root: Path, key: str) -> Path:
    return root / f'{RADIUS_JOBS}/{key}/cache.json'


# --- The option and the submission format ---------------------------------------------------------------------------

@pytest.mark.parametrize('value, limit', [(None, None), (135, None), (135.0, None), (30, 30), (900, 900),
                                         (300.0, 300), (31, 31)])
def test_a_time_limit_is_an_integer_from_30_to_900_and_the_default_is_none(value, limit):
    assert time_limit_or_none(value) == limit
    assert limit is None or type(time_limit_or_none(value)) is int


@pytest.mark.parametrize('value', [29, 901, 12.5, 134.5, True, False, '60', '', [], {}, -135, 1e400])
def test_other_time_limits_are_refused_with_one_message(value):
    with pytest.raises(ValueError) as caught:
        time_limit_or_none(value)
    assert str(caught.value) == TIME_LIMIT == '时间上限须为30–900秒的整数'


def test_a_submission_splits_into_the_request_and_its_run_options():
    body = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PR', 'PL']}
    assert split_submission(body) == (body, {}) and split_submission([1]) == ([1], {}) and split_submission(7) == (7, {})
    assert split_submission({**body, TIME_LIMIT_MEMBER: 300.0}) == (body, {'time_limit_seconds': 300})
    for default in (None, 135, 135.0):
        assert split_submission({**body, TIME_LIMIT_MEMBER: default}) == (body, {})
    with pytest.raises(ValueError, match=TIME_LIMIT):
        split_submission({**body, TIME_LIMIT_MEMBER: 29})
    assert RUN_MEMBERS == (TIME_LIMIT_MEMBER,)


def test_the_request_format_refuses_the_member_and_the_submission_format_keeps_it_last():
    body = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PR', 'PL']}
    with pytest.raises(ValueError, match=UNKNOWN_FIELD):
        normalize_request({**body, TIME_LIMIT_MEMBER: 300})
    canonical = '{"region_count":2,"radius_mm":35,"mode":"preset","mask_codes":["PL","PR"]'

    def submitted(value):
        return jsjson.stringify(canonical_submission(RadiusSearchSubmission.model_validate(value)))

    assert submitted({**body, TIME_LIMIT_MEMBER: 300.0}) == canonical + ',"time_limit_seconds":300}'
    for default in (None, 135):
        assert submitted({**body, TIME_LIMIT_MEMBER: default}) == canonical + '}'
    assert submitted(body) == canonical + '}'
    for bad in (29, 901, 12.5, True, '60'):
        with pytest.raises(ValueError):
            submitted({**body, TIME_LIMIT_MEMBER: bad})
    submission = registry.SERVICE_FORMATS['radius-submission']
    assert submission.node == '' and submission.body is RadiusSearchSubmission
    assert submission.canonical is canonical_submission and 'radius-submission' not in registry.REQUEST_FORMATS
    schema = RadiusSearchSubmission.model_json_schema()['properties'][TIME_LIMIT_MEMBER]
    assert (schema['type'], schema['minimum'], schema['maximum']) == ('integer', 30, 900)
    openapi = json.loads((Path(__file__).resolve().parents[2] / 'contracts/generated/openapi.json').read_text())
    assert openapi['components']['schemas']['RadiusSearchSubmission']['properties'][TIME_LIMIT_MEMBER]['maximum'] == 900
    assert TIME_LIMIT_MEMBER not in openapi['components']['schemas']['RadiusSearchRequest']['properties']


def test_the_service_and_the_compute_side_share_the_constants():
    compute = pytest.importorskip('eeglayoutlab.workflows.local_radius_compute')
    assert compute.TIME_LIMIT_SECONDS == TIME_LIMIT_SECONDS == 135
    assert tuple(compute.TIME_LIMIT_RANGE_SECONDS) == tuple(TIME_LIMIT_RANGE_SECONDS) == (30, 900)
    assert compute.TIME_LIMIT_MEMBER == TIME_LIMIT_MEMBER
    for value in (None, 30, 135, 135.0, 300.0, 900, 29, 901, 12.5, True, '60'):
        try:
            ours = time_limit_or_none(value)
        except ValueError:
            ours = 'refused'
        try:
            theirs = compute.check_time_limit(value)
        except ValueError:
            theirs = 'refused'
        assert (TIME_LIMIT_SECONDS if ours is None else ours) == theirs, value


def test_the_worker_input_and_the_timeout():
    assert worker_input(REQUEST, None) is REQUEST
    assert jsjson.stringify(worker_input(REQUEST, 300)) == jsjson.stringify(REQUEST)[:-1] + ',"time_limit_seconds":300}'
    assert [job_timeout(180000, limit) for limit in (None, 30, 134, 136, 300, 900)] == [180, 180, 180, 181, 345, 945]
    assert job_timeout(3000, 300) == 168


def test_deadline_flagged_reads_only_a_true_deadline_reached():
    assert deadline_flagged(flagged()) is True
    for result in (result_for(), result_for(diagnostics={'search_stop': REACHED_BUDGET}),
                   result_for(diagnostics={'search_stop': {**STOP, 'deadline_reached': 1}}), None, [], 'x',
                   result_for(diagnostics=None), result_for(diagnostics={'search_stop': None})):
        assert deadline_flagged(result) is False


# --- RadiusJobs ------------------------------------------------------------------------------------------------------

def test_the_adapter_splits_the_limit_and_the_key_is_the_one_without_it(tmp_path):
    async def scenario():
        jobs = make_jobs(tmp_path, Spawner('no spawn'))
        adapter = local_compute_adapter(jobs)
        reversed_masks = {**REQUEST, 'mask_codes': ['PR', 'PL']}
        plain = await adapter.prepare(reversed_masks)
        limited = await adapter.prepare({**reversed_masks, TIME_LIMIT_MEMBER: LIMIT})
        assert 'run' not in plain and limited['run'] == {'time_limit_seconds': LIMIT}
        assert limited['request'] == plain['request'] == REQUEST and limited['key'] == plain['key']
        assert limited['key'] == jobs.identity_for(REQUEST)[1] == request_key(REQUEST, limited['ctx']['identity'])
        assert 'run' not in await adapter.prepare({**reversed_masks, TIME_LIMIT_MEMBER: 135})
        # The limit's refusal comes before the request's.
        with pytest.raises(ValueError, match=TIME_LIMIT):
            await adapter.prepare({'region_count': 99, TIME_LIMIT_MEMBER: 29})
        jobs.dispose()
    run(scenario())


def test_a_one_shot_worker_reads_the_limit_beside_the_request_and_waits_longer(tmp_path, monkeypatch):
    timeouts = []
    original = radius_module.start_worker

    async def recording(*args, **options):
        timeouts.append(options['timeout'])
        return await original(*args, **options)

    monkeypatch.setattr(radius_module, 'start_worker', recording)

    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, timeout_ms=3000)
        identity, key = jobs.identity_for(REQUEST)
        ctx = {'identity': identity, 'key': key}
        first = await jobs.submit({'request': REQUEST, 'key': key, 'ctx': ctx, 'run': {TIME_LIMIT_MEMBER: LIMIT}})
        assert spawner.children[0].inputs == [jsjson.stringify({**REQUEST, TIME_LIMIT_MEMBER: LIMIT}).encode()]
        assert first['job']['request'] == REQUEST and TIME_LIMIT_MEMBER not in json.dumps(first['job'])
        spawner.children[0].complete(result_for(diagnostics={'search_stop': REACHED_BUDGET}))
        await until(lambda: jobs.active is None)
        assert jobs.jobs[first['job']['id']].status == 'completed' and cache_file(tmp_path, key).exists()
        # A bare submission (as the CLI and old callers send) with the member is split as well; at the default, the
        # worker reads the request alone.
        other = {**REQUEST, 'radius_mm': 40}
        await jobs.submit({**other, TIME_LIMIT_MEMBER: 135})
        assert spawner.children[1].inputs == [jsjson.stringify(other).encode()]
        spawner.children[1].complete(result_for(other))
        await until(lambda: jobs.active is None)
        assert timeouts == [3 + LIMIT - 135, 3]
        jobs.dispose()
    run(scenario())


def test_a_long_limit_keeps_the_worker_past_the_service_timeout(tmp_path):
    """``timeout_ms`` 20: without a limit the worker is stopped at once (test_radius.py); with 300 s it runs on."""
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, timeout_ms=20)
        first = await jobs.submit({**REQUEST, TIME_LIMIT_MEMBER: LIMIT})
        await asyncio.sleep(0.4)
        assert spawner.children[0].kills == [] and jobs.active is not None
        spawner.children[0].complete(result_for())
        await until(lambda: jobs.active is None)
        assert jobs.jobs[first['job']['id']].status == 'completed'
        jobs.dispose()
    run(scenario())


def test_a_cut_result_is_shown_but_never_published_and_a_later_one_is(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        identity, key = jobs.identity_for(REQUEST)
        ctx = {'identity': identity, 'key': key}
        first = await jobs.submit({**REQUEST, TIME_LIMIT_MEMBER: LIMIT})
        spawner.children[0].complete(flagged())
        await until(lambda: jobs.active is None)
        job = jobs.jobs[first['job']['id']]
        assert (job.status, job.message) == ('completed', DEADLINE_MESSAGE)
        view = jobs.view(job)
        assert view['message'] == DEADLINE_MESSAGE and view['result']['diagnostics']['search_stop'] == STOP
        record = jsjson.parse((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
        assert record['status'] == 'completed' and record['message'] == DEADLINE_MESSAGE
        assert record['result']['diagnostics']['search_stop'] == STOP
        assert not cache_file(tmp_path, key).exists()
        assert await jobs.lookup(REQUEST, ctx) == {'hit': False}
        # The same request is computed again (the cut job in memory is no hit), and its complete result is published.
        again = await jobs.submit(REQUEST)
        assert again['job']['id'] != job.id and len(spawner.children) == 2
        spawner.children[1].complete(result_for(diagnostics={'search_stop': REACHED_BUDGET}))
        await until(lambda: jobs.active is None)
        assert cache_file(tmp_path, key).exists()
        hit = await jobs.lookup(REQUEST, ctx)
        assert hit['hit'] is True and not deadline_flagged(hit['job']['result'])
        assert (await jobs.submit(REQUEST))['job']['cached'] is True and len(spawner.children) == 2
        jobs.dispose()
    run(scenario())


def test_a_flagged_cache_file_reads_as_a_miss_and_is_replaced(tmp_path):
    root = tmp_path
    cache = RadiusCache(str(root), 'python3', get_identity=lambda: {})
    key = cache.identity_for(REQUEST)[1]
    write_cache(root, key, REQUEST, radius_result(REQUEST), '2026-01-01T00:00:00Z')
    assert cache.read_cache(key) is not None
    write_cache(root, key, REQUEST, {**radius_result(REQUEST), 'diagnostics': {'search_stop': STOP}},
                '2026-01-01T00:00:00Z')
    assert cache.read_cache(key) is None

    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(root, spawner)
        submitted = await jobs.submit(REQUEST)
        assert submitted['job'].get('cached') is not True and len(spawner.children) == 1
        spawner.children[0].complete(result_for())
        await until(lambda: jobs.active is None)
        stored = jsjson.parse(cache_file(root, key).read_text(encoding='utf-8'))
        assert not deadline_flagged(stored['result']) and cache.read_cache(key) is not None
        jobs.dispose()
    run(scenario())


def test_the_warm_worker_reads_the_limit_and_its_request_waits_longer(tmp_path, monkeypatch):
    from .test_serve_worker import Spawner as ServeSpawner, make_jobs as serve_jobs, serve

    timeouts = []
    original = ServeWorker.request

    def recording(self, input, **options):
        timeouts.append(options['timeout'])
        return original(self, input, **options)

    monkeypatch.setattr(ServeWorker, 'request', recording)

    async def scenario():
        spawner = ServeSpawner()
        jobs = serve_jobs(tmp_path, spawner, timeout_ms=3000)
        key = serve(jobs, REQUEST)[0]
        first = await jobs.submit({**REQUEST, TIME_LIMIT_MEMBER: LIMIT})
        child = spawner.children[0]
        assert child.writes == [(jsjson.stringify({**REQUEST, TIME_LIMIT_MEMBER: LIMIT}) + '\n').encode()]
        child.ready(0)
        child.stdout({'type': 'result', 'result': flagged()})
        child.ready(1)
        await until(lambda: jobs.active is None)
        job = jobs.jobs[first['job']['id']]
        assert (job.status, job.message) == ('completed', DEADLINE_MESSAGE) and not cache_file(tmp_path, key).exists()
        second = await jobs.submit(REQUEST)
        assert child.writes[1:] == [(jsjson.stringify(REQUEST) + '\n').encode()] and len(spawner.children) == 1
        child.answer(REQUEST, 2)
        await until(lambda: jobs.active is None)
        assert jobs.jobs[second['job']['id']].status == 'completed' and cache_file(tmp_path, key).exists()
        assert timeouts == [3 + LIMIT - 135, 3]
        jobs.dispose()
    run(scenario())


# --- The workspace queue --------------------------------------------------------------------------------------------

def _task(**extra) -> dict:
    return {'id': 'a', 'kind': 'local-compute', 'key': 'k' * 64, 'created_at': '2026-12-01T00:00:00.000Z',
            'sequence': 1, 'status': 'queued', 'request': REQUEST, 'progress': 0, 'cached': False, 'catalog': None,
            **extra}


def test_a_receipt_run_member_is_checked_when_the_queue_is_read():
    assert 'run' not in _check_task(_task(), 1, 1)
    assert _check_task(_task(run={'time_limit_seconds': 300.0}), 1, 1)['run'] == {'time_limit_seconds': 300}
    for bad in ({}, {'time_limit_seconds': 135}, {'time_limit_seconds': None}, {'time_limit_seconds': 29},
                {'time_limit_seconds': '300'}, {'time_limit_seconds': 300, 'seed': 1}, {'other': 1}, [], 300, None):
        with pytest.raises(ValueError, match='task 1 has an invalid run'):
            _check_task(_task(run=bad), 1, 1)


DEADLINE_REQUEST = {'region_count': 2, 'radius_mm': 45, 'mode': 'whole_surface'}


@pytest.fixture
def queue_site(tmp_path):
    from .compute_support import PLAN, compute_root, plan_key

    root, workspace = tmp_path / 'root', tmp_path / 'workspace'
    root.mkdir()
    workspace.mkdir()
    provenance = compute_root(root)
    plan = json.loads((root / PLAN).read_text(encoding='utf-8'))
    plan[plan_key(DEADLINE_REQUEST)] = {'result': radius_result(DEADLINE_REQUEST, provenance), 'deadline': True}
    write(root, PLAN, plan)
    return root, workspace


def _limits(root: Path) -> list[dict]:
    path = root / 'fake-radius-limits.log'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def test_the_queue_keeps_a_run_member_and_gives_it_back_at_dispatch_after_a_restart(queue_site):
    require('fastapi')
    require('httpx')
    from .compute_support import REQUESTS, json_body, poll, post, queue_file, serving, wait_for

    root, workspace = queue_site
    with serving(root, workspace) as (app, client):
        held = json_body(post(client, '/api/local-compute/jobs', REQUESTS['hold']))['job']
        poll(client, held['id'], ('running',))
        response = post(client, '/api/local-compute/jobs', {**REQUESTS['done'], TIME_LIMIT_MEMBER: LIMIT})
        assert response.status_code == 202, response.text
        queued = json_body(response)['job']
        assert queued['status'] == 'queued' and queued['request'] == REQUESTS['done'] and 'run' not in queued
        tasks = {task['id']: task for task in queue_file(workspace)['tasks']}
        assert tasks[queued['id']]['run'] == {'time_limit_seconds': LIMIT} and 'run' not in tasks[held['id']]
        assert tasks[queued['id']]['request'] == REQUESTS['done']
        # The same key submitted again answers the queued receipt; the first limit stands.
        again = json_body(post(client, '/api/local-compute/jobs', {**REQUESTS['done'], TIME_LIMIT_MEMBER: 600}))
        assert again['hit'] is True and again['job']['id'] == queued['id']
    tasks = {task['id']: task for task in queue_file(workspace)['tasks']}
    assert tasks[queued['id']]['status'] == 'queued' and tasks[queued['id']]['run'] == {'time_limit_seconds': LIMIT}
    with serving(root, workspace) as (app, client):
        done = poll(client, queued['id'])
        assert done['status'] == 'completed' and done['result']['request'] == REQUESTS['done']
    assert _limits(root) == [{**REQUESTS['done'], TIME_LIMIT_MEMBER: LIMIT}]
    assert queue_file(workspace)['tasks'][-1]['run'] == {'time_limit_seconds': LIMIT}


def test_a_cut_result_through_the_queue_is_never_reused_and_its_view_says_why(queue_site):
    require('fastapi')
    require('httpx')
    from .compute_support import json_body, key_of, poll, post, serving

    root, workspace = queue_site
    key = key_of(root, DEADLINE_REQUEST)
    with serving(root, workspace) as (app, client):
        first = json_body(post(client, '/api/local-compute/jobs', {**DEADLINE_REQUEST, TIME_LIMIT_MEMBER: LIMIT}))['job']
        cut = poll(client, first['id'])
        assert (cut['status'], cut['message']) == ('completed', DEADLINE_MESSAGE)
        assert cut['result']['diagnostics']['search_stop']['time_limit_seconds'] == LIMIT
        assert not cache_file(root, key).exists()
        assert json_body(post(client, '/api/local-compute/lookup', DEADLINE_REQUEST)) == {'hit': False}
        second = json_body(post(client, '/api/local-compute/jobs', DEADLINE_REQUEST))['job']
        assert second['id'] != first['id']
        assert poll(client, second['id'])['message'] == DEADLINE_MESSAGE
    assert _limits(root) == [{**DEADLINE_REQUEST, TIME_LIMIT_MEMBER: LIMIT}]  # the second ran at the default
    with serving(root, workspace) as (app, client):
        view = json_body(client.get(f'/api/local-compute/jobs/{first["id"]}'))['job']
        assert (view['status'], view['message'], view['result']) == ('failed', VIEW_DEADLINE_UNSAVED, None)


def test_the_status_list_keeps_a_cut_receipts_message_after_a_restart(queue_site):
    # Batch 3 review: the status list's views carry no result, so its stored message stays DEADLINE_MESSAGE once the
    # job is gone (it is cleared only when a stored result of the key is shown in its place).
    require('fastapi')
    require('httpx')
    from .compute_support import json_body, poll, post, serving

    def listed(client, id):
        return [(job['status'], job['message']) for job in json_body(client.get('/api/community/status'))['jobs']
                if job['id'] == id]

    root, workspace = queue_site
    with serving(root, workspace) as (app, client):
        first = json_body(post(client, '/api/local-compute/jobs', {**DEADLINE_REQUEST, TIME_LIMIT_MEMBER: LIMIT}))['job']
        assert (poll(client, first['id'])['message']) == DEADLINE_MESSAGE
        assert listed(client, first['id']) == [('completed', DEADLINE_MESSAGE)]
    with serving(root, workspace) as (app, client):
        assert listed(client, first['id']) == [('completed', DEADLINE_MESSAGE)]
        view = json_body(client.get(f'/api/local-compute/jobs/{first["id"]}'))['job']
        assert (view['status'], view['message']) == ('failed', VIEW_DEADLINE_UNSAVED)


def test_a_lookup_and_the_capacity_answer_ignore_a_valid_limit_and_refuse_an_invalid_one(queue_site):
    require('fastapi')
    require('httpx')
    from .compute_support import REQUESTS, json_body, poll, post, serving

    root, workspace = queue_site
    with serving(root, workspace) as (app, client):
        plain = post(client, '/api/local-compute/capacity', REQUESTS['done'])
        assert plain.status_code == 200
        for limit in (LIMIT, 135, None, 30.0):
            limited = post(client, '/api/local-compute/capacity', {**REQUESTS['done'], TIME_LIMIT_MEMBER: limit})
            assert limited.status_code == 200 and json_body(limited) == json_body(plain)
            assert json_body(post(client, '/api/local-compute/lookup',
                                  {**REQUESTS['done'], TIME_LIMIT_MEMBER: limit})) == {'hit': False}
        for route in ('capacity', 'lookup', 'jobs'):
            refused = post(client, f'/api/local-compute/{route}', {**REQUESTS['done'], TIME_LIMIT_MEMBER: 901})
            assert (refused.status_code, json_body(refused)['error']) == (400, TIME_LIMIT), route
        done = poll(client, json_body(post(client, '/api/local-compute/jobs', REQUESTS['done']))['job']['id'])
        assert done['status'] == 'completed'
        hit = json_body(post(client, '/api/local-compute/lookup', {**REQUESTS['done'], TIME_LIMIT_MEMBER: LIMIT}))
        assert hit['hit'] is True and hit['job']['request'] == REQUESTS['done']


# --- Sweeps ---------------------------------------------------------------------------------------------------------

def test_a_sweep_passes_its_limit_to_each_run_and_marks_a_cut_run(tmp_path):
    require('fastapi')
    require('httpx')
    from eeglayoutlab.server import radius_sweeps as sweeps
    from .sweep_support import SWEEPS, body, post, sweep_body, sweep_root, sweep_serving, wait_sweep, worker_log

    root, workspace = tmp_path / 'root', tmp_path / 'workspace'
    root.mkdir()
    workspace.mkdir()
    sweep_root(root, {'8/30': 'deadline'})
    with sweep_serving(root, workspace) as (app, client):
        preview = body(post(client, f'{SWEEPS}/preview', sweep_body(time_limit_seconds=LIMIT)))['preview']
        assert preview['input'][TIME_LIMIT_MEMBER] == LIMIT and preview['counts']['pending'] == 4
        response = post(client, SWEEPS, sweep_body(time_limit_seconds=float(LIMIT)))
        assert response.status_code == 201, response.text
        created = body(response)['sweep']
        assert list(created['input'])[-1] == TIME_LIMIT_MEMBER and created['input'][TIME_LIMIT_MEMBER] == LIMIT
        assert all(TIME_LIMIT_MEMBER not in run['request'] for run in created['runs'])
        done = wait_sweep(client, created['id'])
        assert done['status'] == 'completed' and [run['status'] for run in done['runs']] == ['completed'] * 4
        assert [run['summary']['deadline_reached'] for run in done['runs']] == [True, False, False, False]
        assert [run['message'] for run in done['runs']] == [DEADLINE_MESSAGE, None, None, None]
        assert not cache_file(root, done['runs'][0]['key']).exists()
        assert all(cache_file(root, run['key']).exists() for run in done['runs'][1:])
        sent = [entry['request'] for entry in worker_log(root) if entry['event'] == 'request']
        assert [entry[TIME_LIMIT_MEMBER] for entry in sent] == [LIMIT] * 4
        assert [{k: v for k, v in entry.items() if k != TIME_LIMIT_MEMBER} for entry in sent] == [
            run['request'] for run in done['runs']]
        record = jsjson.parse((workspace / 'sweeps' / done['id'] / 'sweep.json').read_text(encoding='utf-8'))
        assert record['input'][TIME_LIMIT_MEMBER] == LIMIT
        # A sweep at the default keeps the input of before batch 3 and sends the request alone; the cut run is
        # computed again (it has no stored result), the others are read from the cache.
        before = len(worker_log(root))
        default = wait_sweep(client, body(post(client, SWEEPS, sweep_body(time_limit_seconds=135)))['sweep']['id'])
        assert TIME_LIMIT_MEMBER not in default['input']
        assert [run['cached'] for run in default['runs']] == [False, True, True, True]
        assert default['runs'][0]['summary']['deadline_reached'] is True
    sent = [entry['request'] for entry in worker_log(root)[before:] if entry['event'] == 'request']
    assert sent == [done['runs'][0]['request']]
    for bad in (29, 901, 12.5, '300'):
        with pytest.raises(ValueError):
            from eeglayoutlab.schemas.radius_sweep import normalize_sweep
            normalize_sweep(sweep_body(time_limit_seconds=bad))
    # A record written before batch 3 (summaries without deadline_reached) stays valid; a bad flag does not.
    legacy = json.loads(json.dumps(record))
    for entry in legacy['runs']:
        entry['summary'].pop('deadline_reached')
    assert sweeps.validate_record(legacy, legacy['id']) == legacy
    mixed = json.loads(json.dumps(record))
    mixed['runs'][0]['summary'].pop('deadline_reached')  # each summary is checked on its own
    assert sweeps.validate_record(mixed, mixed['id']) == mixed
    for change in (lambda r: r['runs'][0]['summary'].update(deadline_reached=1),
                   lambda r: r['runs'][0]['summary'].update(deadline_reached=None),
                   lambda r: r['runs'][0]['summary'].update(extra=False)):
        value = json.loads(json.dumps(record))
        change(value)
        with pytest.raises(sweeps._Damaged):
            sweeps.validate_record(value, value['id'])
