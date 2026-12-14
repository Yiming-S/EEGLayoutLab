"""Importing the science changes nothing in the process (phase 4 plan, slice 4).

Until phase 4 ``eeglayoutlab.workflows.design_evaluation`` set four thread variables and
``sys.dont_write_bytecode`` when it was imported, and it and the reception forward provider set the variables again
inside two functions. A process that imported the science to call it, a test or a caller of the Python interface,
got one thread for every library it loaded afterwards. Of the processes this package starts, the workers set
them (``eeglayoutlab.workers``, tests/test_workers.py), and the scripts of ``scripts/`` that need them set their
own; the science sets nothing:

- a fresh process imports every module of the science packages, one by one, and its environment,
  ``sys.dont_write_bytecode``, import path, working directory and thread-pool limits after each import are what
  they were before, apart from what the third-party libraries those modules load do on their own (a control process
  imports the same libraries and nothing of this project);
- no module of the science packages changes the environment, the bytecode flag or the working directory, at import
  or in a function, however it spells it (read statically: any store or mutating call on something named
  ``environ``, any mention of ``dont_write_bytecode`` outside a read, an alias of either), and none imports a
  worker, by an absolute or a relative import.

The public module of plugins and its kit (``eeglayoutlab.plugins``, plan 0006, slice 1) are held to the same rules:
a plugin's author imports them in a worker, in a probe or in the caller's process of the Python interface.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
# The science: the packages of ``eeglayoutlab`` that ``compact_eeg`` moved into (phase 4, slices 6 and 7).
SCIENCE = ('eeglayoutlab/core', 'eeglayoutlab/workflows', 'eeglayoutlab/adapters', 'eeglayoutlab/forward')
# The public module of plugins, read with the science.
PLUGINS = ('eeglayoutlab/plugins',)
THREADS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS')
NUMERICAL = pytest.mark.skipif(any(importlib.util.find_spec(name) is None for name in ('numpy', 'scipy', 'threadpoolctl')),
                               reason='the science imports numpy, SciPy and threadpoolctl')


def science_files() -> list[Path]:
    return sorted(path for package in (*SCIENCE, *PLUGINS) for path in (SRC / package).rglob('*.py'))


def module_name(path: Path) -> str:
    return '.'.join(path.relative_to(SRC).with_suffix('').parts).removesuffix('.__init__')


STATE = '''
import importlib, json, os, sys


def pools():
    """The thread pools loaded so far and their limits (nothing is imported to find out)."""
    module = sys.modules.get('threadpoolctl')
    if module is None:
        return None
    return sorted((pool['user_api'], pool['internal_api'], pool['num_threads']) for pool in module.threadpool_info())


def state():
    return {'env': dict(os.environ), 'bytecode': sys.dont_write_bytecode, 'path': list(sys.path), 'cwd': os.getcwd(),
            'pools': pools()}


def ours(name):
    return name.split('.')[0] in ('compact_eeg', 'eeglayoutlab')
'''
# Each science module in turn, with what changed at its import and the third-party modules loaded by then.
IMPORT_SCIENCE = STATE + '''
names, start, changes = json.loads(sys.argv[1]), state(), {}
for name in names:
    before = state()
    importlib.import_module(name)
    after = state()
    changed = {key: [before[key], after[key]] for key in before if before[key] != after[key]}
    if changed:
        changes[name] = changed
print(json.dumps({'start': start, 'end': state(), 'changes': changes,
                  'loaded': [name for name in sys.modules if not ours(name)],
                  'ours': sorted(name for name in sys.modules if ours(name))}))
'''
# The control: the same libraries, in the order they were loaded, and nothing of this project.
IMPORT_LIBRARIES = STATE + '''
start = state()
for name in json.loads(sys.argv[1]):
    if name not in sys.modules:
        try:
            importlib.import_module(name)
        except ImportError:  # a private module that only its package can import
            pass
print(json.dumps({'start': start, 'end': state(), 'ours': sorted(name for name in sys.modules if ours(name))}))
'''


def run(program: str, argument: list, cwd: Path) -> dict:
    environment = {name: value for name, value in os.environ.items()
                   if name not in (*THREADS, 'PYTHONDONTWRITEBYTECODE', 'KMP_DUPLICATE_LIB_OK')}
    environment['PYTHONPATH'] = str(SRC)
    # The flag must be off to see a module turn it on, so the child compiles what it imports: not into this tree.
    environment['PYTHONPYCACHEPREFIX'] = str(cwd / 'pycache')
    done = subprocess.run([sys.executable, '-c', program, json.dumps(argument)], capture_output=True, text=True,
                          timeout=300, cwd=cwd, env=environment)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@NUMERICAL
def test_importing_every_science_module_leaves_the_process_as_its_libraries_alone_would(tmp_path):
    names = [module_name(path) for path in science_files()]
    assert len(names) > 80 and 'eeglayoutlab.workflows.design_evaluation' in names
    assert 'eeglayoutlab.forward.reception_forward_provider' in names and 'eeglayoutlab.core.jsmath' in names
    assert {'eeglayoutlab.plugins', 'eeglayoutlab.plugins.testing'} <= set(names)
    science = run(IMPORT_SCIENCE, names, tmp_path)
    control = run(IMPORT_LIBRARIES, science['loaded'], tmp_path)
    assert control['ours'] == [] and set(names) <= set(science['ours'])
    assert science['start'] == control['start']
    # No thread variable and no bytecode setting, whatever the libraries did.
    assert not any(name in science['end']['env'] for name in THREADS)
    assert science['end']['bytecode'] is False and science['start']['bytecode'] is False
    # Everything else: exactly the process the libraries alone leave.
    for key in ('env', 'bytecode', 'path', 'cwd', 'pools'):
        assert science['end'][key] == control['end'][key], key
    # And module by module: a change at an import is one the control has too (a library loaded there made it).
    for name, changed in science['changes'].items():
        for key, (before, after) in changed.items():
            if key == 'env':
                differing = {variable for variable in set(before) | set(after) if before.get(variable) != after.get(variable)}
                assert all(control['end']['env'].get(variable) == after.get(variable) for variable in differing), (name, differing)
            elif key == 'pools':
                assert set(map(tuple, after or ())) <= set(map(tuple, control['end']['pools'] or ())), name
            else:
                assert after == control['end'][key], (name, key)
    # The one known effect of a library: threadpoolctl sets a variable of its own when it is imported.
    assert all(set(changed) <= {'env', 'pools'} for changed in science['changes'].values()), science['changes']


MUTATORS = ('setdefault', 'update', 'pop', 'popitem', 'clear', '__setitem__', '__delitem__')
SWITCHES = ('putenv', 'unsetenv', 'chdir', 'fchdir')


def _named(node: ast.AST) -> set[str]:
    """Every name and attribute name in an expression."""
    return ({item.attr for item in ast.walk(node) if isinstance(item, ast.Attribute)}
            | {item.id for item in ast.walk(node) if isinstance(item, ast.Name)})


def _settings(tree: ast.AST) -> list[tuple[int, str]]:
    """Statements that set a process-wide switch, however the module spells its names: a store to or deletion of
    anything that names ``environ`` or ``dont_write_bytecode``; a mutating call on something that names ``environ``;
    ``putenv``, ``unsetenv``, ``chdir``; ``setattr`` with one of the two names; an alias of ``os.environ`` (a name
    bound to it, or ``environ`` or a switch imported by name), through which a later line could do any of these."""
    found = []
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
            if (isinstance(value, ast.Attribute) and value.attr == 'environ') or (isinstance(value, ast.Name) and value.id == 'environ'):
                found.append((node.lineno, f'alias of {ast.unparse(value)}'))
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        elif isinstance(node, ast.Delete):
            targets = node.targets
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            targets = [node.target]
        elif isinstance(node, ast.NamedExpr):
            targets = [node.target]
        for target in targets:
            if _named(target) & {'environ', 'dont_write_bytecode'}:
                found.append((node.lineno, ast.unparse(target)))
        if isinstance(node, ast.Call):
            function = node.func
            if isinstance(function, ast.Attribute) and function.attr in MUTATORS and 'environ' in _named(function.value):
                found.append((node.lineno, ast.unparse(function)))
            if (isinstance(function, ast.Attribute) and function.attr in SWITCHES) \
                    or (isinstance(function, ast.Name) and function.id in SWITCHES):
                found.append((node.lineno, ast.unparse(function)))
            if isinstance(function, ast.Name) and function.id in ('setattr', 'delattr') and any(
                    isinstance(argument, ast.Constant) and argument.value in ('environ', 'dont_write_bytecode')
                    for argument in node.args):
                found.append((node.lineno, ast.unparse(node)))
        if isinstance(node, ast.ImportFrom) and node.module == 'os':
            found += [(node.lineno, f'from os import {alias.name}') for alias in node.names
                      if alias.name in ('environ', 'environb', *SWITCHES)]
    return found


def _worker_imports(path: Path, tree: ast.AST) -> list[tuple[int, str]]:
    """Imports of ``eeglayoutlab.workers`` or a module of it, absolute or relative to the file's package."""
    package = list(path.relative_to(SRC).with_suffix('').parts[:-1])
    found = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            module = '.'.join(base + ([node.module] if node.module else []))
            names = [module, *(f'{module}.{alias.name}' for alias in node.names)]
        found += [(node.lineno, f'import {name}') for name in names
                  if name == 'eeglayoutlab.workers' or name.startswith('eeglayoutlab.workers.')]
    return found


def test_no_science_module_sets_a_process_wide_switch_or_imports_a_worker():
    files = science_files()
    assert len(files) > 80
    assert {SRC / 'eeglayoutlab/plugins' / name for name in ('__init__.py', 'testing.py')} <= set(files)
    offenders = {}
    for path in files:
        tree = ast.parse(path.read_text(encoding='utf-8'), str(path))
        found = _settings(tree) + _worker_imports(path, tree)
        if found:
            offenders[path.relative_to(ROOT).as_posix()] = found
    assert offenders == {}


def test_the_reading_sees_each_way_of_setting_one():
    for source in ("import os\nos.environ['A'] = '1'", "import os\nfor k in ('A',):\n    os.environ[k] = '1'",
                   "import sys\nsys.dont_write_bytecode = True", "import os\nos.environ.setdefault('A', '1')",
                   "import os\ndef f():\n    os.environ.update(A='1')", "import os\ndel os.environ['A']",
                   "import os\nos.putenv('A', '1')", "import os\nos.chdir('/')", "import os\nos.environ.pop('A')",
                   # Aliases and indirect spellings.
                   "import os as _os\n_os.environ['A'] = '1'", "from os import environ\nenviron['A'] = '1'",
                   "from os import environ as e", "import os\nenv = os.environ\nenv['A'] = '1'",
                   "import os\nos.environ.__setitem__('A', '1')", "import sys\nsetattr(sys, 'dont_write_bytecode', True)",
                   "import sys as s\ndef f():\n    s.dont_write_bytecode = True", "from os import chdir\nchdir('/')",
                   "import os\nos.environ |= {'A': '1'}", "import os\nfor os.environ['A'] in ('1',):\n    pass"):
        assert _settings(ast.parse(source)), source
    for source in ("import os\nvalue = os.environ.get('A')", "import os\nenv = {**os.environ, 'A': '1'}",
                   "import sys\nflag = sys.dont_write_bytecode", "import os\nenv = dict(os.environ)\nenv['A'] = '1'",
                   "import os\nprint(os.environ['A'])", "import os\nfor k in os.environ:\n    pass"):
        assert not _settings(ast.parse(source)), source
    # A worker import, in each form a science module of either package could write it.
    core = SRC / 'eeglayoutlab/core/x.py'
    for source in ("from ..workers import eeg_data", "from .. import workers", "from eeglayoutlab import workers",
                   "import eeglayoutlab.workers.eeg_data", "from eeglayoutlab.workers import eeg_data",
                   "def f():\n    from ..workers.eeg_data import main"):
        assert _worker_imports(core, ast.parse(source)), source
    for source in ("from ..jobs import launch", "from . import jsmath", "from .workersx import y", "import eeglayoutlab.workflows"):
        assert not _worker_imports(core, ast.parse(source)), source
