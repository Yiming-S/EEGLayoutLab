"""Tests for ``eeglayoutlab examples run`` in both checkout and installed forms (phase 3 slice 7; U14)."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.schemas import jsjson  # noqa: E402
from service.installed_support import (  # noqa: E402
    MAIN, environment, fake_prefix, fill_store, root_resource, tree_state,
)
from service.key_parity_support import radius_root  # noqa: E402

from .cli_support import ROOT, run_python_cli_inproc  # noqa: E402

FAKE_WORKER = ROOT / 'tests/cli/fake_worker.py'


def _make_fake_python(tmp_path: Path) -> Path:
    wrapper = tmp_path / 'fake-python'
    wrapper.write_text(
        f'#!/bin/sh\n'
        f'shift\n'
        f'exec "{sys.executable}" -u "{FAKE_WORKER}" "$@"\n',
        encoding='utf-8',
    )
    wrapper.chmod(0o755)
    return wrapper


def _examples_root(tmp_path: Path, *, with_heads: bool = True) -> Path:
    heads = ()
    if with_heads:
        heads_spec = jsjson.parse((ROOT / 'examples/03-cross-head/heads.json').read_text(encoding='utf-8'))
        heads = tuple(entry['head_id'] for entry in heads_spec['cases'])
    root = Path(radius_root(tmp_path / 'ex-root', table=True, heads=heads))
    shutil.copytree(ROOT / 'examples', root / 'examples', ignore=shutil.ignore_patterns('outputs'))
    # Copy Ernie mapping JSON used by design & export (U13).
    mapping_dst = root / 'webapp/public/data/ernie-mni-mapping.json'
    mapping_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / 'webapp/public/data/ernie-mni-mapping.json', mapping_dst)
    return root


def test_examples_run_matches_expected_handles_skip_missing_heads_drift_and_update(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_py = _make_fake_python(tmp_path)
    full_root = _examples_root(tmp_path / 'full', with_heads=True)
    out_all = tmp_path / 'out-all'

    # 1. All 4 examples match expected.json within 1e-6 -> exit 0
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'examples_expected')
    code, out, _ = run_python_cli_inproc(
        ['examples', 'run', '--root', str(full_root), '--out-dir', str(out_all), '--python', str(fake_py)],
        capsys,
    )
    assert code == 0, out
    assert 'All scores of 4 of 4 examples match expected.json within 0.000001.' in out
    assert (out_all / '01-standard64/files/layout.svg').is_file()
    assert (out_all / '02-compact-search/files/layout.svg').is_file()
    assert (out_all / '03-cross-head/study.json').is_file()
    # Example 4 (plan 0005 slice 16): an 8-electrode search, its BIDS and SVG files, and standard/2 robustness.
    assert (out_all / '04-eight-channel/files/layout.svg').is_file()
    assert (out_all / '04-eight-channel/files/electrodes.tsv').is_file()
    evaluated = jsjson.parse((out_all / '04-eight-channel/request.result.json').read_text(encoding='utf-8'))
    assert evaluated['request']['robustness'] == 'standard/2' and len(evaluated['request']['design']['xyz_mm']) == 8

    # 2. Score drift > 1e-6 -> exit 1 with differences reported
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'examples_drift')
    code, out, _ = run_python_cli_inproc(
        ['examples', 'run', '--root', str(full_root), '--out-dir', str(tmp_path / 'out-drift'), '--python', str(fake_py)],
        capsys,
    )
    assert code == 1 and 'differences:' in out

    # 3. Missing head packages: fails without --skip-cross-head, succeeds with --skip-cross-head
    no_heads_root = _examples_root(tmp_path / 'no-heads', with_heads=False)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'examples_expected')
    code, out, _ = run_python_cli_inproc(
        ['examples', 'run', '--root', str(no_heads_root), '--out-dir', str(tmp_path / 'out-missing'), '--python', str(fake_py)],
        capsys,
    )
    assert code == 1
    assert 'head packages without a published table: ernie_xh' in out
    assert '03-cross-head: not run' in out

    code, out, _ = run_python_cli_inproc(
        [
            'examples', 'run', '--root', str(no_heads_root), '--out-dir', str(tmp_path / 'out-skip'),
            '--skip-cross-head', '--python', str(fake_py),
        ],
        capsys,
    )
    assert code == 0
    assert 'All scores of 3 of 4 examples match expected.json within 0.000001. Not compared: 03-cross-head.' in out

    # 4. --update-expected refuses when --skip-cross-head leaves out an example, writes expected.json when all 4 run
    code, _, err = run_python_cli_inproc(
        [
            'examples', 'run', '--root', str(full_root), '--out-dir', str(tmp_path / 'out-upd-skip'),
            '--skip-cross-head', '--update-expected', '--python', str(fake_py),
        ],
        capsys,
    )
    assert code == 1 and '--update-expected needs every example' in err

    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'examples_drift')
    code, out, _ = run_python_cli_inproc(
        [
            'examples', 'run', '--root', str(full_root), '--out-dir', str(tmp_path / 'out-upd'),
            '--update-expected', '--python', str(fake_py),
        ],
        capsys,
    )
    assert code == 0 and f'wrote {full_root / "examples/expected.json"}' in out
    rewritten = jsjson.parse((full_root / 'examples/expected.json').read_text(encoding='utf-8'))['scores']
    assert list(rewritten) == ['01-standard64', '02-compact-search', '03-cross-head', '04-eight-channel']
    assert sorted(rewritten['04-eight-channel']['robustness']) == [
        'impedance_log_sd_0.5_median', 'impedance_log_sd_1_median', 'random_removed_1_median',
        'random_removed_2_median', 'single_removal_minimum']


def test_a_step_that_fails_once_the_examples_began_exits_1(tmp_path: Path, capsys, monkeypatch) -> None:
    """Plan 0007, S4: a step that fails is a failure once the examples began (exit 1, as a score that differs or an
    example that did not run), not a refusal (exit 2, which Node's ``run-examples.mjs`` gave it)."""
    fake_py = _make_fake_python(tmp_path)
    root = _examples_root(tmp_path / 'root', with_heads=False)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'error_event')
    code, out, err = run_python_cli_inproc(
        ['examples', 'run', '--root', str(root), '--out-dir', str(tmp_path / 'out'), '--skip-cross-head',
         '--python', str(fake_py)],
        capsys,
    )
    assert code == 1, err
    assert err.endswith('error: command failed: evaluate\n')
    assert '$ eeglayoutlab evaluate' in out


def test_examples_run_in_installed_form_uses_cwd_default_and_refuses_root_or_update(tmp_path: Path) -> None:
    """The installed form (phase 4, slice 13, step 4: no scientific root) reads the examples among the package's
    resources and the data in the store, writes to ``./eeglayoutlab-examples``, refuses an output directory in P and
    ``--update-expected``, and leaves P as it was."""
    fake_py = _make_fake_python(tmp_path)
    prefix = fake_prefix(tmp_path / 'P')
    # The synthetic data of examples 1, 2 and 4 in a store, and its configurations among P's resources.
    synth = _examples_root(tmp_path / 'synth', with_heads=False)
    store = fill_store(synth, tmp_path / 'store')
    for rel in ('configs/ernie_fem_point_pilot.json', 'configs/single_head_optimization.json'):
        shutil.copyfile(synth / rel, root_resource(prefix.root, rel))

    work_cwd = tmp_path / 'user-cwd'
    work_cwd.mkdir()
    env = environment(EEG_FAKE_WORKER_MODE='examples_expected', EEGLAYOUTLAB_DATA_DIR=str(store))
    before = tree_state(prefix.path)

    # Refuses --update-expected in installed form (exit 2)
    res_upd = prefix.run(MAIN, 'examples', 'run', '--update-expected', cwd=work_cwd, env=env)
    assert res_upd.returncode == 2 and 'only available in a source checkout' in res_upd.stderr

    # Refuses an --out-dir in P, which holds the root, the package's resources (exit 2)
    for inside in (prefix.root / 'examples/outputs', prefix.path / 'outputs'):
        res_inside = prefix.run(MAIN, 'examples', 'run', '--out-dir', str(inside), cwd=work_cwd, env=env)
        assert res_inside.returncode == 2, res_inside.stderr
        assert (f'is inside {os.path.realpath(prefix.path)}, which the installed application only reads'
                in res_inside.stderr)

    # Default --out-dir in installed form writes to <cwd>/eeglayoutlab-examples and leaves P untouched!
    res_ok = prefix.run(
        MAIN, 'examples', 'run', '--skip-cross-head', '--python', str(fake_py), cwd=work_cwd, env=env
    )
    assert res_ok.returncode == 0, res_ok.stderr + '\n' + res_ok.stdout
    assert (work_cwd / 'eeglayoutlab-examples/01-standard64/request.result.json').is_file()
    assert (work_cwd / 'eeglayoutlab-examples/02-compact-search/request.result.json').is_file()
    assert (work_cwd / 'eeglayoutlab-examples/04-eight-channel/request.result.json').is_file()
    assert tree_state(prefix.path) == before
