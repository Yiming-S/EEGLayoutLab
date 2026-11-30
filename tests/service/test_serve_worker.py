"""The warm radius worker (plan 0005 slice 11): ``jobs.serve_worker`` under ``RadiusJobs``, and the worker script's
``--serve`` mode.

``FakeServeChild`` is ``radius_support.FakeChild`` for a worker whose input stays open: it records the lines written
to it, the end of its input and the signals, and the test writes its outputs. A job whose key is in ``serve_keys`` is
computed by the warm worker: one process for consecutive jobs (the first message of a reused job is ``REUSED``), a
fresh one when the fingerprint changed, and none kept after a failure, a cancellation, a timeout, a peak resident
memory over the limit, the 100th job, 60 s idle (shortened here), a one-shot job or ``dispose``. A one-shot job keeps
its records byte for byte. The protocol tests run the real script on a temporary root whose ``compact_eeg`` and
``threadpoolctl`` are stubs.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Optional

import pytest

from eeglayoutlab.jobs import radius as radius_module
from eeglayoutlab.jobs.radius import LOADING, REUSED, SERVE_RSS_LIMIT, WORKER_SCRIPT, RadiusJobs
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.schemas.radius_search import submitted_request

from .library_support import code_tree, forward_inputs
from .radius_support import OTHER, REQUEST, PinnedClock, PinnedIds, result_for, until

ROOT = Path(__file__).resolve().parents[2]
THIRD = {**REQUEST, 'radius_mm': 45}
KILL_AFTER = 0.05


class FakeServeChild:
    def __init__(self, worker: Any, executable: str, args: list, options: dict, pid: Optional[int]):
        self.worker, self.executable, self.args, self.options, self.pid = worker, executable, args, options, pid
        self.kills: list[str] = []
        self.writes: list[bytes] = []
        self.inputs: list[bytes] = []
        self.input_closed = False
        self.resumed = 0

    def kill(self, name: str) -> None:
        self.kills.append(name)

    def write(self, data: bytes) -> None:
        self.writes.append(data)

    def close_input(self) -> None:
        self.input_closed = True

    def end_input(self, data: bytes) -> None:
        self.inputs.append(data)

    def resume(self) -> None:
        self.resumed += 1

    def abandon(self) -> tuple:
        return None, None

    def stdout(self, value: Any) -> None:
        self.worker.feed_stdout(value if isinstance(value, bytes) else (jsjson.stringify(value) + '\n').encode())

    def stderr(self, text: str) -> None:
        self.worker.feed_stderr(text.encode())

    def ready(self, served: int, rss: int = 1_000_000) -> None:
        self.stdout({'type': 'ready', 'served': served, 'rss_peak_bytes': rss})

    def answer(self, request: dict, served: int, rss: int = 1_000_000) -> None:
        self.stdout({'type': 'progress', 'progress': 0.5, 'stage': 'geometry', 'message': 'g'})
        self.stdout({'type': 'result', 'result': result_for(request)})
        self.ready(served, rss)

    def close(self, code: Optional[int] = 0, signal: Optional[str] = None) -> None:
        self.worker.feed_close(code, signal)


class Spawner:
    def __init__(self):
        self.children: list[FakeServeChild] = []

    def __call__(self, worker: Any, executable: str, args: list, options: dict) -> FakeServeChild:
        child = FakeServeChild(worker, executable, args, options, 4000 + len(self.children))
        self.children.append(child)
        return child


def make_jobs(root: Path, spawner: Spawner, identity: Optional[list] = None, **options: Any) -> RadiusJobs:
    holder = identity if identity is not None else [{}]
    options.setdefault('timeout_ms', 3000)
    options.setdefault('kill_after', KILL_AFTER)
    return RadiusJobs(str(root), 'python3', spawn=spawner, get_identity=lambda: holder[0], **options)


def serve(jobs: RadiusJobs, *requests: dict) -> list[str]:
    keys = [jobs.identity_for(submitted_request(request))[1] for request in requests]
    jobs.serve_keys.update(keys)
    return keys


def record(root: Path, job: Any) -> dict:
    return json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))


def run(coroutine):
    return asyncio.run(coroutine)


def test_consecutive_serve_jobs_share_one_process_and_say_so(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        serve(jobs, REQUEST, OTHER)
        first = (await jobs.submit(REQUEST))['job']
        child = spawner.children[0]
        assert child.args == ['-u', str(tmp_path / WORKER_SCRIPT), '--serve'] and child.options['shell'] is False
        assert child.writes == [(jsjson.stringify(REQUEST) + '\n').encode()] and child.inputs == []
        assert first['message'] == LOADING and jobs.active_pid() == 4000
        child.stdout({'type': 'progress', 'progress': 0.05, 'stage': 'loading', 'message': 'l'})
        child.stderr('loaded\n')
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        assert jobs.active_pid() is None and not child.input_closed and child.kills == []
        one = jobs.jobs[first['id']]
        assert one.status == 'completed'
        written = record(tmp_path, one)
        assert written['worker'] == {'mode': 'serve', 'reused': False, 'served': 1}
        assert list(written)[-3:] == ['events', 'stderr', 'worker'] and written['stderr'] == 'loaded\n'
        assert [event['type'] for event in written['events']] == ['progress', 'progress', 'result']
        second = (await jobs.submit(OTHER))['job']
        assert len(spawner.children) == 1 and second['message'] == REUSED
        assert child.writes[1] == (jsjson.stringify(OTHER) + '\n').encode() and child.resumed == 1
        child.stderr('second\n')
        child.answer(OTHER, 2)
        await until(lambda: jobs.active is None)
        two = jobs.jobs[second['id']]
        assert two.status == 'completed' and record(tmp_path, two)['worker'] == {'mode': 'serve', 'reused': True,
                                                                               'served': 2}
        assert record(tmp_path, two)['stderr'] == 'second\n'
        assert jobs.serve_info(second['id']) == {'mode': 'serve', 'reused': True, 'served': 2}
        assert jobs.serve_info('unknown') is None
        jobs.dispose()
        assert child.input_closed and child.kills == ['SIGTERM']
    run(scenario())


def test_a_fingerprint_change_spawns_a_fresh_process(tmp_path):
    async def scenario():
        spawner, identity = Spawner(), [{'scripts/run_local_radius_compute.py': 'a' * 64}]
        code_tree(tmp_path)
        forward_inputs(tmp_path)
        jobs = make_jobs(tmp_path, spawner, identity)
        serve(jobs, REQUEST, OTHER, THIRD)
        await jobs.submit(REQUEST)
        spawner.children[0].ready(0)
        spawner.children[0].answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        # A data-prior file changed: the warm process no longer matches its inputs.
        (tmp_path / radius_module.DATA_PRIOR_FILES[0]).write_text('changed', encoding='utf-8')
        await jobs.submit(OTHER)
        assert len(spawner.children) == 2 and spawner.children[0].input_closed
        assert jobs.active.message == LOADING
        spawner.children[1].ready(0)
        spawner.children[1].answer(OTHER, 1)
        await until(lambda: jobs.active is None)
        jobs.serve_keys.add(jobs.identity_for(submitted_request(THIRD))[1])
        await jobs.submit(THIRD)
        assert len(spawner.children) == 2 and jobs.active.message == REUSED
        spawner.children[1].answer(THIRD, 2)
        await until(lambda: jobs.active is None)
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('limit', ['rss', 'served'])
def test_memory_and_request_limits_retire_the_process(tmp_path, monkeypatch, limit):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        serve(jobs, REQUEST, OTHER)
        if limit == 'served':
            monkeypatch.setattr(radius_module, 'SERVE_REQUEST_LIMIT', 1)
        await jobs.submit(REQUEST)
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1, rss=SERVE_RSS_LIMIT + 1 if limit == 'rss' else 1000)
        await until(lambda: jobs.active is None)
        assert child.input_closed
        await until(lambda: child.kills[:1] == ['SIGTERM'], 2)
        child.close(None, 'SIGTERM')
        await jobs.submit(OTHER)
        assert len(spawner.children) == 2
        jobs.dispose()
    run(scenario())


def test_an_idle_process_is_retired_after_its_idle_time(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, serve_idle_seconds=0.1)
        assert radius_module.SERVE_IDLE_SECONDS == 60
        serve(jobs, REQUEST)
        await jobs.submit(REQUEST)
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        assert not child.input_closed
        await until(lambda: child.input_closed, 2)
        child.close(0)
        await until(lambda: jobs._serve is None and not jobs._serve_workers, 2)
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('ending', ['failure', 'cancel', 'timeout', 'crash'])
def test_a_job_that_does_not_end_with_a_result_retires_its_process(tmp_path, ending):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, timeout_ms=200 if ending == 'timeout' else 3000)
        serve(jobs, REQUEST, OTHER)
        job = (await jobs.submit(REQUEST))['job']
        child = spawner.children[0]
        child.ready(0)
        if ending == 'failure':
            child.stdout({'type': 'result', 'result': result_for(OTHER)})  # another request's result
            child.ready(1)
        elif ending == 'cancel':
            assert jobs.cancel(job['id'])
            assert child.kills == ['SIGTERM']
            child.close(None, 'SIGTERM')
        elif ending == 'timeout':
            await until(lambda: child.kills[:1] == ['SIGTERM'], 2)
            child.close(None, 'SIGTERM')
        else:
            child.stderr('Traceback: boom\n')
            child.close(1)
        await until(lambda: jobs.active is None)
        status = jobs.jobs[job['id']].status
        assert status == {'failure': 'failed', 'cancel': 'cancelled', 'timeout': 'timeout', 'crash': 'failed'}[ending]
        if ending == 'failure':
            assert child.input_closed
            await until(lambda: child.kills[:1] == ['SIGTERM'], 2)
        assert record(tmp_path, jobs.jobs[job['id']])['worker']['served'] == 1
        await jobs.submit(OTHER)
        assert len(spawner.children) == 2 and jobs.active.message == LOADING
        jobs.dispose()
    run(scenario())


def test_a_one_shot_job_retires_the_warm_process_and_keeps_its_bytes(tmp_path):
    """The same one-shot job, on a service that never had a warm worker and on one with a warm worker and serve
    keys of other requests: the same worker input, the same records, byte for byte, and no ``worker`` member."""
    async def one_shot(root: Path, warm: bool) -> tuple[bytes, Spawner]:
        root.mkdir()
        spawner = Spawner()
        jobs = make_jobs(root, spawner)
        if warm:
            serve(jobs, OTHER, THIRD)
            await jobs.submit(OTHER)
            spawner.children[0].ready(0)
            spawner.children[0].answer(OTHER, 1)
            await until(lambda: jobs.active is None)
        jobs.clock, jobs.random_uuid = PinnedClock(1795420800000, 1500), PinnedIds()
        job = (await jobs.submit(REQUEST))['job']
        child = spawner.children[-1]
        assert child.args == ['-u', str(root / WORKER_SCRIPT)] and child.writes == []
        assert child.inputs == [jsjson.stringify(REQUEST).encode()] and job['message'] == LOADING
        if warm:
            assert spawner.children[0].input_closed
        child.stdout({'type': 'progress', 'progress': 0.5, 'stage': 'geometry', 'message': 'g'})
        child.stderr('warning\n')
        child.stdout({'type': 'result', 'result': result_for(REQUEST)})
        child.close(0)
        await until(lambda: jobs.active is None)
        data = (Path(jobs.jobs[job['id']].batch) / 'job.json').read_bytes()
        jobs.dispose()
        return data, spawner

    plain, _ = run(one_shot(tmp_path / 'plain', False))
    warm, _ = run(one_shot(tmp_path / 'warm', True))
    assert plain == warm
    value = json.loads(plain)
    assert list(value) == ['id', 'key', 'request', 'status', 'stage', 'progress', 'message', 'result', 'created_at',
                           'finished_at', 'cached', 'source', 'events', 'stderr']
    assert value['status'] == 'completed' and value['stderr'] == 'warning\n'


def test_dispose_ends_an_idle_process_and_aclose_waits_for_it(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        serve(jobs, REQUEST)
        await jobs.submit(REQUEST)
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        jobs.release_serve()
        assert child.input_closed and child.kills == []
        await asyncio.wait_for(jobs.aclose(), 2)
        assert child.kills[:1] == ['SIGTERM'] and not jobs._serve_workers
    run(scenario())


# --- The worker script's serve mode --------------------------------------------------------------------------------

STUB = r'''import os
import time

COUNTER = {'loads': 0}


def validate_request(value):
    if not isinstance(value, dict) or 'radius_mm' not in value:
        raise ValueError('bad request')
    return value


class LocalRadiusComputer:
    def __init__(self, root, progress):
        if os.environ.get('STUB_LOAD_FAILS'):
            raise RuntimeError('no bank')
        COUNTER['loads'] += 1
        progress(stage='loading', message='load', progress=0.05)

    def compute(self, request, progress):
        progress(stage='geometry', message='g', progress=0.5)
        if request.get('fail'):
            raise RuntimeError('boom')
        return {'status': 'completed', 'request': request, 'loads': COUNTER['loads'], 'elapsed_seconds': 0.0}
'''
THREADPOOLCTL = r'''import contextlib


@contextlib.contextmanager
def threadpool_limits(limits=None):
    yield
'''


def stub_root(tmp_path: Path) -> Path:
    root = tmp_path / 'root'
    (root / 'scripts').mkdir(parents=True)
    shutil.copy(ROOT / WORKER_SCRIPT, root / WORKER_SCRIPT)
    (root / 'src/compact_eeg').mkdir(parents=True)
    (root / 'src/compact_eeg/__init__.py').write_text('', encoding='utf-8')
    (root / 'src/compact_eeg/local_radius_compute.py').write_text(STUB, encoding='utf-8')
    (root / 'src/threadpoolctl.py').write_text(THREADPOOLCTL, encoding='utf-8')
    return root


def worker(root: Path, text: str, *args: str, **env: str) -> tuple[int, list[dict], str]:
    done = subprocess.run([sys.executable, '-u', str(root / WORKER_SCRIPT), *args], input=text.encode(),
                          capture_output=True, timeout=60, env={**os.environ, **env})
    lines = [json.loads(line) for line in done.stdout.decode().splitlines() if line.strip()]
    return done.returncode, lines, done.stderr.decode()


def test_serve_mode_loads_once_and_answers_each_line(tmp_path):
    root = stub_root(tmp_path)
    requests = [{'radius_mm': 35}, {'radius_mm': 40}]
    code, lines, _ = worker(root, ''.join(json.dumps(r) + '\n' for r in requests), '--serve')
    assert code == 0
    kinds = [line['type'] for line in lines]
    assert kinds == ['progress', 'ready', 'progress', 'progress', 'result', 'ready', 'progress', 'progress', 'result',
                     'ready']
    assert lines[1]['served'] == 0 and lines[1]['rss_peak_bytes'] > 0 and lines[1]['load_seconds'] >= 0
    results = [line['result'] for line in lines if line['type'] == 'result']
    assert [r['request'] for r in results] == requests and [r['loads'] for r in results] == [1, 1]
    assert all(r['total_elapsed_seconds'] >= 0 for r in results)
    assert [line['served'] for line in lines if line['type'] == 'ready'] == [0, 1, 2]
    assert lines[3] == {'type': 'progress', 'stage': 'completed', 'message': '本地计算完成', 'progress': 1.0}
    # The one-request mode is unchanged.
    code, lines, _ = worker(root, json.dumps(requests[0]))
    assert code == 0 and [line['type'] for line in lines] == ['progress', 'progress', 'progress', 'result']


def test_serve_mode_ends_on_a_bad_line_a_failure_or_a_failed_load(tmp_path):
    root = stub_root(tmp_path)
    code, lines, _ = worker(root, '{"radius_mm": 35}\n' + 'x' * 9000 + '\n', '--serve')
    assert code == 2 and lines[-1] == {'type': 'error', 'code': 'invalid_request',
                                       'message': 'Request exceeds 8192 characters'}
    code, lines, _ = worker(root, '{"radius_mm": 35}', '--serve')  # no newline at the end of input
    assert code == 2 and lines[-1]['code'] == 'invalid_request'
    code, lines, _ = worker(root, '{"x": 1}\n', '--serve')
    assert code == 2 and lines[-1] == {'type': 'error', 'code': 'invalid_request', 'message': 'bad request'}
    code, lines, _ = worker(root, '{"radius_mm": 35, "fail": true}\n', '--serve')
    assert code == 1 and lines[-1] == {'type': 'error', 'code': 'compute_error', 'message': 'boom'}
    code, lines, _ = worker(root, '{"radius_mm": 35}\n', '--serve', STUB_LOAD_FAILS='1')
    assert code == 1 and lines == [{'type': 'error', 'code': 'compute_error', 'message': 'no bank'}]
    code, lines, _ = worker(root, '', '--serve')
    assert code == 0 and [line['type'] for line in lines] == ['progress', 'ready']


def test_serve_mode_exits_when_its_reader_is_gone(tmp_path):
    root = stub_root(tmp_path)
    process = subprocess.Popen([sys.executable, '-u', str(root / WORKER_SCRIPT), '--serve'], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert json.loads(process.stdout.readline())['type'] == 'progress'
    assert json.loads(process.stdout.readline())['type'] == 'ready'
    process.stdout.close()
    process.stdin.write(b'{"radius_mm": 35}\n')
    process.stdin.flush()
    assert process.wait(timeout=30) == 3


def test_both_modes_run_where_python_has_no_resource_module(tmp_path):
    """Windows has no ``resource``: the one-request mode never imports it, and the serve mode reports no peak."""
    root = stub_root(tmp_path)
    blocked = ("import runpy, sys; sys.modules['resource'] = None; sys.argv = sys.argv[1:]; "
               "runpy.run_path(sys.argv[0], run_name='__main__')")

    def without_resource(text: str, *args: str) -> tuple[int, list[dict], str]:
        done = subprocess.run([sys.executable, '-u', '-c', blocked, str(root / WORKER_SCRIPT), *args],
                              input=text.encode(), capture_output=True, timeout=60, cwd=tmp_path)
        lines = [json.loads(line) for line in done.stdout.decode().splitlines() if line.strip()]
        return done.returncode, lines, done.stderr.decode()

    code, lines, stderr = without_resource('{"radius_mm": 35}')
    assert code == 0 and [line['type'] for line in lines] == ['progress', 'progress', 'progress', 'result'], stderr
    code, lines, stderr = without_resource('{"radius_mm": 35}\n{"radius_mm": 40}\n', '--serve')
    assert code == 0, stderr
    ready = [line for line in lines if line['type'] == 'ready']
    assert [line['served'] for line in ready] == [0, 1, 2] and all(line['rss_peak_bytes'] is None for line in ready)
    assert [line['result']['request'] for line in lines if line['type'] == 'result'] == [{'radius_mm': 35},
                                                                                          {'radius_mm': 40}]
