"""Fixed-estimator and mismatch LMMSE evaluations of a fixed layout.

A layout of K electrodes (8 <= K <= 64) is seen through its K-1 reference-free contrasts and scored against the 63
contrasts of the 64-row standard64 target. The estimator is frozen on a nominal model; the error is taken under
other observations (``fixed_estimator_retention``: a displaced or perturbed layout) or another head
(``mismatch_field_retention``). The functions take arrays and return numbers: no file, no thread limit and no
process state, so the module imports without the design worker's settings
(``eeglayoutlab.workflows.design_evaluation`` assembles the fields and calls them).
"""
from __future__ import annotations

import numpy as np
from scipy.linalg import cho_factor, cho_solve

from ..metrics.metrics import helmert_contrast
from ..types import FieldRetention

__all__ = ['fixed_estimator_retention', 'fixed_estimator_baseline', 'mismatch_field_retention']


def _lmmse_transform(h, n, t, w, variance):
    """Frozen LMMSE map from the contrasts ``h`` (noise ``variance * n``) to the target contrasts ``t``."""
    covariance = (h * w) @ h.T + variance * n
    return cho_solve(cho_factor(covariance, lower=True), ((t * w) @ h.T).T).T


def _explained(transform, h, n, t, w, variance, iid=False):
    """Energy of ``t`` explained by ``transform`` applied to ``h`` with noise ``variance * n`` (``iid``: n is I)."""
    residual = t - transform @ h
    error = np.sum(residual * residual * w) + variance * (np.sum(transform * transform) if iid else np.sum((transform @ n) * transform))
    return float(1 - error / np.sum(t * t * w))


def fixed_estimator_retention(nominal, observed, reference, weights, snr_db=20, noise=None, *, baseline=None):
    """Expected clean-target energy explained using a frozen nominal LMMSE.

    ``nominal`` and ``observed`` hold the K candidate rows (8 <= K <= 64) and
    are seen through their K-1 reference-free contrasts; ``reference`` is the
    64-row standard64 target, which sets the scale (63 contrasts). ``noise``
    optionally gives unit-diagonal physical noise correlations: ``'nominal'``
    and ``'observed'`` K x K, ``'reference'`` 64 x 64. The estimator assumes the
    nominal layout's noise while the error uses the observed layout's noise. At
    K = 64 the operations are those of the 64-electrode protocol, bit for bit. ``baseline`` is
    ``fixed_estimator_baseline`` of the same reference, weights, SNR and reference noise, for a caller that scores
    many trials against one reference.
    """
    c = helmert_contrast(64)
    k = len(nominal)
    if len(observed) != k or len(reference) != 64:
        raise ValueError('fixed-estimator fields need K nominal and observed rows and 64 reference rows')
    p = c if k == 64 else helmert_contrast(k)
    w = np.asarray(weights, float) / np.sum(weights)
    t = c @ reference
    a, b = (p @ x for x in (nominal, observed))
    scale = np.sqrt(np.sum(t * t * w) / 63)
    t, a, b = t / scale, a / scale, b / scale
    variance = 10. ** (-snr_db / 10)
    if noise is None:
        n_reference = np.eye(63)
        n_nominal = n_observed = n_reference if k == 64 else np.eye(k - 1)
    else:
        n_nominal, n_observed = (p @ noise[key] @ p.T for key in ('nominal', 'observed'))
        n_reference = c @ noise['reference'] @ c.T
    iid = noise is None
    if baseline is None:
        baseline = _explained(_lmmse_transform(t, n_reference, t, w, variance), t, n_reference, t, w, variance, iid)
    return _explained(_lmmse_transform(a, n_nominal, t, w, variance), b, n_observed, t, w, variance, iid) / baseline


def fixed_estimator_baseline(reference, weights, snr_db=20, reference_noise=None):
    """``fixed_estimator_retention``'s denominator for one reference: the reference scored as the nominal and
    observed 64-row layout (the same operations), divided by 1. ``reference_noise`` is the 64 x 64 correlation."""
    noise = None if reference_noise is None else dict.fromkeys(('nominal', 'observed', 'reference'), reference_noise)
    return fixed_estimator_retention(reference, reference, reference, weights, snr_db, noise, baseline=1.)


def mismatch_field_retention(nominal, true, nominal_reference, true_reference, weights, snr_db=20, noise=None):
    """Nominal LMMSE applied to observations from a different, data-generating head.

    The estimator is trained on the inversion model (``nominal`` candidate and
    ``nominal_reference`` target fields); the error is evaluated on the true
    candidate observations against the true reference target. The physical
    noise variance keeps the nominal 20 dB calibration in volts, so the true
    SNR may differ. The candidate has K rows (8 <= K <= 64) and observes its
    K-1 reference-free contrasts; the target is always the 64-row reference.
    ``noise`` optionally holds unit-diagonal correlations ``{'candidate'}``
    (K x K) and ``{'reference'}`` (64 x 64). Returns a ``FieldRetention``: (relative, candidate,
    reference) explained energies; the reference layout is evaluated under the
    same mismatch. With ``true == nominal`` this is the matched LMMSE explained
    energy, i.e. LayoutSearchMetrics' field retention with ``count=K``.
    """
    c = helmert_contrast(64)
    k = len(nominal)
    if len(true) != k or len(nominal_reference) != 64 or len(true_reference) != 64:
        raise ValueError('mismatch fields need K candidate rows and 64 reference rows')
    p = c if k == 64 else helmert_contrast(k)
    w = np.asarray(weights, float) / np.sum(weights)
    target, true_target = (c @ np.asarray(x, float) for x in (nominal_reference, true_reference))
    a, b = (p @ np.asarray(x, float) for x in (nominal, true))
    scale = np.sqrt(np.sum(target * target * w) / 63)
    target, true_target, a, b = target / scale, true_target / scale, a / scale, b / scale
    variance = 10. ** (-snr_db / 10)
    n_candidate, n_reference = ((np.eye(k - 1), np.eye(63)) if noise is None else
                                (p @ noise['candidate'] @ p.T, c @ noise['reference'] @ c.T))
    candidate = _explained(_lmmse_transform(a, n_candidate, target, w, variance), b, n_candidate, true_target, w, variance)
    reference = _explained(_lmmse_transform(target, n_reference, target, w, variance), true_target, n_reference, true_target, w,
                           variance)
    return FieldRetention(candidate / reference, candidate, reference)
