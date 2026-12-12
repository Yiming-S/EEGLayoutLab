"""The coverage distance and the two rankings (``core.geometry.ranking``, ``workflows.head_fit``) against
``webapp/lib/layout-geometry-ranking.ts`` and against hand-computed cases."""
from __future__ import annotations

import copy
import math
from pathlib import Path

import pytest

from eeglayoutlab.core.geometry.ranking import coordinate_key, coverage_distance_mm
from eeglayoutlab.workflows.head_fit import rank_layouts, reference_targets
from eeglayoutlab.schemas import jsjson

from .cli_support import ROOT, needs_node, run_node_driver

DRIVER = Path(__file__).resolve().parent / 'parity/geometry_ranking.mjs'


def _targets() -> list[list[float]]:
    return reference_targets(str(ROOT))


def _subset(targets, start, step=4, offset=(0.0, 0.0, 0.0)):
    return [[value + offset[axis] for axis, value in enumerate(targets[index])]
            for index in range(start, len(targets), step)]


def _pools(targets):
    sixteen = [
        {'id': 'b-plain', 'xyz_mm': _subset(targets, 0), 'field_relative': 0.71},
        {'id': 'a-shifted', 'xyz_mm': _subset(targets, 1, offset=(1.5, -2.25, 0.125)), 'field_relative': 0.71},  # field tie
        {'id': 'c-third', 'xyz_mm': _subset(targets, 2, offset=(-3.0, 0.5, 4.75)), 'field_relative': 0.64},
        {'id': 'd-fourth', 'xyz_mm': _subset(targets, 3), 'field_relative': 0.83},
        {'id': 'e-same-as-b', 'xyz_mm': list(reversed(_subset(targets, 0))), 'field_relative': 0.9},  # same positions
        {'id': 'f-negative', 'xyz_mm': _subset(targets, 1), 'field_relative': -0.01},
        {'id': 'g-no-score', 'xyz_mm': _subset(targets, 2)},
        {'id': 'h-no-layout', 'xyz_mm': None, 'field_relative': 0.5},
        {'id': 'i-five-points', 'xyz_mm': targets[:5], 'field_relative': 0.5},
        {'id': 'j-twice', 'xyz_mm': _subset(targets, 3, offset=(9.0, 0.0, 0.0)), 'field_relative': 0.4},
        {'id': 'j-twice', 'xyz_mm': _subset(targets, 3, offset=(0.0, 9.0, 0.0)), 'field_relative': 0.41},
        {'id': 'k-far', 'xyz_mm': _subset(targets, 0, offset=(0.0, 0.0, 30.0)), 'field_relative': 0.2},
    ]
    sixty_four = [
        {'id': 'reference-shuffled', 'xyz_mm': targets[32:] + targets[:32], 'field_relative': 1.0},
        {'id': 'moved-a', 'xyz_mm': [[x + 2.0, y, z] for x, y, z in targets], 'field_relative': 0.97},
        {'id': 'moved-b', 'xyz_mm': [[x, y - 2.0, z] for x, y, z in targets], 'field_relative': 0.99},
    ]
    # Unusable ids: each is left out as invalid_record_id under '', and the string '7' stays apart from the number 7.
    ids = [
        {'id': '', 'xyz_mm': _subset(targets, 0), 'field_relative': 0.6},
        {'id': 7, 'xyz_mm': _subset(targets, 1), 'field_relative': 0.6},
        {'id': None, 'xyz_mm': _subset(targets, 2), 'field_relative': 0.6},
        {'id': '7', 'xyz_mm': _subset(targets, 3), 'field_relative': 0.5},
    ]
    return [{'count': 16, 'items': sixteen}, {'count': 64, 'items': sixty_four}, {'count': 16, 'items': ids}]


def test_coverage_distance_is_the_mean_nearest_distance():
    targets = [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 8.0, 0.0]]
    assert coverage_distance_mm([[0.0, 0.0, 0.0]], targets) == pytest.approx((0 + 10 + 8) / 3)
    assert coverage_distance_mm([[0.0, 0.0, 0.0], [10.0, 0.0, 3.0]], targets) == pytest.approx((0 + 3 + 8) / 3)
    reference = _targets()
    assert len(reference) == 64 and all(len(point) == 3 for point in reference)
    assert coverage_distance_mm(reference, reference) == 0.0
    assert coverage_distance_mm(list(reversed(reference)), reference) == 0.0
    with pytest.raises(ValueError):
        coverage_distance_mm([], reference)


def test_rankings_share_one_pool_and_leave_the_items_alone():
    targets = _targets()
    pool = _pools(targets)[0]['items']
    before = copy.deepcopy(pool)
    ranking = rank_layouts(pool, targets)
    assert pool == before
    ids = [row['id'] for row in ranking['rows']]
    assert ids == ['d-fourth', 'a-shifted', 'b-plain', 'c-third', 'k-far']  # field descending, the tie by id
    assert sorted(row['id'] for row in ranking['geometry_rows']) == sorted(ids)
    assert [row['field_rank'] for row in ranking['rows']] == [1, 2, 3, 4, 5]
    assert [row['geometry_rank'] for row in ranking['geometry_rows']] == [1, 2, 3, 4, 5]
    distances = [row['geometry_distance_mm'] for row in ranking['geometry_rows']]
    assert distances == sorted(distances) and ranking['geometry_rows'][-1]['id'] == 'k-far'
    assert ranking['excluded'] == [
        {'id': 'e-same-as-b', 'reason': 'duplicate_coordinates', 'kept_id': 'b-plain'},
        {'id': 'f-negative', 'reason': 'invalid_field_score'},
        {'id': 'g-no-score', 'reason': 'missing_field_score'},
        {'id': 'h-no-layout', 'reason': 'missing_coordinates'},
        {'id': 'i-five-points', 'reason': 'invalid_coordinates'},
        {'id': 'j-twice', 'reason': 'duplicate_record_id'},
        {'id': 'j-twice', 'reason': 'duplicate_record_id'},
    ]
    assert ranking['exclusion_counts'] == {'duplicate_coordinates': 1, 'invalid_field_score': 1, 'missing_field_score': 1,
                                           'missing_coordinates': 1, 'invalid_coordinates': 1, 'duplicate_record_id': 2}
    for bad in ([[0.0, 0.0, math.nan]] * 8, [[0.0, 0.0]] * 8, 'points', [[0.0, 0.0, 0.0]] * 65):
        assert rank_layouts([{'id': 'x', 'xyz_mm': bad, 'field_relative': 0.5}], targets)['excluded'] == [
            {'id': 'x', 'reason': 'invalid_coordinates'}]
    assert rank_layouts([{'id': 'x', 'xyz_mm': _subset(targets, 0), 'field_relative': 'high'}], targets)['excluded'] == [
        {'id': 'x', 'reason': 'invalid_field_score'}]


def test_the_standard64_reference_is_never_ranked_whatever_its_order_or_score():
    targets = _targets()
    ranking = rank_layouts(_pools(targets)[1]['items'], targets)
    assert [row['id'] for row in ranking['rows']] == ['moved-b', 'moved-a']
    assert ranking['excluded'] == [{'id': 'reference-shuffled', 'reason': 'standard64_reference'}]
    assert coordinate_key(targets) == coordinate_key(targets[10:] + targets[:10])
    # Without explicit targets the reference is read from the checkout's mapping file.
    assert rank_layouts(_pools(targets)[1]['items'], root=str(ROOT)) == ranking


@needs_node
def test_distances_ranks_and_exclusions_match_the_interface_byte_for_byte(tmp_path: Path):
    targets = _targets()
    pools = _pools(targets)
    node = run_node_driver(DRIVER, {'pools': pools}, tmp_path)
    assert node['target'] == targets
    for pool, expected in zip(pools, node['results'], strict=True):
        ranking = rank_layouts(pool['items'], targets)
        assert jsjson.stringify(ranking['rows']) == jsjson.stringify(expected['rows'])
        assert jsjson.stringify(ranking['geometry_rows']) == jsjson.stringify(expected['geometry_rows'])
        assert ranking['excluded'] == expected['excluded']
        assert ranking['exclusion_counts'] == expected['exclusion_counts']
    assert len(node['results'][0]['rows']) == 5 and len(node['results'][1]['rows']) == 2
    assert [row['id'] for row in node['results'][2]['rows']] == ['7']
    assert node['results'][2]['exclusion_counts'] == {'invalid_record_id': 3}
