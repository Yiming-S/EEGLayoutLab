"""How a worker process is started (phase 4 plan, slice 3).

A worker is named by its file relative to the scientific root R. Its cache key hashes that file as a module of the
worker's import closure, under the module's name (phase 4 plan, slice 5). Until 1.0 the workers were scripts, ``python -u R/scripts/<name>.py``. They are modules of
``eeglayoutlab.workers`` now, and a file under ``R/src`` is started as its module:

    python -u -m eeglayoutlab.workers.<name>        with R/src first on PYTHONPATH

``R/src`` is put on the import path because the interpreter that computes is not the one that serves: in a checkout
it is the managed runtime, which does not have this package installed, and in the installed form the science a
key hashes is the copy under ``R/src`` (design 0002). Two more variables make the start what a script's was:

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

from . import nodepath

__all__ = ['SOURCE', 'WORKERS', 'MODULE_ENV', 'worker', 'module', 'target', 'environment']

SOURCE = 'src'
WORKERS = SOURCE + '/eeglayoutlab/workers/'
# What a module start adds to the environment beside ``PYTHONPATH`` (the module docstring says why).
MODULE_ENV = {'PYTHONSAFEPATH': '1', 'PYTHONDONTWRITEBYTECODE': '1'}


def worker(name: str) -> str:
    """The file of the worker ``name``, relative to the root."""
    return f'{WORKERS}{name}.py'


def module(script: str) -> Optional[str]:
    """The module a root-relative file under ``src/`` is, else ``None`` (a script)."""
    prefix = SOURCE + '/'
    if not script.startswith(prefix) or not script.endswith('.py'):
        return None
    return script[len(prefix):-len('.py')].replace('/', '.')


def target(root: str, script: str, path: Callable[[str, str], str] = nodepath.join) -> list[str]:
    """What follows the interpreter's own options: ``-m <module>`` for a module, else the script's path under
    ``root`` (``path(root, script)``; a caller that resolved the path as a script keeps doing so)."""
    name = module(script)
    return ['-m', name] if name is not None else [path(root, script)]


def environment(root: str, script: str, env: Mapping[str, str]) -> dict[str, str]:
    """``env`` for the worker ``script``: for a module, with ``R/src`` first on ``PYTHONPATH``, the working
    directory off the import path and no bytecode written (``MODULE_ENV``); for a script, as it is."""
    out = dict(env)
    if module(script) is not None:
        source = nodepath.resolve(root, SOURCE)
        inherited = out.get('PYTHONPATH')
        out['PYTHONPATH'] = f'{source}{os.pathsep}{inherited}' if inherited else source
        out.update(MODULE_ENV)
    # Where the data packages are that the root does not hold (phase 4, slice 9): the worker reads each in its
    # installed directory (``eeglayoutlab.adapters.data_files``). A root that holds its data gives none.
    from . import data_packages  # here: data_packages imports the identity, which imports this module

    packages = data_packages.locations(root).worker_packages()
    if packages:
        out[data_packages.WORKER_ENVIRONMENT] = data_packages.worker_environment(packages)
    else:
        out.pop(data_packages.WORKER_ENVIRONMENT, None)
    for name in (data_packages.RESULTS_ENVIRONMENT, data_packages.CACHE_ENVIRONMENT):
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
