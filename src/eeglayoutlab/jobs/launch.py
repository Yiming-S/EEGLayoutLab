"""How a worker process is started (phase 4 plan, slice 3).

A worker is named by its file relative to the scientific root R. Its cache key hashes that file as a module of the
worker's import closure, under the module's name (phase 4 plan, slice 5). Until 1.0 the workers were scripts, ``python -u R/scripts/<name>.py``. They are modules of
``eeglayoutlab.workers`` now, and a file under ``R/src`` is started as its module:

    python -u -m eeglayoutlab.workers.<name>        with R/src first on PYTHONPATH

Since phase 4, slice 13 the directory put first is the code tree C of the root (``adapters.resources.code_tree``):
``R/src`` when R holds the package, as a checkout does, else the directory of the package the service imported. It is
put on the import path because the interpreter that computes is not the one that serves: in a checkout it is the
managed runtime, which does not have this package installed. A ``site-packages`` or ``dist-packages`` directory is
not put there: the directory first would put every distribution in it before the standard library and before the
computing interpreter's own numpy. In the installed form, whose root is the package's resources and whose code tree
is the installed package (phase 4, slice 13, step 4), a worker therefore starts through ``LOADER``:

    python -u -c LOADER eeglayoutlab.workers.<name>

which imports ``eeglayoutlab`` alone from C and runs the worker as ``-m`` does, so the environment's interpreter, a
managed one and one that ``EEG_COMPUTE_PYTHON`` names (a SimNIBS interpreter, say) all run the package the key
names, as ``R/src`` first on the path let them in 0.x. The service names C and R to the worker (``EEGLAYOUTLAB_CODE_TREE``, ``EEGLAYOUTLAB_ROOT``); a worker that
imported the package from elsewhere stops (``eeglayoutlab.workers``), and the worker computes on R
(``adapters.paths.PROJECT_ROOT``). Two more variables make the start what a script's was:

- ``PYTHONSAFEPATH=1``: ``python -m`` would otherwise put the working directory before ``R/src``, and a start is not
  always made in R (the history export runs where the service was started). With it the import path begins at
  ``R/src`` whatever the working directory, so the module that runs is the file under R that the key hashes, in both
  forms, and nothing beside it in that directory can stand in for a module it imports.
- ``PYTHONDONTWRITEBYTECODE=1``: the interpreter compiles the package and the worker before the worker's own first
  line can say ``sys.dont_write_bytecode``, as a script's first line did. R stays free of bytecode, which the
  runtime inspector watches.

Any other file is started as a script, ``python -u R/<file>``, with the environment unchanged. That is how the Node
host started every worker, and the comparisons with its recorded answers still run so
(``tests/service/key_parity_support.frozen_node_rules``).
"""
from __future__ import annotations

import os
from typing import Callable, Mapping, Optional

from ..adapters import resources
from . import nodepath

__all__ = ['SOURCE', 'WORKERS', 'MODULE_ENV', 'CODE_TREE_ENVIRONMENT', 'ROOT_ENVIRONMENT', 'EXTENSIONS_ENVIRONMENT',
           'LOADER', 'worker', 'module', 'code_tree', 'installed_tree', 'path', 'target', 'environment']

SOURCE = 'src'
WORKERS = SOURCE + '/eeglayoutlab/workers/'
# What a module start adds to the environment beside ``PYTHONPATH`` (the module docstring says why).
MODULE_ENV = {'PYTHONSAFEPATH': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
# What it names to the worker: the code tree it must run from, which ``eeglayoutlab.workers`` checks, and the root,
# which ``adapters.paths`` reads (the same names there; the task system imports no module a worker runs).
CODE_TREE_ENVIRONMENT = 'EEGLAYOUTLAB_CODE_TREE'
ROOT_ENVIRONMENT = 'EEGLAYOUTLAB_ROOT'
# The plugins a job may load (plan 0006): only the service names them, for the job it starts, so a value inherited from
# the service's own environment never reaches a worker (design 0006, section 3).
EXTENSIONS_ENVIRONMENT = 'EEGLAYOUTLAB_EXTENSIONS'
# How a module starts when C is a ``site-packages`` or ``dist-packages`` directory (the module docstring): the
# package ``eeglayoutlab`` alone is imported from the C the service names, then the module given as the first argument
# runs as ``python -m`` runs it (``runpy.run_module`` with ``alter_sys``: ``__main__``, ``sys.argv[0]`` its file).
LOADER = ('import importlib.util, os, runpy, sys\n'
          "package = os.path.join(os.environ['EEGLAYOUTLAB_CODE_TREE'], 'eeglayoutlab')\n"
          "spec = importlib.util.spec_from_file_location('eeglayoutlab', os.path.join(package, '__init__.py'),\n"
          '                                              submodule_search_locations=[package])\n'
          "sys.modules['eeglayoutlab'] = importlib.util.module_from_spec(spec)\n"
          "spec.loader.exec_module(sys.modules['eeglayoutlab'])\n"
          "runpy.run_module(sys.argv.pop(1), run_name='__main__', alter_sys=True)\n")


def worker(name: str) -> str:
    """The file of the worker ``name``, relative to the root."""
    return f'{WORKERS}{name}.py'


def module(script: str) -> Optional[str]:
    """The module a root-relative file under ``src/`` is, else ``None`` (a script)."""
    prefix = SOURCE + '/'
    if not script.startswith(prefix) or not script.endswith('.py'):
        return None
    return script[len(prefix):-len('.py')].replace('/', '.')


def code_tree(root: str) -> str:
    """The code tree C of ``root`` (``adapters.resources.code_tree``)."""
    return resources.code_tree(nodepath.resolve(root))


def installed_tree(source: str) -> bool:
    """Whether the code tree ``source`` is an environment's ``site-packages`` or ``dist-packages`` directory, which is
    never put on a worker's import path (the module docstring)."""
    return os.path.basename(source) in ('site-packages', 'dist-packages')


def path(root: str, script: str) -> str:
    """The file of ``script``: a module's in the code tree C of ``root``, a script's under ``root``."""
    if module(script) is None:
        return nodepath.join(root, script)
    return nodepath.join(code_tree(root), script[len(SOURCE) + 1:])


def target(root: str, script: str, path: Callable[[str, str], str] = nodepath.join) -> list[str]:
    """What follows the interpreter's own options: ``-m <module>`` for a module, ``-c LOADER <module>`` when the code
    tree is an environment's ``site-packages`` (the installed form), else the script's path under ``root``
    (``path(root, script)``; a caller that resolved the path as a script keeps doing so)."""
    name = module(script)
    if name is None:
        return [path(root, script)]
    return ['-c', LOADER, name] if installed_tree(code_tree(root)) else ['-m', name]


def environment(root: str, script: str, env: Mapping[str, str]) -> dict[str, str]:
    """``env`` for the worker ``script``: for a module, with the code tree C first on ``PYTHONPATH`` (not a
    ``site-packages`` or ``dist-packages`` directory), C and the root named, the working directory off the import
    path and no bytecode written (``MODULE_ENV``); for a script, as it is."""
    out = dict(env)
    if module(script) is not None:
        source = code_tree(root)
        if not installed_tree(source):
            inherited = out.get('PYTHONPATH')
            out['PYTHONPATH'] = f'{source}{os.pathsep}{inherited}' if inherited else source
        out[CODE_TREE_ENVIRONMENT] = source
        out[ROOT_ENVIRONMENT] = nodepath.resolve(root)
        out.update(MODULE_ENV)
    # Where the data packages are that the root does not hold (phase 4, slice 9): the worker reads each in its
    # installed directory (``eeglayoutlab.adapters.data_files``). A root that holds its data gives none.
    from . import data_packages  # here: data_packages imports the identity, which imports this module

    packages = data_packages.locations(root).worker_packages()
    if packages:
        out[data_packages.WORKER_ENVIRONMENT] = data_packages.worker_environment(packages)
    else:
        out.pop(data_packages.WORKER_ENVIRONMENT, None)
    for name in (data_packages.RESULTS_ENVIRONMENT, data_packages.CACHE_ENVIRONMENT, EXTENSIONS_ENVIRONMENT):
        out.pop(name, None)
    out.update(data_directories(root))
    return out


def data_directories(root: str) -> dict[str, str]:
    """The variables that tell a worker of root ``root`` where the records and the caches are (phase 4, slice 11):
    a worker that reads a record (signal simulation, a saved coordinate evaluation) finds it by kind and key there,
    and keeps its caches (the native fields, the bank's mapped copy) in the other. None under the Node host's layout,
    which kept both under the root."""
    from . import data_packages
    from .records import LAYOUT, RecordStore

    if LAYOUT.in_root:
        return {}
    root = nodepath.resolve(root)
    return {data_packages.RESULTS_ENVIRONMENT: RecordStore(root).root,
            data_packages.CACHE_ENVIRONMENT: nodepath.resolve(LAYOUT.cache_directory(root))}
