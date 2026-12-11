"""The numbers of the last 0.x, exactly (phase 4 plan, slice 0 and rule 1).

Phase 4 starts the workers another way, moves them into another package and changes what a cache key is made of.
None of that may change a number. This runner repeats every case of ``k64_baseline.py`` (searches, evaluations, the
electrode editor, signal simulation v1 and v2, through the command line and the root's workers as the service runs
them) and the request kinds that file does not have:

- a search under the field objective, and two at decimal minimum spacings on either side of a layout's own spacing;
- a search on another head, and a joint search over two heads;
- a data prior in a search and in an evaluation;
- the four examples (``eeglayoutlab examples run``), which check their 39 scores within 1e-6 themselves: here every
  number their results hold is compared exactly, and the third, an evaluation of one layout on eleven heads, is a
  study as a whole (its aggregation, each case's summary and each case's result);
- a data prior fitted from three covariance summaries (``prior-summaries/``, made by ``make_prior_summaries.py``): the
  whole file the fit writes, whose numbers it rounds to four to six digits.

``phase4-baseline.json`` keeps the scores of the tree before phase 4 changes a worker. A later run must give the same
numbers bit for bit: the comparison uses ``k64_baseline.differences`` with tolerance 0. Keys, code digests and
timings are not in the scores, since every slice changes them.

    python tests/regression/phase4_baseline.py --root SCRATCH --work DIR [--write]

The root is a scratch clone whose code equals this checkout (``k64_baseline.sync_hint``), never the author's
installation. Without ``--write`` the run is compared with the file. The cases of ``k64_baseline.py`` take about four
minutes, the others about as long again, the examples under a minute. The file was captured on macOS arm64; another platform's linear algebra
gives other bits, so the Linux half of rule 1 needs its own file (decision F6).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import shutil
import sys
from typing import Any, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import k64_baseline as kb  # noqa: E402

BASELINE = Path(__file__).with_name('phase4-baseline.json')
SCHEMA = 'eeglayoutlab-phase4-baseline/3'  # /2: with the examples; /3: with the data-prior fit
K16 = kb.SEARCH + ('--electrodes', '16')
OTHER_HEAD = 'ixi002'
# The occipital scenario preset as the file the interface exports (``exportScenarioDataPriorJson``).
PRIOR = {
    'schema': 'eeg-data-prior/1',
    'id': 'scenario-0.645_0.6881_1.227_2.626_0.645_0.645_0.5804-r0.25-l20',
    'origin': 'scenario_or_fmri',
    'label': 'Phase 4 baseline prior',
    'request': {'region_gain': [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804], 'rho': 0.25, 'length_mm': 20},
    'regions': ['frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other'],
    'atlas': 'dk40-six-roi-v1',
    'channels': [],
    'fit': {'kind': 'scenario_or_fmri',
            'fitted_region_gain': [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804]},
}
# A joint search: one layout for Ernie and another head, 16 electrodes, the field objective (the only one it has).
JOINT = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 16,
         'objective_mode': 'field', 'design_head_ids': ['ernie_xh', OTHER_HEAD]}
PRIOR_FILE, JOINT_FILE = '{prior}', '{joint}'  # written into the work directory before the cases run

NEW_CASES: tuple[kb.Case, ...] = (
    kb.Case('search-field', 'search', kb.SEARCH + ('--objective', 'field')),
    # The 4 mm search of 16 electrodes leaves 7.28 mm between its closest pair and the 8 mm one 10.54 mm. At 7.2 mm
    # the closest pair must still be 7.28 mm apart (rounded up to 8 it would not be), and at 7.4 mm it must not
    # (rounded down or to the nearest millimetre it would be).
    kb.Case('search-k16-s7.2', 'search', K16 + ('--min-spacing', '7.2')),
    kb.Case('search-k16-s7.4', 'search', K16 + ('--min-spacing', '7.4')),
    kb.Case('search-k16-head', 'search', K16 + ('--head', OTHER_HEAD)),
    kb.Case('search-k16-prior', 'search', K16 + ('--data-prior', PRIOR_FILE)),
    kb.Case('search-k16-joint', 'search', (JOINT_FILE,)),
    kb.Case('evaluate-search-prior', 'evaluate', kb.EVALUATE + ('--data-prior', PRIOR_FILE),
            design='search-balanced-iid'),
)
CASES: tuple[kb.Case, ...] = kb.CASES + NEW_CASES


def placed(cases: Sequence[kb.Case], work: Path) -> tuple[kb.Case, ...]:
    """``cases`` with the prior and the joint request written into ``work`` and named in the options."""
    work.mkdir(parents=True, exist_ok=True)
    files = {PRIOR_FILE: work / 'phase4-prior.json', JOINT_FILE: work / 'phase4-joint.request.json'}
    files[PRIOR_FILE].write_text(json.dumps(PRIOR, indent=2) + '\n', encoding='utf-8')
    files[JOINT_FILE].write_text(json.dumps(JOINT, indent=2) + '\n', encoding='utf-8')
    return tuple(kb.Case(case.id, case.command, tuple(str(files.get(option, option)) for option in case.options),
                         case.design) for case in cases)


def joint_heads(run_result: dict[str, Any]) -> dict[str, Any]:
    """What a joint search records of each head, which its metrics only summarize: the head, the spacing and the
    projection of the layout there, and its metrics; with the worst head and the median over the heads."""
    shared = run_result['result']['provenance']['shared_search']
    return {
        'design_head_ids': shared['design_head_ids'],
        'spacing_mm': shared['spacing_mm'],
        'joint_candidate_count': shared['joint_candidate_count'],
        'template_minimum_spacing_mm': shared['template_minimum_spacing_mm'],
        'worst_field_head_id': shared['worst_field_head_id'],
        'worst_field_relative': shared['worst_field_relative'],
        'median_field_relative': shared['median_field_relative'],
        'heads': [{'head_id': head['head_id'], 'minimum_spacing_mm': head['minimum_spacing_mm'],
                   'maximum_projection_mm': head['maximum_projection_mm'], 'metrics': kb._numbers(head['metrics'])}
                  for head in shared['heads']],
    }


def run(root: Path, work: Path, cases: Sequence[kb.Case] = CASES) -> dict[str, dict[str, Any]]:
    captured = kb.run_cases(root, work, placed(cases, work))
    for case in cases:
        if JOINT_FILE in case.options:
            captured[case.id]['shared_heads'] = joint_heads(kb._only_result(work / case.id))
    return captured


EXAMPLES = ('01-standard64', '02-compact-search', '03-cross-head', '04-eight-channel')


def example_scores(out: Path) -> dict[str, Any]:
    """Every number in what ``eeglayoutlab examples run --out-dir out`` wrote: each search and evaluation as a case
    of the suite is scored (``k64_baseline.scores``), and of the study its protocol, its aggregation and, case by
    case, the head, the status, the summary the study keeps and the result file of the case."""
    def result(name: str, command: str) -> dict[str, Any]:
        return kb.scores(kb.Case(name, command, ()), json.loads((out / name).read_text(encoding='utf-8')))

    study = json.loads((out / '03-cross-head/study.json').read_text(encoding='utf-8'))
    files = sorted((out / '03-cross-head/cases').glob('*.result.json'))
    if len(files) != len(study['cases']):
        raise RuntimeError(f"the study has {len(study['cases'])} cases and {len(files)} result files")
    cases = []
    for case, file in zip(study['cases'], files):
        run_result = json.loads(file.read_text(encoding='utf-8'))
        if run_result['request'] != case['request']:
            raise RuntimeError(f'{file.name} is not the result of case {case["index"]}')
        cases.append({'index': case['index'], 'head_id': case['request']['head_id'],
                      'radius_mm': case['request']['radius_mm'], 'seed': case['request']['seed'],
                      'status': case['status'], 'summary': kb._numbers(case['summary']),
                      'result': kb.scores(kb.Case(file.name, 'evaluate', ()), run_result)})
    return {
        '01-standard64': {'evaluation': result('01-standard64/request.result.json', 'evaluate')},
        '02-compact-search': {'search': result('02-compact-search/search.result.json', 'search'),
                              'evaluation': result('02-compact-search/request.result.json', 'evaluate')},
        '03-cross-head': {'protocol': study['protocol'], 'aggregation': kb._numbers(study['aggregation']),
                          'cases': cases},
        '04-eight-channel': {'search': result('04-eight-channel/search.result.json', 'search'),
                             'evaluation': result('04-eight-channel/request.result.json', 'evaluate')},
    }


def run_examples(root: Path, work: Path) -> dict[str, Any]:
    """The four examples run on ``root`` into ``work/examples`` (emptied first) and scored. The command itself fails
    when one of its 39 scores is further than 1e-6 from ``examples/expected.json``."""
    out = work / 'examples'
    if out.exists():
        shutil.rmtree(out)
    kb._cli(['examples', 'run', '--root', str(root), '--out-dir', str(out)])
    return example_scores(out)


def compare_examples(baseline: dict[str, Any], captured: dict[str, Any]) -> dict[str, list[str]]:
    """The examples that are not exactly the recorded ones, each with its differences."""
    out: dict[str, list[str]] = {}
    for name in EXAMPLES:
        if name not in captured:
            out[name] = ['missing']
        elif name not in baseline.get('examples', {}):
            out[name] = ['not recorded']
        else:
            found = kb.differences(baseline['examples'][name], captured[name], name, 0.0)
            if found:
                out[name] = found
    return out


PRIOR_SUMMARIES = Path(__file__).with_name('prior-summaries')


def run_prior(root: Path, work: Path) -> dict[str, Any]:
    """The data prior ``eeglayoutlab prior`` fits on ``root`` from the three summaries of ``prior-summaries/``, as
    the file it writes: the request (region gains, noise), the fit with its held-out check and each summary's own
    fit, the channel model, and what it was fitted on. The file holds no code digest and no time."""
    out = work / 'prior-fit.json'
    work.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    kb._cli(['prior', str(PRIOR_SUMMARIES), '--root', str(root), '--out', str(out)])
    return json.loads(out.read_text(encoding='utf-8'))


def compare_prior(baseline: dict[str, Any], captured: dict[str, Any]) -> list[str]:
    """Where the fitted prior is not exactly the recorded one."""
    if 'prior_fit' not in baseline:
        return ['not recorded']
    return kb.differences(baseline['prior_fit'], captured, 'prior', 0.0)


def load_baseline(path: Path = BASELINE) -> dict[str, Any]:
    baseline = json.loads(path.read_text(encoding='utf-8'))
    if baseline.get('schema') != SCHEMA:
        raise ValueError(f'{path}: schema {baseline.get("schema")!r}, expected {SCHEMA!r}')
    return baseline


def compare(baseline: dict[str, Any], captured: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """The cases that are not exactly the recorded ones, each with its differences (``['missing']`` for a case the
    file has and the run lacks, ``['not recorded']`` for the reverse)."""
    out: dict[str, list[str]] = {}
    for case_id in baseline['scores']:
        if case_id not in captured:
            out[case_id] = ['missing']
    for case_id, actual in captured.items():
        if case_id not in baseline['scores']:
            out[case_id] = ['not recorded']
            continue
        found = kb.differences(baseline['scores'][case_id], actual, case_id, 0.0)
        if found:
            out[case_id] = found
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--root', required=True, type=Path, help='scientific root (a scratch clone)')
    parser.add_argument('--work', required=True, type=Path, help='directory for designs and run outputs')
    parser.add_argument('--write', action='store_true', help='write phase4-baseline.json instead of comparing')
    parser.add_argument('--only-new', action='store_true', help='run the cases k64_baseline.py does not have '
                        '(with the search they evaluate), for a quick look; not with --write')
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if root == kb.REPO.resolve():
        parser.error('run the baseline on a scratch root, not on this checkout')
    if args.only_new and args.write:
        parser.error('--only-new writes nothing')
    mismatch = kb.code_mismatch(root)
    if mismatch:
        listed = '\n  '.join(mismatch[:10])
        parser.error(f'{len(mismatch)} code files differ from this checkout, for example:\n  {listed}\n'
                     f'Update the scratch root first:\n  {kb.sync_hint(root)}')
    cases = (tuple(case for case in kb.CASES if case.id == 'search-balanced-iid') + NEW_CASES) if args.only_new else CASES
    captured = run(root, args.work.resolve(), cases)
    examples = None if args.only_new else run_examples(root, args.work.resolve())
    prior = None if args.only_new else run_prior(root, args.work.resolve())
    if args.write:
        sys.path.insert(0, str(kb.REPO / 'src'))
        from eeglayoutlab.data.store import code_version
        document = {
            'schema': SCHEMA,
            'tolerance': 0.0,
            'captured_with': {'eeglayoutlab': code_version(), 'platform': f'{platform.system()} {platform.machine()}'},
            'cases': {case.id: kb._definition(case) for case in CASES},
            'inputs': {PRIOR_FILE: PRIOR, JOINT_FILE: JOINT},
            'scores': captured,
            'examples': examples,
            'prior_fit': prior,
        }
        BASELINE.write_text(kb._serialized(document), encoding='utf-8')
        print(f'wrote {BASELINE} ({len(captured)} cases, {len(examples)} examples and the prior fit)')
        return 0
    baseline = load_baseline()
    if args.only_new:
        baseline = {**baseline, 'scores': {case.id: baseline['scores'][case.id] for case in cases}}
    failed = compare(baseline, captured)
    for case_id in captured:
        print(f"{'FAIL' if case_id in failed else 'ok  '} {case_id}")
        for line in failed.get(case_id, [])[:20]:
            print(f'     {line}')
    for case_id in failed:
        if case_id not in captured:
            print(f'FAIL {case_id}\n     {failed[case_id][0]}')
    print(f'{len(captured) - sum(case_id in failed for case_id in captured)} of {len(captured)} cases are the '
          f'recorded numbers bit for bit')
    wrong = {} if examples is None else compare_examples(baseline, examples)
    if examples is not None:
        for name in EXAMPLES:
            print(f"{'FAIL' if name in wrong else 'ok  '} example {name}")
            for line in wrong.get(name, [])[:20]:
                print(f'     {line}')
        print(f'{len(EXAMPLES) - len(wrong)} of {len(EXAMPLES)} examples are the recorded numbers bit for bit')
    unfit = [] if prior is None else compare_prior(baseline, prior)
    if prior is not None:
        print(f"{'FAIL' if unfit else 'ok  '} prior fit")
        for line in unfit[:20]:
            print(f'     {line}')
    return 1 if failed or wrong or unfit else 0


if __name__ == '__main__':
    raise SystemExit(main())
