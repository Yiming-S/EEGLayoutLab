"""The numbers of the last 0.x stay the numbers of 1.0 (phase 4 plan, slice 0 and rule 1).

The file checks always run: ``phase4-baseline.json`` holds every case of ``phase4_baseline.CASES`` as it is defined
now, with tolerance 0, and the cases it shares with ``k64-baseline.json`` have that file's numbers bit for bit, so
the two baselines cannot drift apart. It also holds the four examples with every number of their results, the third
of them a study over eleven heads as a whole, and a data prior fitted from three covariance summaries. The comparison reruns every case on a scientific root and expects the recorded
numbers exactly; it needs a scratch clone with the native runtime and the heads whose code equals this checkout:
set ``EEG_REGRESSION_ROOT`` (``python tests/regression/k64_baseline.py`` prints the command that updates the clone).
It takes about five minutes on the Mac the file was captured on, and is bit for bit only there (decision F6).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import k64_baseline as kb  # noqa: E402
import phase4_baseline as p4  # noqa: E402


def test_the_file_holds_every_case_as_it_is_defined_and_compares_exactly():
    baseline = p4.load_baseline()
    assert baseline['tolerance'] == 0.0 and baseline['captured_with']['platform'] == 'Darwin arm64'
    assert list(baseline['cases']) == [case.id for case in p4.CASES] == list(baseline['scores'])
    assert len(p4.CASES) == len(kb.CASES) + len(p4.NEW_CASES) == 118 and len({case.id for case in p4.CASES}) == 118
    assert baseline['inputs'] == {p4.PRIOR_FILE: p4.PRIOR, p4.JOINT_FILE: p4.JOINT}  # the files the options name
    for case in p4.CASES:
        assert baseline['cases'][case.id] == kb._definition(case), case.id
    assert p4.compare(baseline, baseline['scores']) == {}
    # One bit of one number is a difference, and so is a case that is missing or was never recorded.
    changed = {**baseline['scores'], 'search-field': {**baseline['scores']['search-field']}}
    metrics = dict(changed['search-field']['metrics'])
    metrics['field_relative'] = float.fromhex((metrics['field_relative'] * (1 + 2 ** -52)).hex())
    assert metrics['field_relative'] != baseline['scores']['search-field']['metrics']['field_relative']
    changed['search-field']['metrics'] = metrics
    assert list(p4.compare(baseline, changed)) == ['search-field']
    fewer = {case_id: scores for case_id, scores in baseline['scores'].items() if case_id != 'search-k16-joint'}
    assert p4.compare(baseline, fewer) == {'search-k16-joint': ['missing']}
    assert p4.compare({**baseline, 'scores': fewer}, baseline['scores']) == {'search-k16-joint': ['not recorded']}


def test_the_file_holds_the_four_examples_and_the_study_as_a_whole():
    baseline = p4.load_baseline()
    examples = baseline['examples']
    assert list(examples) == list(p4.EXAMPLES) and p4.compare_examples(baseline, examples) == {}
    # The 39 scores the examples check within 1e-6 are among the recorded numbers, here exactly.
    expected = json.loads((kb.REPO / 'examples/expected.json').read_text(encoding='utf-8'))['scores']
    for name in ('01-standard64', '02-compact-search', '04-eight-channel'):
        nominal = examples[name]['evaluation']['nominal']
        wanted = expected[name].get('evaluation', expected[name])
        assert {key: nominal[key] for key in wanted} == wanted, name
    for name in ('02-compact-search', '04-eight-channel'):
        search = examples[name]['search']
        got = {**search['metrics'], 'union_area_cm2': search['geometry']['union_area_cm2']}
        assert {key: got[key] for key in expected[name]['search']} == expected[name]['search'], name
    study = examples['03-cross-head']
    group = study['aggregation']['groups'][0]
    assert study['aggregation']['completed_cases'] == expected['03-cross-head']['completed_cases'] == 11
    for key in ('field_relative', 'localization_relative'):
        assert group['nominal'][key] == expected['03-cross-head'][key], key
    # The study as a whole: eleven heads, each with the summary the study keeps and its own result, which agree.
    assert study['protocol'] == 'heads' and len(study['cases']) == 11
    assert len({case['head_id'] for case in study['cases']}) == 11 and study['cases'][0]['head_id'] == 'ernie_xh'
    for case in study['cases']:
        assert case['status'] == 'completed' and case['summary']['nominal'] == case['result']['nominal'], case['head_id']
    fields = [case['result']['nominal']['field_relative'] for case in study['cases']]
    assert len(set(fields)) == 11  # the heads differ
    assert examples['04-eight-channel']['evaluation']['robustness']  # standard/2
    # One bit of one head's result is a difference, and so is an example that is missing or was never recorded.
    changed = json.loads(json.dumps(examples))
    value = changed['03-cross-head']['cases'][7]['result']['nominal']['field_relative']
    changed['03-cross-head']['cases'][7]['result']['nominal']['field_relative'] = float.fromhex((value * (1 + 2 ** -52)).hex())
    assert list(p4.compare_examples(baseline, changed)) == ['03-cross-head']
    fewer = {name: scores for name, scores in examples.items() if name != '04-eight-channel'}
    assert p4.compare_examples(baseline, fewer) == {'04-eight-channel': ['missing']}
    assert p4.compare_examples({**baseline, 'examples': fewer}, examples) == {'04-eight-channel': ['not recorded']}


def test_the_file_holds_a_data_prior_fitted_from_the_three_summaries():
    baseline = p4.load_baseline()
    fit = baseline['prior_fit']
    assert p4.compare_prior(baseline, fit) == [] and p4.compare_prior({'scores': {}}, fit) == ['not recorded']
    summaries = sorted(p4.PRIOR_SUMMARIES.glob('*.summary.json'))
    assert [path.name for path in summaries] == [f'model-{index}.summary.json' for index in range(3)]
    channels = json.loads(summaries[0].read_text(encoding='utf-8'))['channels']
    assert fit['schema'] == 'eeg-data-prior/1' and fit['channels'] == channels and len(channels) == 29
    assert [row['label'] for row in fit['inputs']] == ['model-0', 'model-1', 'model-2']
    assert fit['channels_outside_table'] == [] and fit['summaries_excluded'] == []
    # Three summaries: the held-out check ran, and each summary has its own fit beside the pooled one.
    assert fit['fit']['cross_validated'] is True and fit['fit']['held_out'] is not None
    assert len(fit['fit']['per_summary']) == 3 and all('region_gain' in row for row in fit['fit']['per_summary'])
    assert len(fit['request']['region_gain']) == len(fit['regions']) == 7 and len(set(fit['request']['region_gain'])) == 7
    assert 'sha256' not in json.dumps(fit['provenance']).replace('bank_sha256', '')  # no code digest: it never changes
    # The last digit of one gain is a difference.
    changed = json.loads(json.dumps(fit))
    changed['request']['region_gain'][3] = round(changed['request']['region_gain'][3] + 1e-3, 4)
    assert p4.compare_prior(baseline, changed) == [
        f"prior.request.region_gain[3]: {fit['request']['region_gain'][3]!r} != {changed['request']['region_gain'][3]!r}"]


def test_the_cases_of_the_k64_baseline_have_its_numbers_bit_for_bit():
    older, newer = kb.load_baseline()['scores'], p4.load_baseline()['scores']
    assert set(older) <= set(newer) and len(older) == 111
    for case_id, scores in older.items():
        assert kb.differences(scores, newer[case_id], case_id, 0.0) == [], case_id


def test_the_new_cases_are_the_request_kinds_the_older_file_lacks(tmp_path):
    scores = p4.load_baseline()['scores']
    assert [case.id for case in p4.NEW_CASES] == ['search-field', 'search-k16-s7.2', 'search-k16-s7.4', 'search-k16-head', 'search-k16-prior',
                                                  'search-k16-joint', 'evaluate-search-prior']
    plain = scores['search-k16']
    for case_id in ('search-k16-s7.4', 'search-k16-head', 'search-k16-prior', 'search-k16-joint'):
        got = scores[case_id]
        assert len(got['candidate_bank_indices']) == 16 and got['search_seed'] == plain['search_seed'], case_id
        assert got['metrics']['field_relative'] != plain['metrics']['field_relative'], case_id  # another question
    # The decimal is the spacing. The 4 mm search leaves 7.28 mm between its closest pair and the 8 mm one 10.54 mm.
    # At 7.2 mm the closest pair is still 7.28 mm apart (rounded up to 8 it would be the 8 mm layout); at 7.4 mm
    # it is not (rounded down, or to the nearest millimetre, it would be).
    def closest(case_id):
        return scores[case_id]['geometry']['minimum_chord_distance_mm']

    assert 7.2 < closest('search-k16') == closest('search-k16-s7.2') < 7.4 <= closest('search-k16-s7.4')
    assert closest('search-k16-s7.2') < 8 <= closest('search-k16-s8')
    assert scores['search-k16-s7.2']['candidate_bank_indices'] != scores['search-k16-s8']['candidate_bank_indices']
    assert scores['search-k16-s7.4']['candidate_bank_indices'] != plain['candidate_bank_indices']
    # The joint search records each head: the worst head's field is the search's own, and the heads differ.
    joint = scores['search-k16-joint']
    heads = joint['shared_heads']['heads']
    assert [head['head_id'] for head in heads] == joint['shared_heads']['design_head_ids'] == p4.JOINT['design_head_ids']
    fields = {head['head_id']: head['metrics']['field_relative'] for head in heads}
    assert len(set(fields.values())) == 2 and min(fields.values()) == joint['shared_heads']['worst_field_relative']
    assert fields[joint['shared_heads']['worst_field_head_id']] == joint['metrics']['field_relative']
    assert len(scores['search-field']['candidate_bank_indices']) == 64
    assert scores['search-field']['metrics']['field_relative'] >= scores['search-balanced-iid']['metrics']['field_relative']
    assert scores['evaluate-search-prior']['noise_model'] != scores['evaluate-search-iid']['noise_model']
    # The prior and the joint request are written where the options name them, and only there.
    placed = {case.id: case for case in p4.placed(p4.NEW_CASES, tmp_path)}
    prior, joint = tmp_path / 'phase4-prior.json', tmp_path / 'phase4-joint.request.json'
    assert placed['search-k16-prior'].options[-1] == str(prior) == placed['evaluate-search-prior'].options[-1]
    assert placed['search-k16-joint'].options == (str(joint),)
    assert kb.json.loads(prior.read_text()) == p4.PRIOR and kb.json.loads(joint.read_text()) == p4.JOINT
    assert placed['search-field'] == p4.NEW_CASES[0]
    assert not [option for case in placed.values() for option in case.options if '{' in option]


@pytest.mark.native_runtime
@pytest.mark.skipif(not os.environ.get('EEG_REGRESSION_ROOT'), reason='set EEG_REGRESSION_ROOT to a scratch scientific root')
@pytest.mark.skipif(f'{platform.system()} {platform.machine()}' != 'Darwin arm64',
                    reason='the file was captured on macOS arm64; another platform gives other bits (decision F6)')
def test_a_fresh_run_gives_the_recorded_numbers_bit_for_bit(tmp_path):
    root = Path(os.environ['EEG_REGRESSION_ROOT']).resolve()
    assert kb.code_mismatch(root) == [], kb.sync_hint(root)
    assert p4.compare(p4.load_baseline(), p4.run(root, tmp_path)) == {}
    assert p4.compare_examples(p4.load_baseline(), p4.run_examples(root, tmp_path)) == {}
    assert p4.compare_prior(p4.load_baseline(), p4.run_prior(root, tmp_path)) == []
