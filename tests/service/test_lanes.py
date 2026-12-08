"""The two compute lanes (no Node counterpart): ``jobs.slot.lane_slots`` and the queue's dispatch over them.

The radius search computes in the ``search`` lane, the coordinate evaluation, the electrode editor and signal reception
in the ``evaluate`` lane, each lane one job at a time with its own permit and installation lock. A lane starts a job
while the other computes only with ``CONCURRENT_MEMORY_BYTES`` available; a receipt overtakes only older receipts
whose lane is running something; with memory short, the order is Node's single FIFO.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Optional
import uuid

from eeglayoutlab.jobs.queue import INTERRUPTED_MESSAGE, WorkspaceQueue
from eeglayoutlab.jobs.slot import (
    CONCURRENT_MEMORY_BYTES, EVALUATE_LOCK_NAME, KIND_LANES, LOCK_NAME, ExecutionSlot, InstallationLock,
    execution_lock_path, lane_slots,
)

from .queue_support import KINDS, StubAdapter, Stubs, task_json

PLENTY = 64 << 30
SHORT = 4 << 30


def run(coroutine) -> Any:
    return asyncio.run(coroutine)


class Memory:
    """The available memory the slots read; ``None`` is unknown."""

    def __init__(self, value: Optional[int]):
        self.value = value

    def __call__(self) -> Optional[int]:
        return self.value


def pair(memory: Callable[[], Optional[int]]) -> dict[str, ExecutionSlot]:
    """Two partnered lane slots without installation locks."""
    search, evaluate = ExecutionSlot(memory=memory), ExecutionSlot(memory=memory)
    search.partner, evaluate.partner = evaluate, search
    return {'search': search, 'evaluate': evaluate}


# --- The permit ---------------------------------------------------------------------------------------------------

def test_every_kind_has_a_lane():
    assert set(KIND_LANES) == set(KINDS)
    assert KIND_LANES['local-compute'] == 'search' and {KIND_LANES[kind] for kind in KINDS} == {'search', 'evaluate'}


def test_lane_slots_are_partners_each_with_its_installation_lock(tmp_path):
    slots = lane_slots(str(tmp_path), Memory(PLENTY))
    search, evaluate = slots['search'], slots['evaluate']
    assert list(slots) == ['search', 'evaluate'] and (search.partner, evaluate.partner) == (evaluate, search)
    assert search.lock.path == execution_lock_path(str(tmp_path)) == str(tmp_path / 'results/v2' / LOCK_NAME)
    assert evaluate.lock.path == str(tmp_path / 'results/v2' / EVALUATE_LOCK_NAME)
    first = search.acquire('search')
    second = evaluate.acquire('evaluate')
    assert first is not None and second is not None and not (search.squeezed or evaluate.squeezed)
    # Each lane is still one job at a time across the installation: another workspace's slot waits for its lane.
    other = lane_slots(str(tmp_path), Memory(PLENTY))
    assert other['search'].acquire('x') is None and other['search'].contended
    assert other['evaluate'].acquire('x') is None and other['evaluate'].contended
    first()
    second()
    assert other['search'].available() and other['evaluate'].available()


def test_a_lane_waits_while_the_other_computes_and_memory_is_short():
    memory = Memory(SHORT)
    slots = pair(memory)
    search, evaluate = slots['search'], slots['evaluate']
    release = search.acquire('search')
    assert release is not None
    assert not evaluate.available() and evaluate.squeezed and not evaluate.contended
    assert evaluate.acquire('evaluate') is None and evaluate.squeezed
    memory.value = None  # unknown counts as short
    assert evaluate.acquire('evaluate') is None
    memory.value = CONCURRENT_MEMORY_BYTES
    assert evaluate.available() and not evaluate.squeezed
    second = evaluate.acquire('evaluate')
    assert second is not None
    second()
    memory.value = 0
    release()  # the other lane idle: memory does not matter
    assert evaluate.available() and not evaluate.squeezed
    assert evaluate.acquire('evaluate') is not None


def test_the_other_lane_computing_in_another_workspace_counts(tmp_path):
    memory = Memory(SHORT)
    slots = lane_slots(str(tmp_path), memory)
    elsewhere = InstallationLock(str(tmp_path))  # another workspace's search holds its lane's lock
    assert elsewhere.try_acquire()
    try:
        assert slots['search'].computing() and not slots['search'].busy
        assert slots['evaluate'].acquire('evaluate') is None and slots['evaluate'].squeezed
        memory.value = PLENTY
        release = slots['evaluate'].acquire('evaluate')
        assert release is not None
        release()
    finally:
        elsewhere.release()
    memory.value = SHORT
    assert not slots['search'].computing() and slots['evaluate'].available()


def test_a_slot_without_a_partner_ignores_memory():
    slot = ExecutionSlot(memory=Memory(0))
    assert slot.available() and slot.acquire('job') is not None and not slot.squeezed


# --- The queue ----------------------------------------------------------------------------------------------------

class LaneAdapter(StubAdapter):
    """A kind whose ``start`` takes its lane's permit and whose finish releases it."""

    def __init__(self, stubs: Stubs, kind: str, slot: ExecutionSlot):
        super().__init__(stubs, kind)
        self.slot = slot
        self.releases: dict[str, Callable[[], None]] = {}

    async def start(self, prepared: dict) -> dict:
        release = self.slot.acquire(prepared['request']['n'])
        if release is None:
            return {'busy': True, 'maintenance': self.slot.paused}
        started = await super().start(prepared)
        self.releases[started['job']['id']] = release
        return started

    def finish(self, status: Optional[str] = None, **members: Any) -> dict:
        job = self.running()
        release = self.releases.pop(job['id'])
        finished = super().finish(status, **members)
        release()
        return finished


def lanes(directory: Path, memory: Memory, **options: Any) -> tuple[WorkspaceQueue, Stubs, dict[str, ExecutionSlot]]:
    slots = pair(memory)
    stubs = Stubs(kinds=())
    for kind in KINDS:
        stubs.adapters[kind] = LaneAdapter(stubs, kind, slots[KIND_LANES[kind]])
    return WorkspaceQueue(str(directory), stubs.adapters, slot=slots, **options), stubs, slots


async def submit(queue: WorkspaceQueue, kind: str, n: int) -> str:
    return (await queue.submit(kind, {'n': n}))['job']['id']


async def ticks(queue: WorkspaceQueue, count: int = 3) -> None:
    for _ in range(count):
        await queue.tick()


def test_a_search_and_an_evaluation_run_together_and_each_lane_keeps_its_order(tmp_path):
    async def main() -> None:
        q, f, slots = lanes(tmp_path, Memory(PLENTY))
        ids = [await submit(q, kind, n) for n, kind in enumerate(
            ['design-evaluation', 'source-reception', 'local-compute', 'local-compute', 'electrode-editor'])]
        await ticks(q)
        # The search overtakes the reception, whose lane is running the evaluation; the second search does not
        # overtake the first.
        assert f.starts == ['design-evaluation:0', 'local-compute:2']
        assert slots['search'].busy and slots['evaluate'].busy and not slots['evaluate'].squeezed
        stats = await q.stats()
        assert (stats['running_tasks'], stats['queued_tasks']) == (2, 3)
        views = [await q.view(q.own(id)) for id in ids]
        assert [(view['status'], view['queue_position']) for view in views] == [
            ('running', 0), ('queued', 1), ('running', 0), ('queued', 1), ('queued', 2)]
        assert q.running_ids == {'evaluate': ids[0], 'search': ids[2]} and q.active_id == ids[0]
        assert [task['status'] for task in task_json(tmp_path)['tasks']] == [
            'running', 'queued', 'running', 'queued', 'queued']
        f.finish('local-compute')
        await ticks(q)
        assert f.starts[2:] == ['local-compute:3']
        f.finish('design-evaluation')
        await ticks(q)
        assert f.starts[3:] == ['source-reception:1']
        f.finish('source-reception')
        f.finish('local-compute')
        await ticks(q)
        assert f.starts[4:] == ['electrode-editor:4']
        f.finish('electrode-editor')
        await ticks(q)
        assert [task['status'] for task in task_json(tmp_path)['tasks']] == ['completed'] * 5
        assert (await q.stats())['running_tasks'] == 0 and q.running_ids == {}
        q.dispose()
    run(main())


def test_with_memory_short_one_job_runs_at_a_time_in_fifo_order(tmp_path):
    async def main() -> None:
        q, f, slots = lanes(tmp_path, Memory(SHORT))
        for n, kind in enumerate(['design-evaluation', 'local-compute', 'electrode-editor', 'local-compute']):
            await submit(q, kind, n)
        await ticks(q)
        assert f.starts == ['design-evaluation:0']
        before = (tmp_path / 'queue.json').read_bytes()
        await ticks(q)
        # The search waits for memory as for another workspace's lock: nothing is prepared or written.
        assert slots['search'].squeezed and (tmp_path / 'queue.json').read_bytes() == before
        assert (await q.stats())['running_tasks'] == 1
        for kind, expected in (('design-evaluation', 'local-compute:1'), ('local-compute', 'electrode-editor:2'),
                               ('electrode-editor', 'local-compute:3')):
            f.finish(kind)
            await ticks(q)
            assert f.starts[-1] == expected and (await q.stats())['running_tasks'] == 1
        f.finish('local-compute')
        await ticks(q)
        assert [task['status'] for task in task_json(tmp_path)['tasks']] == ['completed'] * 4
        q.dispose()
    run(main())


def test_memory_freed_lets_the_waiting_lane_start(tmp_path):
    async def main() -> None:
        memory = Memory(SHORT)
        q, f, _ = lanes(tmp_path, memory)
        await submit(q, 'local-compute', 0)
        await submit(q, 'design-evaluation', 1)
        await ticks(q)
        assert f.starts == ['local-compute:0']
        memory.value = PLENTY
        await ticks(q)
        assert f.starts == ['local-compute:0', 'design-evaluation:1']
        q.dispose()
    run(main())


def test_a_restart_interrupts_both_running_receipts(tmp_path):
    async def main() -> None:
        q, f, _ = lanes(tmp_path, Memory(PLENTY))
        ids = [await submit(q, kind, n) for n, kind in enumerate(['local-compute', 'design-evaluation'])]
        await ticks(q)
        assert len(f.starts) == 2
        q.dispose()
        again, _, _ = lanes(tmp_path, Memory(PLENTY))
        tasks = {task['id']: task for task in task_json(tmp_path)['tasks']}
        assert [(tasks[id]['status'], tasks[id]['message']) for id in ids] == [('failed', INTERRUPTED_MESSAGE)] * 2
        again.dispose()
    run(main())


def test_cache_only_pauses_both_lanes(tmp_path):
    q, _, slots = lanes(tmp_path, Memory(PLENTY), cache_only=True)
    assert all(slot.paused for slot in slots.values())
    q.dispose()


def test_the_lane_of_each_kind_follows_the_map_given(tmp_path):
    slots = pair(Memory(PLENTY))
    stubs = Stubs()
    queue = WorkspaceQueue(str(tmp_path / 'a'), stubs.adapters, slot=slots, lanes={'local-compute': 'evaluate'})
    assert [queue.lane(kind) for kind in KINDS] == ['evaluate', 'search', 'search', 'search']
    queue.dispose()
    single = WorkspaceQueue(str(tmp_path / 'b'), stubs.adapters, slot=ExecutionSlot())
    assert {single.lane(kind) for kind in KINDS} == {'all'} and list(single.slots) == ['all']
    single.dispose()
