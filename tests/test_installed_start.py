"""How a worker of an installed package starts, and where the service and the worker find the package (phase 4,
slice 13, the review of the slice).

In the installed form the code tree C is the environment's ``site-packages``, which is never put on a worker's import
path. A worker starts through ``jobs.launch.LOADER``, which imports ``eeglayoutlab`` alone from C, so an interpreter
that has no package of its own (one that ``EEG_COMPUTE_PYTHON`` names) runs it. And the service, the worker's check
(``eeglayoutlab.workers``) and ``runtime.package_root`` find C by the same rule, the real path of the package's
directory, also where an installer links each file of the package instead of copying it.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from eeglayoutlab.adapters import resources
from eeglayoutlab.jobs import launch

SOURCE = Path(__file__).resolve().parents[1] / 'src/eeglayoutlab'
PROBE = '''import json, sys
print(json.dumps({'file': __file__, 'name': __name__, 'argv': sys.argv,
                  'package': sys.modules['eeglayoutlab'].__file__, 'numpy': 'numpy' in sys.modules}))
'''


def _environment(tree: Path) -> dict[str, str]:
    """A worker's environment as ``launch.environment`` gives it for the code tree ``tree``, without what the parent
    process had on its import path."""
    env = {name: value for name, value in os.environ.items() if name != 'PYTHONPATH'}
    return {**env, **launch.MODULE_ENV, launch.CODE_TREE_ENVIRONMENT: str(tree)}


def _site_packages(tmp_path: Path) -> Path:
    """A ``site-packages`` holding the package's own ``__init__.py`` and ``workers/__init__.py`` (the check) and a
    module ``workers/probe.py`` that prints where it runs from."""
    site = tmp_path / 'env/lib/python3/site-packages'
    (site / 'eeglayoutlab/workers').mkdir(parents=True)
    shutil.copyfile(SOURCE / '__init__.py', site / 'eeglayoutlab/__init__.py')
    shutil.copyfile(SOURCE / 'workers/__init__.py', site / 'eeglayoutlab/workers/__init__.py')
    (site / 'eeglayoutlab/workers/probe.py').write_text(PROBE, encoding='utf-8')
    return site


def test_the_installed_form_starts_a_worker_through_the_loader(tmp_path, monkeypatch):
    """With C a ``site-packages`` (the installed form) a worker starts as ``-c LOADER <module>``, with C named and
    not on its import path; elsewhere as ``-m <module>`` with C first on it."""
    site = _site_packages(tmp_path)
    root = tmp_path / 'resources'
    root.mkdir()
    worker = launch.worker('eeg_data')
    monkeypatch.setattr(resources, '_PACKAGE_TREE', site)
    assert launch.code_tree(str(root)) == str(site) and launch.installed_tree(str(site))
    assert launch.target(str(root), worker) == ['-c', launch.LOADER, 'eeglayoutlab.workers.eeg_data']
    env = launch.environment(str(root), worker, {'PYTHONPATH': '/elsewhere'})
    assert env['PYTHONPATH'] == '/elsewhere' and env[launch.CODE_TREE_ENVIRONMENT] == str(site)
    tree = tmp_path / 'src'
    monkeypatch.setattr(resources, '_PACKAGE_TREE', tree)
    assert launch.target(str(root), worker) == ['-m', 'eeglayoutlab.workers.eeg_data']
    assert launch.environment(str(root), worker, {})['PYTHONPATH'] == str(tree)


def test_the_loader_runs_a_module_of_the_package_under_an_interpreter_without_it(tmp_path):
    """Under an interpreter whose own import path has no ``eeglayoutlab`` and no numpy (``-S``: no site-packages),
    the loader imports the package from the C the service names and runs the module as ``-m`` would: ``__main__``,
    ``sys.argv[0]`` its file, its arguments after it; nothing else of C is imported. A C other than the one the
    package is in stops the worker at the package's check, before it computes."""
    site = _site_packages(tmp_path)
    started = subprocess.run([sys.executable, '-S', '-u', '-c', launch.LOADER, 'eeglayoutlab.workers.probe', 'a', 'b'],
                             cwd=tmp_path, env=_environment(site), capture_output=True, text=True, check=True)
    ran = json.loads(started.stdout)
    probe = str(site / 'eeglayoutlab/workers/probe.py')
    assert ran == {'file': probe, 'name': '__main__', 'argv': [probe, 'a', 'b'],
                   'package': str(site / 'eeglayoutlab/__init__.py'), 'numpy': False}
    other = tmp_path / 'other'
    other.mkdir()
    shutil.copytree(site / 'eeglayoutlab', other / 'eeglayoutlab')
    env = {**_environment(other), launch.CODE_TREE_ENVIRONMENT: str(site)}
    stopped = subprocess.run([sys.executable, '-S', '-u', '-c', launch.LOADER.replace(
        "os.environ['EEGLAYOUTLAB_CODE_TREE']", repr(str(other))), 'eeglayoutlab.workers.probe'],
        cwd=tmp_path, env=env, capture_output=True, text=True)
    assert stopped.returncode == 1 and str(site) in stopped.stderr and not stopped.stdout


def test_the_service_and_the_worker_find_a_linked_package_in_the_same_tree(tmp_path):
    """An installer may link each file of the package to its cache (conda with ``always_softlink``) and make the
    directories real. The service's code tree (``adapters.resources``), the root of the installed form
    (``runtime.package_root``) and the worker's check then all name the environment's directory, not the cache's:
    a worker started with the C the service names runs."""
    cache = tmp_path / 'pkgs/eeglayoutlab/site-packages'
    shutil.copytree(SOURCE, cache / 'eeglayoutlab', ignore=shutil.ignore_patterns('__pycache__'))
    site = tmp_path / 'env/lib/python3/site-packages'
    for file in sorted((cache / 'eeglayoutlab').rglob('*')):
        if file.is_file():
            link = site / file.relative_to(cache)
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(file)
    found = subprocess.run([sys.executable, '-S', '-c', (
        'import json, sys; sys.path.insert(0, sys.argv[1])\n'
        'from eeglayoutlab.adapters import resources\n'
        'from eeglayoutlab.jobs import runtime\n'
        'print(json.dumps([resources.code_tree(None), runtime.package_root()]))'), str(site)],
        cwd=tmp_path, env=_environment(tmp_path), capture_output=True, text=True, check=True)
    real = os.path.realpath(site)
    assert json.loads(found.stdout) == [real, os.path.join(real, resources.DIRECTORY)]
    started = subprocess.run([sys.executable, '-S', '-u', '-c', launch.LOADER, 'eeglayoutlab.adapters.resources',
                              '--help'], cwd=tmp_path, env=_environment(Path(real)), capture_output=True, text=True)
    assert started.returncode == 0 and 'usage' in started.stdout, started.stderr
    checked = subprocess.run([sys.executable, '-S', '-c', 'import sys; sys.path.insert(0, sys.argv[1]); '
                              'import eeglayoutlab.workers', str(site)],
                             cwd=tmp_path, env=_environment(Path(real)), capture_output=True, text=True)
    assert checked.returncode == 0, checked.stderr
