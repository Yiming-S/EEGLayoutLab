"""The warm radius worker (plan 0005 slice 11): ``jobs.serve_worker`` under ``RadiusJobs``, and the worker script's
``--serve`` mode.

``FakeServeChild`` is ``radius_support.FakeChild`` for a worker whose input stays open: it records the lines written
to it, the end of its input and the signals, and the test writes its outputs. A job whose key is in ``serve_keys`` is
computed by the warm worker: one process for consecutive jobs (the first message of a reused job is ``REUSED``), a
fresh one when the fingerprint changed, and none kept after a failure, a cancellation, a timeout, a peak resident
memory over the limit, the 100th job, 60 s idle (shortened here), a one-shot job or ``dispose``. A one-shot job keeps
its records byte for byte. The protocol tests run the real script on a temporary root whose ``eeglayoutlab.workflows`` and
``threadpoolctl`` are stubs.

Batch 2: the service computes every Ernie search in the warm worker (``serve_searches``, on by default), not only a
sweep's: an ordinary search spawns or reuses it and publishes the ``cache.json`` a one-shot run publishes; it waits
``search_idle_seconds`` after such a search (a sweep's run keeps ``serve_idle_seconds``); it gives way to another kind
of job holding the permit, a paused slot or a personal head's build (``memory_wanted``), to a search with another data
prior and to ``retire_serve()`` (which a personal head's build awaits before it counts the available memory,
test_personal_heads.py, with ``idle_serve_bytes()`` the memory it frees); a cancelled search's process is gone and the
next search spawns a fresh one; a search on another head stays one-shot (test_head_search_jobs.py).
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Optional

import pytest
import worker_files

from eeglayoutlab.jobs import launch, radius as radius_module
from eeglayoutlab.adapters.source_roi import ATLAS_PATH as ATLAS_FILE
from eeglayoutlab.jobs.radius import LOADING, REUSED, SERVE_RSS_LIMIT, WORKER_SCRIPT, RadiusJobs, code_identity
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.schemas.radius_search import submitted_request

from .library_support import code_tree, forward_inputs
from .radius_support import OTHER, REQUEST, PinnedClock, PinnedIds, result_for, until
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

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
        self.input_closed_at: Optional[float] = None  # time.monotonic()
        self.resumed = 0

    def kill(self, name: str) -> None:
        self.kills.append(name)

    def write(self, data: bytes) -> None:
        self.writes.append(data)

    def close_input(self) -> None:
        self.input_closed = True
        self.input_closed_at = time.monotonic()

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
    """``RadiusJobs`` with a code identity given from outside: ``identity[0]`` (empty by default), or the option
    ``get_identity``."""
    holder = identity if identity is not None else [{}]
    options.setdefault('get_identity', lambda: holder[0])
    options.setdefault('timeout_ms', 3000)
    options.setdefault('kill_after', KILL_AFTER)
    return RadiusJobs(str(root), 'python3', spawn=spawner, **options)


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
        assert child.args == worker_files.command(tmp_path, WORKER_SCRIPT, '--serve') and child.options['shell'] is False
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


@pytest.mark.parametrize('changed', ['atlas', 'module'])
def test_a_fingerprint_change_spawns_a_fresh_process(tmp_path, changed):
    """What a data prior reads: the atlas it weighs regions by, which is the data-prior file of the fingerprint, and
    its module, which is one of the radius worker's closure and so of the code identity (phase 4 plan, slice 5; both
    were files of the fingerprint's own list). A file in no closure of the worker leaves the process warm."""
    async def scenario():
        spawner = Spawner()
        code_tree(tmp_path)
        forward_inputs(tmp_path)
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code_identity(str(tmp_path)))
        serve(jobs, REQUEST, OTHER, THIRD)
        await jobs.submit(REQUEST)
        spawner.children[0].ready(0)
        spawner.children[0].answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        fingerprint = jobs.serve_fingerprint()
        assert fingerprint is not None and jobs.serve_fingerprint() == fingerprint
        # A data-prior file changed: the warm process no longer matches its inputs.
        files = worker_files.closure_paths('run_local_radius_compute')
        path = ATLAS_FILE if changed == 'atlas' else files['eeglayoutlab.workflows.data_prior']
        assert (tmp_path / path).is_file() and ATLAS_FILE not in files.values()
        (tmp_path / path).write_text('changed', encoding='utf-8')
        assert jobs.serve_fingerprint() not in (None, fingerprint)
        jobs.serve_keys.add(jobs.identity_for(submitted_request(OTHER))[1])
        await jobs.submit(OTHER)
        assert len(spawner.children) == 2 and spawner.children[0].input_closed
        assert jobs.active.message == LOADING
        spawner.children[1].ready(0)
        spawner.children[1].answer(OTHER, 1)
        await until(lambda: jobs.active is None)
        # Files the radius worker does not import changed: another worker's module, a module beside the closure's.
        fingerprint = jobs.serve_fingerprint()
        for other in (worker_files.closure_paths()['eeglayoutlab.workflows.source_reception'], 'src/eeglayoutlab/workflows/b.py'):
            assert other not in files.values()
            (tmp_path / other).write_text('changed', encoding='utf-8')
        assert jobs.serve_fingerprint() == fingerprint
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
        answered = time.monotonic()
        child.answer(REQUEST, 1)
        # The idle time runs from the job's end, which comes before the job's records are written. So the moment
        # the process is given up is measured: a look at it once the job is no longer the active one came too late
        # on a busy machine (ten runs of this file at once: 2 of 80 runs failed that way).
        await until(lambda: jobs.active is None and child.input_closed, 2)
        assert child.input_closed_at - answered >= 0.1 - 0.01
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
    """The same one-shot job (``serve_searches`` off), on a service that never had a warm worker and on one with a
    warm worker and serve keys of other requests: the same worker input, the same records, byte for byte, and no
    ``worker`` member."""
    async def one_shot(root: Path, warm: bool) -> tuple[bytes, Spawner]:
        root.mkdir()
        spawner = Spawner()
        jobs = make_jobs(root, spawner, serve_searches=False)
        if warm:
            serve(jobs, OTHER, THIRD)
            await jobs.submit(OTHER)
            spawner.children[0].ready(0)
            spawner.children[0].answer(OTHER, 1)
            await until(lambda: jobs.active is None)
        jobs.clock, jobs.random_uuid = PinnedClock(1795420800000, 1500), PinnedIds()
        job = (await jobs.submit(REQUEST))['job']
        child = spawner.children[-1]
        assert child.args == worker_files.command(root, WORKER_SCRIPT) and child.writes == []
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


# --- Batch 2: every Ernie search ----------------------------------------------------------------------------------

async def answered(jobs: RadiusJobs, child: FakeServeChild, request: dict, served: int) -> Any:
    """``request`` submitted to the warm worker ``child`` and answered as its ``served``-th request."""
    job = jobs.jobs[(await jobs.submit(request))['job']['id']]
    assert job.message == REUSED
    child.answer(request, served)
    await until(lambda: jobs.active is None)
    return job


def cache_bytes(root: Path, key: str) -> bytes:
    return (root / RADIUS_JOBS / key / 'cache.json').read_bytes()


def test_an_ordinary_search_is_served_and_the_next_one_reuses_its_process(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        assert jobs.serve_searches is True and not jobs.serve_keys
        first = (await jobs.submit(REQUEST))['job']
        child = spawner.children[0]
        assert child.args == worker_files.command(tmp_path, WORKER_SCRIPT, '--serve') and first['message'] == LOADING
        assert child.writes == [(jsjson.stringify(REQUEST) + '\n').encode()] and child.inputs == []
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        one = jobs.jobs[first['id']]
        assert one.status == 'completed' and record(tmp_path, one)['worker'] == {'mode': 'serve', 'reused': False,
                                                                                'served': 1}
        two = await answered(jobs, child, OTHER, 2)
        assert len(spawner.children) == 1 and child.writes[1] == (jsjson.stringify(OTHER) + '\n').encode()
        assert two.status == 'completed' and record(tmp_path, two)['worker'] == {'mode': 'serve', 'reused': True,
                                                                                'served': 2}
        assert [event['type'] for event in record(tmp_path, two)['events']] == ['progress', 'result']
        assert jobs.serve_info(two.id) == {'mode': 'serve', 'reused': True, 'served': 2}
        assert not child.input_closed and child.kills == []
        jobs.dispose()
        assert child.input_closed and child.kills == ['SIGTERM']
    run(scenario())


def test_a_served_search_publishes_the_cache_record_of_a_one_shot_run(tmp_path):
    """The same search with the same worker answer (a stand-in has no timing to vary), served after another search
    and run one-shot: the same ``cache.json``, byte for byte; only ``job.json`` differs (``worker``)."""
    async def search(root: Path, serve_searches: bool) -> tuple[bytes, dict]:
        root.mkdir()
        spawner = Spawner()
        jobs = make_jobs(root, spawner, serve_searches=serve_searches)
        if serve_searches:
            first = (await jobs.submit(OTHER))['job']
            spawner.children[0].ready(0)
            spawner.children[0].answer(OTHER, 1)
            await until(lambda: jobs.active is None)
            assert jobs.jobs[first['id']].status == 'completed'
        jobs.clock, jobs.random_uuid = PinnedClock(1795420800000, 1500), PinnedIds()
        job = jobs.jobs[(await jobs.submit(REQUEST))['job']['id']]
        child = spawner.children[-1]
        if serve_searches:
            assert len(spawner.children) == 1 and job.message == REUSED
            child.answer(REQUEST, 2)
        else:
            child.stdout({'type': 'progress', 'progress': 0.5, 'stage': 'geometry', 'message': 'g'})
            child.stdout({'type': 'result', 'result': result_for(REQUEST)})
            child.close(0)
        await until(lambda: jobs.active is None)
        assert job.status == 'completed'
        data, written = cache_bytes(root, job.key), record(root, job)
        jobs.dispose()
        return data, written

    served, served_job = run(search(tmp_path / 'served', True))
    one_shot, one_shot_job = run(search(tmp_path / 'one-shot', False))
    assert served == one_shot
    assert served_job.pop('worker') == {'mode': 'serve', 'reused': True, 'served': 2} and 'worker' not in one_shot_job
    assert served_job == one_shot_job


def test_an_ordinary_search_waits_its_own_idle_time_and_a_sweep_run_keeps_its_own(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, serve_idle_seconds=60, search_idle_seconds=0.1)
        assert radius_module.SEARCH_IDLE_SECONDS == 120 and radius_module.SERVE_IDLE_SECONDS == 60
        serve(jobs, OTHER)  # a sweep's run
        job = (await jobs.submit(OTHER))['job']
        child = spawner.children[0]
        child.ready(0)
        child.answer(OTHER, 1)
        await until(lambda: jobs.active is None)
        await asyncio.sleep(0.3)
        assert not child.input_closed and jobs.jobs[job['id']].serve_idle == 60
        # An ordinary search reuses the sweep's process, which then waits 0.1 s only.
        two = await answered(jobs, child, REQUEST, 2)
        assert two.serve_idle == 0.1 and record(tmp_path, two)['worker']['reused'] is True
        await until(lambda: child.input_closed, 2)
        child.close(0)
        await until(lambda: jobs._serve is None and not jobs._serve_workers, 2)
        # The next search spawns a fresh process.
        await jobs.submit(THIRD)
        assert len(spawner.children) == 2 and jobs.active.message == LOADING
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('other', ['permit', 'paused', 'build'])
def test_an_idle_warm_worker_gives_way_to_another_kind_of_job(tmp_path, monkeypatch, other):
    """A coordinate evaluation, an edit or a signal simulation takes the permit the services share: the idle warm
    worker is retired at the next look; a paused slot (``--cache-only``) and a personal head's build, which runs
    outside the permit (``memory_wanted``), retire it too. The permit the search service takes for its own next search
    does not."""
    monkeypatch.setattr(radius_module, 'SERVE_WATCH_SECONDS', 0.01)

    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        building = [False]
        jobs.memory_wanted = lambda: building[0]
        job = (await jobs.submit(REQUEST))['job']
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        assert jobs.jobs[job['id']].status == 'completed'
        two = await answered(jobs, child, OTHER, 2)
        assert record(tmp_path, two)['worker']['reused'] is True and not child.input_closed
        await asyncio.sleep(0.1)
        assert not child.input_closed and jobs._serve is not None
        release = None
        if other == 'permit':
            release = jobs.execution_slot.acquire(object())  # another kind of job
            assert release is not None
        elif other == 'build':
            building[0] = True
            release = lambda: None  # noqa: E731 - a search during the build still runs
        else:
            jobs.execution_slot.pause()
        await until(lambda: child.input_closed, 2)
        assert jobs._serve is None
        child.close(0)
        await until(lambda: not jobs._serve_workers, 2)
        if release is not None:
            release()
            await jobs.submit(THIRD)
            assert len(spawner.children) == 2 and jobs.active.message == LOADING
        else:
            assert await jobs.submit(THIRD) == {'busy': True, 'maintenance': True}
            assert len(spawner.children) == 1
        jobs.dispose()
    run(scenario())


def test_with_lanes_an_idle_warm_worker_gives_way_to_an_evaluation_only_when_memory_is_short(tmp_path, monkeypatch):
    """With the two lanes the other kinds take the evaluation lane's permit: the idle warm worker stays while memory
    allows both (here ``CONCURRENT_MEMORY_BYTES``: slots without a budget) and is retired at the next look once it
    is short."""
    from eeglayoutlab.jobs.slot import CONCURRENT_MEMORY_BYTES, ExecutionSlot

    monkeypatch.setattr(radius_module, 'SERVE_WATCH_SECONDS', 0.01)
    memory = [CONCURRENT_MEMORY_BYTES]
    search, evaluate = ExecutionSlot(memory=lambda: memory[0]), ExecutionSlot(memory=lambda: memory[0])
    search.partner, evaluate.partner = evaluate, search

    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, execution_slot=search)
        await jobs.submit(REQUEST)
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        release = evaluate.acquire(object())  # a coordinate evaluation
        assert release is not None
        await asyncio.sleep(0.1)
        assert not child.input_closed and jobs._serve is not None
        memory[0] = CONCURRENT_MEMORY_BYTES - 1
        await until(lambda: child.input_closed, 2)
        assert jobs._serve is None
        child.close(0)
        await until(lambda: not jobs._serve_workers, 2)
        release()
        jobs.dispose()
    run(scenario())


def test_retire_serve_lets_a_personal_head_build_count_the_memory_without_the_warm_worker(tmp_path):
    """A personal head's build checks the available memory (``jobs.personal_heads.Requirements``, 48 GiB) before it
    starts, outside the permit; awaiting ``retire_serve()`` first means an idle warm worker has exited by then. A busy
    one is left to its job and retired after it."""
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, kill_after=1.0)
        job = (await jobs.submit(REQUEST))['job']
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        assert jobs.jobs[job['id']].status == 'completed'
        assert jobs.idle_serve_bytes() == 1_000_000  # the peak the worker reported
        counted: list[bool] = []

        async def build() -> None:
            await jobs.retire_serve()
            counted.append(any(not worker.closed for worker in jobs._serve_workers))  # the memory row is read now

        task = asyncio.ensure_future(build())
        await until(lambda: child.input_closed, 2)
        await asyncio.sleep(0.1)
        assert not task.done() and child.kills == []
        child.close(0)  # the worker ends at the end of its input
        await asyncio.wait_for(task, 2)
        assert counted == [False] and jobs._serve is None and not jobs._serve_workers
        assert jobs.idle_serve_bytes() == 0
        # A busy warm worker: retire_serve returns at once and the process ends after its job.
        busy = jobs.jobs[(await jobs.submit(OTHER))['job']['id']]
        fresh = spawner.children[1]
        fresh.ready(0)
        assert jobs.idle_serve_bytes() == 0
        await asyncio.wait_for(jobs.retire_serve(), 1)
        assert not fresh.input_closed and jobs._serve.retire_after
        fresh.answer(OTHER, 1)
        await until(lambda: jobs.active is None)
        assert busy.status == 'completed' and fresh.input_closed and jobs._serve is None
        jobs.dispose()
    run(scenario())


def test_cancelling_a_served_search_ends_its_process_and_the_next_search_still_runs(tmp_path):
    """A search that reused the warm worker is cancelled: the whole process is stopped (it computes nothing else), the
    job is ``cancelled`` with no ``cache.json``, and the next search spawns a fresh process and completes."""
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        first = (await jobs.submit(REQUEST))['job']
        child = spawner.children[0]
        child.ready(0)
        child.answer(REQUEST, 1)
        await until(lambda: jobs.active is None)
        assert jobs.jobs[first['id']].status == 'completed'
        second = (await jobs.submit(OTHER))['job']
        assert second['message'] == REUSED and jobs.active_pid() == 4000
        assert jobs.cancel(second['id'])
        assert jobs.jobs[second['id']].status == 'cancelling' and child.kills == ['SIGTERM']
        child.close(None, 'SIGTERM')
        await until(lambda: jobs.active is None)
        cancelled = jobs.jobs[second['id']]
        assert (cancelled.status, cancelled.message) == ('cancelled', '任务已停止')
        assert record(tmp_path, cancelled)['worker'] == {'mode': 'serve', 'reused': True, 'served': 2}
        assert not (tmp_path / RADIUS_JOBS / cancelled.key / 'cache.json').exists()
        await until(lambda: jobs._serve is None and not jobs._serve_workers, 2)
        third = (await jobs.submit(OTHER))['job']
        fresh = spawner.children[1]
        assert len(spawner.children) == 2 and third['message'] == LOADING
        fresh.ready(0)
        fresh.answer(OTHER, 1)
        await until(lambda: jobs.active is None)
        done = jobs.jobs[third['id']]
        assert done.status == 'completed' and record(tmp_path, done)['worker'] == {'mode': 'serve', 'reused': False,
                                                                                  'served': 1}
        jobs.dispose()
    run(scenario())


def test_a_search_with_another_data_prior_gets_a_fresh_process(tmp_path):
    """Each data prior's engine stays in the process (about 0.4 GiB): a warm worker that has computed with one prior
    takes searches with that prior or none, and one with another prior retires it."""
    first_prior = {'region_gain': [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804], 'rho': 0.25, 'length_mm': 20}
    second_prior = {**first_prior, 'rho': 0.2, 'length_mm': 15}

    async def scenario():
        code_tree(tmp_path)  # the atlas, which a data prior adds to the identity's inputs
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        requests = [submitted_request({**REQUEST, 'data_prior': first_prior}),
                    submitted_request({**OTHER, 'data_prior': first_prior}),
                    submitted_request(REQUEST),
                    submitted_request({**THIRD, 'data_prior': second_prior}),
                    submitted_request({**OTHER, 'data_prior': second_prior})]
        for index, request in enumerate(requests):
            job = jobs.jobs[(await jobs.submit(request))['job']['id']]
            child = spawner.children[-1]
            if job.message == LOADING:
                child.ready(0)
            child.answer(request, job.serve_info['served'])
            await until(lambda: jobs.active is None)
            assert job.status == 'completed', (index, job.message)
        assert [len(child.writes) for child in spawner.children] == [3, 2]
        assert spawner.children[0].input_closed and not spawner.children[1].input_closed
        assert jobs._serve.data_prior == jsjson.stringify(requests[3]['data_prior'])
        jobs.dispose()
    run(scenario())


def test_the_lane_reads_the_budget_of_the_search_being_submitted_and_of_the_one_running(tmp_path):
    """The search lane's budget is that of its search (``slot.search_peak_bytes``): the service shows the request
    from the moment it asks for the permit until the job is the active one (the records are written in between,
    with the permit held), then the job while it runs, and nothing afterwards."""
    from eeglayoutlab.jobs.slot import (ExecutionSlot, SEARCH_PEAK_BYTES, SEARCH_PRIOR_PEAK_BYTES,
                                        search_peak_bytes)

    prior = {'region_gain': [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804], 'rho': 0.25, 'length_mm': 20}
    seen: list = []

    class Slot(ExecutionSlot):
        def acquire(self, owner: Any):
            seen.append((owner._submitting_request, self.effective_peak_bytes()))
            return super().acquire(owner)

    async def scenario():
        code_tree(tmp_path)  # the atlas, which a data prior adds to the identity's inputs
        spawner = Spawner()
        slot = Slot()
        jobs = make_jobs(tmp_path, spawner, execution_slot=slot)
        slot.peak_fn = lambda: search_peak_bytes(radius=jobs, probing=slot.probing)
        assert jobs._submitting_request is None and slot.effective_peak_bytes() == SEARCH_PEAK_BYTES
        between: list = []
        create_batch = jobs.store.create_batch

        def creating(*arguments: Any):
            # The permit is held and no job is active yet: the other lane must already see this search's budget.
            between.append((jobs.active, slot.busy, slot.effective_peak_bytes(), slot.reserved_bytes()))
            return create_batch(*arguments)

        jobs.store.create_batch = creating
        request = submitted_request({**REQUEST, 'data_prior': prior})
        job = jobs.jobs[(await jobs.submit(request))['job']['id']]
        assert seen == [(request, SEARCH_PRIOR_PEAK_BYTES)] and jobs._submitting_request is None
        assert between == [(None, True, SEARCH_PRIOR_PEAK_BYTES, SEARCH_PRIOR_PEAK_BYTES)]
        assert jobs.active is job and slot.effective_peak_bytes() == SEARCH_PRIOR_PEAK_BYTES
        child = spawner.children[0]
        child.ready(0)
        child.answer(request, 1)
        await until(lambda: jobs.active is None)
        assert job.status == 'completed' and slot.effective_peak_bytes() == SEARCH_PEAK_BYTES
        # A refused permit leaves no request behind either.
        slot.pause()
        assert await jobs.submit(OTHER) == {'busy': True, 'maintenance': True}
        assert len(seen) == 2 and seen[1][1] == SEARCH_PEAK_BYTES and jobs._submitting_request is None
        jobs.dispose()
    run(scenario())


def test_tight_memory_shortens_warm_worker_idle_and_retires_heavy_worker_under_low_memory_pressure(tmp_path,
                                                                                                  monkeypatch):
    """Tier A2: a warm worker's post-job idle timer is capped at ``high_water_idle_seconds`` when the available
    memory is below ``SERVE_PRESSURE_MEMORY_BYTES`` (2 GiB, the lanes' floor) at the job's end, whatever the worker's
    size, and one that already waits when memory runs short waits that long more at most; a worker that holds a
    data prior's engine is heavy: it keeps the full timer while memory is ample, and retires proactively in
    ``_watch`` once the available memory drops below that (unless a sweep holds ``serve_keys`` or ``memory()``
    returns the 0 sentinel). The resident memory a worker reports does not make it heavy (until 1.1.0, 850 MiB did:
    just what a plain worker reports on macOS)."""
    from eeglayoutlab.jobs.radius import SERVE_PRESSURE_MEMORY_BYTES
    from eeglayoutlab.jobs.slot import CONCURRENT_MEMORY_BYTES, ExecutionSlot

    assert SERVE_PRESSURE_MEMORY_BYTES == CONCURRENT_MEMORY_BYTES == 2 << 30
    assert not hasattr(radius_module, 'SERVE_HIGH_RSS_BYTES')
    monkeypatch.setattr(radius_module, 'SERVE_WATCH_SECONDS', 0.01)
    FULL_IDLE = 300.0
    CAP = 0.08
    prior = {'region_gain': [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804], 'rho': 0.25, 'length_mm': 20}

    async def scenario():
        code_tree(tmp_path)
        loop = asyncio.get_running_loop()
        spawner = Spawner()
        memory = [12 << 30]
        slot = ExecutionSlot(memory=lambda: memory[0])
        jobs = make_jobs(
            tmp_path,
            spawner,
            execution_slot=slot,
            # The full idle, far above what the test takes even on a stalled machine: a run that took five seconds
            # (a CI runner, 2026-12-12) let a five-second idle expire and failed step 3.
            search_idle_seconds=FULL_IDLE,
            serve_idle_seconds=FULL_IDLE,
            high_water_idle_seconds=CAP,
        )

        def wait_left() -> float:
            return jobs._serve_idle.when() - loop.time()

        # 1. A worker without a data prior whose job ends while memory is tight (1 GiB < 2 GiB) caps idle to
        #    high_water_idle_seconds (0.08 s) instead of the full idle; _watch does not retire such a worker, so the
        #    timer does. It reports 1.1 GiB of resident memory, as a plain worker on macOS does: that does not count.
        await jobs.submit(REQUEST)
        first = spawner.children[0]
        first.ready(0)
        memory[0] = SERVE_PRESSURE_MEMORY_BYTES - (1 << 30)
        first.answer(REQUEST, 1, rss=1100 << 20)
        await until(lambda: jobs._serve_idle is not None)  # set as the job finishes, before its records are written
        assert not first.input_closed and wait_left() <= CAP
        await until(lambda: first.input_closed, 1.0)
        first.close(0)
        await until(lambda: jobs.active is None and jobs._serve is None and not jobs._serve_workers, 2)
        memory[0] = 12 << 30

        # 2. A worker without a data prior whose job ends with ample memory (12 GiB) has the full idle time. When the
        #    available memory then drops to 1 GiB (< 2 GiB) it is NOT retired at once, whatever it reports (1.1 GiB
        #    of resident memory here, above the 850 MiB that made a worker heavy until 1.1.0): from that look on it
        #    waits high_water_idle_seconds more at most.
        await jobs.submit(OTHER)
        second = spawner.children[1]
        second.ready(0)
        second.answer(OTHER, 1, rss=1100 << 20)
        await until(lambda: jobs._serve_idle is not None)
        assert wait_left() > FULL_IDLE - 60
        memory[0] = 0  # the sentinel: unknown, not short
        jobs._serve_watch.cancel()
        jobs._watch(jobs._serve)
        assert jobs._serve is not None and wait_left() > FULL_IDLE - 60
        memory[0] = SERVE_PRESSURE_MEMORY_BYTES - (1 << 30)  # 1 GiB available
        jobs._serve_watch.cancel()
        jobs._watch(jobs._serve)  # the look that finds memory short
        assert jobs._serve is not None and not second.input_closed and 0 < wait_left() <= CAP
        await until(lambda: second.input_closed, 1.0)
        second.close(0)
        await until(lambda: jobs.active is None and jobs._serve is None and not jobs._serve_workers, 2)

        # 3. A worker that has computed with a data prior is heavy (a second scoring engine), whatever it reports;
        #    with 3 GiB available (>= 2 GiB) it keeps the full idle, not 0.08 s.
        memory[0] = SERVE_PRESSURE_MEMORY_BYTES + (1 << 30)
        prior_req = submitted_request({**THIRD, 'data_prior': prior})
        third_job = jobs.jobs[(await jobs.submit(prior_req))['job']['id']]
        assert third_job.message == LOADING
        third = spawner.children[2]
        third.ready(0)
        third.answer(prior_req, 1, rss=400 << 20)
        await until(lambda: jobs.active is None)
        assert jobs._serve is not None and jobs._serve.data_prior is not None
        await asyncio.sleep(0.15)
        assert not third.input_closed and wait_left() > FULL_IDLE - 60

        # Sentinel 0 (compute_support default) and active serve_keys must NOT trigger proactive eviction. (The cap
        # that a look under pressure sets is moved out of the way: a sweep's worker gets it too.)
        jobs.high_water_idle_seconds = FULL_IDLE
        memory[0] = 0
        await asyncio.sleep(0.05)
        assert not third.input_closed
        serve(jobs, REQUEST)
        memory[0] = SERVE_PRESSURE_MEMORY_BYTES - 1
        await asyncio.sleep(0.05)
        assert not third.input_closed

        # Once no sweep holds serve_keys and 0 < available < 2 GiB, _watch retires the heavy worker immediately.
        jobs.serve_keys.clear()
        await until(lambda: third.input_closed, 1.0)
        assert jobs._serve is None
        third.close(0)
        await until(lambda: not jobs._serve_workers, 2)
        jobs.dispose()

    run(scenario())


def test_a_warm_worker_s_wait_is_shortened_only_below_the_lanes_floor(tmp_path):
    """``SERVE_PRESSURE_MEMORY_BYTES`` is the lanes' floor, 2 GiB (it was 6 GiB): with 2 GiB or more available, as
    with a reading of zero or none, a warm worker waits its whole idle time; below, ``high_water_idle_seconds`` at
    most."""
    from eeglayoutlab.jobs.radius import SERVE_PRESSURE_MEMORY_BYTES
    from eeglayoutlab.jobs.slot import CONCURRENT_MEMORY_BYTES, ExecutionSlot

    assert SERVE_PRESSURE_MEMORY_BYTES == CONCURRENT_MEMORY_BYTES == 2 << 30

    async def scenario():
        memory: list[Optional[int]] = [None]
        jobs = make_jobs(tmp_path, Spawner(), execution_slot=ExecutionSlot(memory=lambda: memory[0]),
                         high_water_idle_seconds=20.0)
        for available, wait in ((None, 120.0), (0, 120.0), (1, 20.0), ((2 << 30) - 1, 20.0), (2 << 30, 120.0),
                                (5 << 30, 120.0), (6 << 30, 120.0)):  # 5 GiB was short of the 6 GiB of before
            memory[0] = available
            assert jobs._effective_idle(120.0) == wait, available
        memory[0] = 1 << 30
        assert jobs._effective_idle(5.0) == 5.0  # a shorter idle time is never lengthened
        jobs.dispose()
    run(scenario())


def test_with_budgets_an_idle_warm_worker_stays_beside_an_evaluation_the_memory_covers(tmp_path):
    """With the lanes' budgets the look asks ``ExecutionSlot.memory_short``: beside a table-backed evaluation of this
    service the idle worker stays on 3 GiB (the floor and the evaluation's 1 GiB; before 1.1.0, 8 GiB and the
    evaluation's 2) and goes one byte below; beside another workspace's evaluation, of which nothing is known, the
    same 3 GiB are short of the 8 GiB (the floor and what is set aside for an unknown job) and it goes."""
    from eeglayoutlab.jobs.slot import (
        EVALUATE_LOCK_NAME, EVALUATE_TABLE_PEAK_BYTES, InstallationLock, execution_lock_path, lane_slots,
    )

    memory = [3 << 30]
    slots = lane_slots(str(tmp_path), lambda: memory[0], evaluate_peak=lambda: EVALUATE_TABLE_PEAK_BYTES)
    search, evaluate = slots['search'], slots['evaluate']

    async def idle_worker(jobs: RadiusJobs, spawner: Spawner, request: dict) -> tuple:
        await jobs.submit(request)
        child = spawner.children[-1]
        child.ready(0)
        child.answer(request, 1)
        await until(lambda: jobs.active is None)
        assert jobs._serve is not None and not search.busy
        return jobs._serve, child

    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner, execution_slot=search)
        worker, child = await idle_worker(jobs, spawner, REQUEST)
        release = evaluate.acquire(object())  # a table-backed evaluation whose worker holds nothing yet
        assert release is not None and search.required_memory_bytes() == 3 << 30
        jobs._watch(worker)
        assert jobs._serve is worker and not child.input_closed
        memory[0] = (3 << 30) - 1
        jobs._watch(worker)
        assert jobs._serve is None and child.input_closed
        child.close(0)
        await until(lambda: not jobs._serve_workers, 2)
        release()
        # Another workspace's evaluation holds the lane's lock: 2 GiB and the 6 GiB set aside for its unknown job.
        memory[0] = 3 << 30
        worker, child = await idle_worker(jobs, spawner, OTHER)
        elsewhere = InstallationLock(str(tmp_path), execution_lock_path(str(tmp_path), EVALUATE_LOCK_NAME))
        assert elsewhere.try_acquire()
        try:
            assert search.required_memory_bytes() == 8 << 30
            jobs._watch(worker)
            assert jobs._serve is None and child.input_closed
        finally:
            elsewhere.release()
        child.close(0)
        await until(lambda: not jobs._serve_workers, 2)
        jobs.dispose()
    run(scenario())


# --- The worker script's serve mode --------------------------------------------------------------------------------

STUB = r'''def validate_request(value):
    if not isinstance(value, dict) or 'radius_mm' not in value:
        raise ValueError('bad request')
    return value


def split_time_limit(raw):
    # Batch 3: the real module's split, in short (tests/test_local_radius_compute.py checks the real one).
    if not isinstance(raw, dict) or 'time_limit_seconds' not in raw:
        return raw, 135
    limit = raw['time_limit_seconds']
    if isinstance(limit, bool) or not isinstance(limit, int) or not 30 <= limit <= 900:
        raise ValueError('bad time limit')
    return {key: value for key, value in raw.items() if key != 'time_limit_seconds'}, limit
'''
# The computer is the workflow module's, where the worker takes it since phase 4, slice 7.
STUB_COMPUTER = r'''import os

COUNTER = {'loads': 0}


class LocalRadiusComputer:
    def __init__(self, root, progress):
        if os.environ.get('STUB_LOAD_FAILS'):
            raise RuntimeError('no bank')
        COUNTER['loads'] += 1
        progress(stage='loading', message='load', progress=0.05)

    def compute(self, request, progress, time_limit_seconds=135):
        progress(stage='geometry', message='g', progress=0.5)
        if request.get('fail'):
            raise RuntimeError('boom')
        return {'status': 'completed', 'request': request, 'loads': COUNTER['loads'], 'elapsed_seconds': 0.0,
                'limit': time_limit_seconds}
'''
THREADPOOLCTL = r'''import contextlib


@contextlib.contextmanager
def threadpool_limits(limits=None):
    yield
'''


def stub_root(tmp_path: Path) -> Path:
    root = tmp_path / 'root'
    worker_files.plant(root, WORKER_SCRIPT, (ROOT / WORKER_SCRIPT).read_bytes())  # the real worker, as a module of the root
    (root / 'src/eeglayoutlab/workflows').mkdir(parents=True)
    (root / 'src/eeglayoutlab/workflows/__init__.py').write_text('', encoding='utf-8')
    (root / 'src/eeglayoutlab/workflows/local_radius_compute.py').write_text(STUB, encoding='utf-8')
    (root / 'src/eeglayoutlab/workflows/radius_search.py').write_text(STUB_COMPUTER, encoding='utf-8')
    (root / 'src/threadpoolctl.py').write_text(THREADPOOLCTL, encoding='utf-8')
    # The worker asks where its data packages are (slice 9) and which root the service named (slice 13): the real
    # modules, which are the standard library's alone.
    (root / 'src/eeglayoutlab/adapters').mkdir()
    (root / 'src/eeglayoutlab/adapters/__init__.py').write_text('', encoding='utf-8')
    for name in ('data_files.py', 'paths.py'):
        (root / 'src/eeglayoutlab/adapters' / name).write_bytes((ROOT / 'src/eeglayoutlab/adapters' / name).read_bytes())
    return root


def worker(root: Path, text: str, *args: str, **env: str) -> tuple[int, list[dict], str]:
    done = subprocess.run([sys.executable, *worker_files.command(root, WORKER_SCRIPT, *args)], input=text.encode(),
                          capture_output=True, timeout=60, cwd=root,
                          env=launch.environment(str(root), WORKER_SCRIPT, {**os.environ, **env}))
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


def test_both_modes_take_the_time_limit_off_the_request(tmp_path):
    """Batch 3: an input object may carry the run's ``time_limit_seconds``; the worker splits it off before it
    validates the request and hands it to ``compute``; a bad one is an invalid request (status 2)."""
    root = stub_root(tmp_path)
    payloads = [{'radius_mm': 35, 'time_limit_seconds': 300}, {'radius_mm': 40}]
    code, lines, _ = worker(root, ''.join(json.dumps(p) + '\n' for p in payloads), '--serve')
    results = [line['result'] for line in lines if line['type'] == 'result']
    assert code == 0 and [(r['request'], r['limit']) for r in results] == [({'radius_mm': 35}, 300), ({'radius_mm': 40}, 135)]
    code, lines, _ = worker(root, json.dumps(payloads[0]))
    assert code == 0 and (lines[-1]['result']['request'], lines[-1]['result']['limit']) == ({'radius_mm': 35}, 300)
    for bad in ('{"radius_mm": 35, "time_limit_seconds": 29}', '{"radius_mm": 35, "time_limit_seconds": true}'):
        code, lines, _ = worker(root, bad)
        assert code == 2 and lines[-1] == {'type': 'error', 'code': 'invalid_request', 'message': 'bad time limit'}
        code, lines, _ = worker(root, bad + '\n', '--serve')
        assert code == 2 and lines[-1] == {'type': 'error', 'code': 'invalid_request', 'message': 'bad time limit'}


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
    process = subprocess.Popen([sys.executable, *worker_files.command(root, WORKER_SCRIPT, '--serve')],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=root,
                               env=launch.environment(str(root), WORKER_SCRIPT, os.environ))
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
               "runpy.run_module(sys.argv[0], run_name='__main__', alter_sys=True)")

    def without_resource(text: str, *args: str) -> tuple[int, list[dict], str]:
        done = subprocess.run([sys.executable, '-u', '-c', blocked, launch.module(WORKER_SCRIPT), *args],
                              input=text.encode(), capture_output=True, timeout=60, cwd=root,
                              env=launch.environment(str(root), WORKER_SCRIPT, os.environ))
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
