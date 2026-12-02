"""0.3.0's exact-construction fallback through the Python service.

- The previous search version's successes (``jobs.radius.PREVIOUS_SEARCH``): a lookup, a submission, the queue's
  adapter, a sweep's expansion and the library's ``compatible`` read a valid, uncut, successful record of the previous
  version under its own key (``RadiusCache.stored_identity_for``, ``record_is_current``) while no valid record of the
  current key exists, without a worker and without writing; a previous record without a layout, cut by the time limit,
  damaged or of another version or digest never answers, and the request is computed under the current key; another
  request, another code file, other forward inputs or another search module never read one.
- ``PREVIOUS_SEARCH`` names the search module of commit 32203ad and the one in this tree.
- A result without a layout says whether the search proved that none exists on the candidate grid; the job's message
  says so.
- Real Ernie searches (scientific data bundle): the fallback stopped by the run's deadline in the one-request and the
  serving worker, before it found a layout and after, gives a cut result that the service keeps in ``job.json`` and
  never publishes; the same request without a deadline completes through the fallback and is published.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import types

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs.identity import IdentityError  # noqa: E402
from eeglayoutlab.jobs.integrity import InputIntegrity  # noqa: E402
from eeglayoutlab.jobs.kinds import DEADLINE_MESSAGE, deadline_flagged, local_compute_adapter  # noqa: E402
from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.radius import (  # noqa: E402
    PREVIOUS_SEARCH, SEARCH_CODE, RadiusCache, code_identity, normalize_request, previous_success, submitted_request,
)
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.radius_sweep import expand, normalize_sweep  # noqa: E402
from eeglayoutlab.server.radius_sweeps import SweepService  # noqa: E402

from .library_support import radius_result, write, write_cache  # noqa: E402
from .radius_support import OTHER, REQUEST, Spawner, code_root, make_jobs, result_for, until  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OLD_VERSION = 'strict-radius-local/8-work-budget'
OLD_SHA = hashlib.sha256(b'the previous search module').hexdigest()
FINISHED = '2026-11-30T12:00:00Z'


def run(coroutine):
    return asyncio.run(coroutine)


def cache_file(root: Path, key: str) -> Path:
    return root / 'results/v2/local_app_jobs' / key / 'cache.json'


def compat_jobs(root: Path, spawner=None, **options):
    """``RadiusJobs`` on a code root whose search module is the supported current one, with the input check on."""
    provenance = code_root(root)
    code = provenance['code_sha256']
    inputs = InputIntegrity(str(root))
    jobs = make_jobs(root, spawner if spawner is not None else Spawner(), get_identity=lambda: code_identity(str(root)),
                     verify_inputs=lambda result: inputs.verify(result['provenance']), **options)
    jobs.previous_search = {'algorithm_version': OLD_VERSION, 'previous_sha256': OLD_SHA,
                            'current_sha256': code[SEARCH_CODE]}
    return jobs, provenance


def old_provenance(provenance: dict, **members) -> dict:
    return {**provenance, 'algorithm_version': OLD_VERSION,
            'code_sha256': {**provenance['code_sha256'], SEARCH_CODE: OLD_SHA}, **members}


def write_old(root: Path, jobs, provenance: dict, request: dict = REQUEST, status: str = 'completed'
              ) -> tuple[str, Path, bytes]:
    """A previous-version record of ``request`` under the key that version gave it; returns the key, file, bytes."""
    canonical = normalize_request(request)
    key = jobs.previous_identity_for(canonical)[1]
    file = write_cache(root, key, canonical, radius_result(canonical, old_provenance(provenance), status=status),
                       FINISHED)
    return key, file, file.read_bytes()


def current_result(provenance: dict, request: dict = REQUEST) -> dict:
    return radius_result(request, provenance)


# --- The previous version's successes ----------------------------------------------------------------------------

def test_previous_search_names_commit_32203ad_and_this_tree():
    assert PREVIOUS_SEARCH['algorithm_version'] == OLD_VERSION
    module = ROOT / SEARCH_CODE
    assert PREVIOUS_SEARCH['current_sha256'] == hashlib.sha256(module.read_bytes()).hexdigest()
    assert 'ALGORITHM_VERSION = "strict-radius-local/9-exact-construction-fallback"' in module.read_text()
    try:
        old = subprocess.run(['git', 'show', f'32203ad:{SEARCH_CODE}'], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('commit 32203ad is not in this tree')
    assert hashlib.sha256(old).hexdigest() == PREVIOUS_SEARCH['previous_sha256']
    assert f'ALGORITHM_VERSION = "{OLD_VERSION}"'.encode() in old


def test_an_old_success_is_read_under_its_own_key_without_a_worker(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        request = submitted_request(REQUEST)
        current = jobs.identity_for(request)[1]
        key, file, before = write_old(tmp_path, jobs, provenance)
        assert key != current and jobs.stored_identity_for(request)[1] == key
        stored = jsjson.parse(before.decode())
        hit = await jobs.lookup(REQUEST)
        assert hit['hit'] is True and hit['job']['key'] == key and hit['job']['cached'] is True
        assert hit['job']['result'] == stored['result'] and hit['job']['finished_at'] == FINISHED
        submitted = await jobs.submit(REQUEST)
        assert submitted['job']['cached'] is True and submitted['job']['key'] == key and spawner.children == []
        assert file.read_bytes() == before and not cache_file(tmp_path, current).exists()
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('variant', ['no_layout', 'deadline', 'damaged', 'unparsable', 'other_version', 'other_digest',
                                     'older_version'])
def test_an_old_record_without_a_valid_success_never_answers(tmp_path, variant):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        request = submitted_request(REQUEST)
        current = jobs.identity_for(request)[1]
        old = old_provenance(provenance)
        key = jobs.previous_identity_for(request)[1]
        if variant == 'no_layout':
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, old, status='no_layout'), FINISHED)
        elif variant == 'deadline':
            cut = {**radius_result(REQUEST, old), 'diagnostics': {'search_stop': {'deadline_reached': True}}}
            file = write_cache(tmp_path, key, request, cut, FINISHED)
        elif variant == 'damaged':
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, old), FINISHED, result_sha256='0' * 64)
        elif variant == 'unparsable':
            file = cache_file(tmp_path, key)
            file.parent.mkdir(parents=True)
            file.write_text('{"key":')
        elif variant == 'other_version':
            other = {**old, 'algorithm_version': 'strict-radius-local/7-variable-count'}
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, other), FINISHED)
        elif variant == 'other_digest':
            # The version string of the previous version under another module digest is not that version.
            other = {**old, 'code_sha256': {**old['code_sha256'], SEARCH_CODE: '1' * 64}}
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, other), FINISHED)
        else:
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, {**provenance}), FINISHED)
        before = file.read_bytes()
        assert jobs.stored_identity_for(request)[1] == current
        assert await jobs.lookup(REQUEST) == {'hit': False}
        submitted = await jobs.submit(REQUEST)
        assert submitted['job']['key'] == current and len(spawner.children) == 1
        spawner.children[0].complete(current_result(provenance))
        await until(lambda: jobs.active is None)
        assert jobs.jobs[submitted['job']['id']].status == 'completed'
        assert cache_file(tmp_path, current).exists() and file.read_bytes() == before
        again = await jobs.lookup(REQUEST)
        assert again['hit'] is True and again['job']['key'] == current
        jobs.dispose()
    run(scenario())


def test_another_request_code_file_or_input_never_reads_an_old_record(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        _, file, before = write_old(tmp_path, jobs, provenance)
        for raw in (OTHER, {**REQUEST, 'min_spacing_mm': 8}, {**REQUEST, 'electrode_count': 16},
                    {**REQUEST, 'seed_index': 1}, {**REQUEST, 'mask_codes': ['PL', 'AR']}):
            assert await jobs.lookup(raw) == {'hit': False}, raw
        # Other forward inputs: the hit's input check refuses the record, as for a current one.
        bank = tmp_path / provenance['bank_path']
        saved = bank.read_bytes()
        bank.write_bytes(b'another bank')
        with pytest.raises(IdentityError):
            await jobs.lookup(REQUEST)
        bank.write_bytes(saved)
        assert (await jobs.lookup(REQUEST))['hit'] is True
        # Another code file than the search module: both keys move, so the old record is not this request's.
        write(tmp_path, 'configs/single_head_optimization.json', '{"changed": true}')
        assert await jobs.lookup(REQUEST) == {'hit': False}
        assert file.read_bytes() == before and spawner.children == []
        jobs.dispose()
    run(scenario())


def test_only_the_supported_search_module_reads_an_old_record(tmp_path):
    jobs, provenance = compat_jobs(tmp_path)
    request = submitted_request(REQUEST)
    key, _, _ = write_old(tmp_path, jobs, provenance)
    assert jobs.stored_identity_for(request)[1] == key
    supported = dict(jobs.previous_search)
    jobs.previous_search = {**supported, 'current_sha256': '2' * 64}  # a later edit of the search module
    assert jobs.previous_identity_for(request) is None
    assert jobs.stored_identity_for(request) == jobs.identity_for(request)
    jobs.previous_search = None
    assert jobs.stored_identity_for(request) == jobs.identity_for(request)
    jobs.dispose()


def test_a_valid_current_record_is_read_before_an_old_one(tmp_path):
    async def scenario():
        jobs, provenance = compat_jobs(tmp_path)
        request = submitted_request(REQUEST)
        key, _, _ = write_old(tmp_path, jobs, provenance)
        current = jobs.identity_for(request)[1]
        write_cache(tmp_path, current, request, current_result(provenance), '2026-12-01T00:00:00Z')
        assert jobs.stored_identity_for(request)[1] == current
        hit = await jobs.lookup(REQUEST)
        assert hit['job']['key'] == current and hit['job']['finished_at'] == '2026-12-01T00:00:00Z'
        assert not jobs.record_is_current(key, request) and jobs.record_is_current(current, request)
        jobs.dispose()
    run(scenario())


def test_the_queue_sweeps_and_library_use_the_same_rule(tmp_path):
    async def scenario():
        jobs, provenance = compat_jobs(tmp_path)
        request = submitted_request(REQUEST)
        key, file, before = write_old(tmp_path, jobs, provenance)
        no_layout_key, _, _ = write_old(tmp_path, jobs, provenance, OTHER, status='no_layout')
        # The queue's adapter keys the receipt with the old record's key and its lookup reads it.
        adapter = local_compute_adapter(jobs)
        prepared = await adapter.prepare(REQUEST)
        assert prepared['key'] == key and prepared['ctx']['key'] == key
        found = await adapter.lookup(prepared)
        assert found['hit'] is True and found['job']['key'] == key
        other = await adapter.prepare(OTHER)
        assert other['key'] == jobs.identity_for(submitted_request(OTHER))[1] != no_layout_key
        # A sweep's run of that request has the same key.
        canonical = normalize_sweep({'electrode_counts': [64], 'radii_mm': [35],
                                     'regions': [{'mode': 'preset', 'mask_codes': ['PL', 'PR']}]})
        [run_request] = [run['request'] for run in expand(canonical)]
        sweep_key, _, _ = write_old(tmp_path, jobs, provenance, run_request)
        [(record, stored)] = SweepService._expand_sync(types.SimpleNamespace(radius=jobs), canonical)
        assert record['key'] == sweep_key and stored is True
        # The library lists the old success as compatible and the old record without a layout as not.
        library = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs)
        rows = {row['id']: row for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows[key]['compatible'] is True and rows[no_layout_key]['compatible'] is False
        assert library.get(key)['compatible'] is True
        # Once a valid current record of the request exists, it is read and the old one is history.
        write_cache(tmp_path, jobs.identity_for(request)[1], request, current_result(provenance), FINISHED)
        rows = {row['id']: row for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows[key]['compatible'] is False and rows[jobs.identity_for(request)[1]]['compatible'] is True
        assert file.read_bytes() == before
        jobs.dispose()
    run(scenario())


def test_previous_success_reads_status_cut_version_and_digest():
    good = {'status': 'completed', 'provenance': {'algorithm_version': PREVIOUS_SEARCH['algorithm_version'],
                                                  'code_sha256': {SEARCH_CODE: PREVIOUS_SEARCH['previous_sha256']}}}
    assert previous_success(good)
    for bad in ({**good, 'status': 'no_layout'}, {**good, 'diagnostics': {'search_stop': {'deadline_reached': True}}},
                {**good, 'provenance': {**good['provenance'], 'algorithm_version': 'strict-radius-local/7'}},
                {**good, 'provenance': {**good['provenance'], 'code_sha256': {SEARCH_CODE: '3' * 64}}},
                {**good, 'provenance': None}, {'status': 'completed'}, None, []):
        assert not previous_success(bad), bad


# --- A proof that no layout exists --------------------------------------------------------------------------------

def test_a_proven_no_layout_says_so_and_an_unproven_one_does_not(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        no_layout = {'status': 'no_layout', 'request': REQUEST, 'layout': None, 'metrics': None}
        for diagnostics, message in (({'infeasibility_certified': True}, '已证明当前候选网格上不存在64点布局'),
                                     ({'infeasibility_certified': False}, '本次搜索预算内未构造出64点布局'),
                                     (None, '本次搜索预算内未构造出64点布局')):
            for path in (tmp_path / 'results/v2/local_app_jobs').glob('*/cache.json'):
                path.unlink()
            submitted = await jobs.submit(REQUEST)
            result = {**no_layout, **({'diagnostics': diagnostics} if diagnostics is not None else {})}
            spawner.children[-1].complete(result)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            assert (job.status, job.message) == ('no_layout', message)
            assert cache_file(tmp_path, job.key).exists()  # deterministic, so stored either way
            jobs.jobs.clear()
        jobs.dispose()
    run(scenario())


# --- Real Ernie searches: the fallback under the run's deadline -----------------------------------------------------

# Rescued by the fallback (the bounded construction builds no layout for any of its eight centres).
RESCUED = {'region_count': 1, 'radius_mm': 15, 'mode': 'preset', 'mask_codes': ['PL'], 'electrode_count': 8,
           'min_spacing_mm': 10}


class _Clock:
    """``time`` for the search module, armed per search: ``table`` passes the deadline at the fallback's first
    spacing-table check, ``found`` once the fallback has built and returned a layout; ``None`` never."""

    def __init__(self):
        self.mode, self.fired = None, False

    def arm(self, mode):
        self.mode, self.fired = mode, False

    def perf_counter(self):
        if self.mode == 'table' and not self.fired and sys._getframe(2).f_code.co_name == '_spacing_compatibility':
            self.fired = True
        return 1e9 if self.fired else 0.0


def _clocked_worker(monkeypatch, plans):
    from test_local_radius_compute import _radius_worker
    import compact_eeg.local_radius_compute as lrc
    module = _radius_worker(monkeypatch, ROOT)
    clock = _Clock()
    monkeypatch.setattr(lrc, 'time', clock)
    real = lrc._exact_construction

    def construction(*args, **options):
        found = real(*args, **options)
        if clock.mode == 'found' and found[2] == 'found':
            clock.fired = True
        return found
    monkeypatch.setattr(lrc, '_exact_construction', construction)

    class Clocked(module.LocalRadiusComputer):
        def compute(self, request, progress=lambda **kwargs: None, **options):
            clock.arm(plans.pop(0))
            return super().compute(request, progress, **options)
    monkeypatch.setattr(module, 'LocalRadiusComputer', Clocked)
    return module


def _results(capsys) -> list[dict]:
    return [line['result'] for line in map(json.loads, capsys.readouterr().out.splitlines()) if line['type'] == 'result']


def _check_cut(result: dict, status: str) -> None:
    summary = result['diagnostics']['exact_fallback']
    assert result['status'] == status and deadline_flagged(result)
    assert summary['stopped_by'] == 'time_limit' and not result['diagnostics']['infeasibility_certified']
    assert (summary['layouts_found'] == 0) is (status == 'no_layout')


def _check_whole(result: dict) -> None:
    """A complete result of the fallback: eight points at least 10 mm apart, not cut, fallback layouts found."""
    import numpy as np
    xyz = np.asarray(result['layout']['xyzMm'])
    gaps = np.linalg.norm(xyz[:, None] - xyz[None], axis=2)[np.triu_indices(len(xyz), 1)]
    assert result['status'] == 'completed' and not deadline_flagged(result) and len(xyz) == 8 and gaps.min() >= 10
    assert result['diagnostics']['exact_fallback']['result'] == 'layouts_found'
    assert result['provenance']['algorithm_version'] == 'strict-radius-local/9-exact-construction-fallback'


def _serve_through_the_service(tmp_path, results):
    """Each result answered in turn by the service's warm worker (``test_serve_worker.FakeServeChild``)."""
    from .test_serve_worker import Spawner as ServeSpawner

    async def scenario():
        spawner = ServeSpawner()
        code = code_identity(str(ROOT))
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code, serve_searches=True)
        key = jobs.identity_for(submitted_request(RESCUED))[1]
        outcomes = []
        for served, result in enumerate(results, 1):
            submitted = await jobs.submit(RESCUED)
            child = spawner.children[-1]
            if served == 1:
                child.ready(0)
            child.stdout({'type': 'result', 'result': result})
            child.ready(served)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            record = json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
            outcomes.append((job.status, job.message, cache_file(tmp_path, key).exists(), record['result'] == result,
                             (await jobs.lookup(RESCUED))['hit']))
        jobs.dispose()
        return outcomes, len(spawner.children)
    return run(scenario())


def _one_shot_through_the_service(tmp_path, results):
    """Each result answered in turn by a one-request worker of the service (``radius_support.FakeChild``)."""
    async def scenario():
        spawner = Spawner()
        code = code_identity(str(ROOT))
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code)
        key = jobs.identity_for(submitted_request(RESCUED))[1]
        outcomes = []
        for result in results:
            submitted = await jobs.submit(RESCUED)
            spawner.children[-1].complete(result)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            record = json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
            outcomes.append((job.status, job.message, cache_file(tmp_path, key).exists(), record['result'] == result,
                             (await jobs.lookup(RESCUED))['hit']))
        jobs.dispose()
        return outcomes, len(spawner.children)
    return run(scenario())


def test_real_fallback_deadline_in_the_one_request_worker(monkeypatch, capsys, tmp_path):
    module = _clocked_worker(monkeypatch, ['table', 'found', None])
    results = []
    for _ in range(3):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(RESCUED)))
        assert module.main() == 0
        results += _results(capsys)
    cut_early, cut_late, whole = results
    _check_cut(cut_early, 'no_layout')
    assert cut_early['diagnostics']['exact_fallback']['nodes'] == 0
    _check_cut(cut_late, 'completed')
    _check_whole(whole)
    outcomes, children = _one_shot_through_the_service(tmp_path, results)
    assert children == 3
    assert outcomes == [('no_layout', DEADLINE_MESSAGE, False, True, False),
                        ('completed', DEADLINE_MESSAGE, False, True, False),
                        ('completed', '当前配置已计算', True, True, True)]


def test_real_fallback_deadline_in_the_serving_worker(monkeypatch, capsys, tmp_path):
    module = _clocked_worker(monkeypatch, ['table', 'found', None])
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(RESCUED) + '\n' + json.dumps(RESCUED) + '\n'
                                                  + json.dumps(RESCUED) + '\n'))
    assert module.serve() == 0
    cut_early, cut_late, whole = _results(capsys)
    _check_cut(cut_early, 'no_layout')
    _check_cut(cut_late, 'completed')
    _check_whole(whole)
    outcomes, children = _serve_through_the_service(tmp_path, [cut_early, cut_late, whole])
    assert children == 1
    assert outcomes == [('no_layout', DEADLINE_MESSAGE, False, True, False),
                        ('completed', DEADLINE_MESSAGE, False, True, False),
                        ('completed', '当前配置已计算', True, True, True)]
