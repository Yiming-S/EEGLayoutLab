"""The electrode editor on parents of 8 to 64 electrodes (plan 0005 slice 7).

A synthetic forward bank (dipole fields on a hemisphere, the frozen 4096/256 source protocol) stands in for the
verified bank, so no data bundle or native runtime is needed: ``forward_bank.load_bank`` is replaced and the root holds
only the candidate geometry the worker reads. A 64-electrode parent runs the operations of before: its preparation and
evaluations equal those of the slice 6 worker bit for bit, which is copied below verbatim (``ORIGINAL``, from
``parent_domain`` to ``evaluate``). A K-electrode parent has K stable slots in its order: it prepares with K original
indices and its regions, keeping every slot scores exactly as the parent, slots move within their region, are
disabled and enabled again, and the refusals name K. The localization noise of a K parent is replicated
independently: the first K of the 64 paired physical channels, re-referenced over the active slots.
"""
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.linalg import cho_factor, cho_solve
from scipy.spatial import cKDTree
from scipy.spatial.distance import pdist

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eeglayoutlab.core.metrics import inverse_pilot
from eeglayoutlab.core.metrics.inverse_pilot import error_summary, fixed_normal_scan
from eeglayoutlab.core.metrics.metrics import helmert_contrast, weighted_lower_cvar
from eeglayoutlab.core.metrics.prototype_localization import _layout_noise_generator
from eeglayoutlab.adapters.artifacts import sha256_file
from eeglayoutlab.adapters.paths import PROJECT_ROOT
from eeglayoutlab.forward import bank as forward_bank
from eeglayoutlab.workflows import electrode_editor as ee

SEED = 2026
GEOMETRY, ADMISSION = 'g' * 64, 'a' * 64

# The slice 6 worker (src/compact_eeg/workflows/electrode_editor.py before plan 0005 slice 7), verbatim.
ORIGINAL = r'''
def parent_domain(parent, data, pointer, root, current_geometry_sha):
    """Use recorded native vertex patches, not a hull inferred from contacts."""
    layout = parent['layout']
    provenance = parent.get('provenance', {})
    geometry_sha = provenance.get('geometry_sha256')
    if parent.get('dataset_id') == 'strict_area':
        path = (root / provenance['file']).resolve()
        if not path.is_relative_to((root / 'results/v2').resolve()) or design.sha256_file(path) != provenance.get('sha256'):
            raise ValueError('Parent report identity mismatch')
        identity = json.loads(path.read_text())['identity']
        geometry_sha = identity.get('geometry_sha256')
    if geometry_sha != current_geometry_sha or provenance.get('surface_admissibility_sha256') != data['_admission']['surface_admissibility_sha256']:
        raise ValueError('Parent region geometry or surface-admission identity differs')
    xyz = np.asarray(layout['xyzMm'], float)
    labels = np.asarray(layout['regionIndices'])
    if xyz.shape != (64, 3) or labels.shape != (64,) or labels.dtype.kind not in 'iu':
        raise ValueError('Parent must contain 64 recorded electrodes')
    if not np.array_equal(np.asarray(layout['referenceXyzMm']), data['reference_xyz_mm']):
        raise ValueError('Parent and current standard64 references differ')
    patches = layout.get('regionPatchVertexIndices')
    if not patches or len(patches) != parent['region_count']:
        raise ValueError('This historical layout has no saved region boundaries; choose a current layout')
    distance, original = cKDTree(data['candidate_xyz_mm']).query(xyz)
    if np.max(distance) > 1e-7 or len(np.unique(original)) != 64:
        raise ValueError('Parent coordinates are not in the current forward bank')
    with np.load(root / pointer['candidates'], allow_pickle=False) as g:
        vertices = g['candidate_vertex_indices']
    allowed = [np.flatnonzero(np.isin(vertices, ids) & data['_allowed_bank']) for ids in patches]
    for slot, bank_index in enumerate(original):
        if bank_index not in allowed[int(labels[slot])]:
            raise ValueError('Parent electrode is outside its recorded admissible region')
    return original, labels, allowed


def validate_slots(slots, original, labels, allowed, bank_xyz):
    if not isinstance(slots, list) or len(slots) != 64:
        raise ValueError('The draft must retain 64 stable electrode slots')
    for i, s in enumerate(slots):
        if not isinstance(s, dict) or set(s) != {'bank_index', 'enabled'} or type(s['bank_index']) is not int or type(s['enabled']) is not bool:
            raise ValueError('Invalid electrode slot')
        if s['bank_index'] not in allowed[int(labels[i])]:
            raise ValueError('Electrode is outside its inherited region')
    active = np.array([i for i, s in enumerate(slots) if s['enabled']], dtype=int)
    if not 2 <= len(active) <= 64:
        raise ValueError('At least two active electrodes are required')
    indices = np.array([slots[i]['bank_index'] for i in active], dtype=int)
    if len(np.unique(indices)) != len(indices) or pdist(bank_xyz[indices]).min() < 4 - 1e-7:
        raise ValueError('Active electrodes must be distinct and at least 4 mm apart')
    return active, indices


def field_metrics(h, reference, weights):
    """N-1 observations, 63-dimensional fixed target and fixed physical noise."""
    w = np.asarray(weights, float); w = w / w.max(); w = w / w.sum()
    target = helmert_contrast(64) @ (reference - reference.mean(axis=0))
    observation = helmert_contrast(len(h)) @ (h - h.mean(axis=0))
    scale = np.max(np.abs(target))
    normal = np.sqrt(np.sum((target / scale) ** 2 * w) / 63)
    t, x = target / scale / normal, observation / scale / normal
    cbb, cxx, cbx = (t * w) @ t.T, (x * w) @ x.T, (t * w) @ x.T
    def energy(cross, cov):
        return float(np.sum(cross * cho_solve(cho_factor(cov + .01 * np.eye(len(cov)), lower=True), cross.T).T) / np.trace(cbb))
    baseline = energy(cbb, cbb)
    absolute = energy(cbx, cxx)
    centered = reference - reference.mean(axis=0)
    amplitude = np.ptp(centered, axis=0)
    valid = amplitude > 2e-8 * np.max(np.abs(centered))
    sensitivity = weighted_lower_cvar(np.ptp(h, axis=0)[valid] / amplitude[valid], w[valid], .1) if valid.any() and w[~valid].sum() <= .001 else None
    return {'field_absolute': absolute, 'reference_field_absolute': baseline,
            'field_relative': absolute / baseline, 'sensitivity_tail': sensitivity}, float(scale * normal * 1e-8 * .1)


def localize(h, data, sigma, stable_slots, seed):
    n = len(h); count = len(data['generation_xyz_mm']); dictionary_count = int(data['dictionary_source_count'])
    if n < 3:
        return None, 'single_contrast_unknown_amplitude'
    contrast = helmert_contrast(n)
    hd = contrast @ (h[:, :dictionary_count] - h[:, :dictionary_count].mean(axis=0))
    hg = contrast @ (h[:, dictionary_count:] - h[:, dictionary_count:].mean(axis=0))
    norms = np.linalg.norm(hd, axis=0)
    if np.any(norms <= np.finfo(float).tiny):
        return None, 'zero_dictionary_column'
    generator, _ = _layout_noise_generator(seed, 'design-evaluation-paired-stream')
    z = generator.normal(size=(63, count, 16))
    if n != 64 or not np.array_equal(stable_slots, np.arange(64)):
        # Subselect physical channels, then re-reference. Never slice Z63.
        physical = (helmert_contrast(64).T @ z.reshape(63, -1))[stable_slots]
        z = (contrast @ physical).reshape(n - 1, count, 16)
    observations = (hg[:, :, None] * 1e-8 + sigma * z).reshape(n - 1, -1)
    indices = fixed_normal_scan(hd, observations, sigma**2 * np.eye(n - 1), batch_size=128).reshape(count, 16)
    errors = np.linalg.norm(data['source_xyz_mm'][indices] - data['generation_xyz_mm'][:, None, :], axis=2)
    return error_summary(errors, data['generation_area_weights']), None


def evaluate(envelope, root=design.ROOT, progress=lambda *args: None):
    start = time.perf_counter(); request, parent = envelope['request'], envelope['parent']
    if request['parent_id'] != parent['id']:
        raise ValueError('Parent identity mismatch')
    progress(.05, 'Loading verified forward bank')
    data, pointer, report = design.load_bank(root)
    original, labels, allowed = parent_domain(parent, data, pointer, root, report['candidate_sha256'])
    if request['action'] == 'prepare':
        return {'schema': SCHEMA, 'status': 'completed', 'request': request,
                'parent': parent, 'original_indices': original.tolist(),
                'regions': [{'bank_indices': a.tolist(), 'xyz_mm': data['candidate_xyz_mm'][a].tolist()} for a in allowed]}
    active, chosen = validate_slots(request['slots'], original, labels, allowed, data['candidate_xyz_mm'])
    dictionary_count = int(data['dictionary_source_count'])
    if dictionary_count != 4096 or len(data['generation_xyz_mm']) != 256:
        raise ValueError('Editor requires the frozen 4096/256 source protocol')
    if np.min(cKDTree(data['source_xyz_mm']).query(data['generation_xyz_mm'])[0]) <= 1e-6:
        raise ValueError('Generation sources must be off the inverse dictionary')
    hb = data['reference_leadfield_v_per_am']; hp = data['candidate_leadfield_v_per_am'][original]; hx = data['candidate_leadfield_v_per_am'][chosen]
    progress(.25, 'Re-evaluating the reference and parent under one protocol')
    parent_metrics, sigma = field_metrics(hp[:, :dictionary_count], hb[:, :dictionary_count], data['source_area_weights'])
    ref_loc, _ = localize(hb, data, sigma, np.arange(64), request['seed'])
    parent_loc, parent_reason = localize(hp, data, sigma, np.arange(64), request['seed'])
    progress(.65, 'Evaluating the edited layout')
    edited, _ = field_metrics(hx[:, :dictionary_count], hb[:, :dictionary_count], data['source_area_weights'])
    loc, reason = localize(hx, data, sigma, active, request['seed'])
    def append_location(metrics, location, missing_reason):
        baseline_utility = ref_loc['source_lower10_utility_dmax50mm'] if ref_loc else 0
        metrics.update(localization_relative=location['source_lower10_utility_dmax50mm'] / baseline_utility if location and baseline_utility > 1e-12 else None,
                       median_mm=location['median_error_mm'] if location else None,
                       p90_mm=location['p90_error_mm'] if location else None,
                       localization_unavailable=missing_reason or ('reference_utility_zero' if baseline_utility <= 1e-12 else None))
        values = [metrics[k] for k in ('field_relative', 'sensitivity_tail', 'localization_relative')]
        metrics['conditional_global'] = min(values) if all(v is not None for v in values) else None
    append_location(parent_metrics, parent_loc, parent_reason); append_location(edited, loc, reason)
    baseline = {'field_relative': 1., 'field_absolute': parent_metrics['reference_field_absolute'], 'sensitivity_tail': 1. if parent_metrics['sensitivity_tail'] is not None else None,
                'localization_relative': 1. if ref_loc and ref_loc['source_lower10_utility_dmax50mm'] > 1e-12 else None, 'median_mm': ref_loc['median_error_mm'] if ref_loc else None,
                'p90_mm': ref_loc['p90_error_mm'] if ref_loc else None}
    return {'schema': SCHEMA, 'status': 'completed', 'request': request,
            'electrode_count': len(active), 'active_regions': len(np.unique(labels[active])), 'declared_regions': len(allowed),
            'baseline': baseline, 'parent_metrics': parent_metrics, 'edited_metrics': edited,
            'active_slots': active.tolist(), 'region_indices': labels[active].tolist(),
            'evaluated_xyz_mm': data['candidate_xyz_mm'][chosen].tolist(),
            'parent_label': parent['label'], 'minimum_distance_mm': float(pdist(data['candidate_xyz_mm'][chosen]).min()),
            'provenance': {**data['_admission'], 'bank_sha256': pointer['sha256'], 'candidate_sha256': report['candidate_sha256'],
                'head_count': 1, 'dictionary_sources': dictionary_count, 'generation_sources': 256, 'noise_repetitions': 16,
                'reference_snr_db': 20, 'physical_noise_std_v': sigma, 'seed': request['seed'],
                'source_moment_am': 1e-8, 'source_prior': 'normalized_frozen_cortical_area_weights',
                'noise_stream_sha256': _layout_noise_generator(request['seed'], 'design-evaluation-paired-stream')[1],
                'noise_rule': 'paired_physical_parent_slots_then_new_Helmert_contrast', 'parent_recomputed': True,
                'region_rule': 'inherited_vertex_patches; exact_existing_candidate_coordinates',
                'region_area_changed': False, 'forward_mode': 'exact_bank_rows', 'optimized': False},
            'elapsed_seconds': time.perf_counter() - start}
'''
# The slice 6 worker read three names through the evaluation module, which it called ``design``: the root, the
# digest of a file and the bank. Its text is kept; ``design`` there is these three names, each from the module
# that defines it now, and the bank through its module, where the worker of now reads it and ``loaded`` replaces it.
# Its ``SCHEMA`` is the worker's of now: the result's version, which 1.0 moved on (``electrode-editor/2``; phase 4,
# slice 14) where the slice 6 worker wrote ``/1``, and nothing else of the result.
then_design = SimpleNamespace(ROOT=PROJECT_ROOT, sha256_file=sha256_file,
                              load_bank=lambda root: forward_bank.load_bank(root))
original = {'design': then_design, 'np': np, 'cho_factor': cho_factor, 'cho_solve': cho_solve, 'cKDTree': cKDTree,
            'pdist': pdist, 'helmert_contrast': helmert_contrast, 'weighted_lower_cvar': weighted_lower_cvar,
            'fixed_normal_scan': fixed_normal_scan, 'error_summary': error_summary,
            '_layout_noise_generator': _layout_noise_generator, 'json': json, 'time': time,
            'SCHEMA': ee.SCHEMA}
exec(compile(ORIGINAL, 'electrode_editor (slice 6)', 'exec'), original)


# --- A synthetic bank --------------------------------------------------------------------------------------------

DICTIONARY, GENERATION = 4096, 256


def cap(count, radius, turn=0.):
    """Fibonacci points on the upper hemisphere."""
    i = np.arange(count) + .5
    polar = np.arccos(1 - i / count)
    azimuth = np.pi * (1 + 5 ** .5) * i + turn
    return radius * np.c_[np.cos(azimuth) * np.sin(polar), np.sin(azimuth) * np.sin(polar), np.cos(polar)]


def dipoles(electrodes, sources, normals):
    offset = electrodes[:, None, :] - sources[None, :, :]
    return np.einsum('esc,sc->es', offset, normals) / np.linalg.norm(offset, axis=2) ** 3


class Bank:
    """480 candidates about 10 mm apart on a hemisphere of 90 mm, one more 3 mm from candidate ``NEAR`` (for the
    spacing refusal), every 41st candidate outside the exposure screen, and 4,096 + 256 cortical dipoles."""
    NEAR = 200

    def __init__(self, root):
        rng = np.random.default_rng(20261129)
        xyz = cap(480, 90.)
        tangent = np.cross(xyz[self.NEAR], [0., 0., 1.])
        xyz = np.vstack([xyz, xyz[self.NEAR] + 3 * tangent / np.linalg.norm(tangent)])
        direction = rng.normal(size=(DICTIONARY + GENERATION, 3))
        direction[:, 2] = np.abs(direction[:, 2])
        direction /= np.linalg.norm(direction, axis=1, keepdims=True)
        sources = direction * rng.uniform(55, 70, (len(direction), 1))
        normals = direction + .3 * rng.normal(size=direction.shape)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        reference = cap(64, 90., turn=.37)
        self.xyz, self.reference, self.root = xyz, reference, root
        self.vertices = np.arange(len(xyz)) * 3 + 1
        self.allowed = np.ones(len(xyz), bool)
        self.allowed[::41] = False
        np.savez(root / 'candidates.npz', candidate_vertex_indices=self.vertices)
        self.data = {
            'candidate_xyz_mm': xyz, 'reference_xyz_mm': reference,
            'candidate_leadfield_v_per_am': dipoles(xyz, sources, normals),
            'reference_leadfield_v_per_am': dipoles(reference, sources, normals),
            'source_xyz_mm': sources[:DICTIONARY], 'generation_xyz_mm': sources[DICTIONARY:],
            'dictionary_source_count': DICTIONARY, 'source_area_weights': rng.uniform(.2, 1, DICTIONARY),
            'generation_area_weights': rng.uniform(.2, 1, GENERATION), '_allowed_bank': self.allowed,
            '_admission': {'surface_admissibility_sha256': ADMISSION, 'surface_admissibility_version': 'test/1'},
        }
        self.pointer = {'candidates': 'candidates.npz', 'sha256': 'b' * 64}
        self.report = {'candidate_sha256': GEOMETRY}

    def region(self, regions):
        """The region of every candidate: ``regions`` equal sectors of azimuth."""
        angle = np.arctan2(self.xyz[:, 1], self.xyz[:, 0]) + np.pi
        return np.minimum((angle / (2 * np.pi / regions)).astype(int), regions - 1)

    def parent(self, sizes, name=None):
        """A radius parent with ``sizes[r]`` electrodes in region r, in region order, evenly through the region's
        admissible candidates (never ``NEAR``'s neighbour)."""
        region = self.region(len(sizes))
        indices, labels = [], []
        for r, size in enumerate(sizes):
            admissible = np.flatnonzero((region == r) & self.allowed)
            admissible = admissible[admissible < 480]
            picked = admissible[np.round(np.linspace(0, len(admissible) - 1, size)).astype(int)]
            assert len(set(picked.tolist())) == size
            indices += picked.tolist()
            labels += [r] * size
        patches = [self.vertices[region == r].tolist() for r in range(len(sizes))]
        count = sum(sizes)
        return {'id': (name or f'{count:02d}').ljust(64, 'p'), 'status': 'completed', 'dataset_id': 'cache',
                'label': f'{len(sizes)}区 · 测试 · {count}导', 'region_count': len(sizes),
                'request': {'region_count': len(sizes), 'radius_mm': 35, 'mode': 'whole_surface',
                            **({'electrode_count': count} if count != 64 else {})},
                'layout': {'id': 'fixture', 'xyzMm': self.xyz[indices].tolist(), 'regionIndices': labels,
                           'referenceXyzMm': self.reference.tolist(), 'regionPatchVertexIndices': patches},
                'provenance': {'geometry_sha256': GEOMETRY, 'surface_admissibility_sha256': ADMISSION},
                '_indices': indices}


@pytest.fixture(scope='module')
def bank(tmp_path_factory):
    return Bank(tmp_path_factory.mktemp('editor-bank'))


@pytest.fixture
def loaded(bank, monkeypatch):
    monkeypatch.setattr(forward_bank, 'load_bank', lambda root, **_: (bank.data, bank.pointer, bank.report))
    return bank


def parent_of(bank, sizes):
    parent = bank.parent(sizes)
    return parent, parent.pop('_indices')


def prepare(parent):
    return {'action': 'prepare', 'parent_id': parent['id']}


def evaluate(parent, slots):
    return {'action': 'evaluate', 'parent_id': parent['id'], 'parent_digest': 'd' * 64, 'seed': SEED, 'slots': slots}


def run(worker, bank, request, parent):
    return worker({'request': request, 'parent': parent}, root=bank.root)


def text(result):
    """The result as the worker prints it, without the elapsed time."""
    return json.dumps({k: v for k, v in result.items() if k != 'elapsed_seconds'}, ensure_ascii=False,
                      allow_nan=False)


def removed(count):
    """The baseline's rule (tests/regression/k64_baseline.py ``removed_slots``): ``count // 8`` slots, the middle
    one of each equal run of the parent's order."""
    runs = count // 8
    return [(2 * j + 1) * count // (2 * runs) for j in range(runs)]


def moved(slots, labels, prepared):
    """One move per region: the region's first enabled slot to the nearest admissible point of its region that no
    slot holds and that is at least 4 mm from every other enabled electrode (the baseline's ``moved_slots``)."""
    position = {i: p for region in prepared['regions'] for i, p in zip(region['bank_indices'], region['xyz_mm'])}
    slots = [dict(s) for s in slots]
    for r, region in enumerate(prepared['regions']):
        for slot, label in enumerate(labels):
            if label != r or not slots[slot]['enabled']:
                continue
            held = {s['bank_index'] for s in slots}
            others = np.array([position[s['bank_index']] for i, s in enumerate(slots) if s['enabled'] and i != slot])
            here = np.array(position[slots[slot]['bank_index']])
            choices = sorted((float(np.linalg.norm(np.array(p) - here)), i)
                             for i, p in zip(region['bank_indices'], region['xyz_mm'])
                             if i not in held and np.min(np.linalg.norm(others - p, axis=1)) >= 4.)
            if choices:
                slots[slot] = {'bank_index': choices[0][1], 'enabled': True}
                break
    return slots


def edits(indices, labels, prepared):
    """The four edits of the baseline: every slot kept, ``removed`` disabled, ``moved`` moved, and both."""
    keep = [{'bank_index': i, 'enabled': True} for i in indices]
    off = [{'bank_index': i, 'enabled': slot not in removed(len(indices))} for slot, i in enumerate(indices)]
    return {'identity': keep, 'remove': off, 'move': moved(keep, labels, prepared),
            'remove-move': moved(off, labels, prepared)}


# --- 64 electrodes: the operations of before ---------------------------------------------------------------------

@pytest.mark.parametrize('sizes', [(32, 32), (22, 21, 21)], ids=['2-regions', '3-regions'])
def test_a_64_electrode_parent_prepares_and_evaluates_as_the_slice_6_worker(loaded, sizes):
    parent, indices = parent_of(loaded, sizes)
    labels = parent['layout']['regionIndices']
    ours = run(ee.evaluate, loaded, prepare(parent), parent)
    assert text(ours) == text(run(original['evaluate'], loaded, prepare(parent), parent))
    assert ours['original_indices'] == indices and ours['schema'] == ee.SCHEMA == 'electrode-editor/2'
    for name, slots in edits(indices, labels, ours).items():
        request = evaluate(parent, slots)
        mine, theirs = run(ee.evaluate, loaded, request, parent), run(original['evaluate'], loaded, request, parent)
        assert text(mine) == text(theirs), name
        assert mine['electrode_count'] == sum(s['enabled'] for s in slots)
    assert edits(indices, labels, ours)['move'] != edits(indices, labels, ours)['identity']


def test_a_64_electrode_parent_keeps_every_message(loaded):
    parent, indices = parent_of(loaded, (32, 32))
    prepared = run(ee.evaluate, loaded, prepare(parent), parent)
    keep = [{'bank_index': i, 'enabled': True} for i in indices]
    cases = {
        'The draft must retain 64 stable electrode slots': [keep[:63], keep + keep[:1], keep[:16]],
        'At least two active electrodes are required': [[{**s, 'enabled': i == 3} for i, s in enumerate(keep)]],
        'Electrode is outside its inherited region': [[{**keep[0], 'bank_index': keep[40]['bank_index']}] + keep[1:]],
        'Active electrodes must be distinct and at least 4 mm apart': [[keep[1]] + keep[1:]],
        'Invalid electrode slot': [[{**keep[0], 'enabled': 1}] + keep[1:]],
    }
    for message, drafts in cases.items():
        for slots in drafts:
            for worker in (ee.evaluate, original['evaluate']):
                with pytest.raises(ValueError, match=f'^{message}$'):
                    run(worker, loaded, evaluate(parent, slots), parent)
    labels = dict(parent, layout={**parent['layout'], 'regionIndices': parent['layout']['regionIndices'][:63]})
    floats = dict(parent, layout={**parent['layout'], 'regionIndices': [float(i) for i in labels['layout']['regionIndices']] + [1.]})
    flat = dict(parent, layout={**parent['layout'], 'xyzMm': [p[:2] for p in parent['layout']['xyzMm']]})
    for broken in (labels, floats, flat):
        for worker in (ee.evaluate, original['evaluate']):
            with pytest.raises(ValueError, match='^Parent must contain 64 recorded electrodes$'):
                run(worker, loaded, prepare(broken), broken)
    twice = dict(parent, layout={**parent['layout'], 'xyzMm': parent['layout']['xyzMm'][:63] + parent['layout']['xyzMm'][:1]})
    for worker in (ee.evaluate, original['evaluate']):
        with pytest.raises(ValueError, match='^Parent coordinates are not in the current forward bank$'):
            run(worker, loaded, prepare(twice), twice)
    assert len(prepared['original_indices']) == 64


# --- K electrodes ------------------------------------------------------------------------------------------------

K_PARENTS = {8: (4, 4), 12: (4, 4, 4), 16: (8, 8), 63: (32, 31)}


@pytest.mark.parametrize('count', K_PARENTS)
def test_a_k_parent_prepares_with_its_k_slots_and_regions(loaded, count):
    parent, indices = parent_of(loaded, K_PARENTS[count])
    prepared = run(ee.evaluate, loaded, prepare(parent), parent)
    assert list(prepared) == ['schema', 'status', 'request', 'parent', 'original_indices', 'regions']
    assert prepared['original_indices'] == indices and len(indices) == count
    region = loaded.region(len(K_PARENTS[count]))
    for r, admissible in enumerate(prepared['regions']):
        expected = np.flatnonzero((region == r) & loaded.allowed)
        assert admissible['bank_indices'] == expected.tolist()
        assert admissible['xyz_mm'] == loaded.xyz[expected].tolist()
    assert prepared['parent'] is parent
    # The slice 6 worker refused every K parent.
    with pytest.raises(ValueError, match='^Parent must contain 64 recorded electrodes$'):
        run(original['evaluate'], loaded, prepare(parent), parent)


@pytest.mark.parametrize('count', K_PARENTS)
def test_keeping_every_slot_of_a_k_parent_scores_as_the_parent(loaded, count):
    parent, indices = parent_of(loaded, K_PARENTS[count])
    labels = parent['layout']['regionIndices']
    result = run(ee.evaluate, loaded, evaluate(parent, [{'bank_index': i, 'enabled': True} for i in indices]), parent)
    assert result['edited_metrics'] == result['parent_metrics']
    assert result['parent_metrics']['localization_relative'] is not None
    assert (result['electrode_count'], result['active_regions'], result['declared_regions']) == (
        count, len(K_PARENTS[count]), len(K_PARENTS[count]))
    assert (result['active_slots'], result['region_indices']) == (list(range(count)), labels)
    assert result['evaluated_xyz_mm'] == parent['layout']['xyzMm']
    assert result['baseline']['field_relative'] == 1.
    # The format and provenance of a 64-electrode result.
    sixty_four, sixty_four_indices = parent_of(loaded, (32, 32))
    full = run(ee.evaluate, loaded, evaluate(sixty_four, [{'bank_index': i, 'enabled': True}
                                                          for i in sixty_four_indices]), sixty_four)
    assert list(result) == list(full) and list(result['provenance']) == list(full['provenance'])
    assert {k: v for k, v in result['provenance'].items() if k != 'physical_noise_std_v'} == {
        k: v for k, v in full['provenance'].items() if k != 'physical_noise_std_v'}
    assert result['provenance']['physical_noise_std_v'] == full['provenance']['physical_noise_std_v']
    assert result['baseline'] == full['baseline']


@pytest.mark.parametrize('count', [8, 16])
def test_slots_of_a_k_parent_move_within_their_region_are_removed_and_added_back(loaded, count):
    parent, indices = parent_of(loaded, K_PARENTS[count])
    labels = parent['layout']['regionIndices']
    prepared = run(ee.evaluate, loaded, prepare(parent), parent)
    drafts = edits(indices, labels, prepared)
    results = {name: run(ee.evaluate, loaded, evaluate(parent, slots), parent) for name, slots in drafts.items()}
    identity = results['identity']
    for name, result in results.items():
        slots = drafts[name]
        active = [i for i, s in enumerate(slots) if s['enabled']]
        assert (result['electrode_count'], result['active_slots']) == (len(active), active), name
        assert result['region_indices'] == [labels[i] for i in active]
        assert result['evaluated_xyz_mm'] == [loaded.xyz[slots[i]['bank_index']].tolist() for i in active]
        assert result['minimum_distance_mm'] >= 4 - 1e-7
        assert (result['parent_metrics'], result['baseline']) == (identity['parent_metrics'], identity['baseline'])
    assert results['remove']['electrode_count'] == count - count // 8
    moves = [slot for slot, (a, b) in enumerate(zip(drafts['identity'], drafts['move'])) if a != b]
    assert len(moves) == len(K_PARENTS[count]) and {labels[slot] for slot in moves} == set(range(len(moves)))
    assert results['move']['edited_metrics'] != identity['edited_metrics']
    # Added back: enabling the removed slots again is the parent; enabling one at another point of its region moves it.
    back = [{**s, 'enabled': True} for s in drafts['remove']]
    assert back == drafts['identity']
    assert text(run(ee.evaluate, loaded, evaluate(parent, back), parent)) == text(identity)
    slot = removed(count)[0]
    elsewhere = [dict(s) for s in drafts['remove']]
    target = next(i for i in prepared['regions'][labels[slot]]['bank_indices']
                  if i not in indices and np.min(np.linalg.norm(loaded.xyz[indices] - loaded.xyz[i], axis=1)) >= 4)
    elsewhere[slot] = {'bank_index': target, 'enabled': True}
    result = run(ee.evaluate, loaded, evaluate(parent, elsewhere), parent)
    assert slot in result['active_slots'] and loaded.xyz[target].tolist() in result['evaluated_xyz_mm']
    # A region may be cleared, and two active electrodes are enough (localization is then unavailable).
    cleared = [{**s, 'enabled': labels[i] != 1} for i, s in enumerate(drafts['identity'])]
    result = run(ee.evaluate, loaded, evaluate(parent, cleared), parent)
    assert (result['active_regions'], result['declared_regions']) == (1, 2)
    pair = [{**s, 'enabled': i in (0, count - 1)} for i, s in enumerate(drafts['identity'])]
    result = run(ee.evaluate, loaded, evaluate(parent, pair), parent)
    assert result['electrode_count'] == 2
    assert result['edited_metrics']['localization_unavailable'] == 'single_contrast_unknown_amplitude'
    assert result['edited_metrics']['conditional_global'] is None


def test_a_k_parent_refuses_drafts_and_parents_with_its_messages(loaded):
    parent, indices = parent_of(loaded, (8, 8))
    labels = parent['layout']['regionIndices']
    keep = [{'bank_index': i, 'enabled': True} for i in indices]
    other = next(i for i in np.flatnonzero(loaded.region(2) == 1) if i not in indices)
    hidden = next(i for i in np.flatnonzero((loaded.region(2) == labels[0]) & ~loaded.allowed))
    cases = {
        'The draft must retain 16 stable electrode slots': [keep[:15], keep + [keep[0]], keep * 4, keep[:8]],
        'At least two active electrodes are required': [[{**s, 'enabled': i == 3} for i, s in enumerate(keep)],
                                                         [{**s, 'enabled': False} for s in keep]],
        'Electrode is outside its inherited region': [[{'bank_index': int(other), 'enabled': True}] + keep[1:],
                                                      [{'bank_index': int(hidden), 'enabled': False}] + keep[1:],
                                                      [{'bank_index': 480 * 3, 'enabled': True}] + keep[1:]],
        'Active electrodes must be distinct and at least 4 mm apart': [[keep[1]] + keep[1:]],
        'Invalid electrode slot': [[{**keep[0], 'enabled': 1}] + keep[1:], [{**keep[0], 'region': 0}] + keep[1:]],
    }
    for message, drafts in cases.items():
        for slots in drafts:
            with pytest.raises(ValueError, match=f'^{message}$'):
                run(ee.evaluate, loaded, evaluate(parent, slots), parent)
    # Spacing: a slot moved to the point 3 mm from candidate NEAR while NEAR is held by another active slot.
    region = loaded.region(2)
    spaced, spaced_indices = parent_of(loaded, (8, 8))
    r = int(region[Bank.NEAR])
    first = spaced['layout']['regionIndices'].index(r)
    slots = [{'bank_index': i, 'enabled': True} for i in spaced_indices]
    slots[first] = {'bank_index': Bank.NEAR, 'enabled': True}
    slots[first + 1] = {'bank_index': 480, 'enabled': True}
    assert int(region[480]) == r and Bank.NEAR not in spaced_indices[:first] + spaced_indices[first + 2:]
    assert 2.9 < np.linalg.norm(loaded.xyz[480] - loaded.xyz[Bank.NEAR]) < 3.1
    with pytest.raises(ValueError, match='^Active electrodes must be distinct and at least 4 mm apart$'):
        run(ee.evaluate, loaded, evaluate(spaced, slots), spaced)
    slots[first + 1]['enabled'] = False
    run(ee.evaluate, loaded, evaluate(spaced, slots), spaced)  # a disabled slot keeps no spacing
    # Parents of another count, without one region label per point, with a repeated point, outside a region.
    seven, _ = parent_of(loaded, (4, 3))
    sixty_five, _ = parent_of(loaded, (33, 32))
    for broken in (seven, sixty_five):
        with pytest.raises(ValueError, match='^Parent must contain 8 to 64 recorded electrodes$'):
            run(ee.evaluate, loaded, prepare(broken), broken)
    for layout in ({'regionIndices': labels[:15]}, {'regionIndices': [float(i) for i in labels]},
                   {'xyzMm': [p[:2] for p in parent['layout']['xyzMm']]}):
        broken = dict(parent, layout={**parent['layout'], **layout})
        with pytest.raises(ValueError, match='^Parent must contain 16 recorded electrodes, each with a region label$'):
            run(ee.evaluate, loaded, prepare(broken), broken)
    twice = dict(parent, layout={**parent['layout'], 'xyzMm': parent['layout']['xyzMm'][:15] + parent['layout']['xyzMm'][:1]})
    with pytest.raises(ValueError, match='^Parent coordinates are not in the current forward bank$'):
        run(ee.evaluate, loaded, prepare(twice), twice)
    swapped = dict(parent, layout={**parent['layout'], 'regionIndices': [1 - i for i in labels]})
    with pytest.raises(ValueError, match='^Parent electrode is outside its recorded admissible region$'):
        run(ee.evaluate, loaded, prepare(swapped), swapped)


# --- The localization noise of a K parent ------------------------------------------------------------------------

def helmert(n):
    """An orthonormal (n - 1) x n contrast basis: row k is (1, ..., 1, -k, 0, ..., 0) / sqrt(k (k + 1))."""
    k = np.arange(1, n)[:, None].astype(float)
    j = np.arange(n)[None, :]
    return np.where(j < k, 1., np.where(j == k, -k, 0.)) / np.sqrt(k * (k + 1))


@pytest.mark.parametrize('count', [8, 16, 63])
def test_a_k_parent_is_localized_with_the_first_k_paired_physical_channels(loaded, count, monkeypatch):
    """The scans the worker runs (standard64, the parent, the edited layout) see, in physical channels, the generation
    field of their rows plus sigma times the paired physical noise of the 64 standard64 slots: the parent its first K
    channels, the edited layout the active ones among them, each re-referenced to its own average."""
    parent, indices = parent_of(loaded, K_PARENTS[count])
    slots = [{'bank_index': i, 'enabled': slot not in removed(count)} for slot, i in enumerate(indices)]
    active = np.array([slot for slot, s in enumerate(slots) if s['enabled']])
    scans = []

    def scan(leadfield, observations, covariance, **options):
        scans.append(observations.copy())
        return fixed_normal_scan(leadfield, observations, covariance, **options)
    monkeypatch.setattr(ee, 'fixed_normal_scan', scan)
    result = run(ee.evaluate, loaded, evaluate(parent, slots), parent)
    sigma = result['provenance']['physical_noise_std_v']
    generator, digest = _layout_noise_generator(SEED, 'design-evaluation-paired-stream')
    assert digest == result['provenance']['noise_stream_sha256']
    physical = helmert(64).T @ generator.normal(size=(63, GENERATION, 16)).reshape(63, -1)
    rows = loaded.data['candidate_leadfield_v_per_am'][:, DICTIONARY:]
    assert len(scans) == 3
    for observations, channels, fields in ((scans[1], np.arange(count), rows[indices]),
                                           (scans[2], active, rows[np.array(indices)[active]])):
        n = len(channels)
        contrast = helmert_contrast(n)
        assert np.allclose(contrast @ contrast.T, np.eye(n - 1), atol=1e-12) and np.allclose(contrast.sum(axis=1), 0)
        seen = contrast.T @ observations  # back in physical channels, re-referenced to their average
        noise = physical[channels] - physical[channels].mean(axis=0)
        signal = np.repeat(fields - fields.mean(axis=0), 16, axis=1) * 1e-8
        expected = signal + sigma * noise
        assert np.allclose(seen, expected, rtol=0, atol=1e-10 * np.abs(expected).max())
        # The noise is the paired stream's, not a slice of its 63 contrasts or a fresh draw.
        assert np.abs((seen - signal) / sigma - noise).max() < 1e-9
    # The reference sees the 64 slots as before: the 63 contrasts of the stream themselves.
    reference = loaded.data['reference_leadfield_v_per_am'][:, DICTIONARY:]
    assert np.allclose(helmert_contrast(64).T @ scans[0],
                       np.repeat(reference - reference.mean(axis=0), 16, axis=1) * 1e-8
                       + sigma * (physical - physical.mean(axis=0)), rtol=0, atol=1e-10 * np.abs(scans[0]).max() * 64)
