"""The three layers of the Pareto comparison: ranking mathematics, eligibility rules, and records and reports.

``core.decision.ranking`` ranks points and knows no objective; ``core.decision.eligibility`` holds the rules of a
comparison and ranks nothing; ``core.pareto`` reads records and writes the command line's report, and still gives
every name it gave before the split. ``tests/cli/test_pareto_eeg_channels.py`` compares the whole with
``webapp/lib/pareto.ts`` byte for byte; this file checks each layer by its own definition and that the layers stay
apart, so a new ranking algorithm changes one module and no rule, and a new rule no mathematics.
"""
from __future__ import annotations

import ast
import itertools
import math
from pathlib import Path
import random

import pytest

from eeglayoutlab.core import decision, pareto
from eeglayoutlab.core.decision import analysis, eligibility, ranking

CORE = Path(pareto.__file__).resolve().parent


def _imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom):
            found.add('.' * node.level + (node.module or ''))
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def test_the_layers_import_only_what_they_stand_on():
    assert _imports(CORE / 'decision/ranking.py') == {'__future__', 'typing', '...compat.jssort'}
    assert _imports(CORE / 'decision/eligibility.py') == {'__future__', 'math', 'typing', '...compat.jssort', '...schemas'}
    assert _imports(CORE / 'decision/analysis.py') == {'__future__', 'typing', '.eligibility', '.ranking'}
    assert _imports(CORE / 'pareto.py') == {'__future__', 'typing', '..schemas', '.decision'}


def test_the_report_module_gives_the_layers_names_as_before():
    moved = {'dominates': ranking, 'pareto_ranks': ranking, 'pareto_analysis': analysis,
             'PARETO_OBJECTIVES': eligibility, 'DEFAULT_OBJECTIVES': eligibility, 'PARETO_REFERENCE': eligibility,
             'comparison_group': eligibility, 'is_standard64_reference': eligibility, 'seed_group': eligibility,
             'seed_index_of': eligibility, 'aggregate_seeds': eligibility}
    for name, module in moved.items():
        assert getattr(pareto, name) is getattr(module, name) is getattr(decision, name), name
    assert set(moved) | {'PARETO_SCHEMA', 'robustness_summary_from_block', 'summary_objectives', 'run_objectives',
                         'pareto_cli_report'} == set(pareto.__all__)
    source = (CORE / 'pareto.py').read_text(encoding='utf-8')
    for name in moved:
        assert f'def {name}(' not in source and f'\n{name}' not in source, name  # one definition, in its layer


def _fronts_by_definition(points, directions):
    """Rank 1 is every point no other point dominates; rank k the same among the points of no lower rank."""
    def better(a, b):
        gains = [(x - y) if d == 'max' else (y - x) for x, y, d in zip(a, b, directions)]
        return all(g >= -ranking.TIE for g in gains) and any(g > ranking.TIE for g in gains)
    rank, left, current = [0] * len(points), set(range(len(points))), 1
    while left:
        front = {i for i in left if not any(better(points[j], points[i]) for j in left if j != i)}
        for i in front:
            rank[i] = current
        left -= front
        current += 1
    dominated_by = [sum(better(points[j], points[i]) for j in range(len(points)) if j != i) for i in range(len(points))]
    return rank, dominated_by


def test_ranks_are_the_non_dominated_fronts_and_ties_within_the_tolerance_are_equal():
    assert ranking.TIE == 1e-12
    assert ranking.dominates([1, 1], [1, 0], ['max', 'max']) and not ranking.dominates([1, 0], [1, 1], ['max', 'max'])
    assert ranking.dominates([1, 0], [1, 1], ['max', 'min']) and not ranking.dominates([1, 1], [1, 1], ['max', 'min'])
    assert not ranking.dominates([1 + 5e-13, 1], [1, 1], ['max', 'max'])  # a gain within the tolerance is a tie
    assert ranking.dominates([1 + 2e-12, 1], [1, 1], ['max', 'max'])
    assert not ranking.dominates([2, 1 - 2e-12], [1, 1], ['max', 'max'])  # worse on one objective by more than a tie
    assert ranking.pareto_ranks([], ['max']) == {'rank': [], 'dominatedBy': []}
    rng = random.Random(4)
    for _ in range(300):
        k, n = rng.randint(1, 4), rng.randint(1, 12)
        directions = [rng.choice(['max', 'min']) for _ in range(k)]
        points = [[rng.choice([0, .25, .5, .75]) + rng.choice([0, 4e-13, 3e-12]) for _ in range(k)] for _ in range(n)]
        rank, dominated_by = _fronts_by_definition(points, directions)
        assert ranking.pareto_ranks(points, directions) == {'rank': rank, 'dominatedBy': dominated_by}


def test_rows_go_by_rank_then_by_the_first_objective_and_ties_keep_their_order():
    points = [[.5, .5], [.9, .1], [.9, .1], [.1, .9], [.4, .4], [.5, .5]]
    rows = ranking.ranked_rows(list('abcdef'), points, ['max', 'max'])
    assert [(row['item'], row['rank'], row['dominated_by']) for row in rows] == [
        ('b', 1, 0), ('c', 1, 0), ('a', 1, 0), ('f', 1, 0), ('d', 1, 0), ('e', 2, 2)]
    assert [row['values'] for row in rows] == [points['abcdef'.index(row['item'])] for row in rows]
    low_first = ranking.ranked_rows(list('abcdef'), points, ['min', 'max'])
    assert [row['item'] for row in low_first][:1] == ['d'] and low_first[0]['rank'] == 1
    assert ranking.ranked_rows([], [], ['max']) == []
    for permutation in itertools.permutations(range(4)):  # the order within a rank never changes a rank
        shuffled = [points[i] for i in permutation]
        ranks = {tuple(row['values']): row['rank'] for row in ranking.ranked_rows(list(permutation), shuffled, ['max', 'max'])}
        assert ranks == {tuple(points[i]): 1 for i in range(4)}


def test_an_item_without_a_finite_value_is_left_out_and_never_scored_as_zero():
    def item(name, field):
        return {'item': name, 'values': {'field': field, 'p90': 3.0}}
    items = [item('number', .5), item('zero', 0), item('none', None), item('nan', math.nan), item('inf', math.inf),
             item('text', '0.9'), item('flag', True), {'item': 'no values'}]
    complete, excluded = eligibility.complete_items(items, ['field', 'p90'])
    assert [entry['item'] for entry in complete] == ['number', 'zero']
    assert excluded == ['none', 'nan', 'inf', 'text', 'flag', 'no values']
    result = analysis.pareto_analysis(items, ['field'])
    assert [row['item'] for row in result['rows']] == ['number', 'zero'] and result['excluded'] == excluded
    assert result['objectives'] == [{'id': 'field', 'label': '重建保留率', 'direction': 'max', 'unit': 'ratio'}]
    assert result['objectives'][0] is not eligibility.PARETO_OBJECTIVES[0]  # a copy: the catalog is not handed out
    for chosen in ([], ['field', 'field'], ['unknown'], ['field', 'unknown']):
        with pytest.raises(ValueError, match='请选择不重复的比较目标'):
            eligibility.chosen_objectives(chosen)
    assert eligibility.OBJECTIVE_IDS == tuple(objective['id'] for objective in eligibility.PARETO_OBJECTIVES)


def test_a_comparison_ranks_with_the_ranking_layer_alone(monkeypatch):
    """Another ranking algorithm changes ``decision.ranking`` and nothing else: the rules give it eligible points."""
    seen = []

    def reversed_rows(items, points, directions):
        seen.append((list(items), [list(point) for point in points], list(directions)))
        return [{'item': item, 'values': point, 'rank': 1, 'dominated_by': 0} for item, point in zip(items, points)][::-1]

    monkeypatch.setattr(analysis, 'ranked_rows', reversed_rows)
    items = [{'item': 'a', 'values': {'field': .2, 'p90': 9}}, {'item': 'b', 'values': {'field': None, 'p90': 1}},
             {'item': 'c', 'values': {'field': .7, 'p90': 4}}]
    result = pareto.pareto_analysis(items, ['p90', 'field'])
    assert seen == [(['a', 'c'], [[9.0, .2], [4.0, .7]], ['min', 'max'])]
    assert [row['item'] for row in result['rows']] == ['c', 'a'] and result['excluded'] == ['b']
