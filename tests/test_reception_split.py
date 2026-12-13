"""The reception simulation is split at its functions (phase 4 plan, slice 6, decision 3).

``eeglayoutlab.core.simulation`` holds what computes from values and arrays (``source_reception``,
``source_reception_v2``, ``source_roi``). The modules of the same names that read (``eeglayoutlab.workflows``, and
``eeglayoutlab.adapters`` for ``source_roi``, since slice 7; ``compact_eeg.workflows`` before) keep what reads the
inputs of a scientific root, names the code of a result and runs a request, and import the calculation.

- A name is defined on one side: the workflow modules define what stays (``STAYS``) and nothing of the core.
- The calculation imports the standard library, numpy, SciPy and ``eeglayoutlab.core``, and no function of it takes
  a root.
- No Python file of the sources, the scripts or the tests takes a moved name from a workflow module: not by an
  import, not as an attribute of the module under any name (an alias, an alias of an alias, the module as an
  attribute of another module, ``import_module``), not in a string that names it, not in a call that names it
  beside the module (``patch.object(module, 'name', ...)``, ``getattr``). A workflow module uses what it imported
  itself, and no reading through a workflow module is left (``THROUGH_A_WORKFLOW_MODULE`` is empty).
- The reading sees each of these forms.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path
import re
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
PACKAGES = ('eeglayoutlab',)
MODULES = ('source_reception', 'source_reception_v2', 'source_roi')
# The module that reads, of each (phase 4, slice 7): called the workflow module below.
READING = {'source_reception': 'eeglayoutlab.workflows.source_reception',
           'source_reception_v2': 'eeglayoutlab.workflows.source_reception_v2',
           'source_roi': 'eeglayoutlab.adapters.source_roi'}
OF_READING = {module: name for name, module in READING.items()}
CORE = 'eeglayoutlab.core.simulation'
# What a workflow module keeps: what reads or hashes a file, takes a root, names the code of a result or runs a
# request from a root, and the constants that only those use.
STAYS = {
    'source_reception': {'sha256_file', '_contained', 'load_inputs', 'run_experiment'},
    'source_reception_v2': {'CATALOG_SCHEMA_VERSION', 'get_source_catalog', 'load_inputs', 'run_experiment'},
    # ``RESOURCES``: the files it reads, declared where it reads them (phase 4, slice 13, step 3).
    'source_roi': {'ATLAS_PATH', 'DEFINITION_PATH', 'RESOURCES', 'load_atlas'},
}
# {(file, workflow module): moved names the file reads through it}: none. ``get_source_catalog`` and ``load_inputs``
# of version 2 read the atlas of a root and use the regions' rules; they name the reading (``load_atlas``, the
# workflow's) and the calculation (``source_roi``, the core's) apart, the one spelling the split changed in a body.
THROUGH_A_WORKFLOW_MODULE: dict = {}


def _file(module: str) -> Optional[Path]:
    """The file of a module under ``src``: a plain module's, or a package's ``__init__.py``."""
    for relative in (module.replace('.', '/') + '.py', module.replace('.', '/') + '/__init__.py'):
        if (SRC / relative).is_file():
            return SRC / relative
    return None


def _origin(node: ast.ImportFrom, package: Optional[list[str]]) -> Optional[str]:
    """The module a ``from ... import`` names; a relative one is read against ``package`` (None: not known)."""
    if node.level and package is None:
        return None
    base = package[:len(package) - node.level + 1] if node.level else []
    return '.'.join(base + ([node.module] if node.module else []))


@lru_cache(maxsize=None)
def _top_level(module: str) -> dict[str, str]:
    """``{name: 'defined', or the module the name is bound to}`` of the top level of a module of this project: its
    functions, classes and assigned names, and the names that its imports bind to modules."""
    path = _file(module)
    package = module.split('.') if path.name == '__init__.py' else module.split('.')[:-1]
    names: dict[str, str] = {}
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names[node.name] = 'defined'
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                names.update((item.id, 'defined') for item in ast.walk(target) if isinstance(item, ast.Name))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if _file(f'{_origin(node, package)}.{alias.name}'):
                    names[alias.asname or alias.name] = f'{_origin(node, package)}.{alias.name}'
        elif isinstance(node, ast.Import):
            names.update((alias.asname, alias.name) for alias in node.names if alias.asname and _file(alias.name))
    return names


def _defined(module: str) -> set[str]:
    return {name for name, kind in _top_level(module).items() if kind == 'defined'}


def _taken(text: str, package: Optional[list[str]] = None) -> list[tuple[int, str, str]]:
    """``(line, module, name)`` for every name a source text takes from a module of this project: imported from it
    by name; an attribute of an expression that is the module (a name an import bound to it, anywhere in the text;
    a name such an expression was assigned to; an attribute that is itself a module, as a submodule or as a module
    the module imported; ``import_module('...')``); the second argument of a call whose first is the module
    (``getattr``, ``patch.object``, ``monkeypatch.setattr``); a dotted name in a string."""
    tree = ast.parse(text)
    bound: dict[str, str] = {}
    taken: list[tuple[int, str, str]] = []

    def member(module: str, name: str) -> Optional[str]:
        """The module that ``module.name`` is, if it is one."""
        if _file(f'{module}.{name}'):
            return f'{module}.{name}'
        kind = _top_level(module).get(name) if _file(module) else None
        return None if kind in (None, 'defined') else kind

    def module_of(node: ast.AST) -> Optional[str]:
        if isinstance(node, ast.Name):
            return bound.get(node.id)
        if isinstance(node, ast.Attribute):
            base = module_of(node.value)
            return member(base, node.attr) if base else None
        if (isinstance(node, ast.Call) and getattr(node.func, 'attr', getattr(node.func, 'id', None)) == 'import_module'
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            return node.args[0].value if _file(node.args[0].value) else None
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:  # ``import a.b`` binds ``a``; ``import a.b as c`` binds ``c`` to ``a.b``
                top = alias.name.split('.')[0]
                if top in PACKAGES:
                    bound[alias.asname or top] = alias.name if alias.asname else top
        elif isinstance(node, ast.ImportFrom):
            origin = _origin(node, package)
            if origin is None or origin.split('.')[0] not in PACKAGES:
                continue
            for alias in node.names:
                if _file(f'{origin}.{alias.name}'):
                    bound[alias.asname or alias.name] = f'{origin}.{alias.name}'
                elif _file(origin):
                    taken.append((node.lineno, origin, alias.name))
    while True:  # names that a module was assigned to, until no new one is found
        new = {node.targets[0].id: module_of(node.value) for node in ast.walk(tree)
               if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
               and module_of(node.value) and bound.get(node.targets[0].id) != module_of(node.value)}
        if not new:
            break
        bound.update(new)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            base = module_of(node.value)
            if base and member(base, node.attr) is None:
                taken.append((node.lineno, base, node.attr))
        elif (isinstance(node, ast.Call) and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
              and isinstance(node.args[1].value, str) and module_of(node.args[0])):
            taken.append((node.lineno, module_of(node.args[0]), node.args[1].value))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for match in re.finditer(r'\beeglayoutlab(?:\.\w+)+', node.value):
                parts = match.group(0).split('.')
                for count in range(1, len(parts)):
                    module = '.'.join(parts[:count])
                    if _file(module) and not _file(f'{module}.{parts[count]}'):
                        taken.append((node.lineno, module, parts[count]))
    return taken


def test_a_name_is_defined_on_one_side():
    for module in MODULES:
        workflow, core = _defined(READING[module]), _defined(f'{CORE}.{module}')
        assert workflow == STAYS[module], module
        assert core and not workflow & core, (module, sorted(workflow & core))
    # The calculation of each module is there: the entry of a request, and what the other modules call.
    assert {'validate_request', 'simulate', 'fit_decoders', 'REGION_ANCHORS_MM'} <= _defined(f'{CORE}.source_reception')
    assert {'validate_request', 'simulate', 'GENERATION_COUNT'} <= _defined(f'{CORE}.source_reception_v2')
    assert {'DEFINITION_ID', 'REGIONS', 'select_sources', 'representatives'} <= _defined(f'{CORE}.source_roi')


def test_the_calculation_imports_the_core_alone_and_takes_no_root():
    files = sorted((SRC / CORE.replace('.', '/')).glob('*.py'))
    assert [path.name for path in files] == ['__init__.py', *(f'{module}.py' for module in MODULES)]
    for path in files:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        outside = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [_origin(node, CORE.split('.'))]
            else:
                continue
            for name in names:
                if name.split('.')[0] in PACKAGES:  # of this project: the science core and nothing else
                    assert name == 'eeglayoutlab.core' or name.startswith('eeglayoutlab.core.'), (path.name, name)
                else:
                    outside.add(name.split('.')[0])
        # Of other distributions: numbers. No module that finds, reads or hashes a file is imported.
        assert outside <= {'__future__', 're', 'typing', 'numpy', 'scipy'}, (path.name, sorted(outside))
        functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        takes_root = [node.name for node in functions if 'root' in [
            arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]]
        assert not takes_root, (path.name, takes_root)


def test_no_file_takes_a_moved_name_from_a_workflow_module():
    moved = {READING[module]: _defined(f'{CORE}.{module}') for module in MODULES}
    found, through, read = [], {}, 0
    for directory in ('src', 'scripts', 'tests', 'packaging', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
            if path == Path(__file__).resolve():  # the forms are spelled below, to be seen
                continue
            relative = path.relative_to(ROOT).as_posix()
            package = list(path.relative_to(SRC).parts[:-1]) if directory == 'src' else None
            read += 1
            for line, module, name in _taken(path.read_text(encoding='utf-8'), package):
                if name not in moved.get(module, ()) or relative == f'src/{module.replace(".", "/")}.py':
                    continue  # not a moved name of a workflow module, or the workflow module's own use of it
                key = (relative, module.rsplit('.', 1)[1])
                if name in THROUGH_A_WORKFLOW_MODULE.get(key, ()):
                    through.setdefault(key, set()).add(name)
                else:
                    found.append(f'{relative}:{line}: {name} through {module}')
    assert found == [], 'a moved name is taken from eeglayoutlab.core.simulation'
    assert through == THROUGH_A_WORKFLOW_MODULE  # an exception that is gone is taken off the list
    assert read > 300


FORMS = '''
import importlib
import eeglayoutlab.workflows.source_reception
import eeglayoutlab.workflows.source_reception as a
from eeglayoutlab.workflows import source_reception_v2 as b
from eeglayoutlab.adapters import source_roi
from eeglayoutlab.workflows.source_reception import simulate, load_inputs as read
from . import source_reception as c
from ..adapters.source_roi import REGIONS, load_atlas
from eeglayoutlab.core.simulation import source_reception as calculation
d = b
e = d.source_roi
f = importlib.import_module('eeglayoutlab.workflows.source_reception')
eeglayoutlab.workflows.source_reception.helmert(8)
a.fit_decoders(1, 2, 3), a.run_experiment
b.run_experiment, b.cross_region_representatives
source_roi.select_sources, source_roi.ATLAS_PATH
c.preview
d.validate_request
e.region_indices
b.source_roi.representatives
f.metrics_for
calculation.simulate
getattr(a, 'average_reference')
patch.object(b, 'simulate', None)
monkeypatch.setattr('eeglayoutlab.adapters.source_roi.DEFINITION_ID', 1)
"""Prose that names eeglayoutlab.workflows.source_reception.candidate_count, and
eeglayoutlab.core.simulation.source_reception.helmert where it is."""


def later():
    from eeglayoutlab.workflows import source_reception as g
    return g.select_patch
'''


def test_the_reading_sees_each_form():
    taken = _taken(FORMS, ['eeglayoutlab', 'workflows'])
    moved = {module: {name for _, origin, name in taken if origin == READING[module]}
             & _defined(f'{CORE}.{module}') for module in MODULES}
    assert moved == {
        'source_reception': {'simulate', 'helmert', 'fit_decoders', 'preview', 'metrics_for', 'average_reference',
                             'candidate_count', 'select_patch'},
        'source_reception_v2': {'cross_region_representatives', 'validate_request', 'simulate'},
        'source_roi': {'REGIONS', 'select_sources', 'DEFINITION_ID'},
    }
    # A module reached as an attribute of another is the one that module imports: version 2's workflow has the
    # core's ``source_roi``, so what is read through it is the core's and no moved name of a workflow module.
    assert {name for _, origin, name in taken if origin == f'{CORE}.source_roi'} == {'region_indices', 'representatives'}
    # What stays is read as taken too, and is no moved name; a name taken from the core module is the core's.
    stays = {(OF_READING[origin], name) for _, origin, name in taken if origin in OF_READING
             and name in STAYS[OF_READING[origin]]}
    assert stays == {('source_reception', 'load_inputs'), ('source_reception', 'run_experiment'),
                     ('source_reception_v2', 'run_experiment'), ('source_roi', 'ATLAS_PATH'),
                     ('source_roi', 'load_atlas')}
    assert {name for _, origin, name in taken if origin == f'{CORE}.source_reception'} == {'simulate', 'helmert'}
    # A relative import is read against the package of the file; where that is not known it names no module.
    assert not [name for _, origin, name in _taken('from .source_reception import simulate\n') if origin in OF_READING]
    # A module that is an attribute of a module is followed on each side.
    assert _top_level(READING['source_reception_v2'])['source_roi'] == f'{CORE}.source_roi'  # the calculation
    assert _top_level(f'{CORE}.source_reception_v2')['legacy'] == f'{CORE}.source_reception'
    assert _top_level(f'{CORE}.source_reception_v2')['source_roi'] == f'{CORE}.source_roi'
