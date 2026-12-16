"""Identities of a search on another head (plan 0005 slice 15, spec D1b).

- The snapshot: the radius (``Rad``) identities and keys of eight Ernie requests, and the design-evaluation
  identities and keys of an Ernie, an R-head, a personal-head and a conductivity-scenario request (also under the
  managed runtime), are those of the code before the slice. The constants were computed with ``compute_snapshot``
  before ``jobs/identity.py`` and ``jobs/radius.py`` changed, on synthetic roots (``key_parity_support.radius_root``);
  ``runtime`` (``None`` on macOS) is left out of the compared identity, so the snapshot holds on any host. Since
  optimization batch 3 the snapshot is a comparison with the frozen Node rules: it runs under ``node_identity_rules``
  (``tests/conftest.py``) on roots without the batch-3 worker code (``worker_code=False``).
- The head search's own identity (``jobs.head_search.head_search_identity`` through ``RadiusCache.identity_for``), under
  the service's own rules: an R head's package and table rows, a personal head's as ``workspace:`` rows only; in
  ``code`` the radius code identity merged with the import closure of the head worker, by module name (phase 4 plan,
  slice 5: the same for an R head and a personal one, since the closure is the static one); since phase 4, slice 14
  the version in ``schema`` and a ``head`` of ``{schema}`` alone; the interpreter's fingerprint in ``runtime`` on every platform, no absolute path, and the refusals; the
  refusal messages; the command line's identity and key equal the service's.
"""
from __future__ import annotations

import ast
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import worker_files

from eeglayoutlab.cli import run as cli_run
from eeglayoutlab.cli.science import parse_science_args
from eeglayoutlab.jobs import head_search, identity as identity_module, launch, radius as radius_module
from eeglayoutlab.jobs.head_search import (HEAD_DATA_PRIOR, NOT_PRECOMPUTED, TABLE_MISMATCH, head_search_identity,
                                           refusal_message)
from eeglayoutlab.jobs.fingerprint import runtime_identity
from eeglayoutlab.jobs.identity import MANIFEST_ERROR, IdentityError, design_context, request_key
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.personal_heads import NOT_READY, PersonalHeadDirectory
from eeglayoutlab.jobs.radius import RadiusCache, code_identity
from eeglayoutlab.jobs.records import error_code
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
    and a workspace holding one ready personal head; ``worker_code`` adds the code the rules in force hash beyond
    Node's lists (the snapshot's root is the one of before batch 3): under the service's own rules the workers'
    closures (``worker_files.code_tree``), which hold the personal-head modules too."""
    root = radius_root(base / 'r', table=True, heads=('ixi002',), scenarios=('skull_x2',), runtime=runtime,
                       worker_code=worker_code)
    # Read now: under the frozen rules the two files that follow a personal head's rows (its workflow module and its
    # worker, a script there); under the service's own, none (they are modules of the worker's closure).
    for path in identity_module.CODE_RULES.personal_head:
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


# The workers of a radius search, of a search on another head and of a joint search, and what the head worker's
# closure holds beside the radius worker's (``personal_head`` for every head: its import is inside a function, and
# the closure is the static one). ``personal_head`` imports the coordinate evaluation, so that module is of the
# closure with what it imports: its robustness protocol, the LMMSE kernels and the reception forward provider.
# Until the evaluation was split (phase 4, slice 7) the radius worker's closure held those too, through the bank
# that a data prior's channel fields read; they read it in ``forward.bank`` now.
RADIUS_WORKER, HEAD_WORKER = 'run_local_radius_compute', head_search.HEAD_WORKER
HEAD_ONLY = {'eeglayoutlab.workflows.head_search', 'eeglayoutlab.workflows.personal_head',
             'eeglayoutlab.workers.run_head_radius_compute',
             'eeglayoutlab.workflows.design_evaluation', 'eeglayoutlab.workflows.design_robustness',
             'eeglayoutlab.core.evaluation', 'eeglayoutlab.core.evaluation.lmmse',
             'eeglayoutlab.forward.reception_forward_provider', 'eeglayoutlab.adapters.runtime_identity'}


def head_search_root(base: Path) -> tuple[str, Path]:
    """``snapshot_root`` with the code the service's rules hash: the manifest of the workers' closures and a file for
    every module of every closure (the head worker's among them)."""
    root, workspace = snapshot_root(base, worker_code=True)
    assert all((Path(root) / path).is_file() for path in worker_files.closure_paths(HEAD_WORKER).values())
    return root, workspace


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    assert list(identity) == ['schema', 'code', 'data', 'threads', 'head', 'runtime']  # no inputs: slice 13, step 3
    assert identity['schema'] == 'local-radius-queue/2' and identity['threads'] == 2  # 1.0's: slice 14
    # The head worker's interpreter, on every platform (batch 3): NATIVE cannot run, so {'python': None}.
    assert identity['runtime'] == runtime_identity(NATIVE) == {'python': None}
    assert identity['head']['schema'] == 'head-radius-search/1'
    # The head is a package of ``data`` beside the base package (phase 4, slice 9): the content digest of its nine
    # files, which were the rows of ``head.digests`` before; NATIVE has no runtime rows, so no row is left there,
    # and ``head.digests`` left (slice 14).
    files = [*(f'{head}/{name}' for name in HEAD_FILES), f'{table}/manifest.json', f'{table}/index.npz',
             f'{table}/rows.npy']
    lines = sorted(f'{_sha(Path(root) / path)} {(Path(root) / path).stat().st_size} {path}\n' for path in files)
    assert list(identity['data']) == ['base', 'head-ixi002'] and identity['head'] == {'schema': 'head-radius-search/1'}
    assert identity['data']['head-ixi002'] == hashlib.sha256(''.join(lines).encode('utf-8')).hexdigest()
    assert identity['data']['base'] == head_cache(root, workspace).identity_for(K8)[0]['data']['base']
    # The code: the radius code identity (the radius worker's closure) merged with the head worker's closure, by
    # module name and sorted by it. A head search keeps the radius code whole, the radius worker's entry too.
    code = code_identity(root)
    radius_files, head_files = worker_files.closure_paths(RADIUS_WORKER), worker_files.closure_paths(HEAD_WORKER)
    # The two closures declare the same resources (slice 13, step 3), which the radius code identity holds already.
    declared = worker_files.resource_paths(RADIUS_WORKER)
    assert declared == worker_files.resource_paths(HEAD_WORKER) and list(code) == [*radius_files, *declared]
    assert list(identity['code']) == sorted({*radius_files, *head_files, *declared})
    assert len(identity['code']) == len(code) + len(HEAD_ONLY) == len(code) + 9
    assert set(identity['code']) - set(code) == HEAD_ONLY and set(head_files) - set(radius_files) == HEAD_ONLY
    assert set(identity['code']) - set(head_files) - set(declared) == {'eeglayoutlab.workers.run_local_radius_compute'}
    # The workflow package and the modules a head search shares with a radius search are in both, once.
    assert {'eeglayoutlab.workflows', 'eeglayoutlab.forward.head_package', 'eeglayoutlab.forward.scalp_node_table',
            'eeglayoutlab.forward.forward_pilot', 'eeglayoutlab.adapters.paths'} <= set(code)
    assert {module: identity['code'][module] for module in code} == code
    assert all(identity['code'][module] == _sha(Path(root) / path) for module, path in head_files.items())
    # The worker of an evaluation on a personal head is in no search's closure; no file path is a name. After the
    # modules, the resources the two closures declare, named under the package's resources (slice 13, step 3).
    assert 'eeglayoutlab.workers.personal_head_evaluation' not in identity['code']
    resources = worker_files.resource_paths(RADIUS_WORKER, HEAD_WORKER)
    assert list(identity['code'])[-len(resources):] == list(resources)
    assert all(identity['code'][name] == _sha(Path(root) / path) for name, path in resources.items())
    assert not any('/' in name or name.endswith('.py') for name in identity['code'] if name not in resources)
    # No inputs, as a radius identity has none: the search configuration, which nothing reads, left them.
    assert 'inputs' not in RadiusCache(root, 'python3').identity_for(K8)[0]
    assert key == request_key(request, identity)
    assert key != RadiusCache(root, 'python3').identity_for(K8)[1]
    text = jsjson.stringify(identity)
    assert not any(path in text for path in _absolute_paths(root, workspace))


def test_one_byte_of_the_head_workers_closure_or_of_an_input_is_another_key(tmp_path):
    root, workspace = head_search_root(tmp_path)
    request = {**K8, 'head_id': 'ixi002'}
    identity, key = head_cache(root, workspace).identity_for(request)
    head_files = worker_files.closure_paths(HEAD_WORKER)

    def changed(relative: str) -> tuple[set, set, str]:
        """The modules and inputs whose digest differs, and the key, after one more byte in ``relative``."""
        path = Path(root) / relative
        saved = path.read_bytes() if path.exists() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((saved or b'') + b'#')
        try:
            other, other_key = head_cache(root, workspace).identity_for(request)
        finally:
            if saved is None:
                path.unlink()
            else:
                path.write_bytes(saved)
        assert {name: value for name, value in other.items() if name != 'code'} == {
            name: value for name, value in identity.items() if name != 'code'}
        return ({module for module in identity['code'] if other['code'][module] != identity['code'][module]},
                set(), other_key)

    # Every module of the code, one at a time: what only a head search imports, what it shares with a radius search,
    # the packages above them, and the radius worker's own entry, which the radius code identity brings; then every
    # resource the two closures declare (slice 13, step 3).
    resources = worker_files.resource_paths(RADIUS_WORKER, HEAD_WORKER)
    files = {**worker_files.closure_paths(RADIUS_WORKER), **head_files, **resources}
    assert set(files) == set(identity['code']) and HEAD_ONLY <= set(files)
    assert files['eeglayoutlab.workers.run_local_radius_compute'] == radius_module.WORKER_SCRIPT
    for module, relative in files.items():
        modules, inputs, other_key = changed(relative)
        assert (modules, inputs) == ({module}, set()) and other_key != key, module
    # The search configuration, an input until slice 13, step 3, is read by nothing: the same key.
    assert changed('configs/single_head_optimization.json') == (set(), set(), key)
    # A file in no closure of the two workers changes nothing: another worker's module, a module beside the closure's
    # in the package, a script.
    others = worker_files.closure_paths()
    unrelated = [others['eeglayoutlab.workflows.source_reception'], others['eeglayoutlab.workers.design_evaluation'],
                 'src/eeglayoutlab/b.py', 'src/eeglayoutlab/workflows/unlisted.py', 'scripts/run_head_radius_compute.py']
    assert not {'eeglayoutlab.workflows.source_reception',
                'eeglayoutlab.workers.design_evaluation'} & set(identity['code'])
    for path in unrelated:
        assert changed(path) == (set(), set(), key), path
    # A module of the closure without its file fails as a missing code file does; a root whose manifest does not
    # name the head worker cannot form the identity.
    missing = Path(root) / head_files['eeglayoutlab.workflows.head_search']
    saved = missing.read_bytes()
    missing.unlink()
    with pytest.raises(OSError) as caught:
        head_cache(root, workspace).identity_for(request)
    assert error_code(caught.value) == 'ENOENT'
    missing.write_bytes(saved)
    assert head_cache(root, workspace).identity_for(request)[1] == key
    manifest = Path(root) / launch.WORKERS / 'closures.json'
    recorded = jsjson.parse(manifest.read_text(encoding='utf-8'))
    del recorded['workers'][HEAD_WORKER]
    manifest.write_text(jsjson.stringify(recorded), encoding='utf-8')
    with pytest.raises(IdentityError) as refused:
        head_cache(root, workspace).identity_for(request)
    assert str(refused.value) == MANIFEST_ERROR
    assert RadiusCache(root, 'python3').identity_for(K8)[0]['code'] == code_identity(root)  # the radius worker's stays


def test_a_listing_identifies_a_head_search_without_reading_its_code_again(tmp_path, monkeypatch):
    """A library listing forms the identity of every stored record at each refresh. A head search's code is the
    head worker's closure, some forty files: they are hashed through the memo of the head's other rows
    (``InputIntegrity``), so a record whose files kept their stamps costs no read, and one byte of a module is
    still read and seen."""
    from eeglayoutlab.jobs import nodefs, records

    root, workspace = head_search_root(tmp_path)
    cache = head_cache(root, workspace)
    request = {**K8, 'head_id': 'ixi002'}
    code, fixed = cache.get_identity(), cache.get_inputs()
    first = cache.identity_for(request, code, fixed)
    assert 'inputs' not in first[0] and fixed == {}  # no file is an input since slice 13, step 3
    streamed, raw = [], []
    read_stream, read_file = nodefs.read_stream, records.read_file
    monkeypatch.setattr(nodefs, 'read_stream', lambda path, *rest: (streamed.append(path), read_stream(path, *rest))[1])
    monkeypatch.setattr(records, 'read_file', lambda path, *rest: (raw.append(path), read_file(path, *rest))[1])
    def code_read(reads: list) -> list:  # the head's table.json is parsed at every identity: not code
        return [os.path.basename(path) for path in reads if path.endswith('.py')]

    for _ in range(3):  # three records of one listing
        assert cache.identity_for(request, code, fixed) == first
    assert code_read(streamed) == [] and code_read(raw) == []
    assert {os.path.basename(path) for path in (*streamed, *raw)} == {'table.json'}
    module = worker_files.closure_paths('run_head_radius_compute')['eeglayoutlab.workflows.head_search']
    with open(Path(root) / module, 'ab') as handle:
        handle.write(b'\n# one more line\n')
    assert cache.identity_for(request, code, fixed)[1] != first[1]
    assert code_read(streamed) == ['head_search.py'] and code_read(raw) == []
    # Without the listing's own readings an identity reads the radius code itself (raw), its declared resources
    # among it, and no search configuration.
    cache.identity_for(request)
    resources = worker_files.resource_paths(RADIUS_WORKER)
    assert len(code_read(raw)) == len(code) - len(resources)
    assert {path for path in raw if '/resources/' in path} == {os.path.join(root, path) for path in resources.values()}
    assert not [path for path in raw if path.endswith('single_head_optimization.json')]


def test_a_personal_head_has_workspace_rows_only(tmp_path):
    root, workspace = head_search_root(tmp_path)
    request = {**K8, 'head_id': PERSONAL}
    identity, key = head_cache(root, workspace).identity_for(request)
    # The head is the package ``head-personal-<id>`` of ``data``, read from its folder; no row and no name tells
    # where the workspace is (before slice 9 its files were ``workspace:heads/<id>/...`` rows).
    assert list(identity['data']) == ['base', f'head-{PERSONAL}'] and identity['head'] == {'schema': 'head-radius-search/1'}
    r_head = head_cache(root, workspace).identity_for({**K8, 'head_id': 'ixi002'})[0]
    assert identity['data'][f'head-{PERSONAL}'] != r_head['data']['head-ixi002']
    assert identity['data']['base'] == r_head['data']['base']
    assert 'workspace:' not in jsjson.stringify(identity)
    # The code is the one of a search on an R head: the head worker's closure holds ``personal_head`` (which resolves
    # the head's folder) for every head, and no file is added for a personal one. The design worker of a personal
    # head is not hashed.
    assert identity['code'] == head_cache(root, workspace).identity_for({**K8, 'head_id': 'ixi002'})[0]['code']
    assert list(identity['code']) == sorted({*code_identity(root), *worker_files.closure_paths(HEAD_WORKER),
                                             *worker_files.resource_paths(HEAD_WORKER)})
    assert identity['code']['eeglayoutlab.workflows.personal_head'] == _sha(
        Path(root) / 'src/eeglayoutlab/workflows/personal_head.py')
    assert 'eeglayoutlab.workers.personal_head_evaluation' not in identity['code']
    assert list(identity) == ['schema', 'code', 'data', 'threads', 'head', 'runtime']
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


def _assigned(path: str, names: tuple[str, ...], within: Any = None) -> dict:
    """The literal values assigned to ``names`` at the top of the module ``path`` (of the class ``within``)."""
    body = ast.parse((REPOSITORY / path).read_text(encoding='utf-8')).body
    if within is not None:
        body = next(node for node in body if isinstance(node, ast.ClassDef) and node.name == within).body
    return {node.targets[0].id: ast.literal_eval(node.value) for node in body
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names}


def test_the_head_search_code_is_the_closure_of_the_worker_the_science_names():
    """The science keeps no list of its code files (phase 4 plan, slice 5): each computer names its worker, whose
    closure it records as ``provenance.code_sha256``; the service hashes the closure of the same worker, so the two
    agree module for module (``RadiusJobs._closed`` and ``cli.run.search_one`` compare them)."""
    science = 'src/eeglayoutlab/workflows/'
    removed = ('CODE_FILES', 'PERSONAL_CODE_FILES', 'SHARED_CODE_FILES')
    values = _assigned(science + 'head_search.py', (*removed, 'SHARE_FLOOR', 'HEAD_DATA_PRIOR', 'HEAD_REFUSAL_CODES',
                                                     'SCHEMA'))
    assert not set(removed) & set(values)
    assert values['SHARE_FLOOR'] == head_search.SHARE_FLOOR and values['SCHEMA'] == head_search.SCHEMA
    assert values['HEAD_DATA_PRIOR'] == HEAD_DATA_PRIOR and values['HEAD_REFUSAL_CODES'] == head_search.REFUSAL_CODES
    # The workers the computers name are the ones whose closures the service hashes and whose modules it starts.
    assert _assigned(science + 'radius_search.py', ('worker',), 'LocalRadiusComputer') == {'worker': RADIUS_WORKER}
    assert _assigned(science + 'head_search.py', ('worker',), 'HeadRadiusComputer') == {
        'worker': head_search.HEAD_WORKER}
    shared = _assigned(science + 'shared_radius_search.py', (*removed, 'WORKER', 'SCHEMA'))
    assert shared == {'WORKER': head_search.SHARED_WORKER, 'SCHEMA': head_search.SHARED_SCHEMA}
    assert radius_module.WORKER_SCRIPT == launch.worker(RADIUS_WORKER)
    assert radius_module.HEAD_WORKER_SCRIPT == launch.worker(head_search.HEAD_WORKER)
    assert head_search.SHARED_WORKER_SCRIPT == launch.worker(head_search.SHARED_WORKER)
    # Each closure holds its worker's entry and the module that computes; the joint search's holds the head search's
    # but for the head worker's entry.
    head, joint = (worker_files.closure_paths(worker)
                   for worker in (head_search.HEAD_WORKER, head_search.SHARED_WORKER))
    assert head['eeglayoutlab.workflows.head_search'] == science + 'head_search.py'
    assert head['eeglayoutlab.workers.run_head_radius_compute'] == radius_module.HEAD_WORKER_SCRIPT
    assert joint['eeglayoutlab.workflows.shared_radius_search'] == science + 'shared_radius_search.py'
    assert joint['eeglayoutlab.workers.run_shared_radius_compute'] == head_search.SHARED_WORKER_SCRIPT
    assert set(head) - set(joint) == {'eeglayoutlab.workers.run_head_radius_compute'}
    assert set(joint) - set(head) == {'eeglayoutlab.workflows.shared_radius_search',
                                     'eeglayoutlab.workers.run_shared_radius_compute'}


def test_the_service_module_imports_no_science_and_no_json():
    # The service names the science by worker and module name only (since phase 4, slice 7 the science is in this
    # package: ``workflows``, ``forward``, ``adapters``, ``core``); it imports none of it.
    tree = ast.parse((REPOSITORY / 'src/eeglayoutlab/jobs/head_search.py').read_text(encoding='utf-8'))
    names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module or '' for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    science = ('workflows', 'forward', 'adapters', 'core', 'workers')
    assert not any(name == 'json' or 'compact_eeg' in name or name.split('.')[0] in science
                   or name.split('.')[:2] in (['eeglayoutlab', part] for part in science) for name in names), names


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


@pytest.mark.parametrize('event, words', [
    ({'type': 'error', 'code': 'head_reference_screen'}, 'the search was refused (head_reference_screen)'),
    ({'type': 'error', 'code': 'head_region_share', 'site': 'XX'}, 'the search was refused (head_region_share)'),
    ({'type': 'error'}, 'worker exited with code 2'),
])
def test_a_refusal_without_a_message_names_its_code_not_undefined(monkeypatch, event, words):
    """A worker's refusal line that carries no message (every refusal of a joint search, which names no head; a head
    search's whose numbers do not validate) fails with its code, never ``undefined`` (plan 0007, slice 4; 0006's
    known limit)."""
    class Worker:
        async def wait(self) -> Any:
            return SimpleNamespace(code=2, signal=None)

    async def start(python: str, args: list, *, on_event: Any, **options: Any) -> Worker:
        on_event(event, None)
        return Worker()
    monkeypatch.setattr(cli_run, 'start_worker', start)
    env = cli_run.CliEnvironment(root=str(Path(__file__).resolve().parents[2]), python='python3', inputs=None,
                                 native_python=NATIVE)
    with pytest.raises(RuntimeError) as raised:
        cli_run.run_worker_sync(env, radius_module.HEAD_WORKER_SCRIPT, '{}', threads=2, timeout_ms=60000,
                                label='search', refusal=lambda line: refusal_message(None, line))
    assert str(raised.value) == words


@pytest.mark.parametrize('event, close, words', [
    (None, (None, 'SIGKILL'), 'worker exited with code null (plugin noise_models:fx.noise; SIGKILL)'),
    (None, (3, None), 'worker exited with code 3 (plugin noise_models:fx.noise; exit 3)'),
    ({'type': 'error', 'message': 'a plugin raised'}, (1, None), 'a plugin raised'),
])
def test_a_worker_that_dies_names_the_plugins_it_ran(monkeypatch, event, close, words):
    """The command line's text for a worker that died with no error line while plugins were selected names them and
    its signal or exit status; a worker's own error line stays as it is (plan 0007, slice 4)."""
    class Worker:
        async def wait(self) -> Any:
            return SimpleNamespace(code=close[0], signal=close[1])

    async def start(python: str, args: list, *, on_event: Any, **options: Any) -> Worker:
        if event is not None:
            on_event(event, None)
        return Worker()
    monkeypatch.setattr(cli_run, 'start_worker', start)
    env = cli_run.CliEnvironment(root=str(Path(__file__).resolve().parents[2]), python='python3', inputs=None,
                                 native_python=NATIVE)
    selection = jsjson.stringify({'schema': 'eeglayoutlab-worker-extensions/1',
                                  'plugins': [{'key': 'noise_models:fx.noise'}]})
    with pytest.raises(RuntimeError) as raised:
        cli_run.run_worker_sync(env, 'src/eeglayoutlab/workers/design_evaluation.py', '{}', threads=1,
                                timeout_ms=60000, label='evaluate', extensions=selection)
    assert str(raised.value) == words


def test_a_worker_that_cannot_start_does_not_blame_the_plugins(monkeypatch):
    """A spawn or transport error (``on_error``) is the worker's own failure, not a plugin's death: its message as it is
    (review of slice 4)."""
    class Worker:
        async def wait(self) -> Any:
            return SimpleNamespace(code=-2, signal=None)

    async def start(python: str, args: list, *, on_error: Any, **options: Any) -> Worker:
        on_error(cli_run.WorkerError('spawn python3 ENOENT'))
        return Worker()
    monkeypatch.setattr(cli_run, 'start_worker', start)
    env = cli_run.CliEnvironment(root=str(Path(__file__).resolve().parents[2]), python='python3', inputs=None,
                                 native_python=NATIVE)
    selection = jsjson.stringify({'schema': 'eeglayoutlab-worker-extensions/1',
                                  'plugins': [{'key': 'noise_models:a'}, {'key': 'metrics:b'}]})
    with pytest.raises(RuntimeError) as raised:
        cli_run.run_worker_sync(env, 'src/eeglayoutlab/workers/design_evaluation.py', '{}', threads=1,
                                timeout_ms=60000, label='evaluate', extensions=selection)
    assert str(raised.value) == 'spawn python3 ENOENT'
