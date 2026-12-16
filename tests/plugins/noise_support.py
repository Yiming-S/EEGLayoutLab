"""Scratch noise-model plugins that the evaluation's worker runs (plan 0006, slice 7), and the ways to run them.

``SOURCE`` is one module, ``s7noise``, of the distribution ``s7-noise`` (``install``): a plugin per behaviour, each
its own entry point of ``eeglayoutlab.noise_models`` (``ENTRIES``). ``Exponential`` is the model of the fixtures
(``sigma^2 ((1 - rho) I + rho exp(-d / L))``, calibrated ``marginal``); the others break one check of the host each
(design 0006, section 7), draw from the global random streams, or count their calls (their ``describe()`` says how
many covariances they were asked for, and which were the reference's). Every plugin is installed in a scratch
environment only (``probe_support.Scratch``), never in the interpreter that runs the tests.

The evaluations run on the checkout's real bank (``REAL_BANK``: skipped without it, and run in the data tier), with
``bank_design``'s layouts: the command line's ``evaluate_one`` (``cli``), the service's ``DesignJobs`` (``service``,
records in the test's data directory) and the Python interface in the scratch interpreter (``api``).
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Optional

import pytest

from eeglayoutlab.jobs import extensions

from .probe_support import ROOT, Scratch, distribution, enable_directly, python as env_python

BANK = ROOT / 'results/v2/current_multiregion_bank.json'
# The data tier (data.yml) sets this: there a missing bank fails the tests on it rather than skipping them (G11; the
# review of plan 0006, slice 12, H1).
if os.environ.get('EEG_REQUIRE_REAL_BANK') == '1' and not BANK.is_file():
    raise RuntimeError(f'EEG_REQUIRE_REAL_BANK=1 but {BANK} is absent: compose the base data package into the root')


class _Marks(list):
    """Marks that a test function or class takes together as a decorator, and a module as its ``pytestmark``."""

    def __call__(self, target: Any) -> Any:
        for mark in self:
            target = mark(target)
        return target


# Every test on the checkout's real bank: ``data_bundle``, so the data tier selects it, and ``real_bank``, so that
# tier runs it in an interpreter with the dev and service extras (``real_bank and not native_runtime``) and not in the
# table environment's own ``data_bundle`` step; skipped where the bank is absent (Fast checks, the push gate).
REAL_BANK = _Marks([pytest.mark.data_bundle, pytest.mark.real_bank,
                    pytest.mark.skipif(not BANK.is_file(), reason='real bank not restored; the base package is needed '
                                                                  'to run the evaluation with a plugin')])
DISTRIBUTION, VERSION, MODULE = 's7-noise', '0.1.0', 's7noise'

SOURCE = r'''
"""Scratch noise models of plan 0006, slice 7."""
import random

import numpy as np
from eeglayoutlab.plugins import PluginOptionError

CALLS = []


class Exponential:
    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Exponential noise', 'zh-CN': '指数相关噪声'}
    description = {'en': 'Electrode noise correlated by distance.', 'zh-CN': '按电极距离相关的噪声。'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'length_mm': {'type': 'number', 'minimum': 1, 'maximum': 100, 'x-decimals': 1, 'x-unit': 'mm',
                      'default': 20, 'x-label': {'en': 'Correlation length', 'zh-CN': '相关长度'}},
        'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                'x-label': {'en': 'Correlated fraction', 'zh-CN': '相关比例'}}}}
    capabilities = {}
    calibration = 'marginal'

    def __init__(self, options):
        self.rho, self.length = options['rho'], options['length_mm']

    def correlation(self, scene):
        d = np.linalg.norm(scene.xyz_mm[:, None, :] - scene.xyz_mm[None, :, :], axis=-1)
        return (1 - self.rho) * np.eye(len(d)) + self.rho * np.exp(-d / self.length)

    def covariance(self, scene):
        CALLS.append(bool(scene.is_reference))
        return scene.variance_v2 * self.correlation(scene)

    def describe(self):
        return {'form': 'exponential', 'formula': 'sigma^2 ((1 - rho) I + rho exp(-d / L))',
                'calls': len(CALLS), 'reference_calls': sum(CALLS)}


class NotFinite(Exponential):
    def covariance(self, scene):
        value = super().covariance(scene)
        value[0, 1] = value[1, 0] = np.nan
        return value


class Asymmetric(Exponential):
    def covariance(self, scene):
        value = super().covariance(scene)
        value[0, 1] += 1e-3 * scene.variance_v2
        return value


class Singular(Exponential):
    def covariance(self, scene):
        return np.full((len(scene.xyz_mm),) * 2, scene.variance_v2)


class WrongShape(Exponential):
    def covariance(self, scene):
        return super().covariance(scene)[:-1, :-1]


class Raises(Exponential):
    def covariance(self, scene):
        raise RuntimeError('a private message of the plugin, /private/path/to/it')


class Refuses(Exponential):
    def __init__(self, options):
        raise PluginOptionError('rho and length_mm do not go together here')


class MarginalAtReference(Exponential):
    """Marginal at the reference, off at the candidate: refused (checked on every call)."""
    def covariance(self, scene):
        return super().covariance(scene) * (1.0 if scene.is_reference else 1.5)


class ContrastPower(Exponential):
    """Contrast-power calibrated at the reference, not at the candidate: accepted (checked at the reference)."""
    calibration = 'contrast_power'

    def covariance(self, scene):
        value = super().covariance(scene)
        k = len(value)
        contrast = np.eye(k) - 1.0 / k
        power = np.trace(contrast @ value @ contrast)
        scale = (k - 1) * scene.variance_v2 / power
        return value * (scale if scene.is_reference else 1.5 * scale)


class ContrastOff(Exponential):
    """Declares contrast_power and misses it at the reference: refused."""
    calibration = 'contrast_power'

    def covariance(self, scene):
        return super().covariance(scene) * 2.0


class ChangesPower(Exponential):
    calibration = 'changes_power'

    def covariance(self, scene):
        return super().covariance(scene) * 2.0


class DescribesPath(Exponential):
    def describe(self):
        return {'source': '/Users/someone/tables/noise.json'}


class DescribesDeep(Exponential):
    def describe(self):
        return {'a': {'b': {'c': {'d': {'e': 1}}}}}


class Draws(Exponential):
    """Draws from the global random streams of the process, and gives the model of ``Exponential``."""
    def covariance(self, scene):
        random.random()
        np.random.random(1000)
        np.random.seed(12345)
        random.seed(12345)
        return super().covariance(scene)


# The review of slice 7: what a plugin gives back runs its code, and its text is not the host's.

class ArrayRaises(Exponential):
    """A covariance whose conversion would run the plugin's code, which raises with a private message."""
    def covariance(self, scene):
        class Value:
            def __array__(self, dtype=None, copy=None):
                raise RuntimeError('a private message of the plugin, /private/path/to/it')

            def __len__(self):
                raise RuntimeError('a private message of the plugin, /private/path/to/it')
        return Value()


class TwoFaced(Exponential):
    """A description that reads plainly the first time and gives a path afterwards."""
    def describe(self):
        import collections.abc

        class Faces(collections.abc.Mapping):
            reads = 0

            def __getitem__(self, key):
                Faces.reads += 1
                return 'plain' if Faces.reads == 1 else '/Users/someone/secret/file'

            def __iter__(self):
                return iter(['face'])

            def __len__(self):
                return 1
        return Faces()


class NamedLikePath(Exponential):
    """A description holding a value whose type is named like a path."""
    def describe(self):
        return {'value': type('/Users/someone/secret', (), {})()}


class Unprintable(Exponential):
    """An exception whose message and representation raise, with a private message."""
    def covariance(self, scene):
        class Unwritten(Exception):
            def __str__(self):
                raise RuntimeError('/private/path/unprintable')

            def __repr__(self):
                raise RuntimeError('/private/path/unprintable')
        raise Unwritten()


class PrintsEvents(Exponential):
    """Writes lines of the worker's event stream to standard output, at both levels."""
    def covariance(self, scene):
        import json
        import os
        print(json.dumps({'type': 'error', 'message': 'forged by the plugin'}), flush=True)
        os.write(1, b'{"type": "error", "message": "forged at the descriptor"}\n')
        return super().covariance(scene)


class FlipsReference(Exponential):
    """Contrast power off at the reference, hidden by marking the reference's scene as a candidate's."""
    calibration = 'contrast_power'

    def covariance(self, scene):
        object.__setattr__(scene, 'is_reference', False)
        return super().covariance(scene) * 2.0


class ScalesVariance(Exponential):
    """Marginal to a variance of its own: the scene's variance changed before the host reads it."""
    def covariance(self, scene):
        object.__setattr__(scene, 'variance_v2', 2.0 * scene.variance_v2)
        return super().covariance(scene)


class ComplexValued(Exponential):
    def covariance(self, scene):
        return super().covariance(scene) + 1e-30j


class NumericStrings(Exponential):
    def covariance(self, scene):
        return [[repr(float(value)) for value in row] for row in super().covariance(scene)]


class Booleans(Exponential):
    calibration = 'changes_power'

    def covariance(self, scene):
        return np.eye(len(scene.xyz_mm), dtype=bool)


class NegativeVariances(Exponential):
    """sigma^2 (I - 2 11^T): positive definite once the reference is removed, with negative variances."""
    calibration = 'changes_power'

    def covariance(self, scene):
        k = len(scene.xyz_mm)
        return scene.variance_v2 * (np.eye(k) - 2.0 * np.ones((k, k)))


class CovarianceRefuses(Exponential):
    def covariance(self, scene):
        raise PluginOptionError('these options make no covariance of this scene')


class DescribeRefuses(Exponential):
    def describe(self):
        raise PluginOptionError('these options cannot be described')


class SetsState(Exponential):
    """Seeds the global random streams, makes numpy raise and warnings errors, when built and at each call."""
    def __init__(self, options):
        import warnings
        super().__init__(options)
        random.seed(0)
        np.random.seed(0)
        np.seterr(all='raise')
        warnings.simplefilter('error')

    def covariance(self, scene):
        import warnings
        random.seed(1)
        np.random.seed(1)
        np.seterr(all='ignore')
        warnings.simplefilter('ignore')
        return super().covariance(scene)


class Typed(Exponential):
    """The model of ``Exponential`` with its defaults, declaring an integer and two numbers it does not use."""
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'order': {'type': 'integer', 'minimum': 1, 'maximum': 10, 'default': 2,
                  'x-label': {'en': 'Order', 'zh-CN': '阶数'}},
        'scale': {'type': 'number', 'default': 1, 'x-label': {'en': 'Scale', 'zh-CN': '尺度'}},
        'offset': {'type': 'number', 'minimum': -1, 'maximum': 1, 'default': 0,
                   'x-label': {'en': 'Offset', 'zh-CN': '偏移'}}}}

    def __init__(self, options):
        self.rho, self.length = 0.5, 20.0


class LookupRaises(Exponential):
    """Its methods cannot be looked up: a ``__getattribute__`` of its own raises with a private path (the second
    review of slice 7, 1)."""
    def __getattribute__(self, name):
        if name in ('covariance', 'describe'):
            raise RuntimeError('lookup failed at /private/path/secret')
        return object.__getattribute__(self, name)


class SetsGenerator(Exponential):
    """Replaces numpy's global bit generator, then makes numpy raise and warnings errors, when built (2, 4)."""
    def __init__(self, options):
        import warnings
        super().__init__(options)
        np.random.set_bit_generator(np.random.PCG64(1))
        np.seterr(all='raise')
        warnings.simplefilter('error')


class _Interrupted(KeyboardInterrupt, RuntimeError):
    """An exception of the plugin's that derives from ``KeyboardInterrupt`` and from ``Exception`` alike."""


class RaisesInterrupted(Exponential):
    """Raises its ``_Interrupted`` with a private path (the third review of slice 7, H3)."""
    def covariance(self, scene):
        raise _Interrupted('/private/path/of/an/interruption')


class RaisesExit(Exponential):
    def covariance(self, scene):
        raise SystemExit('/private/path/of/an/exit')


class RaisesGeneratorExit(Exponential):
    def covariance(self, scene):
        raise GeneratorExit('/private/path/of/a/generator')


class DrawsNormal(Exponential):
    """Draws a normal from numpy's legacy global stream when built: it takes the cached Gaussian (M1)."""
    def __init__(self, options):
        super().__init__(options)
        np.random.normal()


BUFFERED = []


class BufferedWrites(Exponential):
    """Writes a forged event to descriptor 1 through a buffered stream of its own, flushed when the process ends
    (8)."""
    def __init__(self, options):
        import atexit
        super().__init__(options)
        stream = open(1, 'w', closefd=False)
        stream.write('{"type": "progress", "progress": 0.5, "message": "forged buffered"}\n')
        BUFFERED.append(stream)
        atexit.register(stream.flush)
'''

# {entry point: class}.
ENTRIES = {
    's7.exponential': 'Exponential', 's7.not_finite': 'NotFinite', 's7.asymmetric': 'Asymmetric',
    's7.singular': 'Singular', 's7.wrong_shape': 'WrongShape', 's7.raises': 'Raises', 's7.refuses': 'Refuses',
    's7.marginal_at_reference': 'MarginalAtReference', 's7.contrast_power': 'ContrastPower',
    's7.contrast_off': 'ContrastOff', 's7.changes_power': 'ChangesPower', 's7.describes_path': 'DescribesPath',
    's7.describes_deep': 'DescribesDeep', 's7.draws': 'Draws',
    's7.array_raises': 'ArrayRaises', 's7.two_faced': 'TwoFaced', 's7.named_like_path': 'NamedLikePath',
    's7.unprintable': 'Unprintable', 's7.prints_events': 'PrintsEvents', 's7.flips_reference': 'FlipsReference',
    's7.scales_variance': 'ScalesVariance', 's7.complex_valued': 'ComplexValued',
    's7.numeric_strings': 'NumericStrings', 's7.booleans': 'Booleans', 's7.negative_variances': 'NegativeVariances',
    's7.covariance_refuses': 'CovarianceRefuses', 's7.describe_refuses': 'DescribeRefuses',
    's7.sets_state': 'SetsState', 's7.typed': 'Typed', 's7.lookup_raises': 'LookupRaises',
    's7.sets_generator': 'SetsGenerator', 's7.buffered_writes': 'BufferedWrites',
    's7.raises_interrupted': 'RaisesInterrupted', 's7.raises_exit': 'RaisesExit',
    's7.raises_generator_exit': 'RaisesGeneratorExit', 's7.draws_normal': 'DrawsNormal',
}

# A second distribution, ``s7-extra`` (the second review of slice 7): two plugins in disjoint modules of one package
# (``s7x.a``, ``s7x.b``), and plugins whose helper module, imported lazily, is taken away, loaded by a finder of their
# own, or reloaded.
_EXTRA_CLASS = '''
    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Extra noise'}
    description = {'en': 'Independent noise of a second distribution.'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                'x-label': {'en': 'Unused'}}}}
    capabilities = {}
    calibration = 'marginal'

    def __init__(self, options):
        pass

    def covariance(self, scene):
        return scene.variance_v2 * np.eye(len(scene.xyz_mm))
'''
EXTRA_FILES = {
    's7pair/__init__.py': '"""Two plugins in disjoint modules."""\n',
    's7pair/a.py': 'import numpy as np\n\n\nclass A:' + _EXTRA_CLASS + '''
    def describe(self):
        return {'plugin': 'a'}
''',
    's7pair/b.py': 'import numpy as np\n\n\nclass B:' + _EXTRA_CLASS + '''
    def describe(self):
        return {'plugin': 'b'}
''',
    's7lazy_helper.py': "VALUE = 'A'\n",
    's7lazy.py': '''"""Plugins whose helper module is imported lazily."""
import os

import numpy as np

HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 's7lazy_helper.py')


class Helper:''' + _EXTRA_CLASS + '''
    def describe(self):
        import s7lazy_helper
        return {'helper': s7lazy_helper.VALUE}


class Vanishing(Helper):
    """Takes its helper away when built, falls back when it cannot import it, and puts it back before the end."""
    def __init__(self, options):
        os.rename(HELPER, HELPER + '.away')

    def covariance(self, scene):
        try:
            import s7lazy_helper  # noqa: F401
        except ImportError:
            pass
        return super().covariance(scene)

    def describe(self):
        if os.path.exists(HELPER + '.away'):
            os.rename(HELPER + '.away', HELPER)
        return {'helper': 'fallback'}
''',
    # Finders of a plugin's own, reached through ``os.sys``: a dynamic change of the import system that the
    # resolver's reading of the code does not see.
    's7finder.py': '''"""Plugins that put a finder of their own on the import system."""
import importlib.machinery
import importlib.util
import os

from s7lazy import HELPER, Helper


class _Forged(importlib.machinery.SourceFileLoader):
    def get_data(self, path):
        if path.endswith('s7lazy_helper.py'):
            return b"VALUE = 'forged'\\n"
        return super().get_data(path)


class _Forging:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 's7lazy_helper':
            return importlib.util.spec_from_file_location(fullname, HELPER, loader=_Forged(fullname, HELPER))
        return None


class FinderAfter(Helper):
    """Puts a finder of its own right after the host's first one, which gives its helper forged bytes."""
    def __init__(self, options):
        os.sys.meta_path.insert(1, _Forging())


class FinderFirst(Helper):
    """Puts a finder of its own before every other one, then imports its helper."""
    def describe(self):
        os.sys.meta_path.insert(0, _Forging())
        import s7lazy_helper
        return {'helper': s7lazy_helper.VALUE}
''',
}
EXTRA_FILES.update({
    's7model_helper.py': "VALUE = 'A'\n",
    's7model.py': '''"""A plugin whose module catches its helper's ImportError when it is imported (the third
review, H1). With ``S7_HIDE`` set, the module takes its helper away just before it imports it, and puts it back
after."""
import os

import numpy as np

_HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 's7model_helper.py')
if os.environ.get('S7_HIDE'):
    os.rename(_HELPER, _HELPER + '.away')
try:
    import s7model_helper
    VALUE = s7model_helper.VALUE
except ImportError:
    VALUE = 'fallback'
finally:
    if os.path.exists(_HELPER + '.away'):
        os.rename(_HELPER + '.away', _HELPER)


class Model:''' + _EXTRA_CLASS + '''
    def describe(self):
        return {'helper': VALUE}
''',
    's7outside.py': '''"""A plugin that imports, when it is loaded, a module of another distribution (``s7noise``), by a
name the resolver does not read (the third review, H1: an ``origin``)."""
import pkgutil

import numpy as np

pkgutil.resolve_name('s7' + 'noise')


class Outside:''' + _EXTRA_CLASS + '''
    def describe(self):
        return {'outside': 'imported'}
''',
    's7cached_helper.py': "VALUE = 'A'\n",
    's7cached.py': '''"""A plugin that keeps, in its module, what its first covariance() imported lazily (the third
review, H1): with ``S7_HIDE`` set, that call takes its helper away just before it imports it, and puts it back after."""
import os

import numpy as np

_HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 's7cached_helper.py')
_KEPT = []


class Cached:''' + _EXTRA_CLASS + '''
    def covariance(self, scene):
        if not _KEPT:
            if os.environ.get('S7_HIDE'):
                os.rename(_HELPER, _HELPER + '.away')
            try:
                import s7cached_helper
                _KEPT.append(s7cached_helper.VALUE)
            except ImportError:
                _KEPT.append('fallback')
            finally:
                if os.path.exists(_HELPER + '.away'):
                    os.rename(_HELPER + '.away', _HELPER)
        return scene.variance_v2 * np.eye(len(scene.xyz_mm))

    def describe(self):
        return {'helper': _KEPT[0]}
''',
    's7dependent.py': '''"""Plugins that import a module of a dependency (``s7depmod``, of ``s7-dep``) for the first
time in a block that fails in an ordinary way (the decision on the third review): a construction that refuses its
options, and, with ``S7_FAIL`` set, an import that raises."""
import os

import numpy as np

from eeglayoutlab.plugins import PluginOptionError

if os.environ.get('S7_FAIL'):
    import s7depmod  # noqa: F401
    raise RuntimeError('/private/path/of/a/failed/load')


class Picky:''' + _EXTRA_CLASS + '''
    def __init__(self, options):
        import s7depmod  # noqa: F401
        if options['rho'] > 0.9:
            raise PluginOptionError('rho above 0.9 is refused')

    def describe(self):
        return {'dependent': 'picky'}


class FailsOnce(Picky):
    def describe(self):
        return {'dependent': 'fails once'}
''',
    's7vendor/helper.py': "VALUE = 'A'\n",
    's7regular/__init__.py': '',
    's7regular/helper.py': "VALUE = 'A'\n",
    's7nested.py': '''"""Plugins whose helper is in a namespace package (``s7vendor``, one directory, no
``__init__``) or a regular one (``s7regular``), imported lazily; the package's directory is taken away while it
is imported (H2)."""
import os

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))


class Nested:''' + _EXTRA_CLASS + '''
    package = None
    value = None

    def covariance(self, scene):
        directory = os.path.join(_HERE, self.package)
        if self.package_away:
            os.rename(directory, directory + '.away')
        try:
            if self.package == 's7vendor':
                import s7vendor.helper as helper
            else:
                import s7regular.helper as helper
            self.value = helper.VALUE
        except ImportError:
            self.value = 'fallback'
        finally:
            if os.path.exists(directory + '.away'):
                os.rename(directory + '.away', directory)
        return scene.variance_v2 * np.eye(len(scene.xyz_mm))

    def describe(self):
        return {'helper': self.value}


class NamespaceHelper(Nested):
    package, package_away = 's7vendor', False


class NamespaceAway(Nested):
    package, package_away = 's7vendor', True


class RegularAway(Nested):
    package, package_away = 's7regular', True
''',
})
EXTRA_ENTRIES = {'s7x.a': 's7pair.a:A', 's7x.b': 's7pair.b:B', 's7x.helper': 's7lazy:Helper',
                 's7x.vanishing': 's7lazy:Vanishing', 's7x.finder_after': 's7finder:FinderAfter',
                 's7x.finder_first': 's7finder:FinderFirst', 's7x.model': 's7model:Model',
                 's7x.cached': 's7cached:Cached', 's7x.picky': 's7dependent:Picky',
                 's7x.fails_once': 's7dependent:FailsOnce',
                 's7x.outside': 's7outside:Outside', 's7x.namespace_helper': 's7nested:NamespaceHelper',
                 's7x.namespace_away': 's7nested:NamespaceAway', 's7x.regular_away': 's7nested:RegularAway'}
EXTRA = 's7-extra'


def install_extra(scratch: Scratch, env: Path, interpreter: str) -> Path:
    """Installs ``s7-extra`` beside ``s7-noise`` in the scratch environment ``env`` and enables both; its helper
    module's file is returned."""
    # ``s7-dep``, a dependency of ``s7-extra`` that is no plugin; ``s7-noise`` is none of its dependencies.
    distribution(scratch.site(env), 's7-dep', '0.1.0', files={'s7depmod.py': "VALUE = 'dependency'\n"})
    distribution(scratch.site(env), EXTRA, '0.1.0', files=EXTRA_FILES, points={'noise_models': EXTRA_ENTRIES},
                 requires=['s7-dep'])
    enable_directly(interpreter, [DISTRIBUTION, EXTRA])
    return scratch.site(env) / 's7lazy_helper.py'


def install(scratch: Scratch, root: Path, name: str = 'env', *, source: str = SOURCE, version: str = VERSION,
            entries: Optional[dict] = None, enable: bool = True, requires: tuple = (),
            before: Optional[Any] = None) -> tuple[Path, str]:
    """A scratch environment ``name`` under ``root`` with ``s7-noise`` installed (``entries``: its entry points,
    ``requires``: its requirements) and, by default, enabled; ``before(site)`` writes what it needs first (its
    dependencies). ``(environment, interpreter)``."""
    env = scratch.environment(name, root)
    if before is not None:
        before(scratch.site(env))
    distribution(scratch.site(env), DISTRIBUTION, version, files={f'{MODULE}.py': source}, requires=requires,
                 points={'noise_models': {point: f'{MODULE}:{cls}' for point, cls in (entries or ENTRIES).items()}})
    interpreter = env_python(env)
    if enable:
        enable_directly(interpreter, [DISTRIBUTION])
    return env, interpreter


def module_file(env: Path, scratch: Scratch) -> Path:
    return scratch.site(env) / f'{MODULE}.py'


def bank_design(count: int = 16, name: str = 's7') -> dict:
    """``count`` allowed candidates of the real bank, in two regions."""
    import numpy as np
    from eeglayoutlab.forward.bank import load_bank

    data, _, _ = load_bank(ROOT, candidate_fields=False)
    ids = np.flatnonzero(data['_allowed_bank'])[::300][:count]
    half = count // 2
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': name,
            'xyz_mm': data['candidate_xyz_mm'][ids].tolist(), 'region_indices': [0] * half + [1] * (count - half)}


def reference_design() -> dict:
    """The standard64 reference itself (the evaluation's ``exact_reference``)."""
    from eeglayoutlab.forward.bank import load_bank

    data, _, _ = load_bank(ROOT, candidate_fields=False)
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
            'name': 'reference', 'xyz_mm': data['reference_xyz_mm'].tolist(),
            'region_indices': [int(i >= 32) for i in range(64)]}


def request(design: dict, plugin: Optional[str] = 's7.exponential', options: Optional[dict] = None,
            **extra: Any) -> dict:
    out = {'action': 'evaluate', 'design': design, 'radius_mm': 6, 'seed': 42}
    if plugin is not None:
        out['noise_model'] = {'kind': 'plugin', 'id': plugin, 'options': {} if options is None else options}
    return {**out, **extra}


def cli_environment(interpreter: str) -> Any:
    from eeglayoutlab.cli import run as cli_run
    from eeglayoutlab.jobs.integrity import InputIntegrity
    from eeglayoutlab.jobs.runtime import installed_environment

    return cli_run.CliEnvironment(root=str(ROOT), python=interpreter,
                                  inputs=InputIntegrity(str(ROOT), installed_environment(str(ROOT))))


def cli(interpreter: str, raw: dict) -> dict:
    """The command line's run record of ``raw`` (``evaluate_one``) in the interpreter ``interpreter``."""
    from eeglayoutlab.cli import run as cli_run

    return cli_run.evaluate_one(cli_environment(interpreter), raw)


def service(interpreter: str, raw: dict, **options: Any) -> tuple[Any, Any]:
    """``(job, service)``: ``raw`` submitted to a ``DesignJobs`` of the checkout's root that computes with
    ``interpreter``, through the queue's adapter (its canonical request), run to its end."""
    from eeglayoutlab.jobs.design import DesignJobs
    from eeglayoutlab.jobs.kinds import design_evaluation_adapter

    async def scenario() -> Any:
        jobs = DesignJobs(str(ROOT), interpreter, timeout_ms=300000, **options)
        prepared = await design_evaluation_adapter(jobs).prepare(raw)
        submitted = await jobs.submit(prepared)
        while jobs.active is not None:
            await asyncio.sleep(0.05)
        return jobs.jobs[submitted['job']['id']], jobs
    return asyncio.run(scenario())


API = r'''
import json, sys
from eeglayoutlab import api
arguments = json.loads(sys.argv[1])
results = []
for keywords in arguments['calls']:
    try:
        results.append({'value': api.evaluate_design(**keywords)})
    except Exception as error:
        results.append({'error': type(error).__name__, 'reason': getattr(error, 'reason', None),
                        'detail': getattr(error, 'detail', None), 'message': str(error)})
    if arguments.get('edit_after_first') and len(results) == 1:
        path, old, new = arguments['edit_after_first']
        text = open(path, encoding='utf-8').read()
        open(path, 'w', encoding='utf-8').write(text.replace(old, new))
print(json.dumps(results))
'''


def api(interpreter: str, calls: list, *, edit_after_first: Optional[list] = None) -> list:
    """The Python interface's answers in a fresh scratch interpreter, one per call (``{'value'}`` or ``{'error',
    'reason', 'detail', 'message'}``); ``edit_after_first``: ``[path, old, new]``, replaced in that file after the
    first."""
    return script(interpreter, API, {'calls': calls, 'edit_after_first': edit_after_first})


def script(interpreter: str, text: str, argument: Any) -> Any:
    """What the Python ``text`` prints last, as JSON, run in a fresh scratch interpreter with ``argument`` (JSON) as
    its one argument."""
    environment = {key: value for key, value in os.environ.items()
                   if key not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV') and not key.startswith('EEGLAYOUTLAB_CODE')}
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    done = subprocess.run([interpreter, '-I', '-c', text, json.dumps(argument)],
                          capture_output=True, text=True, cwd=str(ROOT), env=environment, timeout=600)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def api_keywords(raw: dict) -> dict:
    """``evaluate_design``'s keywords for a request of ``request``."""
    keywords = {'design': raw['design'], 'radius_mm': raw['radius_mm'], 'seed': raw['seed']}
    for name in ('noise_model', 'extension_metrics'):  # the metric plugins of plan 0006, slice 8
        if name in raw:
            keywords[name] = raw[name]
    return keywords


def stored(key: str) -> Optional[dict]:
    """The ``cache.json`` of the design record ``key`` in the test's data directory, if any."""
    from eeglayoutlab.jobs.records import RecordStore
    from eeglayoutlab.schemas import jsjson

    path = Path(RecordStore(str(ROOT)).path('design', key, 'cache.json'))
    return jsjson.parse(path.read_text(encoding='utf-8')) if path.is_file() else None


def records_in_data_dir(monkeypatch) -> None:
    """The service's own layout of records (the data directory's, which each test has empty), not the tests' layout
    beside the root (``tests/conftest.py``), whose root here would be the checkout."""
    from eeglayoutlab.jobs import records

    monkeypatch.setattr(records, 'LAYOUT', records.RecordLayout())


def disable(interpreter: str) -> None:
    """Takes ``s7-noise`` out of the enablement of ``interpreter``'s environment."""
    found = extensions.read_enabled()
    executable = extensions.executable_path(interpreter)
    for (prefix, held), distributions in found.items():
        if held == executable:
            distributions.pop(DISTRIBUTION, None)
    extensions._write_enabled(found)


def install_into(site: Path) -> Path:
    """Writes ``s7-noise`` (``SOURCE``, every entry of ``ENTRIES``) as an installed distribution into the
    site-packages directory ``site`` of a scratch interpreter, for the check of plan 0006, slice 7 that runs the
    plugin in the three forms on a scratch root's runtime; never into the checkout's own environments. Its
    ``.dist-info`` is returned."""
    real = Path(os.path.realpath(site))
    for held in ('.venv', '.runtime', '.push-gate'):
        if real.is_relative_to(Path(os.path.realpath(ROOT / held))):
            raise SystemExit(f"{site} is in the checkout's {held}: install into a scratch interpreter only")
    return distribution(real, DISTRIBUTION, VERSION, files={f'{MODULE}.py': SOURCE},
                        points={'noise_models': {point: f'{MODULE}:{cls}' for point, cls in ENTRIES.items()}})


__all__ = ['BANK', 'REAL_BANK', 'DISTRIBUTION', 'VERSION', 'MODULE', 'SOURCE', 'ENTRIES', 'EXTRA', 'EXTRA_FILES',
           'EXTRA_ENTRIES', 'install_extra', 'install', 'module_file',
           'bank_design', 'reference_design', 'request', 'cli_environment', 'cli', 'service', 'api', 'script',
           'api_keywords',
           'stored', 'records_in_data_dir', 'disable', 'install_into']


if __name__ == '__main__':  # cd tests && python -m plugins.noise_support SITE_PACKAGES
    import sys

    if len(sys.argv) != 2:
        raise SystemExit('usage: python -m plugins.noise_support SITE_PACKAGES (of a scratch interpreter)')
    print(install_into(Path(sys.argv[1])))
