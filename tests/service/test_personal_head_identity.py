"""Personal heads in the design-evaluation identity (plan 0005 slice 14, spec D1b).

- The snapshot: every request that is not on a personal head keeps the identity and key it had before the slice.
  The constants were computed with the code before ``jobs/identity.py`` changed, on synthetic roots built by
  ``key_parity_support.design_root``: Ernie, two R heads, a conductivity scenario, robustness and a data prior on a
  root with the nominal table, and Ernie and an R head under the managed runtime (whose identity names the
  interpreter by its absolute path, so only its digest rows are compared). ``runtime`` (``None`` on macOS, the
  interpreter's fingerprint elsewhere) is left out of the compared identity, so the snapshot holds on any host. Since
  optimization batch 3 the snapshot is a comparison with the frozen Node rules: it runs under ``node_identity_rules``
  (``tests/conftest.py``) on roots without the batch-3 worker code (``worker_code=False``).
- ``workspace:`` rows resolve inside the workspace W only (not ``..``, not an absolute path, not a link out of W, not
  without a workspace), and rows without the prefix never resolve against W.
- A ready personal head is the package ``head-personal-<id>`` of its ``data``, identified from its folder by the
  rule of an R head's package (phase 4 plan, slice 9: before, its files were ``workspace:heads/<id>/...`` rows where
  an R head had its rows), and its ``code`` is the import closure of its own worker, ``personal_head_evaluation`` (phase 4 plan, slice 5; the
  two files that followed the head rows before are modules of that closure); a head that is missing, a draft,
  failed, damaged, a link, or asked for without the workspace's resolver is refused with ``NOT_READY``, and a
  changed table manifest with the R heads' message.
- ``DesignJobs`` spawns the module ``personal_head_evaluation --head-root <real P>`` for a personal head and the usual
  worker otherwise; a head deleted between the submission and the start fails the job with ``NOT_READY``.
- A personal job's worker error, progress message and stderr reach the job view and R's ``job.json`` with the workspace
  path, as configured and real, written ``workspace:`` (review fix: a head folder gone while its worker ran put
  ``<W>/heads/<id>/...`` into R); an R head's job keeps its texts verbatim.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path
import shutil
from typing import Any, Optional

import pytest

from eeglayoutlab.jobs import nodepath
from eeglayoutlab.jobs import personal_heads as ph
from eeglayoutlab.jobs.design import DesignJobs
from eeglayoutlab.jobs.identity import IdentityError, design_context, request_key
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.personal_heads import PersonalHeadDirectory
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.schemas import jsjson

import worker_files

from .key_parity_support import design_root
from .radius_support import Spawner, until
from .test_design_identity import PRIOR, REQUEST
from .key_parity_support import DESIGN_JOBS  # the record trees, by the layout in force

SNAPSHOT_CASES = {
    'ernie': REQUEST,
    'head-ixi002': {**REQUEST, 'head_id': 'ixi002'},
    'head-a_b-c': {**REQUEST, 'head_id': 'a_b-c'},
    'scenario': {**REQUEST, 'conductivity_scenario': 'skull_x2'},
    'robustness': {**REQUEST, 'robustness': 'standard/1'},
    'prior': {**REQUEST, 'data_prior': PRIOR},
}
# (key, sha256 of the identity without ``runtime``), computed before the slice changed identity.py.
SNAPSHOT = {
    'ernie': ('340c57101c424f98eee7c39e32f28e7e7a8806920c9c0858fe76a2a634bb55cb',
              'a9a43690f099f5730c998963bd7485b7d869a2fd53731c1f744a68c5ef636d91'),
    'head-ixi002': ('e952141b8ce61863aa7a24308a26c58cbef9b21b9f3f6c21c15b9ab02538c0c3',
                    '80df53357e7a59cda5b6bf7960ec56f4bd8b2cde5921fc04e8784ab2cf306bc3'),
    'head-a_b-c': ('3059571e0cc1af89e0f0b969d8ac180f1b55e7cc592f2265ca6ef575e571fa8a',
                   'f68f6d4a8d5db3693ee52559ea412e80f2af4f1bbeb56b94f9b7ebda3cfc8c7c'),
    'scenario': ('a304fe1ea01473da1f14ea8fdfaa54f161c027d544d9f1c3fc7d05052e2f5635',
                 'a614a3772d827b6ad760949057dc7172fccafd1a158156601f5994969ba044cf'),
    'robustness': ('1478782192cb77847bc3ac6da04462cf2e8013fdedd80cb1026175303b5ad9a4',
                   '78bb1d83a72faa8494aa7182cd85f34ef6cff13e2cec3520fd5007f776a76c3b'),
    'prior': ('09f344c07eaab94be21f3876ef358846e822fd46001141feb63c5c708b572f45',
              '958bc3af0f1ebc452c5c9dcb63b401659885dcf58051668ff4d490d1b7e98962'),
}
# sha256 of the ``digests`` member under the managed runtime (48 and 57 rows).
MANAGED_SNAPSHOT = {
    'ernie': '2f6ba3d5b3c1b73f85a100128eb469951f739dc0617021d9ed010dd6c0b9f36e',
    'head-ixi002': '639bc04c159325410691faf594ee7f210703beb1c42b9f58495f765a698220fc',
}


def _without_runtime(identity: dict) -> dict:
    return {key: value for key, value in identity.items() if key != 'runtime'}


def test_requests_off_personal_heads_keep_their_identity_and_key(tmp_path):
    root = design_root(tmp_path / 'a', table=True, heads=('ixi002', 'a_b-c'), scenarios=('skull_x2',),
                       worker_code=False)
    config = runtime_config(root, 'python3', env={})
    inputs = InputIntegrity(config.repository_root)
    found = {}
    for name, request in SNAPSHOT_CASES.items():
        context = design_context(config.repository_root, config.native_python, inputs, request)
        identity = _without_runtime(context.identity)
        found[name] = (request_key(request, identity), jsjson.sha256_hex(identity))
        if 'runtime' not in context.identity:
            assert context.key == found[name][0]
    assert found == SNAPSHOT


def test_requests_off_personal_heads_keep_their_rows_under_the_managed_runtime(tmp_path):
    root = design_root(tmp_path / 'b', heads=('ixi002',), runtime='simnibs', worker_code=False)
    config = runtime_config(root, None, env={})
    inputs = InputIntegrity(config.repository_root)
    found = {name: jsjson.sha256_hex(design_context(config.repository_root, config.native_python, inputs,
                                                     SNAPSHOT_CASES[name]).identity['digests'])
             for name in MANAGED_SNAPSHOT}
    assert found == MANAGED_SNAPSHOT


# --- Personal heads (the rows the slice adds) -------------------------------------------------------------------------

PERSONAL = 'personal-0123456789ab'
TABLE_ID = 'p' * 64


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def personal_head(workspace: Path, id: str = PERSONAL, status: str = 'ready', *, manifest_sha: Optional[str] = None,
                  manifest_path: Optional[str] = None) -> Path:
    """A head of the workspace with placeholder package and table files and a record in ``status``."""
    folder = workspace / 'heads' / id
    head = folder / 'results/v2/heads' / id
    for name in ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz'):
        (head / name).parent.mkdir(parents=True, exist_ok=True)
        (head / name).write_text(f'{id} {name}', encoding='utf-8')
    for part in ('manifest.json', 'index.npz', 'rows.npy'):
        (head / 'table' / TABLE_ID).mkdir(parents=True, exist_ok=True)
        (head / 'table' / TABLE_ID / part).write_text(f'personal {part}', encoding='utf-8')
    (head / 'table.json').write_text(jsjson.stringify({
        'schema': 'scalp-node-superposition/1', 'table_id': TABLE_ID,
        'manifest_path': manifest_path or f'results/v2/heads/{id}/table/{TABLE_ID}/manifest.json',
        'manifest_sha256': manifest_sha or _sha('personal manifest.json')}), encoding='utf-8')
    now = '2026-11-30T10:00:00.000Z'
    ready = status == 'ready'
    record = {'schema': ph.SCHEMA, 'id': id, 'label': 'L', 'status': status, 'created_at': now, 'updated_at': now,
              'finished_at': now if ready else None, 'revision': 1, 'scans': {'t1': None, 't2': None}, 'build': None,
              'error': None, 'package': {'package_sha256': 'x'} if ready else None, 'measurements': None,
              'disk_bytes': None}
    (folder / 'head.json').write_text(jsjson.stringify(record), encoding='utf-8')
    return folder


def personal_root(tmp_path: Path) -> tuple[str, Path]:
    """The design root with an R head and the workers' closures (the personal-head worker's among them), and a
    workspace."""
    root = design_root(tmp_path / 'r', table=True, heads=('ixi002',))
    personal = worker_files.closure_paths('personal_head_evaluation')
    assert all((Path(root) / path).is_file() for path in personal.values())
    workspace = tmp_path / 'w'
    workspace.mkdir()
    return root, workspace


def test_workspace_rows_resolve_inside_the_workspace_only(tmp_path):
    root, workspace = personal_root(tmp_path)
    folder = personal_head(workspace)
    relative = f'heads/{PERSONAL}/results/v2/heads/{PERSONAL}/scalp.npz'
    inputs = InputIntegrity(root, workspace=str(workspace))
    assert inputs.digest('workspace:' + relative) == _sha(f'{PERSONAL} scalp.npz')
    (tmp_path / 'outside.txt').write_text('outside', encoding='utf-8')
    (workspace / 'link.txt').symlink_to(tmp_path / 'outside.txt')
    for row in ('workspace:../outside.txt', f'workspace:{tmp_path}/outside.txt', 'workspace:link.txt',
                'workspace:'):
        with pytest.raises(IdentityError, match='输入文件超出本项目'):
            InputIntegrity(root, workspace=str(workspace)).digest(row)
    with pytest.raises(IdentityError, match='输入文件超出本项目'):
        InputIntegrity(root).digest('workspace:' + relative)
    # A row without the prefix never resolves against W.
    with pytest.raises(FileNotFoundError):
        inputs.digest(relative)
    assert folder.is_dir()


def test_a_ready_personal_head_is_a_package_of_its_folder_where_an_r_head_is_one_of_the_root(tmp_path):
    root, workspace = personal_root(tmp_path)
    folder = personal_head(workspace)
    config = runtime_config(root, 'python3', env={})
    inputs = InputIntegrity(config.repository_root, workspace=str(workspace))
    directory = PersonalHeadDirectory(str(workspace))
    r_head = design_context(config.repository_root, config.native_python, inputs, {**REQUEST, 'head_id': 'ixi002'})
    mine = design_context(config.repository_root, config.native_python, inputs, {**REQUEST, 'head_id': PERSONAL},
                          personal=directory)
    # The head is a package of ``data`` under its own name, with the content digest of its nine files at the paths
    # a root has a head at; the other packages and the rows are the R head's, and no row or name tells where the
    # workspace is.
    head = f'results/v2/heads/{PERSONAL}'
    files = [*(f'{head}/{name}' for name in ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz',
                                             'mapping.npz', 'table.json')),
             *(f'{head}/table/{TABLE_ID}/{part}' for part in ('manifest.json', 'index.npz', 'rows.npy'))]
    lines = sorted(f'{hashlib.sha256((folder / path).read_bytes()).hexdigest()} {(folder / path).stat().st_size} '
                   f'{path}\n' for path in files)
    content = hashlib.sha256(''.join(lines).encode('utf-8')).hexdigest()
    assert list(r_head.identity['data']) == ['base', 'head-ixi002', 'scalp-node-table']
    assert list(mine.identity['data']) == ['base', f'head-{PERSONAL}', 'scalp-node-table']
    assert f'head-{PERSONAL}' == 'head-personal-0123456789ab' and mine.identity['data'][f'head-{PERSONAL}'] == content
    assert {name: digest for name, digest in mine.identity['data'].items() if name != f'head-{PERSONAL}'} == \
        {name: digest for name, digest in r_head.identity['data'].items() if name != 'head-ixi002'}
    # No row is left of the design identity: its configurations are resources in its code (slice 13, step 3), and
    # ``digests`` left (slice 14).
    assert 'digests' not in mine.identity and 'digests' not in r_head.identity
    text = jsjson.stringify(mine.identity)
    assert 'workspace:' not in text and str(tmp_path) not in text and os.path.realpath(tmp_path) not in text
    assert mine.key != r_head.key
    # One byte of a file of the head is another key of the request on it, and of no other.
    scalp = folder / head / 'scalp.npz'
    scalp.write_text(f'{PERSONAL} scalp.npz changed', encoding='utf-8')
    changed = design_context(config.repository_root, config.native_python, inputs, {**REQUEST, 'head_id': PERSONAL},
                             personal=directory)
    assert changed.key != mine.key and changed.identity['data'][f'head-{PERSONAL}'] != content
    assert design_context(config.repository_root, config.native_python, inputs,
                          {**REQUEST, 'head_id': 'ixi002'}).key == r_head.key
    scalp.write_text(f'{PERSONAL} scalp.npz', encoding='utf-8')
    # The code: the closure of the personal-head worker, by module name, where an R head has the design worker's.
    # It holds the design worker's modules but the entry, and two of its own.
    design_files = worker_files.closure_paths('design_evaluation')
    personal_files = worker_files.closure_paths('personal_head_evaluation')
    # After the modules, the four resources both closures declare (slice 13, step 3).
    resources = worker_files.resource_paths('personal_head_evaluation')
    assert resources == worker_files.resource_paths('design_evaluation') and len(resources) == 4
    assert list(r_head.identity['code']) == [*design_files, *resources]
    assert list(mine.identity['code']) == [*personal_files, *resources]
    assert list(personal_files) == sorted(personal_files)
    assert set(personal_files) - set(design_files) == {'eeglayoutlab.workflows.personal_head',
                                                       'eeglayoutlab.workers.personal_head_evaluation'}
    assert set(design_files) - set(personal_files) == {'eeglayoutlab.workers.design_evaluation',
        # Plan 0006, slice 7: the runner of plugins and their interface, which only the evaluation's worker runs.
        'eeglayoutlab.adapters.extensions', 'eeglayoutlab.adapters.extensions.identity',
        'eeglayoutlab.adapters.extensions.installed', 'eeglayoutlab.adapters.extensions.loader',
        'eeglayoutlab.adapters.extensions.resolver', 'eeglayoutlab.adapters.extensions.running',
        'eeglayoutlab.adapters.import_reading', 'eeglayoutlab.plugins'}
    assert personal_files['eeglayoutlab.workflows.personal_head'] == 'src/eeglayoutlab/workflows/personal_head.py'
    assert personal_files['eeglayoutlab.workers.personal_head_evaluation'] == \
        'src/eeglayoutlab/workers/personal_head_evaluation.py'
    assert all(mine.identity['code'][module] == _sha((Path(root) / path).read_text(encoding='utf-8'))
               for module, path in personal_files.items())
    assert {module: r_head.identity['code'][module] for module in design_files if module in personal_files} == \
        {module: mine.identity['code'][module] for module in personal_files if module in design_files}
    assert list(mine.identity) == list(r_head.identity)
    assert list(mine.identity)[:4] == ['schema', 'code', 'data', 'threads']
    # The same request with a robustness option has the same rows and code: the protocol's module is in the closure.
    robust = design_context(config.repository_root, config.native_python, inputs,
                            {**REQUEST, 'head_id': PERSONAL, 'robustness': 'standard/1'}, personal=directory)
    assert jsjson.stringify(robust.identity) == jsjson.stringify(mine.identity) and robust.key != mine.key
    assert 'eeglayoutlab.workflows.design_robustness' in mine.identity['code']

    def keys() -> tuple[str, str]:
        return (design_context(config.repository_root, config.native_python, inputs,
                               {**REQUEST, 'head_id': 'ixi002'}).key,
                design_context(config.repository_root, config.native_python, inputs,
                               {**REQUEST, 'head_id': PERSONAL}, personal=directory).key)

    # One byte of a module only the personal worker imports is another key for the personal head alone; of the
    # design worker's entry, for the R head alone; of a module both import, for both.
    before = keys()
    assert before == (r_head.key, mine.key)
    for module in ('eeglayoutlab.workflows.personal_head', 'eeglayoutlab.workers.personal_head_evaluation'):
        (Path(root) / personal_files[module]).write_text(f'changed {module}', encoding='utf-8')
        after = keys()
        assert after[0] == before[0] and after[1] != before[1], module
        before = after
    (Path(root) / design_files['eeglayoutlab.workers.design_evaluation']).write_text('changed entry', encoding='utf-8')
    after = keys()
    assert after[0] != before[0] and after[1] == before[1]
    before = after
    (Path(root) / design_files['eeglayoutlab.forward.head_package']).write_text('changed shared', encoding='utf-8')
    after = keys()
    assert after[0] != before[0] and after[1] != before[1]
    # A personal head whose worker's module is missing fails as a missing input does.
    (Path(root) / personal_files['eeglayoutlab.workflows.personal_head']).unlink()
    assert design_context(config.repository_root, config.native_python, inputs, {**REQUEST, 'head_id': 'ixi002'})
    with pytest.raises(FileNotFoundError):
        design_context(config.repository_root, config.native_python, inputs, {**REQUEST, 'head_id': PERSONAL},
                       personal=directory)


def test_a_personal_head_that_is_not_ready_here_is_refused(tmp_path):
    root, workspace = personal_root(tmp_path)
    config = runtime_config(root, 'python3', env={})
    inputs = InputIntegrity(config.repository_root, workspace=str(workspace))
    directory = PersonalHeadDirectory(str(workspace))
    request = {**REQUEST, 'head_id': PERSONAL}

    def refusal(personal: Any = directory, raw: dict = request) -> str:
        with pytest.raises(IdentityError) as caught:
            design_context(config.repository_root, config.native_python, inputs, raw, personal=personal)
        return str(caught.value)

    assert refusal() == ph.NOT_READY  # missing
    for status in ('draft', 'failed'):
        personal_head(workspace, status=status)
        assert refusal() == ph.NOT_READY
    personal_head(workspace)
    assert refusal(personal=None) == ph.NOT_READY
    (workspace / 'heads' / PERSONAL / 'head.json').write_text('{"damaged": true}', encoding='utf-8')
    assert refusal() == ph.NOT_READY
    personal_head(workspace, manifest_sha=_sha('another manifest'))
    assert refusal() == '头模头皮节点表身份不匹配'
    personal_head(workspace, manifest_path=f'results/v2/heads/ixi002/table/{TABLE_ID}/manifest.json')
    assert refusal() == ph.NOT_READY
    personal_head(workspace, manifest_path=f'results/v2/heads/{PERSONAL}/table/../../x/manifest.json')
    assert refusal() == ph.NOT_READY
    # A head folder that is a link is not a head of this workspace.
    other = tmp_path / 'elsewhere'
    other.mkdir()
    (workspace / 'heads' / PERSONAL).rename(other / PERSONAL)
    (workspace / 'heads' / PERSONAL).symlink_to(other / PERSONAL)
    assert refusal() == ph.NOT_READY


def test_design_jobs_spawn_the_personal_worker_with_the_head_root(tmp_path):
    root, workspace = personal_root(tmp_path)
    folder = personal_head(workspace)
    requests = {'ernie': REQUEST, 'r-head': {**REQUEST, 'head_id': 'ixi002'},
                'personal': {**REQUEST, 'head_id': PERSONAL}}

    async def spawned(raw: dict, **options: Any) -> tuple[list, dict]:
        spawner = Spawner()
        jobs = DesignJobs(root, 'python3', spawn=spawner, personal_heads=PersonalHeadDirectory(str(workspace)),
                          **options)
        answer = await jobs.submit(raw)
        await until(lambda: spawner.children or jobs.active is None)
        job = jobs.jobs[answer['job']['id']]
        args = list(spawner.children[0].args) if spawner.children else []
        for child in spawner.children:
            child.close(1)
        await until(lambda: jobs.active is None)
        view = jobs.view(job)
        jobs.dispose()
        await jobs.aclose()
        return args, view

    base = nodepath.resolve(root)
    for name in ('ernie', 'r-head'):
        args, _ = asyncio.run(spawned(requests[name]))
        assert args == ['-u', '-m', 'eeglayoutlab.workers.design_evaluation']
    args, _ = asyncio.run(spawned(requests['personal']))
    assert args == ['-u', '-m', 'eeglayoutlab.workers.personal_head_evaluation', '--head-root', os.path.realpath(folder)]
    # A head deleted between the submission and the start fails the job with the resolver's message.
    context = {'identity': {'x': 1}, 'admission': None, 'key': 'e' * 64}
    shutil.rmtree(folder)
    args, view = asyncio.run(spawned(requests['personal'], context=lambda request: context))
    assert args == [] and view['status'] == 'failed' and view['message'] == ph.NOT_READY


def test_a_personal_job_never_carries_the_workspace_path_into_its_texts_or_r(tmp_path):
    root, workspace = personal_root(tmp_path)
    folder = personal_head(workspace)
    alias = tmp_path / 'alias'
    alias.symlink_to(workspace, target_is_directory=True)
    configured, real = nodepath.resolve(str(alias)), os.path.realpath(workspace)
    assert configured != real
    missing = f'heads/{PERSONAL}/results/v2/heads/{PERSONAL}/scalp.npz'
    mapped = [[3.0 * i, 1.25, 0.0] for i in range(len(REQUEST['design']['xyz_mm']))]
    geometry = {'head_id': PERSONAL, 'head_xyz_mm': mapped}

    async def failed(raw: dict) -> tuple[dict, list]:
        spawner = Spawner()
        jobs = DesignJobs(root, 'python3', spawn=spawner, personal_heads=PersonalHeadDirectory(str(alias)))
        answer = await jobs.submit(raw)
        await until(lambda: spawner.children or jobs.active is None)
        job = jobs.jobs[answer['job']['id']]
        child = spawner.children[0]
        child.stderr(f'RuntimeWarning in {configured}/{missing}\nunder {real}\n')
        progress = {'type': 'progress', 'progress': 0.5, 'message': f'reading {real}/{missing}'}
        child.stdout(jsjson.stringify(progress) + '\n')
        await until(lambda: job.message != '准备本地坐标评价')
        running = job.message
        child.stdout(jsjson.stringify({'type': 'error',
                                       'message': f"[Errno 2] No such file or directory: '{real}/{missing}'",
                                       'mapped_geometry': geometry}) + '\n')
        child.close(1)
        await until(lambda: jobs.active is None)
        view = jobs.view(job)
        jobs.dispose()
        await jobs.aclose()
        stored = [jsjson.parse(path.read_text(encoding='utf-8'))
                  for path in Path(root).glob(f'{DESIGN_JOBS}/*/*/job.json')]
        return {'running': running, **view}, stored

    view, stored = asyncio.run(failed({**REQUEST, 'head_id': PERSONAL}))
    assert view['running'] == f'reading workspace:{missing}'
    assert view['status'] == 'failed'
    assert view['message'] == f"[Errno 2] No such file or directory: 'workspace:{missing}'"
    assert len(stored) == 1 and stored[0]['message'] == view['message']
    assert view['mapped_geometry'] == stored[0]['mapped_geometry'] == geometry
    assert stored[0]['stderr'] == f'RuntimeWarning in workspace:{missing}\nunder workspace:\n'
    for path in Path(root).rglob('*'):
        if path.is_file():
            text = path.read_text(encoding='utf-8', errors='replace')
            assert configured not in text and real not in text, path
    assert folder.exists()
    # A job on an R head keeps the worker's texts as they are.
    shutil.rmtree(Path(root) / DESIGN_JOBS)
    view, stored = asyncio.run(failed({**REQUEST, 'head_id': 'ixi002'}))
    assert view['running'] == f'reading {real}/{missing}'
    assert view['message'] == f"[Errno 2] No such file or directory: '{real}/{missing}'"
    assert 'mapped_geometry' not in view and 'mapped_geometry' not in stored[0]
    assert stored[0]['stderr'] == f'RuntimeWarning in {configured}/{missing}\nunder {real}\n'
