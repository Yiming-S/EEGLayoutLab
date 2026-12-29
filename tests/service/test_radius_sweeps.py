"""The radius sweeps (plan 0005 slice 11; ``server.radius_sweeps`` and ``server.routes.sweeps``) end to end: the
application with its lifespan on a synthetic root whose radius worker is ``sweep_support.SWEEP_WORKER``, over HTTP.

- Expansion: keys, capacity verdicts and invalid combinations; the preview writes nothing and counts stored keys.
- Execution: one run in the queue at a time through one warm worker (``job.json`` says so), cache hits, a user's task
  waiting for at most one run, a changed code identity, a full queue (wait) and a queue that refuses work (pause),
  cancellation of pending and running runs, a failed write (pause, then resume; until written, the paused sweep
  counts as running).
- Restart: a running sweep resumes by itself, its interrupted run is submitted again, a submitted run without a
  receipt is looked up by key; no worker outlives the service and a busy warm worker's pid is in its receipt.
- Store: unreadable and tampered records, the sweep and size limits, temporaries and unknown entries, deletion.
- Routes: queries, methods, paths, bodies, tokens and the answers before the lifespan and after a stop.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import time
import uuid

import pytest
import worker_files

from .key_parity_support import require

require('fastapi')
require('httpx')
require('pydantic')

from eeglayoutlab.jobs import radius_capacity as capacity  # noqa: E402
from eeglayoutlab.jobs.queue import MAINTENANCE  # noqa: E402
from eeglayoutlab.jobs.radius import REUSED  # noqa: E402
from eeglayoutlab.schemas import jsjson, radius_search, radius_sweep  # noqa: E402
from eeglayoutlab.server import radius_sweeps as sweeps  # noqa: E402
from eeglayoutlab.server.app import NOT_JSON, NOT_JSON_MEDIA, TOO_LARGE  # noqa: E402

from .compute_support import queue_file, serving  # noqa: E402
from .library_support import write  # noqa: E402
from .sweep_support import (  # noqa: E402
    SWEEPS, alive, body, capacity_table, post, release, set_plan, sweep_body, sweep_root, sweep_serving,
    wait_sweep, wait_until, worker_log,
)
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

USER_REQUEST = {'region_count': 1, 'radius_mm': 50, 'mode': 'whole_surface'}


@pytest.fixture
def site(tmp_path):
    root, workspace = tmp_path / 'root', tmp_path / 'workspace'
    root.mkdir()
    workspace.mkdir()
    sweep_root(root)
    return root, workspace


def record_file(workspace: Path, id: str) -> dict:
    return jsjson.parse((workspace / 'sweeps' / id / 'sweep.json').read_text(encoding='utf-8'))


def job_records(root: Path) -> dict[str, dict]:
    """Each ``job.json`` by its job id."""
    out = {}
    for path in (root / RADIUS_JOBS).rglob('job.json'):
        value = json.loads(path.read_text(encoding='utf-8'))
        out[value['id']] = value
    return out


def create(client, value) -> dict:
    response = post(client, SWEEPS, value)
    assert response.status_code == 201, response.text
    return body(response)['sweep']


def refusal(response, status: int, message: str) -> None:
    assert response.status_code == status, response.text
    assert body(response)['error'] == message


def serving_pid(root: Path) -> int:
    """The pid of the warm worker once it is answering its first request."""
    wait_until(lambda: any(entry['event'] == 'request' for entry in worker_log(root)))
    return worker_log(root)[0]['pid']


def current_running(client, id: str) -> dict:
    def running():
        value = body(client.get(f'{SWEEPS}/{id}'))['sweep']
        return value['current'] is not None and value['current']['status'] == 'running'
    wait_until(running)
    return body(client.get(f'{SWEEPS}/{id}'))['sweep']


# --- Expansion and execution ------------------------------------------------------------------------------------

def test_a_sweep_runs_every_combination_through_one_warm_worker(site):
    root, workspace = site
    with sweep_serving(root, workspace) as (app, client):
        created = create(client, sweep_body(title=' four runs '))
        assert created['title'] == 'four runs' and created['status'] == 'running' and created['revision'] == 1
        assert created['input'] == {'electrode_counts': [8, 16], 'radii_mm': [30, 35],
                                    'regions': [{'mode': 'preset', 'region_count': 2, 'mask_codes': ['AL', 'AR']}],
                                    'data_priors': [None], 'seed_indices': [0]}
        done = wait_sweep(client, created['id'])
        assert done['status'] == 'completed' and done['finished_at'] and done['last_error'] is None
        assert done['counts'] == {'total': 4, 'invalid': 0, 'refused': 0, 'pending': 0, 'submitted': 0,
                                  'completed': 4, 'no_layout': 0, 'failed': 0, 'timeout': 0, 'cancelled': 0}
        assert [run['axes'] for run in done['runs']] == [
            {'electrode_count': k, 'radius_mm': r, 'region_set': 0, 'data_prior': 0, 'seed_index': 0}
            for k in (8, 16) for r in (30, 35)]
        assert [run['worker_reused'] for run in done['runs']] == [False, True, True, True]
        assert all(run['cached'] is False and run['receipt_id'] and run['wall_seconds'] is not None
                   for run in done['runs'])
        summary = done['runs'][2]['summary']
        assert summary == {'layout_id': 'layout-16-30', 'electrode_count': 16, 'field_relative': 0.8,
                           'sensitivity_tail': 0.3, 'localization_relative': 0.5, 'conditional_global': 0.3,
                           'median_mm': 9.5, 'p90_mm': 21.0, 'union_area_cm2': 30.25,
                           'common_graph_radius_mm': 27.5, 'minimum_chord_distance_mm': 13.0, 'elapsed_seconds': 1.5,
                           'deadline_reached': False}
        # One process answered the four runs, and was released when the sweep ended.
        wait_until(lambda: any(entry['event'] == 'eof' for entry in worker_log(root)))
        log = worker_log(root)
        assert [entry['event'] for entry in log] == ['spawn', 'request', 'request', 'request', 'request', 'eof']
        assert len({entry['pid'] for entry in log}) == 1
        records = job_records(root)
        assert sorted(value['worker']['served'] for value in records.values()) == [1, 2, 3, 4]
        reused = [value for value in records.values() if value['worker']['reused']]
        assert len(reused) == 3 and all(value['events'][0]['type'] == 'progress' for value in reused)
        assert all(event['type'] != 'ready' for value in records.values() for event in value['events'])
        # The record on disk is the answer without counts and current, and every write counted.
        wait_until(lambda: record_file(workspace, created['id'])['status'] == 'completed')
        on_disk = record_file(workspace, created['id'])
        assert on_disk == {key: item for key, item in done.items() if key not in ('counts', 'current')}
        assert on_disk['revision'] == 1 + 3 * 4 + 1
        assert not [path for path in (workspace / 'sweeps').rglob('*.tmp')]
        listed = body(client.get(SWEEPS))
        assert listed == {'schema': 'eeglayoutlab-radius-sweeps/1', 'sweeps': [
            {'id': created['id'], 'title': 'four runs', 'status': 'completed', 'created_at': done['created_at'],
             'updated_at': done['updated_at'], 'finished_at': done['finished_at'], 'counts': done['counts'],
             'last_error': None}]}
        # The same sweep again: every run is a stored result, nothing is computed.
        again = wait_sweep(client, create(client, sweep_body())['id'])
        assert [(run['status'], run['cached'], run['worker_reused']) for run in again['runs']] == [
            ('completed', True, None)] * 4
        assert len(worker_log(root)) == 6
        assert [row['id'] for row in body(client.get(SWEEPS))['sweeps']] == [again['id'], created['id']]


def test_capacity_and_invalid_runs_are_not_submitted_and_the_preview_writes_nothing(site):
    root, workspace = site
    capacity_table(root, {'AL': (6, 20), 'AR': (6, 20)})
    value = {'electrode_counts': [48, 8, 16], 'radii_mm': [30, 35], 'min_spacing_mm': 10,
             'regions': [{'mode': 'preset', 'mask_codes': ['AR', 'AL']}, {'mode': 'whole_surface', 'region_count': 6}]}
    with sweep_serving(root, workspace) as (app, client):
        # The inputs every radius identity holds are read once for the ten keys of the expansion, as the code is.
        radius, reads = app.compute.radius, []
        get_inputs = radius.get_inputs
        radius.get_inputs = lambda: (reads.append('inputs'), get_inputs())[1]
        response = post(client, f'{SWEEPS}/preview', value)
        radius.get_inputs = get_inputs
        assert response.status_code == 200, response.text
        assert reads == ['inputs']
        preview = body(response)['preview']
        assert preview['input']['min_spacing_mm'] == 10 and preview['input']['electrode_counts'] == [8, 16, 48]
        assert preview['counts'] == {'total': 12, 'invalid': 2, 'refused': 2, 'pending': 8, 'stored': 0}
        runs = preview['runs']
        assert [run['capacity']['verdict'] for run in runs[:6]] == ['regions_fit'] * 2 + ['uncertain'] * 2 + [
            'refused'] * 2
        table = capacity.read_table(str(root))
        assert runs[4]['capacity'] == capacity.assess(radius_search.submitted_request(runs[4]['request']), table)
        assert runs[4]['message'] == runs[4]['capacity']['message'] and runs[4]['status'] == 'refused'
        assert (runs[6]['status'], runs[6]['message'], runs[6]['request'], runs[6]['key'], runs[6]['capacity']) == (
            'invalid', radius_search.ELECTRODE_COUNT_BALANCED, None, None, None)
        assert runs[8]['capacity'] == capacity.unavailable(radius_search.submitted_request(runs[8]['request']))
        key = app.compute.radius.identity_for(radius_search.submitted_request(runs[0]['request']))[1]
        assert runs[0]['key'] == key and runs[0]['stored'] is False
        assert not (workspace / 'sweeps').exists() and not (root / RADIUS_JOBS).exists()
        done = wait_sweep(client, create(client, value)['id'])
        assert done['counts']['completed'] == 8 and done['counts']['refused'] == 2 and done['counts']['invalid'] == 2
        assert sum(1 for entry in worker_log(root) if entry['event'] == 'request') == 8
        assert body(post(client, f'{SWEEPS}/preview', value))['preview']['counts']['stored'] == 8
        refusal(post(client, SWEEPS, {**value, 'electrode_counts': [48], 'regions': value['regions'][:1]}), 400,
                sweeps.NONE_RUNNABLE)


@pytest.mark.parametrize('serve_searches', [True, False])
def test_a_user_task_waits_for_at_most_one_sweep_run(site, serve_searches):
    """Batch 2: the user's search is computed by the sweep's warm worker too; with ``serve_searches`` off it runs its
    own worker, which retires the warm one (slice 11)."""
    root, workspace = site
    set_plan(root, {'8/30': 'hold'}, hold=1.0)
    with sweep_serving(root, workspace, radius_options={'serve_searches': serve_searches}) as (app, client):
        id = create(client, sweep_body())['id']
        current_running(client, id)
        refusal(post(client, SWEEPS, sweep_body()), 409, sweeps.ACTIVE)
        user = post(client, '/api/local-compute/jobs', USER_REQUEST)
        assert user.status_code == 202, user.text
        user_id = body(user)['job']['id']
        sweep_ids = set()
        while body(client.get(f'{SWEEPS}/{id}'))['sweep']['status'] == 'running':
            tasks = queue_file(workspace)['tasks']
            pending = [task for task in tasks if task['status'] in ('queued', 'running', 'cancelling')
                       and task['id'] != user_id]
            assert len(pending) <= 1
            sweep_ids.update(task['id'] for task in pending)
            time.sleep(0.01)
        done = body(client.get(f'{SWEEPS}/{id}'))['sweep']
        assert done['status'] == 'completed'
        events = [entry['event'] for entry in worker_log(root)]
        if serve_searches:
            # The user's task ran between run 0 and run 1 in the same warm worker.
            assert [run['worker_reused'] for run in done['runs']] == [False, True, True, True]
            wait_until(lambda: worker_log(root)[-1]['event'] == 'eof')
            log = worker_log(root)
            assert [entry['event'] for entry in log] == ['spawn'] + ['request'] * 5 + ['eof']
            assert len({entry['pid'] for entry in log}) == 1 and log[2]['request'] == USER_REQUEST
        else:
            # The one-shot task ran between run 0 and run 1 and retired the warm worker.
            assert [run['worker_reused'] for run in done['runs']] == [False, False, True, True]
            assert events[:4] == ['spawn', 'request', 'eof', 'oneshot'] or events[:4] == ['spawn', 'request',
                                                                                            'oneshot', 'eof']
        tasks = {task['id']: task for task in queue_file(workspace)['tasks']}
        assert tasks[user_id]['finished_at'] <= tasks[done['runs'][1]['receipt_id']]['finished_at']


@pytest.mark.parametrize('changed', ['module', 'unrelated'])
def test_a_changed_code_identity_fails_the_remaining_runs(site, changed):
    root, workspace = site
    set_plan(root, {'8/30': 'hold'}, hold=0.5)
    with sweep_serving(root, workspace) as (app, client):
        id = create(client, sweep_body())['id']
        current_running(client, id)
        # The code identity is the radius worker's import closure (phase 4 plan, slice 5), so one of its modules
        # changes; a file the worker does not import (another worker's module, a file beside the closure's in the
        # package) is no change of the identity, and the sweep goes on.
        files = worker_files.closure_paths('run_local_radius_compute')
        assert files['eeglayoutlab.core.metrics.metrics'] == 'src/eeglayoutlab/core/metrics/metrics.py'
        assert (root / files['eeglayoutlab.core.metrics.metrics']).is_file()
        others = (worker_files.closure_paths()['eeglayoutlab.workflows.source_reception'],
                  'src/eeglayoutlab/core/metrics/b.py')
        assert not set(others) & set(files.values())
        for path in (files['eeglayoutlab.core.metrics.metrics'],) if changed == 'module' else others:
            write(root, path, 'new code')
        done = wait_sweep(client, id)
        assert done['status'] == 'completed'
        if changed == 'unrelated':
            assert done['last_error'] is None and [run['status'] for run in done['runs']] == ['completed'] * 4
            return
        assert done['last_error'] == {'code': 'identity_changed', 'message': sweeps.IDENTITY}
        assert [(run['status'], run['message']) for run in done['runs']] == [('completed', None)] + [
            ('failed', sweeps.IDENTITY)] * 3


def test_a_full_queue_waits_and_a_queue_that_refuses_work_pauses(site):
    root, workspace = site
    # Gates, not sleeps: the user's search keeps the queue full until the sweep has been seen waiting, and the sweep's
    # first run keeps running until the queue refuses work (a slow runner had ended a 0.6 s hold before the check).
    set_plan(root, {'64/50': 'gate:user', '8/30': 'gate:sweep'})
    with sweep_serving(root, workspace, queue_options={'max_queued': 1},
                       sweep_options={'retry_seconds': 0.1}) as (app, client):
        user = post(client, '/api/local-compute/jobs', USER_REQUEST)
        assert user.status_code == 202, user.text
        id = create(client, sweep_body())['id']
        time.sleep(0.2)  # a few retries of the sweep against the full queue
        waiting = body(client.get(f'{SWEEPS}/{id}'))['sweep']
        # A retry may be under way when the sweep is read: its run is 'submitted' until the queue answers 429 and the
        # run is pending again (a slow runner read it then). Either way the full queue gave no run a receipt.
        counts = waiting['counts']
        assert waiting['status'] == 'running' and counts['submitted'] <= 1
        assert counts['pending'] + counts['submitted'] == 4
        assert all(run['receipt_id'] is None for run in waiting['runs'])
        release(root, 'user')
        current_running(client, id)
        app.compute.queue.cache_only = True
        release(root, 'sweep')
        paused = wait_sweep(client, id, ('paused',))
        assert paused['last_error'] == {'code': 'queue_unavailable', 'message': MAINTENANCE}
        assert [run['status'] for run in paused['runs']] == ['completed', 'pending', 'pending', 'pending']
        refusal(post(client, f'{SWEEPS}/{id}/resume', {}), 503, MAINTENANCE)
        refusal(post(client, SWEEPS, sweep_body()), 503, MAINTENANCE)
        app.compute.queue.cache_only = False
        resumed = post(client, f'{SWEEPS}/{id}/resume', {})
        assert resumed.status_code == 200 and body(resumed)['sweep']['last_error'] is None
        assert wait_sweep(client, id)['counts']['completed'] == 4
        refusal(post(client, f'{SWEEPS}/{id}/resume', {}), 409, sweeps.RESUME_STATE)


def test_cancel_stops_the_running_run_and_cancels_the_pending_ones(site):
    root, workspace = site
    set_plan(root, {'8/30': 'hold'})
    with sweep_serving(root, workspace) as (app, client):
        id = create(client, sweep_body())['id']
        running = current_running(client, id)
        assert running['current']['index'] == 0 and running['current']['receipt_id'] == running['runs'][0]['receipt_id']
        pid = serving_pid(root)
        refusal(client.delete(f'{SWEEPS}/{id}'), 409, sweeps.DELETE_RUNNING)
        answer = post(client, f'{SWEEPS}/{id}/cancel', {})
        assert answer.status_code == 200
        assert body(answer)['sweep']['status'] == 'cancelling'
        assert [run['status'] for run in body(answer)['sweep']['runs']] == ['submitted'] + ['cancelled'] * 3
        done = wait_sweep(client, id, ('cancelled',))
        assert [run['status'] for run in done['runs']] == ['cancelled'] * 4 and done['finished_at']
        wait_until(lambda: not alive(pid))
        refusal(post(client, f'{SWEEPS}/{id}/cancel', {}), 409, sweeps.FINISHED)
        assert body(client.delete(f'{SWEEPS}/{id}')) == {'deleted': id}
        refusal(client.get(f'{SWEEPS}/{id}'), 404, sweeps.MISSING)
        assert not (workspace / 'sweeps' / id).exists()


def test_a_failed_write_pauses_and_resume_writes_again(site):
    root, workspace = site
    set_plan(root, {'8/30': 'hold'}, hold=0.5)
    with sweep_serving(root, workspace) as (app, client):
        id = create(client, sweep_body())['id']
        current_running(client, id)
        folder = workspace / 'sweeps' / id
        folder.chmod(0o500)
        try:
            paused = wait_sweep(client, id, ('paused',))
            assert paused['last_error'] == {'code': 'write_failed', 'message': sweeps.WRITE_FAILED}
        finally:
            folder.chmod(0o700)
        assert body(post(client, f'{SWEEPS}/{id}/resume', {}))['sweep']['status'] == 'running'
        done = wait_sweep(client, id)
        assert done['counts']['completed'] == 4
        # The view is the sweep the service holds; its last write may still be on its way.
        wait_until(lambda: record_file(workspace, id)['status'] == 'completed')


def test_a_sweep_a_failed_write_paused_counts_as_running_until_it_is_written(site):
    # Its record on disk still says running, and a restart would resume it: no other sweep starts while it cannot be
    # written, and the creation of the next one writes it first, so after a restart it stays paused.
    root, workspace = site
    set_plan(root, {'8/30': 'hold'}, hold=0.5)
    with sweep_serving(root, workspace) as (app, client):
        first = create(client, sweep_body())['id']
        current_running(client, first)
        folder = workspace / 'sweeps' / first
        folder.chmod(0o500)
        try:
            assert wait_sweep(client, first, ('paused',))['last_error']['code'] == 'write_failed'
            assert record_file(workspace, first)['status'] == 'running'
            refusal(post(client, SWEEPS, sweep_body(radii_mm=[40, 45])), 409, sweeps.ACTIVE)
        finally:
            folder.chmod(0o700)
        second = create(client, sweep_body(radii_mm=[40, 45]))['id']
        written = record_file(workspace, first)
        assert written['status'] == 'paused'
        assert written['last_error'] == {'code': 'write_failed', 'message': sweeps.WRITE_FAILED}
        assert wait_sweep(client, second)['status'] == 'completed'
        wait_until(lambda: record_file(workspace, second)['status'] == 'completed')
    with sweep_serving(root, workspace) as (app, client):
        listed = {row['id']: row['status'] for row in body(client.get(SWEEPS))['sweeps']}
        assert listed == {first: 'paused', second: 'completed'}
        assert all(task['status'] not in ('queued', 'running') for task in queue_file(workspace)['tasks'])


# --- Restart ----------------------------------------------------------------------------------------------------

def test_a_running_sweep_resumes_after_a_restart_and_no_worker_outlives_the_service(site):
    root, workspace = site
    set_plan(root, {'8/30': 'hold'})
    with sweep_serving(root, workspace) as (app, client):
        id = create(client, sweep_body())['id']
        running = current_running(client, id)
        pid = serving_pid(root)

        def receipt() -> dict:
            wanted = running['runs'][0]['receipt_id']
            return next(task for task in queue_file(workspace)['tasks'] if task['id'] == wanted)
        # The worker can be answering before the queue has written its pid: that follows the start (the receipt
        # says ``starting`` until then).
        wait_until(lambda: 'worker_pid' in receipt())
        assert receipt()['worker_pid'] == pid
    assert not alive(pid)
    stopped = record_file(workspace, id)
    assert stopped['status'] == 'running' and stopped['runs'][0]['status'] == 'submitted'
    set_plan(root, {})
    with sweep_serving(root, workspace) as (app, client):
        done = wait_sweep(client, id)
        assert done['status'] == 'completed' and done['counts']['completed'] == 4
        assert done['runs'][0]['receipt_id'] != stopped['runs'][0]['receipt_id']
        pids = {entry['pid'] for entry in worker_log(root)}
    assert not any(alive(pid) for pid in pids)


def test_submitted_runs_without_a_receipt_are_looked_up_by_key(site):
    root, workspace = site
    with sweep_serving(root, workspace) as (app, client):
        first = wait_sweep(client, create(client, sweep_body())['id'])
    # A record of 0.x (eeglayoutlab-radius-sweep/1): read, and written as 1.0's /2 (phase 4, slice 14).
    crafted = {**record_file(workspace, first['id']), 'schema': 'eeglayoutlab-radius-sweep/1', 'id': str(uuid.uuid4()),
               'status': 'running', 'finished_at': None, 'last_error': None}
    reset = {'receipt_id': None, 'cached': False, 'worker_reused': None, 'summary': None, 'finished_at': None,
             'wall_seconds': None, 'message': None}
    crafted['runs'] = [{**run, **reset, 'status': 'submitted' if run['index'] < 2 else 'pending',
                        'submitted_at': run['submitted_at'] if run['index'] < 2 else None}
                       for run in crafted['runs']]
    # Run 1's result is gone: its lookup misses and it is computed again.
    shutil.rmtree(root / RADIUS_JOBS / crafted['runs'][1]['key'])
    write(workspace, f'sweeps/{crafted["id"]}/sweep.json', crafted)
    requests = sum(1 for entry in worker_log(root) if entry['event'] == 'request')
    with sweep_serving(root, workspace) as (app, client):
        done = wait_sweep(client, crafted['id'])
    assert done['status'] == 'completed'
    assert record_file(workspace, crafted['id'])['schema'] == sweeps.SCHEMA == 'eeglayoutlab-radius-sweep/2'
    assert [(run['status'], run['cached']) for run in done['runs']] == [
        ('completed', True), ('completed', False), ('completed', True), ('completed', True)]
    assert sum(1 for entry in worker_log(root) if entry['event'] == 'request') == requests + 1


# --- Store ------------------------------------------------------------------------------------------------------

def test_unreadable_and_tampered_records_and_unknown_entries(site):
    root, workspace = site
    with sweep_serving(root, workspace) as (app, client):
        first = wait_sweep(client, create(client, sweep_body())['id'])
    good = record_file(workspace, first['id'])
    garbage, tampered, renamed = (str(uuid.uuid4()) for _ in range(3))
    write(workspace, f'sweeps/{garbage}/sweep.json', '{')
    write(workspace, f'sweeps/{tampered}/sweep.json',
          {**good, 'id': tampered, 'runs': [{**good['runs'][0], 'axes': {**good['runs'][0]['axes'], 'radius_mm': 40}},
                                            *good['runs'][1:]]})
    write(workspace, f'sweeps/{renamed}/sweep.json', good)  # its id is another directory's
    temporary = workspace / f'sweeps/{first["id"]}/sweep.json.{uuid.uuid4()}.tmp'
    temporary.write_text('partial', encoding='utf-8')
    write(workspace, 'sweeps/README', 'not a sweep')
    (workspace / 'sweeps/not-a-uuid').mkdir()
    with sweep_serving(root, workspace) as (app, client):
        wait_until(lambda: not temporary.exists())
        listed = body(client.get(SWEEPS))['sweeps']
        assert listed[0]['id'] == first['id'] and listed[0]['status'] == 'completed'
        assert sorted(row['id'] for row in listed[1:]) == sorted((garbage, tampered, renamed))
        assert all(row == {'id': row['id'], 'status': 'unreadable'} for row in listed[1:])
        for id in (garbage, tampered, renamed):
            refusal(client.get(f'{SWEEPS}/{id}'), 409, sweeps.DAMAGED)
            refusal(post(client, f'{SWEEPS}/{id}/resume', {}), 409, sweeps.DAMAGED)
        assert body(client.delete(f'{SWEEPS}/{garbage}')) == {'deleted': garbage}
        assert not (workspace / 'sweeps' / garbage).exists() and (workspace / 'sweeps/README').exists()
    for change in (lambda r: r.update(input={**r['input'], 'electrode_counts': [16, 8]}),
                   lambda r: r.update(revision=0), lambda r: r.update(status='draft'),
                   lambda r: r['runs'][0].update(status='invalid'), lambda r: r['runs'].pop(),
                   lambda r: r.update(extra=1), lambda r: r['runs'][0].update(summary={'a': 1}),
                   lambda r: r.update(schema='eeglayoutlab-radius-sweep/3')):
        value = json.loads(json.dumps(good))
        change(value)
        with pytest.raises(sweeps._Damaged):
            sweeps.validate_record(value, good['id'])
    assert sweeps.validate_record(good, good['id']) == good
    assert sweeps.validate_record({**good, 'schema': 'eeglayoutlab-radius-sweep/1'}, good['id'])['schema'] == (
        'eeglayoutlab-radius-sweep/1')


def test_the_sweep_and_size_limits(site):
    root, workspace = site
    with sweep_serving(root, workspace, sweep_options={'limits': {'sweeps': 2}}) as (app, client):
        wait_sweep(client, create(client, sweep_body())['id'])
        write(workspace, f'sweeps/{uuid.uuid4()}/sweep.json', '{')  # unreadable ones count
        refusal(post(client, SWEEPS, sweep_body()), 409, sweeps.LIMIT)
        assert sweeps.MAX_SWEEPS == 100 and sweeps.MAX_RECORD_BYTES == 2 * 1024 * 1024
    with sweep_serving(root, workspace / 'other', sweep_options={'limits': {'record_bytes': 2000}}) as (app, client):
        refusal(post(client, SWEEPS, sweep_body()), 413, TOO_LARGE)
        assert not (workspace / 'other/sweeps').exists() or not list((workspace / 'other/sweeps').iterdir())


# --- Routes -----------------------------------------------------------------------------------------------------

def test_routes_refuse_queries_methods_paths_and_bodies(site):
    root, workspace = site
    with serving(root, workspace, lifespan=False) as (app, client):
        refusal(client.get(SWEEPS), 404, sweeps.MISSING)
    with sweep_serving(root, workspace) as (app, client):
        unknown = str(uuid.uuid4())
        refusal(client.get(f'{SWEEPS}?all=1'), 400, sweeps.UNSUPPORTED)
        refusal(client.put(SWEEPS, content=b'{}', headers={'content-type': 'application/json'}), 405,
                sweeps.UNSUPPORTED)
        refusal(client.get(f'{SWEEPS}/preview'), 405, sweeps.UNSUPPORTED)
        refusal(client.get(f'{SWEEPS}/{unknown}'), 404, sweeps.MISSING)
        refusal(client.get(f'{SWEEPS}/not-an-id'), 404, sweeps.MISSING)
        refusal(client.get(f'{SWEEPS}/'), 404, sweeps.MISSING)
        refusal(post(client, f'{SWEEPS}/{unknown}/start', {}), 405, sweeps.UNSUPPORTED)
        refusal(post(client, f'{SWEEPS}/{unknown}/cancel', {}), 404, sweeps.MISSING)
        refusal(post(client, f'{SWEEPS}/{unknown}/cancel', {'now': True}), 400, radius_sweep.FIELDS_MESSAGE)
        refusal(client.post(SWEEPS, content=b'{}', headers={'content-type': 'text/plain'}), 415, NOT_JSON_MEDIA)
        refusal(post(client, SWEEPS, b'{' + b' ' * 65536 + b'}'), 413, TOO_LARGE)
        refusal(post(client, SWEEPS, b'{'), 400, NOT_JSON)
        refusal(post(client, SWEEPS, {**sweep_body(), 'radius_mm': 35}), 400, radius_sweep.FIELDS_MESSAGE)
        refusal(post(client, f'{SWEEPS}/preview', sweep_body(electrode_counts=[])), 400, radius_sweep.COUNTS)
        refusal(post(client, SWEEPS, sweep_body(electrode_counts=[8], regions=[{'mode': 'low_hair',
                                                                                'region_count': 6}])),
                400, sweeps.NONE_RUNNABLE)
        response = client.post(SWEEPS, content=jsjson.stringify(sweep_body()),
                               headers={'content-type': 'application/json', 'x-eeg-compute-token': 'x' * 43})
        assert response.status_code == 403
        answer = client.get(SWEEPS)
        assert answer.headers['x-eeg-api-version'] == '1' and answer.headers['cache-control'] == 'no-store'
        assert body(client.get(f'{SWEEPS}/{unknown}'))['code'] == 'not_found'
        app.compute.sweeps.stop()
        refusal(client.get(SWEEPS), 503, sweeps.STOPPING)
    with sweep_serving(root, workspace, cache_only=True) as (app, client):
        assert post(client, f'{SWEEPS}/preview', sweep_body()).status_code == 200
        refusal(post(client, SWEEPS, sweep_body()), 503, MAINTENANCE)


def test_the_normalize_endpoint_and_the_openapi_document_cover_the_sweep(site):
    root, workspace = site
    with sweep_serving(root, workspace) as (app, client):
        response = post(client, '/api/normalize/radius-sweep', sweep_body(electrode_counts=[16, 8, 16]))
        assert response.status_code == 200
        assert body(response)['canonical']['electrode_counts'] == [8, 16]
        document = body(client.get('/api/openapi.json'))
        operation = document['paths']['/api/normalize/radius-sweep']['post']
        assert operation['requestBody']['content']['application/json']['schema'] == {
            '$ref': '#/components/schemas/RadiusSweepInput'}
