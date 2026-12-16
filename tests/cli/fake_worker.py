"""Deterministic fake worker for CLI parity tests (phase 3 slices 6 & 7).

Run as ``<python> -u -m eeglayoutlab.workers.<name>`` (or, under the Node host's rules, ``<python> -u
<root>/scripts/<name>.py``) via a tiny ``#!/bin/sh`` wrapper passed to ``--python``, in the root.
Reads the canonical JSON request from stdin and emits NDJSON events matching ``design_evaluation.py`` and
``run_local_radius_compute.py``, with failure and example-score modes controlled by ``EEG_FAKE_WORKER_MODE``.

Batch 3: like the real radius worker it takes a top-level ``time_limit_seconds`` (the run's time limit) off its input
before it reads the request; mode ``deadline`` makes a search result whose ``diagnostics.search_stop`` says the limit
cut it. With ``EEG_FAKE_WORKER_INPUT_LOG`` set, it appends each input it reads, as read, to that file.

The code a search reports (``provenance.code_sha256``, which the command line compares with the identity's ``code``
entry for entry): started as a module, the module's name with the digest of its file in the code tree the service
named (``EEGLAYOUTLAB_CODE_TREE``, else the root's ``src``), one entry of what a real worker reports for its whole
import closure (phase 4 plan, slices 5 and 13); started as a script, the script's path relative to the root, as the
Node host's worker named it. Mode ``bad_code_digest`` reports another digest.

The data files are read where a real worker reads them (``adapters.data_files``): in the directory of their package
that the service named, else under the root, so a root without data, as the installed form's (phase 4, slice 13,
step 4), is served from the store.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _emit(event: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(event) + '\n')
    sys.stdout.flush()


def _grid64(offset_x: float = 0.0) -> list[list[float]]:
    return [[offset_x + (i % 8) * 6.0, (i // 8) * 6.0, 20.0] for i in range(64)]


def _balanced_regions(region_count: int) -> list[int]:
    sizes = [64 // region_count + (1 if r < 64 % region_count else 0) for r in range(region_count)]
    return [r for r, sz in enumerate(sizes) for _ in range(sz)]


def _robustness_block(points: int = 64) -> dict[str, Any]:
    def summ(med: float, count: int) -> dict[str, Any]:
        return {'median': med, 'p10': med - 0.02, 'minimum': med - 0.05, 'count': count}

    if points < 64:  # standard/2 (plan 0005 slice 6): one single removal per electrode, two random levels
        block = _robustness_block()
        block['protocol'] = 'standard/2'
        block['dropout']['single']['candidate'] = [0.95] * points
        block['dropout']['random'] = [
            {'removed': removed, 'reference_removed': (128 * removed + points) // (2 * points), 'draws': 32,
             'candidate': summ(0.92 - 0.01 * i, 32), 'reference': summ(0.96 - 0.01 * i, 32)}
            for i, removed in enumerate((-(-points // 8), -(-points // 4)))]
        return block

    return {
        'protocol': 'standard/1',
        'snr_db': 20,
        'dropout': {
            'single': {'candidate': [0.95] * 64, 'reference': summ(0.98, 64)},
            'random': [
                {'removed': lvl, 'draws': 32, 'candidate': summ(0.92 - 0.01 * i, 32), 'reference': summ(0.96 - 0.01 * i, 32)}
                for i, lvl in enumerate((2, 4, 8))
            ],
        },
        'impedance': [
            {'log_sd': lvl, 'draws': 32, 'candidate': summ(0.93 - 0.02 * i, 32), 'reference': summ(0.97 - 0.02 * i, 32)}
            for i, lvl in enumerate((0.5, 1.0))
        ],
        'replacement': {
            'status': 'completed',
            'centre_mm': [0.0, 0.0, 40.0],
            'jitter_mm': 2,
            'table_id': 't' * 64,
            'levels': [
                {
                    'rms_mm': rms,
                    'trials': 16,
                    'rotation_deg': 2.5 * (i + 1),
                    'candidate': {
                        'completed': 16,
                        'rejected': 0,
                        'fixed_estimator': summ(0.85 - 0.04 * i, 16),
                        'redigitized': summ(0.91 - 0.02 * i, 16),
                        'displacement_rms_mm': float(rms),
                    },
                    'reference': {
                        'completed': 16,
                        'rejected': 0,
                        'fixed_estimator': summ(0.90 - 0.03 * i, 16),
                        'redigitized': summ(0.95 - 0.01 * i, 16),
                        'displacement_rms_mm': float(rms),
                    },
                }
                for i, rms in enumerate((5, 10))
            ],
        },
    }


def _design_result(root: Any, request: dict[str, Any], mode: str) -> dict[str, Any]:
    admission = json.loads((root / 'results/v2/current_surface_admissibility.json').read_text(encoding='utf-8'))
    xyz = [list(pt) for pt in request['design']['xyz_mm']]
    forward_mode = 'head_scalp_node_table' if request.get('head_id') else 'scalp_node_table'

    # Default deterministic nominal scores, or exact expected.json scores in examples mode.
    design_name = request['design'].get('name', '')
    head_id = request.get('head_id')
    drift = 1e-3 if mode == 'examples_drift' else 0.0
    expected: dict[str, Any] = {}

    if mode in ('examples_expected', 'examples_drift'):
        expected = json.loads((root / 'examples/expected.json').read_text(encoding='utf-8'))['scores']
        if head_id:
            # 11 heads ordered in heads.json: set case values so median/p10/p90 match expected.json!
            heads_order = [
                'ernie_xh', 'ixi002', 'ixi012', 'ixi013', 'ixi015', 'ixi017',
                'ixi019', 'ixi020', 'ixi035', 'ixi230', 'ixi231',
            ]
            idx = heads_order.index(head_id) if head_id in heads_order else 5
            ex3 = expected['03-cross-head']
            # For n=11 sorted values v[0..10], type-7 p10 is v[1], median is v[5], p90 is v[9]!
            f_p10, f_med, f_p90 = ex3['field_relative']['p10'], ex3['field_relative']['median'], ex3['field_relative']['p90']
            l_p10, l_med, l_p90 = (
                ex3['localization_relative']['p10'],
                ex3['localization_relative']['median'],
                ex3['localization_relative']['p90'],
            )
            f_vals = [f_p10 - 0.01, f_p10, (f_p10 + f_med) / 2, (f_p10 + f_med) / 2, (f_p10 + f_med) / 2,
                      f_med, (f_med + f_p90) / 2, (f_med + f_p90) / 2, (f_med + f_p90) / 2, f_p90, f_p90 + 0.01]
            l_vals = [l_p10 - 0.01, l_p10, (l_p10 + l_med) / 2, (l_p10 + l_med) / 2, (l_p10 + l_med) / 2,
                      l_med, (l_med + l_p90) / 2, (l_med + l_p90) / 2, (l_med + l_p90) / 2, l_p90, l_p90 + 0.01]
            field_rel = f_vals[idx] + drift
            sens_tail = 0.25
            loc_rel = l_vals[idx]
            med_mm, p90_mm = 20.0, 45.0
        elif design_name == 'standard64':
            s = expected['01-standard64']
            field_rel = s['field_relative'] + drift
            sens_tail = s['sensitivity_tail']
            loc_rel = s['localization_relative']
            med_mm = s['median_mm']
            p90_mm = s['p90_mm']
        elif len(xyz) == 8 and '04-eight-channel' in expected:  # example 4 (plan 0005 slice 16)
            s = expected['04-eight-channel']['evaluation']
            field_rel = s['field_relative'] + drift
            sens_tail = s['sensitivity_tail']
            loc_rel = s['localization_relative']
            med_mm = s['median_mm']
            p90_mm = s['p90_mm']
        else:
            s = expected['02-compact-search']['evaluation']
            field_rel = s['field_relative'] + drift
            sens_tail = s['sensitivity_tail']
            loc_rel = s['localization_relative']
            med_mm = s['median_mm']
            p90_mm = s['p90_mm']
    else:
        seed_offset = float(request.get('seed', 42)) * 0.0001
        field_rel = round(0.82 + seed_offset, 8)
        sens_tail = 0.74
        loc_rel = 0.79
        med_mm = 12.5
        p90_mm = 24.0

    ref_abs = 0.5
    field_abs = field_rel * ref_abs

    trials = []
    if request['action'] == 'perturb':
        for t_idx in range(4):
            moved_xyz = [[p[0] + 1.0, p[1], p[2]] for p in xyz]
            dists = []
            count = len(moved_xyz)  # one moved point per design point: 64, or K (plan 0005 slice 5)
            for a in range(count):
                for b in range(a + 1, count):
                    dx = moved_xyz[a][0] - moved_xyz[b][0]
                    dy = moved_xyz[a][1] - moved_xyz[b][1]
                    dz = moved_xyz[a][2] - moved_xyz[b][2]
                    dists.append((dx * dx + dy * dy + dz * dz) ** 0.5)
            trials.append({
                'index': t_idx,
                'status': 'completed',
                'requested_xyz_mm': moved_xyz,
                'xyz_mm': moved_xyz,
                'candidate_bank_indices': list(range(t_idx, t_idx + count)),
                'region_indices': list(request['design']['region_indices']),
                'minimum_chord_distance_mm': min(dists),
                'actual_max_mm': 1.0,
                'actual_mean_mm': 1.0,
                'target_error_max_mm': 0.0,
                'unchanged_fraction': 0.0,
                'field_relative': field_rel - 0.01 * (t_idx + 1),
                'fixed_estimator_field_relative': field_rel - 0.02 * (t_idx + 1),
            })

    out: dict[str, Any] = {
        'schema': 'design-evaluation/1',
        'status': 'completed',
        'forward_mode': forward_mode,
        'request': request,
        'projection_max_mm': 0.0,
        'evaluated_xyz_mm': xyz,
        'nominal': {
            'field_relative': field_rel,
            'field_absolute': field_abs,
            'reference_field_absolute': ref_abs,
            'sensitivity_tail': sens_tail,
            'localization_relative': loc_rel,
            'median_mm': med_mm,
            'p90_mm': p90_mm,
            'reference_median_mm': 10.5,
            'reference_p90_mm': 21.0,
        },
        'trials': trials,
        'provenance': {
            'surface_admissibility_sha256': admission['sha256'],
            'surface_admissibility_version': admission['schema_version'],
            'candidate_count': 256,
        },
    }
    if request.get('robustness'):
        out['robustness'] = _robustness_block(len(xyz))
        if request['robustness'] == 'standard/2' and len(xyz) == 8 and '04-eight-channel' in expected:
            _example4_robustness(out['robustness'], expected['04-eight-channel']['robustness'], drift)
    return out


def _example4_robustness(block: dict[str, Any], want: dict[str, Any], drift: float) -> None:
    """Example 4's compared robustness scores put into the synthetic standard/2 block of 8 points: the worst single
    removal, the random levels by ``removed`` and the impedance levels by ``log_sd``."""
    def summary(median: float) -> dict[str, Any]:  # ordered as the result check wants: minimum <= p10 <= median
        return {'median': median, 'p10': median - 0.02, 'minimum': median - 0.05, 'count': 32}

    worst = want['single_removal_minimum'] + drift
    block['dropout']['single']['candidate'] = [worst + 0.01 * (i % 3) for i in range(8)]
    for level in block['dropout']['random']:
        level['candidate'] = summary(want[f"random_removed_{level['removed']}_median"] + drift)
    for level in block['impedance']:
        name = '0.5' if level['log_sd'] == 0.5 else '1'
        level['candidate'] = summary(want[f'impedance_log_sd_{name}_median'] + drift)


def _radius_result(root: Any, request: dict[str, Any], mode: str) -> dict[str, Any]:
    pointer_path = root / 'results/v2/current_multiregion_bank.json'
    pointer = json.loads(pointer_path.read_text(encoding='utf-8'))
    admission_path = root / 'results/v2/current_surface_admissibility.json'
    admission = json.loads(admission_path.read_text(encoding='utf-8'))

    here = Path.cwd()
    code_sha = {code_name(here): '0' * 64 if mode == 'bad_code_digest' else _sha_file(code_file(here))}
    provenance = {
        'algorithm_version': 'strict-radius-local/3-external-exposure',
        'pointer_sha256': _sha_file(pointer_path),
        'bank_path': pointer['path'],
        'bank_sha256': pointer['sha256'],
        'geometry_path': pointer['candidates'],
        'geometry_sha256': _sha_file(root / pointer['candidates']),
        'bank_report_sha256': _sha_file(root / pointer['report']),
        'surface_admissibility_path': admission['path'],
        'surface_admissibility_sha256': admission['sha256'],
        'surface_admissibility_version': admission['schema_version'],
        'code_sha256': code_sha,
    }
    if mode == 'no_layout':
        return {'status': 'no_layout', 'request': request, 'provenance': provenance}

    regions = int(request['region_count'])
    total = int(request.get('electrode_count', 64))
    xyz = _grid64(5.0)[:total]
    if request.get('allocation_mode') == 'adaptive':
        sizes = [4] * (regions - 1) + [total - 4 * (regions - 1)]
        reg_indices = [r for r, sz in enumerate(sizes) for _ in range(sz)]
    else:
        sizes = [total // regions + (1 if r < total % regions else 0) for r in range(regions)]
        reg_indices = [r for r, sz in enumerate(sizes) for _ in range(sz)]
    if mode in ('examples_expected', 'examples_drift'):
        expected = json.loads((root / 'examples/expected.json').read_text(encoding='utf-8'))['scores']
        # Example 4 (plan 0005 slice 16) is the 8-electrode search; every other search is example 2's.
        example = '04-eight-channel' if total == 8 and '04-eight-channel' in expected else '02-compact-search'
        s = expected[example]['search']
        metrics = {
            'field_relative': s['field_relative'],
            'sensitivity_tail': s['sensitivity_tail'],
            'localization_relative': s['localization_relative'],
            'conditional_global': s['conditional_global'],
        }
        area = s['union_area_cm2']
    else:
        metrics = {
            'field_relative': 0.80,
            'sensitivity_tail': 0.65,
            'localization_relative': 0.72,
            'conditional_global': 0.65,
        }
        area = 48.5

    return {
        'status': 'completed',
        'request': request,
        'layout': {
            'xyzMm': xyz,
            'referenceXyzMm': _grid64(0.0),
            'regionIndices': reg_indices,
        },
        'geometry': {
            'union_connected_component_count': regions,
            'common_graph_radius_mm': float(request['radius_mm']),
            'union_area_cm2': area,
        },
        'metrics': metrics,
        'provenance': provenance,
    }


def worker_file(root: Path) -> str:
    """The worker this process stands in for, as a file relative to the root: ``-m <module>`` names a module of the
    root's ``src`` (how the command line starts a worker), anything else is a script's path under the root (how the
    Node host started one, which the comparisons with its recordings still do)."""
    if sys.argv[1] == '-m':
        return 'src/' + sys.argv[2].replace('.', '/') + '.py'
    return os.path.relpath(os.path.realpath(sys.argv[1]), os.path.realpath(root))


def code_file(root: Path) -> Path:
    """The file of this worker's code: a module's in the code tree the service named (``EEGLAYOUTLAB_CODE_TREE``,
    else the root's ``src``), a script's under the root."""
    worker = worker_file(root)
    tree = os.environ.get('EEGLAYOUTLAB_CODE_TREE')
    if sys.argv[1] == '-m' and tree:
        return Path(tree) / worker[len('src/'):]
    return root / worker


class _DataFiles:
    """``root`` as a real worker reads its data files (``adapters.data_files``, its rule written again: a test root's
    code tree, which this process imports from, may hold a stand-in of that module): a file of a package in the
    directory the service named for the package (``EEGLAYOUTLAB_DATA_PACKAGES``), one of ``base`` there only where
    it is there, anything else under the root."""

    def __init__(self, root: Path):
        self.root = root
        lines = os.environ.get('EEGLAYOUTLAB_DATA_PACKAGES', '').split('\n')
        self.packages = dict(line.split('=', 1) for line in lines if line)

    def __truediv__(self, relative: str) -> Path:
        parts = Path(os.path.normpath(relative)).parts
        name = 'base'
        if parts[:3] == ('results', 'v2', 'heads') and len(parts) > 3:
            name = f'head-{parts[3]}'
        elif parts[:3] in (('results', 'v2', 'current_scalp_node_table.json'), ('results', 'v2', 'scalp_node_table')):
            name = 'scalp-node-table'
        elif parts[:3] == ('results', 'v2', 'scalp_node_table_scenarios') and len(parts) > 3:
            name = f'scalp-node-table-{parts[3]}'
        directory = self.packages.get(name)
        if directory is not None and (name != 'base' or os.path.lexists(Path(directory) / relative)):
            return Path(directory) / relative
        return self.root / relative


def code_name(root: Path) -> str:
    """The name this process reports its own code under: the module it was started as (``-m <module>``), which is
    how the identity of the service's own rules names code; else the script's path relative to the root, which is
    how the Node host's identity did."""
    if sys.argv[1] == '-m':
        return sys.argv[2]
    return worker_file(root)


def main() -> int:
    # The installed form starts a module through ``jobs.launch.LOADER``: ``-c <loader> <module> ...``, which this
    # process reads as the ``-m <module> ...`` it stands for (phase 4, slice 13).
    if sys.argv[1] == '-c' and len(sys.argv) > 3:
        sys.argv[1:4] = ['-m', sys.argv[3]]
    root = Path.cwd()
    script = worker_file(root)
    raw_stdin = sys.stdin.read()
    request = json.loads(raw_stdin)
    mode = os.environ.get('EEG_FAKE_WORKER_MODE', 'ok')
    if os.environ.get('EEG_FAKE_WORKER_INPUT_LOG'):
        with open(os.environ['EEG_FAKE_WORKER_INPUT_LOG'], 'a', encoding='utf-8') as handle:
            handle.write(raw_stdin.strip() + '\n')
    limit = None
    if script.endswith('radius_compute.py') and isinstance(request, dict):
        limit = request.pop('time_limit_seconds', None)

    _emit({'type': 'progress', 'progress': 0.25, 'message': 'step 1'})
    _emit({'type': 'progress', 'progress': 1.0, 'message': 'done'})

    if mode == 'error_event':
        sys.stderr.write('ignored stderr line\n')
        sys.stderr.flush()
        _emit({'type': 'error', 'message': 'synthetic worker error event'})
        return 1
    if mode == 'error_code':  # an error line with a code (``EEG_FAKE_WORKER_CODE``), as a plugin's failure gives
        _emit({'type': 'error', 'message': 'synthetic worker error with a code',
               'code': os.environ.get('EEG_FAKE_WORKER_CODE', 'plugin_failed')})
        return 1
    if mode == 'stderr_only':
        sys.stderr.write('first line\nfinal diagnostic line\n')
        sys.stderr.flush()
        return 1
    if mode == 'silent_exit':
        return 3
    if mode == 'invalid_result':
        _emit({'type': 'result', 'result': {'schema': 'wrong', 'status': 'completed'}})
        return 0
    if mode == 'fail_case_seed_43' and request.get('seed') == 43:
        _emit({'type': 'error', 'message': 'seed 43 failed'})
        return 1

    if script.endswith('design_evaluation.py'):
        if mode == 'mutate_input_during_run':
            # The source inputs of the synthetic root: in ``data/external`` under the service's rules, in ``data``
            # under the Node host's (``key_parity_support.data_dir``).
            target = next(path for path in (root / 'data/external/sources.npz', root / 'data/sources.npz')
                          if path.is_file())
            target.write_text('mutated during worker execution', encoding='utf-8')
        _emit({'type': 'result', 'result': _design_result(_DataFiles(root), request, mode)})
        return 0
    if script.endswith('run_local_radius_compute.py'):
        result = _radius_result(_DataFiles(root), request, mode)
        if mode == 'deadline':
            result['diagnostics'] = {'search_stop': {
                'work_units': 1000, 'work_budget_units': 12000000, 'budget_reached': False, 'deadline_reached': True,
                'time_limit_seconds': 135 if limit is None else limit}}
        _emit({'type': 'result', 'result': result})
        return 0
    if script.endswith('eeg_data.py'):
        action = request.get('action')
        if action == 'summary':
            rec_path = str(request['path'])
            if mode == 'fail_second_recording' and 'rec2' in rec_path:
                _emit({'type': 'error', 'message': 'corrupted EDF header in rec2'})
                return 1
            channels = ['Fp1', 'Fp2', 'F3', 'F4', 'C3', 'C4', 'P3', 'P4', 'O1', 'O2', 'Fz', 'Cz']
            n = len(channels)
            digest = hashlib.sha256(rec_path.encode('utf-8')).hexdigest()
            cov = [[(1.5 if i == j else 0.25 / (abs(i - j) + 1.0)) for j in range(n)] for i in range(n)]
            _emit({
                'type': 'result',
                'result': {
                    'schema': 'eeg-covariance-summary/1',
                    'label': request.get('label'),
                    'channels': channels,
                    'xyz_mm': [[float(i), float(i * 2), 20.0] for i in range(n)],
                    'covariance': cov,
                    'bad_channels': [],
                    'skipped_channels': [],
                    'epochs': {'total': 20, 'analysed': 19, 'used': 18, 'rejected': 1},
                    'processing': {'band_hz': list(request['band_hz']), 'epoch_s': request['epoch_s']},
                    'source': {
                        'file': Path(rec_path).name,
                        'bytes': 4096,
                        'duration_s': 40,
                        'sha256': digest,
                        'recording_sha256': digest,
                        'files': [{'role': 'entry', 'file': Path(rec_path).name, 'bytes': 4096, 'sha256': digest}],
                    },
                },
            })
            return 0
        if action == 'prior':
            files = list(request['files'])
            channels = ['Fp1', 'Fp2', 'F3', 'F4', 'C3', 'C4', 'P3', 'P4', 'O1', 'O2', 'Fz', 'Cz']
            n = len(channels)
            indep = mode == 'prior_independent'
            held_out = (
                {
                    'summaries': len(files),
                    'prior_better_count': len(files) - 1,
                    'selected_shrinkage': 0.25,
                }
                if len(files) >= 3
                else None
            )
            cmat = [[(1.2 if i == j else 0.15) for j in range(n)] for i in range(n)]
            amat = [[(1.0 if i == j else 0.10) for j in range(n)] for i in range(n)]
            _emit({
                'type': 'result',
                'result': {
                    'schema': 'eeg-data-prior/1',
                    'id': 'deadbeef01234567',
                    'regions': ['frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other'],
                    'channels': channels,
                    'band_hz': [1, 40],
                    'request': {
                        'region_gain': [1.25, 0.95, 1.1, 0.85, 1.05, 0.9, 1.0],
                        'rho': 0.0 if indep else 0.35,
                        'length_mm': None if indep else 20,
                    },
                    'fit': {'summaries': len(files), 'held_out': held_out},
                    'channel_model': {'data_prior': cmat, 'area_prior': amat},
                },
            })
            return 0

    sys.stderr.write(f'unexpected script {script}\n')
    return 2


if __name__ == '__main__':
    sys.exit(main())
