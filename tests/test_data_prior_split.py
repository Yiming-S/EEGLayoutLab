"""The data prior is split at its functions (phase 4 plan, slice 7, decision 1).

``eeglayoutlab.core.models.data_prior`` holds what computes from values and arrays: the form of a prior in a request
and its identifier, the model at one channel set and its fit of one covariance. ``eeglayoutlab.workflows.data_prior``
keeps what reads a scientific root (the atlas, the bank, the scalp-node table), checks the summaries and runs the fit
over them, and imports the calculation. The two modules have one file name, so the reading of
``test_passed_on_names.py``, which knows a module by its last name, cannot tell them apart; this file reads with
``test_reception_split.py``, which knows a module by its whole name.

- A name is defined on one side (``STAYS``, ``MOVED``), and each ``__all__`` lists names its own file defines.
- The calculation imports the standard library's ``hashlib`` and ``json`` (the identifier of a prior is a digest of
  its canonical JSON), numpy and SciPy, nothing of this project outside ``eeglayoutlab.core`` and no module that
  finds or reads a file; no function of it takes a root.
- The workflow module imports of the calculation what its own code uses, and nothing to pass on.
- No Python file of the sources, the scripts or the tests takes a moved name from the workflow module: not by an
  import, not as an attribute of the module under any name, not in a string or a call that names it.
- The reading sees each of these forms, and tells the two modules of one name apart.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Optional

from test_reception_split import _defined, _origin, _taken, _top_level

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
WORKFLOW = 'eeglayoutlab.workflows.data_prior'
CORE = 'eeglayoutlab.core.models.data_prior'
# What the workflow module keeps: what reads a file or takes a root, and the constants that only those use.
# (``RESOURCES`` declares the atlas it reads: phase 4, slice 13, step 3.)
STAYS = {'PRIOR_SCHEMA', 'ATLAS_PATH', 'RESOURCES', 'ATLAS_ID', 'SHRINKAGE_GRID', 'MINIMUM_CHANNELS',
         'CHANNEL_PRESENCE', 'atlas_groups', 'apply', 'channel_fields', 'fit'}
MOVED = {'REGIONS', 'LENGTH_GRID_MM', 'MAXIMUM_RHO', 'GAIN_BOUNDS', 'canonical', 'prior_id', 'noise_model', 'kernel',
         'describe', '_vec', 'Model', '_restrict', '_round', '_quantiles'}
# What the workflow module's own code uses of the calculation.
USED = {'GAIN_BOUNDS', 'LENGTH_GRID_MM', 'REGIONS', 'Model', '_quantiles', '_restrict', '_round', 'canonical',
        'prior_id'}


def _tree(module: str) -> ast.Module:
    return ast.parse((SRC / f'{module.replace(".", "/")}.py').read_text(encoding='utf-8'))


def _exported(module: str) -> list[str]:
    values = [node.value for node in _tree(module).body if isinstance(node, ast.Assign)
              and [getattr(target, 'id', None) for target in node.targets] == ['__all__']]
    assert len(values) == 1, module
    return ast.literal_eval(values[0])


def test_a_name_is_defined_on_one_side():
    workflow, core = _defined(WORKFLOW) - {'__all__'}, _defined(CORE) - {'__all__'}
    assert workflow == STAYS and core == MOVED and not workflow & core
    for module, names in ((WORKFLOW, workflow), (CORE, core)):
        exported = _exported(module)
        assert set(exported) <= names and len(set(exported)) == len(exported), module
        assert not [name for name in exported if name.startswith('_')], module
    # The entry of each side is there: the fit and the weights of a root; the request's form and the model.
    assert {'fit', 'apply', 'atlas_groups'} <= set(_exported(WORKFLOW))
    assert {'canonical', 'prior_id', 'noise_model', 'kernel', 'describe', 'Model', 'REGIONS'} <= set(_exported(CORE))


def test_the_calculation_imports_the_core_alone_and_takes_no_root():
    tree = _tree(CORE)
    outside = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [_origin(node, CORE.split('.')[:-1])]
        else:
            continue
        for name in names:
            if name.split('.')[0] == 'eeglayoutlab':  # of this project: the science core and nothing else
                assert name == 'eeglayoutlab.core' or name.startswith('eeglayoutlab.core.'), name
            else:
                outside.add(name.split('.')[0])
    # Of other distributions: numbers, a digest and the JSON it is taken of. No module that finds or reads a file.
    assert outside == {'__future__', 'hashlib', 'json', 'numpy', 'scipy'}
    functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    takes_root = [node.name for node in functions if 'root' in [
        arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]]
    assert len(functions) > 15 and not takes_root
    # Every function that stays takes the root or runs on what the others read from it.
    staying = {node.name: [arg.arg for arg in node.args.args] for node in _tree(WORKFLOW).body
               if isinstance(node, ast.FunctionDef)}
    assert set(staying) == {'atlas_groups', 'apply', 'channel_fields', 'fit'}
    assert all('root' in arguments for arguments in staying.values())


def test_the_workflow_module_imports_of_the_calculation_what_it_uses():
    tree, package = _tree(WORKFLOW), WORKFLOW.split('.')[:-1]
    # One import of the calculation, at the top and by name: the module has no name for the calculation as a whole.
    of_core = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and CORE in (
        _origin(node, package), *(f'{_origin(node, package)}.{alias.name}' for alias in node.names))]
    assert len(of_core) == 1 and of_core[0] in tree.body and _origin(of_core[0], package) == CORE
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Import)
                and any(alias.name.startswith('eeglayoutlab') for alias in node.names)]
    assert CORE not in _top_level(WORKFLOW).values()
    imported = {alias.asname or alias.name for alias in of_core[0].names}
    assert imported == USED <= MOVED
    # Each is read in the module's own code: no import is kept to pass on, and no ``__getattr__`` gives one.
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert USED <= used
    assert '__getattr__' not in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def _names_of_the_two(text: str, package: Optional[list[str]]) -> dict[str, set[str]]:
    """``{name: the modules of the two that an import of the text binds it to}``, anywhere in the text."""
    names: dict[str, set[str]] = {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom) and _origin(node, package) is not None:
            for alias in node.names:
                module = f'{_origin(node, package)}.{alias.name}'
                if module in (WORKFLOW, CORE):
                    names.setdefault(alias.asname or alias.name, set()).add(module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname and alias.name in (WORKFLOW, CORE):
                    names.setdefault(alias.asname, set()).add(alias.name)
    return names


def test_no_file_takes_a_moved_name_from_the_workflow_module():
    moved = _defined(CORE) - {'__all__'}
    own = Path(f'src/{WORKFLOW.replace(".", "/")}.py').as_posix()
    found, both, read, takers = [], [], 0, set()
    for directory in ('src', 'scripts', 'tests', 'packaging', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
            if path == Path(__file__).resolve():  # the forms are spelled below, to be seen
                continue
            relative = path.relative_to(ROOT).as_posix()
            package = list(path.relative_to(SRC).parts[:-1]) if directory == 'src' else None
            read += 1
            text = path.read_text(encoding='utf-8')
            for line, module, name in _taken(text, package):
                if module == CORE and name in moved:
                    takers.add(relative)
                if module == WORKFLOW and name in moved and relative != own:
                    found.append(f'{relative}:{line}: {name} through {module}')
            both += [f'{relative}: {name}' for name, modules in _names_of_the_two(text, package).items()
                     if len(modules) == 2]
    assert found == [], f'a moved name is taken from {CORE}'
    # The reading keeps one module for a name of a file, so no file may call the two modules by one name (in two
    # functions, say): where a file has both, the calculation has a name of its own.
    assert both == []
    assert read > 300
    # The files that take the calculation where it is: the use cases that check or score a prior, and the tests.
    workflows = 'src/eeglayoutlab/workflows'
    assert {own, f'{workflows}/local_radius_compute.py', f'{workflows}/design_evaluation.py',
            f'{workflows}/radius_search.py', 'tests/test_data_prior.py'} <= takers


FORMS = '''
import importlib
import eeglayoutlab.workflows.data_prior
from eeglayoutlab.workflows import data_prior as dp
from eeglayoutlab.core.models import data_prior as prior_model
from eeglayoutlab.workflows.data_prior import canonical, fit as run
from . import data_prior
from .data_prior import kernel
from ..core.models.data_prior import describe
a = dp
b = importlib.import_module('eeglayoutlab.workflows.data_prior')
eeglayoutlab.workflows.data_prior.prior_id({})
dp.Model, dp.apply, dp.ATLAS_PATH
data_prior.noise_model, data_prior.atlas_groups
a.REGIONS
b.GAIN_BOUNDS
prior_model.Model, prior_model.kernel
getattr(dp, '_round')
patch.object(dp, 'apply', None)
monkeypatch.setattr('eeglayoutlab.workflows.data_prior.LENGTH_GRID_MM', ())
"""Prose that names eeglayoutlab.workflows.data_prior.describe, and
eeglayoutlab.core.models.data_prior.MAXIMUM_RHO where it is."""


def later():
    from eeglayoutlab.workflows import data_prior as c
    return c._quantiles
'''


def test_the_reading_sees_each_form_and_tells_the_two_modules_apart():
    taken = _taken(FORMS, ['eeglayoutlab', 'workflows'])
    through = {name for _, origin, name in taken if origin == WORKFLOW}
    assert through & MOVED == {'canonical', 'kernel', 'prior_id', 'Model', 'noise_model', 'REGIONS', 'GAIN_BOUNDS',
                               '_round', 'LENGTH_GRID_MM', 'describe', '_quantiles'}
    # What stays is read as taken too, and is no moved name; a name taken from the core module is the core's.
    assert through - MOVED == {'fit', 'apply', 'ATLAS_PATH', 'atlas_groups'} <= STAYS
    assert {name for _, origin, name in taken if origin == CORE} == {'describe', 'Model', 'kernel', 'MAXIMUM_RHO'}
    # A relative import is read against the package of the file; where that is not known it names no module.
    assert not [name for _, origin, name in _taken('from .data_prior import canonical\n') if origin == WORKFLOW]
    assert [(origin, name) for _, origin, name in _taken('from ..core.models.data_prior import canonical\n',
                                                         ['eeglayoutlab', 'workflows'])] == [(CORE, 'canonical')]
