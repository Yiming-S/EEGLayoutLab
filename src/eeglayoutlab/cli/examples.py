"""``eeglayoutlab examples run [--root DIR] [--out-dir DIR] [--skip-cross-head] [--update-expected]``
(``examples/run-examples.mjs``, phase 3 slice 7; decision U14).

Runs the 18 reproducible example steps in process and compares their 39 scores against ``R/examples/expected.json``
within ``1e-6``. ``--skip-cross-head`` leaves out example 3 only; example 4 (plan 0005 slice 16) needs only ``base``.
In a checkout the default output directory is ``R/examples/outputs``; in the installed form it is
``./eeglayoutlab-examples`` and any ``--out-dir`` inside the environment P, which holds the root (phase 4, slice 13,
step 4: the package's resources), or ``--update-expected`` is refused with exit 2. Without a checkout and with a root
given by hand, an ``--out-dir`` inside that root is refused.

Exit status (plan 0007, S4): 0 when every score is within its tolerance; 1 once the examples began, when a score
differs, an example did not run or a step failed; 2 when the run is refused before any example runs.

In a checkout the inputs and ``expected.json`` are read in ``R/examples``, where ``--update-expected`` writes; without
one they are resources of the package (``adapters.resources``, phase 4, slice 13, step 4), copies of the checkout's.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import Any, Optional, Sequence

from ..adapters import resources
from ..jobs import data_packages, nodepath
from ..jobs.runtime import checkout_root, installed_environment, installed_form, repository_root
from ..schemas import jsjson
from . import science as science_cli

__all__ = ['TOLERANCE', 'EXPECTED_SCHEMA', 'run_examples_cli', 'run_examples']

TOLERANCE = 1e-6
EXPECTED_SCHEMA = 'eeglayoutlab-examples-expected/1'
_EVALUATION_KEYS = ('field_relative', 'sensitivity_tail', 'localization_relative', 'median_mm', 'p90_mm')
_SEARCH_KEYS = ('field_relative', 'sensitivity_tail', 'localization_relative', 'conditional_global')


def _error_exit(message: str, status: int = 2) -> int:
    """``error: message`` and exit ``status``: 2 when the run is refused before any example runs, 1 when a step
    fails once they run (plan 0007, S4)."""
    sys.stderr.write(f'error: {message}\n')
    sys.stderr.flush()
    return status


def _pick(mapping: dict[str, Any], keys: Sequence[str]) -> dict[str, Any]:
    return {key: mapping.get(key) for key in keys}


def _evaluation_scores(path: str) -> dict[str, Any]:
    nominal = science_cli.read_json(path)['result']['nominal']
    return _pick(nominal, _EVALUATION_KEYS)


def _robustness_scores(path: str) -> dict[str, Any]:
    """Example 4's session-robustness scores (``standard/2``): the worst single removal, the medians of the two
    random-removal levels (found by ``removed``) and of the two impedance levels (found by ``log_sd``). Re-placement
    needs the scalp-node table, so it is not compared (only ``base`` is needed); the result file keeps it."""
    robustness = science_cli.read_json(path)['result'].get('robustness')
    if not isinstance(robustness, dict) or robustness.get('protocol') != 'standard/2':
        raise RuntimeError(f'{path} has no standard/2 robustness block')

    def median(levels: Any, field: str, value: float, what: str) -> Any:
        for level in levels if isinstance(levels, list) else []:
            if isinstance(level, dict) and level.get(field) == value:
                return level['candidate']['median']
        raise RuntimeError(f'{path}: the robustness block has no {what}')

    dropout = robustness['dropout']
    return {
        'single_removal_minimum': min(dropout['single']['candidate']),
        'random_removed_1_median': median(dropout['random'], 'removed', 1, 'random removal of 1 electrode'),
        'random_removed_2_median': median(dropout['random'], 'removed', 2, 'random removal of 2 electrodes'),
        'impedance_log_sd_0.5_median': median(robustness['impedance'], 'log_sd', 0.5, 'impedance level log SD 0.5'),
        'impedance_log_sd_1_median': median(robustness['impedance'], 'log_sd', 1, 'impedance level log SD 1'),
    }


def _inside_root(candidate: str, root: str) -> bool:
    real_candidate = os.path.realpath(candidate)
    real_root = os.path.realpath(root)
    return real_candidate == real_root or real_candidate.startswith(real_root + os.sep)


def _fmt_value(value: Any) -> str:
    if jsjson.is_number(value):
        return jsjson.number_to_string(jsjson.to_number(value))
    if value is None:
        return 'undefined'
    return str(value)


def run_examples(
    *,
    explicit_root: Optional[str] = None,
    explicit_out_dir: Optional[str] = None,
    python_override: Optional[str] = None,
    skip_cross_head: bool = False,
    update_expected: bool = False,
) -> int:
    try:
        root = repository_root(nodepath.resolve(explicit_root) if explicit_root else None)
    except ValueError as error:
        return _error_exit(str(error))

    in_checkout = checkout_root() is not None and not installed_form(root)
    if update_expected and not in_checkout:
        return _error_exit('--update-expected is only available in a source checkout')

    # The checkout's own files in a checkout, which --update-expected rewrites; else the package's copies.
    examples_dir = nodepath.join(root if in_checkout else resources.base(root), 'examples')
    if not os.path.isdir(examples_dir):
        return _error_exit(f'{examples_dir} does not exist')

    def example(name: str) -> str:
        """The input or score file ``name`` of ``examples/``: the checkout's, else the package's resource."""
        return nodepath.join(examples_dir, name) if in_checkout else resources.path(f'examples/{name}', root)

    if explicit_out_dir:
        out_dir = nodepath.resolve(explicit_out_dir)
    elif in_checkout:
        out_dir = nodepath.join(examples_dir, 'outputs')
    else:
        out_dir = nodepath.resolve('eeglayoutlab-examples')

    # The installed form writes nothing in P, which holds its root (phase 4, slice 13, step 4).
    guarded = installed_environment(root) or root
    if not in_checkout and _inside_root(out_dir, guarded):
        return _error_exit(
            f'output directory {out_dir} is inside {os.path.realpath(guarded)}, which the installed application '
            'only reads; choose an --out-dir outside it'
        )

    def ex(name: str) -> str:
        return nodepath.join(out_dir, name)

    def run_step(*parameters: str) -> None:
        cmd = list(parameters)
        cmd.extend(['--root', root])
        if python_override and parameters[0] in ('evaluate', 'search', 'study'):
            cmd.extend(['--python', python_override])
        print(f"$ eeglayoutlab {' '.join(cmd)}", flush=True)
        status = science_cli.run_science(cmd)
        if status == 130:  # the step was interrupted (Ctrl+C) and said so: the run ends with it (T41)
            raise _Interrupted
        if status != 0:
            raise RuntimeError(f'command failed: {parameters[0]}')

    try:
        scores: dict[str, Any] = {}

        # 1. Standard 64-electrode reference from its 10-05 names: exports and nominal evaluation.
        ex1 = ex('01-standard64')
        design1 = nodepath.join(ex1, 'design.json')
        run_step(
            'design', example('01-standard64/standard64-labels.tsv'),
            '--name', 'standard64', '--out', design1,
        )
        for fmt in ('bids', 'mne', 'eeglab', 'svg'):
            run_step('export', design1, '--format', fmt, '--out-dir', nodepath.join(ex1, 'files'))
        run_step('evaluate', '--design', design1, '--radius', '6', '--seed', '42', '--out-dir', ex1)
        scores['01-standard64'] = _evaluation_scores(nodepath.join(ex1, 'request.result.json'))

        # 2. Compact two-region layout from a radius search, then evaluated as fixed coordinates.
        ex2 = ex('02-compact-search')
        search_result_path = nodepath.join(ex2, 'search.result.json')
        design2 = nodepath.join(ex2, 'design.json')
        run_step('search', example('02-compact-search/search.json'), '--out-dir', ex2)
        search_res = science_cli.read_json(search_result_path)['result']
        run_step('design', search_result_path, '--name', 'compact 2 regions 30 mm', '--out', design2)
        run_step('export', design2, '--format', 'svg', '--out-dir', nodepath.join(ex2, 'files'))
        run_step('evaluate', '--design', design2, '--radius', '6', '--seed', '42', '--out-dir', ex2)
        scores['02-compact-search'] = {
            'search': {
                **_pick(search_res['metrics'], _SEARCH_KEYS),
                'union_area_cm2': search_res['geometry']['union_area_cm2'],
            },
            'evaluation': _evaluation_scores(nodepath.join(ex2, 'request.result.json')),
        }

        # 3. Same compact layout across eleven heads (one shared noise seed).
        heads = science_cli.read_json(example('03-cross-head/heads.json'))
        missing = [
            entry['head_id']
            for entry in heads['cases']
            if not os.path.exists(data_packages.path(root, f"results/v2/heads/{entry['head_id']}/table.json"))
        ]
        not_run: dict[str, str] = {}
        if skip_cross_head:
            not_run['03-cross-head'] = 'skipped with --skip-cross-head'
        elif missing:
            not_run['03-cross-head'] = f"head packages without a published table: {', '.join(missing)}"

        if '03-cross-head' in not_run:
            print(f"\nExample 3 not run: {not_run['03-cross-head']}", flush=True)
        else:
            ex3 = ex('03-cross-head')
            study_file = nodepath.join(ex3, 'study-input.json')
            Path(ex3).mkdir(parents=True, exist_ok=True)
            Path(study_file).write_text(
                jsjson.stringify({**heads, 'design': science_cli.read_json(design2)}, indent=2) + '\n',
                encoding='utf-8',
            )
            run_step('study', study_file, '--out-dir', ex3)
            aggregation = science_cli.read_json(nodepath.join(ex3, 'study.json'))['aggregation']
            group = aggregation['groups'][0]
            scores['03-cross-head'] = {
                'completed_cases': aggregation['completed_cases'],
                'field_relative': group['nominal']['field_relative'],
                'localization_relative': group['nominal']['localization_relative'],
            }

        # 4. Eight electrodes in two ear regions: search, design, files, and evaluation with session robustness
        # (standard/2). It needs only base, so it also runs under --skip-cross-head.
        ex4 = ex('04-eight-channel')
        search4_path = nodepath.join(ex4, 'search.result.json')
        design4 = nodepath.join(ex4, 'design.json')
        run_step('search', example('04-eight-channel/search.json'), '--out-dir', ex4)
        search4 = science_cli.read_json(search4_path)['result']
        run_step('design', search4_path, '--name', 'compact 8 electrodes 35 mm', '--out', design4)
        for fmt in ('bids', 'svg'):
            run_step('export', design4, '--format', fmt, '--out-dir', nodepath.join(ex4, 'files'))
        run_step('evaluate', '--design', design4, '--radius', '6', '--seed', '42', '--robustness', 'standard/2',
                 '--out-dir', ex4)
        result4 = nodepath.join(ex4, 'request.result.json')
        scores['04-eight-channel'] = {
            'search': {
                **_pick(search4['metrics'], _SEARCH_KEYS),
                'union_area_cm2': search4['geometry']['union_area_cm2'],
            },
            'evaluation': _evaluation_scores(result4),
            'robustness': _robustness_scores(result4),
        }
    except _Interrupted:
        return 130
    except Exception as error:  # noqa: BLE001 - a step that failed once the examples began: exit status 1
        return _error_exit(str(error), 1)

    expected_path = example('expected.json')
    if update_expected and not_run:
        sys.stderr.write(f"\n--update-expected needs every example; not run: {', '.join(not_run)}\n")
        sys.stderr.flush()
        return 1
    if update_expected:
        Path(expected_path).write_text(
            jsjson.stringify(
                {'schema': EXPECTED_SCHEMA, 'tolerance': TOLERANCE, 'scores': scores},
                indent=2,
            ) + '\n',
            encoding='utf-8',
        )
        print(f'\nwrote {expected_path}', flush=True)
        if os.path.realpath(root) == checkout_root():
            # The package's copy is held equal to it (phase 4, slice 13, step 4).
            print('Copy it into the package: python -m eeglayoutlab.adapters.resources --write', flush=True)
        return 0

    expected = science_cli.read_json(expected_path)['scores']
    differences: list[str] = []

    def compare(want: Any, got: Any, path: str) -> None:
        if jsjson.is_number(want):
            want_f = jsjson.to_number(want)
            if not jsjson.is_number(got) or abs(want_f - jsjson.to_number(got)) > TOLERANCE:
                differences.append(f'{path}: expected {_fmt_value(want)}, got {_fmt_value(got)}')
        elif isinstance(want, dict):
            for key in want:
                sub = got.get(key) if isinstance(got, dict) else None
                compare(want[key], sub, f'{path}.{key}')

    skipped: list[str] = []
    for name in expected:
        if name in scores:
            compare(expected[name], scores[name], name)
        elif name in not_run and skip_cross_head:
            skipped.append(name)
        else:
            differences.append(f"{name}: not run ({not_run.get(name, 'no scores')})")

    compared = len(expected) - len(skipped)
    tol_str = jsjson.number_to_string(TOLERANCE)
    if differences:
        print(f'\n{len(differences)} differences:\n' + '\n'.join(differences), flush=True)
        return 1
    suffix = f" Not compared: {', '.join(skipped)}." if skipped else ''
    print(f'\nAll scores of {compared} of {len(expected)} examples match expected.json within {tol_str}.{suffix}',
          flush=True)
    return 0


class _Interrupted(Exception):
    """A step interrupted by Ctrl+C, which printed ``interrupted`` and returned 130: the examples end with 130."""


def run_examples_cli(args: argparse.Namespace) -> int:
    return run_examples(
        explicit_root=args.root,
        explicit_out_dir=args.out_dir,
        python_override=getattr(args, 'python', None),
        skip_cross_head=bool(args.skip_cross_head),
        update_expected=bool(args.update_expected),
    )
