"""The spacing of a layout's nearest neighbours: an example plugin of EEGLayoutLab
(``examples/plugins/nearest-spacing``).

For each electrode, the straight-line distance to its nearest other electrode, in millimetres, among the whole layout
or, with ``scope`` ``region``, among the electrodes of its own region. Two outputs:

- ``nearest_median_mm``: the median of those distances (no direction: neither more nor less is better as such);
- ``nearest_min_mm``: the smallest of them, the closest pair (more is better: two electrodes too close may bridge).

An electrode alone in its region has no neighbour there and is left out; when none has one, both outputs are
``None``. Each distance is ``math.sqrt`` of a sum of three squares, all in Python floats, so the outputs are the same
doubles on every platform.

It imports the standard library and ``eeglayoutlab.plugins`` alone, as a plugin may.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Mapping, Optional

from eeglayoutlab.plugins import EvaluatedLayout

__all__ = ['NearestSpacing']


class NearestSpacing:
    """The entry point ``example.nearest_spacing`` of the group ``eeglayoutlab.metrics``."""

    api = '>=0.1.0,<0.2.0'
    label = {'en': 'Nearest-neighbour spacing (example)', 'zh-CN': '最近邻间距（示例）'}
    description = {
        'en': "The distance from each electrode to its nearest neighbour: their median and the smallest.",
        'zh-CN': '每个电极到其最近邻电极的距离：其中位数与最小值。',
    }
    option_schema = {
        'type': 'object',
        'additionalProperties': False,
        'properties': {
            'scope': {
                'type': 'string', 'enum': ['layout', 'region'], 'default': 'layout',
                'x-label': {'en': 'Neighbours among', 'zh-CN': '近邻范围'},
                'x-enum-labels': {'layout': {'en': 'The whole layout', 'zh-CN': '整个布局'},
                                  'region': {'en': 'Its own region', 'zh-CN': '所在区域'}},
            },
        },
    }
    capabilities: Mapping[str, Any] = {}
    outputs = {
        'nearest_median_mm': {'label': {'en': 'Median nearest-neighbour distance', 'zh-CN': '最近邻距离中位数'},
                              'unit': 'mm', 'direction': 'none'},
        'nearest_min_mm': {'label': {'en': 'Smallest nearest-neighbour distance', 'zh-CN': '最小最近邻距离'},
                           'unit': 'mm', 'direction': 'max'},
    }

    def __init__(self, options: Mapping[str, Any]) -> None:
        self.scope = options['scope']

    def compute(self, layout: EvaluatedLayout) -> Mapping[str, Optional[float]]:
        points = layout.xyz_mm.tolist()
        regions = layout.regions.tolist()
        nearest = []
        for index, (x, y, z) in enumerate(points):
            distances = [math.sqrt((x - a) * (x - a) + (y - b) * (y - b) + (z - c) * (z - c))
                         for other, (a, b, c) in enumerate(points)
                         if other != index and (self.scope == 'layout' or regions[other] == regions[index])]
            if distances:
                nearest.append(min(distances))
        if not nearest:
            return {'nearest_median_mm': None, 'nearest_min_mm': None}
        return {'nearest_median_mm': statistics.median(nearest), 'nearest_min_mm': min(nearest)}

    def describe(self) -> Mapping[str, Any]:
        return {'metric': 'nearest-neighbour distance', 'scope': self.scope}
