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
from eeglayoutlab.jobs.records import RecordStore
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


def test_lane_slots_reserve_unallocated_startup_peak_and_discount_held_rss(tmp_path):
    from eeglayoutlab.jobs.slot import EVALUATE_PEAK_BYTES, RAMP_SECONDS, SEARCH_PEAK_BYTES

    now = [100.0]
    held_search = [0]
    held_eval = [0]
    memory = Memory(11 << 30)  # 16 GiB machine with ~11 GiB free before jobs allocate buffers
    slots = lane_slots(
        str(tmp_path),
        memory,
        held={'search': lambda: held_search[0], 'evaluate': lambda: held_eval[0]},
        clock=lambda: now[0],
    )
    search, evaluate = slots['search'], slots['evaluate']
    assert search.peak_bytes == SEARCH_PEAK_BYTES and evaluate.peak_bytes == EVALUATE_PEAK_BYTES

    # 1. evaluate starts at t=0 (held=0): search requires 8 GiB + 9.5 GiB = 17.5 GiB during ramp -> squeezed on 11 GiB.
    rel_eval = evaluate.acquire('eval-job')
    assert rel_eval is not None
    assert evaluate.reserved_bytes() == EVALUATE_PEAK_BYTES
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + EVALUATE_PEAK_BYTES
    assert not search.available() and search.squeezed
    assert search.acquire('search-job') is None and search.squeezed

    # As evaluate allocates 6 GiB physical footprint, OS available drops by 6 GiB (11 -> 5 GiB) and reserved drops to 3.5 GiB.
    held_eval[0] = 6 << 30
    memory.value = 5 << 30
    assert evaluate.reserved_bytes() == EVALUATE_PEAK_BYTES - (6 << 30)
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + (EVALUATE_PEAK_BYTES - (6 << 30))
    assert search.acquire('search-job') is None and search.squeezed

    # On a 32 GiB machine that still has 12 GiB free after evaluate allocated 6 GiB (>= 11.5 GiB required), search runs.
    memory.value = 12 << 30
    rel_search = search.acquire('search-job')
    assert rel_search is not None and not search.squeezed
    rel_search()

    # Once RAMP_SECONDS elapse, startup reservation expires and only real OS available memory (>= 8 GiB) is required.
    memory.value = 8 << 30
    assert search.acquire('search-job') is None
    now[0] += RAMP_SECONDS
    assert evaluate.reserved_bytes() == 0
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES
    rel_search = search.acquire('search-job')
    assert rel_search is not None
    rel_search()
    rel_eval()
    assert evaluate.reserved_bytes() == 0

    # 2. Reverse order: search starts at t=0 (held=0): evaluate requires 9.5 GiB + 3 GiB = 12.5 GiB during ramp.
    held_search[0] = 0
    memory.value = 11 << 30
    rel_search = search.acquire('search-job')
    assert rel_search is not None
    assert search.reserved_bytes() == SEARCH_PEAK_BYTES
    assert evaluate.required_memory_bytes() == EVALUATE_PEAK_BYTES + SEARCH_PEAK_BYTES
    assert evaluate.acquire('eval-job') is None and evaluate.squeezed

    # After search finishes ramping and 10 GiB remains free (>= 9.5 GiB evaluate peak), evaluate can launch.
    now[0] += RAMP_SECONDS
    memory.value = 10 << 30
    assert search.reserved_bytes() == 0
    assert evaluate.required_memory_bytes() == EVALUATE_PEAK_BYTES
    rel_eval = evaluate.acquire('eval-job')
    assert rel_eval is not None and not evaluate.squeezed
    rel_eval()
    rel_search()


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


def test_scalp_node_table_lowers_evaluate_peak_and_unlocks_16gib_concurrency_while_guarding_direct_fem(tmp_path):
    from types import SimpleNamespace

    from eeglayoutlab.jobs.slot import (
        EVALUATE_PEAK_BYTES, EVALUATE_TABLE_PEAK_BYTES, SCALP_TABLE_POINTER, SEARCH_PEAK_BYTES, evaluate_peak_bytes,
    )

    from .compute_support import compute_root, serving

    table_ptr = tmp_path / SCALP_TABLE_POINTER
    table_ptr.parent.mkdir(parents=True, exist_ok=True)
    table_ptr.write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')

    now = [200.0]
    memory = Memory(11 << 30)  # 16 GiB machine with ~11 GiB free RAM
    slots = lane_slots(str(tmp_path), memory, clock=lambda: now[0])
    search, evaluate = slots['search'], slots['evaluate']
    assert evaluate.effective_peak_bytes() == EVALUATE_TABLE_PEAK_BYTES

    # 1. evaluate starts first (table-backed, reserves 2 GiB): search needs 8 + 2 = 10 GiB <= 11 GiB -> concurrent!
    rel_eval = evaluate.acquire('table-eval')
    assert rel_eval is not None
    assert evaluate.reserved_bytes() == EVALUATE_TABLE_PEAK_BYTES
    assert search.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + EVALUATE_TABLE_PEAK_BYTES
    rel_search = search.acquire('radius-search')
    assert rel_search is not None and not search.squeezed
    rel_search()
    rel_eval()

    # 2. search starts first (reserves 3 GiB): table-backed evaluate needs max(8, 2) + 3 = 11 GiB <= 11 GiB -> concurrent!
    rel_search = search.acquire('radius-search')
    assert rel_search is not None
    assert evaluate.required_memory_bytes() == CONCURRENT_MEMORY_BYTES + SEARCH_PEAK_BYTES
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

    # 4. Legacy direct_fem design_evaluation record in reception v2 keeps the 9.5 GiB guard even when table exists!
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
    with serving(host_root, workspace, memory=lambda: 11 << 30) as (app, _):
        host_search = app.compute.slots['search']
        host_eval = app.compute.slots['evaluate']
        assert host_eval.effective_peak_bytes() == EVALUATE_TABLE_PEAK_BYTES
        rel_s = host_search.acquire('s')
        assert rel_s is not None
        with host_eval.probe('source-reception', {'request': {'mode': 'single_source'}, 'ctx': direct_fem_ctx}):
            assert host_eval.effective_peak_bytes() == EVALUATE_PEAK_BYTES
            assert not host_eval.available() and host_eval.squeezed
        with host_eval.probe('source-reception', {'request': {'mode': 'single_source'}, 'ctx': table_fem_ctx}):
            assert host_eval.effective_peak_bytes() == EVALUATE_TABLE_PEAK_BYTES
            assert host_eval.available() and not host_eval.squeezed
        rel_s()

        # Also check reverse direction when direct_fem reception is active in evaluate lane.
        app.compute.reception.active = SimpleNamespace(pid=None, request={'mode': 'single_source'}, ctx=direct_fem_ctx)
        try:
            rel_e = host_eval.acquire('direct-fem-reception')
            assert rel_e is not None
            assert host_eval.reserved_bytes() == EVALUATE_PEAK_BYTES
            assert not host_search.available() and host_search.squeezed
            rel_e()
        finally:
            app.compute.reception.active = None


def test_coordinate_format_uses_lightweight_memory_budget_alongside_search(tmp_path: Path):
    from eeglayoutlab.jobs.slot import (
        FORMAT_CONCURRENT_MEMORY_BYTES, FORMAT_PEAK_BYTES, RAMP_SECONDS, SCALP_TABLE_POINTER, SEARCH_PEAK_BYTES,
    )
    from .compute_support import compute_root, serving

    root = tmp_path / 'fmt_root'
    compute_root(root)
    (root / SCALP_TABLE_POINTER).parent.mkdir(parents=True, exist_ok=True)
    (root / SCALP_TABLE_POINTER).write_text('{"schema":"scalp-node-superposition/1"}', encoding='utf-8')
    workspace = tmp_path / 'fmt_ws'
    workspace.mkdir()
    now = [100.0]
    avail = [5 << 30]
    slots = lane_slots(str(root), lambda: avail[0], clock=lambda: now[0])
    with serving(root, workspace, memory=lambda: avail[0]) as (app, _):
        # Wire the service's evaluate peak_fn onto deterministic clock-controlled lane_slots.
        slots['evaluate'].peak_fn = app.compute.slots['evaluate'].peak_fn
        search, evaluate = slots['search'], slots['evaluate']

        rel_s = search.acquire('search-job')
        assert rel_s is not None
        assert search.reserved_bytes() == SEARCH_PEAK_BYTES
        # Standard evaluation requires 8 GiB + 3 GiB = 11 GiB, so 5 GiB is squeezed.
        assert not evaluate.available() and evaluate.squeezed

        # Format conversion requires only 1.5 GiB + 3 GiB = 4.5 GiB during search ramp.
        with evaluate.probe('coordinate-format'):
            assert evaluate.effective_peak_bytes() == FORMAT_PEAK_BYTES
            assert evaluate.required_memory_bytes() == FORMAT_CONCURRENT_MEMORY_BYTES + SEARCH_PEAK_BYTES
            assert evaluate.available() and not evaluate.squeezed
        rel_fmt = evaluate.acquire(('coordinate-format', object()))
        assert rel_fmt is not None
        assert evaluate.effective_peak_bytes() == FORMAT_PEAK_BYTES
        assert evaluate.reserved_bytes() == FORMAT_PEAK_BYTES
        rel_fmt()

        # Below 4.5 GiB during search ramp is still squeezed.
        avail[0] = 4 << 30
        with evaluate.probe('coordinate-format'):
            assert not evaluate.available() and evaluate.squeezed

        # Once search finishes ramping, 2 GiB (>= 1.5 GiB) admits format conversion while 1 GiB refuses it.
        now[0] += RAMP_SECONDS + 1.0
        assert search.reserved_bytes() == 0
        avail[0] = 2 << 30
        with evaluate.probe('coordinate-format'):
            assert evaluate.available() and not evaluate.squeezed
        avail[0] = 1 << 30
        with evaluate.probe('coordinate-format'):
            assert not evaluate.available() and evaluate.squeezed
        rel_s()
