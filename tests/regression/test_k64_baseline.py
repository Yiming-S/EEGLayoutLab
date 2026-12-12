"""The 64-channel scores stay as recorded before the K-channel slices (plan 0005, slice 0).

The file checks always run. The comparison reruns every case through the command line, expects the recorded
numbers within a relative 1e-12 (integers, strings and shapes exactly) and needs a scientific
root with the native runtime and the heads: set ``EEG_REGRESSION_ROOT`` to a scratch clone whose code matches
this checkout (``python tests/regression/k64_baseline.py`` prints the command that updates it). The cases take
about four minutes (the reception cases about half a minute of it), ``eeglayoutlab examples run`` another half
minute. The baseline was captured on
macOS arm64 with the bundled runtime; another platform's linear algebra may differ beyond the tolerance.

Plan 0005 slice 3 added the evaluations of the 8- and 16-electrode search layouts, and the check that such a
search re-evaluates to its own field and sensitivity within 1e-9 and to a localization within the seed spread
(``consistency``): on the recorded scores always, on a fresh run with ``EEG_REGRESSION_ROOT``. Slice 5 added their
6 mm grid displacements, whose trials have one point per layout electrode, and two 64-electrode displacements whose
trials are scored (``K64_OFFSET_CASES``). Slice 6 added their session robustness under protocol ``standard/2``
(``K_ROBUSTNESS_CASES``), whose standard64 reference keeps the impedance and re-placement scores of ``standard/1``.
Slice 7 added the electrode editor on the balanced 64-electrode search layout (``EDITOR_CASES``): its preparation
and four edits, run through the root's worker as the service runs it; the file checks hold for the editor cases of
any parent (``editor_cases``) and the edit rules (``removed_slots``, ``moved_slots``) are checked on their own.
Once the editor took K-electrode parents, the same cases on the 8- and 16-electrode search layouts
(``K_EDITOR_CASES``): the same standard64 baseline and noise, and a parent that scores the search's own field and
sensitivity. Slice 8 added signal simulation (``RECEPTION_CASES``) before it takes K-electrode layouts: the v2 modes on
the balanced 64-electrode search layout and on its saved coordinate evaluation, and one v1 request, each run through
the root's worker as the service runs it. The file checks hold for the reception cases of any layout
(``reception_cases``): one candidate channel per layout electrode against the 64 of standard64, the layout's own bank
rows, conditions consistent with the strength curve, a standard64 side the same for every layout, an evaluated search
layout that simulates as its search, and v2's multi_source without the atlas equal to the v1 engine. Once signal
simulation took K-electrode layouts, the same v2 cases on the 8- and 16-electrode search layouts and their saved
evaluations (``K_RECEPTION_CASES``), which these checks also cover: K candidate channels and K - 1 dimensions, the
standard64 side of the 64-electrode cases, and an evaluation that simulates as its search. Slice 9 added layouts at a
minimum electrode spacing (``SPACING_CASES``, ``SPACING_EDITOR_CASES``, ``SPACING_RECEPTION_CASES``): every recorded
layout, scored offset trial and edit keeps the spacing, a trial closer than it is geometry-rejected, and the search
seed is that of the same search at 4 mm. Its review added two capacity counterexamples, not recorded in the baseline:
requests every region holds on its own (``regions_fit``) for which the root's worker constructs no layout. Slice 11
added the warm worker (``--serve``): the 8 search cases answered by one such process equal those of one-request
workers in every member but ``elapsed_seconds``, ``total_elapsed_seconds`` and
``diagnostics.dictionary_margin_proxy.elapsed_seconds`` (about a minute and a half). Slice 12 added the 8- and
16-electrode searches at the search seed indices 1 and 2 (``SEARCH_SEED_CASES``): the seed index enters the search
seed (which the electrode count does not) and draws the localization noise stream 2026090901 + index, recorded only
for these cases; one warm worker answers them with the other searches, and a seed-0 search after a seed-2 one in one
worker gives the recorded seed-0 scores (the worker's standard64 reference is cached per noise stream).
"""
from __future__ import annotations

from fractions import Fraction
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import pytest

from eeglayoutlab.workflows.design_robustness import dropout_levels
from eeglayoutlab.jobs import launch, radius as radius_jobs

from .k64_baseline import (BASELINE, CASES, CONSISTENCY, CONSISTENCY_TOLERANCE, EDITOR_CASES, EDITOR_SEED,
                           EDITOR_SPACING_MM, EDITS, K_EDITOR_CASES, K64_CASES, K64_OFFSET_CASES, K_ROBUSTNESS_CASES,
                           K_RECEPTION_CASES, RECEPTION_CASES, RECEPTION_EVALUATION_ONLY, RECEPTION_REGION_DEFINITION,
                           RECEPTION_TRACES, RECEPTION_V1_CASES, RECEPTIONS, REPO, SCHEMA, SEEDS, TOLERANCE, Case, add_cases,
                           code_mismatch, consistency, differences, editor_cases, editor_slots, load_baseline,
                           moved_slots, reception_cases, reception_request, removed_slots, run_cases, sync_hint,
                           SPACING_CASES, SPACING_EDITOR_CASES, SPACING_RECEPTION_CASES, SPACING_SEARCH,
                           SEARCH_SEED_CASES, case_spacing_mm, scores as case_scores)

REGRESSION_ROOT = os.environ.get('EEG_REGRESSION_ROOT')


def standard2_levels(count):
    """``(removed, reference_removed)`` of the two random-dropout levels of ``standard/2`` (decision K5), from the
    protocol's definition: r = ceil(K/8) and ceil(K/4) of the K electrodes, and m = floor(64 r / K + 1/2) of the
    reference's 64, the same fraction rounded half up (exact rational arithmetic)."""
    return [(removed, math.floor(Fraction(64 * removed, count) + Fraction(1, 2)))
            for removed in (math.ceil(Fraction(count, 8)), math.ceil(Fraction(count, 4)))]


def test_baseline_records_every_case_as_defined():
    baseline = load_baseline(BASELINE)
    assert baseline['schema'] == SCHEMA and baseline['tolerance'] == 1e-12
    assert list(baseline['scores']) == [case.id for case in CASES]
    assert baseline['cases'] == {case.id: {'command': case.command, 'options': list(case.options),
                                           'design': case.design} for case in CASES}
    electrodes = {case.id: int(dict(zip(case.options[::2], case.options[1::2])).get('--electrodes', 64))
                  for case in CASES if case.command == 'search'}
    for case in CASES:
        recorded = baseline['scores'][case.id]
        if case.command == 'search':
            count = electrodes[case.id]
            assert len(recorded['candidate_bank_indices']) == count == len(recorded['region_indices'])
        elif case.command == 'editor':
            # One stable slot per parent electrode (slice 7); test_editor_cases_score_the_parent_and_each_edit has
            # the rest.
            count = electrodes[case.design]
            if case.options == ('--action', 'prepare'):
                assert len(recorded['original_indices']) == count
            else:
                assert recorded['electrode_count'] == count - len(recorded['edit']['removed'])
        elif case.command == 'reception':
            # One candidate channel per layout electrode, against the 64 of standard64 (slice 8);
            # test_reception_cases_score_the_layout_against_standard64 has the rest.
            assert recorded['waveforms']['channels'] == {'baseline': 64, 'candidate': layout_count(baseline['scores'],
                                                                                                   case.design)}
        else:
            # One evaluated point per design point: standard64, a 64-electrode search, or a K search (slice 3);
            # each displacement trial moves every point to its own bank node (slice 5).
            count = electrodes.get(case.design, 64)
            assert len(recorded['evaluated_xyz_mm']) == count
            assert len(recorded['trials']) == (4 if '--action' in case.options else 0)
            for trial in recorded['trials']:
                assert len(trial['candidate_bank_indices']) == len(set(trial['candidate_bank_indices'])) == count
                assert len(trial['requested_xyz_mm']) == len(trial['region_indices']) == count
    # The slice 0 cases come first and stay 64-electrode.
    assert [case.id for case in CASES[:len(K64_CASES)]] == [case.id for case in K64_CASES]
    assert all(case.design in (None, 'standard64') or electrodes[case.design] == 64 for case in K64_CASES)



def test_k_electrode_robustness_is_recorded_under_standard2_with_the_standard1_reference():
    """Plan 0005 slice 6 (decision K5): the session robustness of the 8- and 16-electrode search layouts. Each
    electrode is removed once and two random levels remove ceil(K/8) and ceil(K/4) electrodes, the reference the same
    fraction of its 64; the reference's single removals, impedance and re-placement are those of standard/1."""
    baseline = load_baseline(BASELINE)
    k64 = baseline['scores']['evaluate-search-robustness']['robustness']
    assert k64['protocol'] == 'standard/1'
    for case, count in zip(K_ROBUSTNESS_CASES, (8, 16), strict=True):
        assert case in CASES and case.design == f'search-k{count}' and case.options[-2:] == ('--robustness', 'standard/2')
        block = baseline['scores'][case.id]['robustness']
        assert block['protocol'] == 'standard/2' and block['snr_db'] == 20
        assert len(block['dropout']['single']['candidate']) == count
        assert block['dropout']['single']['reference'] == k64['dropout']['single']['reference']
        assert [(level['removed'], level['reference_removed'], level['draws']) for level in block['dropout']['random']] == \
            [(removed, reference_removed, 32) for removed, reference_removed in standard2_levels(count)]
        assert [level['reference'] for level in block['impedance']] == [level['reference'] for level in k64['impedance']]
        replacement = block['replacement']
        assert replacement['status'] == k64['replacement']['status'] == 'completed'
        for level, reference in zip(replacement['levels'], k64['replacement']['levels'], strict=True):
            assert {key: value for key, value in level.items() if key != 'candidate'} == \
                {key: value for key, value in reference.items() if key != 'candidate'}
            assert level['candidate']['completed'] + level['candidate']['rejected'] == 16


def test_standard2_levels_round_the_reference_share_half_up():
    """Slice 6 review: the file check expects the reference to lose floor(64 r / K + 1/2) electrodes, as the protocol
    defines, not floor(64 r / K). The two agree for the recorded K = 8 and 16 but not for 39 of K = 8 to 63
    (K = 12: 11 of 64 for r = 2, not 10), so a later K case recorded with ``--add`` is checked against the protocol."""
    assert standard2_levels(8) == [(1, 8), (2, 16)]
    assert standard2_levels(12) == [(2, 11), (3, 16)]
    assert standard2_levels(16) == [(2, 8), (4, 16)]
    assert standard2_levels(63) == [(8, 8), (16, 16)]
    assert all(tuple(standard2_levels(count)) == dropout_levels(count) for count in range(8, 64))


def test_64_electrode_displacements_are_recorded_with_scored_trials():
    """Plan 0005 slice 5 review: the four trials of ``evaluate-search-perturb`` are all geometry-rejected, so the
    64-electrode trial scores (field, sensitivity, frozen estimator) are pinned by ``K64_OFFSET_CASES``: a
    64-electrode search layout under independent and under spatial noise, all four trials past the 4 mm check."""
    baseline = load_baseline(BASELINE)
    assert {trial['status'] for trial in baseline['scores']['evaluate-search-perturb']['trials']} == {'geometry_rejected'}
    kinds = set()
    for case in K64_OFFSET_CASES:
        assert case in CASES and case.design == 'search-balanced-composite' and '--action' in case.options
        recorded = baseline['scores'][case.id]
        assert len(recorded['evaluated_xyz_mm']) == 64
        assert [trial['status'] for trial in recorded['trials']] == ['completed'] * 4
        for trial in recorded['trials']:
            assert trial['minimum_chord_distance_mm'] >= 4
            assert len(trial['candidate_bank_indices']) == len(set(trial['candidate_bank_indices'])) == 64
            for key in ('field_relative', 'sensitivity_tail', 'fixed_estimator_field_relative'):
                assert isinstance(trial[key], float) and 0 < trial[key] < 1, key
        model = recorded['noise_model']
        kinds.add(model if isinstance(model, str) else model['kind'])
    assert kinds == {'iid_equal_variance', 'spatial_gaussian_correlation'}

def test_editor_cases_score_the_parent_and_each_edit():
    """Plan 0005 slice 7: the electrode editor on a search case's layout, recorded before the editor takes K-electrode
    parents. The parent's slots are its own bank rows, every evaluation re-scores the same parent under the protocol
    seed, keeping every slot reproduces the parent's scores exactly, and each recorded edit is the rules' choice
    (``removed_slots``, ``moved_slots``) on the recorded preparation. Holds for the cases of any parent."""
    baseline = load_baseline(BASELINE)
    scores = baseline['scores']
    assert [case.id for case in EDITOR_CASES] == [
        'editor-64-prepare', 'editor-64-identity', 'editor-64-remove', 'editor-64-move', 'editor-64-remove-move']
    assert all(case in CASES and case.design == 'search-balanced-iid' for case in EDITOR_CASES)
    parents = sorted({case.design for case in CASES if case.command == 'editor'})
    assert parents and 'search-balanced-iid' in parents
    for parent in parents:
        cases = [case for case in CASES if case.command == 'editor' and case.design == parent]
        name = cases[0].id.removeprefix('editor-').removesuffix('-prepare')
        assert cases == list(editor_cases(name, parent))
        search, prepared = scores[parent], scores[cases[0].id]
        count, labels = len(search['candidate_bank_indices']), search['region_indices']
        assert prepared['original_indices'] == search['candidate_bank_indices']
        assert len(prepared['region_bank_counts']) == len(set(labels))
        assert all(count >= 1 for count in prepared['region_bank_counts'])
        identity = scores[f'editor-{name}-identity']
        assert identity['edited_metrics'] == identity['parent_metrics']
        for case in cases[1:]:
            edit = dict(zip(case.options[::2], case.options[1::2]))['--edit']
            recorded = scores[case.id]
            remove, move = EDITS[edit]
            assert recorded['edit']['removed'] == (removed_slots(count) if remove else [])
            moved = recorded['edit']['moved']
            assert [labels[step['slot']] for step in moved] == (sorted(set(labels)) if move else [])
            original = prepared['original_indices']
            assert all(step['from'] == original[step['slot']] != step['to'] for step in moved)
            active = [slot for slot in range(count) if slot not in recorded['edit']['removed']]
            assert recorded['active_slots'] == active and recorded['electrode_count'] == len(active)
            assert recorded['region_indices'] == [labels[slot] for slot in active]
            assert recorded['declared_regions'] == len(set(labels)) == recorded['active_regions']
            assert recorded['minimum_distance_mm'] >= EDITOR_SPACING_MM
            assert recorded['noise']['seed'] == EDITOR_SEED
            assert recorded['noise']['noise_rule'] == 'paired_physical_parent_slots_then_new_Helmert_contrast'
            for key in ('baseline', 'parent_metrics', 'noise'):
                assert recorded[key] == identity[key], key
            if edit != 'identity':
                assert recorded['edited_metrics']['field_relative'] != recorded['parent_metrics']['field_relative']
            for block in (recorded['parent_metrics'], recorded['edited_metrics']):
                values = [block[key] for key in ('field_relative', 'sensitivity_tail', 'localization_relative')]
                assert all(0 < value < 1 for value in values) and block['conditional_global'] == min(values)


def test_k_editor_cases_share_the_64_protocol():
    """Plan 0005 slice 7: the editor cases of the 8- and 16-electrode search layouts follow those of the 64-electrode
    one; the standard64 baseline and the noise (seed, physical level, stream) are the same, and the parent re-scores
    to the search's field and sensitivity within ``CONSISTENCY_TOLERANCE`` relative."""
    scores = load_baseline(BASELINE)['scores']
    ids = [case.id for case in CASES]
    start = ids.index(EDITOR_CASES[-1].id) + 1
    assert ids[start:start + len(K_EDITOR_CASES)] == [case.id for case in K_EDITOR_CASES]
    assert K_EDITOR_CASES == editor_cases('k8', 'search-k8') + editor_cases('k16', 'search-k16')
    reference = scores['editor-64-identity']
    for name, parent, count in (('k8', 'search-k8', 8), ('k16', 'search-k16', 16)):
        assert len(scores[f'editor-{name}-prepare']['original_indices']) == count
        search = scores[parent]['metrics']
        for edit in EDITS:
            recorded = scores[f'editor-{name}-{edit}']
            assert recorded['baseline'] == reference['baseline'] and recorded['noise'] == reference['noise']
            for key in ('field_relative', 'sensitivity_tail'):
                expected = search[key]
                assert abs(recorded['parent_metrics'][key] - expected) <= CONSISTENCY_TOLERANCE * abs(expected), key


# --- Signal reception (slice 8) -------------------------------------------------------------------------------

def layout_count(scores, layout):
    """The electrode count of the layout of a search or evaluation case, from its recorded scores."""
    recorded = scores[layout]
    return len(recorded['candidate_bank_indices'] if 'candidate_bank_indices' in recorded
               else recorded['evaluated_xyz_mm'])


def layout_search(layout):
    """The search case whose bank rows a reception case's layout holds: the layout's own case for a search, the
    evaluated design's search for an evaluation of a search layout (evaluated at its bank points), else None."""
    case = next(case for case in CASES if case.id == layout)
    if case.command == 'search':
        return layout
    return case.design if case.design != 'standard64' else None


def reception_variant(case):
    """The ``RECEPTIONS`` variant of a v2 reception case, 'v1' for a v1 one."""
    return next((variant for variant, options in RECEPTIONS.items() if options == case.options), 'v1')


def same_side(expected, actual, path):
    return differences(expected, actual, path, TOLERANCE)


def test_reception_cases_are_defined_per_layout():
    """Plan 0005 slice 8: the v2 modes on the balanced 64-electrode search layout and on its saved coordinate
    evaluation, and one v1 request; every layout's reception cases are ``reception_cases`` of it, those of a search
    without ``multi-plain`` (the service refuses multi_source without the atlas on a library layout)."""
    assert [case.id for case in RECEPTION_CASES] == [
        'reception-64-single', 'reception-64-single-plain', 'reception-64-multi', 'reception-64-cross',
        'reception-64-cross-plain', 'reception-64-evaluated-single', 'reception-64-evaluated-single-plain',
        'reception-64-evaluated-multi', 'reception-64-evaluated-multi-plain', 'reception-64-evaluated-cross',
        'reception-64-evaluated-cross-plain', 'reception-64-v1']
    assert RECEPTION_CASES == (reception_cases('64', 'search-balanced-iid')
                               + reception_cases('64-evaluated', 'evaluate-search-iid') + RECEPTION_V1_CASES)
    assert all(case in CASES for case in RECEPTION_CASES)
    v2 = [case for case in CASES if case.command == 'reception' and case not in RECEPTION_V1_CASES]
    for layout in sorted({case.design for case in v2}):
        cases = [case for case in v2 if case.design == layout]
        name = cases[0].id.removeprefix('reception-').removesuffix('-single')
        assert tuple(cases) == reception_cases(name, layout)
    assert K_RECEPTION_CASES == (reception_cases('k8', 'search-k8') + reception_cases('k8-evaluated', 'evaluate-k8-iid')
                                 + reception_cases('k16', 'search-k16')
                                 + reception_cases('k16-evaluated', 'evaluate-k16-iid'))
    assert all(case in CASES for case in K_RECEPTION_CASES) and len(K_RECEPTION_CASES) == 22
    assert {case.design for case in K_RECEPTION_CASES} == {'search-k8', 'evaluate-k8-iid', 'search-k16',
                                                            'evaluate-k16-iid'}
    assert [reception_variant(case) for case in reception_cases('k8', 'search-k8')] == [
        variant for variant in RECEPTIONS if variant not in RECEPTION_EVALUATION_ONLY]
    assert [reception_variant(case) for case in reception_cases('k8-evaluated', 'evaluate-k8-iid')] == list(RECEPTIONS)
    for layout in ('search-balanced-spatial20', 'evaluate-k8-spatial20', 'evaluate-k8-head-ixi002',
                   'evaluate-k8-perturb', 'editor-64-prepare', 'missing'):
        with pytest.raises(ValueError, match='signal simulation takes'):
            reception_cases('x', layout)


def test_reception_requests_follow_the_case_options():
    record = 'a' * 64
    single, multi, cross = (Case('x', 'reception', RECEPTIONS[variant])
                            for variant in ('single', 'multi-plain', 'cross'))
    assert reception_request(single, record) == {
        'record_id': record, 'waveform': 'burst', 'artifact_scale': 1, 'seed': 2026, 'mode': 'single_source',
        'region_definition': RECEPTION_REGION_DEFINITION, 'source_index': 2}
    assert reception_request(multi, record) == {
        'record_id': record, 'waveform': 'rhythm', 'artifact_scale': 2, 'seed': 7, 'mode': 'multi_source',
        'brain_region': 'frontal'}
    assert reception_request(cross, record)['brain_regions'] == ['frontal', 'occipital']
    assert reception_request(RECEPTION_V1_CASES[0], record) == {
        'record_id': record, 'brain_region': 'frontal', 'waveform': 'rhythm', 'artifact_scale': 2, 'seed': 7}


def test_reception_cases_score_the_layout_against_standard64():
    """Every recorded reception case: one candidate channel per layout electrode (the protocol states K and K - 1
    reference-free dimensions for the candidate), the layout's own bank rows, the request's sources, the four
    conditions equal to their points of the 16-point strength curve, and retention, explained energy and amplitude
    ratio consistent with the recorded metrics."""
    scores = load_baseline(BASELINE)['scores']
    cases = [case for case in CASES if case.command == 'reception']
    assert cases
    for case in cases:
        recorded, count = scores[case.id], layout_count(scores, case.design)
        options = dict(zip(case.options[::2], case.options[1::2]))
        mode, scale = options.get('--mode'), json.loads(options['--artifact-scale'])
        assert recorded['waveforms']['channels'] == {'baseline': 64, 'candidate': count}
        protocol = recorded['protocol']
        dimensions = (protocol['physical_electrode_count'], protocol['independent_reference_dimensions'])
        assert dimensions == (count, count - 1)
        assert protocol.get('experiment_mode') == mode
        assert protocol.get('region_definition') == options.get('--region-definition')
        conditions, curve = recorded['conditions'], recorded['strength_curve']
        assert [(c['condition'], c['artifact_scale']) for c in conditions] == [
            ('clean', 0), ('ecg', scale), ('eog', scale), ('mixed', scale)]
        assert [(c['condition'], c['artifact_scale']) for c in curve] == [('clean', 0)] + [
            (kind, strength) for kind in ('ecg', 'eog', 'mixed') for strength in (0, 0.5, 1, 2, 4)]
        for condition in conditions:
            point = next(c for c in curve if (c['condition'], c['artifact_scale']) == (condition['condition'],
                                                                                    condition['artifact_scale']))
            assert not same_side(point, condition, case.id)
        for point in conditions + curve:
            for side in ('baseline', 'candidate'):
                block = point[side]
                assert abs(block['explained_energy'] - (1 - block['nmse'])) <= 1e-12
            baseline = point['baseline']['explained_energy']
            if baseline <= 1e-8:  # relative_field: no retention against a standard64 that explains nothing
                assert point['field_retention'] is None
            else:
                expected = point['candidate']['explained_energy'] / baseline
                assert abs(point['field_retention'] - expected) <= 1e-12 * abs(expected)
        metrics = recorded['metrics']
        expected = metrics['candidate_clean_bipolar_rms_uv'] / metrics['baseline_clean_bipolar_rms_uv']
        assert abs(metrics['pure_brain_amplitude_ratio'] - expected) <= 1e-12 * expected
        assert 0 < conditions[0]['field_retention'] < 1 and 0 < metrics['pure_brain_amplitude_ratio'] < 1
        source = recorded['source']
        if mode == 'single_source':
            assert source['generation_source_indices'] == [json.loads(options['--source-index'])]
        elif mode == 'cross_region':
            assert source['source_regions'] == options['--brain-regions'].split(',')
        else:  # multi_source and v1: the six generation sources of one region
            assert source['patch_count'] == len(source['generation_source_indices']) == 6
            if '--region-definition' in options:
                assert source['source_regions'] == [options['--brain-region']] * 6
        forward = recorded['forward']
        layout = next(other for other in CASES if other.id == case.design)
        assert forward['record_dataset_id'] == ('cache' if layout.command == 'search' else 'design_evaluation')
        search = layout_search(case.design)
        if search is not None:
            assert forward['candidate_bank_indices'] == scores[search]['candidate_bank_indices']
            assert forward.get('forward_mode', 'exact_bank') == 'exact_bank' and forward['fem_recomputed'] is False
        if mode:
            assert forward['candidate_coordinate_identity']['shape'] == [count, 3]
            assert forward['reference_coordinate_identity']['shape'] == [64, 3]


def test_reception_standard64_side_is_the_same_for_every_layout():
    """The standard64 side of a reception result depends on the request alone: its metrics in every condition and
    curve point, its waveforms, the noise and signal levels, the artifact calibration, the sources and events equal
    those of the 64-electrode search layout's case of the same variant (relative 1e-12; waveform digests exactly)."""
    scores = load_baseline(BASELINE)['scores']
    for case in (case for case in CASES if case.command == 'reception'):
        variant = reception_variant(case)
        reference = scores['reception-64-evaluated-multi-plain' if variant in RECEPTION_EVALUATION_ONLY
                           else 'reception-64-' + variant]
        recorded = scores[case.id]
        found = []
        for key in ('conditions', 'strength_curve'):
            for index, (left, right) in enumerate(zip(reference[key], recorded[key], strict=True)):
                found += same_side(left['baseline'], right['baseline'], f'{case.id}.{key}[{index}].baseline')
        for key in ('physical_electrode_noise_std_uv', 'baseline_prior_contrast_signal_std_uv', 'artifact_calibration',
                    'nominal_prior_snr_db', 'sample_rate_hz', 'duration_s'):
            found += same_side(reference['protocol'][key], recorded['protocol'][key], f'{case.id}.protocol.{key}')
        found += same_side(reference['metrics']['baseline_clean_bipolar_rms_uv'],
                           recorded['metrics']['baseline_clean_bipolar_rms_uv'], f'{case.id}.metrics')
        found += same_side(reference['events'], recorded['events'], f'{case.id}.events')
        if variant != 'v1':
            found += same_side(reference['source'], recorded['source'], f'{case.id}.source')
        waveforms = reference['waveforms']
        for key in ('time_s_sha256', 'source_nam_sha256', 'ecg_latent_sha256', 'eog_latent_sha256', 'baseline_sha256'):
            if recorded['waveforms'][key] != waveforms[key]:
                found.append(f'{case.id}.waveforms.{key} differs')
        assert not found, '\n'.join(found)
        assert set(recorded['waveforms']['candidate_sha256']) == set(RECEPTION_TRACES)


def test_an_evaluated_search_layout_simulates_as_its_search():
    """A coordinate evaluation of a search layout under the default protocol keeps the bank points, so the forward
    provider takes the same bank rows: each variant scores exactly as the search's record (only the record kind
    differs)."""
    scores = load_baseline(BASELINE)['scores']
    pairs = 0
    for case in (case for case in CASES if case.command == 'reception' and case not in RECEPTION_V1_CASES):
        layout = next(other for other in CASES if other.id == case.design)
        if layout.command != 'evaluate' or layout.design == 'standard64':
            continue
        twin = next((other for other in CASES if other.command == 'reception' and other.design == layout.design
                     and other.options == case.options), None)
        if twin is None:
            assert reception_variant(case) in RECEPTION_EVALUATION_ONLY
            continue
        pairs += 1
        expected, actual = scores[twin.id], scores[case.id]
        assert expected['forward'].pop('record_dataset_id') == 'cache'
        assert actual['forward'].pop('record_dataset_id') == 'design_evaluation'
        assert expected == actual, case.id
    assert pairs >= 5


def test_v2_multi_source_without_the_atlas_is_the_v1_engine():
    """v2's multi_source on a saved coordinate evaluation without the atlas runs the v1 engine on the provider's
    rows; the v1 request on the same bank layout, with the same region, waveform, scale and seed, gives the same
    conditions, curve, metrics, events, waveforms and sources (v2 adds the source mode and normals)."""
    scores = load_baseline(BASELINE)['scores']
    v1, v2 = scores['reception-64-v1'], scores['reception-64-evaluated-multi-plain']
    found = []
    for key in ('conditions', 'strength_curve', 'metrics', 'events', 'waveforms'):
        found += same_side(v2[key], v1[key], key)
    found += same_side({key: value for key, value in v2['source'].items() if key in v1['source']
                        and key != 'source_orientation'},
                       {key: value for key, value in v1['source'].items() if key != 'source_orientation'}, 'source')
    assert not found, '\n'.join(found)
    assert v1['forward']['candidate_bank_indices'] == v2['forward']['candidate_bank_indices']
    assert v1['protocol']['physical_electrode_count'] == 64 and 'experiment_mode' not in v1['protocol']


def test_editor_edit_rules():
    """The edits of the editor cases follow fixed rules, so the cases of a K-electrode parent reuse them: every
    eighth slot disabled at the middle of its run of the parent's order, and one move per region to the nearest free
    admissible bank point at least 4 mm from every other enabled electrode (ties to the lower bank index)."""
    assert removed_slots(64) == [4, 12, 20, 28, 36, 44, 52, 60]
    assert removed_slots(16) == [4, 12] and removed_slots(8) == [4] and removed_slots(12) == [6]
    for count in range(8, 65):
        removed = removed_slots(count)
        assert len(removed) == len(set(removed)) == count // 8 and all(0 <= slot < count for slot in removed)
    # Region 0: slots 0 and 1 at bank points 10 (origin) and 13 (6 mm along x); region 1: slot 2 at 20.
    regions = [
        {'bank_indices': [10, 11, 12, 13, 16],
         'xyz_mm': [[0, 0, 0], [-3.5, 0, 0], [0, 3.5, 0], [6, 0, 0], [3, 0, 0]]},
        {'bank_indices': [20, 21, 22], 'xyz_mm': [[100, 0, 0], [100, 0, 4], [100, 0, -5]]},
    ]
    labels = [0, 0, 1]
    slots = [{'bank_index': 10, 'enabled': True}, {'bank_index': 13, 'enabled': True},
             {'bank_index': 20, 'enabled': True}]
    # Point 16 is nearest but 3 mm from slot 1; 11 and 12 tie at 3.5 mm, so the lower index; 21 is 4 mm away.
    assert moved_slots(slots, labels, regions) == [{'slot': 0, 'from': 10, 'to': 11}, {'slot': 2, 'from': 20, 'to': 21}]
    assert slots == [{'bank_index': 11, 'enabled': True}, {'bank_index': 13, 'enabled': True},
                     {'bank_index': 21, 'enabled': True}]
    # A disabled slot does not constrain the spacing (16 is 3 mm from slot 1's point) and is not moved ...
    slots = [{'bank_index': 10, 'enabled': True}, {'bank_index': 13, 'enabled': False},
             {'bank_index': 20, 'enabled': True}]
    assert moved_slots(slots, labels, regions) == [{'slot': 0, 'from': 10, 'to': 16}, {'slot': 2, 'from': 20, 'to': 21}]
    # ... but its bank point stays taken (2, nearest to slot 0), and a slot that cannot move is passed over.
    slots = [{'bank_index': 1, 'enabled': True}, {'bank_index': 2, 'enabled': False},
             {'bank_index': 3, 'enabled': True}, {'bank_index': 5, 'enabled': True}]
    regions = [{'bank_indices': [1, 2, 4], 'xyz_mm': [[0, 0, 0], [1, 0, 0], [8, 0, 0]]},
               {'bank_indices': [3, 5, 6], 'xyz_mm': [[20, 0, 0], [30, 0, 0], [31, 0, 0]]}]
    assert moved_slots(slots, [0, 0, 1, 1], regions) == [{'slot': 0, 'from': 1, 'to': 4},
                                                         {'slot': 3, 'from': 5, 'to': 6}]
    prepared = {'original_indices': [1, 2, 3, 5], 'regions': regions}
    assert editor_slots('identity', prepared, [0, 0, 1, 1]) == (
        [{'bank_index': index, 'enabled': True} for index in (1, 2, 3, 5)], {'removed': [], 'moved': []})
    assert editor_slots('move', prepared, [0, 0, 1, 1]) == (
        [{'bank_index': index, 'enabled': True} for index in (4, 2, 3, 6)],
        {'removed': [], 'moved': [{'slot': 0, 'from': 1, 'to': 4}, {'slot': 3, 'from': 5, 'to': 6}]})


def _minimum_chord(points):
    return min(math.dist(p, q) for i, p in enumerate(points) for q in points[i + 1:])


def test_spacing_cases_keep_their_spacing():
    """Plan 0005 slice 9 (decision K8): the searches at 8 and 10 mm and the 10 mm layout's evaluation, offsets, head
    mapping, edits and signal simulations. Every recorded layout keeps its spacing, the 3 mm offsets score the trials
    that keep it and geometry-reject the others (without scores), every edit keeps the parent's spacing, the search
    seed is that of the same search at 4 mm, and the evaluation of the 10 mm layout is at its bank points."""
    scores = load_baseline(BASELINE)['scores']
    assert [case.id for case in SPACING_CASES] == [
        'search-k16-s8', SPACING_SEARCH, 'evaluate-k16-s8-perturb', 'evaluate-k32-s10-iid', 'evaluate-k32-s10-perturb',
        'evaluate-k32-s10-head-ixi002']
    assert SPACING_EDITOR_CASES == editor_cases('k32-s10', SPACING_SEARCH)
    assert SPACING_RECEPTION_CASES == (reception_cases('k32-s10', SPACING_SEARCH)
                                       + reception_cases('k32-s10-evaluated', 'evaluate-k32-s10-iid'))
    spaced = SPACING_CASES + SPACING_EDITOR_CASES + SPACING_RECEPTION_CASES
    later = spaced + SEARCH_SEED_CASES  # slice 12's cases follow
    assert list(CASES[-len(later):]) == list(later)
    assert all(case_spacing_mm(case) == 4 for case in CASES if case not in spaced)
    assert scores['search-k16-s8']['search_seed'] == scores['search-k16']['search_seed']
    searches = {case.id: case_spacing_mm(case) for case in SPACING_CASES if case.command == 'search'}
    assert searches == {'search-k16-s8': 8, SPACING_SEARCH: 10}
    for case in SPACING_CASES:
        spacing, recorded = case_spacing_mm(case), scores[case.id]
        if case.command == 'search':
            count = int(dict(zip(case.options[::2], case.options[1::2]))['--electrodes'])
            assert sum(recorded['geometry']['actual_region_counts']) == count
            assert recorded['geometry']['minimum_chord_distance_mm'] + 1e-9 >= spacing
            continue
        assert searches[case.design] == spacing  # evaluated at its search's spacing
        assert _minimum_chord(recorded['evaluated_xyz_mm']) >= spacing - 1e-7
        for trial in recorded['trials']:
            if trial['status'] == 'completed':
                assert trial['minimum_chord_distance_mm'] >= spacing - 1e-7 and trial['field_relative'] is not None
            else:
                assert trial['status'] == 'geometry_rejected' and trial['minimum_chord_distance_mm'] < spacing - 1e-7
                assert trial['field_relative'] is None and trial['fixed_estimator_field_relative'] is None
    assert scores['evaluate-k32-s10-iid']['projection_max_mm'] == 0
    statuses = {case: {trial['status'] for trial in scores[case]['trials']}
                for case in ('evaluate-k16-s8-perturb', 'evaluate-k32-s10-perturb')}
    assert statuses == {'evaluate-k16-s8-perturb': {'completed'}, 'evaluate-k32-s10-perturb': {'geometry_rejected'}}
    for case in SPACING_EDITOR_CASES[1:]:
        assert scores[case.id]['minimum_distance_mm'] >= 10 - 1e-7
    moved = scores['editor-k32-s10-move']['edit']['moved']
    assert len(moved) == 2 and all(step['from'] != step['to'] for step in moved)


SEED_0_NOISE = 2026090901  # eeglayoutlab.workflows.local_radius_compute.SEED, the localization noise stream of seed index 0


def test_search_seed_cases_draw_another_seed():
    """Plan 0005 slice 12: the 8- and 16-electrode searches at the seed indices 1 and 2 come last. The seed index
    enters the search seed and the electrode count does not, so search-k8-seed1 and search-k16-seed1 share theirs,
    which differs from search-k8's (seed index 0, the seed of every search of before) and from the seed index 2's;
    the localization noise stream is 2026090901 + index. Only these cases record the stream and the index, last."""
    scores = load_baseline(BASELINE)['scores']
    assert [case.id for case in SEARCH_SEED_CASES] == [
        'search-k8-seed1', 'search-k8-seed2', 'search-k16-seed1', 'search-k16-seed2']
    assert list(CASES[-len(SEARCH_SEED_CASES):]) == list(SEARCH_SEED_CASES)
    for case in SEARCH_SEED_CASES:
        options = dict(zip(case.options[::2], case.options[1::2]))
        base, index = f"search-k{options['--electrodes']}", int(options['--seed-index'])
        assert case.options == next(c for c in CASES if c.id == base).options + ('--seed-index', str(index))
        recorded = scores[case.id]
        assert list(recorded)[-2:] == ['localization_noise_seed', 'seed_index']
        assert recorded['seed_index'] == index and recorded['localization_noise_seed'] == SEED_0_NOISE + index
        assert len(recorded['candidate_bank_indices']) == int(options['--electrodes'])
    assert scores['search-k8-seed1']['search_seed'] == scores['search-k16-seed1']['search_seed']
    assert scores['search-k8-seed2']['search_seed'] == scores['search-k16-seed2']['search_seed'] == 1485197238
    assert len({scores[case]['search_seed'] for case in ('search-k8', 'search-k8-seed1', 'search-k8-seed2')}) == 3
    assert scores['search-k8']['search_seed'] == 741392345
    before = [case for case in CASES if case not in SEARCH_SEED_CASES]
    assert not any({'localization_noise_seed', 'seed_index'} & set(scores[case.id]) for case in before)


def test_only_a_seed_case_records_the_noise_stream():
    """Plan 0005 slice 12: ``scores`` adds the localization noise seed and the seed index of a search whose
    provenance has a seed index, and leaves the scores of a search of before as they were."""
    def run(**provenance):
        return {'result': {'status': 'completed', 'metrics': {'field_relative': .5}, 'geometry': {},
                           'layout': {'candidateBankIndices': [1, 2], 'regionIndices': [0, 1]},
                           'provenance': {'search_seed': 7, 'localization_noise_seed': SEED_0_NOISE, **provenance}}}
    plain = case_scores(SEARCH_SEED_CASES[0], run())
    assert list(plain) == ['metrics', 'geometry', 'candidate_bank_indices', 'region_indices', 'search_seed']
    seeded = run(seed_index=3)
    seeded['result']['provenance']['localization_noise_seed'] = SEED_0_NOISE + 3
    assert case_scores(SEARCH_SEED_CASES[0], seeded) == {**plain, 'localization_noise_seed': SEED_0_NOISE + 3,
                                                         'seed_index': 3}


def test_a_move_keeps_the_parents_spacing():
    """Plan 0005 slice 9: ``moved_slots`` at a wider parent spacing passes over points the 4 mm rule takes."""
    regions = [{'bank_indices': [1, 2, 3], 'xyz_mm': [[0, 0, 0], [5, 0, 0], [-12, 0, 0]]},
               {'bank_indices': [7, 8], 'xyz_mm': [[12, 0, 0], [30, 0, 0]]}]  # point 2 is 7 mm from slot 1
    slots = [{'bank_index': 1, 'enabled': True}, {'bank_index': 7, 'enabled': True}]
    assert moved_slots(copy_slots(slots), [0, 1], regions) == [{'slot': 0, 'from': 1, 'to': 2},
                                                               {'slot': 1, 'from': 7, 'to': 8}]
    assert moved_slots(copy_slots(slots), [0, 1], regions, 10.0) == [{'slot': 0, 'from': 1, 'to': 3},
                                                                     {'slot': 1, 'from': 7, 'to': 8}]
    assert EDITOR_SPACING_MM == 4.0


def copy_slots(slots):
    return [dict(slot) for slot in slots]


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


def radius_worker(root):
    """What follows the interpreter to start the radius worker of ``root``, as the service starts it."""
    return launch.target(str(root), radius_jobs.WORKER_SCRIPT)


def radius_environment(root, env):
    return launch.environment(str(root), radius_jobs.WORKER_SCRIPT, env)


def test_code_mismatch_names_files_that_differ(tmp_path):
    for tree in ('src', 'scripts', 'configs', 'contracts', 'examples/outputs'):
        (tmp_path / tree).mkdir(parents=True)
    (tmp_path / 'src/extra.py').write_text('x = 1\n', encoding='utf-8')
    (tmp_path / 'examples/outputs/run.json').write_text('{}\n', encoding='utf-8')
    mismatch = code_mismatch(tmp_path)
    # A script of this checkout that the root lacks, and the head builder where it is since phase 4, slice 7.
    assert 'src/extra.py' in mismatch and 'scripts/run_area_budget_study.py' in mismatch
    assert 'src/eeglayoutlab/workers/build_head_package.py' in mismatch
    assert 'scripts/build_head_package.py' not in mismatch  # in neither tree: the script is gone
    assert 'src/eeglayoutlab/workers/design_evaluation.py' in mismatch
    # Slice 16: a root without this checkout's examples differs; run outputs are never compared.
    assert 'examples/expected.json' in mismatch and 'examples/outputs/run.json' not in mismatch
    assert 'rsync -a --delete' in sync_hint(tmp_path)


@pytest.mark.parametrize('check', CONSISTENCY, ids=lambda check: check.search)
def test_recorded_k_evaluations_reproduce_their_search(check):
    report, found = consistency(check, load_baseline(BASELINE)['scores'])
    assert not found, '\n'.join(found)
    assert len(report['localization_relative']['seeds']) == len(SEEDS) == 5


def test_consistency_reports_departures():
    scores = load_baseline(BASELINE)['scores']
    check = CONSISTENCY[0]
    moved = json.loads(json.dumps(scores))
    moved[check.evaluation]['nominal']['field_relative'] *= 1 + 1e-8
    moved[check.search]['metrics']['localization_relative'] = 2.0
    _, found = consistency(check, moved)
    assert [line.split(':')[0].split(' ')[0] for line in found] == [
        f'{check.evaluation}.field_relative', f'{check.search}.localization_relative']


def test_add_cases_appends_only_missing_cases_and_keeps_recorded_bytes(tmp_path):
    original = BASELINE.read_text(encoding='utf-8')
    recorded = load_baseline(BASELINE)['scores']
    document = json.loads(original)
    later = [case.id for case in CASES[len(K64_CASES):]]
    for case_id in later:
        del document['cases'][case_id], document['scores'][case_id]
    partial = tmp_path / 'baseline.json'
    partial.write_text(json.dumps(document, indent=1) + '\n', encoding='utf-8')
    # Removing the slice 3 cases and adding them back gives the recorded file, byte for byte.
    assert add_cases(recorded, partial) == later
    assert partial.read_text(encoding='utf-8') == original
    assert add_cases(recorded, partial) == []
    assert partial.read_text(encoding='utf-8') == original
    partial.write_text(json.dumps(document, indent=2), encoding='utf-8')
    with pytest.raises(ValueError, match='not in the form --write gives'):
        add_cases(recorded, partial)
    document['cases']['evaluate-search-iid']['options'] = ['--radius', '3']
    partial.write_text(json.dumps(document, indent=1) + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='defined differently: evaluate-search-iid'):
        add_cases(recorded, partial)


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


@pytest.mark.parametrize('check', CONSISTENCY, ids=lambda check: check.search)
@pytest.mark.native_runtime
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_k_evaluation_reproduces_its_search(captured, check):
    _, found = consistency(check, captured)
    assert not found, '\n'.join(found)


@pytest.mark.parametrize('codes, radius, cap', [(('FL', 'FR'), 60, 60), (('PL', 'PL'), 80, 56.5)], ids=['FL-FR', 'PL-PL'])
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_a_request_every_region_holds_alone_can_still_find_no_layout(codes, radius, cap):
    """Slice 9 review: the capacity table bounds each region on its own, so ``regions_fit`` is no promise of a layout.
    At 10 mm with 64 electrodes, FL + FR at 60 mm and PL + PL at 80 mm need 32 per region, at most each region's lower
    bound (32 and 41), yet the search, run by the root's worker as the service runs it, constructs no layout: the two
    forehead regions are built side by side (one reaches 32 only with at most 23 beside it), and two regions of one
    site may not touch, so their common radius stays at or below 56 mm (``cap``). Should a later search find one,
    choose another counterexample; the verdict stays ``regions_fit`` either way."""
    from eeglayoutlab.jobs import radius_capacity
    from eeglayoutlab.schemas.radius_search import submitted_request

    root = Path(REGRESSION_ROOT).resolve()
    assert root != REPO.resolve(), 'run the regression on a scratch root, not on this checkout'
    request = submitted_request({'region_count': 2, 'radius_mm': radius, 'mode': 'preset', 'mask_codes': list(codes),
                                 'min_spacing_mm': 10})
    answer = radius_capacity.assess(request, radius_capacity.read_table(str(root)))
    assert answer['verdict'] == 'regions_fit'
    assert all(r['required'] == 32 <= r['lower'] for r in answer['regions'])
    done = subprocess.run([sys.executable, *radius_worker(root)], input=json.dumps(request),
                          cwd=root, env=radius_environment(root, os.environ), capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
    result = json.loads(done.stdout.strip().splitlines()[-1])['result']
    assert result['status'] == 'no_layout'
    assert result['message'] == ('在当前候选网格、10mm间距和有限搜索预算内，未构造出满足严格区域约束的64点布局；'
                                 '这不是数学不可行证明。')
    radii = [a['common_graph_radius_mm'] for a in result['diagnostics']['attempts'] if 'common_graph_radius_mm' in a]
    assert radii and max(radii) <= cap


# Plan 0005 slice 11: the members of a result that time the run, and differ between a warm and a fresh worker.
ELAPSED = (('elapsed_seconds',), ('total_elapsed_seconds',), ('diagnostics', 'dictionary_margin_proxy', 'elapsed_seconds'))


def search_request(case):
    """The canonical radius request of a search case, as the command line builds it."""
    from eeglayoutlab.cli.run import search_request_from_options
    from eeglayoutlab.schemas.radius_search import submitted_request

    flags = case.options
    return submitted_request(search_request_from_options({flag[2:]: value for flag, value in zip(flags[::2], flags[1::2])}))


def without_elapsed(result):
    result = json.loads(json.dumps(result))
    for path in ELAPSED:
        owner = result
        for key in path[:-1]:
            owner = owner.get(key, {}) if isinstance(owner, dict) else {}
        if isinstance(owner, dict):
            owner.pop(path[-1], None)
    return result


def test_search_requests_of_the_baseline():
    requests = [search_request(case) for case in CASES if case.command == 'search']
    assert len(requests) == 12 and len({json.dumps(request) for request in requests}) == 12
    assert requests[0] == {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']}
    # Slice 12: the seed cases end with their seed index; seed index 0 is the request without one.
    assert [list(request)[-1] for request in requests[-4:]] == ['seed_index'] * 4
    assert [request['seed_index'] for request in requests[-4:]] == [1, 2, 1, 2]
    assert search_request(Case('k8-seed0', 'search', CASES[4].options + ('--seed-index', '0'))) == requests[4]
    assert without_elapsed({'elapsed_seconds': 1, 'total_elapsed_seconds': 2, 'diagnostics': {
        'dictionary_margin_proxy': {'elapsed_seconds': 3, 'value': 4}}, 'x': 5}) == {
        'diagnostics': {'dictionary_margin_proxy': {'value': 4}}, 'x': 5}


@pytest.mark.native_runtime
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_a_warm_worker_gives_the_one_shot_results():
    """Plan 0005 slice 11: the 8 search cases through one ``--serve`` worker, in the order of the baseline, equal
    each case run by its own one-request worker in every member but the three elapsed times. Slice 12 added the 4
    searches at seed indices 1 and 2, which follow the others."""
    from eeglayoutlab.jobs.radius import WORKER_ENV
    from eeglayoutlab.schemas import jsjson

    root = Path(REGRESSION_ROOT).resolve()
    assert root != REPO.resolve(), 'run the regression on a scratch root, not on this checkout'
    mismatch = code_mismatch(root)
    assert not mismatch, f'{len(mismatch)} code files differ from this checkout; update the root:\n{sync_hint(root)}'
    script = radius_worker(root)
    env = radius_environment(root, {**os.environ, **WORKER_ENV})
    requests = [search_request(case) for case in CASES if case.command == 'search']

    def last_result(text):
        events = [json.loads(line) for line in text.splitlines() if line.strip()]
        return [event['result'] for event in events if event.get('type') == 'result'], events

    fresh = []
    for request in requests:
        done = subprocess.run([sys.executable, '-u', *script], input=jsjson.stringify(request), cwd=root, env=env,
                              capture_output=True, text=True, timeout=600)
        assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
        fresh.append(last_result(done.stdout)[0][-1])
    lines = ''.join(jsjson.stringify(request) + '\n' for request in requests)
    done = subprocess.run([sys.executable, '-u', *script, '--serve'], input=lines, cwd=root, env=env,
                          capture_output=True, text=True, timeout=1800)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
    warm, events = last_result(done.stdout)
    assert [event['served'] for event in events if event['type'] == 'ready'] == list(range(len(requests) + 1))
    assert len(warm) == len(requests)
    for case_request, one, served in zip(requests, fresh, warm):
        assert without_elapsed(served) == without_elapsed(one), case_request


@pytest.mark.native_runtime
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_a_warm_worker_gives_the_seed_0_scores_after_another_seed_index():
    """Plan 0005 slice 12 (spec C2): one ``--serve`` worker answers the 8-electrode search at seed index 2, then at
    seed index 0, then the 64-electrode balanced search at seed index 0. Each gives its recorded scores: the worker's
    standard64 reference is cached per localization noise stream, so a seed-0 search after a seed-2 one does not
    reuse the seed-2 reference (it would score localization 0.20898 instead of 0.20680). The seed-2 answer carries
    search seed 1485197238, noise stream 2026090903 and the seed index in its provenance and request echo."""
    from eeglayoutlab.jobs.radius import WORKER_ENV
    from eeglayoutlab.schemas import jsjson

    root = Path(REGRESSION_ROOT).resolve()
    assert root != REPO.resolve(), 'run the regression on a scratch root, not on this checkout'
    mismatch = code_mismatch(root)
    assert not mismatch, f'{len(mismatch)} code files differ from this checkout; update the root:\n{sync_hint(root)}'
    baseline = load_baseline(BASELINE)
    cases = [next(case for case in CASES if case.id == name)
             for name in ('search-k8-seed2', 'search-k8', 'search-balanced-iid')]
    requests = [search_request(case) for case in cases]
    lines = ''.join(jsjson.stringify(request) + '\n' for request in requests)
    done = subprocess.run([sys.executable, '-u', *radius_worker(root), '--serve'],
                          input=lines, cwd=root, env=radius_environment(root, {**os.environ, **WORKER_ENV}),
                          capture_output=True, text=True,
                          timeout=1200)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
    events = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
    served = [event['result'] for event in events if event.get('type') == 'result']
    assert len(served) == len(cases)
    for case, request, result in zip(cases, requests, served):
        assert result['request'] == request
        found = differences(baseline['scores'][case.id], case_scores(case, {'result': result}), case.id,
                            baseline['tolerance'])
        assert not found, '\n'.join(found[:40])
    seeded, plain = served[0]['provenance'], served[1]['provenance']
    assert (seeded['search_seed'], seeded['localization_noise_seed'], seeded['seed_index']) == (
        1485197238, 2026090903, 2)
    assert list(served[0]['request'])[-1] == 'seed_index'
    assert (plain['search_seed'], plain['localization_noise_seed'], 'seed_index' in plain) == (
        741392345, SEED_0_NOISE, False)


@pytest.mark.native_runtime
@pytest.mark.skipif(not REGRESSION_ROOT, reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
def test_examples_match_expected(tmp_path):
    env = {**os.environ}
    env['PYTHONPATH'] = f"{REPO / 'src'}:{env['PYTHONPATH']}" if env.get('PYTHONPATH') else str(REPO / 'src')
    done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.cli.main', 'examples', 'run', '--root',
                           str(Path(REGRESSION_ROOT).resolve()), '--out-dir', str(tmp_path)],
                          cwd=REPO, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
