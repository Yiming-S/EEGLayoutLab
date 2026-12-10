"""Python request keys equal Node's on the same root (design 0001, phase 2 exit criterion 1; plan B1-B12).

For every synthetic root variant, interpreter configuration and request, ``eeglayoutlab.jobs`` must give the
configuration, identity text, admission text and key that Node's ``LocalComputeQueue`` and
``DesignEvaluationService`` give (tests/service/parity/identity.mjs), or fail the same way: by Node's code where
the error has one (system errors carry absolute paths in their messages), by name for a ``SyntaxError``, the
others by Node's message.

Optimization batch 3 departs from the frozen Node host in four identity rules (``key_parity_support.NODE_DEPARTURES``):
the interpreter fingerprint on macOS, the radius code list, the design worker's six core modules and the editor's
parent digest. Every comparison here runs under Node's rules (the ``node_identity_rules`` fixture of tests/conftest.py),
so it still checks everything else byte for byte; ``test_code_identity_covers_the_radius_worker_modules_only`` and
``test_python_identities_depart_from_node_in_the_batch_3_rules`` pin Python's own rules. On a real installation the
Python side has Node's rules too: a stored record's key is Node's, and under Python's rules it changes (the batch-3
identity departure).

The radius identity (slice 3: ``identityFor`` of ``LocalComputeQueue``, the key of every radius record) is compared
the same way through tests/service/parity/library.mjs, on design roots with the radius code files added
(``radius_root``): each interpreter configuration, the radius-specific breaks (a code file linked out of the root,
which Node follows: plan B8) and every canonical request of the radius-search corpus. Node's ``codeIdentity`` covers
the top-level ``src/compact_eeg/*.py`` (check-project-structure.mjs:30); since batch 3 Python's covers the radius
worker's modules (``jobs.identity.RADIUS_WORKER_CODE``).

The design-submission envelope (slice 5) is compared through tests/service/parity/annotations.mjs: Node's production
design-evaluation adapter (``designSubmission``, ``normalizeDesignRequest`` and the real context on the synthetic
base and full roots) and the same steps in Python give the same request text, key, names, source metadata and
worker input for bare requests and envelopes, so electrode names and source declarations never enter a key
(check-electrode-annotations.mjs:73, check-coordinate-review.mjs:122).

The electrode editor's context (slice 6: ``ElectrodeEditorService.context``, the key of every editor record) is
compared through tests/service/parity/editor_run.mjs (mode ``contexts``) on editor roots (tests/service/
editor_support.py ``editor_root``): a preparation and an evaluation of each kind of parent the library holds, on each
interpreter configuration of the base root and on variants where the parent's report, the surface admission, the
editor's code or the design inputs differ; the configuration, context members, identity, admission, parent record,
parent digest, key and worker input, or the refusal by Node's message. The parent digest compared is Node's (of the
whole parent record); Python's own, of the parent's layout, is pinned in test_editor.py.

Signal reception's contexts (slice 7: ``SourceReceptionService.context``, v1's and v2's identity and key) are
compared through tests/service/parity/reception_run.mjs (mode ``contexts``) on reception roots (tests/service/
reception_support.py ``reception_root``): a v1 request and v2's three modes, with and without the atlas definition,
for each kind of parent, on the base root's interpreter configurations and on variants where the design inputs, the
library, the reception code, the atlas definition or the stub runtime inspector differ; the configuration, context
members, record, identity and key, or the refusal (Node's message, an error's code, an inspector's exit code). The
storage test's injected native context (check-service-storage.mjs:50) and the atlas files of the v2 code identity
(check-atlas-roi-contract.mjs:26, its server half) are ported here.

With ``EEG_KEY_PARITY_ROOT=<checkout>`` the same comparisons also run on that real installation (marked
``data_bundle``; the radius identity also for every stored radius request, the editor's context for every parent the
editor offers and every stored editor request, the reception context for every stored reception request), and every
stored design and editor cache and every batch ``request.json`` must re-derive its key. With ``-m native_runtime``,
v2's context there, its real runtime inspector included, is Node's. Nothing is written under that root.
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
from eeglayoutlab.jobs import runtime as py_runtime
from eeglayoutlab.jobs.identity import DESIGN_WORKFLOW as BATCH3_DESIGN_WORKFLOW, request_key
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.workspace import LOCAL_OWNER

from .key_parity_support import (
    BAD_UTF8_NAME, BANK, CONDA_META, CONFIGS, EDITOR_ACCEPTED, EDITOR_PARENTS, EDITOR_ROOT_CONFIGS, EDITOR_SOME,
    LINE_TERMINATOR_DIST_INFO, NATIVE, NATIVE_DIST_INFO, NODE_DEPARTURES, NODE_DESIGN_WORKFLOW, PRIOR,
    RADIUS_CODE_NAMES, RADIUS_KEY_REQUESTS,
    RADIUS_ROOT_CONFIGS, RADIUS_ROOTS, RECEPTION_REQUESTS, RECEPTION_ROOT_CONFIGS, RECEPTION_ROOTS, RECEPTION_SOME,
    REQUESTS, ROOTS, SPATIAL, TABLE_DIR, Case, EditorCases, EnvelopeCases, PythonCases, all_requests,
    browser_submission, build_reception_roots, build_roots, canonical_requests, coordinate_sources, design_root,
    digest, editor_case_ids, editor_context_cases, envelope_outcome, frozen_node_rules, needs_node, node_code_identity,
    node_outcome, node_runtime_identity, radius_cases,
    radius_corpus, radius_outcome, radius_root, reception_case_ids, reception_context_cases, reception_request,
    require, run_annotations_node, run_editor_node, run_library_node, run_node, run_reception_node, spec_case,
    synthetic_cases,
)
from .test_design_identity import REQUEST as DESIGN_REQUEST

CASES = synthetic_cases()


@pytest.fixture(scope='session')
def synthetic(tmp_path_factory):
    base = tmp_path_factory.mktemp('key-parity')
    roots = build_roots(base / 'roots')
    requests = all_requests()
    specs = {case.id: spec_case(case, *roots[case.root], requests) for case in CASES}
    node = run_node(list(specs.values()), base)
    return roots, specs, node


@needs_node
@pytest.mark.parametrize('case', CASES, ids=lambda case: case.id)
def test_key_parity(case, synthetic):
    _, specs, node = synthetic
    assert PythonCases().run(specs[case.id]) == node_outcome(node['by_id'][case.id])


@needs_node
def test_node_constants_match(synthetic):
    constants = synthetic[2]['constants']
    # Batch 3: Python's design list adds the core modules its worker imports (four, then the two evaluation modules
    # that took the LMMSE functions out of design_evaluation.py); Node's rules put Node's back.
    assert py_identity.DESIGN_WORKFLOW == NODE_DESIGN_WORKFLOW
    assert BATCH3_DESIGN_WORKFLOW == (*NODE_DESIGN_WORKFLOW, *(f'src/compact_eeg/{name}.py' for name in
                                                              ('__init__', 'protocol', 'artifacts', 'forward_pilot',
                                                               'evaluation/__init__', 'evaluation/lmmse')))
    assert constants == {
        'NATIVE_RUNTIME_RELATIVE': py_runtime.NATIVE_RUNTIME_RELATIVE,
        'TABLE_RUNTIME_RELATIVE': py_runtime.TABLE_RUNTIME_RELATIVE,
        'WORKFLOW_BASE': list(py_identity.WORKFLOW_BASE),
        'DESIGN_WORKFLOW': list(NODE_DESIGN_WORKFLOW),
        'RECEPTION_WORKFLOW': list(py_identity.RECEPTION_WORKFLOW),
        'RECEPTION_V2_WORKFLOW': list(py_identity.RECEPTION_V2_WORKFLOW),
        'EDITOR_WORKFLOW': list(py_identity.EDITOR_WORKFLOW),
        'DATA_PRIOR_FILES': list(py_identity.DATA_PRIOR_FILES),
    }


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
        'src/compact_eeg/workflows/design_robustness.py', *py_identity.DATA_PRIOR_FILES]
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
        outcome = node_outcome(result[case_id])
        assert not outcome['ok'] and {k: outcome.get(k) for k in error} == error, case_id
    # An input that cannot be opened fails before an earlier directory that opens and fails when read, in Node's
    # order with one thread-pool worker (not checked for a user who can read any file).
    unreadable = f'{roots["broken-unreadable_sources"][1]}/data/sources.npz'
    if not os.access(unreadable, os.R_OK):
        for case_id in ('broken-unreadable_sources/default/empty', 'broken-dir_init+unreadable_sources/default/empty'):
            assert node_outcome(result[case_id]).get('code') == 'EACCES', case_id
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
        assert result[case_id] == {**result[case_id], 'ok': False, 'message': message, 'code': None}, case_id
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
        outcome = node_outcome(result[f'{name}/default/empty'])
        assert {k: outcome.get(k) for k in expected} == expected, name
    for name, spelled in (('upper-link', insensitive['upper-root']), ('nfd-link', insensitive['nfd-root'])):
        # A link whose target spells the root differently stays inside it: the same digests as the base root.
        if spelled:
            assert ok(f'{name}/default/empty')['identity'] == ok('base/default/empty')['identity'], name
        else:
            assert node_outcome(result[f'{name}/default/empty'])['code'] == 'ENOENT', name
    # A conda record whose name is not UTF-8 is listed as U+FFFD and cannot be opened (Linux; macOS refuses it).
    if os.path.exists(os.fsencode(roots['bad-utf8'][0]) + f'/{NATIVE}/conda-meta/'.encode() + BAD_UTF8_NAME):
        assert node_outcome(result['bad-utf8/default/empty'])['code'] == 'ENOENT'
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
RADIUS_CASE_IDS = [f'{name}/{config}/{request}' for name in RADIUS_ROOTS
                   for config in RADIUS_ROOT_CONFIGS.get(name, ('default',)) for request in RADIUS_KEY_REQUESTS]
RADIUS_CASE_IDS += [f'radius-base/default/{request}' for request in RADIUS_CORPUS]
RADIUS_WORKER = 'scripts/run_local_radius_compute.py'


@pytest.fixture(scope='session')
def radius_synthetic(tmp_path_factory):
    base = tmp_path_factory.mktemp('radius-parity')
    roots = {}
    for name, options in RADIUS_ROOTS.items():
        root = radius_root(base / 'roots' / name, **options)
        roots[name] = (root, os.path.realpath(root))
    cases = radius_cases(roots, RADIUS_CORPUS)
    node = run_library_node({'identities': cases}, base)
    return roots, {case['id']: case for case in cases}, {result['id']: result for result in node['identities']}, node


@needs_node
@pytest.mark.parametrize('case_id', RADIUS_CASE_IDS)
def test_radius_key_parity(case_id, radius_synthetic):
    _, cases, node, _ = radius_synthetic
    assert radius_outcome(cases[case_id]) == node_outcome(node[case_id])


def _code(result) -> dict:
    return jsjson.parse(result['identity'])['code']


@needs_node
def test_radius_variants_reach_their_branches(radius_synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    roots, _, result, output = radius_synthetic
    linux = output['platform'] != 'darwin'
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731
    failed = lambda case_id: node_outcome(result[case_id])  # noqa: E731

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
    assert list(_code(ok('radius-base/default/prior')))[-3:] == list(py_identity.DATA_PRIOR_FILES)
    assert list(_code(ok('radius-base/default/prior-empty-object')))[-3:] == list(py_identity.DATA_PRIOR_FILES)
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


def test_code_identity_covers_the_radius_worker_modules_only(tmp_path):
    """check-project-structure.mjs:30 'checkout roots and independently scoped implementation identities are
    explicit': the checkout root and native interpreter, and workflow lists that name files of this checkout under
    ``src/compact_eeg/workflows/``. The code identity is Python's own since optimization batch 3
    (``NODE_DEPARTURES['radius-code-closure']``): ``CODE_FILES`` then the radius worker's modules
    (``RADIUS_WORKER_CODE``, files of this checkout in UTF-16 order: 16 at the top of ``src/compact_eeg`` and, since
    the search's domain, scoring rules, search and workflow left the one module, 7 more, 6 of them in its
    ``geometry``, ``search`` and ``workflows`` packages), no other file, and a listed module that is missing fails
    the read with ``ENOENT``;
    Node's (``node_code_identity``) hashes every top-level ``.py`` and nothing below."""
    require('pydantic')  # jobs.radius imports the radius-search schema; the native runtime suite has no Pydantic
    from eeglayoutlab.jobs.radius import CODE_FILES, code_identity

    checkout = Path(__file__).resolve().parents[2]
    assert py_runtime.default_repository_root() == os.path.realpath(checkout)
    assert py_runtime.native_python_path(str(checkout)) == f'{checkout}/.runtime/simnibs-4.6.0/bin/python'
    worker = py_identity.RADIUS_WORKER_CODE
    assert list(worker) == nodepath.js_sort(worker) and len(set(worker)) == len(worker) == 23
    assert all(path.startswith('src/compact_eeg/') for path in worker)
    top = [path for path in worker if '/' not in path[16:]]
    assert sorted(set(worker) - set(top)) == [
        'src/compact_eeg/geometry/__init__.py', 'src/compact_eeg/geometry/radius_domain.py',
        'src/compact_eeg/search/__init__.py', 'src/compact_eeg/search/local_radius.py',
        'src/compact_eeg/workflows/__init__.py', 'src/compact_eeg/workflows/radius_search.py']
    assert len(top) == 17 and 'src/compact_eeg/scoring.py' in top
    assert all((checkout / path).is_file() for path in worker)
    unlisted = ('src/compact_eeg/unlisted.py', 'src/compact_eeg/workflows/other.py')
    for path in (*CODE_FILES, *worker, *unlisted):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(path, encoding='utf-8')
    identity = code_identity(str(tmp_path))
    assert list(identity) == [*CODE_FILES, *worker]
    assert identity['src/compact_eeg/local_radius_compute.py'] == digest('src/compact_eeg/local_radius_compute.py')
    assert not set(unlisted) & set(identity)
    node = node_code_identity(str(tmp_path))
    assert list(node) == [*CODE_FILES, *nodepath.js_sort([*top, unlisted[0]])]
    assert {path: node[path] for path in node if path in identity} == {path: identity[path] for path in [*CODE_FILES, *top]}
    (tmp_path / 'src/compact_eeg/surface.py').unlink()
    with pytest.raises(OSError) as missing:
        code_identity(str(tmp_path))
    assert missing.value.errno == errno.ENOENT
    workflows = {*py_identity.DESIGN_WORKFLOW, *py_identity.RECEPTION_WORKFLOW, *py_identity.RECEPTION_V2_WORKFLOW,
                 *py_identity.EDITOR_WORKFLOW}
    for path in workflows - set(BATCH3_DESIGN_WORKFLOW[len(NODE_DESIGN_WORKFLOW):]):
        assert (checkout / path).read_text(encoding='utf-8')
        assert path.startswith('src/compact_eeg/workflows/')
    assert any(path.endswith('/electrode_editor.py') for path in py_identity.EDITOR_WORKFLOW)
    assert any(path.endswith('/source_reception.py') for path in py_identity.RECEPTION_WORKFLOW)


def test_python_identities_depart_from_node_in_the_batch_3_rules(tmp_path):
    """Python's own identity rules since optimization batch 3 (``NODE_DEPARTURES``), against Node's as
    ``frozen_node_rules`` restores them, on one radius root that also holds a top-level module no worker imports: the
    radius code (``RADIUS_WORKER_CODE``; with a data prior ``RADIUS_PRIOR_CODE``, the workflow package before
    ``DATA_PRIOR_FILES``), the design worker's six core modules, and the interpreter fingerprint in ``runtime`` on
    every platform (Node's: none on macOS). Every other member is the same under both rules. The editor's parent
    digest is test_editor.py's."""
    require('pydantic')
    from eeglayoutlab.jobs.fingerprint import runtime_identity
    from eeglayoutlab.jobs.radius import CODE_FILES, RadiusCache

    assert list(NODE_DEPARTURES) == ['runtime-on-macos', 'radius-code-closure', 'design-worker-code',
                                     'editor-parent-digest']
    root = radius_root(tmp_path / 'r')
    (Path(root) / 'src/compact_eeg/unlisted.py').write_text('unlisted', encoding='utf-8')
    k8 = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 8}
    found = {}
    for name, rules in (('python', contextlib.nullcontext), ('node', frozen_node_rules)):
        with rules():
            cache = RadiusCache(root, 'python3')
            config = py_runtime.runtime_config(root, 'python3', env={})
            design = py_identity.design_context(config.repository_root, config.native_python,
                                                InputIntegrity(config.repository_root), DESIGN_REQUEST)
            found[name] = {'radius': cache.identity_for(k8), 'prior': cache.identity_for({**k8, 'data_prior': PRIOR}),
                           'design': design, 'native': config.native_python}
    python, node = found['python'], found['node']
    worker = [*CODE_FILES, *py_identity.RADIUS_WORKER_CODE]
    # The radius code: the worker's modules, then (a data prior) the workflow package and the data-prior files.
    assert py_identity.RADIUS_PRIOR_CODE == ('src/compact_eeg/workflows/__init__.py', *py_identity.DATA_PRIOR_FILES)
    assert list(python['radius'][0]['code']) == worker
    # The workflow package is one of the worker's modules now, so a data prior adds its own files only.
    assert list(python['prior'][0]['code']) == list(dict.fromkeys([*worker, *py_identity.RADIUS_PRIOR_CODE]))
    assert list(python['prior'][0]['code']) == [*worker, *py_identity.DATA_PRIOR_FILES]
    assert list(node['radius'][0]['code']) == list(node_code_identity(root))  # every top-level .py, decoys included
    # Node hashes the top-level files only: the worker's modules in a package are Python's alone.
    assert {*(path for path in worker if path in CODE_FILES or '/' not in path[16:]),
            'src/compact_eeg/unlisted.py'} < set(node['radius'][0]['code'])
    assert list(node['prior'][0]['code']) == [*node['radius'][0]['code'], *py_identity.DATA_PRIOR_FILES]
    # The design digests: Node's rows plus the six core modules, after the workflow list's own.
    rows, node_rows = list(python['design'].identity['digests']), list(node['design'].identity['digests'])
    added = list(BATCH3_DESIGN_WORKFLOW[len(NODE_DESIGN_WORKFLOW):])
    assert len(added) == 6 and not set(added) & set(node_rows)
    assert [row for row in rows if row not in added] == node_rows
    assert rows[rows.index(NODE_DESIGN_WORKFLOW[-1]) + 1:][:6] == added
    # The runtime member: on every platform under Python's rules, none on macOS under Node's.
    for kind, python_value in (('radius', runtime_identity('python3')), ('prior', runtime_identity('python3'))):
        assert python[kind][0]['runtime'] == python_value
        assert node[kind][0].get('runtime') == node_runtime_identity('python3')
    assert python['design'].identity.get('runtime') == (runtime_identity(python['native']) or None)
    assert node['design'].identity.get('runtime') == (node_runtime_identity(node['native']) or None)
    assert 'runtime' in python['design'].identity
    if sys.platform == 'darwin':
        assert all('runtime' not in value for value in (node['radius'][0], node['prior'][0], node['design'].identity))
    # Every key departs; each re-derives from its identity.
    for kind in ('radius', 'prior'):
        assert python[kind][1] != node[kind][1] and python[kind][1] == request_key(
            {**k8, **({'data_prior': PRIOR} if kind == 'prior' else {})}, python[kind][0])
    assert python['design'].key != node['design'].key
    rest = {key: value for key, value in python['design'].identity.items() if key not in ('digests', 'runtime')}
    assert rest == {key: value for key, value in node['design'].identity.items() if key not in ('digests', 'runtime')}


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


@pytest.fixture(scope='session')
def real(tmp_path_factory):
    root = REAL_ROOT
    requests = all_requests()
    specs = {case.id: spec_case(case, root, os.path.realpath(root), requests) for case in REAL_CASES}
    # One queue per configuration: hashing every input of the real installation again for each case is slow.
    node = run_node(list(specs.values()), tmp_path_factory.mktemp('key-parity-real'), reuse=True)
    return specs, node, PythonCases(reuse=True)


@pytest.mark.data_bundle
@real_root
@needs_node
@pytest.mark.parametrize('case', REAL_CASES, ids=lambda case: case.id)
def test_real_root_key_parity(case, real):
    specs, node, python = real
    assert python.run(specs[case.id]) == node_outcome(node['by_id'][case.id])


@pytest.mark.data_bundle
@real_root
def test_real_root_stored_records_rederive_their_keys():
    """Every stored cache round-trips byte for byte and re-derives ``result_sha256``; design and editor caches and
    every batch ``request.json`` with an identity re-derive the directory key."""
    checked = {'caches': 0, 'keys': 0}
    for kind in RECORD_KINDS:
        directory = Path(REAL_ROOT) / 'results/v2' / kind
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
                if kind in ('design_evaluation_jobs', 'electrode_editor_jobs'):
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


RADIUS_REAL_CONFIGS = ('default', 'explicit', 'env', 'env-empty')


@pytest.mark.data_bundle
@real_root
@needs_node
def test_real_root_radius_key_parity(tmp_path):
    """The radius identity on the installation: each configuration, and every stored radius request, whose key is
    its directory's exactly when the record is current (the library's ``compatible``).

    Plan 0005 slice 9 (decision K8): a stored request with ``min_spacing_mm`` is Python's alone. Node refuses it as
    an unknown field; Python's identity is formed for it. Slice 15: a stored head search is Python's alone too; its
    identity needs the native interpreter and the head (``test_head_search_identity.py``), so Node's refusal alone is
    checked here."""
    stored = {}
    directory = Path(REAL_ROOT) / 'results/v2/local_app_jobs'
    for entry in sorted(directory.iterdir()) if directory.is_dir() else ():
        cache = entry / 'cache.json'
        if KEY.fullmatch(entry.name) and cache.is_file():
            stored[entry.name] = jsjson.parse(cache.read_bytes().decode('utf-8', errors='replace'))['request']
    cases = [{'id': f'real/{config}/{name}', 'root': REAL_ROOT, **CONFIGS[config], 'request': request}
             for config in RADIUS_REAL_CONFIGS for name, request in RADIUS_KEY_REQUESTS.items()]
    cases += [{'id': f'real/default/stored-{key}', 'root': REAL_ROOT, 'request': request} for key, request in stored.items()]
    node = {result['id']: result for result in run_library_node({'identities': cases}, tmp_path)['identities']}
    spaced = {f'real/default/stored-{key}' for key, request in stored.items() if _spacing_request(request)}
    for case in cases:
        if case['id'] in spaced:  # K8: Node refuses the field; Python's identity is checked alone.
            assert not node[case['id']]['ok'], case['id']
            assert case['request'].get('head_id') is not None or radius_outcome(case)['ok'], case['id']
            continue
        assert radius_outcome(case) == node_outcome(node[case['id']]), case['id']
    assert stored and all(node[f'real/default/stored-{key}']['ok'] for key in stored
                          if f'real/default/stored-{key}' not in spaced)
    assert node['real/default/whole']['ok']
    if spaced:
        print(f'\nstored radius requests at a wider spacing, Python only (K8): {len(spaced)} of {len(stored)}')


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


# --- The design submission envelope (slice 5) ---------------------------------------------------------------------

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
def envelope_synthetic(tmp_path_factory):
    require('pydantic')
    base = tmp_path_factory.mktemp('envelope-parity')
    roots = {name: design_root(base / 'roots' / name, **ROOTS[name]) for name in ('base', 'full')}
    cases = [{'id': case_id, 'root': roots[root], 'raw': raw} for case_id, (root, raw) in ENVELOPE_RAWS.items()]
    # One service per root, as the driver keeps one adapter per root and interpreter.
    adapters = EnvelopeCases()
    python = {case['id']: adapters.run(case) for case in cases}
    # Node's annotation identities of the same prepared values (the key and the canonical request from Python).
    identities = []
    for case_id, outcome in python.items():
        if case_id.startswith('review/') and outcome['ok'] and outcome['electrode_names'] is not None:
            prepared = _prepared(outcome)
            identities += [{'id': f'{case_id}/{owner}', 'owner': owner, 'prepared': jsjson.stringify(prepared),
                            'create': True} for owner in ENVELOPE_OWNERS]
    (base / 'node-root').mkdir()
    node = run_annotations_node({'root': str(base / 'node-root'), 'prepares': cases, 'identities': identities}, base)
    return {'cases': cases, 'python': python, 'node': node, 'identities': identities}


def _prepared(outcome: dict) -> dict:
    """The adapter's prepared value from a compared outcome (without ``ctx``, which annotations do not read)."""
    prepared = {'request': jsjson.parse(outcome['request']), 'key': outcome['key']}
    for name in ('electrode_names', 'source_metadata'):
        if outcome[name] is not None:
            prepared[name] = jsjson.parse(outcome[name])
    return prepared


@needs_node
@pytest.mark.parametrize('case_id', list(ENVELOPE_RAWS))
def test_envelope_prepare_parity(case_id, envelope_synthetic):
    """The production adapter's ``prepare`` of each body on the same root: request text, key, identity, names,
    source metadata and worker input, or the same refusal (message and status)."""
    assert envelope_synthetic['python'][case_id] == envelope_outcome(envelope_synthetic['node']['prepares'][case_id])


@needs_node
def test_envelope_names_never_enter_the_request_worker_input_or_key(envelope_synthetic):
    """check-electrode-annotations.mjs:73 'production adapter normalization excludes A/B names from request, worker
    input and scientific key', on synthetic roots with Node's real context: a bare request and two envelopes with
    other names give one request text, one worker input and one key, in both hosts."""
    groups = {case_id.split('/')[0] for case_id in ENVELOPE_RAWS if case_id.endswith('/names-a')}
    assert groups == {'evaluate', 'perturb', 'robustness', 'noise', 'prior', 'scenario', 'head'}
    node = {case_id: envelope_outcome(result) for case_id, result in envelope_synthetic['node']['prepares'].items()}
    for host, outcomes in (('python', envelope_synthetic['python']), ('node', node)):
        keys = set()
        for group in groups:
            bare, *named = (outcomes[f'{group}/{name}'] for name in ('bare', 'names-a', 'names-b'))
            assert bare['ok'] and all(item['ok'] for item in named), (host, group)
            for item in named:
                assert (item['request'], item['key'], item['worker_input']) == (bare['request'], bare['key'],
                                                                                bare['request']), (host, group)
                assert item['keys'] == ['request', 'key', 'ctx', 'electrode_names'], (host, group)
                assert 'electrode_names' not in item['request'] and 'A1' not in item['request'], (host, group)
            assert bare['keys'] == ['request', 'key', 'ctx'] and bare['electrode_names'] is None, (host, group)
            assert named[0]['electrode_names'] == jsjson.stringify(_names('A')), (host, group)
            assert named[1]['electrode_names'] == jsjson.stringify(_names('B')), (host, group)
            keys.add(bare['key'])
        assert len(keys) == len(groups), host  # the scientific options do reach the key


@needs_node
def test_source_metadata_cannot_change_normalization_context_or_annotation_ids(envelope_synthetic, tmp_path):
    """check-coordinate-review.mjs:122 'source metadata remains bounded and cannot change scientific normalization,
    context identity or legacy annotation IDs': every source declaration leaves the request and key of the bare
    request; the annotation of the named submission keeps its id (no source_metadata), the sourced one gets another
    and reads back with its declaration; ids equal Node's for the same owner; invalid declarations are refused."""
    from eeglayoutlab.jobs.annotations import (
        SOURCE, WORKSPACE_ANNOTATIONS, ElectrodeAnnotations, validate_electrode_annotation,
    )

    python, node = envelope_synthetic['python'], envelope_synthetic['node']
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
            assert node['identities'][f'review/sourced-{name}/{owner}']['create']['value'] == jsjson.stringify(current)
        assert annotations.create(_prepared(named))['id'] == old['id']
        assert validate_electrode_annotation(old, bare['key']) is old
        assert node['identities'][f'review/named/{owner}']['create']['value'] == jsjson.stringify(old)


# --- The electrode editor's context (slice 6) ----------------------------------------------------------------------

EDITOR_CASE_IDS = editor_case_ids()
EDITOR_MESSAGES = {
    'record': 'Choose a completed layout with saved region boundaries',
    'noise': 'The electrode editor scores with independent noise; choose a layout searched under independent noise',
    'digest': 'Parent changed; reload the layout before editing',
    'geometry': 'Parent region geometry or surface-admission identity differs',
}


@pytest.fixture(scope='session')
def editor_synthetic(tmp_path_factory):
    require('pydantic')  # the library and the design context
    from .editor_support import build_editor_roots

    base = tmp_path_factory.mktemp('editor-parity')
    roots = build_editor_roots(base / 'roots')
    cases = editor_context_cases(roots)
    node = run_editor_node(cases, base)
    return roots, {case['id']: case for case in cases}, node, base


@needs_node
@pytest.mark.parametrize('case_id', EDITOR_CASE_IDS)
def test_editor_context_parity(case_id, editor_synthetic):
    _, cases, node, base = editor_synthetic
    assert EditorCases(base).run(cases[case_id]) == node_outcome(node['by_id'][case_id])


@needs_node
def test_editor_variants_reach_their_branches(editor_synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    from eeglayoutlab.jobs.integrity import InputIntegrity

    from .editor_support import EDITOR_CODE

    roots, cases, node, _ = editor_synthetic
    result = node['by_id']
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731
    message = lambda case_id: node_outcome(result[case_id]).get('message')  # noqa: E731
    code = lambda case_id: node_outcome(result[case_id]).get('code')  # noqa: E731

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
    broken = node_outcome(result['editor-broken-bank/default/prepare-cache'])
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


# The reference of 2026-11-23 (Node, the installation's default configuration): a preparation of this parent.
REFERENCE_PARENT = 'bb0d29ac477c29511e3d40985e5f6c9cc0d80c58a12716894fd677caa2752cf3'
REFERENCE = {'key': '57dabe43c3cc58137d5a296d665f125495db66eab760f3019a6ed5755758ea12',
             'parent_digest': '6485c7150479644ad536a5e3414c88c6a41811a502bcee20852697d04a978685',
             'identity_sha256': 'add0ef2a4af4e2557fe319810a4713260c207a32b25e98f846bedfa93cd6d1d7'}


@pytest.mark.data_bundle
@real_root
@needs_node
def test_real_root_editor_context_parity(tmp_path):
    """The editor's context on the installation (its default configuration, one queue and service as the server
    has): a preparation of every parent the editor offers and of the reference parent, and every stored editor
    request as stored. Python and Node agree on each. An offered parent is prepared or, once the region geometry or
    surface admission moved on, refused for that alone (``parents()`` does not check them, as in Node); which
    parents are refused, and which stored keys and reference values still hold today, is printed (inputs move on;
    an evaluation whose parent changed is refused).

    Plan 0005 slice 7 (decision K2): a parent of 8 to 63 electrodes (a K radius search), and every stored request
    that names one, is Python's alone. Node refuses each with its parent message; Python prepares an offered one or
    refuses it for its geometry alone, and a stored one is prepared, evaluated or refused for its geometry or a
    changed parent. Only the 64-electrode parents and their requests are compared with Node.

    Plan 0005 slice 9 (decision K8): a parent searched at a wider spacing is Python's alone too, whatever its
    electrode count: Node does not load the record and refuses it as no parent."""
    require('pydantic')
    from eeglayoutlab.jobs.editor_records import parents
    from eeglayoutlab.jobs.library import Library

    config = py_runtime.runtime_config(REAL_ROOT, env={})
    library = Library(config.repository_root, config)
    offered = [row['id'] for row in parents(library)]
    stored = {}
    directory = Path(REAL_ROOT) / 'results/v2/electrode_editor_jobs'
    for entry in sorted(directory.iterdir()) if directory.is_dir() else ():
        cache = entry / 'cache.json'
        if KEY.fullmatch(entry.name) and cache.is_file():
            stored[entry.name] = jsjson.parse(cache.read_bytes().decode('utf-8', errors='replace'))['result']['request']
    cases = [{'id': f'real/prepare-{id}', 'root': REAL_ROOT, 'request': {'action': 'prepare', 'parent_id': id}}
             for id in dict.fromkeys([REFERENCE_PARENT, *offered])]
    cases += [{'id': f'real/stored-{key}', 'root': REAL_ROOT, 'request': request} for key, request in stored.items()]
    node = run_editor_node(cases, tmp_path, reuse=True)['by_id']
    python = EditorCases(tmp_path, reuse=True)
    outcomes = {case['id']: python.run(case) for case in cases}
    k_cases = {case['id'] for case in cases if _k_parent(library, _parent_id(case['request']))
               or _spacing_record(library.get(_parent_id(case['request'])))}
    for case in cases:
        if case['id'] not in k_cases:
            assert outcomes[case['id']] == node_outcome(node[case['id']]), case['id']
            continue
        # A K parent (K2): Node refuses it as no parent; Python's outcome is checked alone.
        assert node_outcome(node[case['id']]) == {'id': case['id'], 'ok': False,
                                                  'config': outcomes[case['id']]['config'],
                                                  'message': EDITOR_MESSAGES['record']}, case['id']
        allowed = ('geometry',) if case['id'].startswith('real/prepare-') else ('geometry', 'digest')
        outcome = outcomes[case['id']]
        assert outcome['ok'] or outcome.get('message') in [EDITOR_MESSAGES[name] for name in allowed], case['id']
        if outcome['ok'] and not _spacing_record(library.get(_parent_id(case['request']))):
            prepared = jsjson.parse(outcome['parent'])
            assert 8 <= len(prepared['layout']['xyzMm']) < 64, case['id']
    refused = [id for id in offered if not outcomes[f'real/prepare-{id}']['ok']]
    assert offered and all(outcomes[f'real/prepare-{id}'].get('message') == EDITOR_MESSAGES['geometry']
                           for id in refused)
    reference = outcomes[f'real/prepare-{REFERENCE_PARENT}']
    today = ({'key': reference['key'], 'parent_digest': reference['parent_digest'],
              'identity_sha256': digest(reference['identity'])} if reference['ok'] else reference)
    print(f'\neditor reference {REFERENCE_PARENT[:12]}: ' + ', '.join(
        f'{name} {"matches" if today.get(name) == value else "differs"}' for name, value in REFERENCE.items()))
    for key in stored:
        outcome = outcomes[f'real/stored-{key}']
        refusal = outcome.get('message') or outcome.get('code')
        state = ('key matches' if outcome['ok'] and outcome['key'] == key else
                 f'key differs ({outcome["key"][:12]})' if outcome['ok'] else f'refused: {refusal}')
        print(f'editor cache {key[:12]} {stored[key]["action"]}: {state}')
    print(f'editor parents prepared: {len(offered) - len(refused)} of {len(offered)}; refused for their geometry or '
          f'admission: {", ".join(id[:12] for id in refused) or "none"}')
    print(f'editor cases of 8- to 63-electrode or wider-spacing parents, Python only (K2, K8): {len(k_cases)} of '
          f'{len(cases)}')


def _parent_id(request: Any) -> Any:
    return request.get('parent_id') if isinstance(request, dict) else None


def _k_parent(library: Any, id: Any) -> bool:
    """Whether ``id`` names a library layout of 8 to 63 points: a parent only Python's editor takes (plan 0005 slice
    7, K2). A missing record, or one of 64 points, is a parent of Node's rules."""
    record = library.get(id)
    xyz = record.get('layout', {}).get('xyzMm') if isinstance(record, dict) and isinstance(record.get('layout'), dict) \
        else None
    return isinstance(xyz, list) and 8 <= len(xyz) < 64


# --- Signal reception's contexts (slice 7) ---------------------------------------------------------------------------

RECEPTION_CASE_IDS = reception_case_ids()


@pytest.fixture(scope='session')
def reception_synthetic(tmp_path_factory):
    """Node's and Python's contexts over every reception case, each side with one service per root and
    configuration (and so one runtime memo), in the same order."""
    require('pydantic')  # the library, the design context and the request schema
    from .reception_support import ReceptionCases

    base = tmp_path_factory.mktemp('reception-parity')
    roots = build_reception_roots(base / 'roots')
    cases = reception_context_cases(roots)
    node = run_reception_node(cases, base, reuse=True)
    python = ReceptionCases(reuse=True)
    try:
        ours = {case['id']: python.run(case) for case in cases}
    finally:
        python.close()
    return roots, {case['id']: case for case in cases}, node, ours


@needs_node
@pytest.mark.parametrize('case_id', RECEPTION_CASE_IDS)
def test_reception_context_parity(case_id, reception_synthetic):
    _, _, node, ours = reception_synthetic
    assert ours[case_id] == node_outcome(node['by_id'][case_id])


@needs_node
def test_reception_variants_reach_their_branches(reception_synthetic):
    # Parity alone would also pass if a fixture missed its branch; these pin what each variant exercises.
    from eeglayoutlab.jobs.identity import RECEPTION_V2_WORKFLOW, RECEPTION_WORKFLOW
    from eeglayoutlab.jobs.integrity import BANK_POINTER, InputIntegrity
    from eeglayoutlab.jobs.reception import (BANK_MISMATCH, CANDIDATE_MISMATCH, LEGACY_MULTI, NOISE, V1_CACHE_SCHEMA,
                                             V1_CODE, V1_LAYOUT, V2_CACHE_SCHEMA, V2_CODE, V2_LAYOUT)
    from eeglayoutlab.jobs.runtime_digest import INVALID_DIGEST

    from .reception_support import RECEPTION_FILES, RUNTIME_TEXT, RECEPTION_VARIANTS

    roots, cases, node, _ = reception_synthetic
    result = node['by_id']
    ok = lambda case_id: result[case_id]['ok'] and result[case_id]  # noqa: E731
    message = lambda case_id: node_outcome(result[case_id]).get('message')  # noqa: E731
    code = lambda case_id: node_outcome(result[case_id]).get('code')  # noqa: E731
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
    assert list(identity['digests']) == list(dict.fromkeys([*RECEPTION_WORKFLOW, BANK_POINTER, BANK,
                                                            'data/candidates.npz', 'data/report.json', *V1_CODE]))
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
    assert list(identity['code']) == list(dict.fromkeys([*RECEPTION_V2_WORKFLOW, *V2_CODE]))
    assert identity['code']['scripts/inspect_reception_runtime.py'] == \
        digest(RECEPTION_FILES['scripts/inspect_reception_runtime.py'])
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
    """check-atlas-roi-contract.mjs:26, the server half: the ROI membership code, the atlas and its definition enter
    the v2 code identity of every request with ``region_definition`` and of no other, so a change of either file
    changes those keys alone."""
    from eeglayoutlab.jobs.reception import ATLAS_CODE

    from .reception_support import ReceptionCases, reception_root

    _, cases, node, _ = reception_synthetic
    checked = 0
    for case_id, case in cases.items():
        if not node['by_id'][case_id]['ok'] or not isinstance(case['request'], dict) or 'mode' not in case['request']:
            continue
        code = jsjson.parse(node['by_id'][case_id]['identity'])['code']
        assert [name for name in ATLAS_CODE if name in code] == \
            (list(ATLAS_CODE) if 'region_definition' in case['request'] else []), case_id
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
    for name in ATLAS_CODE[1:]:  # the atlas, then its definition
        path = Path(built['tree']) / name
        path.write_bytes(path.read_bytes() + b' ')
        after = keys()
        assert all(after[kind] != before[kind] for kind in ('single-atlas', 'multi', 'cross')), name
        assert all(after[kind] == before[kind] for kind in ('single', 'cross-legacy')), name
        before = after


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


def _stored_receptions() -> dict:
    """The installation's reception caches by ``(kind, key)``, parsed."""
    stored = {}
    for kind in ('source_reception_jobs', 'source_reception_v2_jobs'):
        directory = Path(REAL_ROOT) / 'results/v2' / kind
        for entry in sorted(directory.iterdir()) if directory.is_dir() else ():
            cache = entry / 'cache.json'
            if KEY.fullmatch(entry.name) and cache.is_file():
                stored[(kind, entry.name)] = jsjson.parse(cache.read_bytes().decode('utf-8', errors='replace'))
    return stored


@pytest.mark.data_bundle
@real_root
@needs_node
def test_real_root_reception_caches_rederive_their_keys(tmp_path):
    """Every stored reception cache of the installation, read only: its request's context today through Node and
    Python (they agree; whether that key is still the directory's is printed, inputs move on), its original download
    (``savedResult``) and the queue's startup finish time from the record as stored, and the time pure-Python
    ``JSON.stringify`` takes for the result.

    Plan 0005 slice 8 (decision K2): a v2 request on a layout of 8 to 63 electrodes is Python's alone. Node refuses
    it: a K search with ``V2_LAYOUT``, a K-point evaluation with its design check's message (it does not load the
    record); Python's context takes it or refuses it for something other than its layout, noise or protocol (inputs
    move on), and its original download and finish time are read back as for 64.

    Plan 0005 slice 9 (decision K8): a request of either version on a layout at a wider spacing is Python's alone
    too: Node does not load the record and refuses it."""
    require('pydantic')
    import asyncio
    import time

    from eeglayoutlab.jobs.library import Library
    from eeglayoutlab.jobs.reception import LEGACY_MULTI, NOISE, V2_LAYOUT, ReceptionJobs
    from eeglayoutlab.jobs.slot import ExecutionSlot
    from eeglayoutlab.schemas.design_evaluation import COORDINATES
    from eeglayoutlab.schemas.source_reception import normalize_reception_request

    from .reception_support import ReceptionCases

    stored = _stored_receptions()
    if not stored:
        pytest.skip('the installation holds no reception cache')
    requests = {key: normalize_reception_request(cache['result']['request']) for (_, key), cache in stored.items()}
    cases = [{'id': key, 'root': REAL_ROOT, 'request': request} for key, request in requests.items()]
    node = run_reception_node(cases, tmp_path, reuse=True)['by_id']
    python = ReceptionCases(reuse=True)
    try:
        outcomes = {case['id']: python.run(case) for case in cases}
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
            if key in spaced:  # K8: Node does not load the layout; Python's outcome is checked alone.
                assert not node_outcome(node[key])['ok'], key
                assert outcome['ok'] or outcome.get('message') not in (V2_LAYOUT, NOISE, LEGACY_MULTI), key
            elif key in k_keys:  # K2: Node refuses the layout; Python's outcome is checked alone.
                refusal = COORDINATES if k_keys[key] == 'design_evaluation' else V2_LAYOUT
                assert node_outcome(node[key]) == {'id': key, 'ok': False, 'config': outcome['config'],
                                                   'message': refusal}, key
                assert outcome['ok'] or outcome.get('message') not in (V2_LAYOUT, NOISE, LEGACY_MULTI), key
                if outcome['ok']:
                    assert 8 <= len(jsjson.parse(outcome['record'])['layout']['xyzMm']) < 64, key
            else:
                assert outcome == node_outcome(node[key]), key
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


@pytest.mark.native_runtime
@needs_node
def test_real_runtime_reception_v2_context_parity(tmp_path):
    """v2's context on the installation (``EEG_KEY_PARITY_ROOT``, read only; the native interpreter runs the real
    runtime inspector with ``PYTHONDONTWRITEBYTECODE=1``) for the parent of a stored reception record, in each mode:
    Node's and Python's outcome, ``numerical_runtime_sha256`` and key are equal. The parent is the first one of 64
    points: a layout of 8 to 63 electrodes is Python's alone (plan 0005 slice 8, K2)."""
    require('pydantic')
    from eeglayoutlab.jobs.library import Library
    from eeglayoutlab.jobs.runtime import native_python_path

    from .reception_support import ReceptionCases

    if not REAL_ROOT or not os.path.exists(native_python_path(REAL_ROOT)):
        pytest.skip('EEG_KEY_PARITY_ROOT with the native runtime is required to run the real inspector')
    config = py_runtime.runtime_config(REAL_ROOT, env={})
    library = Library(config.repository_root, config)
    parents = [cache['result']['request']['record_id'] for cache in _stored_receptions().values()
               if not _k_reception(library, {**cache['result']['request'], 'mode': 'single_source'})]
    if not parents:
        pytest.skip('the installation holds no 64-point reception record to take a parent from')
    cases = [{'id': kind, 'root': REAL_ROOT, 'request': reception_request(kind, parents[0])}
             for kind in RECEPTION_REQUESTS[1:]]
    node = run_reception_node(cases, tmp_path, reuse=True)['by_id']
    python = ReceptionCases(reuse=True)
    try:
        outcomes = {case['id']: python.run(case) for case in cases}
    finally:
        python.close()
    digests = set()
    for case in cases:
        assert outcomes[case['id']] == node_outcome(node[case['id']]), case['id']
        if outcomes[case['id']]['ok']:
            digests.add(jsjson.parse(outcomes[case['id']]['identity'])['numerical_runtime_sha256'])
    assert len(digests) == 1, outcomes
    print(f'\nreception v2 on {parents[0][:12]}: numerical_runtime_sha256 {digests.pop()}; ' + ', '.join(
        f'{case_id} {outcome["key"][:12] if outcome["ok"] else outcome.get("message") or outcome.get("code")}'
        for case_id, outcome in outcomes.items()))
