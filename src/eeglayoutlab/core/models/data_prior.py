"""Data-derived source prior and electrode-noise structure (``eeg-data-prior/1``): the calculation.

Recorded covariances (``eeg-covariance-summary/1``, average reference) are modelled at the
recorded channels' Ernie cap positions as

    C ~ P [ sum_r a_r H_r diag(w_r) H_r' + c G_L + diag(d) ] P,

with H the scalp-node-table fields of the 4096 dictionary sources, w their cortical-area
weights, r the six atlas ROIs plus the unassigned sources ('other'), G_L the Gaussian
correlation exp(-d^2 / 2L^2) between electrodes, d one nonnegative noise variance per channel
and P the average-reference projector. The per-channel variances absorb contact noise and
local artifacts, which differ several-fold between channels of real recordings, so the region
coefficients follow the shared (between-channel) covariance structure.

For each L on a fixed grid (and without the correlated term) the coefficients minimise the
Frobenius residual of the trace-normalised covariance: first one common signal scale s0 (the
area prior), then one coefficient per region bounded to [0.1, 10] s0, so a region the montage
barely sees is neither removed nor allowed to dominate. The L with the smallest regional residual
is the fit. Region gains are a_r divided by their area-weighted mean. The noise becomes the
evaluation's unit-diagonal model ``(1-rho) I + rho G_L`` with rho = c / (c + mean d).

Region gains from a few dozen channels are noisy, so they are shrunk toward the area prior,
g_t = 1 + t (g - 1), with t chosen by leave-one-out over the summaries (three or more): each one is
held out in turn, the prior is fitted to the others, and for every t on a fixed grid the region
pattern and L are kept while the signal scale, the correlated noise and the per-channel noise
are refitted to the held-out covariance. The t with the smallest mean held-out residual is used;
t = 0 means the data do not support regional differences and the prior keeps the area weights
(with the area prior's own best L). With fewer summaries t = 1 and the fit is flagged as not
cross-validated.

Evaluation and search use a fitted prior through the compact request field ``data_prior``:
dictionary and generation-source weights are multiplied by their region's gain, and the noise
becomes the fitted Gaussian correlation. The reference-calibrated 20 dB noise level is kept, so
scores remain reference-normalized; the data's own signal-to-noise ratio is reported only.

Numbers in, numbers out. This module holds the form of a prior in a request (``canonical``), its identifier
(``prior_id``), the noise it stands for (``noise_model``, ``kernel``) and its record in a result (``describe``); the
regions, the length grid and the bounds of the fit; the model at one channel set (``Model``: its design matrices
from given fields, positions, weights and regions, the fit of one covariance and the refit of a held-out one); and
three helpers of the fit over summaries (``_restrict``, ``_round``, ``_quantiles``). Nothing here reads a file or
takes a root: the workflow module of the same name (``eeglayoutlab.workflows.data_prior``) reads the atlas, the bank
and the scalp-node table of a scientific root, checks the summaries and runs the fit over them (the common channels,
the leave-one-out shrinkage, the content of the file) with these functions.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
from scipy.optimize import lsq_linear
from scipy.spatial.distance import cdist

REGIONS = ('frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other')
# Longer correlations are smooth enough to compete with the brain signal itself, which makes the split unidentifiable.
LENGTH_GRID_MM = (5, 10, 15, 20, 30, 40)
MAXIMUM_RHO = .95
GAIN_BOUNDS = (.1, 10.)


def canonical(value):
    """The validated request form, or ValueError."""
    if not isinstance(value, dict) or set(value) != {'region_gain', 'rho', 'length_mm'}:
        raise ValueError('data_prior须含region_gain、rho和length_mm')
    gains, rho, length = value['region_gain'], value['rho'], value['length_mm']
    if not isinstance(gains, list) or len(gains) != len(REGIONS) or any(type(g) not in (int, float) or not np.isfinite(g)
                                                                         or not 1e-3 <= g <= 1e3 or float(f'{g:.4g}') != g for g in gains):
        raise ValueError('region_gain须为7个保留4位有效数字、介于0.001和1000之间的数')
    if type(rho) not in (int, float) or not 0 <= rho <= MAXIMUM_RHO or round(rho, 2) != rho:
        raise ValueError(f'rho须为0到{MAXIMUM_RHO}之间、保留两位小数的数')
    if (rho == 0 and length is not None) or (rho > 0 and (type(length) is not int or length not in LENGTH_GRID_MM)):
        raise ValueError(f'rho为0时length_mm为null，否则须为{LENGTH_GRID_MM}之一')
    return {'region_gain': [float(g) for g in gains], 'rho': float(rho), 'length_mm': length}


def prior_id(value):
    return hashlib.sha256(json.dumps(canonical(value), sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16]


def noise_model(value):
    """Internal spatial model for the localization covariance, or None for independent noise."""
    return None if value['rho'] == 0 else {'kind': 'spatial', 'rho': value['rho'], 'length_mm': value['length_mm']}


def kernel(value):
    return None if value['rho'] == 0 else (value['rho'], value['length_mm'])


def describe(value):
    value = canonical(value)
    return {'kind': 'data_prior', 'id': prior_id(value), 'regions': list(REGIONS), 'region_gain': value['region_gain'],
            'noise': 'independent' if value['rho'] == 0 else {'kind': 'spatial_gaussian_correlation', 'rho': value['rho'], 'length_mm': value['length_mm']},
            'applies_to': ['field', 'sensitivity', 'localization', 'search'],
            'noise_level': 'reference-calibrated 20 dB, as in the default protocol'}


def _vec(matrix):
    rows, cols = np.triu_indices(len(matrix))
    return matrix[rows, cols] * np.where(rows == cols, 1., np.sqrt(2.))


class Model:
    """Region, correlated-noise and per-channel-noise design matrices at one channel set."""

    def __init__(self, field, xyz_mm, weights, groups):
        c = len(field)
        self.size = c
        self.centring = np.eye(c) - 1. / c
        self.distance = cdist(xyz_mm, xyz_mm)
        weights = np.asarray(weights, dtype=float) / np.sum(weights)
        blocks = [self.centring @ (field[:, groups == r] * weights[groups == r]) @ field[:, groups == r].T @ self.centring
                  for r in range(len(REGIONS))]
        scale = sum(np.trace(b) for b in blocks)
        self.blocks = [b / scale for b in blocks]
        self.traces = np.array([np.trace(b) for b in self.blocks])
        self.area = np.array([weights[groups == r].sum() for r in range(len(REGIONS))])
        self.regions = np.stack([_vec(b) for b in self.blocks], axis=1)
        self.channel = np.stack([_vec(np.outer(self.centring[i], self.centring[i])) for i in range(c)], axis=1)

    def correlated(self, length):
        return self.centring @ np.exp(-self.distance ** 2 / (2. * length * length)) @ self.centring

    def _solve(self, signal, length, target, signal_bounds=None):
        """Nonnegative signal, correlated and per-channel noise coefficients; returns (x, relative residual)."""
        columns = [signal] + ([_vec(self.correlated(length))[:, None]] if length else []) + [self.channel]
        matrix = np.column_stack(columns)
        k = signal.shape[1]
        low = [0.] * matrix.shape[1]
        high = [np.inf] * matrix.shape[1]
        if signal_bounds is not None:
            low[:k], high[:k] = signal_bounds
        x = lsq_linear(matrix, target, bounds=(low, high), method='bvls').x if signal_bounds is not None \
            else lsq_linear(matrix, target, bounds=(0., np.inf), method='bvls').x
        return x, np.linalg.norm(matrix @ x - target) / np.linalg.norm(target)

    def _parts(self, x, k, length):
        correlated = x[k] if length else 0.
        channel = x[k + (1 if length else 0):]
        return correlated, channel

    def fit(self, covariance):
        """Best regional and best area-prior fits of one covariance."""
        target = _vec(covariance / np.trace(covariance))
        best, uniform = None, None
        for length in (None, *LENGTH_GRID_MM):
            x, residual = self._solve(self.regions.sum(axis=1)[:, None], length, target)
            if uniform is None or residual < uniform['residual']:
                correlated, channel = self._parts(x, 1, length)
                uniform = {'scale': x[0], 'correlated': correlated, 'channel': channel, 'length_mm': length, 'residual': residual}
            if x[0] <= 1e-9:
                continue
            low, high = GAIN_BOUNDS
            k = len(REGIONS)
            x, residual = self._solve(self.regions, length, target, ([low * x[0]] * k, [high * x[0]] * k))
            if best is None or residual < best['residual']:
                correlated, channel = self._parts(x, k, length)
                best = {'coefficients': x[:k], 'correlated': correlated, 'channel': channel, 'length_mm': length, 'residual': residual}
        if best is None:
            raise ValueError('数据协方差无法由皮层源模型解释（信号系数为0）')
        for fit in (best, uniform):
            # Unit-diagonal equivalent of c G_L + diag(d): its correlated fraction at mean channel noise.
            total = fit['correlated'] + fit['channel'].mean()
            fit['rho'] = float(min(MAXIMUM_RHO, round(float(fit['correlated'] / total), 2))) if total > 0 and fit['length_mm'] else 0.
            if fit['rho'] == 0:
                fit['length_mm'] = None
        signal = float(best['coefficients'] @ self.traces)
        noise = float(best['correlated'] * (np.trace(self.correlated(best['length_mm'])) if best['length_mm'] else 0)
                      + self.channel_trace(best['channel']))
        gains = best['coefficients'] / (best['coefficients'] @ self.area / self.area.sum())
        return {**best, 'gains': gains, 'snr_db': 10 * np.log10(signal / noise) if noise > 0 else None, 'uniform': uniform}

    def channel_trace(self, channel):
        return float(np.sum(channel * np.diag(self.centring)))

    def refit(self, covariance, gains, length):
        """Region pattern and L fixed; signal scale, correlated and per-channel noise refitted.

        Returns (model covariance at the target's unit-trace scale, per-channel noise variances, relative residual)."""
        target = _vec(covariance / np.trace(covariance))
        pattern = sum(g * b for g, b in zip(gains, self.blocks))
        x, residual = self._solve(_vec(pattern)[:, None], length, target)
        correlated, channel = self._parts(x, 1, length)
        fitted = x[0] * pattern + (correlated * self.correlated(length) if length else 0.) + self.centring @ np.diag(channel) @ self.centring
        return fitted, channel, residual

    def held_out_residual(self, covariance, gains, length):
        return self.refit(covariance, gains, length)[2]


def _restrict(summary, names):
    index = [summary['channels'].index(n) for n in names]
    covariance = np.asarray(summary['covariance'], dtype=float)[np.ix_(index, index)]
    centring = np.eye(len(index)) - 1. / len(index)
    # Re-referencing to the average of a channel subset is exact for average-referenced data.
    return centring @ covariance @ centring


def _round(value, digits=6):
    return float(f'{value:.{digits}g}')


def _quantiles(values):
    return {'p10': _round(np.quantile(values, .1), 4), 'median': _round(np.median(values), 4), 'p90': _round(np.quantile(values, .9), 4)}


__all__ = ['REGIONS', 'LENGTH_GRID_MM', 'canonical', 'prior_id', 'noise_model', 'kernel', 'describe', 'Model']
