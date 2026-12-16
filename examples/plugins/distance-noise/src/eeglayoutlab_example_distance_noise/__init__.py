"""A distance-dependent noise model: an example plugin of EEGLayoutLab (``examples/plugins/distance-noise``).

Every electrode's noise variance is σ², the variance the host calibrated (``NoiseScene.variance_v2``), and two
electrodes ``d`` millimetres apart share a fraction ``rho * exp(-d / L)`` of it:

    C = σ² ((1 - rho) I + rho exp(-D / L)),

``D`` the matrix of the electrodes' straight-line distances and ``L`` the option ``length_mm``. The diagonal is σ²
exactly, so the model is calibrated ``marginal``. ``exp(-d / L)`` is a positive definite kernel in three dimensions
and ``1 - rho`` is at least 0.05, so ``C`` is positive definite, and stays so once the host removes the common
reference.

It imports the standard library, numpy and ``eeglayoutlab.plugins`` alone, as a plugin may.
"""
from __future__ import annotations

from typing import Any, Mapping

import numpy as np

from eeglayoutlab.plugins import NoiseScene

__all__ = ['DistanceNoise']


class DistanceNoise:
    """The entry point ``example.distance_noise`` of the group ``eeglayoutlab.noise_models``."""

    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Distance-dependent noise (example)', 'zh-CN': '随距离衰减的噪声（示例）'}
    description = {
        'en': 'Each electrode has the calibrated variance; electrodes d mm apart share a fraction rho exp(-d / L) of '
              'it.',
        'zh-CN': '每个电极的方差为校准方差；相距 d 毫米的两个电极共享其中 rho exp(-d / L) 的部分。',
    }
    option_schema = {
        'type': 'object',
        'additionalProperties': False,
        'properties': {
            'rho': {
                'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                'x-label': {'en': 'Shared fraction', 'zh-CN': '共享比例'},
                'x-description': {'en': 'The fraction of the variance two electrodes at one point would share.',
                                  'zh-CN': '两个位于同一点的电极共享的方差比例。'},
            },
            'length_mm': {
                'type': 'number', 'minimum': 1, 'maximum': 200, 'x-decimals': 1, 'default': 40, 'x-unit': 'mm',
                'x-label': {'en': 'Decay length', 'zh-CN': '衰减长度'},
                'x-description': {'en': 'The distance over which the shared part falls by a factor e.',
                                  'zh-CN': '共享部分衰减为 1/e 所经过的距离。'},
            },
        },
    }
    capabilities: Mapping[str, Any] = {}
    calibration = 'marginal'

    def __init__(self, options: Mapping[str, Any]) -> None:
        # The host gives every declared option, canonical: floats here.
        self.rho = float(options['rho'])
        self.length_mm = float(options['length_mm'])

    def covariance(self, scene: NoiseScene) -> np.ndarray:
        xyz = scene.xyz_mm
        # Each distance from elementwise operations, so that d(i, j) and d(j, i) are the same double.
        dx = xyz[:, None, 0] - xyz[None, :, 0]
        dy = xyz[:, None, 1] - xyz[None, :, 1]
        dz = xyz[:, None, 2] - xyz[None, :, 2]
        distance = np.sqrt(dx * dx + dy * dy + dz * dz)
        shared = np.exp(-distance / self.length_mm)
        covariance = scene.variance_v2 * ((1.0 - self.rho) * np.eye(len(xyz)) + self.rho * shared)
        np.fill_diagonal(covariance, scene.variance_v2)  # exactly σ², as 'marginal' declares
        return covariance

    def describe(self) -> Mapping[str, Any]:
        return {'model': 'exponential distance decay', 'rho': self.rho, 'length_mm': self.length_mm}
