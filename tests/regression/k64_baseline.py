"""K=64 regression baseline (plan 0005, slice 0).

Records the scores of fixed searches and evaluations before the K-channel
slices change any scientific code, so that every later slice can show its
64-channel results are unchanged. Cache keys are not compared: each slice
changes code digests, and with them the keys, by design.

The cases run through the command line against a scientific root, normally an
APFS-clone scratch root, never the author's installation::

    python tests/regression/k64_baseline.py --root SCRATCH --work DIR [--write]

Without ``--write`` the run is compared with ``k64-baseline.json`` and the
differences are printed. ``tests/regression/test_k64_baseline.py`` runs the same
comparison when ``EEG_REGRESSION_ROOT`` names the root.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import Any, Optional, Sequence

REPO = Path(__file__).resolve().parents[2]
BASELINE = Path(__file__).with_name('k64-baseline.json')
SCHEMA = 'eeglayoutlab-k64-baseline/1'
TOLERANCE = 1e-12  # relative; plan 0005: bit for bit where the code path is unchanged, 1e-12 otherwise
STANDARD64_LABELS = REPO / 'examples/01-standard64/standard64-labels.tsv'

SEARCH = ('--regions', '2', '--radius', '35', '--mode', 'preset', '--masks', 'AL,AR')
EVALUATE = ('--radius', '6', '--seed', '42')


@dataclass(frozen=True)
class Case:
    id: str
    command: str
    options: tuple[str, ...]
    design: Optional[str] = None  # 'standard64' or the id of a 64-channel search case


CASES: tuple[Case, ...] = (
    Case('search-balanced-iid', 'search', SEARCH),
    Case('search-adaptive-iid', 'search', SEARCH + ('--allocation', 'adaptive')),
    Case('search-balanced-spatial20', 'search', SEARCH + ('--noise', 'spatial_20')),
    Case('search-balanced-composite', 'search', SEARCH + ('--objective', 'composite')),
    Case('search-k8', 'search', SEARCH + ('--electrodes', '8')),
    Case('search-k16', 'search', SEARCH + ('--electrodes', '16')),
    Case('evaluate-standard64-iid', 'evaluate', EVALUATE, design='standard64'),
    Case('evaluate-search-iid', 'evaluate', EVALUATE, design='search-balanced-iid'),
    Case('evaluate-search-spatial20', 'evaluate', EVALUATE + ('--noise', 'spatial_20'), design='search-balanced-iid'),
    Case('evaluate-search-brain-background', 'evaluate', EVALUATE + ('--noise', 'brain_background'),
         design='search-balanced-iid'),
    Case('evaluate-search-skull-x2', 'evaluate', EVALUATE + ('--conductivity', 'skull_x2'),
         design='search-balanced-iid'),
    Case('evaluate-search-head-ixi002', 'evaluate', EVALUATE + ('--head', 'ixi002'), design='search-balanced-iid'),
    Case('evaluate-search-perturb', 'evaluate', EVALUATE + ('--action', 'perturb'), design='search-balanced-iid'),
    Case('evaluate-search-robustness', 'evaluate', EVALUATE + ('--robustness', 'standard/1'),
         design='search-balanced-iid'),
)


CODE_TREES = ('src', 'scripts', 'configs', 'contracts')


def _tree_digests(base: Path) -> dict[str, str]:
    import hashlib
    out: dict[str, str] = {}
    for tree in CODE_TREES:
        for path in sorted((base / tree).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                out[str(path.relative_to(base))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def code_mismatch(root: Path) -> list[str]:
    """Files of ``src``, ``scripts``, ``configs`` and ``contracts`` that differ between this checkout and
    ``root``. Workers run the root's own scripts, so a regression run is meaningful only when this is empty."""
    here, there = _tree_digests(REPO), _tree_digests(root)
    return sorted(name for name in set(here) | set(there) if here.get(name) != there.get(name))


def sync_hint(root: Path) -> str:
    trees = ' '.join(CODE_TREES)
    return f'cd {REPO} && rsync -a --delete --exclude __pycache__ {trees} {root}/'


def _cli(args: Sequence[str]) -> None:
    env = {**os.environ}
    src = str(REPO / 'src')
    env['PYTHONPATH'] = f"{src}:{env['PYTHONPATH']}" if env.get('PYTHONPATH') else src
    done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.cli.main', *args], cwd=REPO, env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"eeglayoutlab {' '.join(args)} failed ({done.returncode}):\n{done.stderr}{done.stdout}")


def _only_result(directory: Path) -> dict[str, Any]:
    files = sorted(directory.glob('*.result.json'))
    if len(files) != 1:
        raise RuntimeError(f'expected one result in {directory}, found {len(files)}')
    return json.loads(files[0].read_text(encoding='utf-8'))


def _numbers(value: Any) -> Any:
    """Keep the scalar and list content of a result section; drop coordinate arrays of perturbed trials."""
    if isinstance(value, dict):
        return {key: _numbers(item) for key, item in value.items() if key != 'xyz_mm'}
    if isinstance(value, list):
        return [_numbers(item) for item in value]
    return value


def scores(case: Case, run: dict[str, Any]) -> dict[str, Any]:
    result = run['result']
    if result.get('status') != 'completed':
        raise RuntimeError(f'{case.id}: status {result.get("status")!r}')
    if case.command == 'search':
        layout = result['layout']
        return {
            'metrics': _numbers(result['metrics']),
            'geometry': _numbers(result['geometry']),
            'candidate_bank_indices': layout['candidateBankIndices'],
            'region_indices': layout['regionIndices'],
            'search_seed': result['provenance']['search_seed'],
        }
    out = {
        'nominal': _numbers(result['nominal']),
        'projection_max_mm': result['projection_max_mm'],
        'evaluated_xyz_mm': result['evaluated_xyz_mm'],
        'trials': _numbers(result['trials']),
        'noise_model': result['provenance'].get('noise_model'),
    }
    if 'robustness' in result:
        out['robustness'] = _numbers(result['robustness'])
    return out


def run_cases(root: Path, work: Path, cases: Sequence[Case] = CASES) -> dict[str, dict[str, Any]]:
    """Run every case on ``root`` (searches first, since evaluations use their designs)."""
    work.mkdir(parents=True, exist_ok=True)
    designs: dict[str, Path] = {}
    captured: dict[str, dict[str, Any]] = {}

    def design(name: str) -> Path:
        if name not in designs:
            source = STANDARD64_LABELS if name == 'standard64' else work / name / 'search.result.json'
            target = work / f'{name}.design.json'
            _cli(['design', str(source), '--out', str(target)])
            designs[name] = target
        return designs[name]

    for case in sorted(cases, key=lambda c: c.command != 'search'):
        out_dir = work / case.id
        out_dir.mkdir(parents=True, exist_ok=True)
        for stale in out_dir.glob('*.result.json'):
            stale.unlink()
        args = [case.command]
        if case.design:
            args += ['--design', str(design(case.design))]
        args += [*case.options, '--root', str(root), '--out-dir', str(out_dir)]
        _cli(args)
        captured[case.id] = scores(case, _only_result(out_dir))
    return {case.id: captured[case.id] for case in cases}


def differences(expected: Any, actual: Any, path: str = '', tolerance: float = TOLERANCE) -> list[str]:
    """Every place where ``actual`` departs from ``expected``: integers, strings and shapes exactly,
    other numbers within ``tolerance`` relative to ``max(1, |expected|)``."""
    if isinstance(expected, bool) or isinstance(actual, bool) or expected is None or actual is None:
        return [] if expected == actual and type(expected) is type(actual) else [f'{path}: {expected!r} != {actual!r}']
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if isinstance(expected, int) and isinstance(actual, int):
            return [] if expected == actual else [f'{path}: {expected} != {actual}']
        if math.isfinite(expected) and math.isfinite(actual) \
                and abs(expected - actual) <= tolerance * max(1.0, abs(expected)):
            return []
        return [] if expected == actual else [f'{path}: {expected!r} != {actual!r}']
    if isinstance(expected, dict) and isinstance(actual, dict):
        out = [f'{path}.{key}: missing' for key in expected if key not in actual]
        out += [f'{path}.{key}: unexpected' for key in actual if key not in expected]
        for key in expected:
            if key in actual:
                out += differences(expected[key], actual[key], f'{path}.{key}', tolerance)
        return out
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f'{path}: length {len(expected)} != {len(actual)}']
        out: list[str] = []
        for index, (left, right) in enumerate(zip(expected, actual)):
            out += differences(left, right, f'{path}[{index}]', tolerance)
        return out
    return [] if expected == actual else [f'{path}: {expected!r} != {actual!r}']


def load_baseline(path: Path = BASELINE) -> dict[str, Any]:
    baseline = json.loads(path.read_text(encoding='utf-8'))
    if baseline.get('schema') != SCHEMA:
        raise ValueError(f'{path}: schema {baseline.get("schema")!r}, expected {SCHEMA!r}')
    return baseline


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--root', required=True, type=Path, help='scientific root (a scratch clone)')
    parser.add_argument('--work', required=True, type=Path, help='directory for designs and run outputs')
    parser.add_argument('--write', action='store_true', help='write k64-baseline.json instead of comparing')
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if root == REPO.resolve():
        parser.error('run the baseline on a scratch root, not on this checkout')
    mismatch = code_mismatch(root)
    if mismatch:
        listed = '\n  '.join(mismatch[:10])
        parser.error(f'{len(mismatch)} code files differ from this checkout, for example:\n  {listed}\n'
                     f'Update the scratch root first:\n  {sync_hint(root)}')
    captured = run_cases(root, args.work.resolve())
    if args.write:
        sys.path.insert(0, str(REPO / 'src'))
        from eeglayoutlab.data.store import code_version
        document = {
            'schema': SCHEMA,
            'tolerance': TOLERANCE,
            'captured_with': {'eeglayoutlab': code_version(), 'platform': f'{platform.system()} {platform.machine()}'},
            'cases': {case.id: {'command': case.command, 'options': list(case.options),
                                'design': case.design} for case in CASES},
            'scores': captured,
        }
        BASELINE.write_text(json.dumps(document, indent=1) + '\n', encoding='utf-8')
        print(f'wrote {BASELINE} ({len(captured)} cases)')
        return 0
    baseline = load_baseline()
    failed = 0
    for case_id, actual in captured.items():
        found = differences(baseline['scores'].get(case_id), actual, case_id, baseline['tolerance'])
        failed += bool(found)
        print(f"{'FAIL' if found else 'ok  '} {case_id}")
        for line in found[:20]:
            print(f'     {line}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
