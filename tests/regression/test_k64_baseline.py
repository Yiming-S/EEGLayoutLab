"""The 64-channel scores stay as recorded before the K-channel slices (plan 0005, slice 0).

The file checks always run. The comparison reruns every case through the command line, expects the recorded
numbers within a relative 1e-12 (integers, strings and shapes exactly) and needs a scientific
root with the native runtime and the heads: set ``EEG_REGRESSION_ROOT`` to a scratch clone whose code matches
this checkout (``python tests/regression/k64_baseline.py`` prints the command that updates it). The cases take
about a minute and a half, ``eeglayoutlab examples run`` another half minute. The baseline was captured on
macOS arm64 with the bundled runtime; another platform's linear algebra may differ beyond the tolerance.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from .k64_baseline import BASELINE, CASES, REPO, SCHEMA, code_mismatch, differences, load_baseline, run_cases, sync_hint

REGRESSION_ROOT = os.environ.get('EEG_REGRESSION_ROOT')


def test_baseline_records_every_case_as_defined():
    baseline = load_baseline(BASELINE)
    assert baseline['schema'] == SCHEMA and baseline['tolerance'] == 1e-12
    assert list(baseline['scores']) == [case.id for case in CASES]
    assert baseline['cases'] == {case.id: {'command': case.command, 'options': list(case.options),
                                           'design': case.design} for case in CASES}
    for case in CASES:
        recorded = baseline['scores'][case.id]
        if case.command == 'search':
            count = int(dict(zip(case.options[::2], case.options[1::2])).get('--electrodes', 64))
            assert len(recorded['candidate_bank_indices']) == count == len(recorded['region_indices'])
        else:
            assert len(recorded['evaluated_xyz_mm']) == 64


def test_differences_compare_numbers_within_tolerance_and_the_rest_exactly():
    assert differences({'a': 0.5, 'n': [1, 2]}, {'a': 0.5 + 5e-13, 'n': [1, 2]}) == []
    assert differences({'a': 0.5}, {'a': 0.5 + 2e-12}, 'x') == ['x.a: 0.5 != 0.500000000002']
    assert differences({'a': 1000.0}, {'a': 1000.0 + 5e-10}, 'x') == []  # relative to |expected|
    assert differences({'n': [1, 2]}, {'n': [1, 3]}, 'x') == ['x.n[1]: 2 != 3']
    assert differences({'n': [1, 2]}, {'n': [1]}, 'x') == ['x.n: length 2 != 1']
    assert differences({'a': 1}, {'b': 1}, 'x') == ['x.a: missing', 'x.b: unexpected']
    assert differences({'m': 'iid'}, {'m': 'spatial'}, 'x') == ["x.m: 'iid' != 'spatial'"]
    assert differences({'f': True}, {'f': 1}, 'x') == ['x.f: True != 1']
    assert differences(None, {'a': 1}, 'x') == ["x: None != {'a': 1}"]


def test_code_mismatch_names_files_that_differ(tmp_path):
    for tree in ('src', 'scripts', 'configs', 'contracts'):
        (tmp_path / tree).mkdir()
    (tmp_path / 'src/extra.py').write_text('x = 1\n', encoding='utf-8')
    mismatch = code_mismatch(tmp_path)
    assert 'src/extra.py' in mismatch and 'scripts/design_evaluation.py' in mismatch
    assert 'rsync -a --delete' in sync_hint(tmp_path)


@pytest.fixture(scope='module')
def captured(tmp_path_factory):
    root = Path(REGRESSION_ROOT).resolve()
    assert root != REPO.resolve(), 'run the regression on a scratch root, not on this checkout'
    mismatch = code_mismatch(root)
    assert not mismatch, f'{len(mismatch)} code files differ from this checkout; update the root:\n{sync_hint(root)}'
    return run_cases(root, tmp_path_factory.mktemp('k64'))


@pytest.mark.parametrize('case_id', [case.id for case in CASES])
@pytest.mark.native_runtime
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_case_matches_the_baseline(captured, case_id):
    baseline = load_baseline(BASELINE)
    found = differences(baseline['scores'][case_id], captured[case_id], case_id, baseline['tolerance'])
    assert not found, '\n'.join(found[:40])


@pytest.mark.native_runtime
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_examples_match_expected(tmp_path):
    env = {**os.environ}
    env['PYTHONPATH'] = f"{REPO / 'src'}:{env['PYTHONPATH']}" if env.get('PYTHONPATH') else str(REPO / 'src')
    done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.cli.main', 'examples', 'run', '--root',
                           str(Path(REGRESSION_ROOT).resolve()), '--out-dir', str(tmp_path)],
                          cwd=REPO, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
