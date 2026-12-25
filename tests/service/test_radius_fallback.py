"""0.3.0's exact-construction fallback through the Python service.

- A record of an earlier search version is not read (phase 4 plan, slice 5): until then a lookup also read a
  valid success of versions 8 to 11 under the key that version gave the request. A lookup reads the record of the
  request's key under the running code or computes; the library lists another key's record as not compatible.
- The surface mask: rewritten in place behind an unchanged admission pointer, it refuses the hit of a record
  (and the library marks it incompatible), and its original bytes make it a hit again; the input check reads it
  for version 3 and for every version since the work budget (``integrity.MASK_CHECKED_VERSIONS``).
- A result without a layout says whether the search proved that none exists on the candidate grid; the job's message
  says so.
- Real Ernie searches (scientific data bundle): the fallback stopped by the run's deadline in the one-request and the
  serving worker, before it found a layout and after, gives a cut result that the service keeps in ``job.json`` and
  never publishes; the same request without a deadline completes through the fallback and is published. At the 30 s
  limit, a deadline passed in the last spacing-table block or the last short depth-first stretch of a request the
  fallback proves infeasible gives a cut ``no_layout`` without a proof, never published or found by a lookup.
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

from eeglayoutlab.jobs.identity import IdentityError, request_key  # noqa: E402
from eeglayoutlab.jobs.integrity import MASK_CHECKED_VERSIONS, InputIntegrity  # noqa: E402
from eeglayoutlab.jobs.kinds import DEADLINE_MESSAGE, deadline_flagged, local_compute_adapter  # noqa: E402
from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache, code_identity, normalize_request, submitted_request  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.radius_sweep import expand, normalize_sweep  # noqa: E402
from eeglayoutlab.server.radius_sweeps import SweepService  # noqa: E402

from .library_support import radius_result, write, write_cache  # noqa: E402
from .radius_support import OTHER, REQUEST, Spawner, code_root, make_jobs, result_for, until  # noqa: E402
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

ROOT = Path(__file__).resolve().parents[2]
V8 = 'strict-radius-local/8-work-budget'
V9 = 'strict-radius-local/9-exact-construction-fallback'
V10 = 'strict-radius-local/10-final-deadline-check'
V11 = 'strict-radius-local/11-field-objective'
V12 = 'strict-radius-local/12-shared-spacing'
CURRENT_VERSION = 'strict-radius-local/13-own-stage-merit'
FINISHED = '2026-11-30T12:00:00Z'
MASK = 'data/external/admission.npz'  # library_support.forward_inputs' surface mask


def run(coroutine):
    return asyncio.run(coroutine)


def cache_file(root: Path, key: str) -> Path:
    return root / RADIUS_JOBS / key / 'cache.json'


def compat_jobs(root: Path, spawner=None, **options):
    """``RadiusJobs`` on a code root with the real code identity and the input check on; also the provenance the
    results of this tree's version carry there."""
    provenance = {**code_root(root), 'algorithm_version': CURRENT_VERSION}
    inputs = InputIntegrity(str(root))
    jobs = make_jobs(root, spawner if spawner is not None else Spawner(), get_identity=lambda: code_identity(str(root)),
                     verify_inputs=lambda result: inputs.verify(result['provenance']), **options)
    return jobs, provenance


def write_earlier(root: Path, jobs, provenance: dict, request: dict = REQUEST, version: str = V9) -> tuple[str, Path]:
    """A valid, successful record of the search version ``version`` for ``request``, under the key a tree whose
    search module had other bytes gave it (one module of the radius worker's closure, which is the code of the
    identity); returns the key and the file."""
    canonical = normalize_request(request)
    identity, current = jobs.identity_for(canonical)
    module = 'eeglayoutlab.core.search.local_radius'
    assert module in identity['code'] and list(identity['code']) == list(code_identity(str(root)))
    then = {**identity, 'code': {**identity['code'], module: hashlib.sha256(version.encode()).hexdigest()}}
    key = request_key(canonical, then)
    assert key != current
    result = radius_result(canonical, {**provenance, 'algorithm_version': version, 'code_sha256': then['code']})
    return key, write_cache(root, key, canonical, result, FINISHED)


def current_result(provenance: dict, request: dict = REQUEST) -> dict:
    return radius_result(request, provenance)


# --- Records of earlier search versions ---------------------------------------------------------------------------

@pytest.mark.parametrize('version', [V11, V10, V9, V8])
def test_a_record_of_an_earlier_search_version_is_not_read(tmp_path, version):
    """A valid success of an earlier version lies under the key that version gave the request. A lookup of the
    request misses, a submission computes under the current key, the queue's adapter and a sweep's expansion name
    the current key, and the library lists the record as not compatible; the record is left as it is."""
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        earlier, file = write_earlier(tmp_path, jobs, provenance, version=version)
        before = file.read_bytes()
        request = submitted_request(REQUEST)
        current = jobs.identity_for(request)[1]
        assert jobs.read_cache(earlier, request) is not None  # a valid record, as records go
        assert await jobs.lookup(REQUEST) == {'hit': False}
        assert local_compute_adapter(jobs).context(request)[1] == current
        library = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs)
        rows = {row['id']: row['compatible'] for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows == {earlier: False}
        started = await jobs.submit(REQUEST)
        assert started['job']['key'] == current and len(spawner.children) == 1
        spawner.children[0].complete(current_result(provenance))
        await until(lambda: jobs.active is None)
        assert (await jobs.lookup(REQUEST))['job']['key'] == current and cache_file(tmp_path, current).exists()
        rows = {row['id']: row['compatible'] for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows == {earlier: False, current: True}
        assert file.read_bytes() == before
        jobs.dispose()
    run(scenario())


def test_the_queue_and_a_sweep_name_the_current_key_beside_an_earlier_record(tmp_path):
    async def scenario():
        jobs, provenance = compat_jobs(tmp_path)
        earlier, _ = write_earlier(tmp_path, jobs, provenance)
        current = jobs.identity_for(submitted_request(REQUEST))[1]
        # The queue's adapter keys the receipt with the current key, and its lookup misses.
        adapter = local_compute_adapter(jobs)
        prepared = await adapter.prepare(REQUEST)
        assert prepared['key'] == prepared['ctx']['key'] == current != earlier
        assert (await adapter.lookup(prepared))['hit'] is False
        # A sweep's run of a request with an earlier record has the current key and no stored result.
        canonical = normalize_sweep({'electrode_counts': [64], 'radii_mm': [35],
                                     'regions': [{'mode': 'preset', 'mask_codes': ['PL', 'PR']}]})
        [run_request] = [run_record['request'] for run_record in expand(canonical)]
        sweep_earlier, _ = write_earlier(tmp_path, jobs, provenance, run_request)
        [(record, stored)] = SweepService._expand_sync(types.SimpleNamespace(radius=jobs), canonical)
        assert record['key'] == jobs.identity_for(submitted_request(run_request))[1] != sweep_earlier and stored is False
        jobs.dispose()
    run(scenario())


# --- The surface mask behind an unchanged admission pointer --------------------------------------------------------

def test_a_mask_rewritten_behind_its_pointer_refuses_the_records_that_were_hits(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        files = {}
        for raw in (REQUEST, OTHER, {**REQUEST, 'radius_mm': 45}):
            canonical = normalize_request(raw)
            key = jobs.identity_for(submitted_request(canonical))[1]
            files[key] = (canonical, write_cache(tmp_path, key, canonical, current_result(provenance, canonical), FINISHED))
        assert len(files) == 3
        before = {key: file.read_bytes() for key, (_, file) in files.items()}
        pointer = tmp_path / 'results/v2/current_surface_admissibility.json'
        pointer_bytes, mask = pointer.read_bytes(), tmp_path / MASK
        original = mask.read_bytes()
        library = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs)

        async def hits():
            jobs.jobs.clear()
            found = {}
            for key, (raw, _) in files.items():
                try:
                    found[key] = (await jobs.lookup(raw))['job']['key']
                except IdentityError as error:
                    found[key] = str(error)
            rows = {row['id']: row['compatible'] for row in library.list()['records'] if row['dataset_id'] == 'cache'}
            return found, {key: rows[key] for key in files}

        assert await hits() == ({key: key for key in files}, {key: True for key in files})
        mask.write_bytes(b'another mask')  # the pointer, and so every key, unchanged
        assert pointer.read_bytes() == pointer_bytes
        changed = '本地前向数据发生变化，不能使用旧缓存；请核对模型文件'
        assert await hits() == ({key: changed for key in files}, {key: False for key in files})
        assert library.list()['warnings']
        mask.write_bytes(original)
        assert await hits() == ({key: key for key in files}, {key: True for key in files})
        assert {key: file.read_bytes() for key, (_, file) in files.items()} == before and spawner.children == []
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('version, checked', [
    ('strict-radius-local/3', True), ('strict-radius-local/3-external-exposure', True), (V8, True), (V9, True),
    (V12, True), (CURRENT_VERSION, True), ('strict-radius-local/7-variable-count', False)])
def test_the_input_check_reads_the_surface_mask_of_3_and_of_every_version_since_8(tmp_path, version, checked):
    provenance = {**code_root(tmp_path), 'algorithm_version': version}
    inputs = InputIntegrity(str(tmp_path))
    inputs.verify(provenance)
    original = (tmp_path / MASK).read_bytes()
    (tmp_path / MASK).write_bytes(b'another mask')
    if checked:
        with pytest.raises(IdentityError, match='本地前向数据发生变化'):
            inputs.verify(provenance)
    else:
        inputs.verify(provenance)
    (tmp_path / MASK).write_bytes(original)
    inputs.verify(provenance)


# --- A proof that no layout exists --------------------------------------------------------------------------------

def test_a_proven_no_layout_says_so_and_an_unproven_one_does_not(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        no_layout = {'status': 'no_layout', 'request': REQUEST, 'layout': None, 'metrics': None}
        for diagnostics, message in (({'infeasibility_certified': True}, '已证明当前候选网格上不存在64点布局'),
                                     ({'infeasibility_certified': False}, '本次搜索预算内未构造出64点布局'),
                                     (None, '本次搜索预算内未构造出64点布局')):
            for path in (tmp_path / RADIUS_JOBS).glob('*/cache.json'):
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
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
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
    assert result['provenance']['algorithm_version'] == CURRENT_VERSION


def _serve_through_the_service(tmp_path, results, request=RESCUED):
    """Each result answered in turn by the service's warm worker (``test_serve_worker.FakeServeChild``)."""
    from .test_serve_worker import Spawner as ServeSpawner

    async def scenario():
        spawner = ServeSpawner()
        code = code_identity(str(ROOT))
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code, serve_searches=True)
        key = jobs.identity_for(submitted_request(request))[1]
        outcomes = []
        for served, result in enumerate(results, 1):
            submitted = await jobs.submit(request)
            child = spawner.children[-1]
            if served == 1:
                child.ready(0)
            child.stdout({'type': 'result', 'result': result})
            child.ready(served)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            record = json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
            outcomes.append((job.status, job.message, cache_file(tmp_path, key).exists(), record['result'] == result,
                             (await jobs.lookup(request))['hit']))
        jobs.dispose()
        return outcomes, len(spawner.children)
    return run(scenario())


def _one_shot_through_the_service(tmp_path, results, request=RESCUED):
    """Each result answered in turn by a one-request worker of the service (``radius_support.FakeChild``)."""
    async def scenario():
        spawner = Spawner()
        code = code_identity(str(ROOT))
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code)
        key = jobs.identity_for(submitted_request(request))[1]
        outcomes = []
        for result in results:
            submitted = await jobs.submit(request)
            spawner.children[-1].complete(result)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            record = json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
            outcomes.append((job.status, job.message, cache_file(tmp_path, key).exists(), record['result'] == result,
                             (await jobs.lookup(request))['hit']))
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


# --- Real Ernie searches: a deadline passed in the fallback's last stretch, at the 30 s limit ------------------------

# Proven infeasible on the candidate grid by the fallback; its last centre tuple's search has fewer nodes than one
# check interval, so before 10 a deadline passed in it went unread.
PROVEN = {'region_count': 1, 'radius_mm': 15, 'mode': 'preset', 'mask_codes': ['OR'], 'electrode_count': 8,
          'min_spacing_mm': 10}
LIMIT = {'time_limit_seconds': 30}


class _LimitClock:
    """``time`` for the search module at the 30 s limit, armed per search: the run starts at 0 s (its deadline is 30 s)
    and reads 29.999 s until the planned crossing, 30.001 s after. ``last_block``: during the last block of the last
    spacing table the fallback builds; ``last_stretch``: in the last depth-first search, after its last node check (or,
    with fewer nodes than one check interval, after its table's last check); ``None``: never, which also teaches the
    clock how many searches the fallback runs and how many nodes the last one takes."""

    def __init__(self):
        self.mode, self.now, self.calls, self.searches, self.last_nodes = None, None, 0, None, None

    def arm(self, mode):
        self.mode, self.now, self.calls = mode, None, 0

    def cross(self):
        self.now = 30.001

    def last(self, mode):
        return self.mode == mode and self.calls == self.searches and self.now == 29.999

    def perf_counter(self):
        if self.now is None:  # the run's start
            self.now = 29.999
            return 0.0
        now = self.now
        if self.last('last_stretch') and self.last_nodes >= self._interval:
            frame = sys._getframe(1)
            while frame is not None and frame.f_code.co_name != 'place':
                frame = frame.f_back
            if frame is not None and frame.f_locals.get('nodes') == self.last_nodes // self._interval * self._interval:
                self.cross()
        return now


def _limit_worker(monkeypatch):
    from test_local_radius_compute import _radius_worker
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    import numpy as np
    module = _radius_worker(monkeypatch, ROOT)
    clock = _LimitClock()
    clock._interval = lrc.EXACT_CONSTRUCTION_CHECK_NODES
    # The run's clock is read by the computer (its start and deadline) and by the search: one clock for both.
    from eeglayoutlab.workflows import radius_search
    monkeypatch.setattr(radius_search, 'time', clock)
    monkeypatch.setattr(lrc, 'time', clock)
    real_search, real_table, real_norm = lrc._exact_construction, lrc._spacing_compatibility, np.linalg.norm

    def search(*args, **options):
        clock.calls += 1
        found = real_search(*args, **options)
        if clock.mode is None:
            clock.searches, clock.last_nodes = clock.calls, found[1]
        return found

    def table(*args, **options):
        built = real_table(*args, **options)
        if clock.last('last_stretch') and clock.last_nodes < clock._interval:
            clock.cross()  # the whole search is its last stretch: it starts at 29.999 s and ends past 30 s
        return built

    def norm(*args, **options):
        value = real_norm(*args, **options)
        caller = sys._getframe(1)
        if (clock.last('last_block') and caller.f_code.co_name == '_spacing_compatibility'
                and caller.f_locals['high'] == len(caller.f_locals['points'])):
            clock.cross()
        return value
    monkeypatch.setattr(lrc, '_exact_construction', search)
    monkeypatch.setattr(lrc, '_spacing_compatibility', table)
    monkeypatch.setattr(np.linalg, 'norm', norm)
    plans = [None, 'last_block', 'last_stretch']

    class Clocked(module.LocalRadiusComputer):
        def compute(self, request, progress=lambda **kwargs: None, **options):
            clock.arm(plans.pop(0))
            return super().compute(request, progress, **options)
    monkeypatch.setattr(module, 'LocalRadiusComputer', Clocked)
    return module, clock


def _check_boundary(whole: dict, cut_block: dict, cut_stretch: dict, clock: _LimitClock) -> None:
    assert whole['status'] == 'no_layout' and whole['diagnostics']['infeasibility_certified']
    assert not deadline_flagged(whole) and whole['message'].startswith('已穷举')
    assert whole['provenance']['algorithm_version'] == CURRENT_VERSION
    assert clock.searches >= 1 and 0 < clock.last_nodes < clock._interval
    for cut, nodes in ((cut_block, 0), (cut_stretch, clock.last_nodes)):
        diagnostics = cut['diagnostics']
        assert cut['status'] == 'no_layout' and deadline_flagged(cut) and cut['elapsed_seconds'] > 30
        assert not diagnostics['infeasibility_certified'] and not cut['message'].startswith('已穷举')
        assert not diagnostics['center_selection'].get('infeasibility_certified')
        summary = diagnostics['exact_fallback']
        assert summary['stopped_by'] == 'time_limit' and summary['result'] == 'not_found'
        last = [a for a in diagnostics['attempts'] if a.get('trial') == 'exact_fallback'][-1]
        assert (last['outcome'], last['nodes']) == ('stopped', nodes)


BOUNDARY_OUTCOMES = [('no_layout', DEADLINE_MESSAGE, False, True, False),
                     ('no_layout', DEADLINE_MESSAGE, False, True, False),
                     ('no_layout', '已证明当前候选网格上不存在8点布局', True, True, True)]


def test_real_final_deadline_checks_in_the_one_request_worker(monkeypatch, capsys, tmp_path):
    module, clock = _limit_worker(monkeypatch)
    results = []
    for _ in range(3):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps({**PROVEN, **LIMIT})))
        assert module.main() == 0
        results += _results(capsys)
    whole, cut_block, cut_stretch = results
    _check_boundary(whole, cut_block, cut_stretch, clock)
    # The cut results first: neither is published nor found; then the proof, published and found.
    outcomes, children = _one_shot_through_the_service(tmp_path, [cut_block, cut_stretch, whole], PROVEN)
    assert children == 3 and outcomes == BOUNDARY_OUTCOMES


def test_real_final_deadline_checks_in_the_serving_worker(monkeypatch, capsys, tmp_path):
    module, clock = _limit_worker(monkeypatch)
    monkeypatch.setattr(sys, 'stdin', io.StringIO(''.join(json.dumps({**PROVEN, **LIMIT}) + '\n' for _ in range(3))))
    assert module.serve() == 0
    whole, cut_block, cut_stretch = _results(capsys)
    _check_boundary(whole, cut_block, cut_stretch, clock)
    outcomes, children = _serve_through_the_service(tmp_path, [cut_block, cut_stretch, whole], PROVEN)
    assert children == 1 and outcomes == BOUNDARY_OUTCOMES
