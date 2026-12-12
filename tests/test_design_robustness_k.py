"""Session robustness of layouts with 8 to 63 electrodes: protocol ``standard/2`` (plan 0005 slice 6, decision K5).

Synthetic dipole fields and a stand-in scalp-node table replace the frozen bank and the published table, so no data
bundle or native runtime is needed. A 64-electrode layout keeps ``standard/1``, operation for operation (the slice 0
code is copied below as ``original_evaluate``); a K-electrode layout is scored with the evaluation's K-row engine,
while the standard64 reference receives the draws of ``standard/1`` and keeps its impedance and re-placement scores.
"""
import math
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
from scipy.spatial.distance import cdist

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eeglayoutlab.core.metrics import noise_models
from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
from eeglayoutlab.workflows import data_prior  # the prior's weights on a root
from eeglayoutlab.core.models import data_prior as prior_model  # the calculation
from eeglayoutlab.forward import scalp_node_table
from eeglayoutlab.core.evaluation import lmmse
from eeglayoutlab.workflows import design_evaluation as de
from eeglayoutlab.workflows import design_robustness as robust
from test_design_evaluation_k import forward_input  # noqa: E402

SPATIAL = {'kind': 'spatial', 'rho': .5, 'length_mm': 20}
SPATIAL_KERNEL = noise_models.field_kernel(SPATIAL)


def cap(count, radius, turn=0.):
    """Fibonacci points on the upper hemisphere."""
    i = np.arange(count) + .5
    polar = np.arccos(1 - i / count)
    azimuth = np.pi * (1 + 5 ** .5) * i + turn
    return radius * np.c_[np.cos(azimuth) * np.sin(polar), np.sin(azimuth) * np.sin(polar), np.cos(polar)]


def dipoles(electrodes, sources, normals):
    offset = electrodes[:, None, :] - sources[None, :, :]
    return np.einsum('esc,sc->es', offset, normals) / np.linalg.norm(offset, axis=2) ** 3


def random_sources(rng, count):
    direction = rng.normal(size=(count, 3))
    direction[:, 2] = np.abs(direction[:, 2])
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    normals = direction + .3 * rng.normal(size=(count, 3))
    return direction * rng.uniform(55, 70, (count, 1)), normals / np.linalg.norm(normals, axis=1, keepdims=True)


class Table:
    """A stand-in scalp-node table: one unit-node field per scalp vertex, superposed barycentrically."""
    table_id = 't' * 64

    def __init__(self, vertex_field):
        self.field = vertex_field
        self.vertex_indices = np.arange(len(vertex_field))

    def superpose(self, rows, weights):
        return np.einsum('nk,nkf->nf', weights, self.field[rows])


def projector(vertices):
    """``scalp_node_table.project`` on the stand-in scalp: the three nearest vertices, weighted by inverse distance."""
    def project(_vertices, _faces, points):
        distances = cdist(points, vertices)
        rows = np.argsort(distances, axis=1)[:, :3]
        inverse = 1 / (np.take_along_axis(distances, rows, axis=1) + .5)
        weights = inverse / inverse.sum(axis=1, keepdims=True)
        return {'vertex_rows': rows, 'barycentric_weights': weights,
                'projected_mm': np.einsum('nk,nkc->nc', weights, vertices[rows])}
    return project


def surface_projector(vertices):
    """``scalp_node_table.SurfaceProjector`` on the stand-in scalp: ``projector``'s projection, one object per surface."""
    project = projector(vertices)
    return lambda surface_vertices, faces: SimpleNamespace(project=lambda points: project(surface_vertices, faces, points))


def stand_in_table(vertices, table):
    """The table, ``project`` and ``SurfaceProjector`` stand-ins of ``scalp_node_table`` (batch 3: the re-placement
    loop projects through one ``SurfaceProjector``; the slice-0 reference below calls ``project``)."""
    return patch.multiple(scalp_node_table, available=lambda *args, **kwargs: True, load=lambda *args, **kwargs: table,
                          project=projector(vertices), SurfaceProjector=surface_projector(vertices))


@pytest.fixture(scope='module')
def head():
    """Sources, a scalp of 2,400 vertices with an inadmissible band (so some layout trials are rejected), the table
    and the standard64 reference."""
    rng = np.random.default_rng(20261129)
    sources, normals = random_sources(rng, 400)
    vertices = cap(2400, 90.)
    eligible = vertices[:, 0] < 55
    reference_xyz = cap(64, 90., turn=.4)
    return {'sources': (sources, normals), 'vertices': vertices, 'eligible': eligible, 'weights': rng.uniform(.2, 2, 400),
            'table': Table(dipoles(vertices, sources, normals)), 'reference_xyz': reference_xyz,
            'hb': dipoles(reference_xyz, sources, normals)}


def context(head, xyz, kernel=None):
    """The ``design_robustness.evaluate`` context design_evaluation builds for a layout at ``xyz`` (K or 64 rows)."""
    h = dipoles(xyz, *head['sources'])
    hb, reference_xyz, weights = head['hb'], head['reference_xyz'], head['weights']
    forward = forward_input(h, xyz, hb, reference_xyz, weights)
    return {'root': ROOT, 'data': {'_eligible_surface': head['eligible']}, 'kernel': kernel,
            'scalp': (head['vertices'], None), 'forward': forward, 'engine': de.layout_engine(forward, kernel),
            'reference_engine': de.layout_engine(forward.with_electrodes(hb, reference_xyz), kernel)}


def layout(count, turn=1.3):
    return cap(count, 90., turn=turn)


def with_table(head):
    return stand_in_table(head['vertices'], head['table'])


# --- standard/1 as it was before plan 0005 slice 6 (design_robustness.py of the slice 0 tree) ---------------------

def original_dropout(candidate, reference, seed):
    single = [robust.subset_relative(candidate, np.delete(np.arange(64), i)) for i in range(64)]
    single_reference = [robust.subset_relative(reference, np.delete(np.arange(64), i)) for i in range(64)]
    rng = np.random.default_rng(np.random.SeedSequence([seed, 1]))
    levels = []
    for count in (2, 4, 8):
        kept = [np.sort(rng.permutation(64)[count:]) for _ in range(32)]
        levels.append({'removed': count, 'draws': 32,
                       'candidate': robust.stats(robust.subset_relative(candidate, k) for k in kept),
                       'reference': robust.stats(robust.subset_relative(reference, k) for k in kept)})
    return {'single': {'candidate': single, 'reference': robust.stats(single_reference)}, 'random': levels}


def original_impedance(candidate, reference, seed):
    rng = np.random.default_rng(np.random.SeedSequence([seed, 2]))
    levels, everything = [], np.arange(64)
    for log_sd in (0.5, 1.0):
        draws = [np.maximum(1., np.exp(2 * log_sd * rng.standard_normal(64))) for _ in range(32)]
        levels.append({'log_sd': log_sd, 'draws': 32,
                       'candidate': robust.stats(robust.subset_relative(candidate, everything, v) for v in draws),
                       'reference': robust.stats(robust.subset_relative(reference, everything, v) for v in draws)})
    return levels


def original_replacement(context, seed):
    root, data, kernel = context['root'], context['data'], context['kernel']
    if not scalp_node_table.available(root):
        return {'status': 'unavailable', 'reason': '重新佩戴试验需要预计算头皮节点表，本安装没有。'}
    table = scalp_node_table.load(root)
    vertices, faces = context['scalp']
    forward = context['forward']
    reference_xyz = forward.reference.xyz_mm
    n, weights, hb = forward.reference.dictionary_count, forward.sources.dictionary_weights, forward.reference.dictionary
    nominal = {'candidate': (forward.electrodes.dictionary, forward.electrodes.xyz_mm), 'reference': (hb, reference_xyz)}
    centre = robust.head_centre(reference_xyz)
    eligible = data['_eligible_surface']
    rng = np.random.default_rng(np.random.SeedSequence([seed, 3]))

    def correlation(points):
        return None if kernel is None else noise_models.spatial_correlation(points, *kernel)

    def fields(points, strict):
        projection = scalp_node_table.project(vertices, faces, points)
        rows, w = projection['vertex_rows'].copy(), projection['barycentric_weights']
        negligible = w < 1e-12
        rows[negligible] = np.repeat(rows[np.arange(len(rows)), w.argmax(axis=1)][:, None], 3, axis=1)[negligible]
        if strict and not eligible[projection['vertex_rows']].all():
            return None
        if not np.isin(rows, table.vertex_indices).all():
            return None
        field = table.superpose(rows, w)
        return field[:, :n], projection['projected_mm']

    levels = []
    for rms in (5, 10):
        outcome = {name: {'fixed': [], 'redigitized': [], 'moved': [], 'rejected': 0} for name in nominal}
        angles = []
        for _ in range(16):
            axis = rng.standard_normal(3)
            axis /= np.linalg.norm(axis)
            angle = robust.angle_for_rms(reference_xyz, centre, axis, rms)
            turn = robust.rotation(axis, angle)
            jitter = rng.normal(scale=2.0, size=(64, 3))
            angles.append(np.degrees(angle))
            for name, (field, points) in nominal.items():
                moved = (points - centre) @ turn.T + centre + jitter
                observed = fields(moved, strict=name == 'candidate')
                if observed is None:
                    outcome[name]['rejected'] += 1
                    continue
                changed, actual = observed
                noise = None if kernel is None else {'nominal': correlation(points), 'observed': correlation(actual),
                                                     'reference': correlation(reference_xyz)}
                outcome[name]['fixed'].append(lmmse.fixed_estimator_retention(field, changed, hb, weights, snr_db=20, noise=noise))
                engine = LayoutSearchMetrics(changed, hb, weights, noise_kernel=None if kernel is None
                                             else (actual, reference_xyz, *kernel))
                outcome[name]['redigitized'].append(engine.make_state(np.arange(64), snr_db=20).field_relative)
                outcome[name]['moved'].append(float(np.sqrt(np.mean(np.sum((actual - points) ** 2, axis=1)))))
        levels.append({'rms_mm': rms, 'trials': 16, 'rotation_deg': float(np.median(angles)),
                       **{name: {'completed': len(o['fixed']), 'rejected': o['rejected'],
                                 'fixed_estimator': robust.stats(o['fixed']), 'redigitized': robust.stats(o['redigitized']),
                                 'displacement_rms_mm': float(np.median(o['moved'])) if o['moved'] else None}
                          for name, o in outcome.items()}})
    return {'status': 'completed', 'centre_mm': centre.tolist(), 'jitter_mm': 2.0, 'table_id': table.table_id,
            'levels': levels}


def original_evaluate(context, seed):
    candidate, reference = context['engine'], context['reference_engine']
    block = {'protocol': 'standard/1', 'snr_db': 20, 'dropout': original_dropout(candidate, reference, seed)}
    block['impedance'] = original_impedance(candidate, reference, seed)
    block['replacement'] = original_replacement(context, seed)
    return block


# --- standard/1 at 64 electrodes ------------------------------------------------------------------------------------

@pytest.mark.parametrize('kernel', [None, SPATIAL_KERNEL])
def test_standard1_at_64_electrodes_is_unchanged_bit_for_bit(head, kernel):
    ctx = context(head, layout(64), kernel)
    with with_table(head):
        block = robust.evaluate(ctx, 42)
        assert block == original_evaluate(ctx, 42)
    assert block['protocol'] == 'standard/1' and len(block['dropout']['single']['candidate']) == 64
    assert [level['removed'] for level in block['dropout']['random']] == [2, 4, 8]
    assert all('reference_removed' not in level for level in block['dropout']['random'])
    # Some layout trials meet the inadmissible band, the reference is exempt: both outcomes are exercised.
    assert any(level['candidate']['rejected'] for level in block['replacement']['levels'])
    assert all(level['reference']['completed'] == 16 for level in block['replacement']['levels'])
    with patch.object(scalp_node_table, 'available', return_value=False):
        assert robust.evaluate(ctx, 7) == original_evaluate(ctx, 7)


# --- standard/2 -------------------------------------------------------------------------------------------------------

def test_dropout_levels_remove_an_eighth_and_a_quarter_and_the_same_fraction_of_the_reference():
    assert robust.dropout_levels(8) == ((1, 8), (2, 16))
    assert robust.dropout_levels(12) == ((2, 11), (3, 16))
    assert robust.dropout_levels(16) == ((2, 8), (4, 16))
    assert robust.dropout_levels(63) == ((8, 8), (16, 16))
    for count in range(8, 64):
        for removed, reference_removed in robust.dropout_levels(count):
            assert removed in (math.ceil(count / 8), math.ceil(count / 4))
            assert reference_removed == math.floor(64 * removed / count + .5)
            assert abs(reference_removed / 64 - removed / count) <= .5 / 64
    assert [robust.protocol_for(count) for count in (8, 16, 63, 64)] == ['standard/2'] * 3 + ['standard/1']


@pytest.mark.parametrize('count', [8, 12, 16, 63])
def test_standard2_dropout_draws_the_layout_subsets_then_the_reference_subsets(count):
    calls = []

    def recorder(engine, positions, variance=None):
        calls.append((engine, tuple(int(p) for p in positions)))
        return .5 + len(positions) / 1000

    candidate, reference = object(), object()
    with patch.object(robust, 'subset_relative', side_effect=recorder):
        block = robust.k_dropout(candidate, reference, 42, count)
    rng = np.random.default_rng(np.random.SeedSequence([42, 1]))
    expected_candidate = [tuple(np.delete(np.arange(count), i)) for i in range(count)]
    expected_reference = [tuple(np.delete(np.arange(64), i)) for i in range(64)]
    for removed, reference_removed in robust.dropout_levels(count):
        kept = [tuple(np.sort(rng.permutation(count)[removed:])) for _ in range(32)]
        reference_kept = [tuple(np.sort(rng.permutation(64)[reference_removed:])) for _ in range(32)]
        assert {len(k) for k in kept} == {count - removed} and {len(k) for k in reference_kept} == {64 - reference_removed}
        expected_candidate += kept
        expected_reference += reference_kept
    assert [p for engine, p in calls if engine is candidate] == expected_candidate
    assert [p for engine, p in calls if engine is reference] == expected_reference
    assert len(block['single']['candidate']) == count and block['single']['reference']['count'] == 64
    levels = block['random']
    assert [(level['removed'], level['reference_removed'], level['draws']) for level in levels] == \
        [(r, m, 32) for r, m in robust.dropout_levels(count)]
    assert [list(level) for level in levels] == [['removed', 'reference_removed', 'draws', 'candidate', 'reference']] * 2
    assert all(level['candidate']['count'] == level['reference']['count'] == 32 for level in levels)
    assert levels[0]['candidate']['median'] == .5 + (count - levels[0]['removed']) / 1000


def test_a_level_without_a_completed_trial_has_no_statistics_and_a_root_without_a_table_no_replacement():
    """The two members of a robustness block that can be absent (phase 4 plan, slice 8): the statistics of a level
    whose every trial was rejected are ``None`` beside the count of the rejected, and the re-placement trials of a
    root without a scalp-node table are ``unavailable`` with the reason."""
    assert robust.stats([]) is None and robust.stats([None, None]) is None
    assert robust.stats([.5, None]) == {'median': .5, 'p10': .5, 'minimum': .5, 'count': 1}
    with patch.object(scalp_node_table, 'available', return_value=False) as available:
        block = robust.replacement({'root': ROOT, 'data': None, 'kernel': None}, 1)
    assert block == {'status': 'unavailable', 'reason': '重新佩戴试验需要预计算头皮节点表，本安装没有。'}
    available.assert_called_once_with(ROOT)


@pytest.mark.parametrize('count', [8, 16, 40, 63])
@pytest.mark.parametrize('kernel', [None, SPATIAL_KERNEL])
def test_subset_relative_on_a_k_engine_is_make_state_on_the_full_and_reduced_sets(head, count, kernel):
    ctx = context(head, layout(count), kernel)
    engine = ctx['engine']
    assert engine.point_count == count + 64
    full = engine.make_state(np.arange(count), count=count).field_relative
    # One field core (LayoutSearchMetrics._field_explained): equal bit for bit.
    assert robust.subset_relative(engine, np.arange(count)) == full
    assert robust.subset_relative(engine, np.arange(count), np.ones(64)) == full
    kept = np.delete(np.arange(count), 3)
    assert robust.subset_relative(engine, kept) == engine.make_state(kept, count=count - 1).field_relative
    # The search's definitions: the K rows inside a larger candidate bank give the same retention.
    extra = dipoles(cap(80, 90., turn=2.9), *head['sources'])
    placed = ctx['forward'].electrodes
    bank = LayoutSearchMetrics(np.vstack([placed.potentials, extra]), head['hb'], head['weights'], noise_kernel=None if kernel is None
                               else (np.vstack([placed.xyz_mm, cap(80, 90., turn=2.9)]), head['reference_xyz'], *kernel))
    assert robust.subset_relative(engine, kept) == pytest.approx(robust.subset_relative(bank, kept), rel=1e-9, abs=0)
    # Unequal noise only lowers the retention.
    assert robust.subset_relative(engine, np.arange(count), 1 + np.arange(64) / 32) < full


@pytest.mark.parametrize('count', [8, 16, 40])
@pytest.mark.parametrize('kernel', [None, SPATIAL_KERNEL])
def test_standard2_keeps_the_reference_impedance_and_replacement_of_standard1(head, count, kernel):
    small, full = context(head, layout(count), kernel), context(head, layout(64), kernel)
    with with_table(head):
        block, block64 = robust.evaluate(small, 42), robust.evaluate(full, 42)
    assert block['protocol'] == 'standard/2' and block['snr_db'] == 20
    assert list(block) == list(block64) == ['protocol', 'snr_db', 'dropout', 'impedance', 'replacement']
    assert block['dropout']['single']['reference'] == block64['dropout']['single']['reference']
    assert [level['reference'] for level in block['impedance']] == [level['reference'] for level in block64['impedance']]
    assert [{key: level[key] for key in ('log_sd', 'draws')} for level in block['impedance']] == \
        [{'log_sd': .5, 'draws': 32}, {'log_sd': 1.0, 'draws': 32}]
    replacement, replacement64 = block['replacement'], block64['replacement']
    assert {key: value for key, value in replacement.items() if key != 'levels'} == \
        {key: value for key, value in replacement64.items() if key != 'levels'}
    for level, level64 in zip(replacement['levels'], replacement64['levels'], strict=True):
        assert {key: value for key, value in level.items() if key != 'candidate'} == \
            {key: value for key, value in level64.items() if key != 'candidate'}
    # The layout: single removals and impedance on the K-row engine, the first K factors of each draw.
    engine = small['engine']
    assert block['dropout']['single']['candidate'] == [robust.subset_relative(engine, np.delete(np.arange(count), i))
                                                       for i in range(count)]
    rng = np.random.default_rng(np.random.SeedSequence([42, 2]))
    for level in block['impedance']:
        draws = [np.maximum(1., np.exp(2 * level['log_sd'] * rng.standard_normal(64))) for _ in range(32)]
        assert level['candidate'] == robust.stats(robust.subset_relative(engine, np.arange(count), v[:count]) for v in draws)


@pytest.mark.parametrize('count', [8, 16])
@pytest.mark.parametrize('kernel', [None, SPATIAL_KERNEL])
def test_standard2_moves_the_layout_with_the_first_k_jitter_rows(head, count, kernel):
    # A layout well inside the admissible band, so that its trials complete.
    points = cap(400, 90.)
    ctx = context(head, points[points[:, 0] < 10][:count], kernel)
    with with_table(head):
        replacement = robust.replacement(ctx, 42)
    project, table = projector(head['vertices']), head['table']
    centre = robust.head_centre(head['reference_xyz'])
    rng = np.random.default_rng(np.random.SeedSequence([42, 3]))
    for level in replacement['levels']:
        fixed, redigitized, rejected = [], [], 0
        for _ in range(16):
            axis = rng.standard_normal(3)
            axis /= np.linalg.norm(axis)
            turn = robust.rotation(axis, robust.angle_for_rms(head['reference_xyz'], centre, axis, level['rms_mm']))
            jitter = rng.normal(scale=2.0, size=(64, 3))
            projection = project(None, None, (ctx['forward'].electrodes.xyz_mm - centre) @ turn.T + centre + jitter[:count])
            if not head['eligible'][projection['vertex_rows']].all():
                rejected += 1
                continue
            changed, actual = table.superpose(projection['vertex_rows'], projection['barycentric_weights']), projection['projected_mm']
            noise = None if kernel is None else {'nominal': noise_models.spatial_correlation(ctx['forward'].electrodes.xyz_mm, *kernel),
                                                 'observed': noise_models.spatial_correlation(actual, *kernel),
                                                 'reference': noise_models.spatial_correlation(head['reference_xyz'], *kernel)}
            fixed.append(lmmse.fixed_estimator_retention(ctx['forward'].electrodes.potentials, changed, head['hb'], head['weights'], noise=noise))
            engine = de.layout_engine(forward_input(changed, actual, head['hb'], head['reference_xyz'], head['weights']), kernel)
            redigitized.append(engine.make_state(np.arange(count), count=count).field_relative)
        assert (level['candidate']['completed'], level['candidate']['rejected']) == (16 - rejected, rejected)
        assert level['candidate']['fixed_estimator'] == robust.stats(fixed)
        assert level['candidate']['redigitized'] == robust.stats(redigitized)
    assert any(level['candidate']['completed'] for level in replacement['levels'])


def test_validate_request_takes_standard2_below_64_electrodes():
    def request(count, **extra):
        return {'action': 'evaluate', 'radius_mm': 6, 'seed': 42, 'design': {
            'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'fixture',
            'xyz_mm': cap(count, 90.).tolist(), 'region_indices': [i % 2 for i in range(count)]}, **extra}

    def refusal(raw):
        with pytest.raises(ValueError) as caught:
            de.validate_request(raw)
        return str(caught.value)

    for count in (8, 16, 63):
        raw = request(count, robustness='standard/2')
        assert de.validate_request(raw) is raw
        assert de.validate_request(request(count, robustness='standard/2', noise_model=SPATIAL))
        assert refusal(request(count, robustness='standard/1')) == \
            'robustness must be "standard/2" for layouts of fewer than 64 electrodes'
        for extra in ({'action': 'perturb'}, {'head_id': 'ixi002'}, {'conductivity_scenario': 'skull_x2'}):
            assert refusal(request(count, robustness='standard/2', **extra)).startswith('robustness applies to the evaluate')
    assert de.validate_request(request(64, robustness='standard/1'))
    assert refusal(request(64, robustness='standard/2')) == 'robustness must be "standard/1"'
    assert refusal(request(7, robustness='standard/2')) == 'robustness must be "standard/1"'


# --- The worker end to end ----------------------------------------------------------------------------------------

N, G = 4096, 256


@pytest.fixture(scope='module')
def bank():
    """The synthetic frozen bank of tests/test_design_evaluation_k.py (4,096 dictionary and 256 generation sources),
    with a scalp, its admissibility and a stand-in table for re-placement."""
    rng = np.random.default_rng(20261128)
    dictionary, dictionary_normals = random_sources(rng, N)
    generation, generation_normals = random_sources(rng, G)
    candidates, reference = cap(240, 90.), cap(64, 91., turn=.4)

    def field(xyz):
        return np.hstack([dipoles(xyz, dictionary, dictionary_normals), dipoles(xyz, generation, generation_normals)])
    vertices = cap(2400, 90.5)
    data = {'candidate_xyz_mm': candidates, 'candidate_leadfield_v_per_am': field(candidates),
            'reference_xyz_mm': reference, 'reference_leadfield_v_per_am': field(reference),
            'dictionary_source_count': np.array(N), 'source_area_weights': rng.uniform(.2, 2, N), 'source_xyz_mm': dictionary,
            'generation_xyz_mm': generation, 'generation_area_weights': rng.uniform(.2, 2, G),
            '_allowed_bank': np.ones(len(candidates), bool), '_admission': {'admission': 'synthetic'},
            '_eligible_surface': vertices[:, 0] < 60}
    return {'data': data, 'vertices': vertices, 'table': Table(field(vertices)),
            'prior_weights': (data['source_area_weights'] * rng.uniform(.5, 2, N),
                              data['generation_area_weights'] * rng.uniform(.5, 2, G))}


def run_worker(bank, raw):
    with patch.object(de, 'load_bank', return_value=(bank['data'], {'sha256': 'b' * 64}, {})), \
         patch.object(de, 'ernie_scalp', return_value=(bank['vertices'], None, {})), \
         patch.object(data_prior, 'apply', return_value=bank['prior_weights']), \
         stand_in_table(bank['vertices'], bank['table']):
        return de.evaluate(raw, root=ROOT)


def worker_request(points, **extra):
    count = len(points)
    return {'action': 'evaluate', 'radius_mm': 6, 'seed': 42, 'design': {
        'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'fixture',
        'xyz_mm': np.asarray(points).tolist(), 'region_indices': [i % 2 for i in range(count)]}, **extra}


@pytest.mark.parametrize('count', [8, 16])
@pytest.mark.parametrize('extra', [{}, {'noise_model': SPATIAL}, {'data_prior': {
    'region_gain': [1.037, 2.829, .09946, 1.344, .4122, 1.072, .09946], 'rho': .2, 'length_mm': 20}}])
def test_the_worker_scores_a_k_layout_under_standard2_with_its_k_row_engine(bank, count, extra):
    d = bank['data']
    rows = np.random.default_rng(count).choice(len(d['candidate_xyz_mm']), count, replace=False)
    result = run_worker(bank, worker_request(d['candidate_xyz_mm'][rows], robustness='standard/2', **extra))
    block = result['robustness']
    prior = extra.get('data_prior')
    weights = bank['prior_weights'][0] if prior else d['source_area_weights']
    kernel = prior_model.kernel(prior) if prior else noise_models.field_kernel(extra.get('noise_model'))
    hb = d['reference_leadfield_v_per_am'][:, :N]
    h = d['candidate_leadfield_v_per_am'][rows, :N]
    forward = forward_input(h, d['candidate_xyz_mm'][rows], hb, d['reference_xyz_mm'], weights)
    expected = {'root': ROOT, 'data': d, 'kernel': kernel, 'scalp': (bank['vertices'], None), 'forward': forward,
                'engine': de.layout_engine(forward, kernel),
                'reference_engine': de.layout_engine(forward.with_electrodes(hb, d['reference_xyz_mm']), kernel)}
    with stand_in_table(bank['vertices'], bank['table']):
        assert block == robust.evaluate(expected, 42)
    assert block['protocol'] == 'standard/2' and block['replacement']['status'] == 'completed'
    assert robust.subset_relative(expected['engine'], np.arange(count)) == pytest.approx(
        result['nominal']['field_relative'], rel=1e-12, abs=0)
    assert len(block['dropout']['single']['candidate']) == count


def test_the_worker_k_and_64_blocks_pass_the_service_validator(bank):
    pytest.importorskip('pydantic')
    import json
    from eeglayoutlab.jobs.design_result import normalize_design_request, valid_robustness, validate_design_result
    from eeglayoutlab.schemas import jsjson
    d = bank['data']
    for count, protocol in ((8, 'standard/2'), (12, 'standard/2'), (64, 'standard/1')):
        rows = np.random.default_rng(100 + count).choice(len(d['candidate_xyz_mm']), count, replace=False)
        canonical = normalize_design_request(worker_request(d['candidate_xyz_mm'][rows], robustness=protocol))
        result = jsjson.parse(json.dumps(run_worker(bank, canonical), ensure_ascii=False, allow_nan=False))
        validate_design_result(result, canonical)
        block = result['robustness']
        assert block['protocol'] == protocol and len(block['dropout']['single']['candidate']) == count
        other = 16 if count != 16 else 8
        assert valid_robustness(block, count) is True and valid_robustness(block, other) is False
        assert valid_robustness(block, 64) is (count == 64)


@pytest.mark.parametrize('kernel', [None, SPATIAL_KERNEL])
def test_replacement_projects_through_one_surface_projector_and_one_baseline(head, kernel):
    """Batch 3: the re-placement trials share one ``SurfaceProjector`` and one fixed-estimator baseline, and never call
    the per-call ``scalp_node_table.project``; the block is the one the stand-in table gives."""
    ctx = context(head, layout(16), kernel)
    with with_table(head):
        expected = robust.replacement(ctx, 42)
    built, projected, baselines = [], [], []
    make = surface_projector(head['vertices'])

    def counting_projector(vertices, faces):
        built.append((vertices, faces))
        inner = make(vertices, faces)
        return SimpleNamespace(project=lambda points: projected.append(len(points)) or inner.project(points))

    def refused(*args, **kwargs):
        raise AssertionError('the re-placement loop calls scalp_node_table.project')

    original = lmmse.fixed_estimator_baseline

    def counting_baseline(*args, **kwargs):
        baselines.append(kwargs.get('snr_db'))
        return original(*args, **kwargs)

    with with_table(head), patch.multiple(scalp_node_table, project=refused, SurfaceProjector=counting_projector), \
            patch.object(lmmse, 'fixed_estimator_baseline', counting_baseline):
        assert robust.replacement(ctx, 42) == expected
    assert len(built) == 1 and built[0][0] is head['vertices']
    assert baselines == [robust.SNR_DB]
    assert len(projected) > 2 * len(robust.REPLACEMENT_RMS_MM)
