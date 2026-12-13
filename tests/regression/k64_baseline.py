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

Plan 0005 slice 3 added evaluations of the 8- and 16-electrode search layouts
(``K_CASES`` and ``SEED_CASES``) and the check that a K-electrode search
re-evaluates to its own scores (``consistency``, decision K3). Slice 5 added the
grid displacements of those layouts (``OFFSET_CASES``) and two 64-electrode
displacements whose trials pass the 4 mm check (``K64_OFFSET_CASES``), since every
trial of ``evaluate-search-perturb`` is geometry-rejected and so has no score.
Slice 6 added the session robustness of those layouts under protocol
``standard/2`` (``K_ROBUSTNESS_CASES``). Slice 7 added the electrode editor on the balanced 64-electrode search
layout (``EDITOR_CASES``), before it accepts K-electrode parents: its preparation and four edits under the protocol
seed 2026 (every slot kept, ``removed_slots`` disabled, ``moved_slots`` moved, and both). The editor has no command;
the runner builds the library record the service would pass for the search case (``editor_parent``) and runs the
root's worker as the service does (``run_editor``). ``editor_cases`` names the cases of another parent; once the
editor took K-electrode parents, the same cases on the 8- and 16-electrode search layouts (``K_EDITOR_CASES``), with
the rules scaled to K (``removed_slots``: K // 8 slots). Slice 8 added signal simulation (``RECEPTION_CASES``), before
it takes K-electrode layouts: the v2 modes of ``RECEPTIONS`` (single_source, multi_source and cross_region, with the
atlas definition the reception page sends and without it) on the balanced 64-electrode search layout and on its saved
coordinate evaluation (``evaluate-search-iid``), and one v1 request. Signal simulation has no command either; the
runner gives the reception service the search's library record (``editor_parent``) or publishes the evaluation's run
as the record the service would have saved (``evaluation_record``, the one record the baseline writes into the root),
then runs the root's worker as the service does (``run_reception``) and records the scores, not the waveforms
(``reception_scores``: conditions, strength curve, metrics, protocol, sources, events, waveform digests and the
forward provider's rows). ``reception_cases`` names the cases of another layout: a search under independent noise or
an evaluation under the default protocol. Once signal simulation took K-electrode layouts, the same v2 cases on the
8- and 16-electrode search layouts and their saved evaluations (``K_RECEPTION_CASES``). Slice 9 added layouts at
a minimum electrode spacing (``SPACING_CASES``, decision K8): a 16-electrode search at 8 mm and a 32-electrode one
at 10 mm, the first displaced by 3 mm at its spacing, the second evaluated at its spacing (independent noise, 3 mm
offsets and the head ``ixi002``, whose screen is 7.5 mm), edited (``editor_cases``; a move keeps the parent's spacing, ``editor_spacing_mm``) and simulated
(``reception_cases`` of the search and of its evaluation).
Slice 12 added searches at a non-zero search seed index (``SEARCH_SEED_CASES``): the 8- and 16-electrode searches
at seed indices 1 and 2, whose scores also record the localization noise seed and the seed index (recorded only for
a request with a seed index, so that the cases of before keep their bytes).
``--add`` records the cases the file lacks and leaves every recorded entry as it
is, and only when every recorded case matches and the check passes; ``--write``
replaces the file.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
from typing import Any, Optional, Sequence

REPO = Path(__file__).resolve().parents[2]
# The tree whose ``eeglayoutlab`` the suite imports and starts: this checkout's ``src``, or with
# ``EEG_REGRESSION_PACKAGE`` a directory outside every checkout that holds a copy of the package, where the
# application runs without a root and ``--root`` is the package's resources (phase 4, slice 13, step 4).
PACKAGE_TREE = (Path(os.environ['EEG_REGRESSION_PACKAGE']).resolve() if os.environ.get('EEG_REGRESSION_PACKAGE')
                else REPO / 'src')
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
    design: Optional[str] = None  # 'standard64' or the id of a search case (64 or, since slice 3, K electrodes);
    # for an editor case (slice 7), the search case whose layout is the parent


K64_CASES: tuple[Case, ...] = (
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

# Plan 0005 slice 3: the layouts of the 8- and 16-electrode searches evaluated; their offsets are OFFSET_CASES
# (slice 5), their robustness K_ROBUSTNESS_CASES (slice 6). Their searches ran under independent noise, so the iid
# evaluations re-score them under the search's own model, and the seeds give the spread of the evaluation's
# localization.
K_CASES: tuple[Case, ...] = (
    Case('evaluate-k8-iid', 'evaluate', EVALUATE, design='search-k8'),
    Case('evaluate-k8-spatial20', 'evaluate', EVALUATE + ('--noise', 'spatial_20'), design='search-k8'),
    Case('evaluate-k8-brain-background', 'evaluate', EVALUATE + ('--noise', 'brain_background'), design='search-k8'),
    Case('evaluate-k8-skull-x2', 'evaluate', EVALUATE + ('--conductivity', 'skull_x2'), design='search-k8'),
    Case('evaluate-k8-head-ixi002', 'evaluate', EVALUATE + ('--head', 'ixi002'), design='search-k8'),
    Case('evaluate-k16-iid', 'evaluate', EVALUATE, design='search-k16'),
)
SEEDS = (1, 2, 3, 4, 5)
SEED_CASES: tuple[Case, ...] = tuple(
    Case(f'evaluate-{k}-iid-seed{seed}', 'evaluate', ('--radius', '6', '--seed', str(seed)), design=f'search-{k}')
    for k in ('k8', 'k16') for seed in SEEDS)
# Plan 0005 slice 5: the 6 mm grid displacements (four trials, seed 42) of the 8- and 16-electrode search layouts.
OFFSET_CASES: tuple[Case, ...] = (
    Case('evaluate-k8-perturb', 'evaluate', EVALUATE + ('--action', 'perturb'), design='search-k8'),
    Case('evaluate-k16-perturb', 'evaluate', EVALUATE + ('--action', 'perturb'), design='search-k16'),
)
# Plan 0005 slice 5 review: every trial of evaluate-search-perturb is geometry-rejected, so no 64-electrode trial
# score was recorded. The composite search layout displaced by 3 mm (seed 42) passes the 4 mm check in all four
# trials, under independent and spatial noise; the slice 0 worker (41cecd4) gives these trials bit for bit.
K64_OFFSET_CASES: tuple[Case, ...] = (
    Case('evaluate-composite-perturb-3mm', 'evaluate', ('--radius', '3', '--seed', '42', '--action', 'perturb'),
         design='search-balanced-composite'),
    Case('evaluate-composite-perturb-3mm-spatial20', 'evaluate',
         ('--radius', '3', '--seed', '42', '--action', 'perturb', '--noise', 'spatial_20'),
         design='search-balanced-composite'),
)
# Plan 0005 slice 6: the session robustness (protocol standard/2, seed 42) of the 8- and 16-electrode search layouts.
K_ROBUSTNESS_CASES: tuple[Case, ...] = (
    Case('evaluate-k8-robustness', 'evaluate', EVALUATE + ('--robustness', 'standard/2'), design='search-k8'),
    Case('evaluate-k16-robustness', 'evaluate', EVALUATE + ('--robustness', 'standard/2'), design='search-k16'),
)
# Plan 0005 slice 9 (decision K8): searches at a minimum electrode spacing of 8 and 10 mm (AL + AR at 35 mm, whose
# capacity table admits them); the 3 mm offsets (seed 42) of the 8 mm layout, whose four trials keep 8 mm and are
# scored; and the 10 mm layout evaluated at its spacing: independent noise, 3 mm offsets (its four trials come closer
# than 10 mm and are geometry-rejected) and the head ixi002 (screened at 7.5 mm). The 10 mm layout's edits and signal
# simulations are SPACING_EDITOR_CASES and SPACING_RECEPTION_CASES.
SPACING_SEARCH = 'search-k32-s10'
SPACING_CASES: tuple[Case, ...] = (
    Case('search-k16-s8', 'search', SEARCH + ('--electrodes', '16', '--min-spacing', '8')),
    Case(SPACING_SEARCH, 'search', SEARCH + ('--electrodes', '32', '--min-spacing', '10')),
    Case('evaluate-k16-s8-perturb', 'evaluate',
         ('--radius', '3', '--seed', '42', '--action', 'perturb', '--min-spacing', '8'), design='search-k16-s8'),
    Case('evaluate-k32-s10-iid', 'evaluate', EVALUATE + ('--min-spacing', '10'), design=SPACING_SEARCH),
    Case('evaluate-k32-s10-perturb', 'evaluate',
         ('--radius', '3', '--seed', '42', '--action', 'perturb', '--min-spacing', '10'), design=SPACING_SEARCH),
    Case('evaluate-k32-s10-head-ixi002', 'evaluate', EVALUATE + ('--head', 'ixi002', '--min-spacing', '10'),
         design=SPACING_SEARCH),
)


# Plan 0005 slice 12: the 8- and 16-electrode searches at the search seed indices 1 and 2 (another search seed and
# localization noise stream); seed index 0, the searches of before, is search-k8 and search-k16.
SEARCH_SEED_CASES: tuple[Case, ...] = tuple(
    Case(f'search-k{count}-seed{seed}', 'search', SEARCH + ('--electrodes', str(count), '--seed-index', str(seed)))
    for count in (8, 16) for seed in (1, 2))


def case_spacing_mm(case: Case) -> int:
    """The minimum electrode spacing a case names (``--min-spacing``), 4 mm without one."""
    return int(dict(zip(case.options[::2], case.options[1::2])).get('--min-spacing', 4))
# Plan 0005 slice 7: the electrode editor (``command`` 'editor'), whose cases name the edit in ``options``. Each edit
# starts from the parent's own slots (every slot enabled at its original bank index, from ``prepare``); the flags say
# whether it then disables ``removed_slots`` and whether it then applies ``moved_slots``.
EDITS: dict[str, tuple[bool, bool]] = {
    'identity': (False, False),
    'remove': (True, False),
    'move': (False, True),
    'remove-move': (True, True),
}


def editor_cases(name: str, parent: str) -> tuple[Case, ...]:
    """``editor-<name>-prepare`` and ``editor-<name>-<edit>`` for each of ``EDITS``, on the layout of the search case
    ``parent`` (the cases' ``design``)."""
    return (Case(f'editor-{name}-prepare', 'editor', ('--action', 'prepare'), design=parent),
            *(Case(f'editor-{name}-{edit}', 'editor', ('--action', 'evaluate', '--edit', edit), design=parent)
              for edit in EDITS))


EDITOR_CASES: tuple[Case, ...] = editor_cases('64', 'search-balanced-iid')
# Plan 0005 slice 7: the editor on the 8- and 16-electrode search layouts, once it takes K-electrode parents.
K_EDITOR_CASES: tuple[Case, ...] = editor_cases('k8', 'search-k8') + editor_cases('k16', 'search-k16')

# Plan 0005 slice 8: signal simulation (``command`` 'reception'), whose options are the request's fields as the page
# and the API send them (``reception_request``). The ``interface`` variants carry what the reception page sends: the
# atlas definition and its defaults (burst, artifact scale 1, seed 2026, the frontal ROI, frontal + occipital); the
# ``plain`` ones the API's other paths: an explicit source without the atlas, the coordinate-anchor cross-region
# sources, and, for a saved coordinate evaluation only, multi_source without the atlas, which runs the v1 engine
# (a library layout's multi_source needs the atlas: LEGACY_MULTI). Source 2 is the frozen generation source in the
# frontal ROI (left pars triangularis) next to the AL region.
RECEPTION_REGION_DEFINITION = 'dk40-six-roi-v1'
RECEPTION_INTERFACE = ('--region-definition', RECEPTION_REGION_DEFINITION,
                       '--waveform', 'burst', '--artifact-scale', '1', '--seed', '2026')
RECEPTION_PLAIN = ('--waveform', 'rhythm', '--artifact-scale', '2', '--seed', '7')
RECEPTIONS: dict[str, tuple[str, ...]] = {
    'single': ('--mode', 'single_source', '--source-index', '2', *RECEPTION_INTERFACE),
    'single-plain': ('--mode', 'single_source', '--source-index', '2', *RECEPTION_PLAIN),
    'multi': ('--mode', 'multi_source', '--brain-region', 'frontal', *RECEPTION_INTERFACE),
    'multi-plain': ('--mode', 'multi_source', '--brain-region', 'frontal', *RECEPTION_PLAIN),
    'cross': ('--mode', 'cross_region', '--brain-regions', 'frontal,occipital', *RECEPTION_INTERFACE),
    'cross-plain': ('--mode', 'cross_region', '--brain-regions', 'frontal,occipital', *RECEPTION_PLAIN),
}
RECEPTION_EVALUATION_ONLY = ('multi-plain',)
_LAYOUT_CASES: tuple[Case, ...] = (K64_CASES + K_CASES + SEED_CASES + OFFSET_CASES + K64_OFFSET_CASES
                                   + K_ROBUSTNESS_CASES + SPACING_CASES + SEARCH_SEED_CASES)


def reception_cases(name: str, layout: str) -> tuple[Case, ...]:
    """``reception-<name>-<variant>`` for each of ``RECEPTIONS`` on the layout of the case ``layout`` (the cases'
    ``design``): a search case's (the library record of its layout) or an evaluation case's (its saved coordinate
    evaluation), which alone takes ``multi-plain``. The layout is one the service simulates: a search under
    independent noise, an evaluation under the default protocol (no noise model, conductivity scenario, head or
    displacement; robustness adds a summary, not a condition)."""
    case = next((case for case in _LAYOUT_CASES if case.id == layout), None)
    if case is None or case.command not in ('search', 'evaluate'):
        raise ValueError(f'{layout}: signal simulation takes the layout of a search or an evaluation case')
    if {'--noise', '--conductivity', '--head', '--action'} & set(case.options[::2]):
        raise ValueError(f'{layout}: signal simulation takes layouts under independent noise and the default protocol')
    return tuple(Case(f'reception-{name}-{variant}', 'reception', options, design=layout)
                 for variant, options in RECEPTIONS.items()
                 if case.command == 'evaluate' or variant not in RECEPTION_EVALUATION_ONLY)


# A v1 request (no mode, 64 electrodes only), with the plain variants' waveform, scale and seed: the v1 engine that
# reception-64-evaluated-multi-plain runs through v2.
RECEPTION_V1_CASES: tuple[Case, ...] = (
    Case('reception-64-v1', 'reception', ('--brain-region', 'frontal', *RECEPTION_PLAIN), design='search-balanced-iid'),
)
RECEPTION_CASES: tuple[Case, ...] = (reception_cases('64', 'search-balanced-iid')
                                     + reception_cases('64-evaluated', 'evaluate-search-iid') + RECEPTION_V1_CASES)
# Plan 0005 slice 8: the same cases on the 8- and 16-electrode search layouts and their saved evaluations, once
# signal simulation takes K-electrode layouts (v2 only).
K_RECEPTION_CASES: tuple[Case, ...] = (reception_cases('k8', 'search-k8')
                                       + reception_cases('k8-evaluated', 'evaluate-k8-iid')
                                       + reception_cases('k16', 'search-k16')
                                       + reception_cases('k16-evaluated', 'evaluate-k16-iid'))
# Plan 0005 slice 9: the editor and signal simulation of the 10 mm layout (the search's and its evaluation's).
SPACING_EDITOR_CASES: tuple[Case, ...] = editor_cases('k32-s10', SPACING_SEARCH)
SPACING_RECEPTION_CASES: tuple[Case, ...] = (reception_cases('k32-s10', SPACING_SEARCH)
                                             + reception_cases('k32-s10-evaluated', 'evaluate-k32-s10-iid'))
CASES: tuple[Case, ...] = (K64_CASES + K_CASES + SEED_CASES + OFFSET_CASES + K64_OFFSET_CASES + K_ROBUSTNESS_CASES
                           + EDITOR_CASES + K_EDITOR_CASES + RECEPTION_CASES + K_RECEPTION_CASES
                           + SPACING_CASES + SPACING_EDITOR_CASES + SPACING_RECEPTION_CASES + SEARCH_SEED_CASES)

CONSISTENCY_TOLERANCE = 1e-9  # relative: field and sensitivity of a K search, re-evaluated


@dataclass(frozen=True)
class Consistency:
    """A K-electrode search, its layout evaluated under the search's own noise, and that evaluation with each
    seed of ``SEEDS``."""
    search: str
    evaluation: str
    seeds: tuple[str, ...]


CONSISTENCY: tuple[Consistency, ...] = tuple(
    Consistency(f'search-{k}', f'evaluate-{k}-iid', tuple(f'evaluate-{k}-iid-seed{seed}' for seed in SEEDS))
    for k in ('k8', 'k16'))


def consistency(check: Consistency, captured: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """Decision K3: the evaluation of a K-electrode search layout reproduces the search's ``field_relative`` and
    ``sensitivity_tail`` within ``CONSISTENCY_TOLERANCE`` relative, and the search's ``localization_relative``,
    from the search's own noise stream, lies within ``[min - sd, max + sd]`` of the seed evaluations' (``sd`` the
    sample standard deviation of the five). Returns the numbers and the failures."""
    search = captured[check.search]['metrics']
    nominal = captured[check.evaluation]['nominal']
    report: dict[str, Any] = {}
    failures: list[str] = []
    for key in ('field_relative', 'sensitivity_tail'):
        expected, actual = search[key], nominal[key]
        difference = abs(actual - expected) / abs(expected) if expected else math.inf
        report[key] = {'search': expected, 'evaluation': actual, 'relative_difference': difference}
        if not difference <= CONSISTENCY_TOLERANCE:
            failures.append(f'{check.evaluation}.{key}: {actual!r} departs from {check.search} {expected!r} '
                            f'by {difference:.3g} relative (allowed {CONSISTENCY_TOLERANCE:g})')
    seeds = [captured[case]['nominal']['localization_relative'] for case in check.seeds]
    value = search['localization_relative']
    if value is None or any(seed is None for seed in seeds):
        failures.append(f'{check.search}: localization_relative is missing')
        report['localization_relative'] = {'search': value, 'seeds': seeds}
        return report, failures
    spread = statistics.stdev(seeds)
    low, high = min(seeds) - spread, max(seeds) + spread
    report['localization_relative'] = {'search': value, 'evaluation': nominal['localization_relative'],
                                       'seeds': seeds, 'mean': statistics.fmean(seeds), 'sd': spread,
                                       'interval': [low, high]}
    if not low <= value <= high:
        failures.append(f'{check.search}.localization_relative {value!r} lies outside [{low!r}, {high!r}], '
                        f'the seed spread of {check.evaluation}')
    return report, failures


# examples (plan 0005 slice 16): test_examples_match_expected reads the root's examples/expected.json, so a stale
# copy without example 4 would compare nothing for it; run outputs (examples/outputs) are left out.
CODE_TREES = ('src', 'scripts', 'configs', 'contracts', 'examples')


def _tree_digests(base: Path) -> dict[str, str]:
    import hashlib
    out: dict[str, str] = {}
    for tree in CODE_TREES:
        for path in sorted((base / tree).rglob('*')):
            relative = path.relative_to(base)
            if relative.parts[:2] == ('examples', 'outputs'):
                continue
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                out[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def code_mismatch(root: Path) -> list[str]:
    """Files of ``src``, ``scripts``, ``configs``, ``contracts`` and ``examples`` (not its ``outputs``) that differ
    between this checkout and ``root``. Workers run the root's own scripts and the examples test reads the root's
    ``examples/expected.json``, so a regression run is meaningful only when this is empty. Without a root
    (``EEG_REGRESSION_PACKAGE``) the files of the package's copy that differ from this checkout's package."""
    if PACKAGE_TREE != REPO / 'src':
        here, there = _package_digests(REPO / 'src'), _package_digests(PACKAGE_TREE)
        return sorted(name for name in set(here) | set(there) if here.get(name) != there.get(name))
    here, there = _tree_digests(REPO), _tree_digests(root)
    return sorted(name for name in set(here) | set(there) if here.get(name) != there.get(name))


def _package_digests(tree: Path) -> dict[str, str]:
    """``{path below tree: sha256}`` of the files of ``tree/eeglayoutlab``, without compiled files."""
    return {str(path.relative_to(tree)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted((tree / 'eeglayoutlab').rglob('*'))
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc'}


def sync_hint(root: Path) -> str:
    if PACKAGE_TREE != REPO / 'src':
        return f'cd {REPO} && rsync -a --delete --exclude __pycache__ src/eeglayoutlab {PACKAGE_TREE}/'
    trees = ' '.join(CODE_TREES)
    return f'cd {REPO} && rsync -a --delete --exclude __pycache__ {trees} {root}/'


def _cli(args: Sequence[str]) -> None:
    env = {**os.environ}
    src = str(PACKAGE_TREE)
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
        layout, provenance = result['layout'], result['provenance']
        out = {
            'metrics': _numbers(result['metrics']),
            'geometry': _numbers(result['geometry']),
            'candidate_bank_indices': layout['candidateBankIndices'],
            'region_indices': layout['regionIndices'],
            'search_seed': provenance['search_seed'],
        }
        if 'seed_index' in provenance:  # slice 12: a case of SEARCH_SEED_CASES; the cases of before keep their bytes
            out['localization_noise_seed'] = provenance['localization_noise_seed']
            out['seed_index'] = provenance['seed_index']
        return out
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


# --- The electrode editor (slice 7) ---------------------------------------------------------------------------

EDITOR_SEED = 2026  # the editor's protocol seed (schemas.electrode_editor.SEED)
EDITOR_TIMEOUT_MS = 600000  # jobs.design.TIMEOUT_MS
EDITOR_SPACING_MM = 4.0  # a moved electrode keeps this from every other enabled one (the worker allows 4 - 1e-7)


def _service() -> None:
    """Make this checkout's ``eeglayoutlab`` importable (pytest has it on the path; the command line may not), or
    the copy ``EEG_REGRESSION_PACKAGE`` names."""
    src = str(PACKAGE_TREE)
    if src not in sys.path:
        sys.path.insert(0, src)


def removed_slots(count: int) -> list[int]:
    """The slots an edit disables in a parent of ``count`` electrodes: ``r = count // 8`` of them, at
    ``(2j + 1) * count // (2r)`` for ``j < r``, the middle slot of each of ``r`` equal runs of the parent's order.
    64: 4, 12, ..., 60 (four in each region of a 32/32 search layout); 16: 4 and 12; 8: 4."""
    runs = count // 8
    return [(2 * j + 1) * count // (2 * runs) for j in range(runs)]


def moved_slots(slots: list[dict[str, Any]], labels: Sequence[int], regions: Sequence[dict[str, Any]],
                spacing_mm: float = EDITOR_SPACING_MM) -> list[dict[str, int]]:
    """One move per region of the parent, in region order, applied to ``slots`` in place so that each move sees the
    ones before it. ``labels`` are the slots' regions (the parent's ``regionIndices``) and ``regions`` the admissible
    bank points of each (``bank_indices`` and ``xyz_mm``, from ``prepare``). The region's first enabled slot, in the
    parent's order, goes to the nearest of its region's bank points that no slot holds (an enabled or a disabled one)
    and that lies at least ``spacing_mm`` (the parent's spacing, ``EDITOR_SPACING_MM`` for a 4 mm parent) from every
    other enabled electrode; equal distances take the lower bank index. A slot with no such point is passed over for
    the region's next. Returns ``[{slot, from, to}]``."""
    import numpy as np

    position = {index: point for region in regions for index, point in zip(region['bank_indices'], region['xyz_mm'])}
    moves: list[dict[str, int]] = []
    for region, admissible in enumerate(regions):
        points = np.asarray(admissible['xyz_mm'], dtype=float)
        for slot, label in enumerate(labels):
            if label != region or not slots[slot]['enabled']:
                continue
            held = {other['bank_index'] for other in slots}
            others = np.asarray([position[other['bank_index']] for index, other in enumerate(slots)
                                 if other['enabled'] and index != slot], dtype=float)
            here = np.asarray(position[slots[slot]['bank_index']], dtype=float)
            choices = []
            for point, index in zip(points, admissible['bank_indices']):
                if index not in held and (not len(others)
                                          or np.min(np.linalg.norm(others - point, axis=1)) >= spacing_mm):
                    choices.append((float(np.linalg.norm(point - here)), index))
            if choices:
                target = min(choices)[1]
                moves.append({'slot': slot, 'from': slots[slot]['bank_index'], 'to': target})
                slots[slot] = {'bank_index': target, 'enabled': True}
                break
    return moves


def editor_slots(edit: str, prepared: dict[str, Any], labels: Sequence[int],
                 spacing_mm: float = EDITOR_SPACING_MM) -> tuple[list[dict[str, Any]], dict]:
    """The slots of an edit of ``EDITS`` (``prepared``: the parent's ``prepare`` result) and what the rules chose:
    ``{removed, moved}``; a move keeps ``spacing_mm``, the parent's minimum spacing."""
    remove, move = EDITS[edit]
    original = prepared['original_indices']
    removed = removed_slots(len(original)) if remove else []
    slots = [{'bank_index': index, 'enabled': slot not in removed} for slot, index in enumerate(original)]
    moved = moved_slots(slots, labels, prepared['regions'], spacing_mm) if move else []
    return slots, {'removed': removed, 'moved': moved}


def editor_parent(root: Path, run: Any) -> dict[str, Any]:
    """The library record the service passes for a search case's layout (the editor's parent, signal simulation's
    record): what ``jobs.library.Library(root).get`` returns for the radius cache record the service publishes for
    that search (``{key, request, result, result_sha256}``, the request normalized, as ``RadiusCache.read_cache``
    gives it), with ``compatible`` as the library computes it.
    ``run`` is the case's ``search.result.json`` read as the service reads JSON (``jsjson``). The command line
    writes no service record (U10), so the record has no ``finished_at``; nothing the worker scores reads it."""
    _service()
    from eeglayoutlab.jobs.library import Library
    from eeglayoutlab.jobs.radius import validate_worker_result
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.schemas import jsjson
    from eeglayoutlab.schemas.radius_search import normalize_request

    library = Library(str(root), runtime_config(str(root)))
    request, result = normalize_request(run['request']), run['result']
    validate_worker_result(result, request)
    compatible = library.radius.identity_for(request)[1] == run['key']
    if compatible:
        try:
            library.radius.verify_inputs(result)
        except Exception:  # noqa: BLE001 - the library's rule: inputs that changed make the record incompatible
            compatible = False
    cache = {'key': run['key'], 'request': request, 'result': result, 'result_sha256': jsjson.sha256_hex(result)}
    return library.cache_record(cache, compatible)


def editor_spacing_mm(parent: dict[str, Any]) -> float:
    """The minimum spacing an edit of ``parent`` keeps (``jobs.editor_records.parent_spacing_mm``, plan 0005 slice 9):
    ``EDITOR_SPACING_MM`` for a 4 mm parent, else its search's ``min_spacing_mm``."""
    _service()
    from eeglayoutlab.jobs.editor_records import parent_spacing_mm

    spacing = parent_spacing_mm(parent)
    return EDITOR_SPACING_MM if spacing == 4 else float(spacing)


def run_editor(root: Path, raw: dict[str, Any], parent: dict[str, Any]) -> dict[str, Any]:
    """One editor job as ``jobs.editor.EditorJobs`` runs it: the request normalized, the parent's checks and digest
    (``_parent_digest``), then the editor's worker (``jobs.editor.WORKER_SCRIPT``) with ``{request, parent}`` on
    stdin and one thread (``build_environment`` of ``evaluate`` and ``run_worker_sync``, the command line's
    runner), the result checked by ``validate_editor_result`` at the parent's spacing (``EditorJobs.check_result``)
    and read back as the command line's result files are (integral numbers as ``int``). The parent's region geometry
    is checked by the worker (``parent_domain``)."""
    _service()
    from eeglayoutlab.cli.run import build_environment, run_worker_sync
    from eeglayoutlab.jobs.editor import WORKER_SCRIPT, EditorJobs
    from eeglayoutlab.jobs.editor_records import parent_spacing_mm, validate_editor_result
    from eeglayoutlab.schemas import jsjson
    from eeglayoutlab.schemas.electrode_editor import normalize_editor_request

    request = normalize_editor_request(raw)
    EditorJobs._parent_digest(request, parent)
    environment = build_environment('evaluate', {'root': str(root)})
    result = run_worker_sync(environment, WORKER_SCRIPT, {'request': request, 'parent': parent}, threads=1,
                             timeout_ms=EDITOR_TIMEOUT_MS, label='editor')
    validate_editor_result(result, request, parent_spacing_mm(parent))
    return json.loads(jsjson.stringify(result))


def parent_digest(parent: dict[str, Any]) -> str:
    """The evaluation request's ``parent_digest``: the editor's digest of the parent's layout
    (``jobs.editor_records.parent_layout_digest``, batch 3), which ``EditorJobs._parent_digest`` checks."""
    _service()
    from eeglayoutlab.jobs.editor_records import parent_layout_digest
    return parent_layout_digest(parent)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, separators=(',', ':')).encode('utf-8')).hexdigest()


def editor_scores(prepared: dict[str, Any], result: Optional[dict[str, Any]] = None,
                  edit: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """The recorded part of a ``prepare`` result (``result`` None): the parent's bank indices, the number of
    admissible bank points of each region and digests of their indices and coordinates. Of an evaluation: the
    edit the rules chose, the counts, the active slots and their regions, the three metric blocks, the minimum
    distance, a digest of the evaluated coordinates (bank rows, copied) and the noise protocol."""
    if result is None:
        regions = prepared['regions']
        return {
            'original_indices': prepared['original_indices'],
            'region_bank_counts': [len(region['bank_indices']) for region in regions],
            'region_bank_indices_sha256': _digest([region['bank_indices'] for region in regions]),
            'region_xyz_mm_sha256': _digest([region['xyz_mm'] for region in regions]),
        }
    provenance = result['provenance']
    return {
        'edit': edit,
        'electrode_count': result['electrode_count'],
        'active_regions': result['active_regions'],
        'declared_regions': result['declared_regions'],
        'active_slots': result['active_slots'],
        'region_indices': result['region_indices'],
        'baseline': result['baseline'],
        'parent_metrics': result['parent_metrics'],
        'edited_metrics': result['edited_metrics'],
        'minimum_distance_mm': result['minimum_distance_mm'],
        'evaluated_xyz_mm_sha256': _digest(result['evaluated_xyz_mm']),
        'noise': {key: provenance[key]
                  for key in ('seed', 'physical_noise_std_v', 'noise_stream_sha256', 'noise_rule')},
    }


def editor_case(root: Path, case: Case, parent: dict[str, Any], prepared: dict[str, Any]) -> dict[str, Any]:
    """The scores of an editor case on ``parent`` (``editor_parent``), whose ``prepare`` result is ``prepared``."""
    options = dict(zip(case.options[::2], case.options[1::2]))
    if options['--action'] == 'prepare':
        return editor_scores(prepared)
    labels = [int(label) for label in parent['layout']['regionIndices']]
    slots, edit = editor_slots(options['--edit'], prepared, labels, editor_spacing_mm(parent))
    result = run_editor(root, {'action': 'evaluate', 'parent_id': parent['id'], 'parent_digest': parent_digest(parent),
                               'seed': EDITOR_SEED, 'slots': slots}, parent)
    return editor_scores(prepared, result, edit)


# --- Signal reception (slice 8) -------------------------------------------------------------------------------

RECEPTION_FORWARD = ('record_dataset_id', 'forward_mode', 'fem_recomputed', 'candidate_bank_indices',
                     'candidate_coordinate_identity', 'reference_coordinate_identity')
RECEPTION_TRACES = ('brain_uv', 'ecg_uv', 'eog_uv', 'noise_uv', 'reconstructed_brain_uv', 'reconstructed_ecg_uv',
                    'reconstructed_eog_uv', 'reconstructed_noise_uv')


def reception_request(case: Case, record_id: str) -> dict[str, Any]:
    """The canonical request of a reception case on the record ``record_id`` (``normalize_reception_request``: v2
    with ``--mode``, else v1)."""
    _service()
    from eeglayoutlab.schemas.source_reception import normalize_reception_request

    options = dict(zip(case.options[::2], case.options[1::2]))
    raw: dict[str, Any] = {'record_id': record_id}
    for option, value in options.items():
        name = option.removeprefix('--').replace('-', '_')
        raw[name] = (value.split(',') if name == 'brain_regions' else
                     json.loads(value) if name in ('source_index', 'artifact_scale', 'seed') else value)
    return normalize_reception_request(raw)


def evaluation_record(root: Path, run: dict[str, Any]) -> str:
    """Publishes an evaluation case's run (``run``: its ``*.result.json``, read as the service reads JSON) as the saved
    coordinate evaluation the service would have written, ``R/results/v2/design_evaluation_jobs/<key>/cache.json``
    (``{key, identity, result, result_sha256}``; the command line has no ``finished_at``), unless that record is
    already there, and returns the key: signal simulation reads a coordinate evaluation from the root's records
    (``design_reception_record``), and its forward provider checks the record's bytes. A valid record already there
    stays, as in the service, and must hold the same result but for the worker's ``elapsed_seconds``. This is the
    one record the baseline writes into the root."""
    _service()
    from eeglayoutlab.jobs.records import RecordStore
    from eeglayoutlab.schemas import jsjson

    def timeless(value: dict[str, Any]) -> str:
        return jsjson.stringify({name: item for name, item in value.items() if name != 'elapsed_seconds'})

    store = RecordStore(str(root))
    key, result = run['key'], run['result']
    cache = {'key': key, 'identity': run['identity'], 'result': result, 'result_sha256': jsjson.sha256_hex(result)}
    os.makedirs(store.path('design', key), exist_ok=True)
    existing = store.publish_cache('design', key, cache)
    if existing is not None and timeless(existing['result']) != timeless(result):
        raise RuntimeError(f'{store.path("design", key, "cache.json")} holds another result for this key')
    return key


def run_reception(root: Path, request: dict[str, Any], records: dict[str, dict[str, Any]],
                  batch: Path) -> dict[str, Any]:
    """One reception job as ``jobs.reception.ReceptionJobs`` runs it: the context's checks and record (its library
    is ``records``, by id; a saved coordinate evaluation comes from the root's records, as in the service), then
    the reception worker (``jobs.reception.V2_SCRIPT``, started by ``jobs.launch``) with ``--repository-root R
    --request B/request.json --output B/result.json`` and ``{request, record}`` in ``request.json`` (v2: the native
    interpreter and one thread; v1: ``V1_SCRIPT`` under the search's interpreter and two threads), the result checked by
    ``validate_reception_result`` and read back as the command line's result files are (integral numbers as
    ``int``). The identity is not computed (cache keys are not compared): the forward identity and the runtime
    digest are left out."""
    import asyncio

    _service()
    from eeglayoutlab.jobs import launch, nodefs
    from eeglayoutlab.jobs.reception import (_THREAD_NAMES, TIMEOUT_MS, V1_SCRIPT, V2_SCRIPT, V2_TIMEOUT_MS,
                                             ReceptionJobs, validate_reception_result)
    from eeglayoutlab.jobs.records import atomic_json, read_file
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.jobs.runtime_digest import process_env
    from eeglayoutlab.schemas import jsjson

    class Records:
        def get(self, id: Any) -> Any:
            return records.get(id)

    async def no_runtime(python: str, repository_root: str) -> dict[str, Any]:
        return {'sha256': None}

    config = runtime_config(str(root))
    jobs = ReceptionJobs(config.repository_root, config.native_python, Records(), compute_python=config.python,
                         native_context=lambda _: {'identity': None}, runtime=no_runtime)
    record = asyncio.run(jobs.context(request))['record']
    v2 = bool(request.get('mode'))
    batch.mkdir(parents=True, exist_ok=True)
    for stale in ('request.json', 'result.json'):
        (batch / stale).unlink(missing_ok=True)
    atomic_json(str(batch / 'request.json'), {'request': request, 'record': record})
    threads = '1' if v2 else '2'
    script = V2_SCRIPT if v2 else V1_SCRIPT
    env = launch.environment(config.repository_root, script,
                             {**process_env(), **{name: threads for name in _THREAD_NAMES}, 'PYTHONDONTWRITEBYTECODE': '1'})
    done = subprocess.run(
        [config.native_python if v2 else config.python, '-u', *launch.target(config.repository_root, script),
         '--repository-root', config.repository_root, '--request', str(batch / 'request.json'),
         '--output', str(batch / 'result.json')],
        cwd=config.repository_root, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=(V2_TIMEOUT_MS if v2 else TIMEOUT_MS) / 1000)
    if done.returncode != 0:
        raise RuntimeError(f'reception worker failed ({done.returncode}):\n{done.stdout[-4000:]}{done.stderr[-4000:]}')
    result = jsjson.parse(nodefs.decode(read_file(str(batch / 'result.json'))))
    validate_reception_result(result, request, record)
    return json.loads(jsjson.stringify(result))


def reception_scores(result: dict[str, Any]) -> dict[str, Any]:
    """The recorded part of a reception result: the four conditions and the 16 points of the strength curve (both
    sides' metrics and the retention), the amplitude metrics, the protocol, the source block and the events, the
    channel counts and SHA-256 digests of the waveform previews (not the waveforms), and the forward provider's
    record of the candidate (mode, bank rows, coordinate identities)."""
    waveforms, provenance = result['waveforms'], result['provenance']
    return {
        'conditions': result['conditions'],
        'strength_curve': result['strength_curve'],
        'metrics': result['metrics'],
        'protocol': result['protocol'],
        'source': result['source'],
        'events': result['events'],
        'waveforms': {
            'channels': {side: len(waveforms[side]['brain_uv']) for side in ('baseline', 'candidate')},
            **{f'{name}_sha256': _digest(waveforms[name])
               for name in ('time_s', 'source_nam', 'ecg_latent', 'eog_latent')},
            **{f'{side}_sha256': {trace: _digest(waveforms[side][trace]) for trace in RECEPTION_TRACES}
               for side in ('baseline', 'candidate')},
        },
        'forward': {key: provenance[key] for key in RECEPTION_FORWARD if key in provenance},
    }


def run_cases(root: Path, work: Path, cases: Sequence[Case] = CASES) -> dict[str, dict[str, Any]]:
    """Run every case on ``root`` (searches first, since evaluations use their designs and editor cases their
    layouts, and reception cases last, after the evaluations whose records they simulate; an editor or reception
    case needs the case of its layout among ``cases``)."""
    work.mkdir(parents=True, exist_ok=True)
    designs: dict[str, Path] = {}
    editors: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    layouts: dict[str, tuple[str, dict[str, dict[str, Any]]]] = {}
    captured: dict[str, dict[str, Any]] = {}

    def design(name: str) -> Path:
        if name not in designs:
            source = STANDARD64_LABELS if name == 'standard64' else work / name / 'search.result.json'
            target = work / f'{name}.design.json'
            _cli(['design', str(source), '--out', str(target)])
            designs[name] = target
        return designs[name]

    def editor(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """The parent record of the search case ``name`` and its ``prepare`` result, computed once."""
        if name not in editors:
            _service()
            from eeglayoutlab.cli.science import read_json
            parent = editor_parent(root, read_json(str(work / name / 'search.result.json')))
            editors[name] = (parent, run_editor(root, {'action': 'prepare', 'parent_id': parent['id']}, parent))
        return editors[name]

    def layout(name: str) -> tuple[str, dict[str, dict[str, Any]]]:
        """The record id of the layout of case ``name`` and the library records the reception service reads: a
        search's layout record (``editor_parent``), or none for an evaluation, published into the root's records
        (``evaluation_record``)."""
        if name not in layouts:
            _service()
            from eeglayoutlab.cli.science import read_json
            files = sorted((work / name).glob('*.result.json'))
            if len(files) != 1:
                raise RuntimeError(f'expected one result in {work / name}, found {len(files)}')
            run = read_json(str(files[0]))
            if run['service'] == 'radius-search':
                record = editor_parent(root, run)
                layouts[name] = (record['id'], {record['id']: record})
            else:
                layouts[name] = (evaluation_record(root, run), {})
        return layouts[name]

    order = {'search': 0, 'reception': 2}
    for case in sorted(cases, key=lambda c: order.get(c.command, 1)):
        if case.command == 'editor':
            captured[case.id] = editor_case(root, case, *editor(case.design))
            continue
        if case.command == 'reception':
            record_id, records = layout(case.design)
            captured[case.id] = reception_scores(run_reception(root, reception_request(case, record_id), records,
                                                               work / case.id))
            continue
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


def _definition(case: Case) -> dict[str, Any]:
    return {'command': case.command, 'options': list(case.options), 'design': case.design}


def _serialized(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=1) + '\n'


def add_cases(captured: dict[str, dict[str, Any]], path: Path = BASELINE) -> list[str]:
    """Append the cases of ``CASES`` that ``path`` lacks, with their ``captured`` scores, and return their ids.
    Recorded cases keep their definitions and scores byte for byte: the file must be in the form ``--write``
    gives, and a recorded case whose definition changed is refused."""
    text = path.read_text(encoding='utf-8')
    document = json.loads(text)
    if document.get('schema') != SCHEMA or _serialized(document) != text:
        raise ValueError(f'{path} is not in the form --write gives; refusing to rewrite it')
    changed = [case.id for case in CASES if case.id in document['cases']
               and document['cases'][case.id] != _definition(case)]
    if changed or set(document['cases']) != set(document['scores']):
        raise ValueError(f'{path}: recorded cases are defined differently: {", ".join(changed) or "cases/scores"}')
    added = [case for case in CASES if case.id not in document['scores']]
    for case in added:
        document['cases'][case.id] = _definition(case)
        document['scores'][case.id] = captured[case.id]
    if added:
        path.write_text(_serialized(document), encoding='utf-8')
    return [case.id for case in added]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--root', required=True, type=Path, help='scientific root (a scratch clone)')
    parser.add_argument('--work', required=True, type=Path, help='directory for designs and run outputs')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='write k64-baseline.json instead of comparing')
    mode.add_argument('--add', action='store_true',
                      help='record the cases k64-baseline.json lacks; recorded cases must match and stay as they are')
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
        sys.path.insert(0, str(PACKAGE_TREE))
        from eeglayoutlab.data.store import code_version
        document = {
            'schema': SCHEMA,
            'tolerance': TOLERANCE,
            'captured_with': {'eeglayoutlab': code_version(), 'platform': f'{platform.system()} {platform.machine()}'},
            'cases': {case.id: _definition(case) for case in CASES},
            'scores': captured,
        }
        BASELINE.write_text(_serialized(document), encoding='utf-8')
        print(f'wrote {BASELINE} ({len(captured)} cases)')
        return 0
    baseline = load_baseline()
    failed = 0
    missing = []
    for case_id, actual in captured.items():
        if case_id not in baseline['scores']:
            missing.append(case_id)
            failed += not args.add
            print(f"{'new ' if args.add else 'FAIL'} {case_id}")
            if not args.add:
                print('     not in the baseline; record it with --add')
            continue
        found = differences(baseline['scores'][case_id], actual, case_id, baseline['tolerance'])
        failed += bool(found)
        print(f"{'FAIL' if found else 'ok  '} {case_id}")
        for line in found[:20]:
            print(f'     {line}')
    for check in CONSISTENCY:
        report, found = consistency(check, captured)
        failed += bool(found)
        field, sensitivity, localization = (report[key] for key in
                                            ('field_relative', 'sensitivity_tail', 'localization_relative'))
        print(f"{'FAIL' if found else 'ok  '} {check.search} re-evaluated: field {field['search']:.15g} / "
              f"{field['evaluation']:.15g} (rel {field['relative_difference']:.2e}), sensitivity "
              f"{sensitivity['search']:.15g} / {sensitivity['evaluation']:.15g} "
              f"(rel {sensitivity['relative_difference']:.2e})")
        if 'interval' in localization:
            print(f"     localization: search {localization['search']:.6f}, seeds "
                  f"{', '.join(f'{v:.6f}' for v in localization['seeds'])} (sd {localization['sd']:.6f}, "
                  f"interval [{localization['interval'][0]:.6f}, {localization['interval'][1]:.6f}])")
        for line in found:
            print(f'     {line}')
    if args.add:
        if failed:
            print('nothing recorded: a recorded case or the consistency check failed')
            return 1
        added = add_cases(captured)
        print(f"recorded {len(added)} new cases in {BASELINE}: {', '.join(added) or 'none'}")
        return 0
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
