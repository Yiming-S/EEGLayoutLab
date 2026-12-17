"""What is left of the key comparisons with the Node host (design 0001, phase 2 exit criterion 1; plan B1-B12).

For every synthetic root variant, interpreter configuration and request, ``eeglayoutlab.jobs`` gave the
configuration, identity text, admission text and key that Node's ``LocalComputeQueue``, ``DesignEvaluationService``,
``ElectrodeEditorService`` and ``SourceReceptionService`` gave, or failed the same way, and with
``EEG_KEY_PARITY_ROOT`` the same on a real installation. Those comparisons ran the host, and left with it in slice 2
of the phase 4 plan (docs/design/0001-phase-4-plan.md, which lists what each guarded): a key of 0.x holds the
absolute paths of the session that computed it, so no recording of the host could answer them. The keys of 1.0 get
their own tests in slice 14.

What stays runs no Node:

- Optimization batch 3 departs from the frozen Node host in four identity rules
  (``key_parity_support.NODE_DEPARTURES``): the interpreter fingerprint on macOS, the radius code, the design
  worker's six core modules and the editor's parent digest; phase 4 in two more: a worker is a module, and an
  identity names its code in one member, ``code``, by module name over the import closure of the worker that
  computes (slice 5), which is the form the radius code and the design worker's modules now have.
  ``test_code_identity_covers_the_radius_worker_modules_only`` and
  ``test_python_identities_depart_from_node_in_the_batch_3_rules`` pin Python's own rules against Node's, as
  ``frozen_node_rules`` restores them. The tests that compare with the host's recorded answers still run under
  Node's rules (the ``node_identity_rules`` fixture of tests/conftest.py):
  ``test_the_node_comparison_lists_name_existing_tests`` keeps those lists.
- With ``EEG_KEY_PARITY_ROOT=<checkout>``, every stored design and editor cache and every batch ``request.json`` of
  that real installation, under the root (0.x) and in the data directory ``EEG_KEY_PARITY_DATA_DIR`` names (1.0),
  must re-derive its key (marked ``data_bundle``), and every reception cache there reads back as the service gives
  it (under Python's rules: those of 0.x through the legacy record layout, read only, as 1.0 reads them). Nothing is written under that root or in that
  directory.
- The storage test's injected native context (check-service-storage.mjs:50 of the host's tests), ported:
  ``test_source_identity_uses_its_injected_native_context_without_a_design_service``.
"""
from __future__ import annotations

import contextlib
import errno
import os
from pathlib import Path
import re
import sys
from typing import Any, Optional

import pytest

from eeglayoutlab.jobs import identity as py_identity
from eeglayoutlab.jobs import nodepath
from eeglayoutlab.jobs import records as py_records
from eeglayoutlab.jobs import runtime as py_runtime
from eeglayoutlab.jobs.identity import request_key
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.workspace import LOCAL_OWNER

from moved_modules import MOVED_PACKAGES
import worker_files

from .key_parity_support import (
    BAD_UTF8_NAME, BANK, CONDA_META, EDITOR_ACCEPTED, EDITOR_PARENTS, EDITOR_ROOT_CONFIGS, EDITOR_SOME,
    LINE_TERMINATOR_DIST_INFO, MOVED_TO_CORE, NATIVE, NATIVE_DIST_INFO, NODE_ATLAS_CODE, NODE_DATA_PRIOR_FILES,
    NODE_DEPARTURES,
    NODE_DESIGN_CODE_FILES, NODE_DESIGN_WORKFLOW, NODE_EDITOR_WORKFLOW, NODE_RADIUS_CODE_FILES,
    NODE_RECEPTION_V2_WORKFLOW, NODE_RECEPTION_WORKFLOW, NODE_ROBUSTNESS, NODE_V1_CODE, NODE_V2_CODE, NODE_WORKERS,
    PRIOR, RADIUS_CODE_NAMES, RADIUS_ROOTS, RECEPTION_REQUESTS, RECEPTION_ROOT_CONFIGS, RECEPTION_ROOTS,
    RECEPTION_SOME, REQUESTS, ROOTS, SPATIAL, TABLE_DIR, Case, EditorCases, EnvelopeCases, PythonCases, all_requests,
    browser_submission, build_reception_roots, build_roots, canonical_requests, coordinate_sources, design_root,
    digest, editor_context_cases, frozen_node_rules, needs_node, node_code_identity, node_copies,
    node_runtime_identity,
    radius_cases, radius_corpus, radius_outcome, radius_root, reception_context_cases, reception_request, require,
    spec_case, synthetic_cases
)
from .test_design_identity import REQUEST as DESIGN_REQUEST

CASES = synthetic_cases()


@pytest.fixture(scope='session')
def synthetic(tmp_path_factory):
    """The roots, the cases, and what ``eeglayoutlab.jobs`` gives for each case. Until the host left, the third was
    what Node's ``LocalComputeQueue`` and ``DesignEvaluationService`` gave, and the two were compared case by case."""
    base = tmp_path_factory.mktemp('key-parity')
    roots = build_roots(base / 'roots')
    requests = all_requests()
    specs = {case.id: spec_case(case, *roots[case.root], requests) for case in CASES}
    return roots, specs, {'by_id': {case.id: PythonCases().run(specs[case.id]) for case in CASES},
                          'platform': sys.platform}


def _digests(result):
    return list(jsjson.parse(result['identity'])['digests'])


@needs_node
def test_variants_reach_their_branches(synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    roots, _, node = synthetic
    result = node['by_id']
    linux = node['platform'] != 'darwin'
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731

    # Managed-runtime rows: the interpreter, conda records in code-unit order, matching dist-info, two sources.
    native = ok('simnibs/default/empty')
    site = f'{NATIVE}/lib/python3.11/site-packages'
    meta = sorted((n for n in CONDA_META if n.endswith('.json')), key=lambda n: n.encode('utf-16-be'))
    assert meta[-2:] == ['\U0001F600.json', '\uff5a.json']
    matching = sorted(n for n in NATIVE_DIST_INFO
                      if re.fullmatch('(simnibs|cortech|numpy|scipy)-[^\n\r\u2028\u2029]*\\.dist-info', n))
    assert not set(LINE_TERMINATOR_DIST_INFO) & set(matching)
    assert [p for p in _digests(native) if p.startswith('.runtime/')] == [
        f'{NATIVE}/bin/python', *(f'{NATIVE}/conda-meta/{n}' for n in meta), *(f'{site}/{n}/METADATA' for n in matching),
        f'{site}/simnibs/simulation/fem.py', f'{site}/simnibs/mesh_tools/mesh_io.py']
    simnibs_root = roots['simnibs'][0]
    assert native['config'] == {'repositoryRoot': simnibs_root, 'python': f'{simnibs_root}/{NATIVE}/bin/python',
                                'nativePython': f'{simnibs_root}/{NATIVE}/bin/python'}
    # A radius override never reaches the native workflows while a managed runtime exists.
    assert ok('simnibs/explicit/empty')['config']['python'] == '/explicit/python'
    assert ok('simnibs/explicit/empty')['identity'] == native['identity']
    # Another spelling of the same interpreter leaves the rows out; the exact string keeps them.
    for config in ('direct-dot', 'direct-dotdot', 'direct-link'):
        spelled = ok(f'simnibs/{config}/empty')
        assert not any(p.startswith('.runtime/') for p in _digests(spelled))
        assert jsjson.parse(spelled['identity'])['python'] != native['config']['nativePython']
    assert ok('simnibs/direct-exact/empty')['identity'] == native['identity']
    # Table runtime rows, SimNIBS precedence, and the table branch reached by its exact string.
    assert any(p.startswith('.runtime/compute-linux-64/conda-meta/') for p in _digests(ok('linux64/default/empty')))
    assert not any('compute-linux-64' in p for p in _digests(ok('both/default/empty')))
    assert any('compute-linux-64' in p for p in _digests(ok('both/direct-table/empty')))
    assert ok('dangling/default/empty')['config']['nativePython'] == 'python3'
    # Interpreter precedence with JavaScript's || (an empty string falls through).
    assert ok('base/default/empty')['config']['nativePython'] == 'python3'
    assert ok('base/env/empty')['config']['nativePython'] == '/env/python'
    assert ok('base/env-empty/empty')['config']['nativePython'] == 'python3'
    assert ok('base/explicit-empty/empty')['config']['nativePython'] == '/env/python'
    # The symlinked root keeps its spelling in identity.python; containment uses the real path.
    link, real = roots['symlinked']
    assert link != real and jsjson.parse(ok('symlinked/default/empty')['identity'])['python'] == f'{link}/{NATIVE}/bin/python'
    assert not any(p.startswith('.runtime/') for p in _digests(ok('symlinked/direct-realpath/empty')))
    # Raw pointer strings stay raw; built paths are normalized.
    odd = _digests(ok('odd/default/empty'))
    for raw in ('./results//v2/bank/runs/r/batches/b/bank.npz', f'{roots["odd"][1]}/data/candidates.npz',
                'data/x/../sources.npz', 'data/head.msh/', 'data//scalp/./mapping.npy',
                'results/v2/bank/runs/r/run_manifest.json', 'data/scalp/external_scalp_vertices_m.npy'):
        assert raw in odd
    assert BANK not in odd and f'{TABLE_DIR}/index.npz' in odd
    # Optional rows only for truthy options, in Node's order.
    assert _digests(ok('base/default/robustness+data_prior'))[-4:] == [
        'src/compact_eeg/workflows/design_robustness.py', *NODE_DATA_PRIOR_FILES]
    assert 'src/compact_eeg/workflows/design_robustness.py' in _digests(ok('base/default/robustness-object'))
    assert _digests(ok('base/default/data_prior-zero')) == _digests(ok('base/default/evaluate'))
    assert _digests(ok('full/default/head-array')) == _digests(ok('full/default/head'))
    assert _digests(ok('full/default/head-deep-array')) == _digests(ok('full/default/head'))  # 1000 levels deep
    # Failures: one broken thing each, then two whose order Node fixes (the first error in Node's order wins).
    mismatch = {'message': '外部表面筛选文件身份不匹配'}
    for case_id, error in {
        'broken-no_pointer/default/empty': {'code': 'ENOENT'}, 'broken-no_source/default/empty': {'code': 'ENOENT'},
        'broken-report_absolute/default/empty': {'code': 'ENOENT'},
        'broken-escape/default/empty': {'message': '输入文件超出本项目'},
        'broken-escape_prefix/default/empty': {'message': '输入文件超出本项目'},
        'broken-bank_sha/default/empty': {'message': '前向库身份不匹配'},
        'broken-candidate_sha/default/empty': {'message': '候选坐标身份不匹配'},
        'broken-admission_sha/default/empty': mismatch, 'broken-admission_geometry/default/empty': mismatch,
        'broken-table_sha/default/empty': {'message': '预计算头皮节点表身份不匹配'},
        'broken-scenario_sha/default/scenario': {'message': '电导率情景头皮节点表身份不匹配'},
        'broken-head_sha/default/head': {'message': '头模头皮节点表身份不匹配'},
        # Only a missing optional pointer is tolerated.
        'broken-table_dir/default/empty': {'code': 'EISDIR'}, 'broken-scenario_dir/default/scenario': {'code': 'EISDIR'},
        'broken-head_dir/default/head': {'code': 'EISDIR'}, 'broken-table_corrupt/default/empty': {'name': 'SyntaxError'},
        'broken-scenario_corrupt/default/scenario': {'name': 'SyntaxError'},
        'broken-head_corrupt/default/head': {'name': 'SyntaxError'},
        'broken-admission_null/default/empty': {'message': "Cannot read properties of null (reading 'path')"},
        'broken-table_array/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-table_string/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-table_object/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-mesh_null/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-no_mesh_path/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-no_source_inputs/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-mesh_nul/default/empty': {'code': 'ERR_INVALID_ARG_VALUE'},
        'broken-no_init/default/empty': {'code': 'ENOENT'}, 'broken-dir_init/default/empty': {'code': 'EISDIR'},
        'broken-admission_bom/default/empty': {'name': 'SyntaxError'},
        'broken-scenario_false/default/scenario': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-scenario_null/default/scenario': {'message': "Cannot read properties of null (reading 'manifest_path')"},
        'broken-head_zero/default/head': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-head_null/default/head': {'message': "Cannot read properties of null (reading 'manifest_path')"},
        'broken-no_init+no_mesh_path/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-mesh_nul+no_init/default/empty': {'code': 'ERR_INVALID_ARG_VALUE'},
        'broken-mesh_nul+no_source_inputs/default/empty': {'code': 'ERR_INVALID_ARG_TYPE'},
        'broken-dir_init+no_source/default/empty': {'code': 'ENOENT'},
        'broken-bank_sha+candidate_sha/default/empty': {'message': '前向库身份不匹配'},
        'broken-candidate_sha+admission_sha/default/empty': {'message': '候选坐标身份不匹配'},
        'broken-admission_sha+table_sha/default/empty': mismatch,
        'broken-table_sha+scenario_sha/default/scenario': {'message': '预计算头皮节点表身份不匹配'},
        'broken-scenario_sha+head_sha/default/scenario+head': {'message': '电导率情景头皮节点表身份不匹配'},
    }.items():
        outcome = result[case_id]
        assert not outcome['ok'] and {k: outcome.get(k) for k in error} == error, case_id
    # An input that cannot be opened fails before an earlier directory that opens and fails when read, in Node's
    # order with one thread-pool worker (not checked for a user who can read any file).
    unreadable = f'{roots["broken-unreadable_sources"][1]}/data/sources.npz'
    if not os.access(unreadable, os.R_OK):
        for case_id in ('broken-unreadable_sources/default/empty', 'broken-dir_init+unreadable_sources/default/empty'):
            assert result[case_id].get('code') == 'EACCES', case_id
    # A falsy nominal table pointer is skipped like a missing one.
    for name in ('table_false', 'table_zero', 'table_empty', 'table_null'):
        assert ok(f'broken-{name}/default/empty')['identity'] == ok('base/default/empty')['identity'], name
    # Bytes that are not UTF-8 are read as U+FFFD; a lone surrogate in a path opens the file named U+FFFD.
    odd_bytes = ok('odd-bytes/default/empty')
    assert jsjson.parse(odd_bytes['admission'])['note'] == 'a\ufffdb\ufffd\ufffd\ufffdc\ufffd'
    assert jsjson.parse(odd_bytes['identity'])['digests']['data/\ud800.npz'] == digest('sources')
    for case_id, message in {
        'base/default/scenario': '电导率情景评价需要名义头皮节点表，用于核对同一电极采样。',
        'broken-table_null/default/scenario': '电导率情景评价需要名义头皮节点表，用于核对同一电极采样。',
        'table/default/scenario': '该电导率情景的头皮节点表尚未预计算',
        'table/default/scenario-number': '该电导率情景的头皮节点表尚未预计算',
        'table/default/head': '该头模或其头皮节点表尚未预计算',
        'full/default/bad-scenario': '电导率情景名称无效', 'full/default/bad-scenario-newline': '电导率情景名称无效',
        'full/default/bad-scenario-dash': '电导率情景名称无效', 'full/default/scenario-object': '电导率情景名称无效',
        'full/default/bad-head': '头模编号无效', 'full/default/bad-head-newline': '头模编号无效',
        'full/default/bad-head-dot': '头模编号无效', 'full/default/head-empty-array-first': '头模编号无效',
        'full/default/scenario-tostring': 'Cannot convert object to primitive value',
        'full/default/head-tostring': 'Cannot convert object to primitive value',
    }.items():
        assert result[case_id] == {**result[case_id], 'ok': False, 'message': message}, case_id
        assert 'code' not in result[case_id], case_id  # a refusal of the service's own, not an error of the system
    assert ok('full/default/scenario+head')
    # Real paths (nodefs): InputIntegrity's root comes from realpathSync (link targets lexically, the spelling
    # kept), each input from realpath(3) (physically; on macOS in the on-disk case and normalization).
    lexical = jsjson.parse(ok('lexical/default/empty')['identity'])['digests']
    assert lexical['src/compact_eeg/workflows/paths.py'] == digest('decoy code')
    assert lexical['src/compact_eeg/workflows/head_model.py'] == digest('code')
    insensitive = {name: os.path.exists(roots[name][0]) for name in ('upper-root', 'nfd-root')}
    for name, spelled in insensitive.items():
        # A root spelled differently from the disk refuses every input; elsewhere it does not exist.
        expected = {'message': '输入文件超出本项目'} if spelled else {'code': 'ENOENT'}
        outcome = result[f'{name}/default/empty']
        assert {k: outcome.get(k) for k in expected} == expected, name
    for name, spelled in (('upper-link', insensitive['upper-root']), ('nfd-link', insensitive['nfd-root'])):
        # A link whose target spells the root differently stays inside it: the same digests as the base root.
        if spelled:
            assert ok(f'{name}/default/empty')['identity'] == ok('base/default/empty')['identity'], name
        else:
            assert result[f'{name}/default/empty']['code'] == 'ENOENT', name
    # A conda record whose name is not UTF-8 is listed as U+FFFD and cannot be opened (Linux; macOS refuses it).
    if os.path.exists(os.fsencode(roots['bad-utf8'][0]) + f'/{NATIVE}/conda-meta/'.encode() + BAD_UTF8_NAME):
        assert result['bad-utf8/default/empty']['code'] == 'ENOENT'
    else:
        assert ok('bad-utf8/default/empty')['identity'] == ok('simnibs/default/empty')['identity'].replace(
            roots['simnibs'][0], roots['bad-utf8'][0])
    # Every canonical request of the phase 1 corpus has its tables on the full root.
    assert canonical_requests() and all(result[f'full/default/{name}']['ok'] for name in canonical_requests())
    # The interpreter fingerprint enters keys off macOS only; a fake interpreter gives {python: null}.
    assert ('"runtime":' in ok('base/default/empty')['identity']) == linux
    assert ('"runtime":{"python":null}' in native['identity']) == linux


# --- The radius identity (slice 3) -------------------------------------------------------------------------------

RADIUS_CORPUS = radius_corpus()
RADIUS_WORKER = 'scripts/run_local_radius_compute.py'


@pytest.fixture(scope='session')
def radius_synthetic(tmp_path_factory):
    """The radius roots, the cases, and the service's identity outcome of each (the host's, until it left)."""
    base = tmp_path_factory.mktemp('radius-parity')
    roots = {}
    for name, options in RADIUS_ROOTS.items():
        root = radius_root(base / 'roots' / name, **options)
        roots[name] = (root, os.path.realpath(root))
    cases = radius_cases(roots, RADIUS_CORPUS)
    return roots, {case['id']: case for case in cases}, {case['id']: radius_outcome(case) for case in cases}, \
        {'platform': sys.platform}


def _code(result) -> dict:
    return jsjson.parse(result['identity'])['code']


@needs_node
def test_radius_variants_reach_their_branches(radius_synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    roots, _, result, output = radius_synthetic
    linux = output['platform'] != 'darwin'
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731
    failed = lambda case_id: result[case_id]  # noqa: E731

    # The code files: the worker, its configuration and the two pointers, then the top-level *.py (a dot file too)
    # in UTF-16 code-unit order; nested workflows and other names never.
    whole = ok('radius-base/default/whole')
    code = list(_code(whole))
    assert code[:4] == [RADIUS_WORKER, 'configs/single_head_optimization.json', 'results/v2/current_multiregion_bank.json',
                        'results/v2/current_surface_admissibility.json']
    names = [path.removeprefix('src/compact_eeg/') for path in code[4:]]
    assert all(path.startswith('src/compact_eeg/') and '/' not in name for path, name in zip(code[4:], names))
    assert names == nodepath.js_sort(names) and names != sorted(names)
    assert {name for name in RADIUS_CODE_NAMES if name.endswith('.py')} <= set(names)
    assert not {'notes.txt', 'cache.pyc', 'module.py.bak'} & set(names)
    assert names.index('\U0001F600.py') < names.index('\uff5a.py')
    assert _code(whole)[RADIUS_WORKER] == digest('radius worker')
    assert jsjson.parse(whole['identity'])['version'] == 'local-radius-queue/1'
    assert jsjson.parse(whole['identity'])['threads'] == 2
    # The data-prior files only for a truthy data_prior, after the code files.
    assert list(_code(ok('radius-base/default/prior')))[-3:] == list(NODE_DATA_PRIOR_FILES)
    assert list(_code(ok('radius-base/default/prior-empty-object')))[-3:] == list(NODE_DATA_PRIOR_FILES)
    for name in ('prior-zero', 'prior-empty-string', 'spatial', 'empty', 'array', 'string'):
        assert ok(f'radius-base/default/{name}')['identity'] == whole['identity'], name
    assert ok('radius-no_prior/default/whole') and failed('radius-no_prior/default/prior')['code'] == 'ENOENT'
    # Requests differ only in their keys; a member read of null fails as in V8.
    assert len({ok(f'radius-base/default/{name}')['key'] for name in ('whole', 'preset', 'spatial', 'empty')}) == 4
    assert failed('radius-base/default/null')['message'] == "Cannot read properties of null (reading 'data_prior')"
    # A code file linked out of the root is followed (plan B8): its target's bytes, under its own name.
    assert _code(ok('radius-linked/default/whole'))['src/compact_eeg/linked.py'] == digest('outside code')
    for name, code_name in (('py_directory', 'EISDIR'), ('dangling_code', 'ENOENT'), ('no_src', 'ENOENT'),
                            ('no_worker', 'ENOENT')):
        assert failed(f'radius-{name}/default/whole')['code'] == code_name, name
    unreadable = f'{roots["radius-unreadable_code"][1]}/src/compact_eeg/b.py'
    if not os.access(unreadable, os.R_OK):
        assert failed('radius-unreadable_code/default/whole')['code'] == 'EACCES'
    # The compute interpreter: python || EEG_COMPUTE_PYTHON || the managed runtime || 'python3'.
    simnibs = roots['radius-simnibs'][0]
    for config, python in (('default', f'{simnibs}/{NATIVE}/bin/python'), ('explicit', '/explicit/python'),
                           ('env', '/env/python'), ('env-empty', f'{simnibs}/{NATIVE}/bin/python'),
                           ('explicit-empty', '/env/python')):
        assert ok(f'radius-simnibs/{config}/whole')['config']['python'] == python, config
    assert ok('radius-base/default/whole')['config']['python'] == 'python3'
    assert ok('radius-linux64/default/whole')['config']['python'].endswith('/.runtime/compute-linux-64/bin/python')
    assert ok('radius-dangling/default/whole')['config']['python'] == 'python3'
    # A linked root keeps its spelling; the same files give the same code digests.
    link, real = roots['radius-symlinked']
    assert link != real and ok('radius-symlinked/default/whole')['config']['repositoryRoot'] == link
    assert _code(ok('radius-symlinked/default/whole')) == _code(ok('radius-simnibs/default/whole'))
    # The interpreter fingerprint enters keys off macOS only.
    assert ('"runtime":' in whole['identity']) == linux
    assert RADIUS_CORPUS and all(result[f'radius-base/default/{name}']['ok'] for name in RADIUS_CORPUS)


_SCRIPT_MODULES = {script: f'eeglayoutlab.workers.{name}' for name, script in NODE_WORKERS.items()}


def _module_of(path: str) -> str:
    """The module a code file of one of Node's lists is under the service's rules: a worker's script is the worker's
    module, a file under ``src`` the module of that path (a package for its ``__init__.py``)."""
    if path in _SCRIPT_MODULES:
        return _SCRIPT_MODULES[path]
    assert path.startswith('src/') and path.endswith('.py'), path
    module = path[len('src/'):-len('.py')].removesuffix('/__init__').replace('/', '.')
    # Where the module is since phase 4 moved it (slices 6 and 7); ``compact_eeg`` itself has no counterpart.
    return MOVED_TO_CORE.get(module) or MOVED_PACKAGES.get(module) or module


def _file_now(path: str) -> str:
    """The file of this checkout that holds the module a code file of one of Node's lists names under ``src``."""
    module = _module_of(path).replace('.', '/')
    return f'src/{module}/__init__.py' if path.endswith('/__init__.py') else f'src/{module}.py'


def _top_level(files: dict[str, str]) -> dict[str, str]:
    """The modules of ``files`` (``{module: root-relative file}``) whose file is at the top of ``src/compact_eeg``,
    the package's ``__init__.py`` among them: the files Node's ``codeIdentity`` lists."""
    top = 'src/compact_eeg/'
    return {module: path for module, path in files.items() if path.startswith(top) and '/' not in path[len(top):]}


def test_code_identity_covers_the_radius_worker_modules_only(tmp_path):
    """check-project-structure.mjs:30 'checkout roots and independently scoped implementation identities are
    explicit': the checkout root and native interpreter, and for each calculation the code its worker imports, as
    files of this checkout. The code identity is the service's own (``NODE_DEPARTURES['radius-code-closure']`` and
    ``['code-as-closure']``): ``{module name: sha256}`` over the import closure the manifest records for the radius
    worker, sorted by name (the worker's entry with its two packages, the modules of the science core in
    ``eeglayoutlab.core`` since phase 4, slice 6, and since slice 7 those of ``adapters``, ``forward`` and
    ``workflows``, among them what only a data prior or the forward model runs, since the closure is the whole
    static one), no other file, and a listed module that is missing fails the read with ``ENOENT``; Node's
    (``node_code_identity``) hashes its script, the search configuration, the two pointers and every top-level
    ``.py`` of ``src/compact_eeg``, and nothing below: since slice 7 no module of the closure is there.
    The lists of Node's other identities are each within the closure of the worker that replaced them."""
    require('pydantic')  # jobs.radius imports the radius-search schema; the native runtime suite has no Pydantic
    from eeglayoutlab.jobs.radius import WORKER_SCRIPT, code_identity

    checkout = Path(__file__).resolve().parents[2]
    assert py_runtime.default_repository_root() == os.path.realpath(checkout)
    assert py_runtime.native_python_path(str(checkout)) == f'{checkout}/.runtime/simnibs-4.6.0/bin/python'
    worker = 'run_local_radius_compute'
    files = py_identity.closure_files(str(checkout), worker)
    resources = worker_files.resource_paths(worker)
    assert files == {**worker_files.closure_paths(worker), **resources}
    # After the modules, the resources they declare (slice 13, step 3): the FEM configuration and the scenarios
    # (the head model), the mapping (EEG recordings) and the atlas (a data prior); not the search configuration.
    assert list(files)[-4:] == list(resources) == [f'eeglayoutlab/resources/{name}' for name in (
        'configs/conductivity_scenarios.json', 'configs/ernie_fem_point_pilot.json',
        'webapp/public/data/ernie-mni-mapping.json', 'webapp/public/models/ernie/source-roi.json')]
    files = {module: path for module, path in files.items() if module not in resources}
    modules = list(files)
    # 47: slice 13 added ``adapters.resources``, where the data prior's atlas is read.
    assert modules == sorted(modules) and len(set(modules)) == len(modules) == 47
    assert all((checkout / path).is_file() for path in files.values())
    entry = [module for module in modules if module.split('.')[:2] in (['eeglayoutlab'], ['eeglayoutlab', 'workers'])]
    assert entry == ['eeglayoutlab', 'eeglayoutlab.workers', f'eeglayoutlab.workers.{worker}']
    core = [module for module in modules if module.split('.')[:2] == ['eeglayoutlab', 'core']]
    parts = {part: len([module for module in modules if module.split('.')[1:2] == [part]])
             for part in ('core', 'adapters', 'forward', 'workflows')}
    assert parts == {'core': 22, 'adapters': 8, 'forward': 10, 'workflows': 4}
    assert 'eeglayoutlab.core.types' in core  # slice 8: the search returns one of the core's types
    assert len(entry) + sum(parts.values()) == len(modules)
    # The modules that moved (slices 6 and 7) are under their new names, the old ones are gone with the package.
    # Of the core's, one is not of this closure: the LMMSE kernels, which the evaluation and its robustness protocol
    # call and a radius search does not (they came with the evaluation module until that was split).
    moved_core = {new for new in MOVED_TO_CORE.values() if new.startswith('eeglayoutlab.core.')}
    assert moved_core - set(core) == {'eeglayoutlab.core.evaluation.lmmse'}
    assert not set(MOVED_TO_CORE) & set(modules) and not (checkout / 'src/compact_eeg').exists()
    assert files[entry[-1]] == WORKER_SCRIPT == f'src/eeglayoutlab/workers/{worker}.py'
    assert files['eeglayoutlab'] == 'src/eeglayoutlab/__init__.py'  # a package is its __init__.py
    assert _top_level(files) == {}  # where Node's listing looks
    below = {module: path for module, path in files.items() if module not in entry}
    assert {'eeglayoutlab.core.metrics.scoring', 'eeglayoutlab.core.geometry', 'eeglayoutlab.core.geometry.radius_domain',
            'eeglayoutlab.core.search', 'eeglayoutlab.adapters.artifacts', 'eeglayoutlab.workflows.local_radius_compute',
            'eeglayoutlab.core.search.local_radius', 'eeglayoutlab.workflows', 'eeglayoutlab.workflows.radius_search',
            # Reached by an import inside a function, or only when a request has a data prior: in the closure all
            # the same (the plan's decision 1). The prior's channel fields read the bank and the scalp where they
            # are since the coordinate evaluation was split (slice 7): the two forward modules.
            'eeglayoutlab.workflows.data_prior', 'eeglayoutlab.core.models.data_prior',
            'eeglayoutlab.adapters.formats.eeg_recording',
            'eeglayoutlab.forward.bank', 'eeglayoutlab.forward.layout_fields'} <= set(below)
    # What other workers import and the radius worker does not. Until that split the prior reached the bank through
    # the evaluation module, which brought the evaluation, its robustness protocol, the LMMSE kernels and the
    # reception forward provider into this closure; a radius search runs none of them.
    others = {module: path for module, path in worker_files.closure_paths().items() if module not in files}
    assert {'eeglayoutlab.workflows.electrode_editor', 'eeglayoutlab.workflows.source_reception',
            'eeglayoutlab.workflows.head_search', 'eeglayoutlab.workflows.personal_head',
            'eeglayoutlab.workers.design_evaluation', 'eeglayoutlab.workflows.design_evaluation',
            'eeglayoutlab.workflows.design_robustness', 'eeglayoutlab.core.evaluation.lmmse',
            'eeglayoutlab.forward.reception_forward_provider'} <= set(others)

    # A root with this checkout's manifest, a stand-in for every module of every closure, the files of Node's
    # code identity that are no module, and two files no closure names.
    worker_files.code_tree(tmp_path)
    unlisted = ('src/compact_eeg/unlisted.py', 'src/compact_eeg/workflows/other.py', 'src/eeglayoutlab/unlisted.py')
    for path in (*NODE_RADIUS_CODE_FILES, *unlisted):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(path, encoding='utf-8')
    identity = code_identity(str(tmp_path))
    assert list(identity) == [*modules, *resources]
    assert identity == {name: digest((tmp_path / path).read_text(encoding='utf-8'))
                        for name, path in {**files, **resources}.items()}
    assert identity['eeglayoutlab.workflows.local_radius_compute'] == digest('# eeglayoutlab.workflows.local_radius_compute\n')
    # Module names, no path; then the resources, each named under the package's resources.
    assert not any('/' in name or name.endswith(('.py', '.json')) for name in modules)
    assert all(name.startswith('eeglayoutlab/resources/') for name in resources)
    assert not {'compact_eeg.unlisted', 'compact_eeg.workflows.other', 'eeglayoutlab.unlisted', *others} & set(identity)
    # One byte of a file that is not of the closure (Node's script, the configuration and the pointers, which are
    # the radius identity's inputs, another worker's module, a file no closure names) is the same code identity;
    # one byte of any module of the closure is another.
    for path in (*NODE_RADIUS_CODE_FILES, *unlisted, *others.values()):
        with open(tmp_path / path, 'a', encoding='utf-8') as handle:
            handle.write('# one more line\n')
        assert code_identity(str(tmp_path)) == identity, path
    previous = identity
    for module, path in files.items():
        with open(tmp_path / path, 'a', encoding='utf-8') as handle:
            handle.write('# one more line\n')
        current = code_identity(str(tmp_path))
        assert {name for name in current if current[name] != previous[name]} == {module}
        previous = current
    identity = previous
    # Node's: its four files, then every top-level .py of ``src/compact_eeg`` in code-unit order, imported by the
    # radius worker or not, and nothing in a package. No closure has a module there since slice 7 (the root holds
    # those of every closure), so the two hash no file in common.
    node = node_code_identity(str(tmp_path))
    assert _top_level(worker_files.closure_paths()) == {}
    assert list(node) == [*NODE_RADIUS_CODE_FILES, unlisted[0]]
    assert NODE_RADIUS_CODE_FILES[0] == NODE_WORKERS[worker] and _module_of(NODE_RADIUS_CODE_FILES[0]) == entry[-1]
    # The search configuration after it, which no identity of the service names since slice 13, step 3, then the two
    # pointers: files of ``base``.
    assert NODE_RADIUS_CODE_FILES[1] == 'configs/single_head_optimization.json'
    assert not [name for name in identity if name.endswith(NODE_RADIUS_CODE_FILES[1])]
    assert not {*files.values(), *unlisted[1:]} & set(node)
    (tmp_path / files['eeglayoutlab.core.geometry.surface']).unlink()
    with pytest.raises(OSError) as missing:
        code_identity(str(tmp_path))
    assert missing.value.errno == errno.ENOENT
    # The other calculations: the closure of each worker names files of this checkout, and holds every file of the
    # list Node kept for it (webapp/server/project-paths.mjs and the lists beside it), but the three scripts that
    # only passed an import on, the script no worker imports and the entry of another worker, which Node's lists
    # held and no worker imports: the design worker's in an edit's, v1's in v2's, and in v2's the runtime inspector
    # that the snapshot inspector replaced (the service runs the snapshot one, whose closure v2's code holds). Of
    # v1 the v2 list also held the workflow module, for the calculation that was in it: that is a module of the
    # science core now (phase 4 plan, slice 6), of both closures, and the workflow module, which reads a root for
    # a v1 request, is of v1's alone.
    gone = {'scripts/source_reception.py', 'scripts/source_reception_v2.py', 'scripts/reception_forward_provider.py',
            'scripts/inspect_ernie_cortical_forward.py'}
    v1_workflow = NODE_RECEPTION_WORKFLOW[1]
    assert v1_workflow == 'src/compact_eeg/workflows/source_reception.py' in NODE_RECEPTION_V2_WORKFLOW
    scoped = {
        ('design_evaluation',): ((*NODE_DESIGN_WORKFLOW, *NODE_DESIGN_CODE_FILES, *NODE_ROBUSTNESS,
                                  *NODE_DATA_PRIOR_FILES[:2]), ()),
        ('electrode_editor',): ((*NODE_DESIGN_WORKFLOW, *NODE_DESIGN_CODE_FILES, *NODE_EDITOR_WORKFLOW,
                                 NODE_WORKERS['electrode_editor']), (NODE_WORKERS['design_evaluation'],)),
        ('run_source_reception',): ((*NODE_RECEPTION_WORKFLOW, *NODE_V1_CODE), ()),
        ('run_source_reception_v2', 'inspect_reception_runtime_snapshot'): (
            (*NODE_RECEPTION_V2_WORKFLOW, *NODE_V2_CODE, NODE_ATLAS_CODE[0]),
            (NODE_WORKERS['run_source_reception'], NODE_WORKERS['inspect_reception_runtime'], v1_workflow)),
        (worker,): ((NODE_RADIUS_CODE_FILES[0], *NODE_DATA_PRIOR_FILES[:2]), ()),
    }
    simulation = {name: f'eeglayoutlab.core.simulation.{name}' for name in ('source_reception', 'source_reception_v2',
                                                                             'source_roi')}
    assert simulation['source_reception'] in py_identity.closure_files(str(checkout), 'run_source_reception')
    assert set(simulation.values()) <= set(py_identity.closure_files(str(checkout), 'run_source_reception_v2'))
    workflows = set()
    for workers, (listed, foreign) in scoped.items():
        closure = py_identity.closure_files(str(checkout), *workers)
        assert all((checkout / path).is_file() for path in closure.values()), workers
        assert all(closure[f'eeglayoutlab.workers.{name}'] == f'src/eeglayoutlab/workers/{name}.py' for name in workers)
        named = {_module_of(path) for path in listed if path not in gone}
        assert named - set(closure) == {_module_of(path) for path in foreign}, workers
        assert set(foreign) <= set(listed)
        # A file of ``src`` that Node's list named is gone with ``compact_eeg``: the closure has the file of the
        # module that holds its code now (phase 4, slices 6 and 7).
        in_src = [path for path in listed if path.startswith('src/') and path not in foreign]
        for path in in_src:
            assert closure[_module_of(path)] == _file_now(path), path
            assert not (checkout / path).exists(), path
        workflows |= {path for path in in_src if path.startswith('src/compact_eeg/workflows/')}
    assert gone <= {*NODE_DESIGN_CODE_FILES, *NODE_V1_CODE, *NODE_V2_CODE}
    assert {*NODE_DESIGN_WORKFLOW, *NODE_RECEPTION_WORKFLOW, *NODE_RECEPTION_V2_WORKFLOW,
            *NODE_EDITOR_WORKFLOW} <= workflows
    for path in workflows:
        assert (checkout / _file_now(path)).read_text(encoding='utf-8')
    design, editor = (py_identity.closure_files(str(checkout), name)
                      for name in ('design_evaluation', 'electrode_editor'))
    reception = py_identity.closure_files(str(checkout), 'run_source_reception')
    # Each is scoped to its own worker: the editor's workflow is code of an edit alone, reception's of reception.
    assert 'eeglayoutlab.workflows.electrode_editor' in editor and 'eeglayoutlab.workflows.electrode_editor' not in {
        **design, **reception, **files}
    assert 'eeglayoutlab.workflows.source_reception' in reception and 'eeglayoutlab.workflows.source_reception' not in {
        **design, **editor, **files}
    assert 'eeglayoutlab.workflows.design_evaluation' not in reception and len(reception) < len(design)
    # Plan 0006, slice 7: the evaluation runs plugins and holds their runner and interface, which makes its closure
    # larger than the radius worker's (52 against 47 modules); the radius search runs none and holds none of them.
    plugins = {name for name in design if name.startswith(('eeglayoutlab.adapters.extensions', 'eeglayoutlab.plugins',
                                                           'eeglayoutlab.adapters.import_reading'))}
    assert len(plugins) == 8 and not plugins & set(files) and len(design) == 52


def test_python_identities_depart_from_node_in_the_batch_3_rules(tmp_path):
    """Python's own identity rules (``NODE_DEPARTURES``: optimization batch 3's and phase 4's), against Node's as
    ``frozen_node_rules`` restores them, on one radius root that holds the code both rules read (the workers'
    closures; Node's scripts, with the bytes of the modules that replaced them, and the script no worker imports)
    and a top-level module no worker imports.

    The code is one member, ``code``, by module name over the import closure of the worker that computes: the
    radius worker's for a search, the design worker's for a coordinate evaluation, the same for every request.
    What Node held among its code that is no code is data or a resource: the two pointers are files of the base
    package that ``data`` names, the atlas of a data prior is a resource in ``code``, the search configuration, which
    nothing reads, is in no key, and a robustness protocol adds nothing. Node's code rows are its lists': files, some only for a
    request with a protocol or a prior; each is a module of the closure with the same digest, but the script no
    worker imports, and the closure holds more (the six core modules of batch 3 among it). The interpreter
    fingerprint is in ``runtime`` on every platform (Node's: none on macOS). The version is the member ``schema``
    with 1.0's value, and no member is left empty (``identities-at-1.0``; Node's: ``version`` for the radius search,
    ``digests`` for the design). Every other member is the same under both rules. The editor's parent digest and code are test_editor.py's, reception's code test_source.py's."""
    require('pydantic')
    from eeglayoutlab.jobs.fingerprint import runtime_identity
    from eeglayoutlab.adapters.source_roi import ATLAS_PATH as ATLAS_FILE
    from eeglayoutlab.jobs.integrity import BANK_POINTER
    from eeglayoutlab.jobs.radius import RadiusCache

    assert list(NODE_DEPARTURES) == ['runtime-on-macos', 'radius-code-closure', 'design-worker-code',
                                     'editor-parent-digest', 'workers-as-modules', 'code-as-closure',
                                     'data-as-packages', 'runtime-by-distribution',
                                     'records-in-the-data-directory', 'identities-at-1.0']
    root = radius_root(tmp_path / 'r')
    (Path(root) / 'src/compact_eeg/unlisted.py').write_text('unlisted', encoding='utf-8')
    radius_files = worker_files.closure_paths('run_local_radius_compute')
    design_files = worker_files.closure_paths('design_evaluation')
    # The root has the workers as modules; Node's rules read them as scripts, so it gets those too, byte for byte,
    # and the script of Node's design list that no worker imports.
    moved = {NODE_WORKERS[name]: f'src/eeglayoutlab/workers/{name}.py'
             for name in ('run_local_radius_compute', 'design_evaluation')}
    orphan = 'scripts/inspect_ernie_cortical_forward.py'
    assert orphan in NODE_DESIGN_CODE_FILES and orphan not in NODE_WORKERS.values()
    for script, module in moved.items():
        assert not (Path(root) / script).exists() and module in (*radius_files.values(), *design_files.values())
        (Path(root) / script).parent.mkdir(exist_ok=True)
        (Path(root) / script).write_bytes((Path(root) / module).read_bytes())
    (Path(root) / orphan).write_text('no worker imports this', encoding='utf-8')
    # And the modules that moved (phase 4, slices 6 and 7), at the paths Node's lists name them by: those a worker
    # imports, which the root holds. Two are in no closure: ``protocol``, which only ``compact_eeg``'s own
    # ``__init__.py`` imported, and ``radius_capacity``, a maintainer tool's.
    copies = node_copies(root)
    every = worker_files.closure_paths()
    assert set(MOVED_TO_CORE.values()) - set(every) == {'eeglayoutlab.adapters.protocol',
                                                         'eeglayoutlab.workflows.radius_capacity'}
    assert {_module_of(path) for path in copies} == {*(set(MOVED_TO_CORE.values()) & set(every)),
                                                    *filter(None, MOVED_PACKAGES.values())}
    assert all(copies[path] == _file_now(path) for path in copies)
    old_top = {path for path in copies if path.count('/') == 2}  # at the top of src/compact_eeg: in Node's listing
    k8 = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 8}
    found = {}
    for name, rules in (('python', contextlib.nullcontext), ('node', frozen_node_rules)):
        with rules():
            cache = RadiusCache(root, 'python3')
            config = py_runtime.runtime_config(root, 'python3', env={})
            inputs = InputIntegrity(config.repository_root)
            found[name] = {
                'radius': cache.identity_for(k8), 'prior': cache.identity_for({**k8, 'data_prior': PRIOR}),
                'native': config.native_python,
                **{kind: py_identity.design_context(config.repository_root, config.native_python, inputs,
                                                    {**DESIGN_REQUEST, **options})
                   for kind, options in (('design', {}), ('design-robust', {'robustness': 'standard/1'}),
                                         ('design-prior', {'data_prior': PRIOR}))}}
    python, node = found['python'], found['node']

    # --- The radius identity. Python's: the closure and the resources its modules declare as ``code``, the
    # packages as ``data``, and no ``inputs`` (the search configuration, which nothing reads, left: slice 13, step 3).
    identity, node_identity = python['radius'][0], node['radius'][0]
    assert list(identity) == ['schema', 'code', 'data', 'threads', 'runtime']
    assert list(identity['data']) == ['base']  # the two pointers of Node's list are files of it
    assert [member for member in node_identity if member != 'runtime'] == ['version', 'code', 'threads']
    radius_resources = worker_files.resource_paths('run_local_radius_compute')
    assert list(identity['code']) == [*radius_files, *radius_resources] and list(radius_files) == sorted(radius_files)
    assert identity['code'] == {name: digest((Path(root) / path).read_text(encoding='utf-8'))
                                for name, path in {**radius_files, **radius_resources}.items()}
    with frozen_node_rules():  # Node's own list of code files, the worker a script
        node_code = node_code_identity(root)
    # Node's: its script, the three files, then every top-level .py, decoys included.
    assert node_identity['code'] == node_code and list(node_identity['code']) == list(node_code)
    assert list(node_code)[:4] == list(NODE_RADIUS_CODE_FILES)
    assert NODE_RADIUS_CODE_FILES[1] == 'configs/single_head_optimization.json' and 'inputs' not in node_identity
    assert not [name for name in identity['code'] if name.endswith(NODE_RADIUS_CODE_FILES[1])]
    # The worker itself: the module of the closure or the script, with one digest.
    entry = 'eeglayoutlab.workers.run_local_radius_compute'
    assert radius_files[entry] == moved[NODE_RADIUS_CODE_FILES[0]] == \
        'src/eeglayoutlab/workers/run_local_radius_compute.py'
    assert identity['code'][entry] == node_code['scripts/run_local_radius_compute.py'] == digest('radius worker')
    assert radius_files[entry] not in node_code and NODE_RADIUS_CODE_FILES[0] not in identity['code']
    # Node hashes the top-level files of ``src/compact_eeg`` only, whoever imports them; no module of the closure
    # has its file there since slice 7, so the closure's files are Python's alone, and the files no worker imports
    # are Node's alone.
    assert _top_level(radius_files) == {}
    below = {module: path for module, path in radius_files.items() if module != entry}
    assert len(below) == 46 and not set(below.values()) & set(node_code)
    # A module that moved: Node's listing has it at its old place at the top of the package, the closure under its
    # new name, with one digest (the thirteen of slice 6 and six of slice 7 at the top, all the radius worker's).
    assert len(old_top) == 19 and old_top < set(node_code)
    shared = [path for path in old_top if _module_of(path) in identity['code']]
    assert len(shared) == 19 and all(node_code[path] == identity['code'][_module_of(path)] for path in shared)
    decoys = {'src/compact_eeg/unlisted.py', *(f'src/compact_eeg/{name}' for name in RADIUS_CODE_NAMES
                                               if name.endswith('.py'))}
    assert _top_level(every) == {}  # the root holds the modules of every closure, none at Node's place
    assert decoys < set(node_code) and set(node_code) == {*NODE_RADIUS_CODE_FILES, *decoys, *old_top}
    assert not {_module_of(path) for path in decoys if '/.' not in path} & set(identity['code'])
    # A data prior: the same identity (its modules and the atlas they declare are code of every search); Node adds
    # its two modules and the atlas to the code, for such a request only, the atlas with the digest Python's code
    # names it by.
    prior, node_prior = python['prior'][0], node['prior'][0]
    assert prior == identity
    assert list(node_prior['code']) == [*node_code, *NODE_DATA_PRIOR_FILES]
    assert NODE_DATA_PRIOR_FILES[2] == ATLAS_FILE
    assert identity['code'][f'eeglayoutlab/resources/{ATLAS_FILE}'] == node_prior['code'][ATLAS_FILE]
    for path in NODE_DATA_PRIOR_FILES[:2]:
        assert path not in node_code and node_prior['code'][path] == identity['code'][_module_of(path)]

    # --- The design identity. Python's has no rows: Node's are its code rows, the files of a data package, which
    # ``data`` names, and the configuration, a resource in ``code`` with Node's digest (slice 13, step 3); with none
    # left, ``digests`` left the identity (slice 14).
    design, node_design = python['design'].identity, node['design'].identity
    assert list(design) == ['schema', 'code', 'data', 'threads', 'runtime']  # no ``python``: slice 10
    assert [member for member in node_design if member != 'runtime'] == ['schema', 'digests', 'python', 'threads']
    node_rows = list(node_design['digests'])
    code_rows = [*NODE_DESIGN_WORKFLOW, *NODE_DESIGN_CODE_FILES]
    config = 'configs/ernie_fem_point_pilot.json'
    assert list(design['data']) == ['base']
    assert design['code'][f'eeglayoutlab/resources/{config}'] == node_design['digests'][config]
    # Node's rows that are neither code nor the configuration are the twelve files of the base package, each
    # under its path (the root is built under the service's rules and read under both, so it has them in ``data/external``).
    data_rows = [row for row in node_rows if row not in code_rows and row != config]
    assert len(data_rows) == 12 and data_rows[0] == BANK_POINTER and 'data/external/admission.npz' in data_rows
    # Where Node's code sat: its workflow list before the bank pointer, the rest after the surface-admission rows.
    assert node_rows[:len(NODE_DESIGN_WORKFLOW) + 1] == [*NODE_DESIGN_WORKFLOW, BANK_POINTER]
    admission = node_rows.index('data/external/admission.npz')
    assert node_rows[admission + 1:][:len(NODE_DESIGN_CODE_FILES)] == list(NODE_DESIGN_CODE_FILES)
    assert node_rows[admission + 1 + len(NODE_DESIGN_CODE_FILES)] == 'configs/ernie_fem_point_pilot.json'
    # The code: the design worker's closure. Each code row of Node's is a module of it with the same digest (the
    # worker as a module), but the script no worker imports, which is in no identity of the service.
    design_resources = worker_files.resource_paths('design_evaluation')
    assert list(design['code']) == [*design_files, *design_resources] and list(design_files) == sorted(design_files)
    assert _module_of('scripts/design_evaluation.py') == 'eeglayoutlab.workers.design_evaluation'
    assert design_files['eeglayoutlab.workers.design_evaluation'] == moved['scripts/design_evaluation.py']
    for row in code_rows:
        if row != orphan:
            assert design['code'][_module_of(row)] == node_design['digests'][row], row
    assert node_design['digests'][orphan] == digest('no worker imports this')
    assert digest('no worker imports this') not in {*design['code'].values(), *identity['code'].values()}
    # The closure holds more than Node's list: the core modules of batch 3 and everything else the worker imports,
    # the modules of a protocol and of a prior among it. Of batch 3's six, ``compact_eeg`` and ``protocol`` left it
    # in slice 7 (the package whose ``__init__.py`` imported ``protocol`` is gone), and ``eeglayoutlab`` is in it.
    beyond = set(design_files) - {_module_of(row) for row in code_rows if row != orphan}
    added = ['eeglayoutlab', 'eeglayoutlab.adapters.artifacts', 'eeglayoutlab.forward.forward_pilot',
             'eeglayoutlab.core.evaluation', 'eeglayoutlab.core.evaluation.lmmse']
    assert set(added) < beyond and not {design_files[module] for module in beyond} & set(node_rows)
    optional = {_module_of(path) for path in (*NODE_ROBUSTNESS, *NODE_DATA_PRIOR_FILES[:2])}
    assert optional == {'eeglayoutlab.workflows.design_robustness', 'eeglayoutlab.workflows.data_prior',
                        'eeglayoutlab.adapters.formats.eeg_recording'} < beyond
    # A robustness protocol and a data prior: Node appends their files to the rows; Python's code is the same for
    # every request and neither adds a row: the prior's atlas, the one file of Node's that is no code, is a resource
    # of Python's code.
    for kind, node_added in (('design-robust', NODE_ROBUSTNESS), ('design-prior', NODE_DATA_PRIOR_FILES)):
        assert list(node[kind].identity['digests']) == [*node_rows, *node_added], kind
        assert python[kind].identity == design, kind
        for path in node_added:
            mine = design['code'][f'eeglayoutlab/resources/{path}' if path == ATLAS_FILE else _module_of(path)]
            assert node[kind].identity['digests'][path] == mine, (kind, path)
    # --- The runtime member: on every platform under Python's rules, none on macOS under Node's.
    for kind, python_value in (('radius', runtime_identity('python3', root)), ('prior', runtime_identity('python3', root))):
        assert python[kind][0]['runtime'] == python_value
        assert node[kind][0].get('runtime') == node_runtime_identity('python3')
    assert python['design'].identity.get('runtime') == (runtime_identity(python['native'], root, True) or None)
    assert node['design'].identity.get('runtime') == (node_runtime_identity(node['native']) or None)
    assert 'runtime' in python['design'].identity
    if sys.platform == 'darwin':
        assert all('runtime' not in value for value in (node['radius'][0], node['prior'][0], node['design'].identity))
    # Every key departs; each re-derives from its identity.
    for kind in ('radius', 'prior'):
        assert python[kind][1] != node[kind][1] and python[kind][1] == request_key(
            {**k8, **({'data_prior': PRIOR} if kind == 'prior' else {})}, python[kind][0])
        assert (python[kind][0]['schema'], node[kind][0]['version']) == ('local-radius-queue/2', 'local-radius-queue/1')
        assert python[kind][0]['threads'] == node[kind][0]['threads']
    for kind in ('design', 'design-robust', 'design-prior'):
        assert python[kind].key != node[kind].key, kind
    assert python['design'].key == request_key(DESIGN_REQUEST, design)
    rest = {key: value for key, value in design.items() if key not in ('schema', 'code', 'data', 'runtime')}
    assert rest == {key: value for key, value in node_design.items()
                    if key not in ('schema', 'digests', 'python', 'runtime')}
    assert list(rest) == ['threads'] and node_design['python'] == 'python3'
    assert (design['schema'], node_design['schema']) == ('design-evaluation-cache/2', 'design-evaluation-cache/1')


def test_the_node_comparison_lists_name_existing_tests():
    """tests/conftest.py runs the tests of ``NODE_COMPARISONS`` under Node's identity rules, except ``PYTHON_RULES``;
    a renamed test would silently leave the list, so each name must be a test of its file."""
    import ast
    import conftest

    tests = Path(__file__).resolve().parents[1]
    for table in (conftest.NODE_COMPARISONS, conftest.PYTHON_RULES):
        for file, names in table.items():
            tree = ast.parse((tests / file).read_text(encoding='utf-8'))
            defined = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
            assert set(names or ()) <= defined, (file, sorted(set(names or ()) - defined))
    assert set(conftest.PYTHON_RULES) <= {file for file, names in conftest.NODE_COMPARISONS.items() if names is None}

# --- The real installation (EEG_KEY_PARITY_ROOT) ----------------------------------------------------------------

REAL_ROOT = os.environ.get('EEG_KEY_PARITY_ROOT')
real_root = pytest.mark.skipif(not REAL_ROOT, reason='set EEG_KEY_PARITY_ROOT to a checkout with results/v2 and .runtime')
REAL_CONFIGS = ('default', 'explicit', 'env', 'env-empty')
REAL_CASES = [Case(f'real/{config}/{request}', 'real', config, request) for config in REAL_CONFIGS for request in REQUESTS]
REAL_CASES += [Case(f'real/default/{request}', 'real', 'default', request) for request in canonical_requests()]
if not REAL_ROOT:
    REAL_CASES = REAL_CASES[:1]  # one skipped placeholder instead of one per case
RECORD_KINDS = ('local_app_jobs', 'design_evaluation_jobs', 'electrode_editor_jobs', 'source_reception_jobs',
                'source_reception_v2_jobs')
KEY = re.compile('[a-f0-9]{64}')


def _record_trees() -> list:
    """The installation's record trees as ``(directory, keyed)``: those of 0.x under the root
    (``R/results/v2/<kind>_jobs``, read only since 1.0) and, with ``EEG_KEY_PARITY_DATA_DIR``, those of 1.0 in that
    data directory (``<data dir>/results/<kind>``, as ``jobs.records.RecordLayout.base`` places them; the variable
    names it because tests/conftest.py gives every test an empty ``EEGLAYOUTLAB_DATA_DIR``), with ``keyed`` true for
    the design and editor kinds, whose caches re-derive the directory key."""
    from eeglayoutlab.jobs.records import RECORD_DIRECTORIES

    keyed = {'design_evaluation_jobs', 'electrode_editor_jobs', RECORD_DIRECTORIES['design'],
             RECORD_DIRECTORIES['editor']}
    legacy = [Path(REAL_ROOT) / 'results/v2' / kind for kind in RECORD_KINDS]
    data_dir = os.environ.get('EEG_KEY_PARITY_DATA_DIR')
    current = [Path(data_dir) / 'results' / name for name in RECORD_DIRECTORIES.values()] if data_dir else []
    return [(directory, directory.name in keyed) for directory in legacy + current]


@pytest.mark.data_bundle
@real_root
def test_real_root_stored_records_rederive_their_keys():
    """Every stored cache round-trips byte for byte and re-derives ``result_sha256``; design and editor caches and
    every batch ``request.json`` with an identity re-derive the directory key. The records are those of 0.x under the
    root and those of 1.0 in the data directory ``EEG_KEY_PARITY_DATA_DIR`` names (``_record_trees``): the data tier
    computes the latter through the service on a fresh root, which holds none of the former."""
    checked = {'caches': 0, 'keys': 0}
    for directory, keyed in _record_trees():
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir()):
            if not KEY.fullmatch(entry.name) or not entry.is_dir():
                continue
            cache_path = entry / 'cache.json'
            if cache_path.is_file():
                raw = cache_path.read_bytes()
                cache = jsjson.parse(raw.decode('utf-8', errors='replace'))
                assert jsjson.stringify(cache).encode('utf-8') == raw, cache_path
                assert jsjson.sha256_hex(cache['result']) == cache['result_sha256'], cache_path
                assert cache['key'] == entry.name
                checked['caches'] += 1
                if keyed:
                    assert request_key(cache['result']['request'], cache['identity']) == entry.name, cache_path
                    checked['keys'] += 1
            for batch in sorted(entry.iterdir()):
                request_path = batch / 'request.json'
                if batch.is_dir() and request_path.is_file():
                    stored = jsjson.parse(request_path.read_bytes().decode('utf-8', errors='replace'))
                    if 'identity' in stored:
                        assert request_key(stored['request'], stored['identity']) == entry.name, request_path
                        checked['keys'] += 1
    assert checked['caches'] > 0 and checked['keys'] > 0


# --- The design submission envelope (slice 5) ---------------------------------------------------------------------
#
# These three ran against the Node host too, which gave the same outcomes. The comparison left with the host; what
# each says about the Python service stays.

def _grid(z: Any) -> list:
    return [[(i % 8) * 6, (i // 8) * 6, z(i)] for i in range(64)]


SHARED_DESIGN = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
                 'name': 'Shared layout', 'xyz_mm': _grid(lambda i: 1e-14), 'region_indices': [i % 2 for i in range(64)]}
# check-coordinate-review.mjs:24-27: a name with a comma and quotes, the others CJK.
REVIEW_DESIGN = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
                 'name': 'Original scientific design name',
                 'xyz_mm': [[(i % 8) * 6 + 1.42e-14, (i // 8) * 6, -112.31415926535898] for i in range(64)],
                 'region_indices': [i % 2 for i in range(64)],
                 'electrode_names': [' Fp1, "left" ' if i == 0 else f'电极{i + 1}' for i in range(64)]}
ENVELOPE_OWNERS = ('a' * 64, LOCAL_OWNER)


def _names(prefix: str) -> list[str]:
    return [f'{prefix}{i + 1}' for i in range(64)]


def _envelope_raws() -> dict[str, tuple[str, Any]]:
    """Raw bodies by case id, each with its root: the scientific variants bare and named, the coordinate-review
    design bare, named and with every source declaration, and envelopes the adapter refuses."""
    a, b = {**SHARED_DESIGN, 'electrode_names': _names('A')}, {**SHARED_DESIGN, 'electrode_names': _names('B')}
    raws: dict[str, tuple[str, Any]] = {}
    variants = {'evaluate': ('base', {}), 'perturb': ('base', {'action': 'perturb'}),
                'robustness': ('base', {'robustness': 'standard/1'}), 'noise': ('base', {'noise_model': SPATIAL}),
                'prior': ('base', {'data_prior': PRIOR}), 'scenario': ('full', {'conductivity_scenario': 'skull_x2'}),
                'head': ('full', {'head_id': 'ixi002'})}
    for name, (root, options) in variants.items():
        options = dict(options)
        action = options.pop('action', 'evaluate')
        raws[f'{name}/bare'] = (root, browser_submission(SHARED_DESIGN, action, **options))
        raws[f'{name}/names-a'] = (root, browser_submission(a, action, **options))
        raws[f'{name}/names-b'] = (root, browser_submission(b, action, **options))
    raws['review/bare'] = ('base', browser_submission({k: v for k, v in REVIEW_DESIGN.items() if k != 'electrode_names'}))
    raws['review/named'] = ('base', browser_submission(REVIEW_DESIGN))
    for name, source in coordinate_sources().items():
        raws[f'review/sourced-{name}'] = ('base', browser_submission({**REVIEW_DESIGN, 'source_metadata': source}))
        unnamed = {k: v for k, v in REVIEW_DESIGN.items() if k != 'electrode_names'}
        raws[f'review/source-only-{name}'] = ('base', browser_submission({**unnamed, 'source_metadata': source}))
    v1 = coordinate_sources().get('v1', {})
    for name, source in {'path': {**v1, 'electrodes_file': '/private/input.tsv'},
                         'long-description': {**v1, 'coordinate_system_description': 'x' * 2049},
                         'head-frame': {**v1, 'coordinate_system': 'head'}, 'null': None}.items():
        envelope = browser_submission(REVIEW_DESIGN)
        raws[f'refused/source-{name}'] = ('base', {**envelope, 'source_metadata': source})
    named = browser_submission(a)
    raws['refused/names-63'] = ('base', {**named, 'electrode_names': _names('A')[1:]})
    raws['refused/extra-key'] = ('base', {**named, 'extra': 1})
    raws['refused/request-null'] = ('base', {**named, 'request': None})
    raws['refused/request-invalid'] = ('base', {**named, 'request': {**named['request'], 'seed': -1}})
    raws['refused/scenario-on-base'] = ('base', browser_submission(a, conductivity_scenario='skull_x2'))
    raws['refused/bare-invalid'] = ('base', {**named['request'], 'radius_mm': 4})
    return raws


ENVELOPE_RAWS = _envelope_raws()


@pytest.fixture(scope='session')
def envelope_python(tmp_path_factory):
    """The Python adapter's outcome of every envelope case, with one service per root."""
    require('pydantic')
    base = tmp_path_factory.mktemp('envelope-parity')
    roots = {name: design_root(base / 'roots' / name, **ROOTS[name]) for name in ('base', 'full')}
    adapters = EnvelopeCases()
    return {case_id: adapters.run({'id': case_id, 'root': roots[root], 'raw': raw})
            for case_id, (root, raw) in ENVELOPE_RAWS.items()}


def _prepared(outcome: dict) -> dict:
    """The adapter's prepared value from an outcome (without ``ctx``, which annotations do not read)."""
    prepared = {'request': jsjson.parse(outcome['request']), 'key': outcome['key']}
    for name in ('electrode_names', 'source_metadata'):
        if outcome[name] is not None:
            prepared[name] = jsjson.parse(outcome[name])
    return prepared


@needs_node
def test_envelope_names_never_enter_the_request_worker_input_or_key(envelope_python):
    """check-electrode-annotations.mjs:73 of the host's tests, 'production adapter normalization excludes A/B names
    from request, worker input and scientific key', on synthetic roots: a bare request and two envelopes with other
    names give one request text, one worker input and one key."""
    groups = {case_id.split('/')[0] for case_id in ENVELOPE_RAWS if case_id.endswith('/names-a')}
    assert groups == {'evaluate', 'perturb', 'robustness', 'noise', 'prior', 'scenario', 'head'}
    keys = set()
    for group in groups:
        bare, *named = (envelope_python[f'{group}/{name}'] for name in ('bare', 'names-a', 'names-b'))
        assert bare['ok'] and all(item['ok'] for item in named), group
        for item in named:
            assert (item['request'], item['key'], item['worker_input']) == (bare['request'], bare['key'],
                                                                            bare['request']), group
            assert item['keys'] == ['request', 'key', 'ctx', 'electrode_names'], group
            assert 'electrode_names' not in item['request'] and 'A1' not in item['request'], group
        assert bare['keys'] == ['request', 'key', 'ctx'] and bare['electrode_names'] is None, group
        assert named[0]['electrode_names'] == jsjson.stringify(_names('A')), group
        assert named[1]['electrode_names'] == jsjson.stringify(_names('B')), group
        keys.add(bare['key'])
    assert len(keys) == len(groups)  # the scientific options do reach the key


@needs_node
def test_source_metadata_cannot_change_normalization_context_or_annotation_ids(envelope_python, tmp_path):
    """check-coordinate-review.mjs:122 of the host's tests, 'source metadata remains bounded and cannot change
    scientific normalization, context identity or legacy annotation IDs': every source declaration leaves the request
    and key of the bare request; the annotation of the named submission keeps its id (no source_metadata), the
    sourced one gets another and reads back with its declaration; invalid declarations are refused."""
    from eeglayoutlab.jobs.annotations import (
        SOURCE, WORKSPACE_ANNOTATIONS, ElectrodeAnnotations, validate_electrode_annotation,
    )

    python = envelope_python
    sources = coordinate_sources()
    assert set(sources) == {'v1', 'v2Mni', 'v2Labels', 'v3Native', 'v3Mni', 'v3BidsHead', 'v3Labels', 'v3Elc', 'v3Sfp',
                            'v3SfpNative'}
    bare, named = python['review/bare'], python['review/named']
    for name, source in sources.items():
        for case_id in (f'review/sourced-{name}', f'review/source-only-{name}'):
            sourced = python[case_id]
            assert (sourced['request'], sourced['key']) == (bare['request'], bare['key']), case_id
            assert 'source_metadata' not in sourced['request'] and 'coordinate_system_description' not in sourced['request']
            assert sourced['source_metadata'] == jsjson.stringify(source)
        assert python[f'review/source-only-{name}']['electrode_names'] == jsjson.stringify([f'E{i + 1}' for i in range(64)])
    for name in ('path', 'long-description', 'head-frame', 'null'):
        assert python[f'refused/source-{name}'] == {'ok': False, 'message': SOURCE, 'status': None, 'safe': False}

    workspace = tmp_path / 'W'
    workspace.mkdir()
    for owner in ENVELOPE_OWNERS:
        annotations = ElectrodeAnnotations([(str(workspace), WORKSPACE_ANNOTATIONS)], owner=owner, writable=True)
        old = annotations.create(_prepared(named))
        for name, source in sources.items():
            current = annotations.create(_prepared(python[f'review/sourced-{name}']))
            assert 'source_metadata' not in old and current['source_metadata'] == source and current['id'] != old['id']
            assert validate_electrode_annotation(current, bare['key']) is current
            reread = ElectrodeAnnotations([(str(workspace), WORKSPACE_ANNOTATIONS)]).read(current['id'], bare['key'])
            assert reread == current
        assert annotations.create(_prepared(named))['id'] == old['id']
        assert validate_electrode_annotation(old, bare['key']) is old


# --- The electrode editor's context (slice 6) ----------------------------------------------------------------------

EDITOR_MESSAGES = {
    'record': 'Choose a completed layout with saved region boundaries',
    'noise': 'The electrode editor scores with independent noise; choose a layout searched under independent noise',
    'digest': 'Parent changed; reload the layout before editing',
    'geometry': 'Parent region geometry or surface-admission identity differs',
}


@pytest.fixture(scope='session')
def editor_synthetic(tmp_path_factory):
    """The editor roots, the cases, and the service's context of each (the host's, until it left)."""
    require('pydantic')  # the library and the design context
    from .editor_support import build_editor_roots

    base = tmp_path_factory.mktemp('editor-parity')
    roots = build_editor_roots(base / 'roots')
    cases = editor_context_cases(roots)
    return roots, {case['id']: case for case in cases}, \
        {'by_id': {case['id']: EditorCases(base).run(case) for case in cases}}, base


@needs_node
def test_editor_variants_reach_their_branches(editor_synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    from eeglayoutlab.jobs.integrity import InputIntegrity

    from .editor_support import EDITOR_CODE

    roots, cases, node, _ = editor_synthetic
    result = node['by_id']
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731
    message = lambda case_id: result[case_id].get('message')  # noqa: E731
    code = lambda case_id: result[case_id].get('code')  # noqa: E731

    # Every kind of parent on the base root, in Node's order of checks.
    for config in EDITOR_ROOT_CONFIGS['editor-base']:
        for parent in EDITOR_ACCEPTED:
            assert ok(f'editor-base/{config}/prepare-{parent}') and ok(f'editor-base/{config}/evaluate-{parent}')
        for parent in ('historical', 'offline', 'design', 'strict-no-layout', 'cache-unpatched', 'cache-zero-patches',
                       'cache-no-layout', 'missing'):
            for kind in ('prepare', 'evaluate'):
                assert message(f'editor-base/{config}/{kind}-{parent}') == EDITOR_MESSAGES['record'], parent
        assert message(f'editor-base/{config}/evaluate-cache-spatial') == EDITOR_MESSAGES['noise']
        for parent in ('cache-geometry', 'cache-admission'):
            assert message(f'editor-base/{config}/evaluate-{parent}') == EDITOR_MESSAGES['geometry']
        assert message(f'editor-base/{config}/stale-cache') == EDITOR_MESSAGES['digest']
    assert set(EDITOR_PARENTS) == {*EDITOR_ACCEPTED, 'historical', 'offline', 'design', 'strict-no-layout',
                                   'cache-unpatched', 'cache-zero-patches', 'cache-no-layout', 'missing',
                                   'cache-spatial', 'cache-geometry', 'cache-admission'}

    # B17: the design identity, ``schema`` overwritten in place, three members appended; the context's members.
    prepared = ok('editor-base/default/prepare-cache')
    evaluated = ok('editor-base/default/evaluate-cache')
    assert prepared['keys'] == ['identity', 'admission', 'key', 'parent', 'parent_digest']
    identity = jsjson.parse(prepared['identity'])
    base = roots['editor-base']
    request = cases['editor-base/default/prepare-cache']['request']
    design = py_identity.design_context(base['root'], prepared['config']['nativePython'],
                                        InputIntegrity(base['root']), request)
    assert list(identity) == [*design.identity, 'parent_digest', 'editor_sha256', 'editor_implementation_sha256']
    assert identity == {**design.identity, 'schema': 'electrode-editor-cache/1',
                        'parent_digest': digest(prepared['parent']), 'editor_sha256': digest('editor worker'),
                        'editor_implementation_sha256': {EDITOR_CODE: digest('editor code')}}
    assert prepared['key'] == request_key(request, identity)
    assert prepared['parent_digest'] == evaluated['parent_digest'] == digest(prepared['parent'])
    assert evaluated['identity'] == prepared['identity'] and evaluated['key'] != prepared['key']
    assert prepared['worker_input'] == f'{{"request":{jsjson.stringify(request)},"parent":{prepared["parent"]}}}'
    # The strict-area parent's geometry is its report's, a radius cache's its provenance's.
    assert 'geometry_sha256' not in jsjson.parse(ok('editor-base/default/prepare-strict')['parent'])['provenance']
    assert jsjson.parse(prepared['parent'])['provenance']['geometry_sha256'] == digest('candidates')

    # The interpreter enters the design identity; the library's compatibility enters the parent's digest.
    keys = {config: ok(f'editor-base/{config}/prepare-strict')['key'] for config in EDITOR_ROOT_CONFIGS['editor-base']}
    assert len(set(keys.values())) == 3 and keys['default'] == keys['env-empty']
    assert ok('editor-simnibs/default/prepare-cache')['config']['nativePython'].endswith(f'/{NATIVE}/bin/python')
    # A linked root keeps its spelling: the report's real path is not under it, so the library refuses the
    # strict-area dataset (Node's 报告路径或身份无效) and the editor its layouts; the radius caches stay parents.
    link = roots['editor-symlinked']['root']
    linked = ok('editor-symlinked/default/prepare-cache')['config']['repositoryRoot']
    assert linked == link != roots['editor-symlinked']['tree']
    assert message('editor-symlinked/default/prepare-strict') == EDITOR_MESSAGES['record']
    assert ok('editor-table/default/prepare-cache')['identity'] != prepared['identity']

    # Variants: the report's geometry, the admission, the editor's code, the design inputs, no library.
    assert message('editor-no-geometry/default/prepare-strict') == EDITOR_MESSAGES['geometry']
    assert ok('editor-no-geometry/default/prepare-cache')
    for parent in ('strict', 'cache', 'cache-other-code'):
        assert message(f'editor-other-admission/default/prepare-{parent}') == EDITOR_MESSAGES['geometry']
    for name, error in (('no-script', 'ENOENT'), ('no-code', 'ENOENT'), ('code-dir', 'EISDIR')):
        assert code(f'editor-{name}/default/prepare-cache') == error, name
        assert message(f'editor-{name}/default/prepare-missing') == EDITOR_MESSAGES['record'], name
    broken = result['editor-broken-bank/default/prepare-cache']
    assert not broken['ok'] and broken.get('message') not in EDITOR_MESSAGES.values()
    assert message('editor-broken-bank/default/prepare-missing') == EDITOR_MESSAGES['record']
    assert message('editor-broken-bank/default/evaluate-cache-spatial') == EDITOR_MESSAGES['noise']
    for parent in EDITOR_SOME:
        assert message(f'editor-no-library/default/prepare-{parent}') == EDITOR_MESSAGES['record'], parent

    # Values the routes never pass: read as V8 reads them.
    assert message('editor-base/default/odd-null') == "Cannot read properties of null (reading 'parent_id')"
    assert message('editor-base/default/odd-empty') == EDITOR_MESSAGES['record']
    assert message('editor-base/default/odd-no-digest') == EDITOR_MESSAGES['digest']
    assert ok('editor-base/default/odd-no-action')['identity'] == prepared['identity']
    odd = ok('editor-base/default/odd-index-keys')
    assert odd['worker_input'].startswith('{"request":{"1":["a",{"1":"a","2":"b"}],"2":"b","parent_id":')
    assert len({ok(f'editor-base/default/{name}')['key'] for name in ('odd-no-action', 'odd-index-keys',
                                                                       'prepare-cache')}) == 3


# --- Signal reception's contexts (slice 7) ---------------------------------------------------------------------------


@pytest.fixture(scope='session')
def reception_synthetic(tmp_path_factory):
    """The reception roots, the cases, and the service's context of each, with one service per root and
    configuration (and so one runtime memo), in the order of the cases (the host's, until it left)."""
    require('pydantic')  # the library, the design context and the request schema
    from .reception_support import ReceptionCases

    base = tmp_path_factory.mktemp('reception-parity')
    roots = build_reception_roots(base / 'roots')
    cases = reception_context_cases(roots)
    python = ReceptionCases(reuse=True)
    try:
        ours = {case['id']: python.run(case) for case in cases}
    finally:
        python.close()
    return roots, {case['id']: case for case in cases}, {'by_id': ours}, ours


@needs_node
def test_reception_variants_reach_their_branches(reception_synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    from eeglayoutlab.jobs.integrity import BANK_POINTER, InputIntegrity
    from eeglayoutlab.jobs.reception import (BANK_MISMATCH, CANDIDATE_MISMATCH, LEGACY_MULTI, NOISE, V1_CACHE_SCHEMA,
                                             V1_LAYOUT, V2_CACHE_SCHEMA, V2_LAYOUT)
    from eeglayoutlab.jobs.runtime_digest import INVALID_DIGEST

    from .reception_support import RUNTIME_TEXT, RECEPTION_VARIANTS, reception_file_texts

    roots, cases, node, _ = reception_synthetic
    result = node['by_id']
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731
    message = lambda case_id: result[case_id].get('message')  # noqa: E731
    code = lambda case_id: result[case_id].get('code')  # noqa: E731
    v2 = RECEPTION_REQUESTS[1:]
    assert {options.get('reception') for options in RECEPTION_ROOTS.values()} == set(RECEPTION_VARIANTS)

    # Which parents each version takes on the base root, in Node's order of checks: a completed library layout of
    # a radius cache or the strict area for v1, also a saved coordinate evaluation for v2; independent noise only;
    # v2's region-labelled multi-source protocol, or the atlas one, for a library layout.
    accepted = ('strict', 'strict-2', 'strict-null-localization', 'cache', 'cache-unpatched', 'cache-geometry',
                'cache-admission', 'cache-other-code')
    unusable = ('historical', 'offline', 'strict-no-layout', 'cache-zero-patches', 'cache-no-layout', 'missing')
    for config in RECEPTION_ROOT_CONFIGS['reception-base']:
        for parent in accepted:
            assert ok(f'reception-base/{config}/v1-{parent}'), parent
            assert message(f'reception-base/{config}/multi-legacy-{parent}') == LEGACY_MULTI, parent
        for parent in (*unusable, 'design'):
            assert message(f'reception-base/{config}/v1-{parent}') == V1_LAYOUT, parent
        for parent in unusable:
            for request in v2:
                assert message(f'reception-base/{config}/{request}-{parent}') == V2_LAYOUT, (parent, request)
        for parent in ('cache-prior', 'cache-spatial'):
            for request in RECEPTION_REQUESTS:
                assert message(f'reception-base/{config}/{request}-{parent}') == NOISE, (parent, request)
    for parent in (*accepted, 'design'):
        for request in v2:
            if request != 'multi-legacy' or parent == 'design':
                assert ok(f'reception-base/default/{request}-{parent}'), (parent, request)
                # v2 runs under the native interpreter: the explicit one is not there.
                assert code(f'reception-base/explicit/{request}-{parent}') == 'ENOENT', (parent, request)
    assert set(EDITOR_PARENTS) == {*accepted, *unusable, 'design', 'cache-prior', 'cache-spatial'}

    # v1's identity: the record's id and layout, the reception inputs' digests, two threads; no interpreter.
    base = roots['reception-base']['root']
    first = ok('reception-base/default/v1-strict')
    assert first['keys'] == ['record', 'identity', 'key']
    identity, record = jsjson.parse(first['identity']), jsjson.parse(first['record'])
    assert list(identity) == ['version', 'record_id', 'layout', 'digests', 'threads']
    assert (identity['version'], identity['record_id'], identity['layout'], identity['threads']) == \
        (V1_CACHE_SCHEMA, record['id'], record['layout'], 2)
    assert list(identity['digests']) == list(dict.fromkeys([*NODE_RECEPTION_WORKFLOW, BANK_POINTER, BANK,
                                                            'data/candidates.npz', 'data/report.json', *NODE_V1_CODE]))
    assert identity['digests']['scripts/source_reception.py'] == digest('reception script')
    assert first['key'] == request_key(cases['reception-base/default/v1-strict']['request'], identity)
    assert ok('reception-base/explicit/v1-strict')['key'] == first['key']

    # v2's: the design identity of {} under the native interpreter, the v2 code, the frozen layout and its
    # provenance, the layout's scope, the runtime inspector's digest, one thread.
    single = ok('reception-base/default/single-strict')
    identity, record = jsjson.parse(single['identity']), jsjson.parse(single['record'])
    assert list(identity) == ['version', 'forward', 'code', 'layout', 'record_provenance', 'layout_scope',
                              'numerical_runtime_sha256', 'threads']
    forward = py_identity.design_context(base, single['config']['nativePython'], InputIntegrity(base), {})
    assert (identity['version'], identity['forward'], identity['layout'], identity['record_provenance'],
            identity['numerical_runtime_sha256'], identity['threads']) == \
        (V2_CACHE_SCHEMA, forward.identity, record['layout'], record['provenance'], digest(RUNTIME_TEXT), 1)
    assert list(identity['code']) == list(dict.fromkeys([*NODE_RECEPTION_V2_WORKFLOW, *NODE_V2_CODE]))
    assert identity['code']['scripts/inspect_reception_runtime.py'] == \
        digest(reception_file_texts()['scripts/inspect_reception_runtime.py'])
    assert single['key'] == request_key(cases['reception-base/default/single-strict']['request'], identity)
    scopes = {parent: jsjson.parse(ok(f'reception-base/default/single-{parent}')['identity'])['layout_scope']
              for parent in (*accepted, 'design')}
    historical = {'cache-geometry', 'cache-admission', 'cache-other-code'}  # radius caches the library calls stale
    assert {parent for parent, scope in scopes.items()
            if scope == 'historical_frozen_coordinates_not_requalified'} == historical
    assert {scope for parent, scope in scopes.items() if parent not in historical} == \
        {'saved_coordinates_no_new_layout_optimization'}
    assert jsjson.parse(ok('reception-base/default/single-design')['record'])['dataset_id'] == 'design_evaluation'
    keys = [ok(f'reception-base/default/{request}-{parent}')['key'] for parent in (*accepted, 'design')
            for request in RECEPTION_REQUESTS if ok(f'reception-base/default/{request}-{parent}')]
    assert len(set(keys)) == len(keys)

    # The variants.
    table = jsjson.parse(ok('reception-table/default/single-strict')['identity'])
    assert table['forward'] != identity['forward'] and table['code'] == identity['code']
    assert ok('reception-simnibs/default/single-strict') is False
    assert ok('reception-simnibs/default/v1-strict')
    assert code('reception-simnibs/default/single-strict') == 'EACCES'  # its interpreter cannot be run
    assert result['reception-simnibs/default/v1-strict']['config']['nativePython'].endswith(f'/{NATIVE}/bin/python')
    for parent in RECEPTION_SOME:
        assert message(f'reception-no-library/default/v1-{parent}') == V1_LAYOUT, parent
        for request in v2:
            assert message(f'reception-no-library/default/{request}-{parent}') == V2_LAYOUT, (parent, request)
    assert message('reception-broken-bank/default/v1-strict') == BANK_MISMATCH
    assert message('reception-broken-candidates/default/v1-strict') == CANDIDATE_MISMATCH
    for name in ('broken-bank', 'broken-candidates'):  # the design context refuses first
        assert message(f'reception-{name}/default/single-strict') not in (None, BANK_MISMATCH, CANDIDATE_MISMATCH)
    for parent in ('strict', 'cache', 'design'):
        for request in RECEPTION_REQUESTS:
            if request == 'v1' and parent == 'design' or request == 'multi-legacy' and parent != 'design':
                continue
            case_id = f'{{name}}/default/{request}-{parent}'
            definition = request in ('single-atlas', 'multi', 'cross')
            assert code(case_id.format(name='reception-no-v1-script')) == 'ENOENT'  # in both identities
            assert code(case_id.format(name='reception-no-workflow')) == 'ENOENT'
            assert bool(ok(case_id.format(name='reception-no-v2-code'))) == (request == 'v1')
            assert bool(ok(case_id.format(name='reception-no-atlas'))) == (not definition)
            if request != 'v1':
                legacy = jsjson.parse(ok(case_id.format(name='reception-legacy-inspector'))['identity'])
                assert legacy['numerical_runtime_sha256'] == digest(RUNTIME_TEXT)
                assert message(case_id.format(name='reception-bad-digest')) == INVALID_DIGEST
                assert code(case_id.format(name='reception-inspector-fails')) == 2
            else:
                for name in ('legacy-inspector', 'bad-digest', 'inspector-fails'):
                    assert ok(case_id.format(name=f'reception-{name}'))

    # Values the routes never pass: read as V8 reads them.
    assert message('reception-base/default/odd-null') == "Cannot read properties of null (reading 'mode')"
    assert message('reception-base/default/odd-empty') == V1_LAYOUT
    assert message('reception-base/default/odd-mode-only') == V2_LAYOUT
    odd = ok('reception-base/default/odd-unnormalized')
    assert odd['key'] == request_key(cases['reception-base/default/odd-unnormalized']['request'],
                                     jsjson.parse(odd['identity']))


@needs_node
def test_all_new_ui_modes_use_the_atlas_version_scientific_context_hashes_both_membership_and_definition(
        reception_synthetic, tmp_path):
    """check-atlas-roi-contract.mjs:26 of the host's tests, the server half: the ROI membership code, the atlas and
    its definition enter the v2 code identity of every request with ``region_definition`` and of no other, so a
    change of either file changes those keys alone."""
    from .reception_support import ReceptionCases, reception_root

    # Every reception case the service accepts with a mode: over 50 of them, on every root and configuration.
    _, cases, outcomes, _ = reception_synthetic
    checked = 0
    for case_id, case in cases.items():
        outcome = outcomes['by_id'][case_id]
        if not outcome['ok'] or not isinstance(case['request'], dict) or 'mode' not in case['request']:
            continue
        code = jsjson.parse(outcome['identity'])['code']
        assert [name for name in NODE_ATLAS_CODE if name in code] == \
            (list(NODE_ATLAS_CODE) if 'region_definition' in case['request'] else []), case_id
        checked += 1
    assert checked > 50
    built = reception_root(tmp_path / 'atlas')
    kinds = ('single', 'single-atlas', 'multi', 'cross', 'cross-legacy')
    requests = {kind: reception_request(kind, built['ids']['strict']) for kind in kinds}

    def keys() -> dict:
        python = ReceptionCases()
        return {kind: python.run({'id': kind, 'root': built['root'], 'request': request})['key']
                for kind, request in requests.items()}

    before = keys()
    for name in NODE_ATLAS_CODE[1:]:  # the atlas, then its definition
        path = Path(built['tree']) / name
        path.write_bytes(path.read_bytes() + b' ')
        after = keys()
        assert all(after[kind] != before[kind] for kind in ('single-atlas', 'multi', 'cross')), name
        assert all(after[kind] == before[kind] for kind in ('single', 'cross-legacy')), name
        before = after


def _spacing_request(request: Any) -> bool:
    """Whether a request names a minimum spacing other than 4 mm (plan 0005 slice 9, K8), a seed index other than 0
    (slice 12, K7) or a head (slice 15), which only Python takes."""
    return isinstance(request, dict) and (request.get('min_spacing_mm') not in (None, 4)
                                          or request.get('seed_index') not in (None, 0)
                                          or request.get('head_id') is not None)


def _spacing_record(record: Any) -> bool:
    """Whether a library record was searched or evaluated at a wider spacing (slice 9, K8): a radius search's
    ``request.min_spacing_mm`` or a coordinate evaluation's ``spacing_mm``. Node does not load such a record."""
    if not isinstance(record, dict):
        return False
    if record.get('dataset_id') == 'cache':
        return _spacing_request(record.get('request'))
    return record.get('dataset_id') == 'design_evaluation' and record.get('spacing_mm') not in (None, 4)


def _reception_trees() -> list:
    """The installation's reception trees as ``(directory, of_0x)``: those of 0.x under the root
    (``R/results/v2/source_reception{,_v2}_jobs``) and, with ``EEG_KEY_PARITY_DATA_DIR``, those of 1.0 in that data
    directory (``<data dir>/results/source-reception{,-v2}``, as ``_record_trees`` reads them)."""
    from eeglayoutlab.jobs.records import RECORD_DIRECTORIES

    legacy = [(Path(REAL_ROOT) / 'results/v2' / kind, True)
              for kind in ('source_reception_jobs', 'source_reception_v2_jobs')]
    data_dir = os.environ.get('EEG_KEY_PARITY_DATA_DIR')
    current = [(Path(data_dir) / 'results' / RECORD_DIRECTORIES[kind], False)
               for kind in ('source', 'sourceV2')] if data_dir else []
    return legacy + current


def _stored_receptions(of_0x: bool) -> dict:
    """The installation's reception caches of 0.x (``of_0x``) or of 1.0 by ``(kind, key)``, parsed; ``kind`` is
    the tree's name."""
    stored = {}
    for directory, legacy in _reception_trees():
        if legacy is not of_0x:
            continue
        for entry in sorted(directory.iterdir()) if directory.is_dir() else ():
            cache = entry / 'cache.json'
            if KEY.fullmatch(entry.name) and cache.is_file():
                stored[(directory.name, entry.name)] = jsjson.parse(
                    cache.read_bytes().decode('utf-8', errors='replace'))
    return stored


class _DataDirRecords(py_records.RecordLayout):
    """1.0's record layout (``jobs.records.RecordLayout``) at the data directory ``EEG_KEY_PARITY_DATA_DIR`` names,
    whatever ``EEGLAYOUTLAB_DATA_DIR`` says (tests/conftest.py gives every test an empty one): the service's records,
    read as it reads them. It gives no workers' cache and no execution lock there."""

    def __init__(self, data_dir: str) -> None:
        self.data_dir = data_dir

    def base(self, root: str) -> str:
        return nodepath.join(nodepath.resolve(self.data_dir), 'results')

    def lock_directory(self, root: str) -> str:
        raise py_records.RecordError(f'The records of {self.data_dir} are only read.')

    def cache_directory(self, root: str) -> str:
        raise py_records.RecordError(f'The records of {self.data_dir} are only read.')


def _tree_state(directory: str) -> list:
    """Every entry below ``directory`` with its kind, size and modification time: what a write would change."""
    return sorted((path.relative_to(directory).as_posix(), path.is_dir(), path.lstat().st_size,
                   path.lstat().st_mtime_ns) for path in Path(directory).rglob('*'))


def _spacing_reception(library: Any, request: Any) -> bool:
    """Whether a reception request names a layout searched or evaluated at a wider spacing (plan 0005 slice 9, K8),
    which Node does not load."""
    from eeglayoutlab.jobs.reception_records import design_reception_record

    id = request.get('record_id') if isinstance(request, dict) else None
    record = library.get(id)
    if record is None:
        try:
            record = design_reception_record(library.root, id, library.store)
        except Exception:  # noqa: BLE001 - a record that fails its checks is refused by both, as Node's
            return False
    return _spacing_record(record)


def _k_reception(library: Any, request: Any) -> Optional[str]:
    """The record kind (``cache`` or ``design_evaluation``) when ``request`` is a v2 request on a layout of 8 to 63
    electrodes (``reception_electrode_count``: a K search or a K-point coordinate evaluation), which only Python's
    reception takes (plan 0005 slice 8, K2); else ``None``."""
    from eeglayoutlab.jobs.reception import reception_electrode_count
    from eeglayoutlab.jobs.reception_records import design_reception_record

    if not isinstance(request, dict) or not request.get('mode'):
        return None
    id = request.get('record_id')
    record = library.get(id)
    if record is None:
        try:
            record = design_reception_record(library.root, id, library.store)
        except Exception:  # noqa: BLE001 - a record that fails its checks is refused by both, as Node's
            return None
    return record['dataset_id'] if reception_electrode_count(record) is not None else None


@pytest.mark.data_bundle
@real_root
def test_real_root_reception_caches_rederive_their_keys(monkeypatch):
    """Every stored reception cache of the installation, read only: its request's context today (whether that key
    is still the directory's is printed, inputs move on), its original download (``savedResult``) and the queue's
    startup finish time from the record as stored, and the time pure-Python ``JSON.stringify`` takes for the result.
    Until the host left the repository the context was also compared with Node's.

    Plan 0005 slice 8 (decision K2): a v2 request on a layout of 8 to 63 electrodes is Python's alone; its context
    takes it or refuses it for something other than its layout, noise or protocol (inputs move on), and its original
    download and finish time are read back as for 64.

    Plan 0005 slice 9 (decision K8): a request of either version on a layout at a wider spacing is Python's alone
    too.

    The caches of 0.x are under the root and are read as 1.0 reads a record of 0.x, through the legacy record layout
    (``jobs.records.LEGACY_LAYOUT``, which only reads); those of 1.0 are in the data directory
    ``EEG_KEY_PARITY_DATA_DIR`` names (``_reception_trees``), read by a library and a service whose records are that
    directory's (``_DataDirRecords``), which the test leaves as it found it. Both are read under Python's rules (the
    test is one of tests/conftest.py's ``PYTHON_RULES``): the Node host's rules list the files of ``src/compact_eeg``,
    which left the tree in phase 4, so they no longer run. The data tier computes the 1.0 caches through the service on
    a fresh root, which holds none of 0.x; with the variable set, an installation without a reception cache fails
    rather than skips."""
    require('pydantic')
    legacy, current = _stored_receptions(True), _stored_receptions(False)
    data_dir = os.environ.get('EEG_KEY_PARITY_DATA_DIR')
    if not legacy and not current:
        assert not data_dir, f'no reception cache under {REAL_ROOT}/results/v2 or in {data_dir}/results'
        pytest.skip('the installation holds no reception cache')
    if legacy:
        with monkeypatch.context() as patch:
            patch.setattr(py_records, 'LAYOUT', py_records.LEGACY_LAYOUT)
            _read_back_receptions(legacy)
    if current:
        before = _tree_state(data_dir)
        monkeypatch.setattr(py_records, 'LAYOUT', _DataDirRecords(data_dir))
        _read_back_receptions(current)
        assert _tree_state(data_dir) == before, f'{data_dir} changed'


def _read_back_receptions(stored: dict) -> None:
    """``test_real_root_reception_caches_rederive_their_keys`` on the caches ``stored`` (``_stored_receptions``),
    under the record layout in force; their contexts are computed under Python's rules (``ReceptionCases.run``
    without its Node rules)."""
    import asyncio
    import functools
    import time

    from eeglayoutlab.jobs.library import Library
    from eeglayoutlab.jobs.reception import LEGACY_MULTI, NOISE, V2_LAYOUT, ReceptionJobs
    from eeglayoutlab.jobs.slot import ExecutionSlot
    from eeglayoutlab.schemas.source_reception import normalize_reception_request

    from .reception_support import ReceptionCases

    requests = {key: normalize_reception_request(cache['result']['request']) for (_, key), cache in stored.items()}
    cases = [{'id': key, 'root': REAL_ROOT, 'request': request} for key, request in requests.items()]
    python = ReceptionCases(reuse=True)
    run = functools.partial(ReceptionCases.run.__wrapped__, python)
    try:
        outcomes = {case['id']: run(case) for case in cases}
    finally:
        python.close()
    config = py_runtime.runtime_config(REAL_ROOT, env={})
    library = Library(config.repository_root, config)
    k_keys = {key: kind for key, request in requests.items() if (kind := _k_reception(library, request))}
    spaced = {key for key, request in requests.items() if _spacing_reception(library, request)}
    service = ReceptionJobs(config.repository_root, config.native_python, Library(config.repository_root, config),
                            compute_python=config.python, execution_slot=ExecutionSlot())
    try:
        for (kind, key), cache in stored.items():
            outcome = outcomes[key]
            if key in spaced:  # K8: a layout at a wider spacing.
                assert outcome['ok'] or outcome.get('message') not in (V2_LAYOUT, NOISE, LEGACY_MULTI), key
            elif key in k_keys:  # K2: 8 to 63 electrodes.
                assert outcome['ok'] or outcome.get('message') not in (V2_LAYOUT, NOISE, LEGACY_MULTI), key
                if outcome['ok']:
                    assert 8 <= len(jsjson.parse(outcome['record'])['layout']['xyzMm']) < 64, key
            state = ('key matches' if outcome['ok'] and outcome['key'] == key else
                     f'key differs ({outcome["key"][:12]})' if outcome['ok'] else
                     f'refused: {outcome.get("message") or outcome.get("code")}')
            saved = asyncio.run(service.saved_result(key, requests[key]))
            assert saved == cache['result'], key
            finished = asyncio.run(service.stored_finish(key, requests[key], cache.get('identity'), cache['result']))
            assert finished == cache['finished_at'], key
            started = time.perf_counter()
            text = jsjson.stringify(cache['result'])
            print(f'\n{kind} {key[:12]}: {state}; saved result and finish time read back; JSON.stringify of its '
                  f'{len(text) / 1e6:.1f} MB result {time.perf_counter() - started:.2f} s'
                  + (' (8 to 63 electrodes, Python only)' if key in k_keys else ''))
    finally:
        asyncio.run(service.aclose())


def test_source_identity_uses_its_injected_native_context_without_a_design_service(tmp_path):
    """check-service-storage.mjs:50: v2's ``forward`` comes from the injected native context (called once with
    ``{}``), the code digests from the service's inputs and the runtime digest from the legacy inspector (here a
    Python one under ``sys.executable``, Node's being a script for its own executable); the request is used as it
    is."""
    require('pydantic')
    import asyncio
    import sys

    from eeglayoutlab.jobs.reception import ReceptionJobs
    from eeglayoutlab.jobs.slot import ExecutionSlot

    record = {'id': 'a' * 64, 'dataset_id': 'strict_area', 'status': 'completed', 'layout': {'id': 'layout'},
              'provenance': {'file': 'frozen.json'}}
    runtime_hash = 'b' * 64
    forward = {'schema': 'design-evaluation-cache/1', 'digests': {'fixture': 'c' * 64}, 'python': sys.executable,
               'threads': 1}
    calls = []

    class Library:
        async def get(self, id):
            return record

    class Inputs:
        def digest_all(self, names):
            return {name: 'd' * 64 for name in names}

    def native_context(request):
        assert request == {}
        calls.append(request)
        return {'identity': forward}
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/inspect_reception_runtime.py').write_text(
        "import json\nprint(json.dumps({'schema': 'reception-runtime-digest/1', 'sha256': '%s'}))\n" % runtime_hash,
        encoding='utf-8')
    source = ReceptionJobs(str(tmp_path), sys.executable, Library(), native_context=native_context, inputs=Inputs(),
                           execution_slot=ExecutionSlot())
    request = {'record_id': record['id'], 'mode': 'single_source'}

    async def scenario():
        try:
            return await source.context(request)
        finally:
            await source.aclose()
    context = asyncio.run(scenario())
    assert len(calls) == 1
    assert context['identity']['forward'] == forward
    assert context['identity']['numerical_runtime_sha256'] == runtime_hash
    assert context['key'] == jsjson.sha256_hex({'request': request, 'identity': context['identity']})


