"""Byte-parity tests for ``evaluate``, ``search`` and ``study`` against ``webapp/scripts/eeglayoutlab.mjs``
(phase 3 slice 6; U8, U10, U11).

The comparisons with the host's recorded answers run under its identity rules (``tests/conftest.py``), where a search's
code is file paths and its worker a script. ``test_a_search_names_its_code_by_module_under_the_services_own_rules``
runs the same search under the service's own (phase 4 plan, slice 5): the import closure of the radius worker by
module name, which is how the worker reports its code too.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
from unittest import mock

import pytest
import worker_files

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.cli import run as cli_run  # noqa: E402
from eeglayoutlab.adapters.source_roi import ATLAS_PATH as ATLAS_FILE  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from service.key_parity_support import HEADS, PRIOR, SCENARIOS, SPATIAL, design_root, radius_root  # noqa: E402

from .cli_support import (  # noqa: E402
    ROOT, needs_node, run_node_cli, run_python_cli_inproc, tree_bytes,
)

FAKE_WORKER = ROOT / 'tests/cli/fake_worker.py'


def _make_fake_python(tmp_path: Path, name: str = 'fake-python') -> Path:
    wrapper = tmp_path / name
    wrapper.write_text(
        f'#!/bin/sh\n'
        f'# drop -u ($1), pass target worker script ($2) to fake_worker.py\n'
        f'shift\n'
        f'exec "{sys.executable}" -u "{FAKE_WORKER}" "$@"\n',
        encoding='utf-8',
    )
    wrapper.chmod(0o755)
    return wrapper


def _design_payload(named: bool = False) -> dict:
    grid = [[(i % 8) * 6.0, (i // 8) * 6.0, 20.0] for i in range(64)]
    out = {
        'schema': 'eeg-electrode-design/1',
        'coordinate_system': 'ernie_native_mm',
        'unit': 'mm',
        'name': 'grid-test',
        'xyz_mm': grid,
        'region_indices': [int(i >= 32) for i in range(64)],
    }
    if named:
        out['electrode_names'] = [f'Ch{i + 1}' for i in range(64)]
        out['source_metadata'] = {
            'schema': 'electrode-coordinate-source/1',
            'format': 'bids-electrodes/1',
            'electrodes_file': 'electrodes.tsv',
            'coordsystem_file': 'coordsystem.json',
            'coordinate_system': 'ernie_native_mm',
            'unit': 'mm',
            'coordinate_system_description': 'Ernie native frame in mm.',
            'region_index_base': 0,
            'region_description': 'Two regions.',
        }
    return out


def _prior_document() -> dict:
    return {
        'schema': 'eeg-data-prior/1',
        'id': 'prior-test-01',
        'regions': ['frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other'],
        'channels': [f'Ch{i + 1}' for i in range(64)],
        'fit': {'summaries': 3},
        'request': PRIOR,
    }


def _assert_cli_parity(
    args_factory,
    tmp_path: Path,
    capsys,
    *,
    mode: str = 'ok',
    expected_code: int = 0,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[dict[str, bytes], dict[str, bytes]]:
    py_out = tmp_path / f'py-{mode}-{expected_code}'
    node_out = tmp_path / f'node-{mode}-{expected_code}'
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', mode)

    py_code, py_stdout, _ = run_python_cli_inproc(args_factory(py_out), capsys)
    node_res = run_node_cli(args_factory(node_out), env={'EEG_FAKE_WORKER_MODE': mode})

    assert py_code == expected_code and node_res.returncode == expected_code, (py_code, node_res.returncode, node_res.stderr)
    assert py_stdout == node_res.stdout
    py_files = tree_bytes(py_out)
    node_files = tree_bytes(node_out)
    assert py_files == node_files
    return py_files, node_files


@needs_node
def test_evaluate_byte_parity_across_options_envelopes_priors_and_failures(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = design_root(tmp_path / 'root', table=True, scenarios=SCENARIOS, heads=HEADS)
    fake_py = _make_fake_python(tmp_path)

    bare_design = tmp_path / 'bare-design.json'
    bare_design.write_text(jsjson.stringify(_design_payload(named=False)), encoding='utf-8')

    named_design = tmp_path / 'named-design.json'
    named_design.write_text(jsjson.stringify(_design_payload(named=True)), encoding='utf-8')

    prior_path = tmp_path / 'prior.json'
    prior_path.write_text(jsjson.stringify(_prior_document()), encoding='utf-8')

    # 1. --design with electrode_names + source_metadata + robustness + spatial noise / conductivity / head / data-prior
    for tag, extra in (
        ('named-robust', ['--design', str(named_design), '--radius', '6', '--seed', '42', '--robustness', 'standard/1']),
        ('perturb-spatial', ['--design', str(bare_design), '--action', 'perturb', '--radius', '10', '--seed', '7', '--noise', 'spatial_20']),
        ('scenario', ['--design', str(bare_design), '--conductivity', 'skull_x2']),
        ('head', ['--design', str(bare_design), '--head', 'ixi002']),
        ('prior', ['--design', str(named_design), '--data-prior', str(prior_path)]),
    ):
        _assert_cli_parity(
            lambda out, ex=extra: ['evaluate', *ex, '--root', root, '--python', str(fake_py), '--out-dir', str(out)],
            tmp_path / tag,
            capsys,
            monkeypatch=monkeypatch,
        )

    # 2. Failure modes: error event, stderr-only, silent exit, invalid result -> writes request.error.json & exits 1
    for mode in ('error_event', 'stderr_only', 'silent_exit', 'invalid_result'):
        _assert_cli_parity(
            lambda out: [
                'evaluate', '--design', str(bare_design), '--root', root,
                '--python', str(fake_py), '--out-dir', str(out),
            ],
            tmp_path / f'fail-{mode}',
            capsys,
            mode=mode,
            expected_code=1,
            monkeypatch=monkeypatch,
        )

    # 3. Input mutated during worker run -> 'inputs or code changed during the calculation' in both CLIs
    root_py = design_root(tmp_path / 'mut-py', table=True)
    root_node = design_root(tmp_path / 'mut-node', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'mutate_input_during_run')
    py_mut_out, node_mut_out = tmp_path / 'mut-py-out', tmp_path / 'mut-node-out'
    p_code, _, _ = run_python_cli_inproc(
        ['evaluate', '--design', str(bare_design), '--root', root_py, '--python', str(fake_py), '--out-dir', str(py_mut_out)],
        capsys,
    )
    n_res = run_node_cli(
        ['evaluate', '--design', str(bare_design), '--root', root_node, '--python', str(fake_py), '--out-dir', str(node_mut_out)],
        env={'EEG_FAKE_WORKER_MODE': 'mutate_input_during_run'},
    )
    assert p_code == 1 and n_res.returncode == 1
    assert tree_bytes(py_mut_out) == tree_bytes(node_mut_out)
    assert b'inputs or code changed during the calculation' in tree_bytes(py_mut_out)['request.error.json']

    # Verify zero service queue/workspace/job records were written under root!
    assert not (Path(root) / 'results/v2/design_evaluation_jobs').exists()
    assert not (Path(root) / 'results/web-service').exists()


@needs_node
def test_search_byte_parity_and_off_darwin_runtime_member(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = radius_root(tmp_path / 'rad-root', table=True)
    fake_py = _make_fake_python(tmp_path)

    req1 = tmp_path / 'whole.json'
    req1.write_text(jsjson.stringify({'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}), encoding='utf-8')

    req2 = tmp_path / 'spatial.json'
    req2.write_text(
        jsjson.stringify({'region_count': 3, 'radius_mm': 25, 'mode': 'low_hair', 'noise_model': SPATIAL}),
        encoding='utf-8',
    )

    prior_path = tmp_path / 'prior.json'
    prior_path.write_text(jsjson.stringify(_prior_document()), encoding='utf-8')

    # Batch search + data prior + no_layout + code-digest mismatch
    _assert_cli_parity(
        lambda out: ['search', str(req1), str(req2), '--root', root, '--python', str(fake_py), '--out-dir', str(out)],
        tmp_path / 'batch',
        capsys,
        monkeypatch=monkeypatch,
    )
    _assert_cli_parity(
        lambda out: [
            'search', str(req1), '--data-prior', str(prior_path),
            '--root', root, '--python', str(fake_py), '--out-dir', str(out),
        ],
        tmp_path / 'prior',
        capsys,
        monkeypatch=monkeypatch,
    )
    _assert_cli_parity(
        lambda out: ['search', str(req1), '--root', root, '--python', str(fake_py), '--out-dir', str(out)],
        tmp_path / 'no-layout',
        capsys,
        mode='no_layout',
        monkeypatch=monkeypatch,
    )
    files_bad, _ = _assert_cli_parity(
        lambda out: ['search', str(req1), '--root', root, '--python', str(fake_py), '--out-dir', str(out)],
        tmp_path / 'bad-digest',
        capsys,
        mode='bad_code_digest',
        expected_code=1,
        monkeypatch=monkeypatch,
    )
    assert b'scientific code changed during the search' in files_bad['whole.error.json']
    assert not (Path(root) / 'results/v2/local_app_jobs').exists()

    # Off-darwin runtime member check (Slice 6 unit check with injected runtime_identity)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    fake_runtime = {'platform': 'linux', 'arch': 'x64', 'python_sha256': 'a' * 64}
    env = cli_run.build_environment('search', {'root': root, 'python': str(fake_py)})
    with mock.patch.object(cli_run, 'runtime_identity', return_value=fake_runtime):
        run_rec = cli_run.search_one(env, {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'})
    assert run_rec['identity']['runtime'] == fake_runtime

    # Inline CLI flags for search (--regions, --radius, --mode, --masks, --electrodes, --allocation, --objective)
    inline_out = tmp_path / 'inline-search'
    code, _, err = run_python_cli_inproc(
        [
            'search',
            '--regions', '2',
            '--radius', '30',
            '--mode', 'preset',
            '--masks', 'AL,AR',
            '--electrodes', '24',
            '--allocation', 'adaptive',
            '--objective', 'subspace_info_composite',
            '--noise', 'spatial_20',
            '--root', root,
            '--python', str(fake_py),
            '--out-dir', str(inline_out),
        ],
        capsys,
    )
    assert code == 0, err
    inline_res = jsjson.parse((inline_out / 'search.result.json').read_text(encoding='utf-8'))
    assert inline_res['request']['electrode_count'] == 24
    assert inline_res['request']['allocation_mode'] == 'adaptive'
    assert inline_res['request']['objective_mode'] == 'composite'
    assert inline_res['request']['mask_codes'] == ['AL', 'AR']
    assert len(inline_res['result']['layout']['xyzMm']) == 24

    # Mixing request files with inline flags or omitting required inline flags fails cleanly with code 2
    mix_code, _, mix_err = run_python_cli_inproc(
        ['search', str(req1), '--regions', '2', '--out-dir', str(inline_out)], capsys
    )
    assert mix_code == 2 and 'not both' in mix_err
    miss_code, _, miss_err = run_python_cli_inproc(
        ['search', '--regions', '2', '--out-dir', str(inline_out)], capsys
    )
    assert miss_code == 2 and 'inline search needs' in miss_err


def test_a_search_names_its_code_by_module_under_the_services_own_rules(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The search of the byte-parity test above, under the service's own rules: the identity's ``code`` is the radius
    worker's import closure, ``{module name: sha256}`` over the root's files; the search configuration and the two
    pointers are its ``inputs`` (with a data prior the atlas too); the worker, started as a module, reports its code
    by module name; and a reported digest that is not the identity's fails the search, as it did by file path."""
    root = radius_root(tmp_path / 'rad-root', table=True)
    fake_py = _make_fake_python(tmp_path)
    request = tmp_path / 'whole.json'
    request.write_text(jsjson.stringify({'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}),
                       encoding='utf-8')
    prior_path = tmp_path / 'prior.json'
    prior_path.write_text(jsjson.stringify(_prior_document()), encoding='utf-8')

    def search(name: str, mode: str, *options: str) -> tuple[int, Path]:
        monkeypatch.setenv('EEG_FAKE_WORKER_MODE', mode)
        out = tmp_path / name
        code, _, _ = run_python_cli_inproc(
            ['search', str(request), *options, '--root', root, '--python', str(fake_py), '--out-dir', str(out)], capsys)
        return code, out

    def digest(relative: str) -> str:
        return hashlib.sha256((Path(root) / relative).read_bytes()).hexdigest()

    code, out = search('plain', 'ok')
    assert code == 0
    record = jsjson.parse((out / 'whole.result.json').read_text(encoding='utf-8'))
    assert record['schema'] == 'eeglayoutlab-cli-run/2'  # 1.0's run file (slice 14); 0.x wrote /1
    identity = record['identity']
    files = worker_files.closure_paths('run_local_radius_compute')
    resources = worker_files.resource_paths('run_local_radius_compute')
    # No ``inputs``: the search configuration left, and the atlas of a data prior is in ``code`` (phase 4, slice 13,
    # step 3). The version in ``schema``, 1.0's (slice 14).
    assert list(identity)[:4] == ['schema', 'code', 'data', 'threads'] and list(identity['data']) == ['base']
    assert identity['schema'] == 'local-radius-queue/2'
    assert list(identity['code']) == [*files, *resources] and len(files) > 30
    assert identity['code'] == {name: digest(path) for name, path in {**files, **resources}.items()}
    assert identity['code'][f'eeglayoutlab/resources/{ATLAS_FILE}'] == digest(ATLAS_FILE)
    # The worker is the module of the root, and names its code as the identity does.
    worker = 'eeglayoutlab.workers.run_local_radius_compute'
    assert record['result']['provenance']['code_sha256'] == {worker: identity['code'][worker]}
    assert files[worker] == cli_run.radius_jobs.WORKER_SCRIPT
    # A data prior adds nothing to the identity: the atlas it weighs regions by is code of every search.
    code, out = search('prior', 'ok', '--data-prior', str(prior_path))
    assert code == 0
    with_prior = jsjson.parse((out / 'whole.result.json').read_text(encoding='utf-8'))
    assert with_prior['identity'] == identity and with_prior['key'] != record['key']
    # Another digest for the worker's module: the search fails and writes no result.
    code, out = search('bad-digest', 'bad_code_digest')
    assert code == 1 and not (out / 'whole.result.json').exists()
    assert b'scientific code changed during the search' in (out / 'whole.error.json').read_bytes()
    # One byte of a module of the closure is another key; of a file the worker does not import, the same key.
    beside = 'src/eeglayoutlab/core/metrics/b.py'
    assert files['eeglayoutlab.core.metrics.metrics'] == 'src/eeglayoutlab/core/metrics/metrics.py'
    (Path(root) / beside).write_text('changed', encoding='utf-8')
    assert beside not in files.values()
    code, out = search('unrelated', 'ok')
    assert code == 0
    assert jsjson.parse((out / 'whole.result.json').read_text(encoding='utf-8'))['key'] == record['key']
    module = Path(root) / files['eeglayoutlab.core.metrics.metrics']
    module.write_bytes(module.read_bytes() + b'#')
    code, out = search('changed', 'ok')
    assert code == 0
    changed = jsjson.parse((out / 'whole.result.json').read_text(encoding='utf-8'))
    assert changed['key'] != record['key'] and changed['identity']['data'] == identity['data']
    assert {name for name in files
            if changed['identity']['code'][name] != identity['code'][name]} == {'eeglayoutlab.core.metrics.metrics'}
    assert not (Path(root) / 'results/v2/local_app_jobs').exists()


@needs_node
def test_study_byte_parity_across_noise_seeds_displacements_heads_and_partial_failure(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = design_root(tmp_path / 'study-root', table=True, heads=HEADS)
    fake_py = _make_fake_python(tmp_path)
    design = _design_payload(named=True)

    seeds_study = tmp_path / 'seeds.json'
    seeds_study.write_text(
        jsjson.stringify({
            'protocol': 'noise_seeds',
            'title': 'Three noise seeds',
            'design': design,
            'cases': [{'seed': 41, 'radius_mm': 6}, {'seed': 42, 'radius_mm': 6}, {'seed': 43, 'radius_mm': 6}],
        }),
        encoding='utf-8',
    )

    disp_study = tmp_path / 'disp.json'
    disp_study.write_text(
        jsjson.stringify({
            'protocol': 'grid_displacements',
            'title': 'Grid displacements',
            'design': design,
            'cases': [{'seed': 10, 'radius_mm': 3}, {'seed': 11, 'radius_mm': 6}],
        }),
        encoding='utf-8',
    )

    heads_study = tmp_path / 'heads.json'
    heads_study.write_text(
        jsjson.stringify({
            'protocol': 'heads',
            'title': 'Cross-head study',
            'design': design,
            'cases': [{'head_id': HEADS[0], 'seed': 42, 'radius_mm': 6}, {'head_id': HEADS[1], 'seed': 42, 'radius_mm': 6}],
        }),
        encoding='utf-8',
    )

    for tag, path in (('seeds', seeds_study), ('disp', disp_study), ('heads', heads_study)):
        _assert_cli_parity(
            lambda out, p=path: ['study', str(p), '--root', root, '--python', str(fake_py), '--out-dir', str(out)],
            tmp_path / tag,
            capsys,
            monkeypatch=monkeypatch,
        )

    # Partial failure (seed 43 fails -> exit code 1, cases/01 and cases/02 written, study.json records failed_cases=1)
    py_files, _ = _assert_cli_parity(
        lambda out: ['study', str(seeds_study), '--root', root, '--python', str(fake_py), '--out-dir', str(out)],
        tmp_path / 'partial-fail',
        capsys,
        mode='fail_case_seed_43',
        expected_code=1,
        monkeypatch=monkeypatch,
    )
    assert sorted(py_files) == ['cases/01.result.json', 'cases/02.result.json', 'study.json']
    parsed = jsjson.parse(py_files['study.json'].decode('utf-8'))
    assert parsed['aggregation']['completed_cases'] == 2 and parsed['aggregation']['failed_cases'] == 1


def test_evaluate_scores_a_k_point_design_and_refuses_what_needs_64_points(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Plan 0005 slice 3: ``evaluate --design`` scores a 16-point design, with one electrode name per point; since
    slice 5 ``--action perturb`` runs its grid displacement, and since slice 6 ``--robustness standard/2`` its session
    robustness (``standard/1`` is the 64-point protocol and is refused)."""
    from eeglayoutlab.jobs.design_result import k_dropout_levels
    from eeglayoutlab.schemas.design_evaluation import K_ROBUSTNESS_PROTOCOL
    from eeglayoutlab.schemas.submission import names_message

    root = design_root(tmp_path / 'root', table=True)
    fake_py = _make_fake_python(tmp_path)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    xyz = [[(i % 4) * 6.0, (i // 4) * 6.0, 20.0] for i in range(16)]
    regions = [0] * 2 + [1] * 6 + [2] * 8
    bare = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
            'name': 'k16', 'xyz_mm': xyz, 'region_indices': regions}
    designs = {
        'bare': bare,
        'named': {**bare, 'electrode_names': [f'Ch{i + 1}' for i in range(16)]},
        'short-names': {**bare, 'electrode_names': [f'Ch{i + 1}' for i in range(15)]},
    }
    for tag, design in designs.items():
        (tmp_path / f'{tag}.json').write_text(jsjson.stringify(design), encoding='utf-8')

    def evaluate(tag: str, out: str, *extra: str) -> tuple[int, Path]:
        out_dir = tmp_path / out
        code, _, _ = run_python_cli_inproc([
            'evaluate', '--design', str(tmp_path / f'{tag}.json'), *extra,
            '--root', root, '--python', str(fake_py), '--out-dir', str(out_dir),
        ], capsys)
        return code, out_dir

    code, out_dir = evaluate('named', 'named-out', '--radius', '6', '--seed', '42')
    assert code == 0
    record = jsjson.parse((out_dir / 'request.result.json').read_text(encoding='utf-8'))
    assert record['service'] == 'design-evaluation'
    assert record['request']['design']['xyz_mm'] == xyz and record['request']['design']['region_indices'] == regions
    assert record['annotation'] == {'electrode_names': designs['named']['electrode_names']}
    assert record['result']['evaluated_xyz_mm'] == xyz and record['result']['trials'] == []

    code, out_dir = evaluate('bare', 'bare-out')
    assert code == 0 and 'annotation' not in jsjson.parse((out_dir / 'request.result.json').read_text(encoding='utf-8'))

    code, out_dir = evaluate('named', 'perturb-out', '--action', 'perturb', '--radius', '10')
    assert code == 0
    record = jsjson.parse((out_dir / 'request.result.json').read_text(encoding='utf-8'))
    assert (record['request']['action'], record['request']['radius_mm']) == ('perturb', 10)
    assert record['annotation'] == {'electrode_names': designs['named']['electrode_names']}
    trials = record['result']['trials']
    assert len(trials) == 4 and all(len(trial['xyz_mm']) == len(trial['candidate_bank_indices']) == 16
                                    and trial['region_indices'] == regions for trial in trials)

    code, out_dir = evaluate('named', 'standard2-out', '--robustness', 'standard/2')
    assert code == 0
    record = jsjson.parse((out_dir / 'request.result.json').read_text(encoding='utf-8'))
    assert record['request']['robustness'] == 'standard/2'
    assert record['annotation'] == {'electrode_names': designs['named']['electrode_names']}
    block = record['result']['robustness']
    assert block['protocol'] == 'standard/2' and len(block['dropout']['single']['candidate']) == 16
    assert [(level['removed'], level['reference_removed']) for level in block['dropout']['random']] == \
        list(k_dropout_levels(16)) == [(2, 8), (4, 16)]

    for tag, out, extra, message in (
        ('bare', 'robust-out', ('--robustness', 'standard/1'), K_ROBUSTNESS_PROTOCOL),
        ('short-names', 'names-out', (), names_message(16)),
    ):
        code, out_dir = evaluate(tag, out, *extra)
        assert code == 1 and not (out_dir / 'request.result.json').exists()
        assert jsjson.parse((out_dir / 'request.error.json').read_text(encoding='utf-8'))['error'] == message


def test_study_runs_a_k_point_design_in_every_protocol(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Plan 0005 slice 6: ``study`` takes a design of 8 to 63 points in each protocol, with one electrode name per
    point or, for a coordinate source without names, the nearest 10-05 labels. Node refuses these designs, so the
    outcome is checked on its own: every case is the K-point request, and grid displacements move K points."""
    from eeglayoutlab.workflows.coordinates import default_electrode_names

    root = design_root(tmp_path / 'root', table=True, heads=HEADS)
    fake_py = _make_fake_python(tmp_path)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    payload = _design_payload(named=True)
    xyz, regions = payload['xyz_mm'][:16], [i % 4 for i in range(16)]
    named = {**payload, 'xyz_mm': xyz, 'region_indices': regions, 'electrode_names': payload['electrode_names'][:16]}
    sourced = {key: value for key, value in named.items() if key != 'electrode_names'}
    cases = {'noise_seeds': [{'seed': 41, 'radius_mm': 6}, {'seed': 42, 'radius_mm': 6}],
             'grid_displacements': [{'seed': 10, 'radius_mm': 3}, {'seed': 11, 'radius_mm': 6}],
             'heads': [{'head_id': head, 'seed': 42, 'radius_mm': 6} for head in HEADS[:2]]}
    for protocol, design in (('noise_seeds', named), ('grid_displacements', named), ('heads', sourced),
                             ('noise_seeds', {**named, 'xyz_mm': xyz[:8], 'region_indices': regions[:8],
                                              'electrode_names': named['electrode_names'][:8]})):
        count = len(design['xyz_mm'])
        path = tmp_path / f'{protocol}-{count}.json'
        path.write_text(jsjson.stringify({'protocol': protocol, 'design': design, 'cases': cases[protocol]}),
                        encoding='utf-8')
        out_dir = tmp_path / f'{protocol}-{count}-out'
        code, _, _ = run_python_cli_inproc(['study', str(path), '--root', root, '--python', str(fake_py),
                                            '--out-dir', str(out_dir)], capsys)
        assert code == 0, (protocol, (out_dir / 'study.error.json').read_text(encoding='utf-8')
                           if (out_dir / 'study.error.json').exists() else None)
        study = jsjson.parse((out_dir / 'study.json').read_text(encoding='utf-8'))
        assert study['schema'] == 'eeglayoutlab-cli-study/2'  # 1.0's study file (phase 4, slice 14)
        assert study['protocol'] == protocol and study['design']['xyz_mm'] == design['xyz_mm']
        names = design.get('electrode_names') or default_electrode_names(design['xyz_mm'])
        assert len(names) == count and study['annotation']['electrode_names'] == names
        assert study['aggregation']['completed_cases'] == 2 and study['aggregation']['failed_cases'] == 0
        for index in (1, 2):
            record = jsjson.parse((out_dir / f'cases/0{index}.result.json').read_text(encoding='utf-8'))
            assert record['schema'] == 'eeglayoutlab-cli-run/2'
            result = record['result']
            assert result['request']['design']['xyz_mm'] == design['xyz_mm']
            assert len(result['evaluated_xyz_mm']) == count
            if protocol == 'grid_displacements':
                assert len(result['trials']) == 4 and all(len(trial['xyz_mm']) == count for trial in result['trials'])
            else:
                assert result['trials'] == []


@pytest.mark.parametrize('given, objective', [('min', None), ('min_field_sensitivity20', None),
                                              ('composite', 'composite'), ('subspace_info_composite', 'composite'),
                                              ('field', 'field')])
def test_each_objective_name_of_search_is_one_the_request_check_takes(given, objective):
    """``--objective`` takes the request's names and the study's (plan 0007, slice 6): ``min_field_sensitivity20``
    is the default ``min``, which the canonical request leaves out; it named ``default``, which was refused."""
    from eeglayoutlab.cli.run import search_request_from_options
    from eeglayoutlab.schemas.radius_search import normalize_request

    request = search_request_from_options({'regions': '2', 'radius': '30', 'mode': 'whole_surface',
                                           'objective': given})
    assert normalize_request(request).get('objective_mode') == objective
    with pytest.raises(ValueError):
        normalize_request(search_request_from_options({'regions': '2', 'radius': '30', 'mode': 'whole_surface',
                                                       'objective': 'default'}))
