"""Deterministic algebra, coordinate contract and finite-bank perturbation tests."""
import sys
from pathlib import Path
import unittest
import json
from unittest.mock import patch
import numpy as np
from numpy.testing import assert_allclose, assert_array_equal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.core.evaluation import lmmse
from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
from eeglayoutlab.forward import bank as forward_bank  # the verified bank and its sidecar
from eeglayoutlab.workflows import design_evaluation as de


def request():
    return {'action': 'perturb', 'radius_mm': 6, 'seed': 42, 'design': {
        'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'fixture',
        'xyz_mm': [[float(i % 8 * 6), float(i // 8 * 6), 0.] for i in range(64)], 'region_indices': [0] * 32 + [1] * 32}}


class DesignEvaluationTests(unittest.TestCase):
    def test_displacement_excludes_forbidden_rows_without_renumbering(self):
        xyz = np.asarray(request()['design']['xyz_mm']); labels = np.array([0]*32+[1]*32)
        bank = np.vstack([xyz, xyz+[0,0,1]])
        allowed = np.array([False]*64+[True]*64)
        ids, _ = de.displaced_indices(xyz, labels, bank, 3, np.random.default_rng(42), allowed)
        self.assertTrue(np.all(ids>=64)); self.assertEqual(len(set(ids)),64)

    def test_legacy_cavity_layout_rejected_before_native_solver(self):
        pointer = json.loads((ROOT/'results/v2/historical_strict_area_budget_study.json').read_text())
        report = json.loads((ROOT/pointer['report']).read_text())
        c = next(c for c in report['conditions'] if c['condition']['id']=='r2_whole_scalp_free_union60')
        s = next(f['final'] for f in c['finalists'] if f['objective']=='min_field_sensitivity20')
        r = request(); r['action']='evaluate'; r['design']['xyz_mm']=s['xyz_mm']; r['design']['region_indices']=s['region_indices']
        with patch.object(de,'native_field',side_effect=AssertionError('must not invoke solver')):
            with self.assertRaisesRegex(ValueError,'外部表面筛选'): de.evaluate(r)

    def test_valid_contract(self):
        self.assertEqual(de.validate_request(request()), request())

    def test_invalid_configuration(self):
        for key, value in [('action', 'search'), ('seed', True), ('seed', -1), ('radius_mm', 4), ('radius_mm', True)]:
            with self.subTest(key=key), self.assertRaises(ValueError): de.validate_request({**request(), key: value})

    def test_optional_fields_accept_only_their_canonical_form(self):
        evaluate = {**request(), 'action': 'evaluate'}
        self.assertEqual(de.validate_request({**evaluate, 'head_id': 'ixi002'})['head_id'], 'ixi002')
        for key, value in [('noise_model', None), ('head_id', 'ixi002\n'), ('conductivity_scenario', 'skull_x2\n')]:
            with self.subTest(key=key), self.assertRaises(ValueError): de.validate_request({**evaluate, key: value})

    def test_head_request_never_computes_an_ernie_field(self):
        class Reached(Exception): pass
        r = request(); r['action'] = 'evaluate'; r['head_id'] = 'ixi002'
        xyz = np.asarray(r['design']['xyz_mm'])
        data = {'candidate_xyz_mm': xyz + 500, 'candidate_leadfield_v_per_am': np.zeros((64, 4352)),
                'reference_xyz_mm': xyz + 250, 'reference_leadfield_v_per_am': np.zeros((64, 4352)),
                'dictionary_source_count': np.array(4096), 'source_area_weights': np.ones(4096), 'source_xyz_mm': np.zeros((4096, 3)),
                'generation_xyz_mm': np.zeros((256, 3)), 'generation_area_weights': np.ones(256)}
        def head_space(root, head_id, points, data, progress, spacing_mm):
            assert_array_equal(points, xyz + .5)
            assert spacing_mm == 4  # the request's minimum spacing (plan 0005 slice 9), 4 mm by default
            raise Reached
        forbidden = AssertionError('Ernie field computed for a head request')
        with patch.object(de, 'load_bank', return_value=(data, {'sha256': 'b' * 64}, {})), \
             patch.object(de, 'ernie_projection', return_value=(xyz + .5, .5, {})) as gate, \
             patch.object(de, 'table_field', side_effect=forbidden), patch.object(de, 'native_field', side_effect=forbidden), \
             patch('eeglayoutlab.forward.scalp_node_table.available', side_effect=forbidden), \
             patch.object(de, 'head_space', side_effect=head_space):
            with self.assertRaises(Reached): de.evaluate(r)
        gate.assert_called_once()

    def test_coordinate_frames_and_spacing(self):
        for key, val in [('coordinate_system', 'mni'), ('unit', 'm'), ('xyz_mm', [[0, 0, 0]] * 64), ('region_indices', [0] * 31 + [1] * 33)]:
            r = request(); r['design'][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError): de.validate_request(r)
        r = request(); r['design']['xyz_mm'][1] = [1, 0, 0]
        with self.assertRaises(ValueError): de.validate_request(r)

    def test_no_change_frozen_estimator_equals_oracle(self):
        rng = np.random.default_rng(31)
        h, b = rng.normal(size=(2, 64, 100)); w = rng.uniform(.1, 1, 100)
        engine = LayoutSearchMetrics(h, b, w)
        expected = engine.make_state(np.arange(64)).field_relative
        self.assertAlmostEqual(lmmse.fixed_estimator_retention(h, h, b, w), expected, places=11)
        self.assertAlmostEqual(lmmse.fixed_estimator_retention(b, b, b, w), 1, places=11)

    def test_known_displaced_estimator_bounds_frozen_estimator(self):
        rng = np.random.default_rng(3); h, moved, b = rng.normal(size=(3, 64, 90)); w = np.ones(90)
        oracle = LayoutSearchMetrics(moved, b, w).make_state(np.arange(64)).field_relative
        frozen = lmmse.fixed_estimator_retention(h, moved, b, w)
        self.assertLessEqual(frozen, oracle + 1e-11)
        self.assertLess(frozen, 0)  # Negative explanation is preserved, never clipped.

    def test_gauge_invariance(self):
        rng = np.random.default_rng(20); h, moved, b = rng.normal(size=(3, 64, 70)); w = np.ones(70)
        original = lmmse.fixed_estimator_retention(h, moved, b, w)
        result = lmmse.fixed_estimator_retention(h + 10, moved - 4, b + 12, w)
        self.assertAlmostEqual(result, original, places=11)

    def test_zero_offset_preserves_exact_layout(self):
        r = request(); xyz = np.array(r['design']['xyz_mm']); labels = np.array(r['design']['region_indices'])
        ids, t = de.displaced_indices(xyz, labels, xyz, 0, np.random.default_rng(1))
        assert_array_equal(ids, np.arange(64)); self.assertEqual(t['unchanged_fraction'], 1)
        self.assertEqual(t['actual_max_mm'], 0)

    def test_displacement_distinct_bounded_and_reproducible(self):
        r = request(); xyz = np.array(r['design']['xyz_mm']); labels = np.array(r['design']['region_indices'])
        bank = np.vstack([xyz, xyz + [0, 0, 5]])
        a, t = de.displaced_indices(xyz, labels, bank, 6, np.random.default_rng(3))
        b, s = de.displaced_indices(xyz, labels, bank, 6, np.random.default_rng(3))
        assert_array_equal(a, b); self.assertEqual(t, s); self.assertEqual(len(set(a)), 64)
        self.assertLessEqual(t['actual_max_mm'], 6 + 1e-7)
        assert_allclose(np.array(t['xyz_mm']), bank[a])



# --- Batch 3: the fixed-estimator baseline hoist (C3) and the candidate fields read where used (C4) ---------------

import os
import pytest

SCRATCH = ROOT / 'artifacts/qa-k-channel-2026-11-28'  # the QA scratch root (read only here)


@pytest.mark.parametrize('spatial', [False, True])
def test_the_hoisted_baseline_is_the_inline_one(spatial):
    from eeglayoutlab.core.metrics import noise_models
    rng = np.random.default_rng(31)
    reference, weights = rng.normal(size=(64, 90)), rng.uniform(.2, 2, 90)
    nominal = reference[:16] + .1 * rng.normal(size=(16, 90))
    observed = nominal + .05 * rng.normal(size=(16, 90))
    xyz = rng.uniform(-80, 80, size=(64, 3))
    noise = None
    if spatial:
        correlation = lambda points: noise_models.spatial_correlation(points, .5, 20)
        noise = {'nominal': correlation(xyz[:16]), 'observed': correlation(xyz[:16] + 1), 'reference': correlation(xyz)}
    baseline = lmmse.fixed_estimator_baseline(reference, weights, reference_noise=None if noise is None else noise['reference'])
    inline = lmmse.fixed_estimator_retention(nominal, observed, reference, weights, noise=noise)
    assert lmmse.fixed_estimator_retention(nominal, observed, reference, weights, noise=noise, baseline=baseline) == inline
    # The baseline is the reference's own retention before the division: the same value, bit for bit.
    assert baseline == lmmse.fixed_estimator_retention(reference, reference, reference, weights, noise=None if noise is None else
                                                    dict.fromkeys(('nominal', 'observed', 'reference'), noise['reference']),
                                                    baseline=1.)


def _sidecar_data(root, fields, sha='ab' * 32):
    """What ``load_bank(root, candidate_fields=False)`` leaves for ``candidate_rows``: the verified bank's path and
    digest and the root, without the member."""
    path = root / 'bank.npz'
    if not path.exists():
        np.savez(path, **{forward_bank.CANDIDATE_FIELDS: fields, 'other': np.zeros(3)})
    return {'_root': root, '_bank_path': path, '_bank_sha256': sha}


@pytest.fixture
def bank_fields():
    return np.random.default_rng(7).normal(size=(60, 73))


def test_candidate_rows_publish_the_sidecar_then_read_it(tmp_path, bank_fields):
    rows = np.array([5, 0, 59, 5, 17])
    data = _sidecar_data(tmp_path, bank_fields)
    first = forward_bank.candidate_rows(data, rows)
    assert np.array_equal(first, bank_fields[rows]) and first.flags.c_contiguous
    assert forward_bank.CANDIDATE_FIELDS in data  # inflated once from the npz, which also published the sidecar
    directory = forward_bank.bank_mmap_directory(data)
    assert directory == tmp_path / 'results/v2/bank_mmap' / ('ab' * 32)
    manifest = json.loads((directory / 'manifest.json').read_text())
    assert manifest['schema'] == 'bank-member-mmap/1' and manifest['shape'] == [60, 73] and manifest['dtype'] == '<f8'
    assert sorted(p.name for p in directory.iterdir()) == ['manifest.json', 'row_sha256.npy', 'rows.npy']
    assert [p.name for p in directory.parent.iterdir() if p.name != '.lock'] == [directory.name]
    (tmp_path / 'bank.npz').rename(tmp_path / 'moved.npz')  # a fresh job now reads only the sidecar
    fresh = _sidecar_data(tmp_path, None)
    for index in (rows, rows[:1], np.arange(60), np.array([[1, 2], [3, 4]])):
        got = forward_bank.candidate_rows(fresh, index)
        expected = bank_fields[index]
        assert got.dtype == expected.dtype and got.shape == expected.shape and got.flags.c_contiguous
        assert got.tobytes() == expected.tobytes() and type(got) is np.ndarray
    assert forward_bank.CANDIDATE_FIELDS not in fresh
    # The perturbation trials take the first n columns as one C-ordered block, as hc[chosen, :n] was.
    block = np.ascontiguousarray(forward_bank.candidate_rows(fresh, rows)[:, :40])
    assert block.tobytes() == np.ascontiguousarray(bank_fields[rows, :40]).tobytes()


def _corrupt_row(directory, row, columns):
    rows = np.load(directory / 'rows.npy', mmap_mode='r+')
    rows[row, columns // 2] = np.nextafter(rows[row, columns // 2], np.inf)  # one ULP
    rows.flush()
    del rows


def test_a_corrupt_sidecar_row_falls_back_to_the_bank_and_is_replaced(tmp_path, bank_fields):
    data = _sidecar_data(tmp_path, bank_fields)
    forward_bank.candidate_rows(data, [1])
    directory = forward_bank.bank_mmap_directory(data)
    _corrupt_row(directory, 9, 73)
    fresh = _sidecar_data(tmp_path, bank_fields)
    assert np.array_equal(forward_bank.candidate_rows(fresh, [3, 4]), bank_fields[[3, 4]])  # an intact row is still served
    assert forward_bank.CANDIDATE_FIELDS not in fresh
    got = forward_bank.candidate_rows(fresh, [9, 2])
    assert got.tobytes() == bank_fields[[9, 2]].tobytes() and forward_bank.CANDIDATE_FIELDS in fresh
    # Discarded and published again from the bank: the rows on disk are the bank's again, and no leftovers remain.
    rows = np.load(directory / 'rows.npy')
    assert rows.tobytes() == bank_fields.tobytes()
    assert [p.name for p in directory.parent.iterdir() if p.name != '.lock'] == [directory.name]


@pytest.mark.parametrize('damage', ['manifest', 'digests', 'schema', 'bank', 'shape', 'truncated'])
def test_a_sidecar_failing_a_check_is_not_read(tmp_path, bank_fields, damage):
    data = _sidecar_data(tmp_path, bank_fields)
    forward_bank.candidate_rows(data, [1])
    directory = forward_bank.bank_mmap_directory(data)
    manifest = json.loads((directory / 'manifest.json').read_text())
    if damage == 'manifest':
        (directory / 'manifest.json').write_text('{')
    elif damage == 'digests':
        digests = np.load(directory / 'row_sha256.npy')
        digests[0, 0] ^= 1
        np.save(directory / 'row_sha256.npy', digests)
    elif damage == 'truncated':
        with open(directory / 'rows.npy', 'r+b') as stream:
            stream.truncate(1000)
    else:
        manifest.update({'schema': {'schema': 'bank-member-mmap/2'}, 'bank': {'bank_sha256': 'cd' * 32},
                         'shape': {'shape': [61, 73]}}[damage])
        (directory / 'manifest.json').write_text(json.dumps(manifest))
    assert forward_bank._open_bank_mmap(directory, 'ab' * 32) is False
    fresh = _sidecar_data(tmp_path, bank_fields)
    assert forward_bank.candidate_rows(fresh, [0, 30]).tobytes() == bank_fields[[0, 30]].tobytes()
    assert forward_bank.CANDIDATE_FIELDS in fresh  # read from the bank, then published again
    assert isinstance(forward_bank._open_bank_mmap(directory, 'ab' * 32), tuple)


def test_an_unwritable_root_or_a_held_lock_leaves_the_bank_path(tmp_path, bank_fields):
    import fcntl
    data = _sidecar_data(tmp_path, bank_fields)
    base = tmp_path / 'results/v2/bank_mmap'
    base.mkdir(parents=True)
    with (base / '.lock').open('a+b') as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)  # another worker is publishing
        assert forward_bank.candidate_rows(data, [4]).tobytes() == bank_fields[[4]].tobytes()
        assert not forward_bank.bank_mmap_directory(data).exists()
    assert forward_bank.publish_bank_mmap(data) is True  # once the lock is free
    other = _sidecar_data(tmp_path, bank_fields, sha='cd' * 32)
    base.chmod(0o500)
    try:
        assert forward_bank.candidate_rows(other, [4, 5]).tobytes() == bank_fields[[4, 5]].tobytes()
        assert forward_bank.publish_bank_mmap(other) is False
    finally:
        base.chmod(0o700)
    assert not forward_bank.bank_mmap_directory(other).exists()


def test_publishing_keeps_other_banks_and_removes_old_leftovers(tmp_path, bank_fields):
    import time
    base = tmp_path / 'results/v2/bank_mmap'
    stale = [base / ('.' + 'ab' * 32 + '.0.tmp'), base / ('.' + 'ab' * 32 + '.1.discard')]
    # A temporary directory is only made under the publish lock, so a publisher that holds it removes every one, even a
    # recent one (its publisher was killed); a recently discarded sidecar may still be mapped and waits an hour.
    recent = base / ('.' + 'ab' * 32 + '.2.discard')
    stale.append(base / ('.' + 'ab' * 32 + '.3.tmp'))
    # Another bank's sidecar stays, however old (phase 4, slice 11): roots with other banks share the caches.
    other = base / ('cd' * 32)
    keep = [recent, base / 'notes', other]
    for directory in stale + keep:
        directory.mkdir(parents=True)
        (directory / 'file').write_text('x')
    old = time.time() - 2 * forward_bank.BANK_MMAP_STALE_SECONDS
    for directory in (*stale[0:2], other):
        os.utime(directory, (old, old))
    data = _sidecar_data(tmp_path, bank_fields)
    forward_bank.candidate_rows(data, [0])
    assert sorted(p.name for p in base.iterdir()) == sorted(['.lock', 'ab' * 32, recent.name, 'notes', other.name])


def test_a_publisher_removes_the_temporary_a_killed_publisher_left(tmp_path, bank_fields):
    # Batch 3 review: a publisher killed after writing rows.npy leaves its temporary directory (about 180 MB for the
    # real bank). The next publisher holds the lock, so no other publisher is alive: it removes the leftover at once.
    base = tmp_path / 'results/v2/bank_mmap'
    leftover = base / ('.' + 'ab' * 32 + '.' + 'e' * 32 + '.tmp')
    leftover.mkdir(parents=True)
    np.save(leftover / 'rows.npy', bank_fields)
    data = _sidecar_data(tmp_path, bank_fields)
    assert np.array_equal(forward_bank.candidate_rows(data, [3]), bank_fields[[3]])
    assert sorted(p.name for p in base.iterdir()) == ['.lock', 'ab' * 32]
    # A worker that finds the lock held publishes nothing and removes nothing.
    other = base / ('.' + 'ab' * 32 + '.' + 'f' * 32 + '.tmp')
    other.mkdir()
    fcntl = pytest.importorskip('fcntl')
    with (base / '.lock').open('a+b') as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        fresh = _sidecar_data(tmp_path, bank_fields, sha='cd' * 32)
        assert np.array_equal(forward_bank.candidate_rows(fresh, [4]), bank_fields[[4]])
        assert other.is_dir() and not (base / ('cd' * 32)).exists()


@pytest.mark.native_runtime
@pytest.mark.skipif(not (SCRATCH / 'results/v2/current_multiregion_bank.json').is_file(), reason='needs the QA scratch root')
def test_the_real_bank_without_its_candidate_fields_gives_the_same_rows(tmp_path):
    full, pointer, _ = forward_bank.load_bank(SCRATCH)
    lazy, lazy_pointer, _ = forward_bank.load_bank(SCRATCH, candidate_fields=False)
    assert forward_bank.CANDIDATE_FIELDS in full and forward_bank.CANDIDATE_FIELDS not in lazy and pointer == lazy_pointer
    assert set(full) == set(lazy) | {forward_bank.CANDIDATE_FIELDS}
    lazy['_root'] = tmp_path  # the sidecar goes to the scratch folder, never into the QA root
    rows = np.array([0, 17, 1033, 17, len(full['candidate_xyz_mm']) - 1])
    expected = full[forward_bank.CANDIDATE_FIELDS][rows]
    assert forward_bank.candidate_rows(lazy, rows).tobytes() == expected.tobytes()
    fresh = {**lazy}
    fresh.pop(forward_bank.CANDIDATE_FIELDS)
    fresh.pop('_bank_mmap', None)
    assert forward_bank.candidate_rows(fresh, rows).tobytes() == expected.tobytes() and forward_bank.CANDIDATE_FIELDS not in fresh


if __name__ == '__main__': unittest.main()
