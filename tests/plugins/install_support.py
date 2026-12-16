"""Real installs of scratch plugins for the resolver, the identity entry and the audit hook (plan 0006, slice 3; G2:
offline, nothing from an index).

One session builds, under pytest's temporary directory (``Installs``)::

    tools/                   ``python -m venv``: the pip that ensurepip bundles, which runs every pip command with
                             ``--python`` against the environment it installs into
    projects/<name>/         the source of each scratch distribution (``PROJECTS``), written here
    build-wheels/<name>/     a copy of each, from which ``pip wheel --no-deps --no-build-isolation`` builds (a build
                             leaves ``build/`` and ``*.egg-info`` in its project)
    wheels/                  the wheels
    build-env/               where the wheels are built
    wheels-env/              the wheel of each of ``PROJECTS``, ``pip install --no-index --no-deps``, and the
                             layouts pip cannot make, written beside them (``_layouts``)
    editable-env/            the dependencies' wheels, and ``alpha-noise`` (src layout: setuptools' static ``.pth``)
                             and ``beta-metric`` (flat layout: setuptools' finder) by ``pip install -e
                             --no-build-isolation`` of the same projects

and, for a test that changes what it installed, ``Installs.mutable`` makes an environment of its own under that
test's directory: ``delta-noise`` and the distributions around it (``MUTABLE``), wheels and editable installs.

Each environment is ``python -m venv --without-pip``, with a ``.pth`` file that adds, after its own site-packages,
the site-packages of the interpreter that runs the tests and the directory it imports ``eeglayoutlab`` from: so
setuptools (the ``dev`` extra pins it) builds there, and ``eeglayoutlab``, ``packaging`` and numpy import there, as
they do here. Each has a conda record of dep-b in its prefix (``CONDA_RECORD``); in the wheels' and the editable
environments dep-b's ``INSTALLER`` says conda, as conda's own Python packages' do. Each runs as ``-I -B``: no
``PYTHONPATH``, no user site, no bytecode written (``bytecode=True`` writes it, under a prefix in the session's
directory). pip reads no configuration, no index and no cache. The whole takes about fifteen seconds, once a session.

What the tests need and this interpreter lacks (setuptools, packaging, ensurepip) fails the session with what to
install; nothing is skipped.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import textwrap
import time
from typing import Iterable, Optional

import pytest

import eeglayoutlab

HOST_DIRECTORY = Path(eeglayoutlab.__file__).resolve().parents[1]
API = "api = '>=1.0.0,<2.0.0'"


def _pyproject(name: str, version: str = '1.0', *, dependencies: Iterable[str] = (), extras: Optional[dict] = None,
               entry_points: Optional[dict] = None, setuptools: str = '') -> str:
    lines = ['[build-system]', 'requires = ["setuptools"]', 'build-backend = "setuptools.build_meta"', '',
             '[project]', f'name = "{name}"', f'version = "{version}"', 'requires-python = ">=3.8"',
             f'dependencies = {json.dumps(list(dependencies))}', '']
    if extras:
        lines += ['[project.optional-dependencies]', *(f'{extra} = {json.dumps(items)}' for extra, items in
                                                       extras.items()), '']
    for group, points in (entry_points or {}).items():
        lines += [f'[project.entry-points."eeglayoutlab.{group}"]',
                  *(f'"{point}" = "{target}"' for point, target in points.items()), '']
    return '\n'.join(lines) + textwrap.dedent(setuptools)


def _module(text: str) -> str:
    return textwrap.dedent(text).lstrip('\n')


def _dependency(letter: str, code: str = '', **options) -> dict[str, str]:
    module = f'dep_{letter}'
    return {'pyproject.toml': _pyproject(f'dep-{letter}', setuptools=f'''
                [tool.setuptools]
                py-modules = ["{module}"]
                ''', **options),
            f'{module}.py': code or f'"""{module}."""\nVALUE = "{letter}"\n'}


# The scratch distributions: {name: {path: text}}.
PROJECTS: dict[str, dict[str, str]] = {
    # A plugin in the src layout, with a package, a resource, a dependency with an extra, numpy (the runtime's), the
    # public interface in its two spellings, and an optional import.
    'alpha-noise': {
        'pyproject.toml': _pyproject('alpha-noise', '0.1.0', dependencies=['dep-a[fast]>=1.0', 'numpy'],
                                     entry_points={'noise_models': {'scratch.alpha': 'alpha_noise.model:Alpha'}},
                                     setuptools='''
                                         [tool.setuptools.package-data]
                                         alpha_noise = ["data/*.json"]
                                         '''),
        'src/alpha_noise/__init__.py': '"""A scratch noise model."""\n',
        'src/alpha_noise/model.py': _module(f'''
            import json
            from importlib import resources as _resources

            import numpy as np
            from eeglayoutlab import plugins
            import eeglayoutlab.plugins

            import dep_a
            from . import helpers

            try:
                import not_installed_anywhere
            except ImportError:
                not_installed_anywhere = None

            RESOURCES = ('data/table.json',)


            class Alpha:
                {API}

                def covariance(self, scene):
                    table = json.loads(_resources.files(__package__).joinpath('data/table.json').read_text())
                    return helpers.scale(np.eye(2), table['scale'] + len(dep_a.VALUE))
            '''),
        'src/alpha_noise/helpers.py': 'def scale(matrix, factor):\n    return matrix * factor\n',
        'src/alpha_noise/data/table.json': '{"scale": 2}\n',
    },
    # A plugin in the flat layout (setuptools installs it editable with a finder), whose package imports its module.
    'beta-metric': {
        'pyproject.toml': _pyproject('beta-metric', '0.2.0', dependencies=['dep-a'],
                                     entry_points={'metrics': {'scratch.beta': 'beta_metric.score:Beta'}},
                                     setuptools='''
                                         [tool.setuptools]
                                         packages = ["beta_metric"]
                                         '''),
        'beta_metric/__init__.py': 'from .score import Beta\n',
        'beta_metric/score.py': f'import dep_a\n\n\nclass Beta:\n    {API}\n',
        'notes.txt': 'A file of the project that no module is.\n',
    },
    # A plugin in a namespace package of its own; its requirement names no extra.
    'gamma-metric': {
        'pyproject.toml': _pyproject('gamma-metric', '0.3.0', dependencies=['dep-a'],
                                     entry_points={'metrics': {'scratch.gamma': 'gammans.metric:Gamma'}},
                                     setuptools='''
                                         [tool.setuptools.packages.find]
                                         include = ["gammans*"]
                                         namespaces = true
                                         '''),
        'gammans/metric/__init__.py': f'import dep_a\n\n\nclass Gamma:\n    {API}\n',
    },
    # dep-a requires dep-b where the marker is true, dep-c where it is false, and dep-d with its extra "fast".
    'dep-a': _dependency('a', dependencies=['dep-b; python_version >= "3"', 'dep-c; python_version < "3"', 'numpy'],
                         extras={'fast': ['dep-d']}, code='"""dep_a."""\nimport dep_b\n\nVALUE = "a"\n'),
    'dep-b': _dependency('b'),
    'dep-c': _dependency('c'),
    'dep-d': _dependency('d'),
    # Two distributions with files in one namespace package.
    'ns-plugin': {
        'pyproject.toml': _pyproject('ns-plugin', entry_points={'metrics': {'scratch.plug': 'sharedns.plug:Plug'}},
                                     setuptools='''
                                         [tool.setuptools.packages.find]
                                         include = ["sharedns*"]
                                         namespaces = true
                                         '''),
        'sharedns/plug/__init__.py': f'class Plug:\n    {API}\n',
    },
    'ns-other': {
        'pyproject.toml': _pyproject('ns-other', setuptools='''
                                         [tool.setuptools.packages.find]
                                         include = ["sharedns*"]
                                         namespaces = true
                                         '''),
        'sharedns/other/__init__.py': 'VALUE = 1\n',
    },
    # Imports of the host: the interface, then two modules a plugin may not import.
    'host-plugin': {
        'pyproject.toml': _pyproject('host-plugin', entry_points={'metrics': {'scratch.host': 'host_plugin:Host'}},
                                     setuptools='[tool.setuptools]\npy-modules = ["host_plugin"]\n'),
        'host_plugin.py': _module(f'''
            from eeglayoutlab import plugins
            from eeglayoutlab.core import jsmath
            import eeglayoutlab.plugins.testing


            class Host:
                {API}
            '''),
    },
    # exec and a loader (findings), and import_module called under the name an import gives it and by its own (whose
    # literal names are followed).
    'dyn-plugin': {
        'pyproject.toml': _pyproject('dyn-plugin', entry_points={'metrics': {'scratch.dyn': 'dyn_plugin:Dyn'}},
                                     setuptools='[tool.setuptools]\npy-modules = ["dyn_plugin"]\n'),
        'dyn_plugin.py': _module(f'''
            import importlib
            import importlib.util
            from importlib import import_module as load_named

            exec('VALUE = 1')
            first = load_named('dep_b')
            second = importlib.import_module('json')
            third = importlib.import_module('dep_c')
            SPEC = importlib.util.spec_from_file_location('scratch_spec', 'scratch_spec.py')


            class Dyn:
                {API}
            '''),
    },
    # What the reading cannot follow: a computed import, a star import of its own module, a relative import beyond
    # its package.
    'computed-plugin': {
        'pyproject.toml': _pyproject('computed-plugin',
                                     entry_points={'metrics': {'scratch.computed': 'computed_plugin:Cmp'}},
                                     setuptools='[tool.setuptools]\npackages = ["computed_plugin"]\n'),
        'computed_plugin/__init__.py': _module(f'''
            import importlib
            from .parts import *
            from .. import elsewhere

            NAME = 'json'
            module = importlib.import_module(NAME)


            class Cmp:
                {API}
            '''),
        'computed_plugin/parts.py': 'PART = 1\n',
    },
    # Imports of modules of other kinds: two owners, none, an egg without a file list (``LAYOUTS``).
    'stray-plugin': {
        'pyproject.toml': _pyproject('stray-plugin',
                                     entry_points={'metrics': {'scratch.stray': 'stray_plugin:Stray'}},
                                     setuptools='[tool.setuptools]\npy-modules = ["stray_plugin"]\n'),
        'stray_plugin.py': f'import twin\nimport loose\nimport eggdep\n\n\nclass Stray:\n    {API}\n',
    },
    # A plugin that keeps the resolver's rules and breaks the contract at run time (the audit).
    'leaky-plugin': {
        'pyproject.toml': _pyproject('leaky-plugin',
                                     entry_points={'metrics': {'scratch.leaky': 'leaky_plugin:Leaky'}},
                                     setuptools='''
                                         [tool.setuptools]
                                         packages = ["leaky_plugin"]

                                         [tool.setuptools.package-data]
                                         leaky_plugin = ["notes.txt"]
                                         '''),
        'leaky_plugin/__init__.py': _module(f'''
            import os
            import socket
            import subprocess
            import sys


            class Leaky:
                {API}

                def run(self):
                    with open(os.path.join(os.path.dirname(__file__), 'notes.txt'), encoding='utf-8') as stream:
                        stream.read()
                    subprocess.run([sys.executable, '-c', 'pass'], check=True)
                    os.environ['LEAKY_PLUGIN'] = '1'
                    socket.socket().close()
                    loader = getattr(sys.modules['importlib'], 'import_' + 'module')
                    return loader('dep' + '_d')
            '''),
        'leaky_plugin/notes.txt': 'Not a declared resource.\n',
    },
}

# The distributions installed in the editable environment: the dependencies' wheels and two editable plugins (the
# wheels' environment has every wheel).
DEPENDENCIES = ('dep-a', 'dep-b', 'dep-c', 'dep-d')
EDITABLE = ('alpha-noise', 'beta-metric')
# dep-b has a conda record of the environment's prefix, under conda's spelling of its name; where conda installed it
# (its INSTALLER says so), it enters as the record names it.
CONDA_RECORD = {'name': 'dep_b', 'version': '1.0', 'build': 'pyh_0'}


def _package(name: str, version: str = '1.0', *, files: dict[str, str], layout: str = '', **options) -> dict:
    return {'pyproject.toml': _pyproject(name, version, setuptools=layout, **options), **files}


# What ``Installs.mutable`` installs: a plugin whose identity must follow every change of what it runs (its own
# modules and resource, a parent package of its own above another distribution's module, a module reached by
# ``__import__``'s fromlist, a resource anchor, an optional import), and the distributions around it: an editable one
# with data and a compiled file beside a conda record of its name (dep-e, src layout), a wheel reinstalled at the same
# version (dep-f), a cycle that names an extra late (dep-f, dep-g, and dep-h by a finder), a distribution of the
# runtime (``tbb``) that requires one that is not (dep-k, flat layout), a package anchored by name (dep-i, installed
# by conda, as its INSTALLER says) and the other half of the plugin's parent package (dep-j).
DELTA_MODEL = _module(f'''
    from importlib import resources

    import dep_e
    import dep_f
    import tbb
    import deltaparent.child

    helpers = __import__('delta_noise', fromlist=['helpers']).helpers
    TABLES = resources.files('delta_noise.tables')
    OTHER = resources.files('dep_i')

    try:
        import delta_fast
    except ImportError:
        delta_fast = None

    RESOURCES = ('data/values.json',)


    class Delta:
        {API}


    class DeltaTwo:
        {API}
    ''')
MUTABLE: dict[str, dict[str, str]] = {
    'delta-noise': _package('delta-noise', '0.4.0', dependencies=['dep-e', 'dep-f', 'tbb', 'dep-i', 'dep-j'],
                            entry_points={'noise_models': {'scratch.delta': 'delta_noise.model:Delta'}},
                            layout='''
                                [tool.setuptools]
                                packages = ["delta_noise", "delta_noise.tables", "deltaparent"]

                                [tool.setuptools.package-data]
                                delta_noise = ["data/*.json"]
                                ''',
                            files={'delta_noise/__init__.py': '"""A scratch noise model, followed."""\n',
                                   'delta_noise/model.py': DELTA_MODEL,
                                   'delta_noise/helpers.py': 'FACTOR = 1\n',
                                   'delta_noise/tables/__init__.py': 'TABLE = 1\n',
                                   'delta_noise/data/values.json': '{"value": 1}\n',
                                   'deltaparent/__init__.py': 'PARENT = 1\n'}),
    'dep-e': _package('dep-e', files={'src/dep_e/__init__.py': 'VALUE = "e"\n', 'src/dep_e/data.bin': 'data\n',
                                      'src/dep_e/_fast.abi3.so': 'not really compiled\n'}),
    'dep-f': _dependency('f', dependencies=['dep-g'], extras={'more': ['dep-h']}),
    'dep-g': _dependency('g', dependencies=['dep-f[more]']),
    'dep-h': _dependency('h'),
    'tbb': {'pyproject.toml': _pyproject('tbb', dependencies=['dep-k'],
                                         setuptools='[tool.setuptools]\npy-modules = ["tbb"]\n'),
            'tbb.py': 'VALUE = "runtime"\n'},
    'dep-k': _package('dep-k', files={'dep_k/__init__.py': 'VALUE = "k"\n'},
                      layout='[tool.setuptools]\npackages = ["dep_k"]\n'),
    'dep-i': _package('dep-i', files={'dep_i/__init__.py': '', 'dep_i/table.txt': 'i\n'},
                      layout='[tool.setuptools]\npackages = ["dep_i"]\n'),
    'dep-j': _package('dep-j', files={'deltaparent/child.py': 'CHILD = 1\n'},
                      layout='[tool.setuptools]\npackages = ["deltaparent"]\n'),
}
# Of these, the editable ones (installed from copies of their projects in the test's directory); and dep-f again, at
# its version with other code (``Installs.dep_f_again`` builds its wheel).
MUTABLE_EDITABLE = ('dep-e', 'dep-h', 'dep-k')
DEP_F_AGAIN = _dependency('f', dependencies=['dep-g'], extras={'more': ['dep-h']},
                          code='"""dep_f, rebuilt."""\nVALUE = "f again"\n')


def _write(directory: Path, projects: dict[str, dict[str, str]]) -> None:
    for name, files in projects.items():
        for relative, text in files.items():
            path = directory / name / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')


def _installed_by_conda(site: Path, stem: str) -> None:
    """Says, in its ``INSTALLER``, that conda installed the distribution ``<stem>.dist-info`` of ``site``."""
    (site / f'{stem}.dist-info/INSTALLER').write_text('conda\n', encoding='utf-8')


def conda_record(env: Path, record: dict) -> None:
    """A conda record ``conda-meta/<name>-<version>-<build>.json`` of ``env``'s prefix."""
    records = env / 'conda-meta'
    records.mkdir(exist_ok=True)
    (records / f"{record['name']}-{record['version']}-{record['build']}.json").write_text(json.dumps(record),
                                                                                         encoding='utf-8')


def _site_packages(env: Path) -> Path:
    found = sorted(env.glob('lib/python3.*/site-packages'))
    assert len(found) == 1, found
    return found[0]


def _layouts(site: Path) -> None:
    """The layouts pip cannot make, written into the wheels' environment beside ``site``:

    - ``twin.py``, which the file lists of ``twin-one`` and ``twin-two`` both hold;
    - ``loose.py``, which no distribution owns;
    - ``eggdep.py`` beside ``eggdep-1.0.egg-info`` without a file list, in a directory of its own on the path;
    - ``legacy-plugin``, a plugin whose ``.egg-info`` has no file list, in another such directory.
    """
    (site / 'twin.py').write_text('VALUE = 2\n', encoding='utf-8')
    for name in ('twin_one', 'twin_two'):
        info = site / f'{name}-1.0.dist-info'
        info.mkdir()
        (info / 'METADATA').write_text(f'Metadata-Version: 2.1\nName: {name.replace("_", "-")}\nVersion: 1.0\n',
                                       encoding='utf-8')
        (info / 'RECORD').write_text(f'twin.py,,\n{info.name}/METADATA,,\n{info.name}/RECORD,,\n', encoding='utf-8')
    (site / 'loose.py').write_text('VALUE = 3\n', encoding='utf-8')
    tag = f'py{sys.version_info[0]}.{sys.version_info[1]}'
    eggs = site.parents[2] / 'egg-site'
    (eggs / f'eggdep-1.0-{tag}.egg-info').mkdir(parents=True)
    (eggs / f'eggdep-1.0-{tag}.egg-info/PKG-INFO').write_text('Metadata-Version: 1.1\nName: eggdep\nVersion: 1.0\n',
                                                               encoding='utf-8')
    (eggs / 'eggdep.py').write_text('VALUE = 4\n', encoding='utf-8')
    legacy = site.parents[2] / 'legacy-site'
    info = legacy / f'legacy_plugin-1.0-{tag}.egg-info'
    info.mkdir(parents=True)
    (info / 'PKG-INFO').write_text('Metadata-Version: 1.1\nName: legacy-plugin\nVersion: 1.0\n', encoding='utf-8')
    (info / 'entry_points.txt').write_text('[eeglayoutlab.metrics]\nscratch.legacy = legacy_plugin:Legacy\n',
                                           encoding='utf-8')
    (legacy / 'legacy_plugin.py').write_text(f'class Legacy:\n    {API}\n', encoding='utf-8')
    (site / 'layouts.pth').write_text(f'{eggs}\n{legacy}\n', encoding='utf-8')


class Installs:
    """The session's installs (above). ``resolve(env, queries)`` runs the resolver in ``env``; ``run(env, code)``
    runs ``code`` there."""

    def __init__(self, root: Path):
        self.root = root
        self.timings: dict[str, float] = {}
        self._check_tools()
        started = time.monotonic()
        self.tools = root / 'tools'
        self._python('-m', 'venv', str(self.tools))
        self.timings['tools'] = time.monotonic() - started
        self.projects = root / 'projects'
        _write(self.projects, {**PROJECTS, **MUTABLE})
        started = time.monotonic()
        self.wheels = self._build_wheels([*PROJECTS, *(name for name in MUTABLE if name not in MUTABLE_EDITABLE)])
        self.timings['wheels'] = time.monotonic() - started
        started = time.monotonic()
        self.wheels_env = self.environment('wheels-env')
        self.pip(self.wheels_env, 'install', '--no-index', '--no-deps', *(str(self.wheels[name]) for name in PROJECTS))
        _layouts(_site_packages(self.wheels_env))
        _installed_by_conda(_site_packages(self.wheels_env), 'dep_b-1.0')
        self.timings['wheels-env'] = time.monotonic() - started
        started = time.monotonic()
        self.editable_env = self.environment('editable-env')
        self.pip(self.editable_env, 'install', '--no-index', '--no-deps',
                 *(str(self.wheels[name]) for name in DEPENDENCIES))
        self.pip(self.editable_env, 'install', '--no-index', '--no-deps', '--no-build-isolation',
                 *(argument for name in EDITABLE for argument in ('-e', str(self.projects / name))))
        _installed_by_conda(_site_packages(self.editable_env), 'dep_b-1.0')
        self.timings['editable-env'] = time.monotonic() - started

    @staticmethod
    def _check_tools() -> None:
        missing = []
        for module, why in (('setuptools', 'builds the scratch plugins (the dev extra pins it)'),
                            ('packaging', 'reads requirements and markers (a dependency of eeglayoutlab)'),
                            ('ensurepip', 'gives pip to a new virtual environment, offline'),
                            ('venv', 'makes the scratch environments')):
            try:
                __import__(module)
            except ImportError:
                missing.append(f'{module}, which {why}')
        if missing:
            pytest.fail(f'{sys.executable} lacks ' + '; '.join(missing) + ": install eeglayoutlab with '.[dev]'",
                        pytrace=False)

    @staticmethod
    def _environment(bytecode: bool = False) -> dict[str, str]:
        environment = {key: value for key, value in os.environ.items()
                       if key not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'PYTHONSTARTUP',
                                      'PYTHONDONTWRITEBYTECODE', 'PYTHONPYCACHEPREFIX')
                       and not key.startswith(('PIP_', 'EEGLAYOUTLAB_CODE_TREE'))}
        environment.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INPUT='1', PIP_DISABLE_PIP_VERSION_CHECK='1',
                           PYTHONNOUSERSITE='1')
        if not bytecode:
            environment['PYTHONDONTWRITEBYTECODE'] = '1'
        return environment

    def _python(self, *arguments: str, python: Optional[str] = None, cwd: Optional[Path] = None,
                bytecode: bool = False) -> subprocess.CompletedProcess:
        done = subprocess.run([python or sys.executable, *arguments], capture_output=True, text=True,
                              cwd=cwd or self.root, env=self._environment(bytecode), timeout=600)
        if done.returncode != 0:
            pytest.fail(f'{" ".join(arguments[:4])} failed ({done.returncode}):\n{done.stdout[-3000:]}\n'
                        f'{done.stderr[-3000:]}', pytrace=False)
        return done

    def pip(self, env: Path, *arguments: str) -> subprocess.CompletedProcess:
        return self._python('-m', 'pip', '--no-cache-dir', '--python', str(env / 'bin/python'), *arguments,
                            python=str(self.tools / 'bin/python'))

    def environment(self, name: str, root: Optional[Path] = None) -> Path:
        """A new environment ``name`` (under ``root``, the session's directory by default) that sees this
        interpreter's site-packages after its own."""
        env = (root or self.root) / name
        self._python('-m', 'venv', '--without-pip', str(env))
        inherited = []
        for entry in [*sys.path, str(HOST_DIRECTORY)]:
            if (os.path.basename(entry) in ('site-packages', 'dist-packages') or entry == str(HOST_DIRECTORY)) \
                    and os.path.isdir(entry) and os.path.realpath(entry) not in inherited:
                inherited.append(os.path.realpath(entry))
        # A line of a .pth file that starts with "import" runs; addsitedir reads the .pth files of each directory too.
        (_site_packages(env) / '_inherit_test_interpreter.pth').write_text(
            ''.join(f'import site; site.addsitedir({entry!r})\n' for entry in inherited), encoding='utf-8')
        conda_record(env, CONDA_RECORD)
        return env

    def _build_wheels(self, names: Iterable[str], projects: Optional[Path] = None,
                      wheels: Optional[Path] = None) -> dict[str, Path]:
        """Builds the wheels of the projects ``names`` (of ``projects``) into ``wheels``, from copies."""
        projects, wheels = projects or self.projects, wheels or self.root / 'wheels'
        build = wheels.parent / f'build-{wheels.name}'
        names = list(names)
        for name in names:
            shutil.copytree(projects / name, build / name)
        env = self.root / 'build-env'
        if not env.exists():
            self.environment('build-env')
        self.pip(env, 'wheel', '--no-index', '--no-deps', '--no-build-isolation', '-w', str(wheels),
                 *(str(build / name) for name in names))
        found = {}
        for name in names:
            matches = sorted(wheels.glob(f'{name.replace("-", "_")}-*.whl'))
            assert len(matches) == 1, (name, matches)
            found[name] = matches[0]
        return found

    def mutable(self, root: Path) -> tuple[Path, Path]:
        """``(env, sources)``: a new environment under ``root`` with ``MUTABLE`` installed, its editable projects
        copied to ``sources`` first; dep-i installed by conda (its INSTALLER, and a record ``dep_i-1.0-pyh_1``), and
        the editable dep-e said to be too (its INSTALLER, and ``dep_e-1.0-py_0``), which must not stand for it."""
        sources = root / 'sources'
        for name in MUTABLE_EDITABLE:
            shutil.copytree(self.projects / name, sources / name)
        env = self.environment('mutable-env', root)
        self.pip(env, 'install', '--no-index', '--no-deps',
                 *(str(self.wheels[name]) for name in MUTABLE if name not in MUTABLE_EDITABLE))
        self.pip(env, 'install', '--no-index', '--no-deps', '--no-build-isolation',
                 *(argument for name in MUTABLE_EDITABLE for argument in ('-e', str(sources / name))))
        for stem in ('dep_i-1.0', 'dep_e-1.0'):
            _installed_by_conda(_site_packages(env), stem)
        conda_record(env, {'name': 'dep_i', 'version': '1.0', 'build': 'pyh_1'})
        conda_record(env, {'name': 'dep_e', 'version': '1.0', 'build': 'py_0'})
        return env, sources

    def dep_f_again(self, root: Path) -> Path:
        """The wheel of dep-f at its version with other code (``DEP_F_AGAIN``), built under ``root``."""
        _write(root / 'projects', {'dep-f': DEP_F_AGAIN})
        return self._build_wheels(['dep-f'], root / 'projects', root / 'wheels')['dep-f']

    def run(self, env: Path, code: str, *arguments: str, bytecode: bool = False) -> str:
        """Runs ``code`` in ``env`` as ``-I -B``; with ``bytecode``, as ``-I``, writing bytecode as it may, under a
        ``pycache_prefix`` of the session's directory (``-X``, which ``-I`` keeps; none beside the checkout's
        sources)."""
        flags = ('-X', f'pycache_prefix={self.root / "pycache"}') if bytecode else ('-B',)
        return self._python('-I', *flags, '-c', code, *arguments, python=str(env / 'bin/python'),
                            bytecode=bytecode).stdout

    def resolve(self, env: Path, queries: Iterable[tuple[str, str, str]]) -> dict[str, dict]:
        """``{"<distribution> <group> <name>": Resolution.document()}`` of each query, read in ``env``."""
        output = self.run(env, RESOLVE, json.dumps(list(queries)))
        return json.loads(output.strip().splitlines()[-1])


RESOLVE = '''
import json, sys
from eeglayoutlab.adapters.extensions import resolver
environment = resolver.Environment()
documents = {}
for distribution, group, name in json.loads(sys.argv[1]):
    documents[f'{distribution} {group} {name}'] = resolver.resolve(distribution, group, name,
                                                                   environment=environment).document()
print(json.dumps(documents))
'''

# Every plugin of the wheels' environment, and the two editable ones.
QUERIES = (('alpha-noise', 'noise_models', 'scratch.alpha'), ('beta-metric', 'metrics', 'scratch.beta'),
           ('gamma-metric', 'metrics', 'scratch.gamma'), ('ns-plugin', 'metrics', 'scratch.plug'),
           ('host-plugin', 'metrics', 'scratch.host'), ('dyn-plugin', 'metrics', 'scratch.dyn'),
           ('computed-plugin', 'metrics', 'scratch.computed'), ('stray-plugin', 'metrics', 'scratch.stray'),
           ('leaky-plugin', 'metrics', 'scratch.leaky'), ('legacy-plugin', 'metrics', 'scratch.legacy'),
           ('alpha-noise', 'metrics', 'scratch.alpha'), ('no-such-plugin', 'metrics', 'scratch.none'))
EDITABLE_QUERIES = (('alpha-noise', 'noise_models', 'scratch.alpha'), ('beta-metric', 'metrics', 'scratch.beta'))
ALPHA, BETA = (' '.join(query) for query in EDITABLE_QUERIES)
