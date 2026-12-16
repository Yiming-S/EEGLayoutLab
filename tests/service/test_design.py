"""The coordinate evaluation's run path (``eeglayoutlab.jobs.design``, phase 2 slice 5).

Ports check-design-decision.mjs's result validator test (:201), its service tests (:265, :288, :303, driven through
``FakeChild`` as Node drives its fake children, with the same context stub), its perturbation test (:330) and
check-design-robustness.mjs's validator test (:35, all eight corruptions). Then what Python adds: the permit, the
installation lock, the publish-once rule, the completion callbacks, the queue's prepared submit, ``aclose``, a
subclass with the overrides slice 6's editor uses and a real worker process; and the byte parity of every record the
run path writes with Node's own ``DesignEvaluationService`` (``parity/design_run.mjs``) on design roots, where the
context is the scientific one on both sides.
"""
from __future__ import annotations

import asyncio
import copy
import errno
import os
from pathlib import Path
import re
import sys
from typing import Any

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs.design import (  # noqa: E402
    JOB_LIMIT, DesignJobError, DesignJobs,
)
from eeglayoutlab.jobs.design_result import DesignResultError, valid_robustness, validate_design_result  # noqa: E402
from eeglayoutlab.jobs.identity import UNDEFINED, design_context  # noqa: E402
from eeglayoutlab.jobs.integrity import InputIntegrity  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusJobError  # noqa: E402
from eeglayoutlab.jobs.slot import InstallationLock, execution_lock_path  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from .design_support import (  # noqa: E402
    ADMISSION, CORRUPTIONS, DESIGN, OTHER, PERTURB, REQUEST, ROBUST, Fixture, baseline_result, build, canonical,
    done, parity_cases, perturbation, record_tree, robust_result, run_node, run_python, worker_root,
)
from .key_parity_support import needs_node  # noqa: E402
from .library_support import k_robustness_block, robustness_block  # noqa: E402
from .radius_support import SETTLE, Spawner, until  # noqa: E402
from .key_parity_support import DESIGN_JOBS, EDITOR_JOBS  # the record trees, by the layout in force


def run(coroutine):
    return asyncio.run(coroutine)


def _cache_file(root: Path, key: str, kind: str = 'design') -> Path:
    """``cache.json`` of record ``key`` of ``kind`` (``design``, ``editor``), where the layout in force keeps it."""
    from eeglayoutlab.jobs.records import RecordStore

    return Path(RecordStore(str(root)).path(kind, key, 'cache.json'))


def _parse(path: Path) -> object:
    return jsjson.parse(path.read_text(encoding='utf-8'))


# --- check-design-decision.mjs and check-design-robustness.mjs ------------------------------------------------------

def test_result_validator_rejects_a_switched_request_or_displaced_nominal_coordinates():
    """check-design-decision.mjs:201."""
    validate_design_result(baseline_result(), REQUEST)
    with pytest.raises(DesignResultError):
        validate_design_result({**baseline_result(), 'request': {**REQUEST, 'seed': 9}}, REQUEST)
    with pytest.raises(DesignResultError):
        validate_design_result({**baseline_result(), 'evaluated_xyz_mm': [[x + 3, y, z] for x, y, z in
                                                                          DESIGN['xyz_mm']]}, REQUEST)
    head = {**REQUEST, 'head_id': 'ixi002'}
    validate_design_result({**baseline_result(), 'request': head, 'forward_mode': 'head_scalp_node_table'}, head)
    for forward_mode in ('cached_fem', 'direct_fem', 'scalp_node_table'):
        with pytest.raises(DesignResultError, match='身份错误'):
            validate_design_result({**baseline_result(), 'request': head, 'forward_mode': forward_mode}, head)
    with pytest.raises(DesignResultError, match='身份错误'):
        validate_design_result({**baseline_result(), 'forward_mode': 'head_scalp_node_table'}, REQUEST)
    with pytest.raises(DesignResultError, match='身份错误'):
        validate_design_result({**baseline_result(), 'forward_mode': 'unknown'}, REQUEST)


def test_the_validator_reads_the_results_of_0x_and_of_1_0():
    """Phase 4, slice 14: the worker writes ``design-evaluation/2``; a result of 0.x (``/1``) is read as well, and a
    version never written is refused as another result."""
    for schema in ('design-evaluation/1', 'design-evaluation/2'):
        validate_design_result(baseline_result(schema=schema), REQUEST)
    for schema in ('design-evaluation/3', 'design-evaluation', None):
        with pytest.raises(DesignResultError, match='身份错误'):
            validate_design_result(baseline_result(schema=schema), REQUEST)


@pytest.mark.parametrize('personal', [False, True])
def test_a_result_names_the_digest_of_the_code_of_its_identity(tmp_path, personal):
    """Phase 4, slice 14: a result's ``provenance.code_sha256`` (``code_identity.digest``, which the worker computes on
    the root it runs on) is the digest of the ``code`` member of the identity the service forms for the same request
    on that root: the design worker's closure with its resources, a personal head's for a personal head. Each also
    differs from the other worker's."""
    from eeglayoutlab.adapters import code_identity, data_files
    from eeglayoutlab.jobs.personal_heads import PersonalHeadDirectory
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.workflows import design_evaluation as de, personal_head as personal_worker

    from .test_personal_head_identity import PERSONAL, personal_head, personal_root

    root, workspace = personal_root(tmp_path)
    config = runtime_config(root, 'python3', env={})
    if personal:
        personal_head(workspace)
        inputs = InputIntegrity(config.repository_root, workspace=str(workspace))
        context = design_context(config.repository_root, config.native_python, inputs,
                                 {**canonical(REQUEST), 'head_id': PERSONAL},
                                 personal=PersonalHeadDirectory(str(workspace)))
    else:
        context = design_context(config.repository_root, config.native_python,
                                 InputIntegrity(config.repository_root), canonical(REQUEST))
    worker = personal_worker.WORKER if personal else de.WORKER
    other = de.WORKER if personal else personal_worker.WORKER
    digest = code_identity.digest(data_files.plain(root), worker)
    assert digest == jsjson.sha256_hex(context.identity['code'])
    assert digest != code_identity.digest(data_files.plain(root), other)


def test_worker_results_cache_by_exact_inputs_and_do_not_consume_another_worker_slot_on_hit(tmp_path):
    """check-design-decision.mjs:265: a hit needs no permit (another owner holds it) and no child; once the inputs
    change, the same request is a miss that needs the permit, so it is busy."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        release = None
        try:
            first = await service.submit(REQUEST)
            assert first['job']['status'] == 'running'
            children[0].stdout(jsjson.stringify({'type': 'result', 'result': baseline_result()}) + '\n')
            children[0].close(0)
            await done(service)
            release = service.execution_slot.acquire('other')
            cached = await service.submit(REQUEST)
            assert cached['job']['cached'] is True
            assert len(children) == 1
            fixture.change()
            busy = await service.submit(REQUEST)
            assert busy['busy'] is True
        finally:
            if release is not None:
                release()
            service.dispose()
    run(scenario())


def test_cancel_keeps_shared_slot_until_process_close_and_never_creates_a_success_cache(tmp_path):
    """check-design-decision.mjs:288."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        try:
            first = await service.submit(REQUEST)
            service.cancel(first['job']['id'])
            assert service.active.status == 'cancelling'
            assert (await service.submit(OTHER))['busy'] is True
            children[0].close(0)
            await done(service)
            assert service.jobs[first['job']['id']].result is None
            # Python: and nothing under the key but the batch.
            assert children[0].kills == ['SIGTERM']
            assert not _cache_file(tmp_path, first['job']['key']).exists()
        finally:
            service.dispose()
    run(scenario())


def test_shutdown_during_input_validation_cannot_start_a_late_worker(tmp_path):
    """check-design-decision.mjs:303. Node's submit runs to its context await before ``dispose``; here one turn of
    the loop takes it there (the override is entered)."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        gate, entered = asyncio.Event(), []

        async def pending(request):
            entered.append(request)
            await gate.wait()
            return {'identity': {}, 'key': 'a' * 64}
        service.context_override = pending
        submission = asyncio.ensure_future(service.submit(REQUEST))
        await asyncio.sleep(0)
        assert entered and service.submitting
        service.dispose()
        gate.set()
        with pytest.raises(DesignJobError, match='服务正在重启'):
            await submission
        assert len(children) == 0
        assert service.active is None
        assert service.submitting is False
    run(scenario())


def test_corrupt_perturbation_coordinates_labels_or_derived_spacing_are_rejected():
    """check-design-decision.mjs:330."""
    request = {**REQUEST, 'action': 'perturb'}
    result = {**baseline_result(), 'request': request, 'trials': [perturbation(i) for i in range(4)]}
    validate_design_result(result, request)
    for change in ({'xyz_mm': []}, {'region_indices': [0] * 64}, {'minimum_chord_distance_mm': UNDEFINED},
                   {'actual_max_mm': 5}, {'actual_mean_mm': 5}, {'candidate_bank_indices': [0] * 64},
                   {'candidate_bank_indices': [i + 1 for i in range(64)]}):
        bad = copy.deepcopy(result)
        bad['trials'][0].update(change)
        if bad['trials'][0].get('minimum_chord_distance_mm') is UNDEFINED:
            del bad['trials'][0]['minimum_chord_distance_mm']  # Object.assign of undefined: no number there
        with pytest.raises(DesignResultError):
            validate_design_result(bad, request)


# Node's checks of a trial's actual_max_mm and unchanged_fraction subtract them before testing that they are
# numbers, so JavaScript's ToNumber decides first: a string or an array that converts to another number than the
# coordinates give is a geometry mismatch, one that converts to the same number or to NaN an invalid result, and an
# object with its own toString V8's TypeError.
GEOMETRY, INVALID = '偏移几何量与坐标不一致', '偏移结果无效'
COERCIONS = [
    ('actual_max_mm', '5', GEOMETRY), ('actual_max_mm', [5], GEOMETRY), ('actual_max_mm', ' 0x10 ', GEOMETRY),
    ('actual_max_mm', '1e3', GEOMETRY), ('actual_max_mm', [[5]], GEOMETRY), ('actual_max_mm', '0', INVALID),
    ('actual_max_mm', '', INVALID), ('actual_max_mm', [], INVALID), ('actual_max_mm', 'abc', INVALID),
    ('actual_max_mm', {}, INVALID), ('actual_max_mm', [1, 2], INVALID), ('actual_max_mm', None, INVALID),
    ('unchanged_fraction', '0.5', GEOMETRY), ('unchanged_fraction', [0.5], GEOMETRY), ('unchanged_fraction', '', GEOMETRY),
    ('unchanged_fraction', [], GEOMETRY), ('unchanged_fraction', [None], GEOMETRY), ('unchanged_fraction', None, GEOMETRY),
    ('unchanged_fraction', 'Infinity', GEOMETRY), ('unchanged_fraction', '1', INVALID), ('unchanged_fraction', [1], INVALID),
    ('unchanged_fraction', True, INVALID), ('unchanged_fraction', 'x', INVALID),
]


@pytest.mark.parametrize('member, value, message', COERCIONS)
def test_trial_geometry_converts_its_members_as_javascript_subtracts_them(member, value, message):
    request = {**REQUEST, 'action': 'perturb'}
    result = {**baseline_result(), 'request': request, 'trials': [perturbation(i) for i in range(4)]}
    result['trials'][0][member] = value
    with pytest.raises(DesignResultError) as caught:
        validate_design_result(result, request)
    assert str(caught.value) == message


@pytest.mark.parametrize('member', ['actual_max_mm', 'unchanged_fraction'])
def test_a_trial_member_with_its_own_to_string_throws_v8s_type_error(member):
    request = {**REQUEST, 'action': 'perturb'}
    result = {**baseline_result(), 'request': request, 'trials': [perturbation(i) for i in range(4)]}
    result['trials'][0][member] = {'toString': 1}
    with pytest.raises(TypeError, match='^Cannot convert object to primitive value$'):
        validate_design_result(result, request)


def test_the_result_validator_requires_the_block_exactly_when_requested_and_checks_its_structure():
    """check-design-robustness.mjs:35, all eight corruptions."""
    robust = {**REQUEST, 'robustness': 'standard/1'}
    validate_design_result(robust_result(robust, robustness_block()), robust)
    validate_design_result(robust_result(robust, robustness_block(table=False)), robust)
    validate_design_result(robust_result(REQUEST), REQUEST)
    with pytest.raises(DesignResultError, match='稳健性'):
        validate_design_result(robust_result(robust), robust)
    with pytest.raises(DesignResultError, match='稳健性'):
        validate_design_result(robust_result(REQUEST, robustness_block()), REQUEST)
    assert len(CORRUPTIONS) == 8
    for corrupt in CORRUPTIONS:
        block = robustness_block()
        corrupt(block)
        assert valid_robustness(block) is False, corrupt.__name__
    assert valid_robustness(robustness_block()) is True


# --- What Python adds ------------------------------------------------------------------------------------------------

def test_the_permit_and_the_installation_lock_are_held_until_the_records_are_written(tmp_path):
    """The slot is released in finish's ``finally``, after cache.json and job.json; the completion callbacks come
    after that, once, with the job terminal; another workspace's lock on the installation is refused meanwhile."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        seen = []

        def finished(job):
            seen.append((job.id, job.status, service.active, service.execution_slot.busy,
                         service.execution_slot.lock.held, (Path(job.batch) / 'job.json').is_file(),
                         _cache_file(tmp_path, job.key).is_file()))
        service.finish_callbacks.append(finished)
        first = await service.submit(REQUEST)
        assert service.execution_slot.busy and service.execution_slot.lock.held
        other = InstallationLock(str(tmp_path))
        assert other.try_acquire() is False
        children[0].complete(baseline_result())
        await service.jobs[first['job']['id']].done
        assert seen == [(first['job']['id'], 'completed', None, False, False, True, True)]
        assert other.try_acquire() is True
        other.release()
        assert Path(execution_lock_path(str(tmp_path))).is_file()
        assert service.store.keys('design') == [first['job']['key']]
    run(scenario())


def test_another_workspace_computing_makes_a_submit_busy_without_writing(tmp_path):
    """The installation lock: while another process holds it, the permit is refused (``contended``), nothing is
    written, and the same submit succeeds once it is released; a lookup takes neither."""
    async def scenario():
        holder = InstallationLock(str(tmp_path))
        assert holder.try_acquire()
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        assert await service.submit(REQUEST) == {'busy': True, 'maintenance': False}
        assert service.execution_slot.contended and not service.submitting and not children
        assert not (tmp_path / DESIGN_JOBS).exists()
        assert await service.lookup(REQUEST) == {'hit': False}
        holder.release()
        assert (await service.submit(REQUEST))['job']['status'] == 'running'
        assert not service.execution_slot.contended
        service.dispose()
        children[0].close(None, 'SIGTERM')
        await done(service)
    run(scenario())


def test_a_paused_slot_a_broken_lock_and_a_failed_context_refuse_before_any_write(tmp_path):
    async def scenario():
        fixture = Fixture(tmp_path)
        service = fixture.service
        service.execution_slot.pause()
        assert await service.submit(REQUEST) == {'busy': True, 'maintenance': True}
        service.execution_slot.resume()
        lock = Path(execution_lock_path(str(tmp_path)))
        lock.parent.mkdir(parents=True)
        lock.symlink_to(tmp_path / 'elsewhere')
        with pytest.raises(OSError):
            await service.submit(REQUEST)
        assert not service.submitting and service.active is None and not service.execution_slot.busy
        assert not (tmp_path / DESIGN_JOBS).exists() and not (tmp_path / 'elsewhere').exists()

        def failing(request):
            raise ValueError('外部表面筛选文件身份不匹配')
        service.context_override = failing
        with pytest.raises(ValueError, match='^外部表面筛选文件身份不匹配$'):
            await service.submit(REQUEST)
        with pytest.raises(ValueError, match='^外部表面筛选文件身份不匹配$'):
            await service.lookup(REQUEST)
        assert not service.submitting and not service.execution_slot.busy and not fixture.children
        with pytest.raises(DesignResultError, match='^设计评价字段错误$'):
            await service.submit({})
    run(scenario())


def test_a_pause_or_a_failed_write_while_the_batch_is_created_releases_the_permit(tmp_path):
    """Node's refusal after request.json: a slot paused while it was written (maintenance began meanwhile) gives
    ``{busy, maintenance: True}`` with request.json kept and the permit released; a failed write raises with the
    permit released. Neither starts a worker or remembers a job."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        written, original = [], service.store.write

        def pausing(path, value):
            original(path, value)
            written.append(Path(path))
            service.execution_slot.pause()
        service.store.write = pausing
        assert await service.submit(REQUEST) == {'busy': True, 'maintenance': True}
        assert [path.name for path in written] == ['request.json'] and written[0].is_file()
        assert not service.execution_slot.busy and not service.execution_slot.lock.held
        assert service.active is None and not service.submitting and not children and not service.jobs
        service.execution_slot.resume()

        def failing(path, value):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        service.store.write = failing
        with pytest.raises(OSError):
            await service.submit(REQUEST)
        assert not service.execution_slot.busy and not service.execution_slot.lock.held
        assert service.active is None and not service.submitting and not children and not service.jobs
        service.store.write = original
        assert (await service.submit(REQUEST))['job']['status'] == 'running'
        service.dispose()
        children[0].close(None, 'SIGTERM')
        await done(service)
    run(scenario())


def test_a_cancel_while_the_worker_is_spawned_stops_it_as_soon_as_it_exists(tmp_path):
    """Node spawns synchronously; here a cancel during the spawn makes the job ``cancelling`` at once and the
    child gets SIGTERM when it exists."""
    async def scenario():
        gate, spawner, fixture = asyncio.Event(), Spawner(), Fixture(tmp_path)

        async def slow(worker, executable, args, options):
            await gate.wait()
            return spawner(worker, executable, args, options)
        service = DesignJobs(str(tmp_path), 'python3', context=fixture.context, spawn=slow, timeout_ms=3000)
        submitted = asyncio.ensure_future(service.submit(REQUEST))
        await until(lambda: service.active is not None)
        assert not service.submitting and service.active.status == 'running'
        assert await service.submit(REQUEST) == {'job': service.view(service.active)}  # the same key while it spawns
        id = service.active.id
        assert service.cancel(id) is None
        assert (service.active.status, service.active.message) == ('cancelling', '正在停止计算')
        gate.set()
        assert (await submitted)['job']['status'] == 'cancelling'
        assert spawner.children[0].kills == ['SIGTERM']
        spawner.children[0].close(None, 'SIGTERM')
        await done(service)
        assert (service.jobs[id].status, service.jobs[id].message) == ('cancelled', '计算已停止')
    run(scenario())


def test_the_wall_clock_limit_is_timeout_ms(tmp_path):
    """``timeoutMs`` is the worker's limit (the parity's timeout case waits for the signal, so it cannot tell 2 s
    from 20 s): its timer is armed during submit for ``timeout_ms / 1000`` seconds, without a wait."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        loop = asyncio.get_running_loop()
        before = loop.time()
        await service.submit(REQUEST)
        after = loop.time()
        due = service.active.worker._timer.when()
        assert before + 3.0 <= due <= after + 3.0
        service.dispose()
        children[0].close(None, 'SIGTERM')
        await done(service)
    run(scenario())


def test_a_cancelled_submit_caller_does_not_strand_the_active_job(tmp_path):
    """The spawn goes on when the task awaiting submit is cancelled (a dropped request): the worker starts, its
    close finishes the job, and the permit is released."""
    async def scenario():
        gate, spawner, fixture = asyncio.Event(), Spawner(), Fixture(tmp_path)

        async def slow(worker, executable, args, options):
            await gate.wait()
            return spawner(worker, executable, args, options)
        service = DesignJobs(str(tmp_path), 'python3', context=fixture.context, spawn=slow, timeout_ms=3000)
        submitted = asyncio.ensure_future(service.submit(REQUEST))
        await until(lambda: service.active is not None)
        submitted.cancel()
        with pytest.raises(asyncio.CancelledError):
            await submitted
        gate.set()
        await until(lambda: len(spawner.children) == 1)
        id = service.active.id
        spawner.children[0].complete(baseline_result())
        await done(service)
        assert service.jobs[id].status == 'completed'
        assert not service.execution_slot.busy and not service.execution_slot.lock.held
        assert (await service.submit(REQUEST))['job']['cached'] is True
    run(scenario())


def test_a_valid_cache_published_first_by_another_workspace_is_kept(tmp_path):
    """B16: cache.json is published once. A valid one written meanwhile (another workspace) stays byte for byte;
    the job completes with its own result in job.json. A file that is not valid is replaced."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        first = await service.submit(REQUEST)
        job = service.jobs[first['job']['id']]
        theirs = _cache_file(tmp_path, job.key)
        theirs.write_text(jsjson.stringify({'key': job.key, 'identity': job.ctx['identity'],
                                            'result': baseline_result(), 'result_sha256':
                                            jsjson.sha256_hex(baseline_result()),
                                            'finished_at': '2026-01-01T00:00:00.000Z'}), encoding='utf-8')
        before = theirs.read_bytes()
        mine = {**baseline_result(), 'provenance': {'candidate_count': 64, 'note': 'mine'}}
        children[0].complete(mine)
        await done(service)
        assert (job.status, job.result, theirs.read_bytes()) == ('completed', mine, before)
        assert _parse(Path(job.batch) / 'job.json') == {**service.view(job), 'stderr': ''}
        # Not a valid record for the job: replaced.
        theirs.write_text('not json', encoding='utf-8')
        second = await service.submit(REQUEST)
        assert second['job']['status'] == 'running'
        children[1].complete(mine)
        await done(service)
        record = _parse(theirs)
        assert list(record) == ['key', 'identity', 'result', 'result_sha256', 'finished_at']
        assert (record['key'], record['result'], record['result_sha256']) == (job.key, mine, jsjson.sha256_hex(mine))
        assert not [name for name in os.listdir(theirs.parent) if name.endswith('.tmp')]
    run(scenario())


def test_the_finish_time_at_restart_is_read_only_from_a_record_that_passes_the_reconciliations_record_checks(
        tmp_path):
    """``stored_finish`` (the restart's ``recover()``) gives ``cache.json``'s ``finished_at`` only when the record
    passes the record checks of Node's ``inspectReceipt`` (inspect_service_reconciliation.mjs:44-49): its key and
    checksum are current, it holds the lookup's result, and the identity and the request it names, if any, are the
    prepared ones. A record that names neither is accepted by its key, as an older one is. The record is read as the
    lookup reads it (a known difference, R6): a second link, as B16's crash window leaves it, and a record directory
    behind a link inside the root are read, where the tool's ``readStrictCache`` retains the receipt."""
    async def scenario():
        fixture = Fixture(tmp_path)
        request = canonical(REQUEST)
        ctx = fixture.context(request)
        key, identity, result = ctx['key'], ctx['identity'], baseline_result()
        path = _cache_file(tmp_path, key)
        path.parent.mkdir(parents=True)
        stored = {'key': key, 'identity': identity, 'result': result, 'result_sha256': jsjson.sha256_hex(result),
                  'finished_at': '2026-01-01T00:00:00.000Z'}

        async def finish(cache: dict, found: object = result) -> object:
            path.write_text(jsjson.stringify(cache), encoding='utf-8')
            return await fixture.service.stored_finish(key, request, identity, found)

        for cache in (stored, {name: value for name, value in stored.items() if name != 'identity'},
                      {**stored, 'request': request}):
            assert await finish(cache) == '2026-01-01T00:00:00.000Z'
        for cache in ({**stored, 'key': '0' * 64}, {**stored, 'result_sha256': '0' * 64},
                      {**stored, 'identity': {'version': 2}}, {**stored, 'identity': None},
                      {**stored, 'request': canonical(OTHER)}):
            assert await finish(cache) is None, cache
        assert await finish(stored, {**result, 'projection_max_mm': 1}) is None
        os.link(path, f'{path}.{"0" * 8}-0000-4000-8000-000000000000.tmp')
        assert await finish(stored) == '2026-01-01T00:00:00.000Z'
        path.parent.rename(path.parent.with_name('moved'))
        path.parent.symlink_to('moved')
        assert await finish(stored) == '2026-01-01T00:00:00.000Z'
    run(scenario())


def _selection(*keys: str) -> str:
    """A worker's ``EEGLAYOUTLAB_EXTENSIONS`` selecting ``keys`` (``extensions.Selected.payload``)."""
    return jsjson.stringify({'schema': 'eeglayoutlab-worker-extensions/1', 'plugins': [{'key': key} for key in keys]})


@pytest.mark.parametrize('selection, close, message', [
    (_selection('noise_models:fx.noise'), (None, 'SIGKILL'),
     '计算未完成，错误记录已保存（插件 noise_models:fx.noise，原因 worker_failed：SIGKILL）'),
    (_selection('metrics:fx.a', 'noise_models:fx.b'), (3, None),
     '计算未完成，错误记录已保存（插件 metrics:fx.a、noise_models:fx.b，原因 worker_failed：exit 3）'),
    (None, (None, 'SIGKILL'), '计算未完成，错误记录已保存'),
])
def test_a_worker_that_dies_names_the_plugins_it_ran(tmp_path, selection, close, message):
    """A worker that died with no error line (a plugin that called ``os._exit`` or was killed) while plugins were
    selected names them and the signal or exit status; without plugins the text is Node's (plan 0007, slice 4;
    0006's T56-D known limit). The app reads it with its catalog's "（插件 …，原因 …：…）" template."""
    async def scenario():
        fixture = Fixture(tmp_path)
        context = fixture.context
        fixture.service.context_override = lambda request: (
            {**context(request), 'extensions': selection} if selection is not None else context(request))
        service, children = fixture.service, fixture.children
        try:
            first = await service.submit(REQUEST)
            await until(lambda: bool(children))
            children[0].close(*close)
            await done(service)
            record = _parse(Path(service.jobs[first['job']['id']].batch) / 'job.json')
            assert (record['status'], record['message']) == ('failed', message)
        finally:
            service.dispose()
    run(scenario())


def test_aclose_stops_the_worker_and_waits_for_its_records(tmp_path):
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        first = await service.submit(REQUEST)
        closing = asyncio.ensure_future(service.aclose())
        await until(lambda: bool(children[0].kills))
        assert service.active.cancel_reason == 'restart' and not closing.done()
        children[0].close(None, 'SIGTERM')
        await closing
        record = _parse(Path(service.jobs[first['job']['id']].batch) / 'job.json')
        assert (record['status'], record['message'], record['result']) == ('cancelled', '计算已停止', None)
        with pytest.raises(DesignJobError, match='^计算服务正在重启$'):
            await service.submit(REQUEST)
        assert isinstance(DesignJobError('x'), RadiusJobError)  # the routes refuse both run paths alike
        await service.aclose()  # nothing active: returns
    run(scenario())


def test_the_queue_starts_jobs_with_its_prepared_request_and_reads_their_state(tmp_path):
    """What ``jobs.kinds``'s adapter calls: ``lookup(request, ctx)``, ``submit(prepared)`` (the request is
    normalized again and its context computed again, as Node's adapter passes the request), ``jobs``, ``view``,
    ``active``, ``submitting`` and ``active_pid()``; a hit from ``lookup`` is not remembered."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        ctx = fixture.context(canonical(REQUEST))
        assert await service.lookup(REQUEST, ctx) == {'hit': False}
        started = await service.submit({'request': {**REQUEST, 'seed': 42.0}, 'key': ctx['key'], 'ctx': ctx})
        assert started['job']['key'] == ctx['key'] and service.active.id == started['job']['id']
        assert not service.submitting and service.active_pid() is None  # a fake child has no pid
        assert service.view(service.jobs[started['job']['id']]) == started['job']
        assert jsjson.parse(children[0].inputs[0].decode('utf-8')) == canonical(REQUEST)
        children[0].complete(baseline_result())
        await done(service)
        hit = await service.lookup(REQUEST, ctx)
        assert hit['hit'] is True and hit['job']['cached'] is True and hit['job']['id'] not in service.jobs
        assert list(hit['job']) == ['id', 'key', 'status', 'message', 'progress', 'result', 'cached']
        assert (hit['job']['message'], hit['job']['progress']) == ('设计评价已完成', 1)
    run(scenario())


def test_the_job_map_keeps_the_newest_20_and_never_drops_the_active_job(tmp_path):
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        first = (await service.submit(REQUEST))['job']['id']
        children[0].complete(baseline_result())
        await done(service)
        cached = [(await service.submit(REQUEST))['job']['id'] for _ in range(JOB_LIMIT + 2)]
        assert list(service.jobs) == cached[2:] and first not in service.jobs
        active = (await service.submit(OTHER))['job']['id']
        more = [(await service.submit(REQUEST))['job']['id'] for _ in range(JOB_LIMIT + 1)]
        assert list(service.jobs) == [active, *more[-(JOB_LIMIT - 1):]]
        children[1].close(1)
        await done(service)
        last = (await service.submit(REQUEST))['job']['id']
        assert list(service.jobs) == [*more[-(JOB_LIMIT - 1):], last]
    run(scenario())


class EditorLike(DesignJobs):
    """The overrides ``ElectrodeEditorService`` makes (slice 6): its own record kind, script, request, result check,
    a context built on the base one, the worker's input and the view."""

    record_kind = 'editor'
    script_name = 'scripts/electrode_editor.py'

    def normalize(self, raw):
        if not isinstance(raw, dict) or raw.get('action') != 'evaluate' or not isinstance(raw.get('parent_id'), str):
            raise ValueError('编辑请求无效')
        return {'action': 'evaluate', 'parent_id': raw['parent_id'], 'parent_digest': 'p' * 64}

    def validate(self, result, request, admission=UNDEFINED):
        if not isinstance(result, dict) or result.get('request') != request:
            raise ValueError('编辑结果身份错误')

    async def context(self, request):
        base = await super().context(request)
        identity = {**base['identity'], 'schema': 'electrode-editor-cache/1', 'parent_digest': 'p' * 64}
        return {**base, 'parent': {'id': request['parent_id']}, 'parent_digest': 'p' * 64, 'identity': identity,
                'key': jsjson.sha256_hex({'request': request, 'identity': identity})}

    def worker_input(self, job):
        return {'request': job.request, 'parent': job.ctx['parent']}

    def view(self, job):
        digest = job.ctx.get('parent_digest') if isinstance(job.ctx, dict) else None
        if digest is None and isinstance(job.result, dict):
            digest = job.result['request'].get('parent_digest')
        return {**super().view(job), 'parent_digest': digest}


def test_a_subclass_overrides_the_request_result_context_input_view_and_records(tmp_path):
    async def scenario():
        fixture = Fixture(tmp_path)
        children = []
        service = EditorLike(str(tmp_path), 'python3', context=fixture.context, spawn=Spawner(children=children))
        request = {'action': 'evaluate', 'parent_id': 'layout-1'}
        started = await service.submit(request)
        job = service.jobs[started['job']['id']]
        assert started['job']['parent_digest'] == 'p' * 64
        assert children[0].args == ['-u', str(tmp_path / 'scripts/electrode_editor.py')]
        assert jsjson.parse(children[0].inputs[0].decode('utf-8')) == {
            'request': service.normalize(request), 'parent': {'id': 'layout-1'}}
        assert Path(job.batch).parent == tmp_path / EDITOR_JOBS / job.key
        children[0].complete({'request': {'action': 'evaluate'}})
        await done(service)
        assert (job.status, job.message) == ('failed', '编辑结果身份错误')
        assert (await service.submit(request))['job']['status'] == 'running'
        result = {'request': service.normalize(request), 'edited_metrics': {'field_relative': 1}}
        children[1].complete(result)
        await done(service)
        record = _parse(_cache_file(tmp_path, job.key, 'editor'))
        assert (record['result'], record['identity']['schema']) == (result, 'electrode-editor-cache/1')
        hit = await service.submit(request)  # a cached job has no context: the view falls back to the result
        assert (hit['job']['cached'], hit['job']['parent_digest']) == (True, 'p' * 64)
        assert not (tmp_path / DESIGN_JOBS).exists()
    run(scenario())


def test_a_real_worker_process_completes_fails_and_stops_through_the_transport(tmp_path):
    """The worker as the service runs it, ``python -u -m eeglayoutlab.workers.design_evaluation`` in R (a stand-in
    module of the root here) with the canonical request on stdin, on a design root with the real scientific context: a completed evaluation and a perturbation with their
    records, a worker error, a stale result and a cancelled worker; no process group outlives its job."""
    root = worker_root(tmp_path)

    async def scenario():
        service = DesignJobs(str(root), sys.executable, timeout_ms=60000)
        try:
            assert service.python == sys.executable
            first = await service.submit(REQUEST)
            pid = service.active_pid()
            assert isinstance(pid, int)
            await done(service)
            job = service.jobs[first['job']['id']]
            assert (job.status, job.message, job.progress, job.stderr) == (
                'completed', '设计评价已完成并保存', 1, 'worker stderr\n')
            assert job.result['request'] == canonical(REQUEST)
            assert job.result['provenance'] == {'candidate_count': 64, **ADMISSION}
            with pytest.raises(ProcessLookupError):
                os.killpg(pid, 0)
            context = design_context(str(root), sys.executable, InputIntegrity(str(root)), canonical(REQUEST))
            assert job.key == context.key
            cache = _parse(_cache_file(root, job.key))
            assert list(cache) == ['key', 'identity', 'result', 'result_sha256', 'finished_at']
            assert (cache['key'], cache['identity'], cache['result']) == (job.key, context.identity, job.result)
            assert cache['result_sha256'] == jsjson.sha256_hex(job.result)
            assert _parse(Path(job.batch) / 'request.json') == {'request': canonical(REQUEST),
                                                                'identity': context.identity}
            assert _parse(Path(job.batch) / 'job.json') == {**service.view(job), 'stderr': 'worker stderr\n'}
            assert (await service.lookup(REQUEST))['hit'] is True

            perturbed = await service.submit(PERTURB)
            await done(service)
            job = service.jobs[perturbed['job']['id']]
            assert job.status == 'completed' and len(job.result['trials']) == 4
            robust = await service.submit(ROBUST)
            await done(service)
            assert service.jobs[robust['job']['id']].result['robustness'] == robustness_block()

            failing = await service.submit({**REQUEST, 'design': {**DESIGN, 'name': 'fail'}})
            await done(service)
            job = service.jobs[failing['job']['id']]
            assert (job.status, job.message, job.result) == ('failed', '评价失败', None)
            assert 'Traceback: boom' in job.stderr and not _cache_file(root, job.key).exists()

            stale = await service.submit({**REQUEST, 'design': {**DESIGN, 'name': 'stale'}})
            await done(service)
            job = service.jobs[stale['job']['id']]
            assert (job.status, job.message) == ('failed', '设计评价结果身份错误')

            held = await service.submit({**REQUEST, 'design': {**DESIGN, 'name': 'hold'}})
            job = service.jobs[held['job']['id']]
            pid = service.active_pid()
            await until(lambda: job.progress == 0.25)
            assert job.message == '评价名义坐标'
            service.cancel(job.id)
            await done(service)
            assert (job.status, job.message) == ('cancelled', '计算已停止')
            with pytest.raises(ProcessLookupError):
                os.killpg(pid, 0)
            assert not service.execution_slot.busy and not service.execution_slot.lock.held
        finally:
            # A failed step must not leave the held worker behind: dispose stops it before the loop closes.
            await asyncio.wait_for(service.aclose(), SETTLE)
    run(scenario())


# --- K-point designs (plan 0005 slice 3) -----------------------------------------------------------------------------

def k_design(count: int, regions: Any = None, **members: Any) -> dict:
    """A K-point design on a 6 mm grid, two balanced regions unless ``regions`` is given."""
    return {**DESIGN, 'name': f'K{count}', 'xyz_mm': [[(i % 8) * 6, (i // 8) * 6, 0] for i in range(count)],
            'region_indices': [i % 2 for i in range(count)] if regions is None else regions, **members}


def k_request(count: int, regions: Any = None, **members: Any) -> dict:
    return {**REQUEST, 'design': k_design(count, regions), **members}


def k_result(request: dict, **members: Any) -> dict:
    return baseline_result(request, **{'evaluated_xyz_mm': [list(p) for p in request['design']['xyz_mm']], **members})


@pytest.mark.parametrize('count, regions', [
    (8, None), (8, [0] * 8), (12, [i % 6 for i in range(12)]), (16, [0] * 3 + [1] * 13), (16, [2, 2, 1, 1, 0, 0] + [0] * 10),
    (24, [i % 4 for i in range(24)]), (48, [i % 3 for i in range(48)]), (63, None),
])
def test_k_point_requests_are_accepted_in_their_canonical_form(count, regions):
    from eeglayoutlab.jobs.design_result import design_refusal, node_refusal
    from eeglayoutlab.schemas.design_evaluation import canonical_json
    from eeglayoutlab.schemas.registry import REQUEST_FORMATS

    raw = k_request(count, regions, noise_model={'kind': 'iid'}, robustness=False)
    raw['design'] = {**raw['design'], 'extra': 1}
    request = canonical(raw)
    # Node's key order and members; defaults left out, unknown design fields dropped, as at 64.
    assert list(request) == ['action', 'design', 'radius_mm', 'seed']
    assert list(request['design']) == ['schema', 'coordinate_system', 'unit', 'name', 'xyz_mm', 'region_indices']
    assert request['design']['xyz_mm'] == raw['design']['xyz_mm']
    assert request['design']['region_indices'] == raw['design']['region_indices']
    assert canonical_json(request) == jsjson.stringify(request) == canonical_json(raw)
    assert design_refusal(raw) is None and node_refusal(raw) == '需要64个互异的有限坐标'
    assert REQUEST_FORMATS['design-evaluation'].normalize(raw) == {'request': request}
    for extra in ({'noise_model': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}},
                  {'noise_model': {'kind': 'brain_background', 'fraction': 0.5}},
                  {'conductivity_scenario': 'skull_x2'}, {'head_id': 'ixi002'}):
        assert canonical({**raw, **extra}) == {**request, **extra}


@pytest.mark.parametrize('count, radius', [(8, 3), (16, 6), (12, 10), (63, 6)])
def test_k_point_grid_displacements_are_accepted_since_slice_5(count, radius):
    """Plan 0005 slice 5: a K-point grid displacement keeps the canonical form of a K-point evaluation with its action,
    with any noise model or data prior; Node refuses it with its 64-point message."""
    from eeglayoutlab.jobs.design_result import design_refusal, node_refusal
    from eeglayoutlab.schemas.registry import REQUEST_FORMATS

    raw = k_request(count, action='perturb', radius_mm=radius)
    request = canonical(raw)
    assert request == {**canonical(k_request(count, radius_mm=radius)), 'action': 'perturb'}
    assert list(request) == ['action', 'design', 'radius_mm', 'seed']
    assert design_refusal(raw) is None and node_refusal(raw) == '需要64个互异的有限坐标'
    assert REQUEST_FORMATS['design-evaluation'].normalize(raw) == {'request': request}
    for extra in ({'noise_model': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}},
                  {'noise_model': {'kind': 'brain_background', 'fraction': 0.5}},
                  {'data_prior': {'region_gain': [1] * 7, 'rho': 0, 'length_mm': None}}):
        assert canonical({**raw, **extra}) == {**request, **extra}


def k_trial(request: dict, position: int, **members: Any) -> dict:
    """An unchanged displacement trial of a K-point request (``perturbation`` with one point per design point)."""
    points = [list(p) for p in request['design']['xyz_mm']]
    return perturbation(position, **{'xyz_mm': points, 'requested_xyz_mm': points,
                                     'region_indices': request['design']['region_indices'],
                                     'candidate_bank_indices': list(range(len(points))), **members})


@pytest.mark.parametrize('count', [8, 16, 63])
def test_a_k_point_displacement_result_has_one_point_per_design_point_in_each_trial(count):
    request = canonical(k_request(count, action='perturb'))
    points = request['design']['xyz_mm']
    result = k_result(request, trials=[k_trial(request, i) for i in range(4)])
    validate_design_result(result, request)
    moved = [[x + 1, y, z] for x, y, z in points]
    shifted = k_result(request, trials=[k_trial(request, i, xyz_mm=moved, actual_max_mm=1, actual_mean_mm=1,
                                                 unchanged_fraction=0, target_error_max_mm=1) for i in range(4)])
    validate_design_result(shifted, request)
    half = [[x + 1, y, z] if i % 2 else [x, y, z] for i, (x, y, z) in enumerate(points)]
    odd = count // 2  # the points moved by 1 mm
    validate_design_result(k_result(request, trials=[k_trial(request, i, xyz_mm=half, actual_max_mm=1, actual_mean_mm=odd / count,
        unchanged_fraction=(count - odd) / count, target_error_max_mm=1, minimum_chord_distance_mm=5) for i in range(4)]), request)
    for change, message in (
        ({'xyz_mm': DESIGN['xyz_mm']}, '偏移坐标或区域标签无效'),  # Node's 64 points
        ({'xyz_mm': points[:-1]}, '偏移坐标或区域标签无效'),
        ({'requested_xyz_mm': points + [[100, 100, 100]]}, '偏移坐标或区域标签无效'),
        ({'candidate_bank_indices': list(range(64))}, '偏移坐标或区域标签无效'),
        ({'candidate_bank_indices': [0] * count}, '偏移坐标或区域标签无效'),
        ({'candidate_bank_indices': list(range(60, 60 + count))}, '偏移坐标或区域标签无效'),  # past candidate_count 64
        ({'region_indices': DESIGN['region_indices']}, '偏移坐标或区域标签无效'),
        ({'xyz_mm': [points[0]] + points[:-1]}, '偏移坐标或区域标签无效'),  # a repeated point
        ({'unchanged_fraction': 1 - 1 / count}, '偏移几何量与坐标不一致'),
        ({'actual_mean_mm': 1 / count}, '偏移几何量与坐标不一致'),
        ({'actual_max_mm': 7, 'xyz_mm': [[x + 7, y, z] for x, y, z in points], 'actual_mean_mm': 7, 'unchanged_fraction': 0,
          'target_error_max_mm': 7}, '偏移结果无效'),  # beyond the 6 mm radius
    ):
        bad = copy.deepcopy(result)
        bad['trials'][1].update(change)
        with pytest.raises(DesignResultError) as caught:
            validate_design_result(bad, request)
        assert str(caught.value) == message, change
    # The trial count and the rejected-trial rules are the same as at 64.
    with pytest.raises(DesignResultError, match='^偏移试验不完整$'):
        validate_design_result(k_result(request, trials=[k_trial(request, i) for i in range(3)]), request)
    rejected = copy.deepcopy(result)
    rejected['trials'][2].update(status='geometry_rejected', field_relative=None, fixed_estimator_field_relative=None)
    validate_design_result(rejected, request)
    rejected['trials'][2]['field_relative'] = 1
    with pytest.raises(DesignResultError, match='^几何失败不能携带评分$'):
        validate_design_result(rejected, request)
    # A 64-point displacement still takes 64 points per trial.
    with pytest.raises(DesignResultError, match='^偏移坐标或区域标签无效$'):
        validate_design_result({**baseline_result(), 'request': PERTURB, 'trials': [k_trial(request, i) for i in range(4)]}, PERTURB)


K_REFUSALS = [
    ('7 points', k_request(7), '需要8–64个互异的有限坐标'),
    ('65 points', {**REQUEST, 'design': {**k_design(65), 'region_indices': [i % 2 for i in range(65)]}},
     '需要8–64个互异的有限坐标'),
    ('no points', k_request(0, []), '需要8–64个互异的有限坐标'),
    ('duplicate', {**REQUEST, 'design': {**k_design(16), 'xyz_mm': [[0, 0, 0]] + k_design(16)['xyz_mm'][:15]}},
     '需要8–64个互异的有限坐标'),
    ('point over 500', {**REQUEST, 'design': {**k_design(16), 'xyz_mm': [[501, 0, 0]] + k_design(16)['xyz_mm'][1:]}},
     '需要8–64个互异的有限坐标'),
    ('15 labels', k_request(16, [i % 2 for i in range(15)]), '需要16个区域标签'),
    ('64 labels', k_request(16, [i % 2 for i in range(64)]), '需要16个区域标签'),
    ('1-electrode region', k_request(16, [0] * 15 + [1]), '每个区域至少需要2个电极'),
    ('1-electrode region of 4', k_request(8, [0, 0, 0, 1, 1, 2, 2, 3]), '每个区域至少需要2个电极'),
    ('5 regions', k_request(16, [i % 5 for i in range(16)]), '区域编号错误'),
    ('one-based', k_request(16, [1 + i % 2 for i in range(16)]), '区域编号错误'),
    ('spacing', {**REQUEST, 'design': {**k_design(16), 'xyz_mm': [[i * 3.9, 0, 0] for i in range(16)]}},
     '最小直线点距需达到4 mm'),
    # Session robustness of a K-point design uses standard/2 (slice 6); standard/1 stays the 64-point protocol.
    ('robustness', k_request(16, robustness='standard/1'), '少于64点的布局使用稳健性协议standard/2'),
    ('robustness at 63', k_request(63, robustness='standard/1'), '少于64点的布局使用稳健性协议standard/2'),
    ('robustness at 8', k_request(8, robustness='standard/1'), '少于64点的布局使用稳健性协议standard/2'),
    # Node's option checks come first, as at 64; then the action, radius and seed before the K rules.
    ('perturb with robustness', k_request(16, action='perturb', robustness='standard/1'),
     '稳健性评价只用于坐标评价，不用于网格偏移'),
    ('perturb with standard/2', k_request(16, action='perturb', robustness='standard/2'),
     '稳健性评价只用于坐标评价，不用于网格偏移'),
    ('standard/2 with a head', k_request(16, robustness='standard/2', head_id='ixi002'),
     '稳健性评价只定义在Ernie名义头模上，不与电导率情景或其他头模同时使用'),
    ('standard/2 with a scenario', k_request(16, robustness='standard/2', conductivity_scenario='skull_x2'),
     '稳健性评价只定义在Ernie名义头模上，不与电导率情景或其他头模同时使用'),
    ('perturb with a bad radius', k_request(16, action='perturb', radius_mm=4), '计算动作、偏移或种子无效'),
    ('perturb with a head', k_request(16, action='perturb', head_id='ixi002'), '其他头模只用于坐标评价，不用于网格偏移'),
    ('perturb with a scenario', k_request(16, action='perturb', conductivity_scenario='skull_x2'),
     '电导率情景只用于坐标评价，不用于网格偏移'),
    ('unknown robustness', k_request(16, robustness='standard/3'), '不支持的稳健性协议'),
    ('robustness true', k_request(16, robustness=True), '不支持的稳健性协议'),
    # Below 8 points standard/2 is no protocol (the option checks come first); standard/1 meets the K rules.
    ('a 7-point standard/2 request', k_request(7, robustness='standard/2'), '不支持的稳健性协议'),
    ('a 7-point standard/1 request', k_request(7, robustness='standard/1'), '需要8–64个互异的有限坐标'),
    ('prior with head', k_request(16, data_prior={'region_gain': [1] * 7, 'rho': 0, 'length_mm': None},
                                  head_id='ixi002'), '数据先验只定义在Ernie头模上'),
]


@pytest.mark.parametrize('label, raw, message', K_REFUSALS, ids=[case[0] for case in K_REFUSALS])
def test_k_point_refusals_carry_their_messages(label, raw, message):
    from eeglayoutlab.jobs.design_result import design_refusal
    from eeglayoutlab.schemas.registry import REQUEST_FORMATS

    with pytest.raises(DesignResultError) as caught:
        canonical(raw)
    assert str(caught.value) == message == design_refusal(raw)
    with pytest.raises(ValueError):
        REQUEST_FORMATS['design-evaluation'].normalize(raw)


def test_64_point_requests_keep_nodes_refusals_and_messages():
    """``design_refusal`` is ``node_refusal`` on every 64-point request (and coordinates that are not an array):
    Node's balanced regions, its label count, its numbering and its own message for a perturbation and a robustness
    block of a K-point request do not apply at 64."""
    from eeglayoutlab.jobs.design_result import design_refusal, node_refusal

    points = DESIGN['xyz_mm']
    cases = [
        REQUEST, PERTURB, ROBUST, {**REQUEST, 'design': {**DESIGN, 'region_indices': [0] * 40 + [1] * 24}},
        {**REQUEST, 'design': {**DESIGN, 'region_indices': [0] * 62 + [1] * 2}},
        {**REQUEST, 'design': {**DESIGN, 'region_indices': [i % 2 for i in range(63)]}},
        {**REQUEST, 'design': {**DESIGN, 'region_indices': [i % 5 for i in range(64)]}},
        {**REQUEST, 'design': {**DESIGN, 'xyz_mm': [points[1]] + points[1:]}},
        {**REQUEST, 'design': {**DESIGN, 'xyz_mm': 'x'}}, {**REQUEST, 'design': {**DESIGN, 'xyz_mm': None}},
        {**REQUEST, 'design': {key: value for key, value in DESIGN.items() if key != 'xyz_mm'}},
        {**REQUEST, 'design': {**DESIGN, 'xyz_mm': [[i * 3.9, 0, 0] for i in range(64)]}},
        {**PERTURB, 'radius_mm': 4}, {**ROBUST, 'robustness': 'standard/2'},
    ]
    messages = [node_refusal(raw) for raw in cases]
    assert [design_refusal(raw) for raw in cases] == messages
    assert messages == [None, None, None, '区域分配须均衡，总数64', '区域分配须均衡，总数64', '需要64个区域标签',
                        '区域编号错误', '需要64个互异的有限坐标', '需要64个互异的有限坐标', '需要64个互异的有限坐标',
                        '需要64个互异的有限坐标', '最小直线点距需达到4 mm', '计算动作、偏移或种子无效', '不支持的稳健性协议']
    for raw, message in zip(cases, messages):
        if message is not None:
            with pytest.raises(DesignResultError, match=f'^{message}$'):
                canonical(raw)


@pytest.mark.parametrize('count, regions', [(8, None), (16, [i % 4 for i in range(16)]), (63, None)])
def test_k_point_robustness_requests_take_standard2(count, regions):
    """Slice 6: a K-point design takes ``robustness: 'standard/2'`` under standard/1's conditions (an evaluation on
    Ernie without a conductivity scenario), with any noise model or data prior; the canonical request keeps it."""
    from eeglayoutlab.jobs.design_result import design_refusal, node_refusal
    from eeglayoutlab.schemas.design_evaluation import canonical_json
    from eeglayoutlab.schemas.registry import REQUEST_FORMATS

    for extra in ({}, {'noise_model': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}},
                  {'noise_model': {'kind': 'brain_background', 'fraction': 0.5}},
                  {'data_prior': {'region_gain': [1] * 7, 'rho': 0, 'length_mm': None}}):
        raw = k_request(count, regions, robustness='standard/2', **extra)
        request = canonical(raw)
        assert request['robustness'] == 'standard/2'
        assert list(request) == list(canonical({**ROBUST, **extra}))  # Node's key order, as at 64
        assert canonical_json(request) == jsjson.stringify(request) == canonical_json(raw)
        # Node knows standard/1 only and checks the options before the coordinates.
        assert design_refusal(raw) is None and node_refusal(raw) == '不支持的稳健性协议'
        assert REQUEST_FORMATS['design-evaluation'].normalize(raw) == {'request': request}
        assert canonical(request) == request


def test_k_point_robustness_studies_are_normalized():
    """Studies take K-point designs from slice 6 in every protocol (``normalize_study_input``), while
    ``k_channels=False`` still refuses a K-point design with Node's message."""
    from eeglayoutlab.jobs.design_result import normalize_design_request
    from eeglayoutlab.jobs.studies import normalize_study_input

    assert normalize_design_request(REQUEST, k_channels=False) == canonical(REQUEST)
    with pytest.raises(DesignResultError, match='^需要64个互异的有限坐标$'):
        normalize_design_request(k_request(16), k_channels=False)
    for protocol, cases in (('noise_seeds', [{'seed': 1, 'radius_mm': 6}]),
                            ('heads', [{'head_id': 'ixi002', 'seed': 1, 'radius_mm': 6}]),
                            ('grid_displacements', [{'seed': 1, 'radius_mm': 6}])):
        study = normalize_study_input({'protocol': protocol, 'design': k_design(16), 'cases': cases})
        assert study['design'] == canonical(k_request(16))['design']
        assert [request['design'] for request in study['requests']] == [study['design']]


def test_a_k_point_result_has_one_evaluated_point_per_design_point():
    for count in (8, 16, 63):
        request = canonical(k_request(count))
        validate_design_result(k_result(request), request)
        head = canonical(k_request(count, head_id='ixi002'))
        validate_design_result(k_result(head, forward_mode='head_scalp_node_table'), head)
        points = request['design']['xyz_mm']
        for evaluated in (points[:-1], points + [[100, 100, 100]], DESIGN['xyz_mm'],
                          [[x + 3, y, z] for x, y, z in points]):
            with pytest.raises(DesignResultError, match='^结果投影坐标无效$'):
                validate_design_result(k_result(request, evaluated_xyz_mm=evaluated), request)
        moved = [[x + 1, y, z] for x, y, z in points]
        validate_design_result(k_result(request, evaluated_xyz_mm=moved, projection_max_mm=1), request)
        with pytest.raises(DesignResultError, match='^投影距离与实际坐标不一致$'):
            validate_design_result(k_result(request, evaluated_xyz_mm=moved), request)
        # A K evaluation carries no trials (a displacement does, below) and no robustness block unless requested.
        with pytest.raises(DesignResultError, match='^偏移试验不完整$'):
            validate_design_result(k_result(request, trials=[perturbation(0)]), request)
        for block in (robustness_block(), k_robustness_block(count)):
            with pytest.raises(DesignResultError, match='^稳健性结果无效$'):
                validate_design_result(k_result(request, robustness=block), request)
        # Requested, the block is standard/2's for K points (slice 6).
        robust = canonical(k_request(count, robustness='standard/2'))
        validate_design_result(k_result(robust, robustness=k_robustness_block(count)), robust)
        validate_design_result(k_result(robust, robustness=k_robustness_block(count, table=False)), robust)
        for block in (None, robustness_block(), k_robustness_block(count - 1 if count > 8 else 9)):
            with pytest.raises(DesignResultError, match='^稳健性结果无效$'):
                validate_design_result(k_result(robust, **({} if block is None else {'robustness': block})), robust)
        with pytest.raises(DesignResultError, match='身份错误'):
            validate_design_result(k_result(canonical(k_request(count, seed=7))), request)
    # 64 points are unchanged: 63 evaluated points fail.
    with pytest.raises(DesignResultError, match='^结果投影坐标无效$'):
        validate_design_result(baseline_result(evaluated_xyz_mm=DESIGN['xyz_mm'][:63]), REQUEST)


def test_a_k_point_evaluation_runs_through_the_service(tmp_path):
    """A K-point request is submitted, runs on the fake child with its own canonical request as input, and its
    K-point result is cached and found again; so are its grid displacement (slice 5) and its standard/2 robustness
    (slice 6), while standard/1 is refused before a child starts."""
    async def scenario():
        fixture = Fixture(tmp_path)
        service, children = fixture.service, fixture.children
        request = canonical(k_request(16))
        try:
            first = await service.submit(k_request(16))
            assert first['job']['status'] == 'running'
            assert jsjson.parse(b''.join(children[0].inputs).decode('utf-8')) == request
            children[0].stdout(jsjson.stringify({'type': 'result', 'result': k_result(request)}) + '\n')
            children[0].close(0)
            await done(service)
            cached = await service.submit(k_request(16))
            assert cached['job']['cached'] is True and cached['job']['result']['evaluated_xyz_mm'] == request['design']['xyz_mm']
            with pytest.raises(DesignResultError, match='^少于64点的布局使用稳健性协议standard/2$'):
                await service.submit(k_request(16, robustness='standard/1'))
            assert len(children) == 1
            # A grid displacement of the same design runs (slice 5) with four trials of 16 points.
            moved = canonical(k_request(16, action='perturb'))
            second = await service.submit(k_request(16, action='perturb'))
            assert second['job']['status'] == 'running' and len(children) == 2
            assert jsjson.parse(b''.join(children[1].inputs).decode('utf-8')) == moved
            result = k_result(moved, trials=[k_trial(moved, i) for i in range(4)])
            children[1].stdout(jsjson.stringify({'type': 'result', 'result': result}) + '\n')
            children[1].close(0)
            await done(service)
            again = await service.submit(k_request(16, action='perturb'))
            assert again['job']['cached'] is True and again['job']['result']['trials'] == result['trials']
            # Session robustness of the same design under standard/2 (slice 6).
            robust = canonical(k_request(16, robustness='standard/2'))
            third = await service.submit(k_request(16, robustness='standard/2'))
            assert third['job']['status'] == 'running' and len(children) == 3
            assert jsjson.parse(b''.join(children[2].inputs).decode('utf-8')) == robust
            result = k_result(robust, robustness=k_robustness_block(16))
            children[2].stdout(jsjson.stringify({'type': 'result', 'result': result}) + '\n')
            children[2].close(0)
            await done(service)
            again = await service.submit(k_request(16, robustness='standard/2'))
            assert again['job']['cached'] is True and again['job']['result']['robustness'] == result['robustness']
        finally:
            service.dispose()
    run(scenario())


# --- Parity with Node's run path -------------------------------------------------------------------------------------

_TEMPORARY = re.compile(r'\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.tmp')
PARITY_IDS = [case['id'] for case in parity_cases(Path('/parity'))]


@pytest.fixture(scope='module')
def node_run(tmp_path_factory):
    """Node's ``DesignEvaluationService`` over every case once; each root is then moved to ``root.node``."""
    base = tmp_path_factory.mktemp('design-run')
    cases = parity_cases(base)
    for case in cases:
        build(case)
    output = run_node(cases, base)
    for case in cases:
        Path(case['root']).rename(Path(case['root']).with_name('root.node'))
    return {case['id']: (case, theirs) for case, theirs in zip(cases, output['cases'])}


def _masked(records: list) -> list:
    """The records with the random part of temporary names masked (a failed write names its temporary)."""
    return [[kind, _TEMPORARY.sub('.<uuid>.tmp', text)] for kind, text in records]


# The key of the managed case holds the temporary directory of the session that recorded the host, so its answers
# cannot be compared in another session. The case stays in the recorded run.
SESSION_BOUND = {'managed'}


@needs_node
@pytest.mark.parametrize('id', [id for id in PARITY_IDS if id not in SESSION_BOUND])
def test_run_path_writes_the_bytes_and_reports_the_states_of_node(node_run, id):
    """Parity 1 of slice 5: given the same worker output, clock and job identifiers, the run path returns Node's
    views, refusals and errors (as JSON text), spawns the worker as Node does (executable, arguments, cwd, stdio,
    shell, thread settings, inherited environment, stdin bytes, signals) and leaves the same record tree:
    request.json, job.json and cache.json byte for byte, no temporaries. The one difference is B16's: in
    ``publish-once`` the valid cache.json another workspace wrote first stays here, where Node replaces it."""
    case, theirs = node_run[id]
    build(case)  # the same root, at the same path, again
    ours = run_python(case)
    assert _masked(ours['records']) == _masked(theirs['records'])
    assert (ours['clock'], ours['ids']) == (theirs['clock'], theirs['ids'])
    assert ours['children'] == theirs['children']
    node_root = Path(case['root']).with_name('root.node')
    mine, node = record_tree(Path(case['root'])), record_tree(node_root)
    if id == 'publish-once':
        key = jsjson.parse(theirs['records'][0][1])['job']['key']
        kept = jsjson.parse(mine.pop(f'{key}/cache.json').decode('utf-8'))
        replaced = jsjson.parse(node.pop(f'{key}/cache.json').decode('utf-8'))
        assert kept['finished_at'] == '2026-01-01T00:00:00.000Z' != replaced['finished_at']
        assert {**kept, 'finished_at': None} == {**replaced, 'finished_at': None}
    assert mine == node
    assert not [name for name in node if name.endswith('.tmp')]


@needs_node
def test_the_parity_cases_reach_every_outcome_of_the_run_path(node_run):
    texts = ''.join(text for _, theirs in node_run.values() for _, text in theirs['records'])
    statuses = set(re.findall(r'"status":"([a-z_]+)"', texts))
    assert {'running', 'cancelling', 'completed', 'failed', 'timeout', 'cancelled'} <= statuses
    for message in ('准备本地坐标评价', '正在停止计算', '达到0分钟计算时限，未保存未完成结果', '达到3分钟计算时限，未保存未完成结果',
                    '计算已停止', '计算未完成，错误记录已保存', '设计评价已完成并保存', '设计评价已完成"',
                    '计算期间输入或代码发生变化', '正在处理另一项设计评价请求', '"busy":true,"maintenance":true',
                    '"busy":true,"maintenance":false', '计算服务正在重启', '结果保存失败：ENOENT', '结果保存失败：EISDIR',
                    'spawn EINVAL', 'expected new calculation', 'spawn python3 ENOENT', '设计评价表面筛选身份不匹配',
                    '设计评价结果身份错误', '评价指标无效', '缺少绝对指标或误差分位数', '无效相对指标', '绝对指标与相对指标不一致',
                    '结果投影坐标无效', '实际评价坐标点距不足', '投影距离与实际坐标不一致', '偏移试验不完整',
                    '偏移坐标或区域标签无效', '偏移几何量与坐标不一致', '偏移结果无效', '偏移评分或点距无效',
                    '几何失败不能携带评分', '稳健性结果无效', 'Cannot read properties of null', '外部表面筛选',
                    '"cached":true', '{"hit":false}', '"hit":true', '设计评价字段错误', 'Infinity', '[object Object]',
                    'ENOENT: no such file or directory, realpath', 'ENOENT: no such file or directory, open',
                    'EISDIR: illegal operation on a directory, read"', "/data/\ufffd.npz'"):
        assert message in texts, message
    # The superuser reads a file of mode 000: context-failure leaves its chmod rounds out, and the unreadable cache
    # is a hit.
    if os.geteuid() != 0:
        assert 'EACCES: permission denied, open' in texts
    children = [child for _, theirs in node_run.values() for child in theirs['children']]
    assert {tuple(child['kills']) for child in children} >= {(), ('SIGTERM',)}
