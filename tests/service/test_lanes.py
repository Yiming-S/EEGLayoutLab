"""The two compute lanes (no Node counterpart): ``jobs.slot.lane_slots`` and the queue's dispatch over them.

The radius search computes in the ``search`` lane, the coordinate evaluation, the electrode editor and signal reception
in the ``evaluate`` lane, each lane one job at a time with its own permit and installation lock. A lane starts a job
while the other computes only when the available memory covers its job and what the other job has still to take
(``ExecutionSlot.required_memory_bytes``; at least ``CONCURRENT_MEMORY_BYTES``); a receipt overtakes only older
receipts whose lane is running something; with memory short, the order is Node's single FIFO.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Optional
import uuid

from eeglayoutlab.jobs.queue import INTERRUPTED_MESSAGE, WorkspaceQueue
from eeglayoutlab.jobs.records import RecordStore
from eeglayoutlab.jobs.slot import (
    CONCURRENT_MEMORY_BYTES, EVALUATE_LOCK_NAME, KIND_LANES, LOCK_NAME, ExecutionSlot, InstallationLock,
    execution_lock_path, lane_slots,
)

from .queue_support import KINDS, StubAdapter, Stubs, task_json

PLENTY = 64 << 30
SHORT = 1 << 30  # below CONCURRENT_MEMORY_BYTES, the least a second job needs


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
    records = RecordStore(str(tmp_path)).root  # the locks are in the records' directory
    assert search.lock.path == execution_lock_path(str(tmp_path)) == f'{records}/{LOCK_NAME}'
    assert evaluate.lock.path == f'{records}/{EVALUATE_LOCK_NAME}'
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
    from eeglayoutlab.jobs.slot import (
        EVALUATE_PEAK_BYTES, EVALUATE_TABLE_PEAK_BYTES, FORMAT_CONCURRENT_MEMORY_BYTES, UNKNOWN_PARTNER_MEMORY_BYTES,
    )

    assert UNKNOWN_PARTNER_MEMORY_BYTES == EVALUATE_PEAK_BYTES == 6 << 30  # the largest budget of an ordinary job
    memory = Memory(SHORT)
    slots = lane_slots(str(tmp_path), memory)
    elsewhere = InstallationLock(str(tmp_path))  # another workspace's search holds its lane's lock
    assert elsewhere.try_acquire()
    try:
        assert slots['search'].computing() and not slots['search'].busy
        assert slots['evaluate'].acquire('evaluate') is None and slots['evaluate'].squeezed
        # Nothing is known of that workspace's job (its kind, what its worker holds): its slot here reserves nothing,
        # and a budget is set aside for it. An evaluation that may solve (no table under this root) needs its own
        # 6 GiB and those 6: what does beside a job of this service does not do here.
        assert slots['search'].reserved_bytes() == 0
        assert slots['evaluate'].required_memory_bytes() == EVALUATE_PEAK_BYTES + UNKNOWN_PARTNER_MEMORY_BYTES
        memory.value = (12 << 30) - 1
        assert slots['evaluate'].acquire('evaluate') is None and slots['evaluate'].squeezed
        # A format conversion asks its own floor alone, as it always did beside another workspace's search.
        with slots['evaluate'].probe('coordinate-format'):
            assert slots['evaluate'].required_memory_bytes() == FORMAT_CONCURRENT_MEMORY_BYTES
            assert slots['evaluate'].available()
        memory.value = 12 << 30
        release = slots['evaluate'].acquire('evaluate')
        assert release is not None
        release()
        # A table-backed evaluation: the floor and the 6 GiB, the 8 GiB every second job needed before 1.1.0.
        table = lane_slots(str(tmp_path), memory, evaluate_peak=lambda: EVALUATE_TABLE_PEAK_BYTES)['evaluate']
        assert table.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + UNKNOWN_PARTNER_MEMORY_BYTES == 8 << 30
        memory.value = (8 << 30) - 1
        assert table.acquire('evaluate') is None and table.squeezed
        memory.value = 8 << 30
        release = table.acquire('evaluate')
        assert release is not None
        release()
    finally:
        elsewhere.release()
    memory.value = SHORT
    assert not slots['search'].computing() and slots['evaluate'].available()


def test_a_search_beside_another_workspace_s_evaluation_needs_what_every_second_job_needed_before(tmp_path):
    """The other direction, with the figure itself: a search beside an evaluation of another workspace needs the
    floor and what is set aside for a job nothing is known of, 2 + 6 = 8 GiB, as every second job did before 1.1.0. A
    search with a larger budget of its own needs that budget and the 6 GiB."""
    from eeglayoutlab.jobs.slot import SEARCH_PEAK_BYTES, UNKNOWN_PARTNER_MEMORY_BYTES

    memory = Memory((8 << 30) - 1)
    slots = lane_slots(str(tmp_path), memory)
    search, evaluate = slots['search'], slots['evaluate']
    elsewhere = InstallationLock(str(tmp_path), execution_lock_path(str(tmp_path), EVALUATE_LOCK_NAME))
    assert elsewhere.try_acquire()  # another workspace's evaluation holds its lane's lock
    try:
        assert evaluate.computing() and not evaluate.busy and evaluate.reserved_bytes() == 0
        assert search.effective_peak_bytes() == SEARCH_PEAK_BYTES and search.required_memory_bytes() == 8 << 30
        assert not search.available() and search.squeezed and not search.contended
        assert search.acquire('search') is None and search.squeezed
        # 11 design heads: 1024 + 410 x 11 = 5534 MiB of its own, and the 6 GiB.
        with search.probe('local-compute', {'request': {'design_head_ids': [f'ixi{n:03d}' for n in range(11)]}}):
            assert search.required_memory_bytes() == (5534 << 20) + UNKNOWN_PARTNER_MEMORY_BYTES
        memory.value = 8 << 30
        release = search.acquire('search')
        assert release is not None and not search.squeezed
        release()
    finally:
        elsewhere.release()
    memory.value = SHORT
    assert not evaluate.computing() and search.available()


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


def test_the_queue_asks_the_search_lane_about_the_search_it_would_start(tmp_path):
    """The queue gives the lane's slot the receipt it is about to start (``ExecutionSlot.probe``), so the budget is
    that search's own: beside a table-backed evaluation a search on Ernie starts on 4 GiB, and a shared-layout search
    of 11 heads (5.4 GiB of its own) waits in its place, nothing written, until 6.4 GiB are available."""
    from eeglayoutlab.jobs.slot import EVALUATE_TABLE_PEAK_BYTES, SCALP_TABLE_POINTER

    async def main() -> None:
        root, directory = tmp_path / 'root', tmp_path / 'queue'
        (root / SCALP_TABLE_POINTER).parent.mkdir(parents=True)
        (root / SCALP_TABLE_POINTER).write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')
        memory = Memory(4 << 30)
        slots = lane_slots(str(root), memory)
        stubs = Stubs(kinds=())
        for kind in KINDS:
            stubs.adapters[kind] = LaneAdapter(stubs, kind, slots[KIND_LANES[kind]])
        q = WorkspaceQueue(str(directory), stubs.adapters, slot=slots)
        shared = {'n': 2, 'design_head_ids': [f'ixi{number:03d}' for number in range(11)]}
        budget = (1024 + 410 * 11) << 20
        await q.submit('design-evaluation', {'n': 0})
        await q.submit('local-compute', {'n': 1})
        await ticks(q)
        # The floor (above the search's own 1.5 GiB) and the evaluation's 1 GiB: 3 GiB, so both run on 4 GiB.
        assert stubs.starts == ['design-evaluation:0', 'local-compute:1']
        assert slots['evaluate'].reserved_bytes() == EVALUATE_TABLE_PEAK_BYTES
        stubs.finish('local-compute')
        await q.submit('local-compute', shared)
        await ticks(q)
        before = (directory / 'queue.json').read_bytes()
        await ticks(q)
        assert stubs.starts == ['design-evaluation:0', 'local-compute:1'] and slots['search'].squeezed
        assert (directory / 'queue.json').read_bytes() == before
        assert [task['status'] for task in task_json(directory)['tasks']] == ['running', 'completed', 'queued']
        memory.value = budget + EVALUATE_TABLE_PEAK_BYTES - 1
        await ticks(q)
        assert len(stubs.starts) == 2 and slots['search'].squeezed
        memory.value += 1
        await ticks(q)
        assert stubs.starts[2:] == ['local-compute:2'] and not slots['search'].squeezed
        stubs.finish('local-compute')
        stubs.finish('design-evaluation')
        await ticks(q)
        assert [task['status'] for task in task_json(directory)['tasks']] == ['completed'] * 3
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


def test_lane_slots_reserve_what_the_other_job_has_not_taken_for_as_long_as_it_runs(tmp_path):
    from eeglayoutlab.jobs.slot import EVALUATE_PEAK_BYTES, SEARCH_PEAK_BYTES

    held_search: list[Optional[int]] = [0]
    held_eval: list[Optional[int]] = [0]
    memory = Memory(7 << 30)  # a 16 GB machine with 7 GiB available before either job holds anything
    slots = lane_slots(
        str(tmp_path),
        memory,
        held={'search': lambda: held_search[0], 'evaluate': lambda: held_eval[0]},
    )
    search, evaluate = slots['search'], slots['evaluate']
    assert search.peak_bytes == SEARCH_PEAK_BYTES and evaluate.peak_bytes == EVALUATE_PEAK_BYTES
    # No scalp-node table under this root: an evaluation may run a direct solve.
    assert (search.effective_peak_bytes(), evaluate.effective_peak_bytes()) == (SEARCH_PEAK_BYTES, EVALUATE_PEAK_BYTES)
    assert search.reserved_bytes() == 0 and evaluate.reserved_bytes() == 0  # no job, nothing reserved

    # 1. The evaluation starts and its worker holds nothing yet: a search needs the floor and the solve's whole
    #    budget, 2 + 6 = 8 GiB, and waits on 7 GiB.
    rel_eval = evaluate.acquire('eval-job')
    assert rel_eval is not None
    assert evaluate.reserved_bytes() == EVALUATE_PEAK_BYTES
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + EVALUATE_PEAK_BYTES
    assert not search.available() and search.squeezed
    assert search.acquire('search-job') is None and search.squeezed

    # The solve has taken 1 GiB (about where it is after 45 s) and the reading fell with it: 5 GiB of its budget is
    # still reserved, and no length of time ends that (a solve reaches its peak after a minute and a half).
    held_eval[0] = 1 << 30
    memory.value = 6 << 30
    assert evaluate.reserved_bytes() == EVALUATE_PEAK_BYTES - (1 << 30)
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + (5 << 30)
    assert search.acquire('search-job') is None and search.squeezed

    # At its peak (4 GiB held, 3 GiB available) 2 GiB of the budget is left: 2 + 2 = 4 GiB needed, still short.
    held_eval[0] = 4 << 30
    memory.value = 3 << 30
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + (2 << 30)
    assert search.acquire('search-job') is None and search.squeezed
    # A machine with 4 GiB still available at that point runs the search beside the solve.
    memory.value = 4 << 30
    rel_search = search.acquire('search-job')
    assert rel_search is not None and not search.squeezed
    rel_search()
    # A worker that holds more than its budget reserves nothing; one that cannot be read, its whole budget.
    held_eval[0] = 7 << 30
    assert evaluate.reserved_bytes() == 0 and search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES
    held_eval[0] = None
    assert evaluate.reserved_bytes() == EVALUATE_PEAK_BYTES
    rel_eval()
    assert evaluate.reserved_bytes() == 0

    # 2. The other order: the search starts and holds nothing yet: the evaluation needs its own 6 GiB and the
    #    search's 1.5 GiB.
    memory.value = 7 << 30
    rel_search = search.acquire('search-job')
    assert rel_search is not None
    assert search.reserved_bytes() == SEARCH_PEAK_BYTES
    assert evaluate.required_memory_bytes() == EVALUATE_PEAK_BYTES + SEARCH_PEAK_BYTES
    assert evaluate.acquire('eval-job') is None and evaluate.squeezed
    # The warm worker holds 0.75 GiB of its 1.5: the evaluation needs 6 + 0.75 GiB, to the byte.
    held_search[0] = 768 << 20
    memory.value = EVALUATE_PEAK_BYTES + (768 << 20) - 1
    assert evaluate.acquire('eval-job') is None and evaluate.squeezed
    memory.value += 1
    rel_eval = evaluate.acquire('eval-job')
    assert rel_eval is not None and not evaluate.squeezed
    rel_eval()
    rel_search()


def test_the_search_lane_s_budget_follows_the_kind_of_search(tmp_path):
    """A search on Ernie or on another head has one budget, a data prior adds a second scoring engine, and a shared
    layout has an engine for every design head: the lane reads the kind from the search it runs, is submitting or is
    asked about by the queue."""
    from types import SimpleNamespace

    from eeglayoutlab.jobs.slot import (
        EVALUATE_TABLE_PEAK_BYTES, SCALP_TABLE_POINTER, SEARCH_PEAK_BYTES, SEARCH_PRIOR_PEAK_BYTES,
        SHARED_SEARCH_BASE_BYTES, SHARED_SEARCH_HEAD_BYTES, search_peak_bytes,
    )

    from .compute_support import compute_root, serving

    plain = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 64}
    prior = {**plain, 'data_prior': {'region_gain': [1, 1, 1, 1, 1, 1, 1], 'rho': 0.5, 'length_mm': 20}}
    head = {**plain, 'head_id': 'ixi002'}

    def shared(count: int) -> dict:
        return {**plain, 'design_head_ids': [f'ixi{number:03d}' for number in range(count)]}

    def mib(count: int) -> int:
        return (1024 + 410 * count) << 20

    assert (SEARCH_PEAK_BYTES, SEARCH_PRIOR_PEAK_BYTES) == (3 << 29, 2 << 30)
    assert (SHARED_SEARCH_BASE_BYTES, SHARED_SEARCH_HEAD_BYTES) == (1 << 30, 410 << 20)
    assert search_peak_bytes() == SEARCH_PEAK_BYTES
    # The worker's memory in use, MiB by number of design heads, measured on 2026-12-24 with the allocator's cache of
    # large blocks off (macOS's footprint leaves out a block that is freed and used again, and such a search reads
    # every head through one): each budget is a quarter above it.
    measured = {2: 1461, 3: 1792, 4: 2116, 6: 2763, 8: 3437, 11: 4417}
    for count, peak in measured.items():
        assert search_peak_bytes(probing=('local-compute', shared(count))) == mib(count) >= int(1.25 * peak) << 20, count
    # A list of one head (the schema asks for two) is never below a single head's budget.
    expected = ((plain, SEARCH_PEAK_BYTES), (head, SEARCH_PEAK_BYTES), (prior, SEARCH_PRIOR_PEAK_BYTES),
                (shared(1), SEARCH_PEAK_BYTES), (shared(2), mib(2)), (shared(3), mib(3)), (shared(11), mib(11)),
                ({**plain, 'data_prior': None}, SEARCH_PEAK_BYTES), ({**plain, 'design_head_ids': []}, SEARCH_PEAK_BYTES),
                (None, SEARCH_PEAK_BYTES), ('not a request', SEARCH_PEAK_BYTES))
    for request, budget in expected:
        # The queue asks with the stored request before it prepares the task, and with the prepared one after.
        assert search_peak_bytes(probing=('local-compute', {'request': request})) == budget, request
        assert search_peak_bytes(probing=('local-compute', {'request': request, 'key': 'k', 'ctx': {}})) == budget
        if request is not None:
            assert search_peak_bytes(probing=('local-compute', request)) == budget, request

    # The job the service runs or is submitting comes before the queue's question.
    radius = SimpleNamespace(active=None, _submitting_request=prior)
    assert search_peak_bytes(radius=radius, probing=('local-compute', shared(11))) == SEARCH_PRIOR_PEAK_BYTES
    radius.active = SimpleNamespace(request=shared(4))
    assert search_peak_bytes(radius=radius) == mib(4)
    radius.active = radius._submitting_request = None
    assert search_peak_bytes(radius=radius) == SEARCH_PEAK_BYTES
    assert search_peak_bytes(radius=radius, probing=('local-compute', {'request': shared(11)})) == mib(11)

    # Slots built without a service answer the queue's question too.
    slots = lane_slots(str(tmp_path), Memory(PLENTY))
    with slots['search'].probe('local-compute', {'request': shared(11)}):
        assert slots['search'].effective_peak_bytes() == mib(11)
    assert slots['search'].effective_peak_bytes() == SEARCH_PEAK_BYTES

    # The service: its search lane reads the search service's job, and the evaluation lane reserves against it.
    root = tmp_path / 'root'
    compute_root(root)
    (root / SCALP_TABLE_POINTER).parent.mkdir(parents=True, exist_ok=True)
    (root / SCALP_TABLE_POINTER).write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    available = [5 << 30]
    with serving(root, workspace, memory=lambda: available[0]) as (app, _):
        search, evaluate = app.compute.slots['search'], app.compute.slots['evaluate']
        release = evaluate.acquire('table-evaluation')  # no worker yet: its whole 1 GiB is reserved
        assert release is not None and evaluate.reserved_bytes() == EVALUATE_TABLE_PEAK_BYTES
        with search.probe('local-compute', {'request': shared(11)}):
            # 5.4 GiB of its own and the evaluation's 1 GiB: 5 GiB is short.
            assert search.required_memory_bytes() == mib(11) + EVALUATE_TABLE_PEAK_BYTES
            assert not search.available() and search.squeezed
        with search.probe('local-compute', {'request': plain}):
            # The floor (above the search's own 1.5 GiB) and the evaluation's 1 GiB: 3 GiB.
            assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + EVALUATE_TABLE_PEAK_BYTES
            assert search.available() and not search.squeezed
        release()
        # A shared-layout search runs: an evaluation must leave it what it has not taken yet.
        app.compute.radius.active = SimpleNamespace(pid=None, request=shared(11))
        try:
            release = search.acquire('shared-search')
            assert release is not None and search.reserved_bytes() == mib(11)
            assert evaluate.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + mib(11)
            assert not evaluate.available() and evaluate.squeezed
            available[0] = CONCURRENT_MEMORY_BYTES + mib(11)
            assert evaluate.available() and not evaluate.squeezed
            release()
        finally:
            app.compute.radius.active = None


def test_no_length_of_time_ends_a_reservation(tmp_path, monkeypatch):
    """The 45 s window is gone: what a job has not taken of its budget stays reserved until it gives its permit
    back, whatever a clock says (a direct solve reaches its peak 85 to 95 s after its start, an 11-head search after
    about 50 s), and neither the slot nor ``lane_slots`` takes a clock."""
    import inspect
    import time

    from eeglayoutlab.jobs import slot as slot_module
    from eeglayoutlab.jobs.slot import EVALUATE_PEAK_BYTES

    assert not hasattr(slot_module, 'RAMP_SECONDS')
    for built in (ExecutionSlot, lane_slots):
        assert not {'clock', 'ramp_seconds'} & set(inspect.signature(built).parameters), built
    # The module needs no clock, so it holds none: a clock bound when it is imported would not be moved below.
    clocks = [value for value in vars(time).values() if callable(value)]
    assert not [name for name, value in vars(slot_module).items()
                if value is time or any(value is clock for clock in clocks)]
    memory = Memory(6 << 30)
    slots = lane_slots(str(tmp_path), memory, held={'evaluate': lambda: 1 << 30})
    search, evaluate = slots['search'], slots['evaluate']
    release = evaluate.acquire('direct-solve')  # no table under this root: 6 GiB, of which the worker holds 1
    assert release is not None and evaluate.reserved_bytes() == EVALUATE_PEAK_BYTES - (1 << 30)
    assert search.acquire('search') is None and search.squeezed  # 2 + 5 = 7 GiB needed, 6 available
    # A day later by every clock of the process: the same 5 GiB are reserved, and the search still waits.
    with monkeypatch.context() as later:
        for name in ('monotonic', 'time', 'perf_counter'):
            later.setattr(time, name, lambda read=getattr(time, name): read() + 86400.0)
        reserved, required = evaluate.reserved_bytes(), search.required_memory_bytes()
        refused = search.acquire('search') is None and search.squeezed
    assert reserved == EVALUATE_PEAK_BYTES - (1 << 30) and required == CONCURRENT_MEMORY_BYTES + (5 << 30) and refused
    # Only the permit's return ends it.
    release()
    assert evaluate.reserved_bytes() == 0
    started = search.acquire('search')
    assert started is not None and not search.squeezed
    started()


def test_statm_gives_the_pages_no_file_backs():
    """Linux: what a worker holds is its resident pages less the file-backed ones. A head's memory-mapped table
    (1.1 to 1.4 GB each, eleven of them in a shared-layout search) is resident and still available memory, so
    counting it as held would end a search's reservation while its engines are still being built."""
    from eeglayoutlab.jobs.slot import _statm_held

    assert _statm_held('2000 600 250 1 0 400 0\n', 4096) == 350 * 4096
    assert _statm_held('2800000 2700000 2600000 1 0 90000 0', 4096) == 100000 * 4096  # mostly mapped tables
    assert _statm_held('2000 600 600 1 0 400 0', 4096) is None and _statm_held('2000 600 700', 4096) is None
    assert _statm_held('2000 600', 4096) is None and _statm_held('', 4096) is None


def test_process_rss_on_linux_is_the_resident_pages_less_the_file_backed_ones(monkeypatch):
    """``process_rss`` off macOS reads ``/proc/<pid>/statm`` and gives ``_statm_held`` of it (resident less shared,
    in bytes): the reading itself, on any system. A process whose file cannot be read holds nothing known."""
    import io
    import os
    import sys

    from eeglayoutlab.jobs import slot as slot_module

    opened: list[tuple] = []

    def fake_open(path: str, *arguments: Any, **options: Any):
        opened.append((path, options.get('encoding')))
        if path != '/proc/4321/statm':
            raise FileNotFoundError(2, 'No such file or directory', path)
        return io.StringIO('2800000 2700000 2600000 1 0 90000 0\n')  # mapped tables; 100000 pages of its own

    with monkeypatch.context() as linux:
        linux.setattr(sys, 'platform', 'linux')
        linux.setattr(slot_module, 'open', fake_open, raising=False)  # the name process_rss looks up
        held, unreadable = slot_module.process_rss(4321), slot_module.process_rss(4322)
    assert held == 100000 * int(os.sysconf('SC_PAGE_SIZE')) and unreadable is None
    assert opened == [('/proc/4321/statm', 'ascii'), ('/proc/4322/statm', 'ascii')]


def test_process_rss_and_compute_host_live_worker_footprint_wiring(tmp_path, monkeypatch):
    import os
    import sys

    from eeglayoutlab.jobs.slot import EVALUATE_PEAK_BYTES, SEARCH_PEAK_BYTES, process_rss

    from .compute_support import compute_root, serving

    rss = process_rss(os.getpid())
    if sys.platform in ('darwin', 'linux'):
        assert isinstance(rss, int) and rss > (1 << 20)
    for invalid in (None, 0, -5, True, False, '123', 999_999_999):
        assert process_rss(invalid) is None

    root = tmp_path / 'root'
    compute_root(root)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    with serving(root, workspace) as (app, _):
        search = app.compute.slots['search']
        evaluate = app.compute.slots['evaluate']
        assert search.peak_bytes == SEARCH_PEAK_BYTES
        assert evaluate.peak_bytes == EVALUATE_PEAK_BYTES
        assert search.held_bytes() is None and evaluate.held_bytes() is None

        monkeypatch.setattr(app.compute.radius, 'active_pid', lambda: os.getpid())
        monkeypatch.setattr(app.compute.reception, 'active_pid', lambda: os.getpid())
        if sys.platform in ('darwin', 'linux'):
            assert (search.held_bytes() or 0) > (1 << 20)
            assert (evaluate.held_bytes() or 0) > (1 << 20)


def test_scalp_node_table_lowers_the_evaluation_budget_and_a_direct_solve_keeps_the_larger_one(tmp_path):
    from types import SimpleNamespace

    from eeglayoutlab.jobs.slot import (
        EVALUATE_PEAK_BYTES, EVALUATE_TABLE_PEAK_BYTES, SCALP_TABLE_POINTER, SEARCH_PEAK_BYTES, evaluate_peak_bytes,
    )

    from .compute_support import compute_root, serving

    table_ptr = tmp_path / SCALP_TABLE_POINTER
    table_ptr.parent.mkdir(parents=True, exist_ok=True)
    table_ptr.write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')

    memory = Memory(3 << 30)  # an 8 GB machine with 3 GiB available
    slots = lane_slots(str(tmp_path), memory)
    search, evaluate = slots['search'], slots['evaluate']
    assert evaluate.effective_peak_bytes() == EVALUATE_TABLE_PEAK_BYTES
    assert (EVALUATE_TABLE_PEAK_BYTES, EVALUATE_PEAK_BYTES, CONCURRENT_MEMORY_BYTES) == (1 << 30, 6 << 30, 2 << 30)

    # 1. A table-backed evaluation starts first (1 GiB reserved): a search needs 2 + 1 = 3 GiB and runs beside it.
    rel_eval = evaluate.acquire('table-eval')
    assert rel_eval is not None
    assert evaluate.reserved_bytes() == EVALUATE_TABLE_PEAK_BYTES
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + EVALUATE_TABLE_PEAK_BYTES == 3 << 30
    rel_search = search.acquire('radius-search')
    assert rel_search is not None and not search.squeezed
    rel_search()
    rel_eval()

    # 2. A search starts first (1.5 GiB reserved): the evaluation needs max(2, 1) + 1.5 = 3.5 GiB; it waits on 3 GiB.
    rel_search = search.acquire('radius-search')
    assert rel_search is not None
    assert evaluate.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + SEARCH_PEAK_BYTES
    assert evaluate.acquire('table-eval') is None and evaluate.squeezed
    memory.value = CONCURRENT_MEMORY_BYTES + SEARCH_PEAK_BYTES
    rel_eval = evaluate.acquire('table-eval')
    assert rel_eval is not None and not evaluate.squeezed
    rel_eval()
    rel_search()

    # 3. Workflow-specific classification with and without current_scalp_node_table.json.
    no_table_root = tmp_path / 'no_table'
    no_table_root.mkdir()
    assert evaluate_peak_bytes(str(no_table_root)) == EVALUATE_PEAK_BYTES
    assert evaluate_peak_bytes(str(no_table_root), probing=('electrode-editor', {'action': 'evaluate'})) == EVALUATE_TABLE_PEAK_BYTES
    assert evaluate_peak_bytes(str(no_table_root), probing=('design-evaluation', {'action': 'perturb'})) == EVALUATE_TABLE_PEAK_BYTES
    assert evaluate_peak_bytes(str(no_table_root), probing=('design-evaluation', {'action': 'evaluate', 'head_id': 'ixi002'})) == EVALUATE_TABLE_PEAK_BYTES
    assert evaluate_peak_bytes(str(no_table_root), probing=('design-evaluation', {'action': 'evaluate'})) == EVALUATE_PEAK_BYTES
    assert evaluate_peak_bytes(str(no_table_root), probing=('source-reception', {'record_id': 'a' * 64})) == EVALUATE_TABLE_PEAK_BYTES
    assert evaluate_peak_bytes(
        str(no_table_root),
        probing=('source-reception', {'request': {'mode': 'single_source'}, 'ctx': {'record': {'dataset_id': 'cache'}}}),
    ) == EVALUATE_TABLE_PEAK_BYTES
    # A request that selects a plugin runs code whose memory nothing bounds: the larger budget, table or not, as
    # the queue asks (the stored request) and as the service submits it (the prepared one).
    assert evaluate_peak_bytes(str(tmp_path), probing=('design-evaluation', {'action': 'evaluate'})) == EVALUATE_TABLE_PEAK_BYTES
    for selection in ({'noise_model': {'kind': 'plugin', 'id': 'example.noise', 'options': {}}},
                      {'extension_metrics': [{'id': 'example.metric', 'options': {}}]}):
        chosen = {'action': 'evaluate', **selection}
        assert evaluate_peak_bytes(str(tmp_path), probing=('design-evaluation', chosen)) == EVALUATE_PEAK_BYTES
        assert evaluate_peak_bytes(
            str(tmp_path), probing=('design-evaluation', {'request': chosen, 'key': 'k', 'ctx': {}})) == EVALUATE_PEAK_BYTES
    assert evaluate_peak_bytes(str(tmp_path), probing=(
        'design-evaluation', {'action': 'evaluate', 'noise_model': {'kind': 'spatial', 'length_mm': 20}})) == EVALUATE_TABLE_PEAK_BYTES

    # 4. A direct_fem design_evaluation record in reception v2 keeps the solve's budget even when the table exists.
    direct_fem_ctx = {
        'record': {'dataset_id': 'design_evaluation', 'provenance': {'forward_mode': 'direct_fem'}},
    }
    table_fem_ctx = {
        'record': {'dataset_id': 'design_evaluation', 'provenance': {'forward_mode': 'scalp_node_table'}},
    }
    assert evaluate_peak_bytes(
        str(tmp_path),
        probing=('source-reception', {'request': {'mode': 'single_source'}, 'ctx': table_fem_ctx}),
    ) == EVALUATE_TABLE_PEAK_BYTES
    assert evaluate_peak_bytes(
        str(tmp_path),
        probing=('source-reception', {'request': {'mode': 'single_source'}, 'ctx': direct_fem_ctx}),
    ) == EVALUATE_PEAK_BYTES

    # Verify ComputeHost wires live active/submitting/probing peak_fn end-to-end.
    host_root = tmp_path / 'host_root'
    compute_root(host_root)
    (host_root / SCALP_TABLE_POINTER).parent.mkdir(parents=True, exist_ok=True)
    (host_root / SCALP_TABLE_POINTER).write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')
    workspace = tmp_path / 'host_ws'
    workspace.mkdir()
    with serving(host_root, workspace, memory=lambda: 7 << 30) as (app, _):
        host_search = app.compute.slots['search']
        host_eval = app.compute.slots['evaluate']
        assert host_eval.effective_peak_bytes() == EVALUATE_TABLE_PEAK_BYTES
        rel_s = host_search.acquire('s')
        assert rel_s is not None and host_search.reserved_bytes() == SEARCH_PEAK_BYTES
        with host_eval.probe('source-reception', {'request': {'mode': 'single_source'}, 'ctx': direct_fem_ctx}):
            # 6 GiB of its own and the search's 1.5 GiB: 7 GiB is short.
            assert host_eval.effective_peak_bytes() == EVALUATE_PEAK_BYTES
            assert host_eval.required_memory_bytes() == EVALUATE_PEAK_BYTES + SEARCH_PEAK_BYTES
            assert not host_eval.available() and host_eval.squeezed
        with host_eval.probe('source-reception', {'request': {'mode': 'single_source'}, 'ctx': table_fem_ctx}):
            assert host_eval.effective_peak_bytes() == EVALUATE_TABLE_PEAK_BYTES
            assert host_eval.available() and not host_eval.squeezed
        rel_s()

        # Also check reverse direction when direct_fem reception is active in evaluate lane: 2 + 6 = 8 GiB.
        app.compute.reception.active = SimpleNamespace(pid=None, request={'mode': 'single_source'}, ctx=direct_fem_ctx)
        try:
            rel_e = host_eval.acquire('direct-fem-reception')
            assert rel_e is not None
            assert host_eval.reserved_bytes() == EVALUATE_PEAK_BYTES
            assert host_search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + EVALUATE_PEAK_BYTES
            assert not host_search.available() and host_search.squeezed
            rel_e()
        finally:
            app.compute.reception.active = None


def test_coordinate_format_uses_lightweight_memory_budget_alongside_search(tmp_path: Path):
    from eeglayoutlab.jobs.slot import (
        FORMAT_CONCURRENT_MEMORY_BYTES, FORMAT_PEAK_BYTES, SCALP_TABLE_POINTER, SEARCH_PEAK_BYTES,
    )
    from .compute_support import compute_root, serving

    root = tmp_path / 'fmt_root'
    compute_root(root)
    (root / SCALP_TABLE_POINTER).parent.mkdir(parents=True, exist_ok=True)
    (root / SCALP_TABLE_POINTER).write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')
    workspace = tmp_path / 'fmt_ws'
    workspace.mkdir()
    avail = [3 << 30]
    held: list[Optional[int]] = [None]
    slots = lane_slots(str(root), lambda: avail[0], held={'search': lambda: held[0]})
    with serving(root, workspace, memory=lambda: avail[0]) as (app, _):
        # Wire the service's evaluate peak_fn onto lane_slots whose search worker this test controls.
        slots['evaluate'].peak_fn = app.compute.slots['evaluate'].peak_fn
        search, evaluate = slots['search'], slots['evaluate']

        rel_s = search.acquire('search-job')
        assert rel_s is not None
        assert search.reserved_bytes() == SEARCH_PEAK_BYTES
        # A table-backed evaluation requires 2 GiB + 1.5 GiB = 3.5 GiB, so 3 GiB is squeezed.
        assert evaluate.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + SEARCH_PEAK_BYTES
        assert not evaluate.available() and evaluate.squeezed

        # A format conversion requires only 1.5 GiB + 1.5 GiB = 3 GiB beside a search whose worker holds nothing yet.
        with evaluate.probe('coordinate-format'):
            assert evaluate.effective_peak_bytes() == FORMAT_PEAK_BYTES
            assert evaluate.required_memory_bytes() == FORMAT_CONCURRENT_MEMORY_BYTES + SEARCH_PEAK_BYTES
            assert evaluate.available() and not evaluate.squeezed
        rel_fmt = evaluate.acquire(('coordinate-format', object()))
        assert rel_fmt is not None
        assert evaluate.effective_peak_bytes() == FORMAT_PEAK_BYTES
        assert evaluate.reserved_bytes() == FORMAT_PEAK_BYTES
        rel_fmt()

        # One byte below 3 GiB is still squeezed.
        avail[0] = (3 << 30) - 1
        with evaluate.probe('coordinate-format'):
            assert not evaluate.available() and evaluate.squeezed

        # Once the search's worker has loaded (0.75 GiB of its 1.5) a conversion needs 1.5 + 0.75 = 2.25 GiB, and
        # that for as long as the search runs (the development version before this rule asked 1.5 GiB once the
        # search's first 45 s were over; 1.0.0 asked 8 GiB).
        held[0] = 768 << 20
        assert search.reserved_bytes() == SEARCH_PEAK_BYTES - (768 << 20)
        avail[0] = FORMAT_CONCURRENT_MEMORY_BYTES + (768 << 20)
        with evaluate.probe('coordinate-format'):
            assert evaluate.required_memory_bytes() == avail[0] == 2304 << 20
            assert evaluate.available() and not evaluate.squeezed
        avail[0] -= 1
        with evaluate.probe('coordinate-format'):
            assert not evaluate.available() and evaluate.squeezed
        # Only a worker that holds its whole budget leaves the conversion its own floor.
        held[0] = SEARCH_PEAK_BYTES
        assert search.reserved_bytes() == 0
        avail[0] = FORMAT_CONCURRENT_MEMORY_BYTES
        with evaluate.probe('coordinate-format'):
            assert evaluate.available() and not evaluate.squeezed
        avail[0] -= 1
        with evaluate.probe('coordinate-format'):
            assert not evaluate.available() and evaluate.squeezed
        rel_s()
