"""What a dependency imports of its own accord is not the plugin's (``resolver.audited``, "A dependency's own
import"): a module that a distribution the plugin may run, or one of the runtime's, imports itself, and that no
requirement names, does not make the plugin ``origin``; what the plugin's own code imports that its identity does not
name still does.

Each case runs in a fresh interpreter (what is imported first decides what an audit sees) that has the scratch
distributions on its path, once through the probe's ``loading`` and once through ``running.in_process``, the load of
the Python interface and of the workers.

- ``dep-lib`` tries ``import opt_extra`` (a package of ``opt-extra``, which imports a module of its own) and
  imports ``opt_late`` (of ``opt-late``) through ``importlib.import_module``; no requirement names either
  distribution. A plugin that requires and imports ``dep-lib`` is loaded, and its entry names ``dep-lib`` alone.
- A plugin whose own code imports ``opt_extra`` where the resolver does not read it (``exec``, or through the
  standard library's ``pkgutil.resolve_name``), before its dependency does, is ``origin``, as before.
- A module of the plugin's own distribution that its code does not import is ``origin`` whoever imports it, a
  dependency included, as before.
- In an environment that has scipy and charset-normalizer (the macOS managed runtime), a plugin that imports
  ``scipy.stats`` is loaded: numpy, which scipy brings whole, tries ``import charset_normalizer``.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from .install_support import HOST_DIRECTORY
from .probe_support import distribution, plugin

LOAD = '''
import json, os, sys
site, how, name, entry = sys.argv[1:5]
sys.path.insert(0, site)
from eeglayoutlab.adapters.extensions import resolver, running
from eeglayoutlab.workers import extension_probe
found = resolver.Environment().first[name]
location = os.path.realpath(found.metadata)
if how == 'probe':
    extension_probe._CHANNEL = os.open(os.devnull, os.O_WRONLY)
    answer = extension_probe.loading(name, 'metrics', entry, found.version, location, None)
    given = {'status': answer['status'], 'reason': answer.get('reason'), 'message': answer.get('message'),
             'distributions': sorted((answer.get('entry') or {}).get('distributions', {})),
             'modules': [module for module, _ in answer.get('modules', ())]}
else:
    try:
        held = running.in_process('metrics', entry, name, found.version, location, None)
        given = {'status': 'ready', 'reason': None, 'distributions': sorted(held.entry['distributions']),
                 'modules': [module for module, _ in held._loaded.modules]}
    except running.LoadRefusal as error:
        given = {'status': error.status, 'reason': error.reason}
sys.__stdout__.write(json.dumps(given) + '\\n')
'''
HOW = ('probe', 'process')


def _metric(site: Path, name: str, before: str, *, requires=(), files=None) -> None:
    module = name.replace('-', '_')
    entry = f'scratch.{module.replace("_", "")}'
    distribution(site, name, files={f'{module}.py': plugin(entry, 'metrics', before=before), **(files or {})},
                 points={'metrics': {entry: f'{module}:Plugin'}}, requires=requires)


@pytest.fixture(scope='module')
def site(tmp_path_factory) -> Path:
    site = tmp_path_factory.mktemp('dependency-imports') / 'site'
    site.mkdir()
    distribution(site, 'opt-extra', files={'opt_extra/__init__.py': 'from . import inner\n',
                                           'opt_extra/inner.py': 'VALUE = 1\n'})
    distribution(site, 'opt-late', files={'opt_late.py': 'VALUE = 2\n'})
    distribution(site, 'dep-lib', files={'dep_lib.py': (
        'import importlib\n'
        'try:\n    import opt_extra\nexcept ImportError:\n    opt_extra = None\n'
        "opt_late = importlib.import_module('opt_late')\n")})
    distribution(site, 'dep-back', files={'dep_back.py': 'import own_hidden\n'})
    _metric(site, 'uses-dep', 'import dep_lib', requires=['dep-lib'])
    _metric(site, 'exec-own', "exec('import opt_extra')\nimport dep_lib", requires=['dep-lib'])
    _metric(site, 'stdlib-own', "import pkgutil\npkgutil.resolve_name('opt_extra')\nimport dep_lib",
            requires=['dep-lib'])
    _metric(site, 'own-plugin', 'import dep_back', requires=['dep-back'], files={'own_hidden.py': 'VALUE = 3\n'})
    _metric(site, 'uses-scipy', 'import scipy.stats')
    return site


def _load(site: Path, how: str, name: str) -> dict:
    env = {**os.environ, 'PYTHONPATH': str(HOST_DIRECTORY), 'PYTHONDONTWRITEBYTECODE': '1'}
    entry = f'scratch.{name.replace("-", "")}'
    done = subprocess.run([sys.executable, '-c', LOAD, str(site), how, name, entry], env=env, capture_output=True,
                          text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize('how', HOW)
def test_what_a_dependency_imports_itself_is_not_the_plugins(site, how):
    given = _load(site, how, 'uses-dep')
    assert (given['status'], given['reason']) == ('ready', None), given
    # The modules were loaded in the plugin's block, and the entry names the required distribution alone.
    assert {'dep_lib', 'opt_extra', 'opt_extra.inner', 'opt_late'} <= set(given['modules'])
    assert given['distributions'] == ['dep-lib']


@pytest.mark.parametrize('how', HOW)
@pytest.mark.parametrize('name', ['exec-own', 'stdlib-own'])
def test_what_the_plugins_own_code_imports_outside_its_identity_is_still_origin(site, how, name):
    given = _load(site, how, name)
    assert (given['status'], given['reason']) == ('refused', 'origin'), given
    if how == 'probe':
        assert 'opt_extra, a module of opt-extra, which its identity does not name' in given['message']
        assert 'opt_late' not in given['message']  # the dependency's own, though loaded in the same block


@pytest.mark.parametrize('how', HOW)
def test_a_module_of_the_plugin_that_its_code_does_not_import_is_still_origin_when_a_dependency_imports_it(site, how):
    given = _load(site, how, 'own-plugin')
    assert (given['status'], given['reason']) == ('refused', 'origin'), given
    if how == 'probe':
        assert 'own_hidden, a module of the plugin that its code does not import' in given['message']


@pytest.mark.parametrize('how', HOW)
def test_a_plugin_that_imports_scipy_is_loaded_where_numpy_finds_charset_normalizer(site, how):
    if importlib.util.find_spec('scipy') is None or importlib.util.find_spec('charset_normalizer') is None:
        pytest.skip('scipy and charset-normalizer are not both installed here')
    given = _load(site, how, 'uses-scipy')
    assert (given['status'], given['reason']) == ('ready', None), given
    assert 'charset_normalizer' in given['modules'] and given['distributions'] == []
