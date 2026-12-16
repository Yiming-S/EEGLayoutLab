"""Scratch metric plugins that the evaluation's worker runs (plan 0006, slice 8), beside ``noise_support``'s noise
models, and the ways to run them.

``SOURCE`` is one module, ``s8metric``, of the distribution ``s8-metrics`` (``install``): a metric per behaviour, each
its own entry point of ``eeglayoutlab.metrics`` (``ENTRIES``), and one noise model of the same module (``s8.noise``,
``eeglayoutlab.noise_models``), so that a noise plugin and metrics of one distribution run in one process. ``Spread``
is well behaved (its options and the layout's coordinates decide its outputs; it returns them out of the declared
order), ``Echo`` gives the nominal scores it received, ``Inspects`` describes the layout it received and gives its own
seed and a draw from it, ``Wide`` gives numpy and integer numbers; the others break one check of the host each
(design 0006, section 7). Every plugin counts its calls in ``describe()``. Every plugin is installed in a scratch
environment only (``probe_support.Scratch``), never in the interpreter that runs the tests.

The evaluations run on the checkout's real bank (``noise_support.REAL_BANK``) through ``noise_support``'s users: the
command line (``ns.cli``), the service (``ns.service``) and the Python interface (``ns.api``).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Sequence

from eeglayoutlab.jobs import extensions

from . import noise_support as ns
from .probe_support import Scratch, distribution, enable_directly

DISTRIBUTION, VERSION, MODULE = 's8-metrics', '0.1.0', 's8metric'

SOURCE = r'''
"""Scratch metrics of plan 0006, slice 8."""
import numpy as np
from eeglayoutlab.plugins import PluginOptionError

CALLS = []
ARRAYS = ('xyz_mm', 'regions', 'field', 'generation_field', 'reference_xyz_mm', 'reference_field',
          'reference_generation_field', 'source_xyz_mm', 'generation_xyz_mm', 'source_weights', 'generation_weights')


def _text(en):
    return {'en': en}


class Spread:
    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Spread', 'zh-CN': '分布'}
    description = {'en': 'How far the evaluated electrodes lie from their centroid.',
                   'zh-CN': '已评价电极离中心的距离。'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'scale': {'type': 'number', 'minimum': 0, 'maximum': 100, 'default': 1, 'x-label': _text('Scale')}}}
    capabilities = {}
    outputs = {'spread_mm': {'label': _text('Spread'), 'unit': 'mm', 'direction': 'max'},
               'tail': {'label': _text('Sensitivity tail'), 'unit': '', 'direction': 'none'}}

    def __init__(self, options):
        self.scale = options['scale']

    def values(self, layout):
        centre = layout.xyz_mm.mean(axis=0)
        # Out of the declared order: the host writes them in the declaration's.
        return {'tail': layout.scores['sensitivity_tail'],
                'spread_mm': self.scale * float(np.linalg.norm(layout.xyz_mm - centre, axis=1).mean())}

    def compute(self, layout):
        CALLS.append(type(self).__name__)
        return self.values(layout)

    def describe(self):
        return {'method': 'mean distance to the centroid', 'calls': len(CALLS)}


class Echo(Spread):
    outputs = {name: {'label': _text(name), 'unit': '', 'direction': 'none'}
               for name in ('field_relative', 'field_absolute', 'reference_field_absolute', 'sensitivity_tail',
                            'localization_relative', 'median_mm', 'p90_mm', 'reference_median_mm',
                            'reference_p90_mm')}

    def values(self, layout):
        return dict(layout.scores)


class Inspects(Spread):
    outputs = {'draw': {'label': _text('A draw from its seed'), 'unit': '', 'direction': 'none'},
               'seed': {'label': _text('Its seed'), 'unit': '', 'direction': 'none'}}

    def values(self, layout):
        self.seen = layout
        return {'seed': float(layout.seed), 'draw': float(np.random.default_rng(layout.seed).random())}

    def describe(self):
        layout = self.seen
        return {'shapes': {name: list(getattr(layout, name).shape) for name in ARRAYS},
                'regions': [int(value) for value in np.bincount(layout.regions)],
                'noise': layout.noise_model if isinstance(layout.noise_model, str) else dict(layout.noise_model),
                'calls': len(CALLS)}


class Wide(Spread):
    outputs = {'count': {'label': _text('Count'), 'unit': '', 'direction': 'none'},
               'half': {'label': _text('Half'), 'unit': '', 'direction': 'none'},
               'small': {'label': _text('Small'), 'unit': '', 'direction': 'none'}}

    def values(self, layout):
        return {'count': np.int64(len(layout.xyz_mm)), 'half': np.float32(0.5), 'small': 3}


class NotFinite(Spread):
    def values(self, layout):
        return {**super().values(layout), 'spread_mm': float('nan')}


class Infinite(Spread):
    def values(self, layout):
        return {**super().values(layout), 'spread_mm': np.inf}


class Missing(Spread):
    def values(self, layout):
        return {'tail': None}


class Extra(Spread):
    def values(self, layout):
        return {**super().values(layout), 'other': 1.0}


class NamesPath(Spread):
    def values(self, layout):
        return {**super().values(layout), '/Users/someone/private/path': 'not a number'}


class NamesSurrogate(Spread):
    def values(self, layout):
        return {**super().values(layout), '\ud800/Users/someone/private/path' * 1000: 1.0}


class Text(Spread):
    def values(self, layout):
        return {**super().values(layout), 'spread_mm': '1.5'}


class Boolean(Spread):
    def values(self, layout):
        return {**super().values(layout), 'spread_mm': True}


class Huge(Spread):
    def values(self, layout):
        return {**super().values(layout), 'spread_mm': 10 ** 400}


class NotMapping(Spread):
    def values(self, layout):
        return [1.0, None]


class Raises(Spread):
    def values(self, layout):
        raise RuntimeError('the metric broke at /Users/someone/private/path')


class Refuses(Spread):
    def __init__(self, options):
        raise PluginOptionError('no options suit me at /Users/someone/private/path')


class ComputeRefuses(Spread):
    def values(self, layout):
        raise PluginOptionError('not these options')


class DescribesPath(Spread):
    def describe(self):
        return {'file': '/Users/someone/private/path'}


class Noise:
    """A noise model of the same module: independent noise of the calibrated variance."""
    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Plain noise'}
    description = {'en': 'Independent electrode noise.'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    capabilities = {}
    calibration = 'marginal'

    def __init__(self, options):
        pass

    def covariance(self, scene):
        CALLS.append('Noise')
        return scene.variance_v2 * np.eye(len(scene.xyz_mm))

    def describe(self):
        return {'form': 'independent', 'calls': len(CALLS)}
'''

# {entry point: class}, of the group ``metrics``; ``NOISE`` of ``noise_models``.
ENTRIES = {
    's8.spread': 'Spread', 's8.echo': 'Echo', 's8.inspects': 'Inspects', 's8.wide': 'Wide',
    's8.not_finite': 'NotFinite', 's8.infinite': 'Infinite', 's8.missing': 'Missing', 's8.extra': 'Extra',
    's8.text': 'Text', 's8.boolean': 'Boolean', 's8.huge': 'Huge', 's8.not_mapping': 'NotMapping',
    's8.raises': 'Raises', 's8.refuses': 'Refuses', 's8.compute_refuses': 'ComputeRefuses',
    's8.describes_path': 'DescribesPath', 's8.names_path': 'NamesPath', 's8.names_surrogate': 'NamesSurrogate',
}
NOISE = {'s8.noise': 'Noise'}


def install(scratch: Scratch, root: Path, name: str = 'env', *, with_noise: bool = False, source: str = SOURCE,
            entries: Optional[dict] = None) -> tuple[Path, str]:
    """A scratch environment ``name`` under ``root`` with ``s8-metrics`` installed (``source``, its metrics
    ``entries``) and enabled; ``with_noise``: with ``noise_support``'s ``s7-noise`` too, enabled. ``(environment,
    interpreter)``."""
    env, interpreter = ns.install(scratch, root, name, enable=with_noise)
    distribution(scratch.site(env), DISTRIBUTION, VERSION, files={f'{MODULE}.py': source}, points={
        'metrics': {point: f'{MODULE}:{cls}' for point, cls in (entries or ENTRIES).items()},
        'noise_models': {point: f'{MODULE}:{cls}' for point, cls in NOISE.items()}})
    enable_directly(interpreter, [DISTRIBUTION, *([ns.DISTRIBUTION] if with_noise else [])])
    return env, interpreter


def request(design: dict, metrics: Sequence[Any], noise: Optional[str] = None, options: Optional[dict] = None,
            **extra: Any) -> dict:
    """A request of ``design`` with the metrics ``metrics`` (each a name, or ``(name, options)``), in the order given,
    and the noise plugin ``noise`` (``None``: independent noise) with ``options``."""
    listed = [{'id': item, 'options': {}} if isinstance(item, str) else {'id': item[0], 'options': item[1]}
              for item in metrics]
    return {**ns.request(design, noise, options), 'extension_metrics': listed, **extra}


def disable(interpreter: str) -> None:
    """Takes ``s8-metrics`` out of the enablement of ``interpreter``'s environment."""
    found = extensions.read_enabled()
    executable = extensions.executable_path(interpreter)
    for (prefix, held), distributions in found.items():
        if held == executable:
            distributions.pop(DISTRIBUTION, None)
    extensions._write_enabled(found)


__all__ = ['DISTRIBUTION', 'VERSION', 'MODULE', 'SOURCE', 'ENTRIES', 'NOISE', 'install', 'request', 'disable']
