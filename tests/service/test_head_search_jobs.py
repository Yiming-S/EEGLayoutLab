"""The radius jobs of a search on another head (plan 0005 slice 15, spec D1c), with a stub worker process.

A head request spawns the native interpreter with the head worker's module (``--head-root P`` for a personal
head) and never the warm worker; a refusal line fails the job with the service's message; a personal job's texts name
the workspace ``workspace:``; the provenance code check covers the head worker's closure, module by module (phase 4
plan, slice 5: the worker reports ``{module name: sha256}`` over its closure). The library lists a head search
it cannot identify as not compatible, without a warning; the electrode editor, signal simulation (also a project
snapshot's ``simulation`` flag) and the comparison groups keep head searches apart from Ernie's.
"""
from __future__ import annotations

import asyncio
import functools
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
from typing import Any

import pytest
import worker_files

from eeglayoutlab.core.pareto import comparison_group
from eeglayoutlab.jobs import editor_records, radius as radius_module, reception_records
from eeglayoutlab.jobs.editor import NOT_A_PARENT, EditorContextError, EditorJobs
from eeglayoutlab.jobs.head_search import HEAD_WORKER, SHARED_SCHEMA, SHARED_WORKER, SHARED_WORKER_SCRIPT
from eeglayoutlab.jobs.library import Library, head_label
from eeglayoutlab.jobs.personal_heads import PersonalHeadDirectory
from eeglayoutlab.jobs.radius import HEAD_WORKER_SCRIPT, RadiusCache, RadiusJobs
from eeglayoutlab.jobs.reception import NOISE, ReceptionError, assert_independent_noise_parent
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.workspace_projects import ProjectService

from .library_support import radius_result, sha, spacing_row, write_cache
from .radius_support import Spawner, line, until
from .test_head_search_identity import NATIVE, head_search_root
from .test_personal_head_identity import PERSONAL
from .key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force

# A 64-electrode request, so that library_support's results fit it.
K64 = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']}
HEAD = {**K64, 'head_id': 'ixi002'}
OWN = {**K64, 'head_id': PERSONAL}
GENERIC = '计算未成功完成；错误记录已保存，可重新计算'
SHARE = {'type': 'error', 'code': 'head_region_share', 'site': 'AR', 'kept': 764, 'needed': 32, 'candidates': 835,
         'share': 764 / 835}


def run_async(function: Any) -> Any:
    """A test written as a coroutine, run on its own event loop (as test_radius.py runs its cases)."""
    @functools.wraps(function)
    def run(*args: Any, **kwargs: Any) -> Any:
        return asyncio.run(function(*args, **kwargs))
    return run


def jobs_for(tmp_path: Path, **options: Any) -> tuple[RadiusJobs, Spawner, str, Path]:
    root, workspace = head_search_root(tmp_path)
    spawner = Spawner()
    options.setdefault('verify_inputs', lambda result: None)
    # radius_support's children speak the one-request protocol only; the warm worker is test_serve_worker.py's.
    options.setdefault('serve_searches', False)
    jobs = RadiusJobs(root, 'python3', spawn=spawner, get_identity=lambda: {}, timeout_ms=3000, native_python=NATIVE,
                      personal_heads=PersonalHeadDirectory(str(workspace)), **options)
    return jobs, spawner, root, workspace


def worker_code(root: str, worker: str) -> dict:
    """What the worker ``worker`` on ``root`` reports in ``provenance.code_sha256``: ``{module name: sha256}`` over
    its import closure, then the resources its modules declare (phase 4, slice 13, step 3), hashed from the root's
    files as the worker hashes them."""
    return {name: sha((Path(root) / path).read_bytes())
            for name, path in {**worker_files.closure_paths(worker), **worker_files.resource_paths(worker)}.items()}


def head_code(root: str) -> dict:
    """The code a head worker on ``root`` reports, for an R head and a personal one alike: its closure holds
    ``personal_head`` for every head."""
    return worker_code(root, HEAD_WORKER)


async def submitted(jobs: RadiusJobs, request: dict) -> Any:
    answer = await jobs.submit(request)
    return jobs.jobs[answer['job']['id']]


async def finished(job: Any) -> None:
    await until(lambda: job.done is not None and job.done.done())


@run_async
async def test_an_r_head_job_runs_the_head_worker_under_the_native_interpreter(tmp_path):
    jobs, spawner, root, _workspace = jobs_for(tmp_path)
    job = await submitted(jobs, HEAD)
    (child,) = spawner.children
    assert child.executable == NATIVE and child.args == worker_files.command(root, HEAD_WORKER_SCRIPT)
    assert jsjson.parse(child.inputs[0].decode()) == HEAD
    assert job.identity['head']['schema'] == 'head-radius-search/1'
    # The identity's code is the head worker's closure (the service was given an empty radius code identity), and it
    # is what the worker reports, module for module.
    code = head_code(root)
    assert job.identity['code'] == code and list(job.identity['code']) == sorted(code) and len(code) > 40
    assert {'eeglayoutlab.workflows.head_search', 'eeglayoutlab.workflows.personal_head',
            'eeglayoutlab.workers.run_head_radius_compute'} <= set(code)
    child.complete(radius_result(HEAD, {'code_sha256': code}))
    await finished(job)
    assert job.status == 'completed' and job.message == '当前配置已计算'
    cache = jsjson.parse((Path(root) / RADIUS_JOBS / job.key / 'cache.json').read_text())
    assert cache['request'] == HEAD and jobs.read_cache(job.key, HEAD) is not None


@run_async
async def test_a_joint_radius_job_keys_every_head_and_rejects_a_subthreshold_spacing(tmp_path):
    jobs, spawner, root, workspace = jobs_for(tmp_path, serve_searches=True)
    # The joint worker's own module and entry, with bytes of their own (the root holds a stand-in for every module).
    files = worker_files.closure_paths(SHARED_WORKER)
    for module in ('eeglayoutlab.workflows.shared_radius_search', 'eeglayoutlab.workers.run_shared_radius_compute'):
        (Path(root) / files[module]).write_text('shared worker code')
    assert files['eeglayoutlab.workers.run_shared_radius_compute'] == SHARED_WORKER_SCRIPT
    request = {**K64, 'objective_mode': 'field', 'min_spacing_mm': 3.85,
               'design_head_ids': ['ixi002', PERSONAL]}
    joint = await submitted(jobs, request)
    folder = os.path.realpath(workspace / 'heads' / PERSONAL)
    child = spawner.children[-1]
    assert child.executable == NATIVE and joint.serve is False
    assert child.args == worker_files.command(root, SHARED_WORKER_SCRIPT, '--head-root', f'{PERSONAL}={folder}')
    assert jsjson.parse(child.inputs[0].decode()) == request
    # Every head of the cohort is a package of ``data``, the personal one from its folder; no row is left. (These
    # jobs are given their code identity, which stands for the fixed inputs and the base package: no ``base``.)
    assert list(joint.identity['data']) == ['head-ixi002', f'head-{PERSONAL}']
    assert joint.identity['shared_heads'] == {'schema': 'shared-radius-search/1'}  # no ``digests``: slice 14
    assert joint.key != jobs.identity_for({**request, 'min_spacing_mm': 3.86})[1]
    # The code of a joint search is the joint worker's closure: the head search's modules without the head worker's
    # entry, with the joint search's module and entry.
    code = worker_code(root, SHARED_WORKER)
    assert joint.identity['code'] == code and list(joint.identity['code']) == sorted(code)
    assert set(code) == {*files, *worker_files.resource_paths(SHARED_WORKER)}
    assert code['eeglayoutlab.workflows.shared_radius_search'] == sha('shared worker code')
    assert set(code) - set(head_code(root)) == {'eeglayoutlab.workflows.shared_radius_search',
                                               'eeglayoutlab.workers.run_shared_radius_compute'}
    assert set(head_code(root)) - set(code) == {'eeglayoutlab.workers.run_head_radius_compute'}

    def result(spacing: float) -> dict:
        return radius_result(request, {
            'code_sha256': code,
            'shared_search': {
                'schema': SHARED_SCHEMA, 'design_head_ids': request['design_head_ids'],
                'spacing_mm': 3.85, 'template_minimum_spacing_mm': 4.2,
                'heads': [{'head_id': 'ixi002', 'minimum_spacing_mm': spacing, 'metrics': {'field_relative': 0.8}},
                          {'head_id': PERSONAL, 'minimum_spacing_mm': 4.2, 'metrics': {'field_relative': 0.81}}],
            },
        })

    child.complete(result(3.849))
    await finished(joint)
    assert joint.status == 'failed' and '共用布局的逐头模间距' in joint.message
    assert jobs.read_cache(joint.key, request) is None

    retry = await submitted(jobs, request)
    spawner.children[-1].complete(result(3.851))
    await finished(retry)
    assert retry.status == 'completed' and retry.key == joint.key
    assert jobs.read_cache(retry.key, request) is not None


@run_async
async def test_a_personal_job_adds_its_folder_resolved_at_the_spawn(tmp_path):
    jobs, spawner, root, workspace = jobs_for(tmp_path)
    job = await submitted(jobs, OWN)
    (child,) = spawner.children
    folder = os.path.realpath(workspace / 'heads' / PERSONAL)
    assert child.args == worker_files.command(root, HEAD_WORKER_SCRIPT, '--head-root', folder)
    assert job.identity['code'] == head_code(root)  # no module is added for a personal head
    child.complete(radius_result(OWN, {'code_sha256': head_code(root)}))
    await finished(job)
    assert job.status == 'completed'
    # A head no longer ready at the spawn fails the job with the service's message, without a process.
    other, spawner, root, workspace = jobs_for(tmp_path / 'again')
    real = other._head_arguments

    async def removed(job: Any) -> list:
        shutil.rmtree(workspace / 'heads' / PERSONAL)
        return await real(job)
    other._head_arguments = removed
    job = await submitted(other, OWN)
    await finished(job)
    assert job.status == 'failed' and job.message == '该个人头模不在此工作区或尚未构建完成' and not spawner.children


class _Warm:
    """A warm worker that is idle: ``retire`` is recorded."""
    closed = False
    busy = False

    def __init__(self):
        self.retired = 0

    def retire(self) -> None:
        self.retired += 1


@run_async
async def test_a_head_job_never_takes_the_warm_worker_and_retires_it(tmp_path):
    """Not as a sweep's run nor, since batch 2, as a search of a service that serves every Ernie search."""
    jobs, spawner, root, _workspace = jobs_for(tmp_path, serve_searches=True)
    jobs.serve_keys.add(jobs.identity_for(HEAD)[1])
    warm = _Warm()
    jobs._serve = warm
    job = await submitted(jobs, HEAD)
    assert job.serve is False and warm.retired == 1 and jobs._serve is None
    (child,) = spawner.children
    assert '--serve' not in child.args and child.args[:3] == worker_files.command(root, HEAD_WORKER_SCRIPT)
    child.complete(radius_result(HEAD, {'code_sha256': head_code(root)}))
    await finished(job)
    assert job.status == 'completed'
    # An Ernie job of the same root spawns the warm radius worker under the compute interpreter.
    job = await submitted(jobs, K64)
    assert job.serve is True and spawner.children[-1].executable == 'python3'
    assert spawner.children[-1].args == worker_files.command(root, radius_module.WORKER_SCRIPT, '--serve')
    jobs.dispose()


@run_async
@pytest.mark.parametrize('event, message', [
    (SHARE, '头模 ixi002 上 AR 区只保留了 91.4% 的候选电极位置（下限80%）；此配置不在该头模上搜索'),
    ({**SHARE, 'code': 'head_region_capacity', 'kept': 3},
     '头模 ixi002 上 AR 区只剩 3 个候选电极位置，少于该区需要的 32 个电极；此配置不在该头模上搜索'),
    ({'type': 'error', 'code': 'head_reference_screen'}, '头模 ixi002 上映射后的标准64参照未通过映射筛选；该头模不用于搜索'),
    ({**SHARE, 'site': 'XX'}, GENERIC),
    ({**SHARE, 'share': 1.5}, GENERIC),
    ({'type': 'error', 'code': 'compute_error', 'message': 'boom'}, GENERIC),
])
async def test_a_refusal_line_fails_the_job_with_the_service_s_message(tmp_path, event, message):
    jobs, spawner, _root, _workspace = jobs_for(tmp_path)
    job = await submitted(jobs, HEAD)
    (child,) = spawner.children
    child.stdout(line({'type': 'progress', 'stage': 'head', 'message': '映射候选电极位置到头模 ixi002',
                       'progress': 0.15}))
    child.stdout(line(event))
    child.close(2 if event.get('code') != 'compute_error' else 1)
    await finished(job)
    assert job.status == 'failed' and job.message == message
    assert jobs.read_cache(job.key, HEAD) is None
    # The refusal is not cached: the same request runs the worker again.
    again = await submitted(jobs, HEAD)
    assert len(spawner.children) == 2 and again.status == 'running'


@run_async
async def test_a_refusal_line_of_an_ernie_job_is_a_failure_like_any_other(tmp_path):
    jobs, spawner, _root, _workspace = jobs_for(tmp_path)
    job = await submitted(jobs, K64)
    spawner.children[0].stdout(line({**SHARE, 'site': 'AR'}))
    spawner.children[0].close(2)
    await finished(job)
    assert job.message == GENERIC


@run_async
async def test_a_personal_job_names_the_workspace_only_as_workspace(tmp_path):
    jobs, spawner, root, workspace = jobs_for(tmp_path)
    job = await submitted(jobs, OWN)
    (child,) = spawner.children
    bases = sorted({str(workspace), os.path.realpath(workspace)}, key=len, reverse=True)
    child.stdout(line({'type': 'progress', 'progress': 0.5, 'message': f'reading {bases[0]}/heads/{PERSONAL}/x'}))
    await until(lambda: job.message.startswith('reading '))
    assert job.message == f'reading workspace:heads/{PERSONAL}/x'
    child.stdout(f'log {bases[-1]}/heads\n')
    child.stderr(f'Traceback: {bases[-1]}/heads/{PERSONAL}/results failed\n')
    child.stdout(line({'type': 'error', 'code': 'compute_error', 'message': f'{bases[0]} missing'}))
    child.close(1)
    await finished(job)
    text = (Path(job.batch) / 'job.json').read_text(encoding='utf-8')
    assert job.status == 'failed' and 'workspace:heads' in text
    assert not any(base in text for base in bases)
    request = (Path(job.batch) / 'request.json').read_text(encoding='utf-8')
    assert not any(base in request for base in bases) and f'"head-{PERSONAL}"' in request


CHANGED = '计算结果校验失败：任务排队后科学代码已变化'


@run_async
@pytest.mark.parametrize('module', [
    'eeglayoutlab.workflows.head_search', 'eeglayoutlab.workflows.personal_head',  # what only a head search imports
    'eeglayoutlab.workers.run_head_radius_compute',                              # the worker's entry
    'eeglayoutlab.workflows.radius_search', 'eeglayoutlab.forward.forward_pilot',          # shared with the radius search
    'eeglayoutlab', 'eeglayoutlab.workflows',                                    # the packages above them
])
async def test_the_provenance_code_check_covers_the_head_search_code(tmp_path, module):
    """One byte of any module of the head worker's closure, changed after the job was queued, fails the check: the
    worker reports the closure it ran, and the identity holds the one the key was formed with."""
    jobs, spawner, root, _workspace = jobs_for(tmp_path)
    job = await submitted(jobs, HEAD)
    path = Path(root) / worker_files.closure_paths(HEAD_WORKER)[module]
    path.write_bytes(path.read_bytes() + b'#')
    reported = head_code(root)
    assert {name for name in reported if reported[name] != job.identity['code'][name]} == {module}
    spawner.children[0].complete(radius_result(HEAD, {'code_sha256': reported}))
    await finished(job)
    assert job.status == 'failed' and job.message == CHANGED
    assert jobs.read_cache(job.key, HEAD) is None


@run_async
async def test_the_provenance_code_check_reads_module_names_of_the_identity_only(tmp_path):
    # A file in no closure of the head worker changed while the job ran: the result stands.
    jobs, spawner, root, _workspace = jobs_for(tmp_path / 'unrelated')
    job = await submitted(jobs, HEAD)
    others = worker_files.closure_paths()
    assert 'eeglayoutlab.workflows.source_reception' not in job.identity['code']
    for relative in (others['eeglayoutlab.workflows.source_reception'], 'src/eeglayoutlab/unlisted.py',
                     'scripts/run_head_radius_compute.py'):
        (Path(root) / relative).parent.mkdir(parents=True, exist_ok=True)
        (Path(root) / relative).write_text('changed', encoding='utf-8')
    spawner.children[0].complete(radius_result(HEAD, {'code_sha256': head_code(root)}))
    await finished(job)
    assert job.status == 'completed' and jobs.read_cache(job.key, HEAD) is not None
    # A worker that names its code another way fails the check, the digests being right: a file path (the workers'
    # lists of before the slice), and a module the identity does not hold.
    path = 'src/eeglayoutlab/workflows/head_search.py'
    for name, extra in (('path', {path: sha((Path(root) / path).read_bytes())}),
                        ('module', {'eeglayoutlab.workflows.source_reception': sha('changed')})):
        jobs, spawner, root, _workspace = jobs_for(tmp_path / name)
        job = await submitted(jobs, HEAD)
        spawner.children[0].complete(radius_result(HEAD, {'code_sha256': {**head_code(root), **extra}}))
        await finished(job)
        assert job.status == 'failed' and job.message == CHANGED, name


def _library(root: str, radius: RadiusCache) -> Library:
    return Library(root, SimpleNamespace(python='python3', native_python=NATIVE), radius=radius)


def _rows(library: Library) -> tuple[dict, list]:
    listed = library.list()
    return {row['id']: row for row in listed['records'] if row.get('dataset_id') == 'cache'}, listed['warnings']


def test_the_library_lists_a_head_search_it_cannot_identify_as_not_compatible(tmp_path):
    jobs, _spawner, root, workspace = jobs_for(tmp_path)
    keys = {}
    for name, request in (('ernie', K64), ('head', HEAD), ('own', OWN)):
        keys[name] = jobs.identity_for(request)[1]
        write_cache(Path(root), keys[name], request, radius_result(request), '2026-11-30T10:00:00.000Z')
    rows, warnings = _rows(_library(root, jobs))
    assert {name: rows[key]['compatible'] for name, key in keys.items()} == {'ernie': True, 'head': True, 'own': True}
    # The label ends with the head (a personal head by its id), as the interface's title does; Ernie's is unchanged.
    assert {name: rows[key]['label'] for name, key in keys.items()} == {
        'ernie': '2区 · AL + AR · 半径≤35 mm', 'head': '2区 · AL + AR · 半径≤35 mm · 头模：ixi002',
        'own': f'2区 · AL + AR · 半径≤35 mm · 头模：{PERSONAL}'}
    assert [head_label(value) for value in ('ixi002', PERSONAL, '', None, 2)] == [
        '头模：ixi002', f'头模：{PERSONAL}', '', '', '']
    # The installation checks treat a head search as a Python-only row (helpers/key-parity.mjs spacingRow).
    assert [spacing_row(rows[key]) for key in keys.values()] == [False, True, True]
    # The personal head deleted: listed, not compatible, no new warning; the others unchanged.
    shutil.rmtree(workspace / 'heads' / PERSONAL)
    after, later = _rows(_library(root, jobs))
    assert {name: after[key]['compatible'] for name, key in keys.items()} == {'ernie': True, 'head': True, 'own': False}
    assert later == warnings and after[keys['ernie']] == rows[keys['ernie']]
    # A cache without the native interpreter lists both head searches as not compatible, the Ernie record as before.
    plain_cache = RadiusCache(root, 'python3', get_identity=lambda: {}, verify_inputs=lambda result: None)
    plain, plain_warnings = _rows(_library(root, plain_cache))
    expected = {'ernie': True, 'head': False, 'own': False}
    assert {name: plain[key]['compatible'] for name, key in keys.items()} == expected
    assert plain_warnings == warnings
    # The library's own cache (no radius jobs wired) has the native interpreter and no workspace.
    own = Library(root, SimpleNamespace(python='python3', native_python=NATIVE)).radius
    assert own.native_python == NATIVE and own.personal_heads is None


class _Store:
    def keys(self, kind: str) -> list:
        return []


class _Listing:
    """A library whose listing is ``rows`` and whose full records have saved region boundaries."""

    root = '/nowhere'
    store = _Store()

    def __init__(self, rows: list):
        self.rows = rows

    def list(self) -> dict:
        return {'records': self.rows, 'warnings': []}

    def get(self, id: str, refresh: bool = True) -> dict:
        return {'layout': {'regionPatchVertexIndices': [[1]], 'xyzMm': [[0, 0, i] for i in range(64)]}}


def test_editor_signal_simulation_and_comparison_keep_head_searches_apart():
    ernie = {'id': 'e', 'dataset_id': 'cache', 'status': 'completed', 'compatible': True, 'request': K64}
    head = {'id': 'h', 'dataset_id': 'cache', 'status': 'completed', 'compatible': True, 'request': HEAD}
    library = _Listing([ernie, head])
    assert [row['id'] for row in editor_records.parents(library)] == ['e']
    assert [row['id'] for row in reception_records.reception_layouts(library)['records']] == ['e']
    assert_independent_noise_parent({'request': K64})
    with pytest.raises(ReceptionError, match=NOISE):
        assert_independent_noise_parent({'request': HEAD})
    parent = {'status': 'completed', 'request': HEAD,
              'layout': {'regionPatchVertexIndices': [[1]], 'xyzMm': [[0, 0, i] for i in range(64)]}}
    with pytest.raises(EditorContextError, match=NOT_A_PARENT):
        EditorJobs._parent_digest({'action': 'preview'}, parent)
    evaluation = {'dataset_id': 'design_evaluation', 'status': 'completed', 'request': {},
                  'evaluation_condition': {'head_id': 'ixi002'}}
    assert comparison_group(head) == comparison_group(evaluation) != comparison_group(ernie)
    assert jsjson.parse(comparison_group(head))['head'] == 'ixi002'


def test_a_project_snapshot_of_a_head_search_does_not_offer_signal_simulation(tmp_path):
    """Review fix: a layout entry's summary says ``simulation: false`` for a search on another head, at 8 and at 64
    electrodes, as signal simulation refuses it; the same searches on Ernie keep ``true``."""
    def record(id: str, request: dict, count: int) -> dict:
        return {'id': id, 'status': 'completed', 'dataset_id': 'cache', 'region_count': 2, 'request': request,
                'layout': {'xyzMm': [[i, 0, 80] for i in range(count)]}}
    k8 = {**K64, 'electrode_count': 8}
    records = {'a' * 64: record('a' * 64, K64, 64), 'b' * 64: record('b' * 64, HEAD, 64),
               'c' * 64: record('c' * 64, k8, 8), 'd' * 64: record('d' * 64, {**k8, 'head_id': 'ixi002'}, 8),
               'e' * 64: record('e' * 64, {**k8, 'head_id': PERSONAL}, 8)}

    class Library:
        root = '/unused'

        async def get(self, id, *, include_geometry=False):
            return records.get(id)

    async def bundle(root, value, python):
        return {'record': value}

    service = ProjectService(directory=str(tmp_path / 'projects'), library=Library(), python='unused', bundle=bundle,
                             delivery=object())
    flags = {id[0]: asyncio.run(service.resolve_snapshot({'kind': 'layout', 'record_id': id}))['summary']['simulation']
             for id in records}
    assert flags == {'a': True, 'b': False, 'c': True, 'd': False, 'e': False}
    for id, value in records.items():
        if flags[id[0]]:
            assert_independent_noise_parent(value)
        else:
            with pytest.raises(ReceptionError, match=NOISE):
                assert_independent_noise_parent(value)
