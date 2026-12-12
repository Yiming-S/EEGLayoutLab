"""Session robustness of a fixed layout: protocol ``standard/1`` for 64 electrodes, ``standard/2`` for 8 to 63.

Three perturbations that occur between recording sessions, each scored as LMMSE
field retention relative to the nominal standard64 reference at 20 dB, the same
normalizer as ``field_relative``:

* Electrode dropout. Bad channels are removed and the remaining electrodes are
  re-referenced to their own average; the estimator is retrained on them. Every
  single electrode is removed in turn (64 cases), and 32 seeded random subsets of
  2, 4 and 8 electrodes are removed.
* Unequal electrode noise (impedance). The nominal noise is the floor of a good
  contact; a poorer contact multiplies the noise standard deviation by
  ``max(1, exp(s z_i))``, ``z_i ~ N(0, 1)``, so half the electrodes keep the
  nominal noise; ``s = 0.5`` and ``1.0``, 32 draws each. Channel noise levels can
  be measured, so the estimator knows them. (A lognormal factor without the floor
  makes some contacts quieter than a good one, and highly redundant layouts
  would then gain from unequal noise.)
* Cap re-placement. The whole cap is rotated about the head centre (centre of
  the sphere fitted to standard64) around a uniformly random axis, by the angle
  that moves standard64 by 5 or 10 mm RMS, plus independent 2 mm (per axis)
  electrode jitter, then projected onto the scalp; 16 trials per level. Fields
  come from the published scalp-node table. ``fixed_estimator`` keeps the
  estimator of the nominal positions (positions not re-measured);
  ``redigitized`` retrains it on the new positions.

In ``standard/1`` the standard64 reference receives the same draws, paired by
list position and rotation, and is reported beside the layout; in ``standard/2``
(below) its random-dropout sets are its own draws from the same stream. Its
scores use the same nominal reference normalizer, so 1 means "as good as the
unperturbed reference".

Protocol ``standard/2`` (plan 0005 slice 6, decision K5) applies the same perturbations to a layout of K = 8 to 63
electrodes; a 64-electrode layout keeps ``standard/1``, operation for operation. The SNR, the draws, the levels, the
streams (``SeedSequence([seed, stream])``) and the statistics are those of ``standard/1``. The layout is scored with
the evaluation's K-row engine (``design_evaluation.layout_engine``: rows 0..K-1, ``count=K``), the reference with the
same 64-row engine as in ``standard/1``.

* Dropout: each of the K electrodes is removed in turn (K values); the reference's single block is the statistics of
  its 64 single removals, as in ``standard/1``. Random removal has two levels: r = ceil(K/8) and ceil(K/4) of the K
  electrodes, 32 draws each, while the reference loses the same fraction of its 64, m = floor(64 r / K + 1/2)
  (rounded half up). Per level, the dropout stream draws the 32 kept layout subsets
  ``sort(permutation(K)[r:])`` first, then the 32 kept reference subsets ``sort(permutation(64)[m:])``, so the
  layout and the reference are not paired by subset. Each level reports ``removed`` (r), ``reference_removed`` (m),
  ``draws`` and the two statistics.
* Impedance: each draw is the 64-factor vector of ``standard/1``; the reference uses all 64 factors, the layout the
  first K. The reference block therefore equals ``standard/1``'s for the same seed.
* Re-placement: each trial draws its axis, angle and (64, 3) jitter as in ``standard/1``; the reference moves with
  all 64 jitter rows, the layout with the first K. The fixed estimator is ``fixed_estimator_retention`` with K rows
  (K-1 contrasts against the reference's 63), the redigitized one ``make_state(arange(K), count=K)`` of a K-row
  engine on the new positions. The reference block therefore equals ``standard/1``'s for the same seed.

A ``standard/2`` block keeps the field names of ``standard/1``, with ``protocol: 'standard/2'`` and the added
``reference_removed`` of each random-dropout level; the layout's single-removal list has one value per electrode, and
K is the design's point count, so the block names no electrode count.
"""
from __future__ import annotations

import numpy as np

from ..core.metrics.noise_models import REFERENCE_SNR_DB

PROTOCOL = 'standard/1'  # 64 electrodes
K_PROTOCOL = 'standard/2'  # 8 to 63 electrodes (plan 0005 decision K5)
MINIMUM_ELECTRODES = 8
SNR_DB = REFERENCE_SNR_DB
DROPOUT_COUNTS = (2, 4, 8)
DROPOUT_DRAWS = 32
IMPEDANCE_LOG_SD = (0.5, 1.0)
IMPEDANCE_DRAWS = 32
REPLACEMENT_RMS_MM = (5, 10)
REPLACEMENT_JITTER_MM = 2.0
REPLACEMENT_TRIALS = 16
# Streams of one request seed; fixed so adding a stream never changes another.
_STREAM = {'dropout': 1, 'impedance': 2, 'replacement': 3}


def protocol_for(count):
    """The protocol of a layout of ``count`` electrodes: ``standard/2`` for 8 to 63, else ``standard/1``."""
    return K_PROTOCOL if MINIMUM_ELECTRODES <= count < 64 else PROTOCOL


def validate(value, request):
    # Called before the design is checked: a design whose coordinates are a list of 8 to 63 points takes standard/2,
    # any other (64 points, or one the design checks then refuse) standard/1 with its message.
    design = request.get('design')
    xyz = design.get('xyz_mm') if isinstance(design, dict) else None
    expected = protocol_for(len(xyz) if isinstance(xyz, list) else 64)
    if value != expected:
        if expected == PROTOCOL:
            raise ValueError(f'robustness must be "{PROTOCOL}"')
        raise ValueError(f'robustness must be "{K_PROTOCOL}" for layouts of fewer than 64 electrodes')
    if request.get('action') != 'evaluate' or 'head_id' in request or 'conductivity_scenario' in request:
        raise ValueError('robustness applies to the evaluate action on the Ernie head, without a conductivity scenario')


def subset_relative(engine, positions, variance=None):
    """Field retention of the engine's layout restricted to ``positions``.

    ``engine`` is a LayoutSearchMetrics whose rows 0..K-1 are the layout's
    electrodes: the 64-row bank of a 64-electrode layout or of the reference, or
    the K-row engine of a K-electrode layout (``design_evaluation.layout_engine``).
    ``variance`` optionally scales each electrode's noise variance (indexed by
    position, so a longer vector is read at ``positions``). With all K positions
    and no scaling this is ``make_state(arange(K), count=K).field_relative``.
    """
    s = np.asarray(positions, dtype=np.int64)
    _, noise = engine._noise(SNR_DB)
    correlation = engine._noise_matrix(s)
    if variance is not None:
        root = np.sqrt(np.asarray(variance, float)[s])
        correlation = correlation * root[:, None] * root[None, :]
    absolute = engine._field_explained(s, noise, correlation, 'subset explained energy outside numerical bounds')[3]
    return float(absolute / engine._baseline(SNR_DB))


def stats(values):
    values = np.asarray([v for v in values if v is not None], float)
    if not len(values):
        return None
    median, p10 = np.quantile(values, [.5, .1])
    return {'median': float(median), 'p10': float(p10), 'minimum': float(values.min()), 'count': int(len(values))}


def dropout(candidate, reference, seed):
    single = [subset_relative(candidate, np.delete(np.arange(64), i)) for i in range(64)]
    single_reference = [subset_relative(reference, np.delete(np.arange(64), i)) for i in range(64)]
    rng = np.random.default_rng(np.random.SeedSequence([seed, _STREAM['dropout']]))
    levels = []
    for count in DROPOUT_COUNTS:
        kept = [np.sort(rng.permutation(64)[count:]) for _ in range(DROPOUT_DRAWS)]
        levels.append({'removed': count, 'draws': DROPOUT_DRAWS,
                       'candidate': stats(subset_relative(candidate, k) for k in kept),
                       'reference': stats(subset_relative(reference, k) for k in kept)})
    return {'single': {'candidate': single, 'reference': stats(single_reference)}, 'random': levels}


def dropout_levels(count):
    """``standard/2``'s random-removal levels of a K-electrode layout: ``(r, m)`` for r = ceil(K/8) and ceil(K/4)
    removed of the K electrodes, and m = floor(64 r / K + 1/2) removed of the reference's 64 (the same fraction,
    rounded half up; integer arithmetic, so no tie is lost to rounding)."""
    return tuple((removed, (128 * removed + count) // (2 * count)) for removed in (-(-count // 8), -(-count // 4)))


def k_dropout(candidate, reference, seed, count):
    """``standard/2`` dropout of a K-electrode layout (``count`` = K, 8 to 63)."""
    own = np.arange(count)
    single = [subset_relative(candidate, np.delete(own, i)) for i in range(count)]
    single_reference = [subset_relative(reference, np.delete(np.arange(64), i)) for i in range(64)]
    rng = np.random.default_rng(np.random.SeedSequence([seed, _STREAM['dropout']]))
    levels = []
    for removed, reference_removed in dropout_levels(count):
        kept = [np.sort(rng.permutation(count)[removed:]) for _ in range(DROPOUT_DRAWS)]
        reference_kept = [np.sort(rng.permutation(64)[reference_removed:]) for _ in range(DROPOUT_DRAWS)]
        levels.append({'removed': removed, 'reference_removed': reference_removed, 'draws': DROPOUT_DRAWS,
                       'candidate': stats(subset_relative(candidate, k) for k in kept),
                       'reference': stats(subset_relative(reference, k) for k in reference_kept)})
    return {'single': {'candidate': single, 'reference': stats(single_reference)}, 'random': levels}


def impedance(candidate, reference, seed, count=64):
    """Unequal electrode noise; a layout of ``count`` = K electrodes reads the first K of each 64-factor draw."""
    rng = np.random.default_rng(np.random.SeedSequence([seed, _STREAM['impedance']]))
    levels, everything = [], np.arange(64)
    own = everything if count == 64 else np.arange(count)
    for log_sd in IMPEDANCE_LOG_SD:
        draws = [np.maximum(1., np.exp(2 * log_sd * rng.standard_normal(64))) for _ in range(IMPEDANCE_DRAWS)]
        levels.append({'log_sd': log_sd, 'draws': IMPEDANCE_DRAWS,
                       'candidate': stats(subset_relative(candidate, own, v) for v in draws),
                       'reference': stats(subset_relative(reference, everything, v) for v in draws)})
    return levels


def head_centre(points):
    """Least-squares sphere centre: |p|^2 = 2 c.p + (r^2 - |c|^2)."""
    points = np.asarray(points, float)
    design = np.hstack([2 * points, np.ones((len(points), 1))])
    solution = np.linalg.lstsq(design, np.sum(points * points, axis=1), rcond=None)[0]
    return solution[:3]


def rotation(axis, angle):
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * (k @ k)


def angle_for_rms(points, centre, axis, rms_mm):
    """Rotation angle about ``axis`` through ``centre`` moving ``points`` by ``rms_mm`` RMS."""
    q = np.asarray(points, float) - centre
    perpendicular = q - np.outer(q @ axis, axis)
    radius = np.sqrt(np.mean(np.sum(perpendicular * perpendicular, axis=1)))
    return 2 * np.arcsin(min(1., rms_mm / (2 * radius)))


def replacement(context, seed):
    """Cap re-placement trials; ``context`` holds the evaluated fields (``context['forward']``, the evaluation's
    ``ForwardInput``) and the table.

    The layout has K rows (the forward input's electrodes): 64, or 8 to 63 under ``standard/2``, where it moves
    with the first K jitter rows of each trial and its redigitized estimator is a K-row engine."""
    from ..forward import scalp_node_table
    from ..forward.head_package import supporting_rows
    from ..core.evaluation.lmmse import fixed_estimator_baseline, fixed_estimator_retention
    from .design_evaluation import layout_engine
    from ..core.metrics import noise_models
    from ..core.metrics.layout_search_metrics import LayoutSearchMetrics
    root, data, kernel = context['root'], context['data'], context['kernel']
    if not scalp_node_table.available(root):
        return {'status': 'unavailable', 'reason': '重新佩戴试验需要预计算头皮节点表，本安装没有。'}
    table = scalp_node_table.load(root)
    vertices, faces = context['scalp']
    forward = context['forward']
    n, weights = forward.reference.dictionary_count, forward.sources.dictionary_weights
    hb, reference_xyz = forward.reference.dictionary, forward.reference.xyz_mm
    nominal = {'candidate': (forward.electrodes.dictionary, forward.electrodes.xyz_mm), 'reference': (hb, reference_xyz)}
    centre = head_centre(reference_xyz)
    eligible = data['_eligible_surface']
    rng = np.random.default_rng(np.random.SeedSequence([seed, _STREAM['replacement']]))

    def correlation(points):
        return None if kernel is None else noise_models.spatial_correlation(points, *kernel)

    # One projector for every trial (the surface, its KD-tree and triangle lists once), and the fixed estimator's
    # denominator once: both depend only on the scalp and the reference.
    projector = scalp_node_table.SurfaceProjector(vertices, faces)
    reference_noise = correlation(reference_xyz)
    baseline = fixed_estimator_baseline(hb, weights, snr_db=SNR_DB, reference_noise=reference_noise)

    def fields(points, strict):
        projection = projector.project(points)
        w = projection['barycentric_weights']
        rows = supporting_rows(projection['vertex_rows'], w)
        # Layout electrodes need all three face vertices admissible, as for new coordinates; the reference is exempt.
        if strict and not eligible[projection['vertex_rows']].all():
            return None
        if not np.isin(rows, table.vertex_indices).all():
            return None
        field = table.superpose(rows, w)
        return field[:, :n], projection['projected_mm']

    levels = []
    for rms in REPLACEMENT_RMS_MM:
        outcome = {name: {'fixed': [], 'redigitized': [], 'moved': [], 'rejected': 0} for name in nominal}
        angles = []
        for _ in range(REPLACEMENT_TRIALS):
            axis = rng.standard_normal(3)
            axis /= np.linalg.norm(axis)
            angle = angle_for_rms(reference_xyz, centre, axis, rms)
            turn = rotation(axis, angle)
            jitter = rng.normal(scale=REPLACEMENT_JITTER_MM, size=(64, 3))
            angles.append(np.degrees(angle))
            for name, (field, points) in nominal.items():
                k = len(points)
                # A K-electrode layout moves with the first K jitter rows; 64 points take them all.
                moved = (points - centre) @ turn.T + centre + (jitter if k == 64 else jitter[:k])
                observed = fields(moved, strict=name == 'candidate')
                if observed is None:
                    outcome[name]['rejected'] += 1
                    continue
                changed, actual = observed
                noise = None if kernel is None else {'nominal': correlation(points), 'observed': correlation(actual),
                                                     'reference': reference_noise}
                outcome[name]['fixed'].append(fixed_estimator_retention(field, changed, hb, weights, snr_db=SNR_DB, noise=noise,
                                                                        baseline=baseline))
                moved_input = forward.with_electrodes(changed, actual)
                if k == 64:
                    engine = LayoutSearchMetrics(changed, hb, weights, noise_kernel=moved_input.noise_kernel(kernel))
                    outcome[name]['redigitized'].append(engine.make_state(np.arange(64), snr_db=SNR_DB).field_relative)
                else:
                    engine = layout_engine(moved_input, kernel)
                    outcome[name]['redigitized'].append(engine.make_state(np.arange(k), snr_db=SNR_DB, count=k).field_relative)
                outcome[name]['moved'].append(float(np.sqrt(np.mean(np.sum((actual - points) ** 2, axis=1)))))
        levels.append({'rms_mm': rms, 'trials': REPLACEMENT_TRIALS, 'rotation_deg': float(np.median(angles)),
                       **{name: {'completed': len(o['fixed']), 'rejected': o['rejected'], 'fixed_estimator': stats(o['fixed']),
                                 'redigitized': stats(o['redigitized']),
                                 'displacement_rms_mm': float(np.median(o['moved'])) if o['moved'] else None}
                          for name, o in outcome.items()}})
    return {'status': 'completed', 'centre_mm': centre.tolist(), 'jitter_mm': REPLACEMENT_JITTER_MM,
            'table_id': table.table_id, 'levels': levels}


def evaluate(context, seed, progress=lambda *args: None):
    """The ``robustness`` result block for one evaluated layout: ``standard/1`` for 64 electrodes, ``standard/2`` for
    the K rows of an 8- to 63-electrode layout (the electrodes of ``context['forward']``; ``context['engine']`` is
    its K-row engine)."""
    candidate, reference = context['engine'], context['reference_engine']
    k = len(context['forward'].electrodes.potentials)
    progress(.9, '稳健性：电极脱落')
    if k == 64:
        block = {'protocol': PROTOCOL, 'snr_db': SNR_DB, 'dropout': dropout(candidate, reference, seed)}
    else:
        block = {'protocol': K_PROTOCOL, 'snr_db': SNR_DB, 'dropout': k_dropout(candidate, reference, seed, k)}
    progress(.93, '稳健性：电极噪声不均')
    block['impedance'] = impedance(candidate, reference, seed, k)
    progress(.95, '稳健性：重新佩戴')
    block['replacement'] = replacement(context, seed)
    return block
