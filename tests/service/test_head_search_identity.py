"""Identities of a search on another head (plan 0005 slice 15, spec D1b).

- The snapshot: the radius (``Rad``) identities and keys of eight Ernie requests, and the design-evaluation
  identities and keys of an Ernie, an R-head, a personal-head and a conductivity-scenario request (also under the
  managed runtime), are those of the code before the slice. The constants were computed with ``compute_snapshot``
  before ``jobs/identity.py`` and ``jobs/radius.py`` changed, on synthetic roots (``key_parity_support.radius_root``);
  ``runtime`` (``None`` on macOS) is left out of the compared identity, so the snapshot holds on any host. Since
  optimization batch 3 the snapshot is a comparison with the frozen Node rules: it runs under ``node_identity_rules``
  (``tests/conftest.py``) on roots without the batch-3 worker code (``worker_code=False``).
- The head search's own identity (``jobs.head_search.head_search_identity`` through ``RadiusCache.identity_for``), under
  the batch-3 rules: an R head's package and table rows, a personal head's as ``workspace:`` rows only, the radius
  worker's code then ``HEAD_SEARCH_WORKFLOW`` (and ``PERSONAL_HEAD_SEARCH_WORKFLOW`` on a personal head) in ``code``,
  the interpreter's fingerprint in ``runtime`` on every platform, no absolute path, and the refusals; the refusal
  messages; the command line's identity and key equal the service's.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Any

import pytest

from eeglayoutlab.cli import run as cli_run
from eeglayoutlab.cli.science import parse_science_args
from eeglayoutlab.jobs import head_search, identity as identity_module
from eeglayoutlab.jobs.head_search import (HEAD_DATA_PRIOR, NOT_PRECOMPUTED, TABLE_MISMATCH, head_search_identity,
                                           refusal_message)
from eeglayoutlab.jobs.fingerprint import runtime_identity
from eeglayoutlab.jobs.identity import (HEAD_SEARCH_WORKFLOW, PERSONAL_HEAD_SEARCH_WORKFLOW, PERSONAL_HEAD_WORKFLOW,
                                        RADIUS_WORKER_CODE, IdentityError, design_context, request_key)
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.personal_heads import NOT_READY, PersonalHeadDirectory
from eeglayoutlab.jobs.radius import CODE_FILES as RADIUS_CODE_FILES, RadiusCache, code_identity
from eeglayoutlab.jobs.runtime import installed_environment, runtime_config
from eeglayoutlab.schemas import jsjson

from .key_parity_support import PRIOR as RADIUS_PRIOR, SPATIAL, radius_root
from .test_design_identity import REQUEST
from .test_personal_head_identity import PERSONAL, personal_head

K8 = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 8}
# Eight Ernie radius requests in canonical form (spec D1b).
RADIUS_CASES = {
    'k8': K8,
    'k64': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']},
    'spacing-10': {**K8, 'min_spacing_mm': 10},
    'seed-3': {**K8, 'seed_index': 3},
    'adaptive-composite': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'],
                           'allocation_mode': 'adaptive', 'objective_mode': 'composite', 'electrode_count': 16},
    'spatial': {**{k: v for k, v in K8.items() if k != 'electrode_count'}, 'noise_model': SPATIAL,
                'electrode_count': 8},
    'data-prior': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'],
                   'data_prior': RADIUS_PRIOR, 'electrode_count': 8},
    'whole-surface': {'region_count': 1, 'radius_mm': 40, 'mode': 'whole_surface', 'electrode_count': 16},
}
DESIGN_CASES = {
    'ernie': REQUEST,
    'head-ixi002': {**REQUEST, 'head_id': 'ixi002'},
    'personal': {**REQUEST, 'head_id': PERSONAL},
    'scenario': {**REQUEST, 'conductivity_scenario': 'skull_x2'},
}
MANAGED_CASES = ('ernie', 'head-ixi002', 'personal')


def _without_runtime(identity: dict) -> dict:
    return {key: value for key, value in identity.items() if key != 'runtime'}


def snapshot_root(base: Path, runtime: Any = None, worker_code: bool = False) -> tuple[str, Path]:
    """A radius and design root with the R head ``ixi002``, the scenario ``skull_x2``, the personal-head worker files
    and a workspace holding one ready personal head; ``worker_code`` adds the files the batch-3 rules hash (the
    snapshot's root is the one of before batch 3)."""
    root = radius_root(base / 'r', table=True, heads=('ixi002',), scenarios=('skull_x2',), runtime=runtime,
                       worker_code=worker_code)
    for path in identity_module.PERSONAL_HEAD_WORKFLOW:  # read now: the worker is a script under the frozen rules
        (Path(root) / path).parent.mkdir(parents=True, exist_ok=True)
        (Path(root) / path).write_text('code', encoding='utf-8')
    workspace = base / 'w'
    workspace.mkdir()
    personal_head(workspace)
    return root, workspace


def compute_snapshot(base: Path) -> dict:
    """``{radius: {name: [key, identity sha]}, design: {...}, managed: {name: digests sha}}``."""
    root, workspace = snapshot_root(base / 'plain')
    radius = RadiusCache(root, 'python3')
    found: dict[str, Any] = {'radius': {}, 'design': {}, 'managed': {}}
    for name, request in RADIUS_CASES.items():
        identity, key = radius.identity_for(request)
        assert 'runtime' in identity or key == request_key(request, identity)
        identity = _without_runtime(identity)
        found['radius'][name] = [request_key(request, identity), jsjson.sha256_hex(identity)]
    config = runtime_config(root, 'python3', env={})
    inputs = InputIntegrity(config.repository_root, workspace=str(workspace))
    directory = PersonalHeadDirectory(str(workspace))
    for name, request in DESIGN_CASES.items():
        context = design_context(config.repository_root, config.native_python, inputs, request, personal=directory)
        identity = _without_runtime(context.identity)
        found['design'][name] = [request_key(request, identity), jsjson.sha256_hex(identity)]
    root, workspace = snapshot_root(base / 'managed', runtime='simnibs')
    config = runtime_config(root, None, env={})
    inputs = InputIntegrity(config.repository_root, workspace=str(workspace))
    directory = PersonalHeadDirectory(str(workspace))
    for name in MANAGED_CASES:
        context = design_context(config.repository_root, config.native_python, inputs, DESIGN_CASES[name],
                                 personal=directory)
        found['managed'][name] = jsjson.sha256_hex(context.identity['digests'])
    return found


# Computed with compute_snapshot before jobs/identity.py and jobs/radius.py changed (keys, then the sha256 of the
# identity without ``runtime``; for the managed runtime the sha256 of the ``digests`` member).
SNAPSHOT: dict = {
    'radius': {
        'k8': ['bfed2559dabffdbc8470626bf496c789c518e4527ca1db33acb37bef81585615',
               'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
        'k64': ['edc02fcc008ad0ad60592f4c9b86870514a6fad121f0ec8170405b553729a520',
                'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
        'spacing-10': ['0ed1194a5fe801a91f15bfd09511908807361840a5d93a61275e0d8733fbfc2a',
                       'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
        'seed-3': ['6fb20185ac6b3ea91b8498828a8acd29ec1e5eef1663a29a9afee24c542f4bf6',
                   'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
        'adaptive-composite': ['b23292b01e3fa7767b1e9ccd8f1a6575ba1827176f7dc565fe31b0cdf509548c',
                               'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
        'spatial': ['bfd2e1d1b58558fb56e65bb08f1b25254360f7ef13505cc031f8f4ba31f3179b',
                    'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
        'data-prior': ['12a8bc071ae8bf01847dab8e58a66ee986a4cfccffb1759197bbf740acd04891',
                       '830c15b3f4c902d9ce829580f276e96cb4085b7264a0558b03b09edac8df5767'],
        'whole-surface': ['45879a1c327d5a7785d917c75b699d56399c2f662bd164823840a7fb25be2973',
                          'ab3bff23877f8ad3c9a53b748a560b5dd59e186ce911117e0b0612863b63f064'],
    },
    'design': {
        'ernie': ['340c57101c424f98eee7c39e32f28e7e7a8806920c9c0858fe76a2a634bb55cb',
                  'a9a43690f099f5730c998963bd7485b7d869a2fd53731c1f744a68c5ef636d91'],
        'head-ixi002': ['e952141b8ce61863aa7a24308a26c58cbef9b21b9f3f6c21c15b9ab02538c0c3',
                        '80df53357e7a59cda5b6bf7960ec56f4bd8b2cde5921fc04e8784ab2cf306bc3'],
        'personal': ['45e7b89d93aa0d2c3eede811d98668c1f2f3d42938f52024179875d01bc349ea',
                     '5b75bc4df40036571fb1b41920339c806229cadc5678c7ab1a031e942d6cb225'],
        'scenario': ['a304fe1ea01473da1f14ea8fdfaa54f161c027d544d9f1c3fc7d05052e2f5635',
                     'a614a3772d827b6ad760949057dc7172fccafd1a158156601f5994969ba044cf'],
    },
    'managed': {
        'ernie': '2f6ba3d5b3c1b73f85a100128eb469951f739dc0617021d9ed010dd6c0b9f36e',
        'head-ixi002': '639bc04c159325410691faf594ee7f210703beb1c42b9f58495f765a698220fc',
        'personal': '075b258d16db36365965b7be764f4e951379f87772eeb5058acebb43e0efe602',
    },
}


def test_ernie_and_design_identities_are_those_of_before_the_slice(tmp_path):
    assert compute_snapshot(tmp_path) == SNAPSHOT


# --- The head search's identity ------------------------------------------------------------------------------------

REPOSITORY = Path(__file__).resolve().parents[2]
HEAD_FILES = ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz', 'table.json')
NATIVE = 'native-python'  # neither a managed runtime nor an installed environment: no interpreter rows


def head_search_root(base: Path) -> tuple[str, Path]:
    """``snapshot_root`` with the batch-3 worker code plus the head-search code files (the design root has
    head_package.py and scalp_node_table.py already)."""
    root, workspace = snapshot_root(base, worker_code=True)
    for path in HEAD_SEARCH_WORKFLOW:
        target = Path(root) / path
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f'code {path}', encoding='utf-8')
    return root, workspace


def head_cache(root: str, workspace: Any = None, native: Any = NATIVE) -> RadiusCache:
    return RadiusCache(root, 'python3', native_python=native,
                       personal_heads=PersonalHeadDirectory(str(workspace)) if workspace is not None else None)


def _absolute_paths(root: str, workspace: Path) -> list[str]:
    return sorted({root, os.path.realpath(root), str(workspace), os.path.realpath(workspace)})


def test_an_r_head_adds_its_package_and_table_rows_and_the_head_search_code(tmp_path):
    root, workspace = head_search_root(tmp_path)
    request = {**K8, 'head_id': 'ixi002'}
    identity, key = head_cache(root, workspace).identity_for(request)
    head = 'results/v2/heads/ixi002'
    table = f'{head}/table/' + 'h' * 64
    assert list(identity) == ['version', 'code', 'threads', 'head', 'runtime']
    assert identity['version'] == 'local-radius-queue/1' and identity['threads'] == 2
    # The head worker's interpreter, on every platform (batch 3): NATIVE cannot run, so {'python': None}.
    assert identity['runtime'] == runtime_identity(NATIVE) == {'python': None}
    assert identity['head']['schema'] == 'head-radius-search/1'
    assert list(identity['head']['digests']) == [*(f'{head}/{name}' for name in HEAD_FILES), f'{table}/manifest.json',
                                                 f'{table}/index.npz', f'{table}/rows.npy']
    code = code_identity(root)
    assert list(code) == [*RADIUS_CODE_FILES, *RADIUS_WORKER_CODE]
    # The workflow package is one of the radius worker's modules, so it keeps its place among them.
    assert list(identity['code']) == list(dict.fromkeys([*code, *HEAD_SEARCH_WORKFLOW]))
    assert HEAD_SEARCH_WORKFLOW[0] in code and set(HEAD_SEARCH_WORKFLOW[1:]).isdisjoint(code)
    assert 'src/compact_eeg/workflows/paths.py' not in identity['code']
    assert 'src/compact_eeg/forward_pilot.py' in HEAD_SEARCH_WORKFLOW
    assert {path: identity['code'][path] for path in code} == code
    assert not set(PERSONAL_HEAD_WORKFLOW) & set(identity['code'])
    assert key == request_key(request, identity)
    assert key != RadiusCache(root, 'python3').identity_for(K8)[1]
    text = jsjson.stringify(identity)
    assert not any(path in text for path in _absolute_paths(root, workspace))


def test_a_personal_head_has_workspace_rows_only(tmp_path):
    root, workspace = head_search_root(tmp_path)
    request = {**K8, 'head_id': PERSONAL}
    identity, key = head_cache(root, workspace).identity_for(request)
    prefix = f'workspace:heads/{PERSONAL}/results/v2/heads/{PERSONAL}/'
    assert identity['head']['digests'] and all(row.startswith(prefix) for row in identity['head']['digests'])
    assert list(identity['code']) == list(dict.fromkeys(
        [*code_identity(root), *HEAD_SEARCH_WORKFLOW, *PERSONAL_HEAD_SEARCH_WORKFLOW]))
    assert PERSONAL_HEAD_SEARCH_WORKFLOW == PERSONAL_HEAD_WORKFLOW[:1]  # the design worker's script is not hashed
    assert identity['runtime'] == runtime_identity(NATIVE)
    text = jsjson.stringify(identity)
    assert not any(path in text for path in _absolute_paths(root, workspace))
    assert key == request_key(request, identity)


def test_a_head_that_cannot_be_identified_is_refused(tmp_path):
    root, workspace = head_search_root(tmp_path)
    cache = head_cache(root, workspace)
    cases = [
        (cache, {**K8, 'head_id': 'ixi999'}, NOT_PRECOMPUTED),
        (cache, {**K8, 'head_id': 'personal-111111111111'}, NOT_READY),
        (head_cache(root), {**K8, 'head_id': PERSONAL}, NOT_READY),
        (head_cache(root, workspace, native=None), {**K8, 'head_id': 'ixi002'}, NOT_PRECOMPUTED),
        (cache, {**K8, 'head_id': 'IXI002'}, '头模编号无效'),
    ]
    personal_head(workspace, 'personal-222222222222', status='running')
    cases.append((cache, {**K8, 'head_id': 'personal-222222222222'}, NOT_READY))
    personal_head(workspace, 'personal-333333333333', manifest_sha='0' * 64)
    cases.append((cache, {**K8, 'head_id': 'personal-333333333333'}, TABLE_MISMATCH))
    for radius, request, message in cases:
        with pytest.raises(IdentityError) as refused:
            radius.identity_for(request)
        assert str(refused.value) == message, request['head_id']
    with pytest.raises(IdentityError, match=HEAD_DATA_PRIOR):
        head_search_identity(root, {**K8, 'head_id': 'ixi002', 'data_prior': RADIUS_PRIOR}, {}, InputIntegrity(root),
                             NATIVE)
    # A table removed after the pointer was read: the rows of an R head are not there.
    table = Path(root) / 'results/v2/heads/ixi002/table' / ('h' * 64) / 'rows.npy'
    table.unlink()
    with pytest.raises(IdentityError, match=NOT_PRECOMPUTED):
        head_cache(root, workspace).identity_for({**K8, 'head_id': 'ixi002'})


def test_requests_without_a_head_keep_the_radius_path(tmp_path):
    root, workspace = head_search_root(tmp_path)
    for request in RADIUS_CASES.values():
        assert head_cache(root, workspace).identity_for(request) == RadiusCache(root, 'python3').identity_for(request)


def test_the_head_search_code_is_the_worker_s_code_list():
    tree = ast.parse((REPOSITORY / 'src/compact_eeg/workflows/head_search.py').read_text(encoding='utf-8'))
    values = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
              if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
              and node.targets[0].id in ('CODE_FILES', 'PERSONAL_CODE_FILES', 'SHARE_FLOOR', 'HEAD_DATA_PRIOR',
                                         'HEAD_REFUSAL_CODES', 'SCHEMA')}
    assert values['CODE_FILES'] == HEAD_SEARCH_WORKFLOW
    assert values['PERSONAL_CODE_FILES'] == PERSONAL_HEAD_SEARCH_WORKFLOW
    assert values['SHARE_FLOOR'] == head_search.SHARE_FLOOR and values['SCHEMA'] == head_search.SCHEMA
    assert values['HEAD_DATA_PRIOR'] == HEAD_DATA_PRIOR and values['HEAD_REFUSAL_CODES'] == head_search.REFUSAL_CODES


def test_the_service_module_imports_no_compact_eeg_and_no_json():
    tree = ast.parse((REPOSITORY / 'src/eeglayoutlab/jobs/head_search.py').read_text(encoding='utf-8'))
    names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module or '' for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any(name == 'json' or 'compact_eeg' in name for name in names)


def test_refusal_messages_are_built_from_validated_numbers():
    region = {'code': 'head_region_share', 'site': 'AR', 'kept': 764, 'needed': 4, 'candidates': 835,
              'share': 764 / 835}
    assert refusal_message('ixi002', region) == (
        '头模 ixi002 上 AR 区只保留了 91.4% 的候选电极位置（下限80%）；此配置不在该头模上搜索')
    assert refusal_message('ixi002', {**region, 'share': 0.79999}).startswith('头模 ixi002 上 AR 区只保留了 79.9% ')
    assert refusal_message('ixi002', {**region, 'code': 'head_region_capacity', 'kept': 1}) == (
        '头模 ixi002 上 AR 区只剩 1 个候选电极位置，少于该区需要的 4 个电极；此配置不在该头模上搜索')
    assert refusal_message('ixi035', {'code': 'head_reference_screen'}) == (
        '头模 ixi035 上映射后的标准64参照未通过映射筛选；该头模不用于搜索')
    for bad in ({**region, 'site': 'XX'}, {**region, 'share': 1.5}, {**region, 'share': float('nan')},
                {**region, 'kept': -1}, {**region, 'needed': 2.5}, {**region, 'candidates': True},
                {**region, 'share': '0.9'}, {**region, 'code': 'compute_error'}, 'text'):
        assert refusal_message('ixi002', bad) is None, bad


# --- The command line -------------------------------------------------------------------------------------------

class _Stop(Exception):
    pass


def _cli_search(monkeypatch, root: str, raw: Any) -> dict:
    """``search_one`` up to its worker: the identity it formed and the worker call, without a process."""
    seen: dict = {}
    real = cli_run.head_search_identity

    def identity(*args: Any) -> dict:
        seen['identity'] = real(*args)
        return seen['identity']

    def worker(env: Any, script: str, request: Any, **options: Any) -> Any:
        seen.update(python=env.python, script=script, request=request, refusal=options.get('refusal'))
        raise _Stop()
    monkeypatch.setattr(cli_run, 'head_search_identity', identity)
    monkeypatch.setattr(cli_run, 'run_worker_sync', worker)
    env = cli_run.CliEnvironment(root=root, python='python3', inputs=InputIntegrity(root, installed_environment(root)),
                                 native_python=NATIVE)
    with pytest.raises(_Stop):
        cli_run.search_one(env, raw)
    return seen


def test_the_command_line_head_search_has_the_service_s_key(monkeypatch, tmp_path):
    root, workspace = head_search_root(tmp_path)
    command, files, options = parse_science_args(['search', '--regions', '2', '--radius', '35', '--mode', 'preset',
                                                  '--masks', 'AL,AR', '--electrodes', '8', '--head', 'ixi002'])
    raw = cli_run.search_request_from_options(options)
    seen = _cli_search(monkeypatch, root, raw)
    request = {**K8, 'head_id': 'ixi002'}
    assert seen['request'] == request and list(seen['request'])[-1] == 'head_id'
    assert seen['python'] == NATIVE and seen['script'] == 'src/eeglayoutlab/workers/run_head_radius_compute.py'
    assert request_key(request, seen['identity']) == head_cache(root, workspace).identity_for(request)[1]
    event = {'type': 'error', 'code': 'head_reference_screen'}
    assert seen['refusal'](event) == refusal_message('ixi002', event)
    assert seen['refusal']({'type': 'error', 'code': 'compute_error', 'message': 'x'}) is None


def test_the_command_line_refuses_a_personal_head_and_a_data_prior(monkeypatch, tmp_path):
    root, _workspace = head_search_root(tmp_path)
    env = cli_run.CliEnvironment(root=root, python='python3', inputs=InputIntegrity(root), native_python=NATIVE)
    with pytest.raises(IdentityError, match=NOT_READY):
        cli_run.search_one(env, {**K8, 'head_id': PERSONAL})
    _command, _files, options = parse_science_args(['search', '--regions', '2', '--radius', '35', '--mode', 'preset',
                                                    '--masks', 'AL,AR', '--head', 'ixi002'])
    raw = cli_run.with_data_prior(cli_run.search_request_from_options(options), RADIUS_PRIOR)
    with pytest.raises(ValueError, match=HEAD_DATA_PRIOR):
        cli_run.search_one(env, raw)
    _command, _files, options = parse_science_args(['search', '--regions', '2', '--radius', '35', '--mode', 'preset',
                                                    '--masks', 'AL,AR', '--head', ' '])
    with pytest.raises(ValueError, match='头模编号无效'):
        cli_run.search_one(env, cli_run.search_request_from_options(options))
