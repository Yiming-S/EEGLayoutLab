"""The job routes (``eeglayoutlab.server.routes.compute`` and ``.community``, phase 2 slices 4 to 7) end to end:
the application with its lifespan, the workspace queue, the radius search, the coordinate evaluation, the electrode
editor and signal reception on synthetic roots whose workers are fakes (tests/service/compute_support.py), over
HTTP.

- A submission is queued (202), dispatched, run by the worker and polled to its result; asked again it is the
  stored result's receipt (Node's ``{hit: true, job}``), and the library lists the new record.
- Identical requests join one task; a lookup sees it; a queued task is cancelled at once, a running one stops and
  its capacity passes to the next task; failures and invalid results keep Node's messages.
- Two workspaces of one installation: while one computes, the other's task stays queued and its queue file is
  not written (no spawn intent), then runs.
- ``ComputeHost.stop_soon`` (serve's first signal) stops the running worker while the service still answers; one
  that comes before the services exist stops them once built, so a task left queued stays queued.
- A lookup never writes a record, takes the execution lock or queues a task (check-local-data-library.mjs:121).
- ``--cache-only`` serves stored results and refuses new work; the global bound answers 429 ``queue_limited``.
- Restart: a second application on the same workspace fails the interrupted receipt, runs the queued one, promotes
  a receipt whose result was stored, and an unconfirmed spawn blocks dispatch until ``--clear-interrupted``.
- Node's body limits per kind, media type and JSON checks, the CSRF token of writes, the view's query rules,
  unknown receipts and receipts of another kind.
- Parity: the same steps against Node's composed service (``createLocalComputeService``) on the same root, with the
  same fake worker, give the same statuses and bodies (ids, times and the token masked, Node's ``online_visitors``
  dropped) and the same record tree under ``R/results/v2/local_app_jobs``; on a root whose ``results`` is a link
  out of it, the same refusal; and on one whose ``results`` link spells the root in upper case, the same result.
- The coordinate evaluation (``/api/design-evaluation``): a submission with names runs to its record and the names
  are an annotation under W that the receipt references; job views, library records and bundles show it for
  ``?annotation_id``, and the library reads Node's annotations under R too. A lookup miss writes nothing, the
  stored evaluation is one cached receipt with or without names, identical submissions join, cancellation stores
  nothing, ``stop_soon`` and a restart stop the worker (the interrupted receipt fails and keeps its annotations),
  and a code change after close turns the receipt's view failed; a receipt whose result was stored is promoted at
  restart with the stored finish time (not when the record names another identity), and the health of a receipt
  whose annotation is gone answers as its view. Node's 100 variants per receipt (its per-owner bound of 20 is
  dropped), the 65,536-byte envelope, CSRF and a body sent one byte per chunk. Parity: ``DESIGN_STEPS`` on Node's
  composed service and here give the same answers, design records and annotation bytes (Node's under R, ours under
  W), and a configured path with a NUL byte answers Node's 500.
- The electrode editor (``/api/electrode-editor``, check-electrode-editor-live.mjs's flow on a stand-in worker): a
  parent is prepared, then evaluated with its digest; the evaluation is an editor record; asked again each is the
  stored receipt, and a stored edit neither host computed is one cached receipt. A lookup never writes. Every parent
  refusal is a 400 with Node's message, before anything is queued. The editor shares the queue and the execution slot
  with the coordinate evaluation and the radius search: their tasks wait behind a running edit and run once it is
  cancelled. A restart fails the interrupted edit and promotes one whose result was stored, with the stored finish
  time and the parent's catalog; a code change after close turns a stored receipt's view failed, and a parent that
  changed after close refuses its evaluation's view. ``stop_soon`` and ``--cache-only`` reach the editor; its body
  limit is 32,768 bytes; CSRF; Node's 404s. The editor reads its parents through the library routes' library, as
  Node's shares ``queue.library``. Parity: ``editor_steps`` on Node's composed service and here give the same answers
  and the same records under ``R/results/v2/electrode_editor_jobs`` and ``design_evaluation_jobs``, and an edit whose
  parent changed while it waited fails at dispatch with Node's message.
- Signal reception (``/api/source-reception``, on the stand-in workers of reception_support): v1 and v2 requests run
  to their results and are records of the workspace (``/api/community/records``, newest first, bounded catalog
  metadata, no waveforms), whose original downloads are ``/api/community/records/<id>/result``; asked again each is
  the stored receipt. A lookup miss writes nothing; a stored result neither host computed is one cached receipt,
  whose cancel answers its view, written off the event loop. Reception shares the queue and the slot with the
  coordinate evaluation: a running reception holds a queued evaluation back until it is cancelled; identical
  requests join; a worker failure, a result for another request and a code change during the run fail with Node's
  messages and store nothing. A code change after close turns
  the view of a stored receipt failed while its original download is still served; a saved result that is gone or
  fails its checks answers Node's status and message. A restart fails the interrupted reception and promotes one
  whose result was stored, with the stored finish time and the parent's catalog, not one whose record names
  another identity. The catalog is the v2 worker's (a failure is Node's 500 ``计算记录无法读取``); ``stop_soon``
  and ``--cache-only`` reach reception; its body limit is 4,096 bytes; CSRF; Node's 404s. Parity:
  ``reception_steps`` on Node's composed service and here give the same answers (each saved result compared by its
  digest, Node's records scope read as the workspace's) and the same records under
  ``R/results/v2/source_reception_jobs``, ``source_reception_v2_jobs`` and ``design_evaluation_jobs``.
"""
from __future__ import annotations

import copy
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import time
from typing import Any

import pytest

from node_recording import keyless

from .key_parity_support import needs_node, require

require('fastapi')
require('httpx')
require('pydantic')

from eeglayoutlab.jobs.queue import INTERRUPTED_MESSAGE, MAINTENANCE, NOT_FOUND, QUEUE_FULL  # noqa: E402
from eeglayoutlab.jobs.radius import WORKER_SCRIPT  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from .compute_support import (
    DESIGN_JOBS, DESIGN_REQUESTS, DESIGN_STEPS, NODE_ANNOTATIONS, REQUESTS,
    SOURCE, STORED_AT, TERMINAL, WORKSPACE_ANNOTATIONS, annotation_tree, cache_digests, changed_input, chunked,
    compute_root,
    design_compute_root, design_key, design_tree, design_view, editor_compute_root, editor_context, editor_key,
    editor_steps, editor_tree, envelope, json_body, jobs_tree, key_of, masked, masked_tree, names,
    null_measured_geometry, padded, poll, post, queue_file, reception_compute_root, reception_context,
    reception_key, reception_masked, reception_steps, reception_tree, run_node, run_python, serving, stored_edit,
    stored_reception, wait_for, write_queue, expected_steps, steps_reached, reception_changed,
)
from .editor_support import EDITOR_MODULE_FILE, EDITOR_JOBS, REPORT, STALE, evaluate, prepare, tampered_report  # noqa: E402
from .key_parity_support import EDITOR_ACCEPTED  # noqa: E402
from .library_support import radius_result, write, write_cache  # noqa: E402
from .reception_support import SOURCE_JOBS, SOURCE_V2_JOBS  # noqa: E402
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

LOOKUP = '/api/local-compute/lookup'
JOBS = '/api/local-compute/jobs'
UNKNOWN_ID = '00000000-0000-4000-8000-000000000000'
LOCK = '.eeglayoutlab-execution.lock'
EVALUATE_LOCK = '.eeglayoutlab-execution-evaluate.lock'


def record_directory(root: Path) -> Path:
    """The directory of the records and the execution locks of the installation whose root is ``root``."""
    from eeglayoutlab.jobs.records import RecordStore

    return Path(RecordStore(str(root)).root)
CSRF_REFUSAL = '会话已更新，请刷新页面后重新计算'


@pytest.fixture
def site(tmp_path):
    """A fresh root (with its provenance) and workspace."""
    root = tmp_path / 'root'
    provenance = compute_root(root)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    return root, workspace, provenance


def error(response) -> tuple[int, str, str]:
    body = json_body(response)
    return response.status_code, body['error'], body['code']


# --- Submit, poll, cached hit ---------------------------------------------------------------------------------------

def test_a_submission_runs_to_its_result_and_is_then_the_stored_receipt(site):
    root, workspace, _ = site
    key = key_of(root, REQUESTS['done'])
    with serving(root, workspace) as (app, client):
        submitted = post(client, JOBS, REQUESTS['done'])
        assert submitted.status_code == 202, submitted.text
        receipt = json_body(submitted)['job']
        assert (receipt['status'], receipt['key'], receipt['message'], receipt['queue_position']) == (
            'queued', key, '已加入计算队列', 1)
        assert receipt['result'] is None and receipt['cached'] is False
        job = poll(client, receipt['id'])
        assert (job['status'], job['stage'], job['progress'], job['message']) == (
            'completed', 'completed', 1, '当前配置已计算')
        assert (job['cached'], job['source'], job['queue_position']) == (False, 'local_compute', 0)
        assert job['result']['status'] == 'completed' and job['result']['request'] == job['request']

        again = post(client, JOBS, REQUESTS['done'])
        assert again.status_code == 202
        hit = json_body(again)
        assert hit['hit'] is True and hit['job']['id'] == receipt['id'] and hit['job']['cached'] is True
        assert hit['job']['result'] == job['result']
        lookup = post(client, LOOKUP, REQUESTS['done'])
        assert lookup.status_code == 200 and json_body(lookup)['hit'] is True

        # One receipt: the stored result reuses the computed one; the record tree is Node's.
        assert [task['id'] for task in queue_file(workspace)['tasks']] == [receipt['id']]
        tree = jobs_tree(root)
        assert f'{key}/cache.json' in tree
        batch = next(path.split('/')[1] for path in tree if path.endswith('/job.json'))
        record = jsjson.parse(tree[f'{key}/{batch}/job.json'])
        assert record['status'] == 'completed' and record['stderr'] == 'warning: 中文\n'
        assert {'type': 'log', 'text': 'plain log line'} in record['events']
        cache = jsjson.parse(tree[f'{key}/cache.json'])
        assert cache['result'] == job['result']

        health = json_body(client.get('/api/local-compute/health'))
        assert health['active_job'] is None and (health['maintenance'], health['drained']) == (False, False)
        status = json_body(client.get('/api/community/status'))
        assert (status['queued_tasks'], status['running_tasks'], status['available']) == (0, 0, True)
        assert [entry['id'] for entry in status['jobs']] == [receipt['id']]
        assert 'result' not in status['jobs'][0] and 'online_visitors' not in status

        # The library sees the new record through the same radius search.
        listing = json_body(client.get('/api/local-compute/library'))
        row = next(row for row in listing['records'] if row['id'] == key)
        assert (row['dataset_id'], row['status'], row['compatible']) == ('cache', 'completed', True)
        record = json_body(client.get(f'/api/local-compute/library/{key}'))['record']
        assert record['compatible'] is True and record['request'] == job['request']


def test_no_layout_a_crash_and_an_invalid_result_keep_their_messages(site):
    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        ids = [json_body(post(client, JOBS, REQUESTS[name]))['job']['id'] for name in ('none', 'crash', 'stale')]
        none, crash, stale = (poll(client, id) for id in ids)
    assert (none['status'], none['message'], none['result']['status']) == (
        'no_layout', '本次搜索预算内未构造出64点布局', 'no_layout')
    assert (crash['status'], crash['message'], crash['result']) == (
        'failed', '计算未成功完成；错误记录已保存，可重新计算', None)
    assert stale['status'] == 'failed' and stale['message'].startswith('计算结果校验失败：')
    tree = jobs_tree(root)
    for name, cached in (('none', True), ('crash', False), ('stale', False)):
        key = key_of(root, REQUESTS[name])
        assert (f'{key}/cache.json' in tree) is cached
        assert any(path.startswith(f'{key}/') and path.endswith('/job.json') for path in tree)
    crashed = next(text for path, text in tree.items()
                   if path.startswith(key_of(root, REQUESTS['crash'])) and path.endswith('/job.json'))
    assert jsjson.parse(crashed)['stderr'] == 'Traceback: boom\n'


# --- Deduplication and cancellation ---------------------------------------------------------------------------------

def test_identical_requests_join_one_task_and_cancellation_passes_the_slot_on(site):
    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        held = json_body(post(client, JOBS, REQUESTS['hold']))['job']
        views: list = []
        # Until the spawn returns, the receipt is running without a job, so its message is Node's 'running' (the
        # longer under load); the worker's progress line then sets its own.
        wait_for(lambda: views.append(poll(client, held['id'], ('running',))) or views[-1]['progress'] == 0.25)
        assert all(view['message'] in ('running', '正在加载本地头模与前向矩阵', '构建候选区域') for view in views)
        assert views[-1]['message'] == '构建候选区域'
        joined = json_body(post(client, JOBS, REQUESTS['hold']))
        assert joined['hit'] is True and joined['job']['id'] == held['id'] and joined['job']['status'] == 'running'
        seen = json_body(post(client, LOOKUP, REQUESTS['hold']))
        assert seen['hit'] is True and seen['job']['id'] == held['id']

        queued = json_body(post(client, JOBS, REQUESTS['none']))['job']
        assert (queued['status'], queued['queue_position']) == ('queued', 1)
        later = json_body(post(client, JOBS, REQUESTS['second-hold']))['job']
        assert later['queue_position'] == 2
        health = json_body(client.get('/api/local-compute/health'))
        assert health['active_job']['id'] == held['id'] and 'result' not in health['active_job']
        status = json_body(client.get('/api/community/status'))
        assert (status['queued_tasks'], status['running_tasks']) == (2, 1)
        assert [entry['id'] for entry in status['jobs']] == [later['id'], queued['id'], held['id']]

        cancelled = client.post(f'{JOBS}/{later["id"]}/cancel')
        assert cancelled.status_code == 202
        assert json_body(cancelled)['job']['status'] == 'cancelled'
        stopping = json_body(client.post(f'{JOBS}/{held["id"]}/cancel'))['job']
        assert (stopping['status'], stopping['message']) == ('cancelling', '正在停止计算')
        stopped = poll(client, held['id'])
        assert (stopped['status'], stopped['message'], stopped['result']) == ('cancelled', '任务已停止', None)
        assert poll(client, queued['id'])['status'] == 'no_layout'
        # Cancelling a finished receipt answers its view and changes nothing.
        again = client.post(f'{JOBS}/{held["id"]}/cancel')
        assert again.status_code == 202 and json_body(again)['job']['status'] == 'cancelled'
    tree = jobs_tree(root)
    assert f'{key_of(root, REQUESTS["hold"])}/cache.json' not in tree
    assert not any(path.startswith(key_of(root, REQUESTS['second-hold'])) for path in tree)


def test_a_task_waiting_for_another_workspace_stays_queued_and_its_queue_file_unwritten(tmp_path):
    """Two workspaces of one installation compute one at a time (the installation lock). While A computes, B's
    receipt stays queued with Node's queued view and B writes nothing: no spawn intent that a crash could leave behind
    (B would then fail the task and block dispatch at its next start). Once A's worker stops, B's task runs."""
    root = tmp_path / 'root'
    compute_root(root)
    first, second = tmp_path / 'a', tmp_path / 'b'
    first.mkdir()
    second.mkdir()
    with serving(root, first) as (_, a), serving(root, second, queue_options={'retry_seconds': 0.05}) as (app, b):
        held = json_body(post(a, JOBS, REQUESTS['hold']))['job']
        wait_for(lambda: poll(a, held['id'], ('running',))['progress'] == 0.25)
        waiting = json_body(post(b, JOBS, REQUESTS['none']))['job']
        path = second / '.eeglayoutlab/queue.json'
        before, inode = path.read_bytes(), path.stat().st_ino
        deadline = time.monotonic() + 1.0  # 20 retry periods
        while time.monotonic() < deadline:
            assert path.stat().st_ino == inode and path.read_bytes() == before
            view = poll(b, waiting['id'], ('queued',))
            assert (view['message'], view['queue_position']) == ('已加入计算队列', 1)
            status = json_body(b.get('/api/community/status'))
            assert (status['queued_tasks'], status['running_tasks'], status['recovery_blocked']) == (1, 0, False)
            time.sleep(0.01)
        assert app.compute.slots['search'].contended and app.compute.radius.jobs == {}
        assert a.post(f'{JOBS}/{held["id"]}/cancel').status_code == 202
        assert poll(a, held['id'])['status'] == 'cancelled'
        assert poll(b, waiting['id'])['status'] == 'no_layout'
    assert f'{key_of(root, REQUESTS["none"])}/cache.json' in jobs_tree(root)


# --- Lookups ---------------------------------------------------------------------------------------------------------

def test_the_lookup_endpoint_answers_without_a_task_and_rejects_extra_fields(site):
    """check-local-data-library.mjs:121 over HTTP: the stored request is a hit, another radius a miss, an extra
    field a 400; no task is queued, nothing is written under R and the execution lock is never taken."""
    root, workspace, provenance = site
    request = REQUESTS['none']
    key = key_of(root, request)
    write_cache(root, key, request, radius_result(request, provenance, status='no_layout'),
                '2026-09-08T12:00:00Z')
    before = snapshot(root)
    with serving(root, workspace) as (app, client):
        for body, status, hit in ((request, 200, True), ({**request, 'radius_mm': 20}, 200, False),
                                  ({**request, 'AR': 0.9}, 400, None)):
            response = post(client, LOOKUP, body)
            assert response.status_code == status, response.text
            if hit is not None:
                assert json_body(response)['hit'] is hit
        hit = json_body(post(client, LOOKUP, request))['job']
        assert (hit['status'], hit['cached'], hit['finished_at']) == ('no_layout', True, '2026-09-08T12:00:00Z')
        assert json_body(post(client, LOOKUP, REQUESTS['done'])) == {'hit': False}
        status = json_body(client.get('/api/community/status'))
        assert (status['queued_tasks'], status['running_tasks']) == (0, 0)
        assert app.compute.radius.active is None
        assert json_body(client.get('/api/local-compute/health'))['active_job'] is None
    assert snapshot(root) == before
    assert not (record_directory(root) / LOCK).exists()
    # The hit is a cached receipt in the workspace, as Node keeps one; a repeated lookup reuses it.
    tasks = queue_file(workspace)['tasks']
    assert [(task['key'], task['status'], task['cached']) for task in tasks] == [(key, 'no_layout', True)]


def snapshot(root: Path) -> dict:
    state = {}
    for directory, folders, files in os.walk(root):
        for name in folders + files:
            info = os.lstat(os.path.join(directory, name))
            state[os.path.join(directory, name)] = (info.st_mode, info.st_size, info.st_mtime_ns)
    return state


# --- Cache-only and the bound ---------------------------------------------------------------------------------------

def test_cache_only_serves_stored_results_and_refuses_new_work(site):
    root, workspace, provenance = site
    request = REQUESTS['none']
    key = key_of(root, request)
    write_cache(root, key, request, radius_result(request, provenance, status='no_layout'), '2026-09-08T12:00:00Z')
    with serving(root, workspace, cache_only=True) as (app, client):
        health = json_body(client.get('/api/local-compute/health'))
        assert (health['maintenance'], health['drained'], health['active_job']) == (True, True, None)
        assert error(post(client, JOBS, REQUESTS['done'])) == (503, MAINTENANCE, 'service_unavailable')
        assert json_body(post(client, LOOKUP, REQUESTS['done'])) == {'hit': False}
        served = post(client, JOBS, request)
        assert served.status_code == 202 and json_body(served)['hit'] is True
        status = json_body(client.get('/api/community/status'))
        assert (status['maintenance'], status['drained'], status['queued_tasks']) == (True, True, 0)
    assert not (record_directory(root) / LOCK).exists()
    assert not any(path.startswith(key_of(root, REQUESTS['done'])) for path in jobs_tree(root))


def test_the_pending_bound_answers_queue_limited(site):
    """50 pending tasks (one running, 49 queued): the 51st is 429 with Node's message; stored results and joins of
    a pending key are still served."""
    root, workspace, _ = site
    others = [{'region_count': regions, 'radius_mm': radius, 'mode': mode}
              for mode in ('whole_surface', 'low_hair') for regions in (1, 2, 3, 4, 6) for radius in range(15, 85, 5)]
    others = [request for request in others if request not in REQUESTS.values()]
    with serving(root, workspace) as (app, client):
        held = json_body(post(client, JOBS, REQUESTS['hold']))['job']
        poll(client, held['id'], ('running',))
        for request in others[:49]:
            response = post(client, JOBS, request)
            assert response.status_code == 202, response.text
        assert error(post(client, JOBS, others[49])) == (429, QUEUE_FULL, 'queue_limited')
        joined = post(client, JOBS, others[0])
        assert joined.status_code == 202 and json_body(joined)['hit'] is True
        assert json_body(client.get('/api/community/status'))['queued_tasks'] == 49
    # Shutdown stopped the held worker; the queued receipts stay queued for the next start.
    tasks = queue_file(workspace)['tasks']
    assert sum(task['status'] == 'queued' for task in tasks) == 49


def test_the_services_share_one_record_store_and_the_two_lanes_execution_slots(site):
    """check-service-storage.mjs:12 with the queue: the workspace queue (in ``W/.eeglayoutlab``), the radius search
    and the library share one record store; the queue holds the two lanes' execution slots, each with its
    installation lock, the radius search the search lane's and the other kinds the evaluation lane's (Node had one
    slot); ``--cache-only`` pauses both, so a new submit is refused with Node's maintenance answer and the queue file is
    still written. Node's custom queue directory is dropped (R6)."""
    root, workspace, _ = site
    with serving(root, workspace, cache_only=True) as (app, client):
        compute = app.compute
        search, evaluate = compute.slots['search'], compute.slots['evaluate']
        assert Path(compute.queue.path) == workspace / '.eeglayoutlab/queue.json'
        assert compute.queue.slots == compute.slots and compute.radius.execution_slot is search
        assert (search.partner, evaluate.partner) == (evaluate, search)
        assert Path(search.lock.path) == record_directory(root) / LOCK and Path(evaluate.lock.path) == record_directory(root) / EVALUATE_LOCK
        # The library routes' runtime is what the services were built with (app._api); its library reads the
        # records through the radius search's store.
        library = compute.runtime.__self__.library()
        assert library.radius is compute.radius and library.store is compute.radius.store
        # The coordinate evaluation runs under the same slot into the same store; its names go to W.
        assert compute.design.execution_slot is evaluate and compute.design.store is compute.radius.store
        assert compute.queue.annotations is compute.annotations
        # So does signal reception, which reads its layouts through the library routes' library: v2 and the
        # catalog under the native interpreter, v1 under the radius search's.
        reception = compute.reception
        assert reception.execution_slot is evaluate and reception.store is compute.radius.store
        assert reception.library.factory() is library
        runtime = compute.runtime()
        assert (reception.python, reception.compute_python) == (runtime.native_python, runtime.python)
        assert compute.queue.adapters['source-reception'].service is reception
        assert compute.editor.execution_slot is evaluate
        assert all(slot.paused and not slot.busy for slot in (search, evaluate))
        assert error(post(client, JOBS, REQUESTS['done'])) == (503, MAINTENANCE, 'service_unavailable')
        assert queue_file(workspace)['schema'] == 'eeglayoutlab-queue/2'  # 1.0's (phase 4, slice 14)
    assert not (record_directory(root) / LOCK).exists() and not (record_directory(root) / EVALUATE_LOCK).exists()


def test_stop_soon_stops_the_running_worker_while_the_service_still_answers(site):
    """``serve``'s first signal (``ComputeHost.stop_soon``, from another thread than the services' loop) is Node's
    synchronous dispose: the services refuse new work and the running worker is stopped and its records written at
    once, not after uvicorn's graceful wait."""
    from eeglayoutlab.jobs.queue import group_alive

    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        held = json_body(post(client, JOBS, REQUESTS['hold']))['job']
        wait_for(lambda: poll(client, held['id'], ('running',))['progress'] == 0.25)
        task = queue_file(workspace)['tasks'][-1]
        pid = int(task['worker_pid'])
        assert group_alive(pid)
        app.compute.stop_soon()
        wait_for(lambda: not group_alive(pid))
        wait_for(lambda: any(path.endswith('/job.json') for path in jobs_tree(root)))
        [record] = [text for path, text in jobs_tree(root).items() if path.endswith('/job.json')]
        stored = jsjson.parse(record)
        assert (stored['id'], stored['status'], stored['message']) == (task['backend_id'], 'cancelled', '任务已停止')
        assert json_body(client.get('/api/community/status'))['available'] is False


@pytest.mark.parametrize('when', ['before the services start', 'while they are built'])
def test_a_stop_while_the_services_start_launches_nothing_and_keeps_the_queued_task(site, monkeypatch, when):
    """``serve``'s first signal can come before the compute services exist: before the lifespan starts them, or while
    they are built in a worker thread. The request is kept and they stop once built, as Node's ``dispose`` before its
    first tick: nothing is recovered or dispatched, so the task an earlier run left queued stays queued, without a
    spawn intent and without records."""
    from eeglayoutlab.server.routes.compute import ComputeHost

    root, workspace, _ = site
    (workspace / '.eeglayoutlab').mkdir(mode=0o700)
    task = {'id': '11111111-1111-4111-8111-111111111111', 'sequence': 1, 'kind': 'local-compute',
            'key': key_of(root, REQUESTS['hold']), 'request': REQUESTS['hold'], 'status': 'queued',
            'created_at': '2026-11-23T08:00:00.000Z', 'progress': 0, 'cached': False, 'catalog': {}}
    write_queue(workspace, {'schema': 'eeglayoutlab-queue/1', 'sequence': 1, 'tasks': [task]})
    if when == 'before the services start':
        start = ComputeHost.start

        async def stopped_first(self: ComputeHost) -> None:
            self.stop_soon()
            await start(self)
        monkeypatch.setattr(ComputeHost, 'start', stopped_first)
    else:
        build = ComputeHost._build

        def stopped_while_built(self: ComputeHost) -> Any:
            self.stop_soon()  # from the worker thread, while the loop runs
            return build(self)
        monkeypatch.setattr(ComputeHost, '_build', stopped_while_built)
    with serving(root, workspace) as (app, client):
        status = json_body(client.get('/api/community/status'))
        assert (status['queued_tasks'], status['running_tasks'], status['available']) == (1, 0, False)
        time.sleep(0.3)  # far longer than a dispatch takes to write its spawn intent and request.json
        assert jobs_tree(root) == {} and app.compute.queue._dispatcher is None
    [stored] = queue_file(workspace)['tasks']
    assert stored == task
    assert jobs_tree(root) == {} and not (record_directory(root) / LOCK).exists()


# --- Restart --------------------------------------------------------------------------------------------------------

def test_a_second_instance_fails_the_interrupted_task_runs_the_queued_one_and_promotes_a_stored_result(site):
    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        done = json_body(post(client, JOBS, REQUESTS['done']))['job']
        poll(client, done['id'])
        held = json_body(post(client, JOBS, REQUESTS['hold']))['job']
        poll(client, held['id'], ('running',))
        queued = json_body(post(client, JOBS, REQUESTS['none']))['job']
    state = queue_file(workspace)
    statuses = {task['id']: task['status'] for task in state['tasks']}
    assert statuses == {done['id']: 'completed', held['id']: 'running', queued['id']: 'queued'}
    assert [path for path in jobs_tree(root) if path.startswith(key_of(root, REQUESTS['hold']))
            and path.endswith('/job.json')]
    # A crash after the records were written but before the receipt was final.
    for task in state['tasks']:
        if task['id'] == done['id']:
            task['status'] = 'running'
            task.pop('finished_at', None)
    write_queue(workspace, state)

    with serving(root, workspace) as (app, client):
        interrupted = poll(client, held['id'])
        assert (interrupted['status'], interrupted['message']) == ('failed', INTERRUPTED_MESSAGE)
        promoted = poll(client, done['id'])
        assert (promoted['status'], promoted['cached'], promoted['progress']) == ('completed', True, 1)
        assert promoted['result']['status'] == 'completed'
        assert poll(client, queued['id'])['status'] == 'no_layout'
        assert json_body(client.get('/api/community/status'))['recovery_blocked'] is False
        resubmitted = json_body(post(client, JOBS, REQUESTS['hold']))['job']
        assert resubmitted['id'] != held['id'] and resubmitted['status'] in ('queued', 'running')


def test_an_unconfirmed_spawn_blocks_dispatch_until_clear_interrupted(site, caplog):
    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        queued = json_body(post(client, JOBS, REQUESTS['none']))['job']
        poll(client, queued['id'])
        waiting = json_body(post(client, JOBS, REQUESTS['done']))['job']
        poll(client, waiting['id'])
    state = queue_file(workspace)
    # A spawn intent that no pid confirmed, written just now: the machine has not restarted since.
    for task in state['tasks']:
        if task['id'] == waiting['id']:
            task.update(status='queued', starting=True, progress=0)
            task.pop('finished_at', None)
            task.pop('message', None)
    write_queue(workspace, state)
    shutil.rmtree(root / RADIUS_JOBS / key_of(root, REQUESTS['done']))

    with serving(root, workspace) as (app, client):
        status = json_body(client.get('/api/community/status'))
        assert (status['recovery_blocked'], status['queued_tasks']) == (True, 1)
        # The service log says what waits, and how to release it.
        assert ('New computations wait for a worker start of an earlier run whose outcome is unknown. Once no worker '
                'of that run is computing, start again with --clear-interrupted.') in caplog.messages
        time.sleep(0.5)
        assert poll(client, waiting['id'], ('queued',))['status'] == 'queued'
        health = json_body(client.get('/api/local-compute/health'))
        assert health['active_job']['id'] == waiting['id']
    with serving(root, workspace, clear_interrupted=True) as (app, client):
        assert json_body(client.get('/api/community/status'))['recovery_blocked'] is False
        assert poll(client, waiting['id'])['status'] == 'completed'


# --- Requests --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('kind, limit', [('local-compute', 4096), ('source-reception', 4096),
                                         ('electrode-editor', 32768), ('design-evaluation', 65536)])
def test_bodies_are_limited_per_kind_as_received(site, kind, limit):
    """Node's limits, applied before the kind's adapter is asked (the kinds of later slices reach the queue's 404
    here only because the test wires them)."""
    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        app.compute.wired = lambda name: app.compute.queue
        path = f'/api/{kind}/lookup'
        fits = '{}' + ' ' * (limit - 2)
        answer = post(client, path, fits)
        assert answer.status_code in (400, 404) and json_body(answer)['error'] != '配置过大'
        assert error(post(client, path, fits + ' ')) == (413, '配置过大', 'request_too_large')
        assert error(post(client, f'/api/{kind}/jobs', fits + ' ')) == (413, '配置过大', 'request_too_large')


def test_bodies_must_be_json_and_follow_the_request_format(site):
    root, workspace, _ = site
    padded = jsjson.stringify(REQUESTS['none'])
    padded += ' ' * (4096 - len(padded))
    with serving(root, workspace) as (app, client):
        assert error(post(client, LOOKUP, '{}', **{'content-type': 'text/plain'})) == (
            415, 'JSON required', 'unsupported_media_type')
        assert error(post(client, LOOKUP, '{"region_count":')) == (400, '请求内容不是有效的JSON', 'invalid_request')
        assert error(post(client, LOOKUP, '{"region_count":1,"region_count":2}'))[0] == 400
        assert error(post(client, JOBS, {**REQUESTS['none'], 'AR': 0.9}))[0] == 400
        assert error(post(client, JOBS, [1]))[0] == 400
        # Exactly the limit is accepted.
        assert post(client, LOOKUP, padded).status_code == 200
    assert not (record_directory(root) / LOCK).exists() and jobs_tree(root) == {}


def test_writes_need_the_csrf_token(site):
    root, workspace, _ = site
    with serving(root, workspace, csrf=False) as (app, client):
        for path in (LOOKUP, JOBS, f'{JOBS}/{UNKNOWN_ID}/cancel'):
            assert error(post(client, path, REQUESTS['none'])) == (403, CSRF_REFUSAL, 'request_forbidden')
        assert error(post(client, JOBS, REQUESTS['none'], **{'x-eeg-compute-token': 'f' * 64}))[0] == 403
        assert client.get('/api/community/status').status_code == 200
        assert error(client.get(f'{JOBS}/{UNKNOWN_ID}')) == (404, NOT_FOUND, 'not_found')
    assert queue_file(workspace)['tasks'] == []


def test_unknown_receipts_queries_and_receipts_of_other_kinds(site):
    root, workspace, _ = site
    with serving(root, workspace) as (app, client):
        id = json_body(post(client, JOBS, REQUESTS['none']))['job']['id']
        poll(client, id)
        assert error(client.get(f'{JOBS}/{UNKNOWN_ID}')) == (404, NOT_FOUND, 'not_found')
        assert error(client.post(f'{JOBS}/{UNKNOWN_ID}/cancel')) == (404, NOT_FOUND, 'not_found')
        assert error(client.get(f'{JOBS}/{id}?other=1')) == (400, 'Unsupported task query.', 'invalid_request')
        assert error(client.get(f'{JOBS}/{id}?annotation_id=a&annotation_id=b'))[1] == 'Unsupported task query.'
        assert error(client.get(f'{JOBS}/{id}?annotation_id=ABC'))[1] == 'Invalid electrode name annotation.'
        assert error(client.get(f'{JOBS}/{id}?annotation_id=' + 'a' * 64)) == (
            404, 'Electrode name annotation not found.', 'not_found')
        assert client.get(f'{JOBS}/{id}?annotation_id=').status_code == 400
        # The route pattern: ids of 36 hex digits and hyphens; anything else is the prefix's 404.
        assert error(client.get(f'{JOBS}/not-an-id'))[1:] == ('未知计算接口', 'not_found')
        assert error(client.get(JOBS))[1] == 'Unknown queue endpoint'
        assert error(client.post(f'{JOBS}/{id}'))[1] == 'Unknown queue endpoint'
        # The other kinds read their bodies (65,536, 32,768 and 4,096 bytes at most) and see only their own
        # receipts.
        for kind in ('design-evaluation', 'electrode-editor', 'source-reception'):
            assert error(post(client, f'/api/{kind}/jobs', 'x' * 100000)) == (413, '配置过大', 'request_too_large')
            assert error(client.get(f'/api/{kind}/jobs/{id}')) == (404, NOT_FOUND, 'not_found')
            assert error(post(client, f'/api/{kind}/jobs/{id}/cancel')) == (404, NOT_FOUND, 'not_found')
        assert error(client.get('/api/community/heartbeat'))[1] == 'Unknown community endpoint'
        assert error(post(client, '/api/community/heartbeat', {}))[1] == 'Unknown community endpoint'


def test_a_corrupt_queue_file_stops_the_start_and_is_kept(site):
    root, workspace, _ = site
    (workspace / '.eeglayoutlab').mkdir()
    (workspace / '.eeglayoutlab/queue.json').write_bytes(b'{broken')
    with pytest.raises(Exception):
        with serving(root, workspace):
            pass
    assert (workspace / '.eeglayoutlab/queue.json').read_bytes() == b'{broken'


def test_the_worker_script_is_the_fake(site):
    """The fixture's own check: the root's worker is the fake, so nothing scientific runs."""
    root, *_ = site
    assert 'fake-radius-plan.json' in (root / WORKER_SCRIPT).read_text(encoding='utf-8')


# --- Parity with Node's composed service ----------------------------------------------------------------------------

@needs_node
def test_the_routes_answer_and_write_as_node_does(tmp_path):
    """The steps of compute_support.STEPS against Node's ``createLocalComputeService`` and the Python application on
    the same root (built again at the same path for Python), with the same fake worker and interpreter."""
    root = tmp_path / 'root'
    compute_root(root)
    scratch = tmp_path / 'node'
    scratch.mkdir()
    theirs = run_node(root, scratch)
    node_tree = jobs_tree(root)
    # Three files for each stored result (done, none), two for each other run (crash, stale, hold).
    assert len(node_tree) == 12, sorted(node_tree)
    root.rename(tmp_path / 'root.node')
    compute_root(root)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    ours = run_python(root, workspace)
    expected, actual = masked(theirs['answers'], theirs['token']), masked(ours['answers'], ours['token'])
    for step, (node, python) in enumerate(zip(expected, actual)):
        assert python == node, f'step {step}: {python} != {node}'
    assert len(actual) == len(expected)
    assert masked_tree(ours['tree']) == masked_tree(node_tree)


# A root whose results are kept elsewhere through a link: neither host computes there.
LINKED_STEPS = [
    {'method': 'POST', 'path': '/api/local-compute/lookup', 'body': REQUESTS['done']},
    {'method': 'POST', 'path': '/api/local-compute/jobs', 'body': REQUESTS['done']},
    {'method': 'GET', 'path': '/api/local-compute/jobs/{0}', 'until': TERMINAL},
    {'method': 'GET', 'path': '/api/community/status'},
]


@needs_node
def test_a_results_tree_linked_out_of_the_root_fails_the_task_as_node_does(tmp_path):
    """``R/results`` a link to a directory outside the root: Node's run path refuses at ``createBatch`` with
    ``Record directory leaves the repository.``, which the receipt keeps; the Python service's installation lock
    meets that directory first and gives the same refusal, so the view and the status are Node's within one run
    (after a restart they differ: Python's receipt has no spawn intent, test_queue). Nothing is written through the
    link."""
    root = tmp_path / 'root'
    compute_root(root)
    outside = tmp_path / 'outside'
    (root / 'results').rename(outside)
    (root / 'results').symlink_to(outside, target_is_directory=True)
    before = sorted(str(path.relative_to(outside)) for path in outside.rglob('*'))
    scratch = tmp_path / 'node'
    scratch.mkdir()
    theirs = run_node(root, scratch, LINKED_STEPS)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    ours = run_python(root, workspace, LINKED_STEPS)
    expected, actual = masked(theirs['answers'], theirs['token']), masked(ours['answers'], ours['token'])
    assert actual == expected
    job = jsjson.parse(actual[2]['body'])['job']
    assert (job['status'], job['message']) == ('failed', 'Record directory leaves the repository.')
    assert sorted(str(path.relative_to(outside)) for path in outside.rglob('*')) == before


def respelled_root(root: Path) -> None:
    """``compute_root(root)`` with ``R/results`` moved to ``R/store/results`` and linked there by an absolute path
    that spells the root in upper case; skips on a volume that does not ignore case."""
    compute_root(root)
    spelled = root.with_name(root.name.upper()) / 'store/results'
    (root / 'store').mkdir()
    (root / 'results').rename(root / 'store/results')
    if not spelled.exists():
        pytest.skip('the volume distinguishes case')
    (root / 'results').symlink_to(spelled, target_is_directory=True)


@needs_node
def test_a_results_link_that_spells_the_root_another_way_computes_as_node_does(tmp_path):
    """On a volume that ignores case (macOS), ``createBatch`` resolves each directory with ``realpath(3)``, which
    returns the on-disk spelling, so Node computes on a root whose ``results`` link spells the root in another case
    and stores the result; the installation lock resolves the directories the same way, so the answers, the status
    and the record tree are Node's."""
    root = tmp_path / 'root'
    respelled_root(root)
    scratch = tmp_path / 'node'
    scratch.mkdir()
    theirs = run_node(root, scratch, LINKED_STEPS)
    node_tree = jobs_tree(root)
    assert len(node_tree) == 3, sorted(node_tree)
    shutil.rmtree(root)
    respelled_root(root)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    ours = run_python(root, workspace, LINKED_STEPS)
    expected, actual = masked(theirs['answers'], theirs['token']), masked(ours['answers'], ours['token'])
    assert actual == expected
    assert jsjson.parse(actual[2]['body'])['job']['status'] == 'completed'
    assert masked_tree(ours['tree']) == masked_tree(node_tree)


# --- The coordinate evaluation ----------------------------------------------------------------------------------------

DESIGN_JOBS_PATH = '/api/design-evaluation/jobs'
DESIGN_LOOKUP = '/api/design-evaluation/lookup'


@pytest.fixture
def design_site(tmp_path):
    """A design root (``design_compute_root``: the stand-in worker, a stored evaluation, the library inputs) and a
    workspace."""
    root = design_compute_root(tmp_path / 'design')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    return root, workspace


def submit_design(client: Any, body: Any) -> dict:
    answer = post(client, DESIGN_JOBS_PATH, body)
    assert answer.status_code == 202, answer.text
    return json_body(answer)


def test_an_evaluation_runs_and_its_names_are_an_annotation_of_the_workspace(design_site):
    """check-design-evaluation-live.mjs's flow on the stand-in worker: submitted with names and source metadata, the
    evaluation runs to its stored record; the names are an annotation under W (never under R) referenced by the
    receipt, and the job view, the library record and its bundle show it for ``?annotation_id``
    (check-electrode-annotations.mjs:147, HTTP half). An annotation Node wrote under R is read by the library too,
    but a receipt shows only the variants it references."""
    from .library_support import annotation, write_annotation

    root, workspace = design_site
    key = design_key(root, DESIGN_REQUESTS['done'])
    with serving(root, workspace) as (app, client):
        job = submit_design(client, envelope(DESIGN_REQUESTS['done'], 'A', SOURCE))['job']
        assert (job['status'], job['message'], job['key']) == ('queued', '已加入计算队列', key)
        id, own = job['id'], job['annotation_id']
        assert job['electrode_annotation']['electrode_names'] == names('A')
        done = poll(client, id, kind='design-evaluation')
        assert (done['status'], done['message'], done['progress']) == ('completed', '设计评价已完成并保存', 1)
        assert 'annotation_id' not in done
        [task] = queue_file(workspace)['tasks']
        assert (task['kind'], task['annotation_refs']) == ('design-evaluation', [own])
        stored = annotation_tree(workspace / WORKSPACE_ANNOTATIONS)
        assert list(stored) == [f'{own}.json'] and stored[f'{own}.json'][1] == 0o600
        assert not (root / NODE_ANNOTATIONS).exists()
        record = jsjson.parse(stored[f'{own}.json'][0])
        assert (record['record_id'], record['electrode_names'], record['source_metadata']) == (key, names('A'), SOURCE)

        view = json_body(design_view(client, id, own))['job']
        assert (view['annotation_id'], view['electrode_annotation']['id']) == (own, own)
        assert error(design_view(client, id, 'b' * 64)) == (404, 'Electrode name annotation not found.', 'not_found')
        library = f'/api/local-compute/library/{key}'
        for path in (f'{library}?annotation_id={own}', f'{library}/bundle?annotation_id={own}'):
            answer = client.get(path)
            assert answer.status_code == 200, answer.text
            body = json_body(answer)
            shown = body['record'] if 'record' in body and 'schema' not in body else body
            assert shown['electrode_annotation']['electrode_names'] == names('A')
        assert error(client.get(f'{library}?annotation_id={own}&other=1')) == (
            400, 'Invalid electrode name annotation query.', 'invalid_request')

        theirs = annotation('browser-a', key)
        write_annotation(root / NODE_ANNOTATIONS, theirs)
        answer = client.get(f'{library}?annotation_id={theirs["id"]}')
        assert answer.status_code == 200, answer.text
        assert json_body(answer)['record']['electrode_annotation']['id'] == theirs['id']
        assert error(design_view(client, id, theirs['id']))[0] == 404
    assert (root / DESIGN_JOBS / key / 'cache.json').is_file()


def test_a_lookup_miss_writes_nothing_and_a_stored_evaluation_is_one_receipt(design_site):
    """A lookup never writes a record, an annotation or a receipt for a miss; the stored evaluation is a hit, the
    one cached receipt (Node's ``{hit: true, job}``) whether or not names come with it, and names given to it are
    kept as its annotation."""
    root, workspace = design_site
    before = snapshot(root)
    with serving(root, workspace) as (app, client):
        for body in (DESIGN_REQUESTS['done'], envelope(DESIGN_REQUESTS['done'], 'A')):
            assert json_body(post(client, DESIGN_LOOKUP, body)) == {'hit': False}
        assert queue_file(workspace)['tasks'] == []
        assert not (workspace / WORKSPACE_ANNOTATIONS).exists()
        assert json_body(client.get('/api/design-evaluation/health'))['active_job'] is None

        plain = submit_design(client, DESIGN_REQUESTS['cached'])
        assert plain['hit'] is True and 'annotation_id' not in plain['job']
        cached = plain['job']
        # Node's design lookup gives no finish time, so the receipt's is the time of the hit.
        assert (cached['status'], cached['message'], cached['cached']) == ('completed', '设计评价已完成', True)
        named = submit_design(client, envelope(DESIGN_REQUESTS['cached'], 'A'))
        assert named['hit'] is True and named['job']['id'] == cached['id']
        again = json_body(post(client, DESIGN_LOOKUP, envelope(DESIGN_REQUESTS['cached'], 'A')))
        assert again['job']['id'] == cached['id']
        assert again['job']['annotation_id'] == named['job']['annotation_id']
        [task] = queue_file(workspace)['tasks']
        assert (task['id'], task['cached'], task['annotation_refs']) == (
            cached['id'], True, [named['job']['annotation_id']])
    assert snapshot(root) == before
    assert not (record_directory(root) / LOCK).exists()


def test_identical_evaluations_join_and_a_cancelled_one_stores_nothing(design_site):
    """Identical submissions join one receipt while it runs (the health names it as the active job); its
    cancellation stops the worker (Node's ``计算已停止``) and writes no record, and the next task runs."""
    from eeglayoutlab.jobs.queue import group_alive

    root, workspace = design_site
    with serving(root, workspace) as (app, client):
        held = submit_design(client, envelope(DESIGN_REQUESTS['hold'], 'A'))['job']
        wait_for(lambda: poll(client, held['id'], ('running',), kind='design-evaluation')['progress'] == 0.25)
        joined = submit_design(client, envelope(DESIGN_REQUESTS['hold'], 'B'))
        assert joined['hit'] is True and joined['job']['id'] == held['id']
        assert json_body(client.get('/api/design-evaluation/health'))['active_job']['id'] == held['id']
        waiting = submit_design(client, DESIGN_REQUESTS['done'])['job']
        pid = app.compute.design.active_pid()
        assert pid and group_alive(pid)
        cancelled = json_body(post(client, f'{DESIGN_JOBS_PATH}/{held["id"]}/cancel'))['job']
        assert cancelled['status'] in ('cancelling', 'cancelled')
        stopped = poll(client, held['id'], ('cancelled',), kind='design-evaluation')
        assert stopped['message'] == '计算已停止'
        wait_for(lambda: not group_alive(pid))
        assert poll(client, waiting['id'], kind='design-evaluation')['status'] == 'completed'
        [task] = [task for task in queue_file(workspace)['tasks'] if task['id'] == held['id']]
        assert len(task['annotation_refs']) == 2
        assert json_body(design_view(client, held['id'], task['annotation_refs'][1]))['job']['status'] == 'cancelled'
    assert not (root / DESIGN_JOBS / design_key(root, DESIGN_REQUESTS['hold']) / 'cache.json').exists()


def test_a_restart_fails_the_interrupted_evaluation_and_keeps_its_annotations(design_site):
    """Closing the service stops the running worker; the next instance fails that receipt with the interrupted
    message, and its annotation views survive in the workspace."""
    from eeglayoutlab.jobs.queue import group_alive

    root, workspace = design_site
    with serving(root, workspace) as (app, client):
        held = submit_design(client, envelope(DESIGN_REQUESTS['hold'], 'A'))['job']
        wait_for(lambda: poll(client, held['id'], ('running',), kind='design-evaluation')['progress'] == 0.25)
        pid = app.compute.design.active_pid()
        assert pid and group_alive(pid)
    wait_for(lambda: not group_alive(pid))
    [task] = queue_file(workspace)['tasks']
    assert task['status'] == 'running' and task['annotation_refs'] == [held['annotation_id']]
    with serving(root, workspace) as (app, client):
        failed = poll(client, held['id'], kind='design-evaluation')
        assert (failed['status'], failed['message']) == ('failed', INTERRUPTED_MESSAGE)
        view = json_body(design_view(client, held['id'], held['annotation_id']))['job']
        assert view['electrode_annotation']['electrode_names'] == names('A')
        again = submit_design(client, envelope(DESIGN_REQUESTS['hold'], 'A'))['job']
        assert again['id'] != held['id'] and again['annotation_id'] == held['annotation_id']


def test_a_restart_promotes_an_interrupted_evaluation_whose_result_was_stored(design_site):
    """A receipt left running although its record was published (a crash after ``cache.json``, or a shutdown while
    the context was computed again) comes back completed and cached, with the finish time Node's reconciliation
    takes from ``cache.json`` (a hit's view has none); one whose result was never stored stays failed, and so does
    one whose record is a lookup hit but names another identity than its key's, which Node's reconciliation retains
    (``Cache request, identity or result checksum mismatch.``)."""
    from eeglayoutlab.jobs.design_result import normalize_design_request
    from eeglayoutlab.jobs.identity import design_context
    from eeglayoutlab.jobs.integrity import InputIntegrity

    from .design_support import run_result

    root, workspace = design_site
    (workspace / '.eeglayoutlab').mkdir(mode=0o700)
    held = normalize_design_request(DESIGN_REQUESTS['hold'])
    context = design_context(str(root), sys.executable, InputIntegrity(str(root)), held)
    result = run_result(held)
    write(root, f'{DESIGN_JOBS}/{context.key}/cache.json', {
        'key': context.key, 'identity': {**context.identity, 'threads': 2}, 'result': result,
        'result_sha256': jsjson.sha256_hex(result), 'finished_at': '2026-01-01T00:00:00.000Z'})

    def running(id: str, name: str, sequence: int) -> dict:
        return {'id': id, 'sequence': sequence, 'kind': 'design-evaluation',
                'key': design_key(root, DESIGN_REQUESTS[name]),
                'request': normalize_design_request(DESIGN_REQUESTS[name]), 'status': 'running',
                'created_at': '2026-11-23T08:00:00.000Z', 'progress': 0.75, 'cached': False, 'catalog': {},
                'backend_id': f'{sequence}' * 8 + '-0000-4000-8000-000000000000'}

    stored, lost = running('11111111-1111-4111-8111-111111111111', 'cached', 1), \
        running('33333333-3333-4333-8333-333333333333', 'done', 2)
    altered = running('22222222-2222-4222-8222-222222222222', 'hold', 3)
    write_queue(workspace, {'schema': 'eeglayoutlab-queue/1', 'sequence': 3, 'tasks': [stored, lost, altered]})
    with serving(root, workspace) as (app, client):
        promoted = poll(client, stored['id'], kind='design-evaluation')
        assert (promoted['status'], promoted['cached'], promoted['progress'], promoted['finished_at']) == (
            'completed', True, 1, '2026-01-01T00:00:00.000Z')
        assert promoted['result']['request'] == stored['request']
        assert json_body(post(client, DESIGN_LOOKUP, DESIGN_REQUESTS['hold']))['hit'] is True
        for task in (lost, altered):
            failed = poll(client, task['id'], kind='design-evaluation')
            assert (failed['status'], failed['message']) == ('failed', INTERRUPTED_MESSAGE)
    tasks = {task['id']: task for task in queue_file(workspace)['tasks']}
    assert 'backend_id' not in tasks[stored['id']] and tasks[stored['id']]['status'] == 'completed'


def test_the_health_of_a_receipt_whose_annotation_is_gone_answers_as_its_view(design_site):
    """Health views the active receipt with its last annotation; once that file is removed or fails its checks,
    health answers as Node's middleware does (404 or 409 with the annotation's message), not 500."""
    from eeglayoutlab.jobs.annotations import INTEGRITY, NOT_FOUND

    root, workspace = design_site
    with serving(root, workspace) as (app, client):
        held = submit_design(client, envelope(DESIGN_REQUESTS['hold'], 'A'))['job']
        wait_for(lambda: poll(client, held['id'], ('running',), kind='design-evaluation')['progress'] == 0.25)
        health = '/api/design-evaluation/health'
        assert json_body(client.get(health))['active_job']['annotation_id'] == held['annotation_id']
        path = workspace / WORKSPACE_ANNOTATIONS / f'{held["annotation_id"]}.json'
        data = path.read_bytes()
        path.unlink()
        assert error(client.get(health)) == (404, NOT_FOUND, 'not_found')
        assert error(client.get('/api/community/status')) == (404, NOT_FOUND, 'not_found')
        path.write_bytes(data.replace(b'"A-Channel05"', b'"Z-Channel05"'))
        path.chmod(0o600)
        assert error(client.get(health)) == (409, INTEGRITY, 'compute_busy')
        post(client, f'{DESIGN_JOBS_PATH}/{held["id"]}/cancel')
        poll(client, held['id'], ('cancelled',), kind='design-evaluation')


def test_stop_soon_and_cache_only_reach_the_coordinate_evaluation(design_site):
    """``ComputeHost.stop_soon`` stops a running evaluation's worker while the service answers, and nothing is
    stored for it; under ``--cache-only`` the stored evaluation is served and new work refused."""
    from eeglayoutlab.jobs.queue import group_alive

    root, workspace = design_site
    with serving(root, workspace) as (app, client):
        held = submit_design(client, DESIGN_REQUESTS['hold'])['job']
        wait_for(lambda: poll(client, held['id'], ('running',), kind='design-evaluation')['progress'] == 0.25)
        pid = app.compute.design.active_pid()
        assert pid and group_alive(pid)
        app.compute.stop_soon()
        wait_for(lambda: not group_alive(pid))
        assert json_body(client.get('/api/community/status'))['available'] is False
    assert not (root / DESIGN_JOBS / design_key(root, DESIGN_REQUESTS['hold']) / 'cache.json').exists()
    with serving(root, workspace, cache_only=True) as (app, client):
        assert submit_design(client, DESIGN_REQUESTS['cached'])['hit'] is True
        assert error(post(client, DESIGN_JOBS_PATH, DESIGN_REQUESTS['done'])) == (
            503, MAINTENANCE, 'service_unavailable')


def test_a_receipt_whose_identity_changed_after_close_is_not_served(design_site):
    """A stored evaluation's receipt is prepared again when the next instance views it: once a code input of the
    identity changed, the view asks for a new submission and the lookup misses."""
    from eeglayoutlab.jobs.queue import VIEW_KEY_CHANGED

    root, workspace = design_site
    with serving(root, workspace) as (app, client):
        done = submit_design(client, envelope(DESIGN_REQUESTS['done'], 'A'))['job']
        poll(client, done['id'], kind='design-evaluation')
    with open(root / changed_input(), 'a', encoding='utf-8') as handle:
        handle.write('# changed after the run\n')
    with serving(root, workspace) as (app, client):
        view = json_body(client.get(f'{DESIGN_JOBS_PATH}/{done["id"]}'))['job']
        assert (view['status'], view['message'], view['result']) == ('failed', VIEW_KEY_CHANGED, None)
        assert json_body(post(client, DESIGN_LOOKUP, DESIGN_REQUESTS['done'])) == {'hit': False}


def test_a_receipt_takes_one_hundred_name_variants_over_http(design_site):
    """check-electrode-annotations.mjs:142-143 over HTTP: Node's bound of 100 variants per receipt, 413 with its
    message; a known variant is still reused."""
    from eeglayoutlab.jobs.queue import TASK_VARIANTS

    root, workspace = design_site
    with serving(root, workspace) as (app, client):
        first = submit_design(client, envelope(DESIGN_REQUESTS['done'], 'V0'))['job']
        # Settled first: while the receipt still runs, a submission that finds the record just written is a
        # receipt of its own, in Node as here (its status is the receipt's, not the job's).
        poll(client, first['id'], kind='design-evaluation')
        for index in range(1, 100):
            assert submit_design(client, envelope(DESIGN_REQUESTS['done'], f'V{index}'))['job']['id'] == first['id']
        assert error(post(client, DESIGN_JOBS_PATH, envelope(DESIGN_REQUESTS['done'], 'V100'))) == (
            413, TASK_VARIANTS, 'request_too_large')
        reused = submit_design(client, envelope(DESIGN_REQUESTS['done'], 'V7'))['job']
        assert reused['id'] == first['id']
    assert len(queue_file(workspace)['tasks'][0]['annotation_refs']) == 100


def test_design_writes_need_the_csrf_token_and_fit_the_kind_limit(design_site):
    """The design kind's writes carry the CSRF token, and its envelope may take 65,536 bytes, not one more; the
    multibyte names of a body that arrives one byte per chunk are kept intact."""
    root, workspace = design_site
    body = envelope(DESIGN_REQUESTS['done'], 'A')
    with serving(root, workspace, csrf=False) as (app, client):
        for path in (DESIGN_LOOKUP, DESIGN_JOBS_PATH, f'{DESIGN_JOBS_PATH}/{UNKNOWN_ID}/cancel'):
            assert error(post(client, path, body)) == (403, CSRF_REFUSAL, 'request_forbidden')
    assert queue_file(workspace)['tasks'] == []
    with serving(root, workspace) as (app, client):
        assert json_body(post(client, DESIGN_LOOKUP, padded(body, 65536))) == {'hit': False}
        assert error(post(client, DESIGN_LOOKUP, padded(body, 65537)))[0] == 413
        token = json_body(client.get('/api/design-evaluation/health'))['token']
        data = jsjson.stringify(envelope(DESIGN_REQUESTS['done'], 'B')).encode('utf-8')
        status, headers, text = chunked(app, client, 'POST', DESIGN_JOBS_PATH, data,
                                        {'content-type': 'application/json', 'x-eeg-compute-token': token})
        assert status == 202, text
        own = jsjson.parse(text)['job']['annotation_id']
        stored = annotation_tree(workspace / WORKSPACE_ANNOTATIONS)[f'{own}.json'][0]
        assert jsjson.parse(stored)['electrode_names'] == names('B')


@needs_node
def test_the_design_steps_run_on_the_service(tmp_path, monkeypatch):
    """compute_support.DESIGN_STEPS on the Python application over a design root, with the stand-in worker: every
    step is answered, the library route reads measured geometry, and the named submissions leave their annotations
    in the workspace and none under the root.

    Until the Node host left the repository (phase 4 plan, slice 2) every answer and every record was also compared
    with what its composed service gave for the same steps; a key the host computed is in all of them, so no
    recording could stand in for it. What each step reaches (its status, and the refusal's message or the job's
    state and message) is held to ``steps_reached.json``, written on the day those answers still equalled the
    host's; the bodies beyond that are not compared any more."""
    root = design_compute_root(tmp_path / 'design')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    measured = null_measured_geometry(monkeypatch)
    ours = run_python(root, workspace, DESIGN_STEPS)
    assert measured, 'the library route reads no measured geometry'
    actual = masked(cache_digests(ours['answers'], ours['design_tree']), ours['token'])
    assert steps_reached(actual) == expected_steps('design')
    assert len(ours['annotations']) == 6
    assert not (root / NODE_ANNOTATIONS).exists()


NUL_STEPS = [
    {'method': 'POST', 'path': DESIGN_LOOKUP, 'body': DESIGN_REQUESTS['done']},
    {'method': 'POST', 'path': DESIGN_JOBS_PATH, 'body': envelope(DESIGN_REQUESTS['done'], 'A')},
    {'method': 'GET', 'path': '/api/community/status'},
]


@needs_node
def test_a_context_path_with_a_nul_byte_is_an_internal_fault_as_in_node(tmp_path):
    """A configured input path with a NUL byte: Node's ``ERR_INVALID_ARG_VALUE`` is a ``TypeError``, so
    ``publicFailure`` answers 500 with the generic message, not the error's text with the installation's path, and a
    receipt that meets it at dispatch shows the generic message (``publicMessage``). Nothing is written."""
    from eeglayoutlab.jobs import nodefs
    from eeglayoutlab.jobs.annotations import LOCAL_OWNER
    from eeglayoutlab.jobs.queue import INTERNAL_MESSAGE, public_message

    root = design_compute_root(tmp_path / 'design')
    config = root / 'configs/ernie_fem_point_pilot.json'
    config.write_text(config.read_text(encoding='utf-8').replace('"data/head.msh"', '"data/head.msh\\u0000"'),
                      encoding='utf-8')
    records = design_tree(root)
    scratch = tmp_path / 'node'
    scratch.mkdir()
    theirs = run_node(root, scratch, NUL_STEPS, owner=LOCAL_OWNER)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    ours = run_python(root, workspace, NUL_STEPS)
    actual = masked(ours['answers'], ours['token'])
    assert actual == masked(theirs['answers'], theirs['token'])
    internal = {'error': INTERNAL_MESSAGE, 'code': 'internal_error'}
    assert [(answer['status'], jsjson.parse(answer['body'])) for answer in actual[:2]] == [(500, internal)] * 2
    assert design_tree(root) == records and ours['annotations'] == {} and ours['queue']['tasks'] == []
    with pytest.raises(nodefs.InvalidArgValueError) as raised:
        nodefs.check_path(str(root / 'data/head.msh\0'))
    assert isinstance(raised.value, TypeError) and public_message(raised.value) == INTERNAL_MESSAGE


# --- The electrode editor ---------------------------------------------------------------------------------------------

EDITOR = '/api/electrode-editor'
EDITOR_JOBS_PATH = f'{EDITOR}/jobs'
EDITOR_LOOKUP = f'{EDITOR}/lookup'


@pytest.fixture
def editor_site(tmp_path):
    """An editor root (``editor_compute_root``: parents of every kind, the stand-in workers of the editor and the
    coordinate evaluation, the plan and two stored edits), its real path and a workspace."""
    built = editor_compute_root(tmp_path / 'editor')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    return built, Path(built['root']), workspace


def submit_edit(client: Any, body: Any) -> dict:
    answer = post(client, EDITOR_JOBS_PATH, body)
    assert answer.status_code == 202, answer.text
    return json_body(answer)


def poll_edit(client: Any, id: str, statuses: tuple[str, ...] = TERMINAL) -> dict:
    return poll(client, id, statuses, kind='electrode-editor')


def parent_catalog(client: Any, parent_id: str) -> dict:
    """``receiptCatalog``'s members taken from the parent's library record (a strict-area record has no request)."""
    record = json_body(client.get(f'/api/local-compute/library/{parent_id}'))['record']
    return {'parent_label': record['label'], 'region_count': record['region_count'],
            'mask_codes': (record.get('request') or {}).get('mask_codes') or [], 'location_mode': record['mode'],
            'electrode_count': len(record['layout']['xyzMm'])}


def rewrite_parent(root: Path, parent_id: str, layout: bool = True) -> None:
    """Changes a radius parent's record: with ``layout``, a vertex of its first region patch (its result digest
    written again), so its layout and its parent digest change; otherwise only its finish time, outside the result,
    so its library record changes and (since batch 3) its parent digest does not."""
    path = root / RADIUS_JOBS / parent_id / 'cache.json'
    text = path.read_text(encoding='utf-8')
    if not layout:
        assert text.count('T08:00:00Z"') == 1
        path.write_text(text.replace('T08:00:00Z"', 'T08:00:00.000Z"'), encoding='utf-8')
        return
    cache = jsjson.parse(text)
    cache['result']['layout']['regionPatchVertexIndices'][0][0] += 1000
    cache['result_sha256'] = jsjson.sha256_hex(cache['result'])
    path.write_text(jsjson.stringify(cache), encoding='utf-8')


def test_an_edit_is_prepared_then_evaluated_and_its_evaluation_is_an_editor_record(editor_site):
    """check-electrode-editor-live.mjs's flow on the stand-in worker: a lookup miss writes nothing; the parent is
    prepared (the view carries its digest and the receipt the parent's catalog), then evaluated with that digest;
    the records are Node's under ``R/results/v2/electrode_editor_jobs`` (their identity the service's own: the design
    identity with the editor worker's closure as its ``code`` and the parent's digest appended, where Node's B17
    identity appended two digests of the editor's files), the evaluation is listed by
    ``GET /api/electrode-editor/records``, and asked again each is the stored receipt."""
    import hashlib

    import worker_files
    from eeglayoutlab.jobs.editor import EDITOR_CACHE_SCHEMA

    built, root, workspace = editor_site
    r, ids, digests, stored_keys = built['requests'], built['ids'], built['digests'], built['stored']
    before = snapshot(root)
    with serving(root, workspace) as (app, client):
        assert json_body(post(client, EDITOR_LOOKUP, r['prepare'])) == {'hit': False}
        assert queue_file(workspace)['tasks'] == [] and snapshot(root) == before

        def records() -> dict:
            return {row['key']: row for row in json_body(client.get(f'{EDITOR}/records'))['records']}
        assert list(records()) == [stored_keys['stored-evaluate']]

        job = submit_edit(client, r['prepare'])['job']
        assert (job['status'], job['message'], job['key']) == ('queued', '已加入计算队列', editor_key(root, r['prepare']))
        prepared = poll_edit(client, job['id'])
        assert (prepared['status'], prepared['message'], prepared['progress'], prepared['cached']) == (
            'completed', '设计评价已完成并保存', 1, False)
        assert prepared['parent_digest'] == digests['cache']
        assert prepared['result']['parent']['id'] == ids['cache'] and len(prepared['result']['regions']) == 2
        catalog = parent_catalog(client, ids['cache'])
        assert prepared['catalog'] == {**catalog, 'parent_id': ids['cache'], 'protocol': 'electrode-editor/1'}

        body = {'action': 'evaluate', 'parent_id': ids['cache'], 'parent_digest': prepared['parent_digest'],
                'seed': 2026, 'slots': [{'bank_index': i, 'enabled': i != 5} for i in prepared['result']
                                        ['original_indices']]}
        assert body == r['done']
        evaluated = poll_edit(client, submit_edit(client, body)['job']['id'])
        assert (evaluated['status'], evaluated['result']['electrode_count']) == ('completed', 63)
        assert evaluated['catalog'] == {**catalog, 'electrode_count': 63, 'parent_id': ids['cache'],
                                        'protocol': 'electrode-editor/1'}
        key = evaluated['key']
        files = sorted(re.sub('/[0-9a-f-]{36}/', '/<batch>/', path) for path in editor_tree(root)
                       if path.startswith(key))
        assert files == [f'{key}/<batch>/job.json', f'{key}/<batch>/request.json', f'{key}/cache.json']
        stored = jsjson.parse((root / EDITOR_JOBS / key / 'cache.json').read_text(encoding='utf-8'))
        assert list(stored) == ['key', 'identity', 'result', 'result_sha256', 'finished_at']
        identity = stored['identity']
        assert list(identity)[:4] == ['schema', 'code', 'data', 'threads'] and list(identity)[-1] == 'parent_digest'
        assert not {'editor_sha256', 'editor_implementation_sha256'} & set(identity)
        assert (identity['schema'], identity['parent_digest']) == (EDITOR_CACHE_SCHEMA, digests['cache'])
        assert EDITOR_CACHE_SCHEMA == 'electrode-editor-cache/2' and 'digests' not in identity  # slice 14
        # The stored code: the editor worker's closure by module name, then the resources it declares (slice 13,
        # step 3), each the digest of the root's file.
        editor_files = worker_files.closure_paths('electrode_editor')
        editor_resources = worker_files.resource_paths('electrode_editor')
        assert list(identity['code']) == [*editor_files, *editor_resources]
        assert identity['code'] == {name: hashlib.sha256((root / path).read_bytes()).hexdigest()
                                    for name, path in {**editor_files, **editor_resources}.items()}
        assert editor_files['eeglayoutlab.workflows.electrode_editor'] == EDITOR_MODULE_FILE
        listed = records()
        assert set(listed) == {key, stored_keys['stored-evaluate']}
        record = listed[key]
        assert (record['parent_id'], record['electrode_count'], record['restored_as']) == (
            ids['cache'], 63, 'draft_requires_current_evaluation')

        for receipt, request in ((prepared, r['prepare']), (evaluated, r['done'])):
            again = submit_edit(client, request)
            assert again['hit'] is True and again['job']['id'] == receipt['id']
            assert (again['job']['cached'], again['job']['source']) == (True, 'local_compute')
            assert json_body(post(client, EDITOR_LOOKUP, request))['job']['id'] == receipt['id']
        assert len(queue_file(workspace)['tasks']) == 2
        assert json_body(client.get(f'{EDITOR}/health'))['active_job'] is None
    assert all(not Path(slot.lock.path).exists() or slot.available() for slot in app.compute.slots.values())


def test_a_stored_edit_is_one_cached_receipt_and_the_catalogs_list_parents_and_evaluations(editor_site):
    """Stored edits neither host computed: each is a hit, one cached receipt (``local_cache``) with the parent's
    digest and catalog, reused by later submits and lookups; the parents route lists the layouts the editor offers
    and the records route the stored evaluation. Nothing is written under R."""
    built, root, workspace = editor_site
    r, ids, digests, stored = built['requests'], built['ids'], built['digests'], built['stored']
    before = snapshot(root)
    with serving(root, workspace) as (app, client):
        listed = {row['id'] for row in json_body(client.get(f'{EDITOR}/parents'))['records']}
        assert {ids[name] for name in EDITOR_ACCEPTED} <= listed
        assert not listed & {ids[name] for name in ('strict-no-layout', 'historical', 'offline', 'design',
                                                    'cache-spatial', 'cache-unpatched', 'cache-no-layout')}
        records = json_body(client.get(f'{EDITOR}/records'))['records']
        assert [(row['key'], row['finished_at']) for row in records] == [(stored['stored-evaluate'], STORED_AT)]
        receipts = []
        for name, parent in (('stored-prepare', 'strict-2'), ('stored-evaluate', 'cache-prior')):
            answer = submit_edit(client, r[name])
            job = answer['job']
            assert answer['hit'] is True
            assert (job['status'], job['message'], job['cached'], job['source'], job['key']) == (
                'completed', '设计评价已完成', True, 'local_cache', stored[name])
            # Node's design lookup, the editor's, gives no finish time: the receipt's is the time of the hit.
            assert job['parent_digest'] == digests[parent] and job['finished_at'] != STORED_AT
            catalog = {**parent_catalog(client, ids[parent]), 'parent_id': ids[parent],
                       'protocol': 'electrode-editor/1'}
            if name == 'stored-evaluate':
                catalog['electrode_count'] = 63
            assert job['catalog'] == catalog
            assert submit_edit(client, r[name])['job']['id'] == job['id']
            assert json_body(post(client, EDITOR_LOOKUP, r[name]))['job']['id'] == job['id']
            receipts.append(job['id'])
        tasks = queue_file(workspace)['tasks']
        assert [(task['id'], task['kind'], task['cached']) for task in tasks] == [
            (id, 'electrode-editor', True) for id in receipts]
    assert snapshot(root) == before and not (record_directory(root) / LOCK).exists()


def test_the_editor_shares_the_queue_and_the_slot_with_the_coordinate_evaluation_and_the_radius_search(editor_site):
    """check-electrode-editor.mjs:68 over HTTP: the editor runs under the coordinate evaluation's slot (the
    evaluation lane) and into the record store of the other kinds, reading its parents from a library on the radius
    search; while an edit runs, an identical edit joins it and a coordinate evaluation and a radius search wait in the
    queue, each first in its lane, the search because memory is short (``squeezed``); once the edit is cancelled
    (``计算已停止``, nothing stored) the evaluation runs, then the search."""
    from eeglayoutlab.jobs.library import Library
    from eeglayoutlab.jobs.queue import group_alive

    built, root, workspace = editor_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        compute = app.compute
        evaluate = compute.slots['evaluate']
        assert compute.editor.execution_slot is evaluate and compute.design.execution_slot is evaluate
        assert compute.editor.store is compute.radius.store
        held = submit_edit(client, r['hold'])['job']
        wait_for(lambda: poll_edit(client, held['id'], ('running',))['progress'] == 0.25)
        library = compute.editor.library
        assert isinstance(library, Library) and library.radius is compute.radius
        joined = submit_edit(client, r['hold'])
        assert joined['hit'] is True and joined['job']['id'] == held['id']
        design = submit_design(client, DESIGN_REQUESTS['done'])['job']
        radius = json_body(post(client, JOBS, REQUESTS['crash']))['job']
        assert [(job['status'], job['queue_position']) for job in (design, radius)] == [('queued', 1), ('queued', 1)]
        assert json_body(client.get(f'{EDITOR}/health'))['active_job']['id'] == held['id']
        assert json_body(client.get('/api/design-evaluation/health'))['active_job']['id'] == design['id']
        status = json_body(client.get('/api/community/status'))
        assert (status['queued_tasks'], status['running_tasks']) == (2, 1)
        pid = compute.editor.active_pid()
        assert pid and group_alive(pid) and evaluate.busy
        time.sleep(0.3)
        assert poll(client, design['id'], ('queued',), kind='design-evaluation')['status'] == 'queued'
        assert poll(client, radius['id'], ('queued',))['status'] == 'queued' and compute.slots['search'].squeezed
        cancelled = json_body(post(client, f'{EDITOR_JOBS_PATH}/{held["id"]}/cancel'))['job']
        assert cancelled['status'] in ('cancelling', 'cancelled')
        stopped = poll_edit(client, held['id'], ('cancelled',))
        assert stopped['message'] == '计算已停止'
        wait_for(lambda: not group_alive(pid))
        assert poll(client, design['id'], kind='design-evaluation')['status'] == 'completed'
        assert poll(client, radius['id'])['status'] == 'failed'
    assert not (root / EDITOR_JOBS / editor_key(root, r['hold']) / 'cache.json').exists()


def test_with_memory_to_spare_a_radius_search_runs_while_an_edit_computes(editor_site):
    """The two lanes over HTTP: an edit holds the evaluation lane, and with memory to spare a radius search starts in
    the search lane and ends while the edit still runs."""
    from eeglayoutlab.jobs.queue import group_alive

    built, root, workspace = editor_site
    r = built['requests']
    with serving(root, workspace, memory=lambda: 64 << 30) as (app, client):
        compute = app.compute
        held = submit_edit(client, r['hold'])['job']
        wait_for(lambda: poll_edit(client, held['id'], ('running',))['progress'] == 0.25)
        pid = compute.editor.active_pid()
        radius = json_body(post(client, JOBS, REQUESTS['crash']))['job']
        assert poll(client, radius['id'])['status'] == 'failed'
        assert poll_edit(client, held['id'], ('running',))['status'] == 'running' and group_alive(pid)
        assert not compute.slots['search'].squeezed
        json_body(post(client, f'{EDITOR_JOBS_PATH}/{held["id"]}/cancel'))
        assert poll_edit(client, held['id'], ('cancelled',))['message'] == '计算已停止'
        wait_for(lambda: not group_alive(pid))


def test_a_parent_the_editor_refuses_is_a_400_with_nodes_message_and_nothing_is_queued(editor_site):
    """Each parent check in Node's order (no saved region boundaries, a noise model, a changed digest, a changed
    strict-area report, another geometry or surface admission) and the request format's refusals: a 400 with Node's
    message from the lookup and the submit alike (since plan 0005 slice 7, 8 to 63 slots for this 64-electrode parent are
    the context's slot-count refusal); nothing is queued or written."""
    from eeglayoutlab.jobs.editor import GEOMETRY_DIFFERS, NOT_A_PARENT, NOT_INDEPENDENT, PARENT_CHANGED, \
        REPORT_MISMATCH

    built, root, workspace = editor_site
    ids, digests, r = built['ids'], built['digests'], built['requests']
    done = r['done']
    cases = [
        *((prepare(ids[name]), NOT_A_PARENT) for name in (
            'missing', 'design', 'historical', 'offline', 'strict-no-layout', 'cache-unpatched', 'cache-zero-patches',
            'cache-no-layout')),
        (evaluate(ids['missing'], STALE), NOT_A_PARENT),
        (prepare(ids['cache-spatial']), NOT_INDEPENDENT), (evaluate(ids['cache-spatial'], STALE), NOT_INDEPENDENT),
        (evaluate(ids['cache'], STALE), PARENT_CHANGED), (evaluate(ids['strict'], digests['cache']), PARENT_CHANGED),
        (evaluate(ids['cache-geometry'], STALE), PARENT_CHANGED),
        (prepare(ids['cache-geometry']), GEOMETRY_DIFFERS), (prepare(ids['cache-admission']), GEOMETRY_DIFFERS),
        (evaluate(ids['cache-geometry'], digests['cache-geometry']), GEOMETRY_DIFFERS),
        ({'action': 'prepare'}, 'Invalid editor request'), ('null', 'Invalid editor request'),
        ([r['prepare']], 'Invalid editor request'),
        ({**r['prepare'], 'seed': 2026}, 'Invalid preparation fields'),
        ({**done, 'seed': 2027}, 'Invalid editor protocol'),
        ({**done, 'slots': done['slots'][:7]}, 'Invalid stable electrode slots'),
        # Plan 0005 slice 7: 8 to 63 slots are a request (a K-electrode parent's); this parent has 64 (Node: SLOTS).
        ({**done, 'slots': done['slots'][1:]}, 'The draft must retain 64 stable electrode slots'),
        (evaluate(ids['cache'], digests['cache'], tuple(range(63))), 'At least two active electrodes are required'),
    ]
    before = snapshot(root)
    with serving(root, workspace) as (app, client):
        for body, message in cases:
            for path in (EDITOR_LOOKUP, EDITOR_JOBS_PATH):
                assert error(post(client, path, body)) == (400, message, 'invalid_request'), (path, body)
        # The strict-area report rewritten in place (same size and times) after the library read it.
        assert json_body(post(client, EDITOR_LOOKUP, r['strict'])) == {'hit': False}
        report = root / REPORT
        times = report.stat()
        report.write_text(tampered_report(), encoding='utf-8')
        os.utime(report, ns=(times.st_atime_ns, times.st_mtime_ns))
        for path in (EDITOR_LOOKUP, EDITOR_JOBS_PATH):
            assert error(post(client, path, r['strict'])) == (400, REPORT_MISMATCH, 'invalid_request')
        assert queue_file(workspace)['tasks'] == []
    assert {path: state for path, state in snapshot(root).items() if path != str(report)} == {
        path: state for path, state in before.items() if path != str(report)}


def test_a_restart_fails_an_interrupted_edit_and_promotes_one_whose_result_was_stored(editor_site):
    """Closing the service stops a running edit; the next instance fails its receipt with the interrupted message.
    A receipt left running although its result was stored comes back completed and cached, with the finish time
    Node's reconciliation takes from ``cache.json`` (the editor's lookup, the coordinate evaluation's, gives none)
    and the parent's catalog; one whose result was never stored stays failed, and so does one whose record is a
    lookup hit but names another identity than its key's (Node's reconciliation retains it)."""
    from eeglayoutlab.jobs.queue import group_alive

    from .editor_support import evaluate_result

    built, root, workspace = editor_site
    r, ids, digests, stored = built['requests'], built['ids'], built['digests'], built['stored']
    with serving(root, workspace) as (app, client):
        held = submit_edit(client, r['hold'])['job']
        wait_for(lambda: poll_edit(client, held['id'], ('running',))['progress'] == 0.25)
        pid = app.compute.editor.active_pid()
        assert pid and group_alive(pid)
    wait_for(lambda: not group_alive(pid))
    state = queue_file(workspace)
    assert [(task['id'], task['status']) for task in state['tasks']] == [(held['id'], 'running')]
    context = editor_context(root, r['fail'])
    altered = stored_edit(root, r['fail'], evaluate_result(r['fail']), {**context['identity'], 'threads': 2})

    def running(id: str, request: dict, key: str, sequence: int) -> dict:
        return {'id': id, 'sequence': sequence, 'kind': 'electrode-editor', 'key': key, 'request': request,
                'status': 'running', 'created_at': '2026-11-24T08:00:00.000Z', 'progress': 0.75, 'cached': False,
                'catalog': {}, 'backend_id': f'{sequence}' * 8 + '-0000-4000-8000-000000000000'}

    promoted_task = running('22222222-2222-4222-8222-222222222222', r['stored-evaluate'], stored['stored-evaluate'], 2)
    lost = running('33333333-3333-4333-8333-333333333333', r['done'], editor_key(root, r['done']), 3)
    kept = running('44444444-4444-4444-8444-444444444444', r['fail'], altered, 4)
    state['tasks'] += [promoted_task, lost, kept]
    state['sequence'] = 4
    write_queue(workspace, state)
    with serving(root, workspace) as (app, client):
        for id in (held['id'], lost['id'], kept['id']):
            failed = poll_edit(client, id)
            assert (failed['status'], failed['message']) == ('failed', INTERRUPTED_MESSAGE)
        promoted = poll_edit(client, promoted_task['id'])
        assert (promoted['status'], promoted['cached'], promoted['progress'], promoted['finished_at']) == (
            'completed', True, 1, STORED_AT)
        assert promoted['result']['request'] == r['stored-evaluate']
        assert promoted['parent_digest'] == digests['cache-prior']
        assert promoted['catalog'] == {**parent_catalog(client, ids['cache-prior']), 'electrode_count': 63,
                                       'parent_id': ids['cache-prior'], 'protocol': 'electrode-editor/1'}
        # The altered record is still a lookup hit: only the reconciliation checks the identity it names.
        assert json_body(post(client, EDITOR_LOOKUP, r['fail']))['hit'] is True
        again = submit_edit(client, r['hold'])['job']
        assert again['id'] != held['id'] and again['status'] in ('queued', 'running')
    tasks = {task['id']: task for task in queue_file(workspace)['tasks']}
    assert 'backend_id' not in tasks[promoted_task['id']] and tasks[promoted_task['id']]['status'] == 'completed'


def test_a_stored_edit_whose_code_or_parent_changed_after_close_is_not_served(editor_site):
    """A receipt's view prepares its request again once the service no longer holds the job: after the parent of a
    stored evaluation changed, its view and its lookup answer Node's refusal (400 ``Parent changed``); after the
    editor's code changed, a stored preparation's view asks for a new submission and the lookup misses."""
    from eeglayoutlab.jobs.editor import PARENT_CHANGED
    from eeglayoutlab.jobs.queue import VIEW_KEY_CHANGED

    built, root, workspace = editor_site
    r, ids = built['requests'], built['ids']
    with serving(root, workspace) as (app, client):
        prepared = poll_edit(client, submit_edit(client, r['prepare'])['job']['id'])
        evaluation = submit_edit(client, r['stored-evaluate'])['job']
        assert (prepared['status'], evaluation['status']) == ('completed', 'completed')
    rewrite_parent(root, ids['cache-prior'])
    with serving(root, workspace) as (app, client):
        assert error(client.get(f'{EDITOR_JOBS_PATH}/{evaluation["id"]}')) == (400, PARENT_CHANGED, 'invalid_request')
        assert error(post(client, EDITOR_LOOKUP, r['stored-evaluate'])) == (400, PARENT_CHANGED, 'invalid_request')
        # Read again from its record: the lookup's view, so cached.
        view = json_body(client.get(f'{EDITOR_JOBS_PATH}/{prepared["id"]}'))['job']
        assert (view['status'], view['cached'], view['result']) == ('completed', True, prepared['result'])
    with open(root / EDITOR_MODULE_FILE, 'a', encoding='utf-8') as handle:
        handle.write('# changed after the run\n')
    with serving(root, workspace) as (app, client):
        view = json_body(client.get(f'{EDITOR_JOBS_PATH}/{prepared["id"]}'))['job']
        assert (view['status'], view['message'], view['result']) == ('failed', VIEW_KEY_CHANGED, None)
        assert json_body(post(client, EDITOR_LOOKUP, r['prepare'])) == {'hit': False}


def test_a_stored_edit_survives_its_parents_status_and_display_changes(editor_site):
    """Batch 3 (decision 3): the parent digest covers the parent's layout alone. A stored evaluation whose radius
    parent got another finish time and is no longer compatible (a radius worker module changed, which moves the
    radius code identity and not the editor's) is still served: its receipt's view and its lookup answer the stored
    result under the same key and parent digest. ``compatible`` is the library's for ``python3``, the interpreter the
    parents were keyed with (since batch 3 the fingerprint is in the key on macOS too, and the application here runs
    ``sys.executable``)."""
    import worker_files

    from .editor_support import parent_records

    built, root, workspace = editor_site
    r, ids = built['requests'], built['ids']
    # A module of the radius worker's closure and of neither the editor's nor the design worker's.
    module = 'eeglayoutlab.core.geometry.packing_pilot'
    radius_only = worker_files.closure_paths('run_local_radius_compute')[module]
    assert radius_only == 'src/eeglayoutlab/core/geometry/packing_pilot.py'
    assert module not in worker_files.closure_paths('electrode_editor', 'design_evaluation')
    with serving(root, workspace) as (app, client):
        evaluation = submit_edit(client, r['stored-evaluate'])['job']
    before = parent_records(str(root), {'parent': ids['cache-prior']}, 'python3')['parent']
    assert evaluation['status'] == 'completed' and before['compatible'] is True
    rewrite_parent(root, ids['cache-prior'], layout=False)
    with open(root / radius_only, 'a', encoding='utf-8') as handle:
        handle.write('# moves the radius code identity\n')
    after = parent_records(str(root), {'parent': ids['cache-prior']}, 'python3')['parent']
    assert after['compatible'] is False and after['finished_at'] != before['finished_at']
    with serving(root, workspace) as (app, client):
        view = json_body(client.get(f'{EDITOR_JOBS_PATH}/{evaluation["id"]}'))['job']
        assert (view['status'], view['cached'], view['key']) == ('completed', True, evaluation['key'])
        hit = json_body(post(client, EDITOR_LOOKUP, r['stored-evaluate']))
        assert hit['hit'] is True and hit['job']['key'] == evaluation['key']
        assert hit['job']['parent_digest'] == built['digests']['cache-prior']


def test_stop_soon_and_cache_only_reach_the_editor(editor_site):
    """``ComputeHost.stop_soon`` stops a running edit's worker while the service answers, and nothing is stored for
    it; under ``--cache-only`` a stored edit is served and new edits are refused."""
    from eeglayoutlab.jobs.queue import group_alive

    built, root, workspace = editor_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        held = submit_edit(client, r['hold'])['job']
        wait_for(lambda: poll_edit(client, held['id'], ('running',))['progress'] == 0.25)
        pid = app.compute.editor.active_pid()
        assert pid and group_alive(pid)
        app.compute.stop_soon()
        wait_for(lambda: not group_alive(pid))
        assert app.compute.editor.disposed
        assert json_body(client.get('/api/community/status'))['available'] is False
    assert not (root / EDITOR_JOBS / editor_key(root, r['hold']) / 'cache.json').exists()
    with serving(root, workspace, cache_only=True) as (app, client):
        health = json_body(client.get(f'{EDITOR}/health'))
        assert (health['maintenance'], health['drained']) == (True, True)
        assert submit_edit(client, r['stored-prepare'])['hit'] is True
        assert error(post(client, EDITOR_JOBS_PATH, r['prepare'])) == (503, MAINTENANCE, 'service_unavailable')


def test_editor_writes_need_the_csrf_token_and_fit_the_kind_limit(editor_site):
    """The editor's writes carry the CSRF token; its body may take 32,768 bytes, not one more, and may arrive one
    byte per chunk; Node's 404s under ``/api/electrode-editor``."""
    built, root, workspace = editor_site
    r = built['requests']
    with serving(root, workspace, csrf=False) as (app, client):
        for path in (EDITOR_LOOKUP, EDITOR_JOBS_PATH, f'{EDITOR_JOBS_PATH}/{UNKNOWN_ID}/cancel'):
            assert error(post(client, path, r['prepare'])) == (403, CSRF_REFUSAL, 'request_forbidden')
    assert queue_file(workspace)['tasks'] == []
    with serving(root, workspace) as (app, client):
        assert json_body(post(client, EDITOR_LOOKUP, padded(r['prepare'], 32768))) == {'hit': False}
        assert error(post(client, EDITOR_LOOKUP, padded(r['prepare'], 32769))) == (413, '配置过大', 'request_too_large')
        assert error(post(client, EDITOR_JOBS_PATH, '{}', **{'content-type': 'text/plain'})) == (
            415, 'JSON required', 'unsupported_media_type')
        assert error(post(client, EDITOR_JOBS_PATH, '{"action":')) == (400, '请求内容不是有效的JSON', 'invalid_request')
        token = json_body(client.get(f'{EDITOR}/health'))['token']
        data = jsjson.stringify(r['pair']).encode('utf-8')
        status, headers, text = chunked(app, client, 'POST', EDITOR_JOBS_PATH, data,
                                        {'content-type': 'application/json', 'x-eeg-compute-token': token})
        assert status == 202, text
        id = jsjson.parse(text)['job']['id']
        assert poll_edit(client, id)['result']['request'] == r['pair']
        assert error(client.get(f'{EDITOR_JOBS_PATH}/{UNKNOWN_ID}')) == (404, NOT_FOUND, 'not_found')
        assert error(client.get(f'/api/design-evaluation/jobs/{id}')) == (404, NOT_FOUND, 'not_found')
        for path in (f'{EDITOR_JOBS_PATH}/not-a-receipt', f'{EDITOR}/other', f'{EDITOR}/jobs/{id}/'):
            assert error(client.get(path)) == (404, 'Unknown editor endpoint', 'not_found')
        assert error(client.get(EDITOR_JOBS_PATH))[1] == 'Unknown queue endpoint'
        assert error(client.post(f'{EDITOR_JOBS_PATH}/{id}'))[1] == 'Unknown queue endpoint'
        assert error(client.get(f'{EDITOR_JOBS_PATH}/{id}/cancel'))[1] == 'Unknown queue endpoint'


def test_the_editor_reads_its_parents_through_the_library_routes_library(editor_site):
    """``create_app`` gives the editor the library routes' library, as Node's editor and library routes share
    ``queue.library``: once the parents route has read the strict-area report, the report rewritten in place (same
    size and times) is Node's report mismatch, not the refusal of a library that reads the new bytes first."""
    from eeglayoutlab.jobs.editor import REPORT_MISMATCH

    built, root, workspace = editor_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        listed = {row['id'] for row in json_body(client.get(f'{EDITOR}/parents'))['records']}
        assert built['ids']['strict'] in listed
        report = root / REPORT
        times = report.stat()
        report.write_text(tampered_report(), encoding='utf-8')
        os.utime(report, ns=(times.st_atime_ns, times.st_mtime_ns))
        for path in (EDITOR_LOOKUP, EDITOR_JOBS_PATH):
            assert error(post(client, path, r['strict'])) == (400, REPORT_MISMATCH, 'invalid_request')
        assert poll_edit(client, submit_edit(client, r['prepare'])['job']['id'])['status'] == 'completed'
        assert app.compute.editor.library is app.compute.runtime.__self__.library()


def parent_change_steps(built: dict) -> list[dict]:
    """While an edit runs, the ``reparent`` evaluation of ``cache-prior`` and another evaluation of that parent wait;
    the first rewrites the parent, so the second is refused when it is dispatched. Receipts: {0} hold (cancelled),
    {1} reparent, {2} the waiting evaluation."""
    r, ids, digests = built['requests'], built['ids'], built['digests']
    return [
        {'method': 'POST', 'path': EDITOR_JOBS_PATH, 'body': r['hold']},
        {'method': 'GET', 'path': f'{EDITOR_JOBS_PATH}/{{0}}', 'until': ('running',), 'progress': True},
        {'method': 'POST', 'path': EDITOR_JOBS_PATH, 'body': r['reparent']},
        {'method': 'POST', 'path': EDITOR_JOBS_PATH,
         'body': evaluate(ids['cache-prior'], digests['cache-prior'], (12,))},
        {'method': 'POST', 'path': f'{EDITOR_JOBS_PATH}/{{0}}/cancel'},
        {'method': 'GET', 'path': f'{EDITOR_JOBS_PATH}/{{1}}', 'until': TERMINAL},
        {'method': 'GET', 'path': f'{EDITOR_JOBS_PATH}/{{2}}', 'until': TERMINAL},
        {'method': 'GET', 'path': '/api/community/status'},
    ]


@needs_node
def test_an_edit_whose_parent_changed_while_it_waited_fails_at_dispatch_with_nodes_message(tmp_path, caplog):
    """A queued edit is prepared again when it is dispatched. Once its parent changed, the receipt keeps the
    refusal's message, as Node's tick stores ``publicMessage`` of a plain ``Error``, and nothing is logged as an
    internal error; ``parent_change_steps`` on Node's composed service give the same answers."""
    from eeglayoutlab.jobs.editor import PARENT_CHANGED

    directory = tmp_path / 'editor'
    built = editor_compute_root(directory)
    root = Path(built['root'])
    steps = parent_change_steps(built)
    scratch = tmp_path / 'node'
    scratch.mkdir()
    theirs = run_node(root, scratch, steps)
    directory.rename(tmp_path / 'editor.node')
    assert editor_compute_root(directory)['digests'] == built['digests']
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    with caplog.at_level(logging.ERROR, logger='eeglayoutlab'):
        ours = run_python(root, workspace, steps)
    actual = masked(ours['answers'], ours['token'])
    # On a replay the keys in the answers are those of the session that recorded the host: compared without them.
    assert keyless(actual) == keyless(masked(theirs['answers'], theirs['token']))
    views = [jsjson.parse(answer['body'])['job'] for answer in actual[-3:-1]]
    assert [(job['status'], job['message']) for job in views] == [('failed', PARENT_CHANGED)] * 2
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == []


# --- Signal reception -------------------------------------------------------------------------------------------------

RECEPTION = '/api/source-reception'
RECEPTION_JOBS = f'{RECEPTION}/jobs'
RECEPTION_LOOKUP = f'{RECEPTION}/lookup'
RECORDS = '/api/community/records'
COMPLETED = '源—接收对照已计算并保存'
HIT = '已读取同一源、布局和干扰条件的已有结果'
WORKER_FAILED = '源实验未完成；错误记录已保存，没有替换为旧分数'
CHANGED_DURING_RUN = '结果校验失败：计算期间模型、源代码或原始布局已变化'
SAVED_MISSING = '计算记录无法读取，请重新提交'


@pytest.fixture
def reception_site(tmp_path):
    """A reception root (``reception_compute_root``: parents of every kind, the stand-in workers of both reception
    versions and of the coordinate evaluation, the plan and a stored v1 result), its real path and a workspace."""
    built = reception_compute_root(tmp_path / 'reception')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    return built, Path(built['root']), workspace


def submit_reception(client: Any, body: Any) -> dict:
    answer = post(client, RECEPTION_JOBS, body)
    assert answer.status_code == 202, answer.text
    return json_body(answer)


def poll_reception(client: Any, id: str, statuses: tuple[str, ...] = TERMINAL) -> dict:
    return poll(client, id, statuses, kind='source-reception')


def record_ids(client: Any) -> list[str]:
    return [record['id'] for record in json_body(client.get(RECORDS))['records']]


def test_a_reception_runs_to_its_result_and_is_a_record_of_the_workspace(reception_site):
    """check-source-reception-live.mjs's flow on the stand-in workers: a v1 and a v2 request run to their results,
    stored under their kind's record tree; asked again each is the stored receipt. ``/api/community/records`` lists
    them newest first with their catalog (the parent's label, counts and masks, the protocol and the conditions'
    scores: under 1 KiB, no waveforms), and ``/api/community/records/<id>/result`` is each receipt's saved result."""
    from eeglayoutlab.jobs.queue import RECORDS_SCHEMA

    built, root, workspace = reception_site
    r, ids = built['requests'], built['ids']
    with serving(root, workspace) as (app, client):
        assert json_body(client.get(RECORDS)) == {'schema': RECORDS_SCHEMA, 'scope': 'workspace',
                                                  'receipt_limit': 1000, 'records': []}
        job = submit_reception(client, r['v1'])['job']
        assert (job['kind'], job['status'], job['message']) == ('source-reception', 'queued', '已加入计算队列')
        done = poll_reception(client, job['id'])
        assert (done['status'], done['message'], done['cached'], done['progress']) == ('completed', COMPLETED,
                                                                                        False, 1)
        assert done['result']['schema_version'] == 'source-reception/1' and done['result']['request'] == r['v1']
        assert done['key'] == reception_key(root, r['v1'])
        assert (root / SOURCE_JOBS / done['key'] / 'cache.json').is_file()
        v2 = poll_reception(client, submit_reception(client, r['single'])['job']['id'])
        assert (v2['status'], v2['result']['schema_version']) == ('completed', 'source-reception/2')
        assert (root / SOURCE_V2_JOBS / v2['key'] / 'cache.json').is_file()
        again = submit_reception(client, r['v1'])
        assert again['hit'] is True and again['job']['id'] == job['id']
        assert (again['job']['message'], again['job']['result']) == (HIT, done['result'])
        listed = json_body(client.get(RECORDS))
        assert [record['id'] for record in listed['records']] == [v2['id'], job['id']]
        text = jsjson.stringify(listed)
        assert 'waveforms' not in text and 'result' not in listed['records'][0]
        catalog = listed['records'][1]['catalog']
        assert len(jsjson.stringify(catalog)) < 1024
        assert {name: catalog[name] for name in ('parent_label', 'region_count', 'mask_codes', 'location_mode',
                                                 'electrode_count', 'parent_id', 'protocol')} == {
            **parent_catalog(client, ids['cache']), 'parent_id': ids['cache'], 'protocol': 'source-reception/1'}
        assert [row['condition'] for row in catalog['conditions']] == ['clean', 'ecg', 'eog', 'mixed']
        assert listed['records'][0]['catalog']['protocol'] == 'source-reception/2'
        for receipt in (done, v2):
            saved = client.get(f'{RECORDS}/{receipt["id"]}/result')
            assert saved.status_code == 200 and json_body(saved) == {'result': receipt['result']}


def test_a_reception_lookup_miss_writes_nothing_and_a_stored_result_is_one_cached_receipt(reception_site):
    """check-local-data-library.mjs:121 for signal reception: lookups of every version and mode miss without a
    record, a lock or a receipt; the stored result neither host computed is one cached receipt with the stored
    finish time, which later lookups and submits reuse. Nothing is written under the record trees."""
    built, root, workspace = reception_site
    r, stored = built['requests'], built['stored']
    before = reception_tree(root)
    with serving(root, workspace) as (app, client):
        for name in ('v1', 'single', 'multi', 'cross', 'hold'):
            assert json_body(post(client, RECEPTION_LOOKUP, r[name])) == {'hit': False}
        assert queue_file(workspace)['tasks'] == [] and record_ids(client) == []
        assert reception_tree(root) == before and not (record_directory(root) / LOCK).exists()
        first = json_body(post(client, RECEPTION_LOOKUP, r['stored']))
        job = first['job']
        assert first['hit'] is True
        assert (job['status'], job['cached'], job['message'], job['finished_at'], job['key']) == (
            'completed', True, HIT, STORED_AT, stored)
        again = submit_reception(client, r['stored'])
        assert again['hit'] is True and again['job']['id'] == job['id']
        assert json_body(post(client, RECEPTION_LOOKUP, r['stored']))['job']['id'] == job['id']
        assert [(task['id'], task['status'], task['cached']) for task in queue_file(workspace)['tasks']] == [
            (job['id'], 'completed', True)]
        view = json_body(client.get(f'{RECEPTION_JOBS}/{job["id"]}'))['job']
        assert (view['status'], view['result']) == ('completed', job['result'])
        assert record_ids(client) == [job['id']]
        assert json_body(client.get(f'{RECORDS}/{job["id"]}/result')) == {'result': job['result']}
    assert reception_tree(root) == before and not (record_directory(root) / LOCK).exists()


def test_a_cancel_of_a_finished_receipt_is_its_view_written_off_the_event_loop(reception_site, monkeypatch):
    """A cancel of a receipt that is no longer pending answers its view (Node's ``cancel``), which for a completed
    signal receipt holds the whole result: that answer is written in a worker thread, as views and submit answers
    are, so health and polling keep answering meanwhile."""
    import asyncio

    from eeglayoutlab.server.routes import compute

    built, root, workspace = reception_site
    write_answer, on_loop = compute.json_response, []

    def spy(status: int, value: Any) -> Any:
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:  # a worker thread runs no event loop
            on_loop.append(False)
        return write_answer(status, value)

    with serving(root, workspace) as (app, client):
        job = submit_reception(client, built['requests']['stored'])['job']
        view = json_body(client.get(f'{RECEPTION_JOBS}/{job["id"]}'))
        monkeypatch.setattr(compute, 'json_response', spy)
        answer = post(client, f'{RECEPTION_JOBS}/{job["id"]}/cancel')
        assert answer.status_code == 202 and on_loop == [False]
        assert json_body(answer) == view and view['job']['status'] == 'completed' and view['job']['result']


def test_reception_shares_the_queue_and_the_slot_with_the_coordinate_evaluation(reception_site):
    """A running reception is the health's active job and holds a coordinate evaluation and another reception
    queued; an identical request joins it. Cancelled while queued, a receipt never runs; the running worker stops,
    and then the evaluation runs. A worker failure and a result for another request fail with Node's messages, and
    no failed or stopped run is stored."""
    built, root, workspace = reception_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        held = submit_reception(client, r['hold'])['job']
        wait_for(lambda: poll_reception(client, held['id'], ('running',))['progress'] == 0.25)
        active = json_body(client.get(f'{RECEPTION}/health'))['active_job']
        assert (active['id'], active['status'], 'result' in active) == (held['id'], 'running', False)
        assert submit_reception(client, r['hold'])['job']['id'] == held['id']
        design = json_body(post(client, '/api/design-evaluation/jobs', DESIGN_REQUESTS['done']))['job']
        queued = submit_reception(client, r['fail'])['job']
        assert (design['status'], queued['status'], queued['queue_position']) == ('queued', 'queued', 2)
        status = json_body(client.get('/api/community/status'))
        assert (status['running_tasks'], status['queued_tasks']) == (1, 2)
        time.sleep(0.3)  # the dispatcher has every chance to start the evaluation, and must not
        assert poll(client, design['id'], ('queued',), kind='design-evaluation')['status'] == 'queued'
        cancelled = json_body(post(client, f'{RECEPTION_JOBS}/{queued["id"]}/cancel'))['job']
        assert cancelled['status'] == 'cancelled'
        stopping = json_body(post(client, f'{RECEPTION_JOBS}/{held["id"]}/cancel'))['job']
        assert (stopping['status'], stopping['message']) == ('cancelling', '正在停止源实验')
        stopped = poll_reception(client, held['id'])
        assert (stopped['status'], stopped['message'], stopped['result']) == (
            'cancelled', '计算已停止；没有缓存未完成结果', None)
        assert poll(client, design['id'], kind='design-evaluation')['status'] == 'completed'
        failed = poll_reception(client, submit_reception(client, r['fail'])['job']['id'])
        assert (failed['status'], failed['message'], failed['result']) == ('failed', WORKER_FAILED, None)
        stale = poll_reception(client, submit_reception(client, r['stale'])['job']['id'])
        assert (stale['status'], stale['message']) == ('failed', '结果校验失败：源实验结果身份不一致')
        assert json_body(client.get(f'{RECEPTION}/health'))['active_job'] is None
        assert record_ids(client) == []
    for key in (held['key'], queued['key'], stale['key']):
        assert not (root / SOURCE_JOBS / key / 'cache.json').exists()


def test_a_reception_whose_identity_changed_is_not_served_but_its_original_download_is(reception_site):
    """A code change while the worker runs fails the run with Node's message and stores nothing. After the service
    no longer holds the job, a receipt's view prepares its request again: the computed and the cached receipt then
    ask for a new submission and their lookups miss, while their original downloads are still the saved results
    (check-community-queue.mjs:212 over HTTP)."""
    from eeglayoutlab.jobs.queue import VIEW_KEY_CHANGED

    built, root, workspace = reception_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        computed = poll_reception(client, submit_reception(client, r['v1'])['job']['id'])
        cached = submit_reception(client, r['stored'])['job']
        changed = poll_reception(client, submit_reception(client, r['change'])['job']['id'])
        assert (changed['status'], changed['message'], changed['result']) == ('failed', CHANGED_DURING_RUN, None)
        assert (root / reception_changed()).read_text(encoding='utf-8').endswith('# changed during the run\n')
        assert not (root / SOURCE_JOBS / changed['key'] / 'cache.json').exists()
        # The service still holds the computed job: its view is the result it holds.
        assert json_body(client.get(f'{RECEPTION_JOBS}/{computed["id"]}'))['job']['result'] == computed['result']
    with serving(root, workspace) as (app, client):
        for receipt in (computed, cached):
            view = json_body(client.get(f'{RECEPTION_JOBS}/{receipt["id"]}'))['job']
            assert (view['status'], view['message'], view['result']) == ('failed', VIEW_KEY_CHANGED, None)
            assert json_body(client.get(f'{RECORDS}/{receipt["id"]}/result')) == {'result': receipt['result']}
        for name in ('v1', 'stored'):
            assert json_body(post(client, RECEPTION_LOOKUP, r[name])) == {'hit': False}
        assert record_ids(client) == [cached['id'], computed['id']]


def test_a_saved_result_that_is_gone_or_fails_its_checks_answers_nodes_status_and_message(reception_site, caplog):
    """``/api/community/records/<id>/result`` reads the record as Node's ``savedResult`` does: text that is not JSON,
    a checksum or key that does not match, a v2 identity without its layout, an invalid saved layout, a record over
    32 MiB and a missing record are each Node's 400 and message; an unreadable record (not for the superuser) is
    its 500. An unknown receipt, one of another kind and one without a saved result are Node's 404s; other paths
    under ``/api/community/`` are ``Unknown community endpoint``."""
    import re as regex

    from eeglayoutlab.jobs.reception import CACHE_LIMIT, _hash
    from eeglayoutlab.server.app import INTERNAL_MESSAGE

    built, root, workspace = reception_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        computed = poll_reception(client, submit_reception(client, r['single'])['job']['id'])
        failed = poll_reception(client, submit_reception(client, r['fail'])['job']['id'])
        design = poll(client, json_body(post(client, '/api/design-evaluation/jobs', DESIGN_REQUESTS['done']))['job']
                      ['id'], kind='design-evaluation')
        url = f'{RECORDS}/{computed["id"]}/result'
        path = root / SOURCE_V2_JOBS / computed['key'] / 'cache.json'
        text = path.read_text(encoding='utf-8')
        cache = jsjson.parse(text)
        assert json_body(client.get(url)) == {'result': computed['result']}
        no_layout = {**cache, 'identity': {name: value for name, value in cache['identity'].items()
                                           if name != 'layout'}}
        regions = copy.deepcopy(cache)
        regions['result']['layout']['regionIndices'] = [i % 5 for i in range(64)]
        regions['result_sha256'] = _hash(regions['result'])
        cases = [
            ('not json', NOT_JSON_MESSAGE),
            (regex.sub(r'"result_sha256":"[a-f0-9]{64}"', '"result_sha256":"' + '0' * 64 + '"', text), TAMPERED),
            (text.replace(computed['key'], 'f' * 64, 1), TAMPERED),
            (jsjson.stringify(no_layout), TAMPERED),
            (jsjson.stringify(regions), '保存的信号布局坐标或区域标签无效'),
        ]
        for body, message in cases:
            path.write_text(body, encoding='utf-8')
            assert error(client.get(url)) == (400, message, 'invalid_request'), message
        path.write_text('x', encoding='utf-8')
        os.truncate(path, CACHE_LIMIT + 1)
        assert error(client.get(url)) == (400, '结果记录过大', 'invalid_request')
        path.write_text(text, encoding='utf-8')
        if os.geteuid() != 0:  # the superuser reads a file of mode 000
            path.chmod(0o000)
            try:
                with caplog.at_level(logging.ERROR, logger='eeglayoutlab'):
                    assert error(client.get(url)) == (500, INTERNAL_MESSAGE, 'internal_error')
            finally:
                path.chmod(0o600)
        assert json_body(client.get(url)) == {'result': computed['result']}
        path.unlink()
        assert error(client.get(url)) == (400, SAVED_MISSING, 'invalid_request')
        # The receipt's view still holds the result of the job the service ran.
        assert json_body(client.get(f'{RECEPTION_JOBS}/{computed["id"]}'))['job']['result'] == computed['result']
        assert error(client.get(f'{RECORDS}/{failed["id"]}/result')) == (404, SAVED_MISSING, 'not_found')
        for id in (UNKNOWN_ID, design['id']):
            assert error(client.get(f'{RECORDS}/{id}/result')) == (404, NOT_FOUND, 'not_found')
        for target in (f'{RECORDS}/not-a-receipt/result', f'{RECORDS}/{computed["id"]}', f'{RECORDS}/',
                       f'{RECORDS}/{computed["id"]}/result/'):
            assert error(client.get(target)) == (404, 'Unknown community endpoint', 'not_found'), target
        assert error(post(client, RECORDS, {})) == (404, 'Unknown community endpoint', 'not_found')
        for target in (RECORDS, url):
            assert client.get(target, headers={'origin': 'http://evil.example'}).status_code == 403


NOT_JSON_MESSAGE = '请求内容不是有效的JSON'
TAMPERED = '结果记录校验失败'


def test_a_restart_fails_an_interrupted_reception_and_promotes_one_whose_result_was_stored(reception_site):
    """Closing the service stops a running reception; the next instance fails its receipt with the interrupted
    message. A receipt left running although its result was stored comes back completed and cached, with the
    finish time Node's reconciliation takes from ``cache.json`` and the parent's catalog; one whose result was never
    stored stays failed, and so does one whose v2 record is a lookup hit but names another identity than its key's.
    Node's ``inspectReceipt`` refuses that one at its ``cache.identity`` comparison, before ``savedResult`` (which
    would refuse it too: that identity does not give the key again), as ``stored_finish`` does; test_source's
    ``stored_finish`` test pins the identity comparison alone."""
    from eeglayoutlab.jobs.queue import group_alive
    from eeglayoutlab.schemas.source_reception import normalize_reception_request

    built, root, workspace = reception_site
    r, ids, stored = built['requests'], built['ids'], built['stored']
    with serving(root, workspace) as (app, client):
        held = submit_reception(client, r['hold'])['job']
        wait_for(lambda: poll_reception(client, held['id'], ('running',))['progress'] == 0.25)
        pid = app.compute.reception.active_pid()
        assert pid and group_alive(pid)
    wait_for(lambda: not group_alive(pid))
    state = queue_file(workspace)
    assert [(task['id'], task['status']) for task in state['tasks']] == [(held['id'], 'running')]
    context = reception_context(root, r['single'])
    altered = stored_reception(root, r['single'], {**context['identity'], 'version': 'another model'})
    assert altered == context['key']

    def running(id: str, request: dict, key: str, sequence: int) -> dict:
        return {'id': id, 'sequence': sequence, 'kind': 'source-reception', 'key': key, 'request': request,
                'status': 'running', 'created_at': '2026-11-24T08:00:00.000Z', 'progress': 0.25, 'cached': False,
                'catalog': {}, 'backend_id': f'{sequence}' * 8 + '-0000-4000-8000-000000000000'}

    promoted_task = running('22222222-2222-4222-8222-222222222222', r['stored'], stored, 2)
    lost = running('33333333-3333-4333-8333-333333333333', r['v1'], reception_key(root, r['v1']), 3)
    # The queue's own form of the request, so the receipt passes the request and key checks and reaches the record's.
    kept = running('44444444-4444-4444-8444-444444444444', normalize_reception_request(r['single']), altered, 4)
    state['tasks'] += [promoted_task, lost, kept]
    state['sequence'] = 4
    write_queue(workspace, state)
    with serving(root, workspace) as (app, client):
        for id in (held['id'], lost['id'], kept['id']):
            failed = poll_reception(client, id)
            assert (failed['status'], failed['message']) == ('failed', INTERRUPTED_MESSAGE)
        promoted = poll_reception(client, promoted_task['id'])
        assert (promoted['status'], promoted['cached'], promoted['progress'], promoted['finished_at']) == (
            'completed', True, 1, STORED_AT)
        assert promoted['result']['request'] == r['stored']
        catalog = promoted['catalog']
        assert {name: catalog[name] for name in ('parent_label', 'region_count', 'mask_codes', 'location_mode',
                                                 'electrode_count', 'parent_id', 'protocol')} == {
            **parent_catalog(client, ids['strict']), 'parent_id': ids['strict'], 'protocol': 'source-reception/1'}
        assert len(catalog['conditions']) == 4
        assert record_ids(client) == [promoted_task['id']]
        assert json_body(client.get(f'{RECORDS}/{promoted_task["id"]}/result')) == {'result': promoted['result']}
        # The altered record is still a lookup hit: only the reconciliation checks the identity it names.
        assert json_body(post(client, RECEPTION_LOOKUP, r['single']))['hit'] is True
        again = submit_reception(client, r['hold'])['job']
        assert again['id'] != held['id'] and again['status'] in ('queued', 'running')
    tasks = {task['id']: task for task in queue_file(workspace)['tasks']}
    assert 'backend_id' not in tasks[promoted_task['id']] and tasks[promoted_task['id']]['status'] == 'completed'


def test_the_signal_catalog_is_the_v2_workers_and_a_failure_is_nodes_500(reception_site, caplog):
    """``GET /api/source-reception/catalog`` prints the v2 worker's ``--catalog`` as it is checked; a worker that
    fails or prints another schema is Node's 500 ``计算记录无法读取`` (computeMiddleware's catch), logged, and the next
    request runs it again. Before the services start, the catalog and the records routes are Node's 404s."""
    from .reception_support import CATALOG

    built, root, workspace = reception_site
    with serving(root, workspace, lifespan=False) as (app, client):
        assert error(client.get(f'{RECEPTION}/catalog')) == (404, '未知源实验接口', 'not_found')
        for target in (RECORDS, f'{RECORDS}/{UNKNOWN_ID}/result'):
            assert error(client.get(target)) == (404, 'Unknown community endpoint', 'not_found')
        assert error(post(client, RECEPTION_JOBS, built['requests']['v1'])) == (
            404, 'Unknown queue endpoint', 'not_found')
    with serving(root, workspace) as (app, client):
        answer = client.get(f'{RECEPTION}/catalog')
        assert answer.status_code == 200 and answer.text == jsjson.stringify(CATALOG)
        catalog = root / 'stub/catalog.txt'
        failures = ('exit:3', jsjson.stringify({**CATALOG, 'schema_version': 'source-catalog/0'}),
                    jsjson.stringify({**CATALOG, 'sources': CATALOG['sources'][1:]}), 'null', '', '{')
        with caplog.at_level(logging.ERROR, logger='eeglayoutlab'):
            for text in failures:
                catalog.write_text(text, encoding='utf-8')
                assert error(client.get(f'{RECEPTION}/catalog')) == (500, '计算记录无法读取', 'internal_error'), text
        assert sum('the signal catalog failed' in record.getMessage() for record in caplog.records) == len(failures)
        catalog.write_text(jsjson.stringify(CATALOG), encoding='utf-8')
        assert json_body(client.get(f'{RECEPTION}/catalog')) == CATALOG
        assert error(post(client, f'{RECEPTION}/catalog', {})) == (404, '未知源实验接口', 'not_found')
    assert queue_file(workspace)['tasks'] == []


def test_stop_soon_and_cache_only_reach_signal_reception(reception_site):
    """``ComputeHost.stop_soon`` stops a running reception's worker while the service answers, and nothing is stored
    for it; under ``--cache-only`` the stored result is served and new receptions are refused."""
    from eeglayoutlab.jobs.queue import group_alive

    built, root, workspace = reception_site
    r = built['requests']
    with serving(root, workspace) as (app, client):
        held = submit_reception(client, r['hold'])['job']
        wait_for(lambda: poll_reception(client, held['id'], ('running',))['progress'] == 0.25)
        pid = app.compute.reception.active_pid()
        assert pid and group_alive(pid)
        app.compute.stop_soon()
        wait_for(lambda: not group_alive(pid))
        assert app.compute.reception.disposed
        assert json_body(client.get('/api/community/status'))['available'] is False
    assert not (root / SOURCE_JOBS / held['key'] / 'cache.json').exists()
    with serving(root, workspace, cache_only=True) as (app, client):
        health = json_body(client.get(f'{RECEPTION}/health'))
        assert (health['maintenance'], health['drained']) == (True, True)
        assert submit_reception(client, r['stored'])['hit'] is True
        assert error(post(client, RECEPTION_JOBS, r['v1'])) == (503, MAINTENANCE, 'service_unavailable')
        assert json_body(post(client, RECEPTION_LOOKUP, r['v1'])) == {'hit': False}


def test_reception_writes_need_the_csrf_token_and_fit_the_kind_limit(reception_site):
    """Reception's writes carry the CSRF token; its body may take 4,096 bytes, not one more, and may arrive one byte
    per chunk; v1 requests (without ``mode``) and v2's are accepted, a field of neither is Node's refusal; Node's 404s
    under ``/api/source-reception``."""
    built, root, workspace = reception_site
    r = built['requests']
    with serving(root, workspace, csrf=False) as (app, client):
        for path in (RECEPTION_LOOKUP, RECEPTION_JOBS, f'{RECEPTION_JOBS}/{UNKNOWN_ID}/cancel'):
            assert error(post(client, path, r['v1'])) == (403, CSRF_REFUSAL, 'request_forbidden')
        assert error(post(client, RECEPTION_JOBS, r['v1'], **{'x-eeg-compute-token': 'f' * 64}))[0] == 403
    assert queue_file(workspace)['tasks'] == []
    with serving(root, workspace) as (app, client):
        assert json_body(post(client, RECEPTION_LOOKUP, padded(r['v1'], 4096))) == {'hit': False}
        assert error(post(client, RECEPTION_LOOKUP, padded(r['v1'], 4097))) == (413, '配置过大', 'request_too_large')
        assert error(post(client, RECEPTION_JOBS, '{}', **{'content-type': 'text/plain'})) == (
            415, 'JSON required', 'unsupported_media_type')
        assert error(post(client, RECEPTION_JOBS, '{"record_id":')) == (400, NOT_JSON_MESSAGE, 'invalid_request')
        for body in ({**r['v1'], 'ar': 90}, {**r['single'], 'mode': 'other'}, [], None):
            assert error(post(client, RECEPTION_JOBS, body))[0::2] == (400, 'invalid_request'), body
        token = json_body(client.get(f'{RECEPTION}/health'))['token']
        data = jsjson.stringify(r['multi']).encode('utf-8')
        status, headers, text = chunked(app, client, 'POST', RECEPTION_JOBS, data,
                                        {'content-type': 'application/json', 'x-eeg-compute-token': token})
        assert status == 202, text
        id = jsjson.parse(text)['job']['id']
        assert poll_reception(client, id)['result']['source']['mode'] == 'multi_source'
        assert error(client.get(f'{RECEPTION_JOBS}/{UNKNOWN_ID}')) == (404, NOT_FOUND, 'not_found')
        assert error(client.get(f'/api/design-evaluation/jobs/{id}')) == (404, NOT_FOUND, 'not_found')
        for path in (f'{RECEPTION_JOBS}/not-a-receipt', f'{RECEPTION}/other', f'{RECEPTION}/jobs/{id}/',
                     f'{RECEPTION}s'):
            assert error(client.get(path)) == (404, '未知源实验接口', 'not_found'), path
        assert error(client.get(RECEPTION_JOBS))[1] == 'Unknown queue endpoint'
        assert error(client.post(f'{RECEPTION_JOBS}/{id}'))[1] == 'Unknown queue endpoint'
        assert error(client.get(f'{RECEPTION_JOBS}/{id}/cancel'))[1] == 'Unknown queue endpoint'


def test_a_k_point_evaluation_runs_and_its_record_and_names_are_in_the_library(design_site):
    """Plan 0005 slice 3: a 16-point design with 16 names runs on the stand-in worker to its stored record; the
    annotation keeps one name per point, the library lists it with its electrode count (slice 4) and shows the
    record, and the source-reception layouts list it with that count (slice 8).
    A 16-point standard/1 robustness request is refused before anything is queued (slice 6: K points use
    standard/2); its grid displacement (slice 5) runs to four trials of 16 points and, like every displacement, is no
    library row."""
    root, workspace = design_site
    design = DESIGN_REQUESTS['done']['design']
    k_design = {**design, 'xyz_mm': design['xyz_mm'][:16], 'region_indices': [0] * 2 + [1] * 14}
    request = {**DESIGN_REQUESTS['done'], 'design': k_design}
    k_names = names('K')[:16]
    key = design_key(root, request)
    with serving(root, workspace) as (app, client):
        refused = post(client, DESIGN_JOBS_PATH, {**request, 'robustness': 'standard/1'})
        assert refused.status_code == 400 and json_body(refused)['error'] == '少于64点的布局使用稳健性协议standard/2'
        assert queue_file(workspace)['tasks'] == []

        body = {'schema': 'design-submission/1', 'request': request, 'electrode_names': k_names}
        job = submit_design(client, body)['job']
        assert (job['status'], job['key']) == ('queued', key)
        assert job['request']['design']['xyz_mm'] == k_design['xyz_mm']
        id, own = job['id'], job['annotation_id']
        assert job['electrode_annotation']['electrode_names'] == k_names
        done = poll(client, id, kind='design-evaluation')
        assert (done['status'], done['message']) == ('completed', '设计评价已完成并保存')
        stored = annotation_tree(workspace / WORKSPACE_ANNOTATIONS)
        assert jsjson.parse(stored[f'{own}.json'][0])['electrode_names'] == k_names

        listing = json_body(client.get('/api/local-compute/library'))
        # Its row says its 16 electrodes before the layout key (slice 4: the summary has no request or layout to
        # count); no other row, a 64-point evaluation's included, carries the field.
        row = next(row for row in listing['records'] if row['id'] == key)
        assert row['electrode_count'] == 16 and list(row)[-2:] == ['electrode_count', 'layout_key']
        assert all('electrode_count' not in other for other in listing['records'] if other['id'] != key)
        assert any(other['dataset_id'] == 'design_evaluation' for other in listing['records'] if other['id'] != key)
        answer = client.get(f'/api/local-compute/library/{key}?annotation_id={own}')
        assert answer.status_code == 200, answer.text
        record = json_body(answer)['record']
        assert (record['dataset_id'], record['status']) == ('design_evaluation', 'completed')
        assert record['layout']['xyzMm'] == k_design['xyz_mm']
        assert record['electrode_annotation']['electrode_names'] == k_names

        # Signal simulation lists it with its count (slice 8: it takes layouts of 8 to 63 electrodes).
        layouts = json_body(client.get('/api/source-reception/layouts'))
        assert [row['electrode_count'] for row in layouts['records'] if row.get('id') == key] == [16]

        moved_request = {**request, 'action': 'perturb'}
        moved_key = design_key(root, moved_request)
        moved = submit_design(client, {**body, 'request': moved_request})['job']
        assert (moved['status'], moved['key']) == ('queued', moved_key) and moved_key != key
        moved = poll(client, moved['id'], kind='design-evaluation')
        assert (moved['status'], moved['message']) == ('completed', '设计评价已完成并保存')
        trials = moved['result']['trials']
        assert len(trials) == 4 and all(len(trial['xyz_mm']) == len(trial['candidate_bank_indices']) == 16
                                        and trial['region_indices'] == k_design['region_indices'] for trial in trials)
        listing = json_body(client.get('/api/local-compute/library'))
        assert moved_key not in {row['id'] for row in listing['records']} and key in {row['id'] for row in listing['records']}

        # Session robustness of the same design under standard/2 (slice 6): one single removal per electrode.
        robust_request = {**request, 'robustness': 'standard/2'}
        robust_key = design_key(root, robust_request)
        robust = submit_design(client, {**body, 'request': robust_request})['job']
        assert (robust['status'], robust['key']) == ('queued', robust_key) and robust_key not in (key, moved_key)
        robust_annotation = robust['annotation_id']
        robust = poll(client, robust['id'], kind='design-evaluation')
        assert (robust['status'], robust['message']) == ('completed', '设计评价已完成并保存')
        block = robust['result']['robustness']
        assert block['protocol'] == 'standard/2' and len(block['dropout']['single']['candidate']) == 16
        assert [(level['removed'], level['reference_removed']) for level in block['dropout']['random']] == [(2, 8), (4, 16)]
        # Its library row carries the robustness medians with the protocol and the layout's dropout levels.
        listing = json_body(client.get('/api/local-compute/library'))
        row = next(row for row in listing['records'] if row['id'] == robust_key)
        assert row['electrode_count'] == 16
        assert row['robustness']['protocol'] == 'standard/2' and row['robustness']['dropout']['removed'] == [2, 4]
        answer = client.get(f'/api/local-compute/library/{robust_key}?annotation_id={robust_annotation}')
        assert answer.status_code == 200, answer.text
        record = json_body(answer)['record']
        assert record['robustness']['protocol'] == 'standard/2'
        assert record['electrode_annotation']['electrode_names'] == k_names
    assert (root / DESIGN_JOBS / key / 'cache.json').is_file()
    assert (root / DESIGN_JOBS / moved_key / 'cache.json').is_file()
    assert (root / DESIGN_JOBS / robust_key / 'cache.json').is_file()


def test_serving_completed_and_cached_reception_results_skips_re_encoding(reception_site, monkeypatch):
    """Once a reception result is validated (or verified on cache read), HTTP responses for job views, lookups and
    original result downloads splice its pre-encoded UTF-8 bytes without re-serializing the waveform object tree."""
    built, root, workspace = reception_site
    r = built['requests']
    with serving(root, workspace) as (_, client):
        job = submit_reception(client, r['single'])['job']
        done = poll_reception(client, job['id'])
        expected_result = done['result']
        # Warm the verified-cache memo once, then spy on subsequent HTTP responses.
        first_download = client.get(f'{RECORDS}/{job["id"]}/result')
        assert first_download.status_code == 200

        orig_c_encoded = jsjson._c_encoded
        orig_stringify = jsjson.stringify
        waveform_serializations = []

        def spy_c_encoded(value: Any) -> bytes:
            if isinstance(value, dict) and 'waveforms' in value:
                waveform_serializations.append('_c_encoded')
            return orig_c_encoded(value)

        def spy_stringify(value: Any, indent: Any = None) -> str:
            if isinstance(value, dict) and 'waveforms' in value:
                waveform_serializations.append('stringify')
            return orig_stringify(value, indent)

        monkeypatch.setattr(jsjson, '_c_encoded', spy_c_encoded)
        monkeypatch.setattr(jsjson, 'stringify', spy_stringify)

        view_resp = client.get(f'{RECEPTION_JOBS}/{job["id"]}')
        assert view_resp.status_code == 200
        assert json_body(view_resp)['job']['result'] == expected_result

        lookup_resp = post(client, RECEPTION_LOOKUP, r['single'])
        assert lookup_resp.status_code == 200
        assert json_body(lookup_resp)['job']['result'] == expected_result

        download_resp = client.get(f'{RECORDS}/{job["id"]}/result')
        assert download_resp.status_code == 200
        assert download_resp.content == orig_stringify({'result': expected_result}).encode('utf-8')
        assert waveform_serializations == []


@needs_node
def test_the_editor_steps_reach_every_outcome_of_an_edit(tmp_path):
    """compute_support.editor_steps on the Python application over an editor root, with the stand-in workers: what
    the steps reach, and the records under ``R/results/v2/electrode_editor_jobs``.

    Until the Node host left the repository (phase 4 plan, slice 2) every answer and every record was also compared
    with what its composed service gave for the same steps; a key the host computed is in all of them, so no
    recording could stand in for it. What each step reaches (its status, and the refusal's message or the job's
    state and message) is held to ``steps_reached.json``, written on the day those answers still equalled the
    host's; the bodies beyond that are not compared any more."""
    built = editor_compute_root(tmp_path / 'editor')
    root = Path(built['root'])
    steps = editor_steps(built)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    ours = run_python(root, workspace, steps)
    actual = masked(cache_digests(ours['answers'], ours['design_tree']), ours['token'])
    assert steps_reached(actual) == expected_steps('editor')
    # What the steps reached: every outcome of an edit, the refusals, and the records of both kinds.
    outcomes = {}
    for answer in actual:
        body = jsjson.parse(answer['body'])
        job = body.get('job') if isinstance(body, dict) else None
        if isinstance(job, dict) and job.get('kind') == 'electrode-editor':
            outcomes.setdefault(job['status'], set()).add(job['message'])
    assert {'completed', 'cancelled', 'failed', 'queued', 'running'} <= set(outcomes)
    assert {'编辑评价失败', 'Editor result identity mismatch', 'Parent changed; reload the layout before editing',
            '计算期间输入或代码发生变化', '模型或代码已更新，请重新提交'} <= outcomes['failed']
    statuses = [answer['status'] for answer in actual]
    assert {200, 202, 400, 403, 404, 413, 415} <= set(statuses)
    assert sum(path.endswith('/cache.json') for path in ours['editor_tree']) == 6


@needs_node
def test_the_reception_steps_reach_every_outcome_of_a_reception(tmp_path):
    """compute_support.reception_steps on the Python application over a reception root, with the stand-in workers:
    what the steps reach, the refusals, the records listed and the saved results, and the records under
    ``R/results/v2/source_reception_jobs`` and ``source_reception_v2_jobs``.

    Until the Node host left the repository (phase 4 plan, slice 2) every answer and every record was also compared
    with what its composed service gave for the same steps; a key the host computed is in all of them, so no
    recording could stand in for it. What each step reaches (its status, and the refusal's message or the job's
    state and message) is held to ``steps_reached.json``, written on the day those answers still equalled the
    host's; the bodies beyond that are not compared any more."""
    built = reception_compute_root(tmp_path / 'reception')
    root = Path(built['root'])
    steps = reception_steps(built)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    ours = run_python(root, workspace, steps)
    actual = reception_masked(cache_digests(ours['answers'], ours['design_tree']), ours['token'])
    assert steps_reached(actual) == expected_steps('reception')
    # What the steps reached: every outcome of a reception, the refusals, the records and the saved results.
    outcomes: dict[str, set] = {}
    refusals = set()
    for answer in actual:
        if answer['method'] == 'FILE':
            continue
        body = jsjson.parse(answer['body'])
        if answer['status'] >= 400:
            refusals.add((answer['status'], body['error']))
        job = body.get('job') if isinstance(body, dict) else None
        if isinstance(job, dict) and job.get('kind') == 'source-reception':
            outcomes.setdefault(job['status'], set()).add(job['message'])
    assert {'completed', 'cancelled', 'cancelling', 'failed', 'queued', 'running'} <= set(outcomes)
    assert {COMPLETED, HIT} <= outcomes['completed']
    assert {WORKER_FAILED, '结果校验失败：源实验结果身份不一致', CHANGED_DURING_RUN, '模型或代码已更新，请重新提交',
            SAVED_MISSING} <= outcomes['failed']
    assert {(400, TAMPERED), (400, NOT_JSON_MESSAGE), (400, SAVED_MISSING), (400, '已有前向库布局使用原多源协议'),
            (404, SAVED_MISSING), (404, NOT_FOUND), (404, 'Unknown community endpoint'), (404, '未知源实验接口'),
            (404, 'Unknown queue endpoint'), (403, CSRF_REFUSAL), (413, '配置过大'), (415, 'JSON required'),
            (500, '计算记录无法读取')} <= refusals
    listed = [jsjson.parse(answer['body']) for answer in actual if answer['path'] == RECORDS
              and answer['method'] == 'GET']
    assert [len(body['records']) for body in listed] == [0, 0, 5, 5, 5]
    saved = [answer for answer in actual if answer['path'].endswith('/result') and answer['status'] == 200]
    assert len(saved) == 4 and all(jsjson.parse(answer['body'])['result'].startswith('sha256:') for answer in saved)
    assert sorted(path.split('/')[0] for path in ours['reception_tree'] if path.endswith('/cache.json')) == [
        'source_reception_jobs'] + ['source_reception_v2_jobs'] * 3
