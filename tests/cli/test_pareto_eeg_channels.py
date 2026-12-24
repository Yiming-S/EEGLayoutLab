"""Byte-parity tests for Phase 3 Slices 11 & 12: ``pareto``, ``eeg-summary``, ``prior`` and ``channels``."""
from __future__ import annotations

import json
import math
from pathlib import Path
import stat
import sys
from typing import Any

import pytest

from eeglayoutlab.core.recordings.channel_subset import channel_subsets, generator
from eeglayoutlab.core.decision import (
    aggregate_seeds, comparison_group, dominates, is_standard64_reference, pareto_analysis, pareto_ranks, seed_group,
    seed_index_of,
)
from eeglayoutlab.core.pareto import robustness_summary_from_block, summary_objectives
from eeglayoutlab.figures.channel_subset import channel_subset_figure_svg
from eeglayoutlab.schemas import jsjson

from .cli_support import (
    ROOT, needs_node, node_in_english, run_node_cli, run_node_driver,
    run_python_cli_inproc, run_python_cli_subprocess, tree_bytes,
)

DRIVER = Path(__file__).resolve().parent / 'parity/channels_pareto.mjs'
FAKE_WORKER = Path(__file__).resolve().parent / 'fake_worker.py'

NAMES_16 = [
    'Fp1', 'Fp2', 'F7', 'F3', 'Fz', 'F4', 'F8',
    'T7', 'C3', 'Cz', 'C4', 'T8', 'P3', 'Pz', 'P4', 'O1',
]


def _make_fake_python(tmp_path: Path) -> Path:
    wrapper = tmp_path / 'fake-python'
    wrapper.write_text(
        f'#!/bin/sh\nif [ "$1" = "-u" ]; then shift; fi\nexec "{sys.executable}" "{FAKE_WORKER}" "$@"\n',
        encoding='utf-8',
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return wrapper


def _synthetic_cli_root(root: Path) -> Path:
    (root / 'configs').mkdir(parents=True, exist_ok=True)
    (root / 'src/compact_eeg').mkdir(parents=True, exist_ok=True)
    return root


def _spd_covariance(seed: int, n: int = len(NAMES_16), factors: int = 4) -> list[list[float]]:
    rng = generator(seed)

    def normal() -> float:
        return math.sqrt(-2.0 * math.log(1.0 - rng())) * math.cos(2.0 * math.pi * rng())

    f_mat = [[normal() for _ in range(factors)] for _ in range(n)]
    out: list[list[float]] = []
    for i in range(n):
        row: list[float] = []
        for j in range(n):
            s = 0.0
            for k in range(factors):
                s += f_mat[i][k] * f_mat[j][k]
            if i == j:
                s += 0.05 + 0.1 * rng()
            row.append(s)
        out.append(row)
    return out


def _summary(
    label: str,
    cov: list[list[float]],
    names: list[str] = NAMES_16,
    band: list[int] | None = None,
    rec_sha: str | None = None,
) -> dict[str, Any]:
    src: dict[str, Any] = {
        'file': f'{label}.edf',
        'sha256': label.encode('utf-8').hex().ljust(64, '0')[:64],
    }
    if rec_sha is not None:
        src['recording_sha256'] = rec_sha
    return {
        'schema': 'eeg-covariance-summary/1',
        'label': label,
        'channels': list(names),
        'covariance': cov,
        'processing': {'band_hz': band or [1, 40]},
        'source': src,
    }


def _svg_text_for(report: dict[str, Any]) -> dict[str, Any]:
    held_out = len(report['test']) > 0
    standard = report['standard_10_20']
    b0 = jsjson.number_to_string(float(report['band_hz'][0]))
    b1 = jsjson.number_to_string(float(report['band_hz'][1]))
    return {
        'title': 'Reconstruction error of channel subsets',
        'subtitle': ' · '.join([
            'Mean held-out error' if held_out else 'Training error',
            f"{len(report['universe'])} shared channels",
            f'{b0}–{b1} Hz',
        ]),
        'xLabel': 'Channels in the subset',
        'yLabel': 'Unexplained variance (lower is better)',
        'names': {
            'data': 'Greedy on the data',
            'data_prior': 'Greedy on the data-prior model',
            'area_prior': 'Greedy on the area-prior model',
            'random': 'Random subsets, median and P10–P90',
            'standard': f"10-20 system ({standard['count']})" if standard else '',
        },
        'channels': lambda count: f'{count} channels',
        'caption': [
            'Error is the unexplained variance fraction of the average-referenced shared channels. '
            'Each subset is recorded against one of its own channels; the reconstructor is fitted on '
            'the training summaries.',
            (
                "Curves are the mean held-out error; the band is the P10–P90 of the random subsets' "
                'mean held-out error over draws. The data-greedy curve includes the size of the 10-20 subset.'
                if held_out
                else 'Without held-out summaries the curves are training errors, optimistic for greedy '
                "selection on the data; the band is the P10–P90 of the random subsets' training error."
            ),
        ],
    }


def _k_block(count: int) -> dict[str, Any]:
    """A robustness block of ``count`` electrodes: standard/2 levels ceil(K/8) and ceil(K/4) (plan 0005 decision K5), or
    standard/1's 2, 4 and 8 at 64."""
    levels = [2, 4, 8] if count == 64 else [-(-count // 8), -(-count // 4)]
    return {
        'protocol': 'standard/1' if count == 64 else 'standard/2',
        'dropout': {'random': [{'removed': removed, 'candidate': {'median': 0.95 - 0.01 * i}, 'reference': {'median': 0.99}}
                               for i, removed in enumerate(levels)]},
        'impedance': [{'log_sd': 1, 'candidate': {'median': 0.9}, 'reference': {'median': 0.94}}],
    }


def _seed_entry(item: str, seed: int, field: Any, group: Any = 'g', extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """An entry of ``aggregateSeeds``: its field (``None`` leaves the objective out), sensitivity and count."""
    values: dict[str, Any] = {'sensitivity': 0.2, 'electrode_count': 8, **(extra or {})}
    if field is not None:
        values['field'] = field
    return {'item': item, 'values': values, 'group': group, 'seed': seed}


def test_changing_only_the_held_out_recording_preserves_selection_and_training_errors():
    train = _summary('train', _spd_covariance(101))
    prior = {
        'schema': 'eeg-data-prior/1', 'id': '0123456789abcdef', 'channels': NAMES_16, 'band_hz': [1, 40],
        'inputs': [train['source']],
        'channel_model': {'data_prior': _spd_covariance(201), 'area_prior': _spd_covariance(202)},
    }

    def report(held):
        return channel_subsets(training=[train], test=[held], prior=prior, counts=[4, 8], draws=10, seed=7)

    first = report(_summary('held-a', _spd_covariance(104)))
    second = report(_summary('held-b', _spd_covariance(105)))
    assert first['prior']['independent_of_test'] is second['prior']['independent_of_test'] is True
    for name in ('data', 'data_prior', 'area_prior'):
        a, b = first['methods'][name], second['methods'][name]
        assert a['order'] == b['order']
        for left, right in zip(a['counts'], b['counts'], strict=True):
            assert left['channels'] == right['channels']
            assert left['train_error'] == right['train_error']
            assert left['test_error'] != right['test_error']


@needs_node
def test_mulberry32_pareto_and_channel_subsets_match_node_byte_for_byte(tmp_path: Path) -> None:
    train_a = _summary('s1', _spd_covariance(101))
    train_b = _summary('s2', _spd_covariance(102))
    train_partial = _summary('s3', [r[1:] for r in _spd_covariance(103)[1:]], NAMES_16[1:])
    held_a = _summary('h1', _spd_covariance(104))
    held_b = _summary('h2', _spd_covariance(105))
    held_skip = _summary('h3', [r[:-1] for r in _spd_covariance(106)[:-1]], NAMES_16[:-1])

    prior_doc = {
        'schema': 'eeg-data-prior/1',
        'id': '0123456789abcdef',
        'channels': NAMES_16[:15],
        'band_hz': [1, 40],
        'channel_model': {
            'data_prior': [r[:15] for r in _spd_covariance(201)[:15]],
            'area_prior': [r[:15] for r in _spd_covariance(202)[:15]],
        },
    }

    subset_cases = [
        # Training + held-out + prior + multiple counts
        {'options': {'training': [train_a, train_b], 'test': [held_a, held_b, held_skip], 'prior': prior_doc, 'counts': [4, 2, 8], 'draws': 60, 'seed': 7}},
        # Training only (no held-out, single count -> range line in SVG)
        {'options': {'training': [train_a, train_b], 'counts': [5], 'draws': 40, 'seed': 42}},
        # 90% channel presence with skipped training summary
        {'options': {'training': [_summary(f't{i}', _spd_covariance(300 + i)) for i in range(9)] + [train_partial], 'draws': 25, 'seed': 3}},
        # Invalid recording overlap error message
        {'options': {'training': [train_a], 'test': [train_a], 'counts': [3], 'draws': 10}},
        # Invalid band mismatch
        {'options': {'training': [train_a], 'test': [_summary('bad', _spd_covariance(9), NAMES_16, [8, 30])]}},
        # Invalid count out of range
        {'options': {'training': [train_a], 'counts': [16]}},
        # A recording hash with a trailing newline is no hash, on both sides (Python's `$` matched before a newline)
        {'options': {'training': [train_a], 'test': [{**held_a, 'source': {**held_a['source'], 'recording_sha256': 'c3' * 32 + '\n'}}],
                     'counts': [3], 'draws': 10}},
    ]

    # The prior and the test set: the summaries a prior was fitted on (its ``inputs``) are compared with the test
    # recordings by recording hash when both have one, by entry-file hash otherwise, never by file name. ``expect``:
    # ``[file]`` refused as fitted on that test recording, ``'malformed'`` refused as no prior, ``'absent'`` no
    # ``independent_of_test``, otherwise its value.
    def fitted(s: dict[str, Any]) -> dict[str, Any]:
        """An entry of a prior's ``inputs``, as ``eeglayoutlab prior`` writes it."""
        src = s['source']
        return {'label': s['label'], 'file': src['file'], 'sha256': src['sha256'], 'channels': len(s['channels']),
                'epochs_used': 100, **({'recording_sha256': src['recording_sha256']} if 'recording_sha256' in src else {})}

    def fitted_on(inputs: Any) -> dict[str, Any]:
        return {**prior_doc, 'inputs': inputs}

    rec_a = _summary('r1', _spd_covariance(111), rec_sha='a1' * 32)
    rec_b = _summary('r2', _spd_covariance(112), rec_sha='b2' * 32)
    rec_held = _summary('r3', _spd_covariance(113), rec_sha='c3' * 32)
    renamed = {**rec_held, 'label': 'renamed', 'source': {**rec_held['source'], 'file': 'renamed.edf'}}
    same_name = _summary('r4', _spd_covariance(114), rec_sha='d4' * 32)
    same_name['source']['file'] = 'r3.edf'
    legacy_held = _summary('r5', _spd_covariance(115))  # v0.2.0: no recording_sha256
    multi_held = _summary('r6', _spd_covariance(116), rec_sha='e5' * 32)
    training_inputs = [fitted(rec_a), fitted(rec_b)]
    pair = {'training': [rec_a, rec_b], 'counts': [3], 'draws': 10}
    without = {k: v for k, v in fitted(rec_held).items() if k != 'recording_sha256'}
    subset_cases += [{'options': options, 'expect': expect} for options, expect in (
        # Fitted on a test recording (its hash in capitals): refused.
        ({**pair, 'test': [rec_held], 'prior': fitted_on([*training_inputs, {**fitted(rec_held), 'recording_sha256': 'C3' * 32}])},
         ['r3.edf']),
        # Fitted on the training summaries: allowed, and checked.
        ({**pair, 'test': [rec_held], 'prior': fitted_on(training_inputs)}, True),
        # Fitted on other recordings.
        ({**pair, 'test': [rec_held], 'prior': fitted_on([fitted(same_name), fitted(legacy_held)])}, True),
        # No inputs (a hand-made prior): independence cannot be checked.
        ({**pair, 'test': [rec_held], 'prior': prior_doc}, None),
        # A prior of v0.2.0 lists no recording hash: the entry-file hash decides.
        ({**pair, 'test': [rec_held], 'prior': fitted_on([*training_inputs, without])}, ['r3.edf']),
        # A test summary of v0.2.0, a prior input with a recording hash: the entry-file hash decides.
        ({**pair, 'test': [legacy_held], 'prior': fitted_on([{**fitted(legacy_held), 'recording_sha256': '0f' * 32}])},
         ['r5.edf']),
        # A renamed test recording is still the recording the prior was fitted on.
        ({**pair, 'test': [rec_held, renamed], 'prior': fitted_on([*training_inputs, fitted(rec_held)])}, ['r3.edf']),
        ({**pair, 'test': [renamed], 'prior': fitted_on([*training_inputs, fitted(rec_held)])}, ['renamed.edf']),
        # The file name of a fitted summary, another content: another recording.
        ({**pair, 'test': [same_name], 'prior': fitted_on([*training_inputs, fitted(rec_held)])}, True),
        # Multi-file recordings: the same entry file, other sample files.
        ({**pair, 'test': [multi_held], 'prior': fitted_on([{**fitted(multi_held), 'recording_sha256': 'f6' * 32}])}, True),
        # A held-out summary left out for a missing channel is still a test recording.
        ({**pair, 'test': [held_skip], 'prior': fitted_on([fitted(held_skip)])}, ['h3.edf']),
        # The prior is checked after the training/test split and before the band.
        ({**pair, 'test': [rec_a], 'prior': fitted_on([fitted(rec_a)])}, 'split'),
        ({**pair, 'test': [_summary('r3', _spd_covariance(113), band=[8, 30], rec_sha='c3' * 32)],
          'prior': fitted_on([fitted(rec_held)])}, ['r3.edf']),
        # Without a test set nothing is checked: the report is the one of before.
        ({**pair, 'prior': fitted_on([*training_inputs, 'not an input'])}, 'absent'),
        # Inputs that are no list of summaries with an entry-file sha256: no prior.
        *(({**pair, 'test': [rec_held], 'prior': fitted_on(bad)}, 'malformed') for bad in (
            None, {}, [], 'r1.edf', ['a1' * 32], [[fitted(rec_a)]], [{'file': 'r3.edf'}], [{'sha256': 5}],
            [fitted(rec_a), {'sha256': 'x', 'recording_sha256': None}], [{'sha256': 'x', 'recording_sha256': 'c3'}],
            [{'sha256': 'x', 'recording_sha256': 'c3' * 32 + '\n'}])),
    )]

    pareto_items = [
        {'item': 'a', 'values': {'field': 0.9, 'sensitivity': 0.8, 'localization': 0.7, 'p90': 10.0}},
        {'item': 'b', 'values': {'field': 0.8, 'sensitivity': 0.85, 'localization': 0.75, 'p90': 8.5}},
        {'item': 'c', 'values': {'field': 0.7, 'sensitivity': 0.6, 'localization': 0.5, 'p90': 12.0}},
        {'item': 'd', 'values': {'field': 0.95, 'sensitivity': 0.9, 'localization': None, 'p90': None}},
        # Exact tie on rank + tie within 1e-13
        {'item': 'e', 'values': {'field': 0.9, 'sensitivity': 0.8 - 1e-13, 'localization': 0.7, 'p90': 10.0}},
    ]
    pareto_cases = [
        {'items': pareto_items, 'objectives': ['field', 'p90']},
        {'items': pareto_items, 'objectives': ['field', 'sensitivity', 'localization']},
        {'items': pareto_items, 'objectives': ['p90']},
        {'items': pareto_items, 'objectives': []},
        {'items': pareto_items, 'objectives': ['field', 'field']},
    ]

    group_cases = [
        {'dataset_id': 'offline_radius', 'status': 'completed', 'compatible': True, 'request': None},
        {'dataset_id': 'cache', 'status': 'completed', 'compatible': False, 'request': None},
        {'dataset_id': 'design_evaluation', 'status': 'completed', 'compatible': True, 'request': None},
        {'dataset_id': 'strict_area', 'status': 'completed', 'compatible': True, 'request': None, 'evaluation_condition': {'head_id': 'ixi002'}},
        {'dataset_id': 'cache', 'status': 'completed', 'compatible': True, 'request': {'data_prior': {'rho': 0.0, 'length_mm': None, 'region_gain': [1] * 7}}},
        # Plan 0006, slice 6: a plugin's noise model groups by the identity of its code too, with or without a summary.
        *({'dataset_id': 'design_evaluation', 'status': 'completed', 'compatible': True, 'request': None,
           'evaluation_condition': {'noise_model': {'kind': 'plugin', 'id': 'example.exponential', 'options': {'length_mm': 30}}},
           **extensions} for extensions in (
            {'extensions': {'noise_models:example.exponential': {'identity_sha256': 'a' * 64}}},
            {'extensions': {'metrics:example.coverage': {'identity_sha256': 'b' * 64}}}, {})),
        {'dataset_id': 'design_evaluation', 'status': 'completed', 'compatible': True, 'request': None,
         'evaluation_condition': {'noise_model': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}},
         'extensions': {'metrics:example.coverage': {'identity_sha256': 'b' * 64}}},
        # Malformed plugin rows: the kind alone makes a plugin's group, and anything but a string identity is null.
        *({'dataset_id': 'design_evaluation', 'status': 'completed', 'compatible': True, 'request': None,
           'evaluation_condition': {'noise_model': noise}, 'extensions': extensions} for noise, extensions in (
            ({'kind': 'plugin', 'id': 5, 'options': {}}, {'noise_models:5': {'identity_sha256': 'a' * 64}}),
            ({'kind': 'plugin', 'options': {}}, {'noise_models:undefined': {'identity_sha256': 'a' * 64}}),
            ({'kind': 'plugin', 'id': None}, {'noise_models:null': {'identity_sha256': 'a' * 64}}),
            ({'kind': 'plugin', 'id': 'x.y'}, {'noise_models:x.y': {'identity_sha256': 7}}),
            ({'kind': 'plugin', 'id': 'x.y'}, {'noise_models:x.y': {'identity_sha256': ['a' * 64]}}),
            ({'kind': 'plugin', 'id': 'x.y'}, {'noise_models:x.y': {'identity_sha256': None}}),
            ({'kind': 'plugin', 'id': 'x.y'}, {'noise_models:x.y': 'a' * 64}),
            ({'kind': 'plugin', 'id': 'x.y'}, {'noise_models:x.y': ['a' * 64]}),
            ({'kind': 'plugin', 'id': 'x.y'}, ['a' * 64]),
            ({'kind': 'plugin', 'id': 'x.y'}, 'noise_models:x.y'),
            ({'kind': 'Plugin', 'id': 'x.y'}, {'noise_models:x.y': {'identity_sha256': 'a' * 64}}))),
    ]

    rob_block = {
        'protocol': 'standard/1',
        'dropout': {'random': [{'removed': 4, 'candidate': {'median': 0.91}, 'reference': {'median': 0.95}}]},
        'impedance': [{'log_sd': 1, 'candidate': {'median': 0.89}, 'reference': {'median': 0.94}}],
        'replacement': {
            'status': 'completed',
            'levels': [{
                'rms_mm': 10,
                'candidate': {'fixed_estimator': {'median': 0.82}, 'redigitized': {'median': 0.88}},
                'reference': {'fixed_estimator': {'median': 0.90}, 'redigitized': {'median': 0.93}},
            }],
        },
    }
    summary_obj_cases = [
        {
            'metrics': {'field_relative': 0.9, 'sensitivity_tail': 0.8, 'localization_relative': 0.7, 'p90_mm': 11.2},
            'geometry': {'union_area_cm2': 32.5},
            'robustness': robustness_summary_from_block(rob_block),
        },
        {'metrics': {'field_relative': 0.85}, 'geometry': None},
        # Plan 0005 slice 12: the caller's electrode count and the dropout of ceil(K/8) electrodes.
        {'metrics': {'field_relative': 0.62}, 'geometry': None, 'electrode_count': 8,
         'robustness': robustness_summary_from_block(_k_block(8))},
        {'metrics': {'field_relative': 0.66}, 'geometry': None, 'electrode_count': 16,
         'robustness': robustness_summary_from_block(_k_block(16))},
        {'metrics': {'field_relative': 0.7}, 'geometry': None, 'electrode_count': 32,
         'robustness': robustness_summary_from_block(_k_block(32))},
        {'metrics': {'field_relative': 1}, 'geometry': None, 'electrode_count': 64,
         'robustness': robustness_summary_from_block(_k_block(64))},
        {'metrics': {'field_relative': 1}, 'geometry': None, 'electrode_count': 64,
         'robustness': robustness_summary_from_block({key: value for key, value in _k_block(64).items() if key != 'protocol'})},
        {'metrics': {'field_relative': 0.6}, 'geometry': None, 'electrode_count': 12,
         'robustness': robustness_summary_from_block({**_k_block(12), 'dropout': {'random': []}})},
        {'metrics': {'field_relative': 0.6}, 'geometry': None, 'electrode_count': 'eight',
         'robustness': robustness_summary_from_block({**_k_block(24), 'dropout': {'random': [{'removed': 3, 'candidate': None}]}})},
        {'metrics': None, 'geometry': None, 'electrode_count': 24.0},
    ]
    entry = _seed_entry
    aggregate_cases = [
        [],
        [entry('a', 0, 0.1)],
        [entry('s2', 2, 0.3), entry('alone', 0, 0.9, None), entry('s0', 0, 0.1), entry('again', 2, 0.5),
         entry('s1', 1, 0.2), entry('other', 0, 0.4, 'h'), entry('gap', 3, None), entry('late', 4, 0.7)],
        [entry('b', 2, 0.3), entry('a', 0, 0.1), entry('c', 1, 0.2)],
        [entry('x', 0, 0.1, 'g', {'p90': 9}), entry('y', 1, 0.3, 'g', {'p90': 11.5, 'area': 3})],
        [entry('m', 1, -0.0), entry('n', 0, 0.0)],
    ]
    aggregated_pareto_cases = [
        {'entries': [entry('a', 0, 0.1), entry('b', 1, 0.3), entry('c', 0, 0.25, 'h'), entry('d', 1, None, 'h')],
         'objectives': ['field', 'electrode_count']},
        {'entries': aggregate_cases[2], 'objectives': ['field']},
    ]
    reference_cases = [
        {'field': 1, 'sensitivity': 1, 'electrode_count': 64},
        {'field': 1 + 1e-10, 'sensitivity': 1 - 1e-10, 'electrode_count': 64, 'localization': 0.8},
        {'field': 1, 'sensitivity': 1 - 2e-9, 'electrode_count': 64},
        {'field': 1, 'sensitivity': 1, 'electrode_count': 63},
        {'field': 1, 'sensitivity': None, 'electrode_count': 64},
        {'field': 1, 'sensitivity': 1},
        {'field': 1, 'sensitivity': 1, 'electrode_count': 64.0},
    ]
    search = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 8}
    seed_group_cases = [
        {'dataset_id': 'cache', 'request': search},
        {'dataset_id': 'cache', 'request': {**search, 'seed_index': 2}},
        {'dataset_id': 'cache', 'request': {'seed_index': 9, **search, 'min_spacing_mm': 10}},
        {'dataset_id': 'cache', 'request': {}},
        {'dataset_id': 'cache', 'request': None},
        {'dataset_id': 'cache', 'request': [1]},
        {'dataset_id': 'design_evaluation', 'request': {'seed_index': 1}},
        {'dataset_id': 'cache', 'request': {**search, 'seed_index': 10}},
        {'dataset_id': 'cache', 'request': {**search, 'seed_index': 1.5}},
        {'dataset_id': 'cache', 'request': {**search, 'seed_index': '1'}},
        {'dataset_id': 'cache', 'request': {**search, 'seed_index': 1.0}},
    ]

    spec = {
        'prngSeeds': [0, 1, 42, 2147483647, 4294967295],
        'prngCount': 500,
        'paretoCases': pareto_cases,
        'groupCases': group_cases,
        'summaryObjCases': summary_obj_cases,
        'dominatesCases': [
            [[1.0, 1.0], [1.0, 1.0 - 1e-13], ['max', 'max']],
            [[1.0, 1.0], [1.0, 1.0 - 1e-11], ['max', 'max']],
            [[1.0, 8.0], [1.0, 10.0], ['max', 'min']],
        ],
        'rankCases': [
            [[[1, 1], [2, 0], [0, 2], [0.5, 0.5], [1, 1], [0, 0], [0.4, 0.4]], ['max', 'max']],
            [[[1, 10], [1, 5], [2, 5]], ['max', 'min']],
        ],
        'aggregateCases': aggregate_cases,
        'aggregatedParetoCases': aggregated_pareto_cases,
        'referenceCases': reference_cases,
        'seedGroupCases': seed_group_cases,
        'subsetCases': subset_cases,
    }
    node_out = run_node_driver(DRIVER, spec, tmp_path)

    for seed in spec['prngSeeds']:
        rng = generator(seed)
        py_draws = [rng() for _ in range(spec['prngCount'])]
        assert py_draws == node_out['prngDraws'][str(seed)]

    for idx, tc in enumerate(pareto_cases):
        expected = node_out['paretoResults'][idx]
        if expected['ok']:
            py_res = pareto_analysis(tc['items'], tc['objectives'])
            assert jsjson.stringify(py_res, indent=2) == expected['json']
        else:
            with pytest.raises(ValueError) as exc_info:
                pareto_analysis(tc['items'], tc['objectives'])
            assert str(exc_info.value) == expected['error']

    assert [comparison_group(r) for r in group_cases] == node_out['groupResults']
    assert [jsjson.stringify(summary_objectives(r)) for r in summary_obj_cases] == node_out['summaryObjResults']
    assert [dominates(a, b, d) for a, b, d in spec['dominatesCases']] == node_out['dominatesResults']
    assert [pareto_ranks(pts, d) for pts, d in spec['rankCases']] == node_out['rankResults']
    assert [jsjson.stringify(aggregate_seeds(entries)) for entries in aggregate_cases] == node_out['aggregateResults']
    assert [
        jsjson.stringify(pareto_analysis([{'item': point, 'values': point['values']} for point in aggregate_seeds(tc['entries'])],
                                         tc['objectives']), indent=2)
        for tc in aggregated_pareto_cases
    ] == node_out['aggregatedParetoResults']
    assert [is_standard64_reference(values) for values in reference_cases] == node_out['referenceResults']
    assert [seed_group(record) for record in seed_group_cases] == node_out['seedGroupResults']
    assert [seed_index_of(record) for record in seed_group_cases] == node_out['seedIndexResults']
    assert node_out['seedIndexResults'] == [0, 2, 9, 0, 0, 0, 1, 0, 0, 0, 1]

    for idx, tc in enumerate(subset_cases):
        expected = node_out['subsetResults'][idx]
        opts = tc['options']
        if expected['ok']:
            py_rep = channel_subsets(
                training=opts['training'],
                test=opts.get('test'),
                prior=opts.get('prior'),
                counts=opts.get('counts'),
                draws=opts.get('draws'),
                seed=opts.get('seed'),
            )
            assert jsjson.stringify(py_rep, indent=2) == expected['json']
            py_svg = channel_subset_figure_svg(py_rep, _svg_text_for(py_rep))
            assert py_svg == expected['svg']
        else:
            with pytest.raises(ValueError) as exc_info:
                channel_subsets(
                    training=opts['training'],
                    test=opts.get('test'),
                    prior=opts.get('prior'),
                    counts=opts.get('counts'),
                    draws=opts.get('draws'),
                    seed=opts.get('seed'),
                )
            assert str(exc_info.value) == expected['error']
        if 'expect' in tc:
            want = tc['expect']
            if isinstance(want, list):
                assert expected.get('error') == f'数据先验的拟合摘要包含检验录制：{want[0]}', idx
            elif want in ('malformed', 'split'):
                assert expected.get('error') == ('不是eeg-data-prior/1数据先验文件' if want == 'malformed'
                                                 else '训练和检验摘要包含同一份录制：r1.edf'), idx
            else:
                assert expected['ok'], (idx, expected.get('error'))
                member = {} if want == 'absent' else {'independent_of_test': want}
                assert json.loads(expected['json'])['prior'] == {'id': prior_doc['id'], **member}, idx
    # Without a prior or without a test set a report has no ``independent_of_test``; a prior with no inputs beside a
    # test set has it null.
    assert '"independent_of_test"' not in node_out['subsetResults'][1]['json']
    assert '"independent_of_test": null' in node_out['subsetResults'][0]['json']


@needs_node
def test_the_pareto_command_ranks_result_files_of_one_condition(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ported CLI site from ``check-pareto.mjs``: written JSON, stdout TSV and exit codes match Node."""
    def design(name: str) -> dict[str, Any]:
        return {
            'schema': 'eeg-electrode-design/1',
            'coordinate_system': 'ernie_native_mm',
            'unit': 'mm',
            'name': name,
            'xyz_mm': [],
            'region_indices': [],
        }

    def evaluation(name: str, field: float, loc: float, **extra: Any) -> dict[str, Any]:
        return {
            'schema': 'eeglayoutlab-cli-run/1',
            'service': 'design-evaluation',
            'request': {'action': 'evaluate', 'design': design(name), 'radius_mm': 6, 'seed': 42, **extra},
            'result': {'nominal': {'field_relative': field, 'sensitivity_tail': 0.8, 'localization_relative': loc, 'p90_mm': 10}},
        }

    records = {
        'a': evaluation('a', 0.9, 0.5),
        'b': evaluation('b', 0.8, 0.7),
        'c': evaluation('c', 0.7, 0.4),
        'search': {
            'schema': 'eeglayoutlab-cli-run/1',
            'service': 'radius-search',
            'request': {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'},
            'result': {
                'status': 'completed',
                'metrics': {'field_relative': 0.95, 'sensitivity_tail': 0.5, 'localization_relative': 0.6, 'p90_mm': 9},
                'geometry': {'union_area_cm2': 40},
            },
        },
        'spatial': evaluation('s', 0.99, 0.99, noise_model={'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}),
    }
    files: list[str] = []
    for name, val in records.items():
        p = tmp_path / f'{name}.json'
        p.write_text(json.dumps(val), encoding='utf-8')
        files.append(str(p))

    for objs in ('field,localization', 'field,area', None):
        node_out = tmp_path / f"node-{objs or 'default'}.json"
        py_out = tmp_path / f"py-{objs or 'default'}.json"
        extra = ['--objectives', objs] if objs else []
        n_res = run_node_cli(['pareto', *files[:4], *extra, '--out', str(node_out)])
        p_code, p_stdout, p_stderr = run_python_cli_inproc(['pareto', *files[:4], *extra, '--out', str(py_out)], capsys)
        assert n_res.returncode == p_code == 0, p_stderr
        assert p_stdout == n_res.stdout
        assert py_out.read_bytes() == node_out.read_bytes()

    # Refusal parity: mixed condition, unknown objective, single input file.
    for bad_args in (
        ['pareto', files[0], files[4], '--out', str(tmp_path / 'bad.json')],
        ['pareto', files[0], files[1], '--objectives', 'speed', '--out', str(tmp_path / 'bad.json')],
        ['pareto', files[0], '--out', str(tmp_path / 'bad.json')],
    ):
        n_bad = run_node_cli(bad_args)
        p_code, _, p_err = run_python_cli_inproc(bad_args, capsys)
        assert n_bad.returncode == p_code == 2
        assert p_err == node_in_english(n_bad.stderr)


def _search_run(field: float, localization: float, count: int | None = None, seed: int = 0, **extra: Any) -> dict[str, Any]:
    request: dict[str, Any] = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], **extra}
    if count is not None:
        request['electrode_count'] = count
    if seed:
        request['seed_index'] = seed
    return {
        'schema': 'eeglayoutlab-cli-run/1',
        'service': 'radius-search',
        'request': request,
        'result': {
            'status': 'completed',
            'metrics': {'field_relative': field, 'sensitivity_tail': 0.2, 'localization_relative': localization, 'p90_mm': 20},
            'geometry': {'union_area_cm2': 10},
        },
    }


def _write_runs(directory: Path, runs: dict[str, Any]) -> list[str]:
    files = []
    for name, run in runs.items():
        path = directory / f'{name}.json'
        path.write_text(json.dumps(run), encoding='utf-8')
        files.append(str(path))
    return files


def test_the_pareto_command_ranks_the_electrode_count_and_merges_seed_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Plan 0005 slice 12, Python only (K2): a run's electrode count is an objective, search runs that differ only in
    their seed index are one row (mean summed in seed order, ranges, seeds and files), and a lone seed run says its
    index."""
    files = _write_runs(tmp_path, {
        'k8': _search_run(0.63, 0.21, 8), 'k16': _search_run(0.66, 0.24, 16), 'k64': _search_run(0.70, 0.33),
        'k16-small': _search_run(0.60, 0.20, 16, radius_mm=30),
    })
    out = tmp_path / 'count.json'
    code, stdout, stderr = run_python_cli_inproc(['pareto', *files, '--objectives', 'field,electrode_count', '--out', str(out)], capsys)
    assert code == 0, stderr
    report = json.loads(out.read_text(encoding='utf-8'))
    assert report['objectives'] == ['field', 'electrode_count']
    assert report['directions'] == {'field': 'max', 'electrode_count': 'min'}
    assert [(row['name'], row['rank'], row['values']['electrode_count']) for row in report['rows']] == [
        ('search 2 regions, 35 mm, preset', 1, 64), ('search 2 regions, 35 mm, preset', 1, 16),
        ('search 2 regions, 35 mm, preset', 1, 8), ('search 2 regions, 30 mm, preset', 2, 16)]
    assert [row['file'] for row in report['rows']] == [files[2], files[1], files[0], files[3]]
    assert report['excluded'] == []
    assert stdout.splitlines()[0] == '1\tsearch 2 regions, 35 mm, preset\t0.7\t64'

    seeds = _write_runs(tmp_path, {
        'seed2': _search_run(0.6286, 0.2150, 8, seed=2), 'seed0': _search_run(0.6286, 0.2068, 8),
        'k16': _search_run(0.6623, 0.2355, 16), 'seed1': _search_run(0.6286, 0.1890, 8, seed=1),
        'alone': _search_run(0.6000, 0.1000, 8, seed=1, radius_mm=30),
    })
    out = tmp_path / 'seeds.json'
    code, stdout, stderr = run_python_cli_inproc(['pareto', *seeds, '--objectives', 'field,localization', '--out', str(out)], capsys)
    assert code == 0, stderr
    report = json.loads(out.read_text(encoding='utf-8'))
    merged = next(row for row in report['rows'] if 'seeds' in row)
    assert merged['name'] == 'search 2 regions, 35 mm, preset, seeds 0, 1, 2'
    assert merged['file'] == seeds[1]
    assert list(merged) == ['file', 'name', 'rank', 'dominated_by', 'values', 'seeds', 'files', 'ranges']
    assert merged['seeds'] == [0, 1, 2] and merged['files'] == [seeds[1], seeds[3], seeds[0]]
    assert merged['values'] == {'field': (0.6286 + 0.6286 + 0.6286) / 3, 'localization': (0.2068 + 0.1890 + 0.2150) / 3}
    assert merged['ranges'] == {'field': [0.6286, 0.6286], 'localization': [0.1890, 0.2150]}
    names = [row['name'] for row in report['rows']]
    assert 'search 2 regions, 30 mm, preset, seed index 1' in names
    assert names.count('search 2 regions, 35 mm, preset') == 1  # the K16 run, alone at seed 0
    assert len(report['rows']) == 3 and report['excluded'] == []
    assert 'seeds 0, 1, 2' in stdout
    # A merged row missing a chosen objective is excluded with its seeds and files.
    code, _, stderr = run_python_cli_inproc(['pareto', *seeds, '--objectives', 'field,dropout', '--out', str(out)], capsys)
    assert code == 0 and 'wrote' in stderr
    excluded = json.loads(out.read_text(encoding='utf-8'))['excluded']
    assert excluded[0] == {'file': seeds[1], 'name': 'search 2 regions, 35 mm, preset, seeds 0, 1, 2', 'missing': ['dropout'],
                           'seeds': [0, 1, 2], 'files': [seeds[1], seeds[3], seeds[0]]}


def test_the_pareto_command_reads_the_run_files_of_0x_and_of_1_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Phase 4, slice 14: ``search`` and ``evaluate`` write ``eeglayoutlab-cli-run/2``; the run files of 0.x
    (``/1``) are ranked with them as before, and a version never written is not a run of this tool."""
    runs = {'k8': _search_run(0.63, 0.21, 8), 'k16': _search_run(0.66, 0.24, 16), 'k64': _search_run(0.70, 0.33)}
    reports = []
    for versions in (('/1', '/1', '/1'), ('/2', '/1', '/2')):
        directory = tmp_path / ''.join(version[1] for version in versions)
        directory.mkdir()
        files = _write_runs(directory, {name: {**run, 'schema': 'eeglayoutlab-cli-run' + version}
                                        for (name, run), version in zip(runs.items(), versions)})
        out = directory / 'report.json'
        code, _, stderr = run_python_cli_inproc(['pareto', *files, '--objectives', 'field,electrode_count',
                                                 '--out', str(out)], capsys)
        assert code == 0, stderr
        reports.append([(row['name'], row['rank'], row['values']) for row in
                        json.loads(out.read_text(encoding='utf-8'))['rows']])
    assert reports[0] == reports[1] and len(reports[0]) == 3
    later = _write_runs(tmp_path, {'later': {**runs['k8'], 'schema': 'eeglayoutlab-cli-run/3'}})
    code, _, stderr = run_python_cli_inproc(['pareto', *later, files[0], '--out', str(tmp_path / 'x.json')], capsys)
    assert code == 2 and 'is not an evaluate or search result of this tool' in stderr


def test_the_pareto_command_ranks_a_search_on_another_head_with_that_head_s_evaluations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Plan 0005 slice 15, Python only (K2), review fix: a search run with ``head_id`` (``eeglayoutlab search --head``)
    is that head's condition. It is refused beside an Ernie search and accepted beside an evaluation on that head."""
    evaluation = {
        'schema': 'eeglayoutlab-cli-run/1', 'service': 'design-evaluation',
        'request': {'action': 'evaluate', 'radius_mm': 6, 'seed': 42, 'head_id': 'ixi002',
                    'design': {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
                               'name': 'on ixi002', 'xyz_mm': [[0, 0, i] for i in range(8)], 'region_indices': [0] * 8}},
        'result': {'nominal': {'field_relative': 0.6259, 'sensitivity_tail': 0.1936, 'localization_relative': 0.2316,
                               'p90_mm': 20}},
    }
    files = _write_runs(tmp_path, {'ernie': _search_run(0.6286, 0.2068, 8),
                                   'head': _search_run(0.6259, 0.2170, 8, head_id='ixi002'),
                                   'evaluation': evaluation, 'other': _search_run(0.6779, 0.2473, 8, head_id='ixi035')})
    out = tmp_path / 'head.json'
    for pair in ((files[0], files[1]), (files[1], files[3])):
        code, _, stderr = run_python_cli_inproc(['pareto', *pair, '--out', str(out)], capsys)
        assert code == 2 and 'different noise models, data priors, conductivity scenarios or heads' in stderr
    code, _, stderr = run_python_cli_inproc(['pareto', files[1], files[2], '--objectives', 'field,localization',
                                             '--out', str(out)], capsys)
    assert code == 0, stderr
    report = json.loads(out.read_text(encoding='utf-8'))
    assert report['condition'] == {'noise': None, 'scenario': None, 'head': 'ixi002', 'prior': None}
    assert sorted(row['name'] for row in report['rows']) == ['on ixi002', 'search 2 regions, 35 mm, preset']


@needs_node
def test_the_pareto_command_departs_from_node_only_with_new_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Search runs of several electrode counts without seeds give Node's bytes for the objectives of before; Node knows
    no run's electrode count, so it excludes every run when that objective is chosen."""
    files = _write_runs(tmp_path, {'k8': _search_run(0.63, 0.21, 8), 'k16': _search_run(0.66, 0.24, 16),
                                   'k64': _search_run(0.70, 0.33), 'again': _search_run(0.63, 0.21, 8)})
    for objectives in ('field,localization', 'field,dropout_eighth,area'):
        node_out, py_out = tmp_path / f'node-{objectives}.json', tmp_path / f'py-{objectives}.json'
        n_res = run_node_cli(['pareto', *files, '--objectives', objectives, '--out', str(node_out)])
        p_code, p_stdout, _ = run_python_cli_inproc(['pareto', *files, '--objectives', objectives, '--out', str(py_out)], capsys)
        assert n_res.returncode == p_code == 0
        assert p_stdout == n_res.stdout
        assert py_out.read_bytes() == node_out.read_bytes()
    node_out, py_out = tmp_path / 'node-count.json', tmp_path / 'py-count.json'
    assert run_node_cli(['pareto', *files, '--objectives', 'field,electrode_count', '--out', str(node_out)]).returncode == 0
    assert run_python_cli_inproc(['pareto', *files, '--objectives', 'field,electrode_count', '--out', str(py_out)], capsys)[0] == 0
    node_report, py_report = (json.loads(path.read_text(encoding='utf-8')) for path in (node_out, py_out))
    assert node_report['rows'] == [] and [row['missing'] for row in node_report['excluded']] == [['electrode_count']] * 4
    assert [row['values']['electrode_count'] for row in py_report['rows']] == [64, 16, 8, 8]


def test_a_run_without_a_member_pareto_reads_is_refused_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """T39 (plan 0007, slice 7): a search run without a member a result has is refused (exit 2), its message naming
    the member, not a ``KeyError``'s bare name."""
    run = {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'request': {},
           'result': {'status': 'completed'}}
    files = _write_runs(tmp_path, {'a': run, 'b': run})
    out = tmp_path / 'pareto.json'
    code, _, err = run_python_cli_inproc(['pareto', *files, '--out', str(out)], capsys)
    assert (code, err) == (2, 'error: a result is missing region_count\n')
    assert not out.exists()


def test_a_prior_file_that_is_no_object_is_refused_before_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """T39 (plan 0007, slice 7): ``channels --prior`` refuses a file whose content is no JSON object (``null`` too,
    which is no prior), as it refuses an array, before anything is written (exit 2)."""
    (tmp_path / 'a.json').write_text(json.dumps(_summary('a', _spd_covariance(11))), encoding='utf-8')
    out = tmp_path / 'subset.json'
    for k, content in enumerate(('null', '[]', '0', '"prior"', 'true')):
        prior = tmp_path / f'prior-{k}.json'
        prior.write_text(content, encoding='utf-8')
        code, stdout, err = run_python_cli_inproc(
            ['channels', str(tmp_path / 'a.json'), '--prior', str(prior), '--out', str(out)], capsys)
        assert (code, stdout, err) == (2, '', 'error: Not an eeg-data-prior/1 data-prior file\n'), content
        assert not out.exists()


@needs_node
def test_the_channels_command_writes_the_report_from_summary_files_and_directories(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ported CLI site from ``check-channel-subset.mjs``: report JSON, SVG, stdout table and refusals match Node."""
    held_dir = tmp_path / 'held'
    held_dir.mkdir()
    (tmp_path / 'a.json').write_text(json.dumps(_summary('a', _spd_covariance(11))), encoding='utf-8')
    (held_dir / 'b.json').write_text(json.dumps(_summary('b', _spd_covariance(12))), encoding='utf-8')
    (held_dir / 'notes.json').write_text(json.dumps({'schema': 'other'}), encoding='utf-8')

    node_out, node_fig = tmp_path / 'node/subset.json', tmp_path / 'node/figures/subset.svg'
    py_out, py_fig = tmp_path / 'py/subset.json', tmp_path / 'py/figures/subset.svg'

    n_res = run_node_cli([
        'channels', str(tmp_path / 'a.json'), '--test', str(held_dir),
        '--counts', '3,5', '--draws', '20', '--figure', str(node_fig), '--out', str(node_out),
    ])
    p_code, p_stdout, p_stderr = run_python_cli_inproc([
        'channels', str(tmp_path / 'a.json'), '--test', str(held_dir),
        '--counts', '3,5', '--draws', '20', '--figure', str(py_fig), '--out', str(py_out),
    ], capsys)
    assert n_res.returncode == p_code == 0, p_stderr
    assert p_stdout == n_res.stdout
    assert py_out.read_bytes() == node_out.read_bytes()
    assert py_fig.read_bytes() == node_fig.read_bytes()

    saved_bytes = py_out.read_bytes()
    for bad_args in (
        ['channels', str(tmp_path / 'a.json'), '--counts', '40', '--out', str(py_out)],
        ['channels', str(tmp_path / 'a.json'), '--test', str(tmp_path / 'a.json'), '--out', str(py_out)],
    ):
        n_bad = run_node_cli(bad_args)
        b_code, _, b_err = run_python_cli_inproc(bad_args, capsys)
        assert n_bad.returncode == b_code == 2
        assert b_err == node_in_english(n_bad.stderr)
    assert py_out.read_bytes() == saved_bytes

    # Case-insensitive eeg-summary name clash refused before checking environment or reading recordings.
    clash_args = ['eeg-summary', str(tmp_path / 'x/Rec.edf'), str(tmp_path / 'y/rec.EDF'), '--out-dir', str(tmp_path)]
    n_clash = run_node_cli(clash_args)
    c_code, _, c_err = run_python_cli_inproc(clash_args, capsys)
    assert n_clash.returncode == c_code == 2
    assert c_err == node_in_english(n_clash.stderr)


@needs_node
def test_eeg_summary_and_prior_commands_match_node_on_fake_worker_and_real_edf(tmp_path: Path) -> None:
    fake_py = _make_fake_python(tmp_path)
    root = _synthetic_cli_root(tmp_path / 'root')
    rec1 = tmp_path / 'sub01.edf'
    rec2 = tmp_path / 'rec2.edf'
    rec3 = tmp_path / 'sub03.bdf'
    for p in (rec1, rec2, rec3):
        p.write_bytes(b'placeholder')

    # 1. Batch eeg-summary success
    node_sum_dir = tmp_path / 'node-sum'
    py_sum_dir = tmp_path / 'py-sum'
    common = ['--root', str(root), '--python', str(fake_py), '--band', '2,35', '--epoch', '2']
    n_sum = run_node_cli(['eeg-summary', str(rec1), str(rec2), str(rec3), *common, '--out-dir', str(node_sum_dir)])
    p_sum = run_python_cli_subprocess(['eeg-summary', str(rec1), str(rec2), str(rec3), *common, '--out-dir', str(py_sum_dir)])
    assert n_sum.returncode == p_sum.returncode == 0, p_sum.stderr
    assert n_sum.stdout == p_sum.stdout == ''
    assert tree_bytes(py_sum_dir) == tree_bytes(node_sum_dir)

    # 2. Batch eeg-summary partial failure exits 1 and keeps valid summaries
    env_fail = {'EEG_FAKE_WORKER_MODE': 'fail_second_recording'}
    node_fail_dir = tmp_path / 'node-fail'
    py_fail_dir = tmp_path / 'py-fail'
    n_f = run_node_cli(['eeg-summary', str(rec1), str(rec2), *common, '--out-dir', str(node_fail_dir)], env=env_fail)
    p_f = run_python_cli_subprocess(['eeg-summary', str(rec1), str(rec2), *common, '--out-dir', str(py_fail_dir)], env=env_fail)
    assert n_f.returncode == p_f.returncode == 1
    assert tree_bytes(py_fail_dir) == tree_bytes(node_fail_dir)
    assert set(tree_bytes(py_fail_dir)) == {'sub01.summary.json'}

    # 3. prior from directory (>= 3 summaries with held-out line, and < 3 summaries with independent noise)
    for mode, srcs, tag in (
        ('ok', [str(py_sum_dir)], 'corr3'),
        ('prior_independent', [str(py_sum_dir / 'sub01.summary.json'), str(py_sum_dir / 'rec2.summary.json')], 'indep2'),
    ):
        env_m = {'EEG_FAKE_WORKER_MODE': mode}
        n_prior_out = tmp_path / f'node-prior-{tag}.json'
        p_prior_out = tmp_path / f'py-prior-{tag}.json'
        n_p = run_node_cli(['prior', *srcs, '--root', str(root), '--python', str(fake_py), '--out', str(n_prior_out)], env=env_m)
        p_p = run_python_cli_subprocess(['prior', *srcs, '--root', str(root), '--python', str(fake_py), '--out', str(p_prior_out)], env=env_m)
        assert n_p.returncode == p_p.returncode == 0, p_p.stderr
        assert p_p.stdout == n_p.stdout
        assert p_prior_out.read_bytes() == n_prior_out.read_bytes()

    # 4. The real eeg_data worker run on a synthetic 30-second EDF file (byte-equal summary JSON!)
    from tests.test_eeg_recording import LABELS, signals, write_edf
    real_edf = tmp_path / 'real_synth.edf'
    write_edf(real_edf, LABELS, signals(seconds=30, seed=11))
    node_real_dir = tmp_path / 'node-real-edf'
    py_real_dir = tmp_path / 'py-real-edf'
    real_args = ['--root', str(ROOT), '--python', sys.executable, '--label', 'synth-subject']
    n_real = run_node_cli(['eeg-summary', str(real_edf), *real_args, '--out-dir', str(node_real_dir)])
    p_real = run_python_cli_subprocess(['eeg-summary', str(real_edf), *real_args, '--out-dir', str(py_real_dir)])
    assert n_real.returncode == p_real.returncode == 0, p_real.stderr
    assert tree_bytes(py_real_dir) == tree_bytes(node_real_dir)
