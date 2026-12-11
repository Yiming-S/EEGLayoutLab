"""The workers' code identities are their import closures (optimization batch 3, decision 4).

A cache key hashes the code its worker runs: a radius search ``RADIUS_WORKER_CODE`` (with a data prior also
``RADIUS_PRIOR_CODE``), a head search the same and ``HEAD_SEARCH_WORKFLOW`` (on a personal head also
``PERSONAL_HEAD_SEARCH_WORKFLOW``), and a coordinate evaluation ``DESIGN_WORKFLOW`` and ``DESIGN_CODE_FILES`` (with a
data prior ``DATA_PRIOR_FILES``, with a robustness protocol ``design_robustness.py``, on a personal head
``PERSONAL_HEAD_WORKFLOW``; an edit also ``EDITOR_WORKFLOW`` and its script). Read statically (``ast``; nothing is
imported), the modules of this project each worker's entry (a module of ``eeglayoutlab.workers``) reaches through its
imports, at module level or in a function, must be the hashed ones:

- every module a worker reaches is hashed, so a change to it gives new keys. An import in a function the worker never
  runs is listed in ``ALLOWED`` with the reason, one that runs only for a request option that adds its files to the
  identity in ``GATES``; a configuration opens the gates of its options.
- every hashed module is reached, except ``NOT_IMPORTED`` (hashed for another reason), so no key moves for code its
  worker does not run.
- an ``ALLOWED`` or ``GATES`` entry that matches no import, or no import a worker reaches, fails: the lists never go
  stale.
- the workers' own lists of their code (the radius worker's ``dependency_names`` and ``prior_files`` in its
  provenance, the head worker's ``CODE_FILES`` and ``PERSONAL_CODE_FILES``) are the service's.
- importing each worker module loads no ``compact_eeg`` module the static reading misses (a subprocess, when numpy and
  SciPy are installed).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Optional

import pytest

from eeglayoutlab.jobs.design import PERSONAL_WORKER_SCRIPT, WORKER_SCRIPT as DESIGN_WORKER_SCRIPT
from eeglayoutlab.jobs.editor import WORKER_SCRIPT as EDITOR_WORKER_SCRIPT
from eeglayoutlab.jobs.head_search import SHARED_WORKER_SCRIPT, SHARED_WORKFLOW
from eeglayoutlab.jobs.identity import (DATA_PRIOR_FILES, DESIGN_CODE_FILES, DESIGN_WORKFLOW, EDITOR_WORKFLOW,
                                        HEAD_SEARCH_WORKFLOW, PERSONAL_HEAD_SEARCH_WORKFLOW, PERSONAL_HEAD_WORKFLOW,
                                        RADIUS_PRIOR_CODE, RADIUS_WORKER_CODE)
from eeglayoutlab.jobs.radius import CODE_FILES as RADIUS_CODE_FILES, HEAD_WORKER_SCRIPT

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
_C = 'src/compact_eeg/'
_W = _C + 'workflows/'
# The entries are the worker modules (src/eeglayoutlab/workers/<name>.py; phase 4 plan, slice 3).
RADIUS_SCRIPT = RADIUS_CODE_FILES[0]
HEAD_SCRIPT = HEAD_WORKER_SCRIPT
EDITOR_SCRIPT = EDITOR_WORKER_SCRIPT
DESIGN_SCRIPT = DESIGN_WORKER_SCRIPT
ROBUSTNESS = _W + 'design_robustness.py'
DESIGN = (*DESIGN_WORKFLOW, *DESIGN_CODE_FILES)
RADIUS = (RADIUS_SCRIPT, *RADIUS_WORKER_CODE)

# name: (worker family, entry script, open gates, hashed files). The radius code identity is jobs.radius.CODE_FILES
# then RADIUS_WORKER_CODE; a head search keeps it whole (jobs.head_search.head_search_identity).
CONFIGURATIONS = {
    'radius': ('radius', RADIUS_SCRIPT, (), RADIUS),
    'radius, data prior': ('radius', RADIUS_SCRIPT, ('data_prior',), (*RADIUS, *RADIUS_PRIOR_CODE)),
    'head': ('head', HEAD_SCRIPT, (), (*RADIUS, *HEAD_SEARCH_WORKFLOW)),
    'personal head': ('head', HEAD_SCRIPT, ('personal_head',),
                      (*RADIUS, *HEAD_SEARCH_WORKFLOW, *PERSONAL_HEAD_SEARCH_WORKFLOW)),
    'shared head': ('head', SHARED_WORKER_SCRIPT, (), (*RADIUS, *HEAD_SEARCH_WORKFLOW, *SHARED_WORKFLOW)),
    'shared and personal head': ('head', SHARED_WORKER_SCRIPT, ('personal_head',),
                                 (*RADIUS, *HEAD_SEARCH_WORKFLOW, *SHARED_WORKFLOW, *PERSONAL_HEAD_SEARCH_WORKFLOW)),
    'design': ('design', DESIGN_SCRIPT, (), DESIGN),
    'design, robustness and data prior': ('design', DESIGN_SCRIPT, ('robustness', 'data_prior'),
                                          (*DESIGN, ROBUSTNESS, *DATA_PRIOR_FILES)),
    'personal design': ('design', PERSONAL_WORKER_SCRIPT, (), (*DESIGN, *PERSONAL_HEAD_WORKFLOW)),
    'edit': ('design', EDITOR_SCRIPT, (), (*DESIGN, EDITOR_SCRIPT, *EDITOR_WORKFLOW)),
}

# (importer, the function or method around the import, module imported): the request option whose files the identity
# adds (CONFIGURATIONS opens it).
GATES = {
    (_C + 'local_radius_compute.py', 'validate_request', _W + 'data_prior.py'): 'data_prior',
    (_W + 'radius_search.py', 'LocalRadiusComputer.engine_for', _W + 'data_prior.py'): 'data_prior',
    (_W + 'radius_search.py', 'LocalRadiusComputer.compute', _W + 'data_prior.py'): 'data_prior',
    (_W + 'design_evaluation.py', 'validate_request', _W + 'data_prior.py'): 'data_prior',
    (_W + 'design_evaluation.py', 'evaluate', _W + 'data_prior.py'): 'data_prior',
    (_W + 'design_evaluation.py', 'validate_request', ROBUSTNESS): 'robustness',
    (_W + 'design_evaluation.py', 'evaluate', ROBUSTNESS): 'robustness',
    # The head worker's --head-root (a personal head: PERSONAL_HEAD_SEARCH_WORKFLOW).
    (HEAD_SCRIPT, 'main', _W + 'personal_head.py'): 'personal_head',
    (SHARED_WORKER_SCRIPT, 'parse_head_roots', _W + 'personal_head.py'): 'personal_head',
}
_FIT = 'only data_prior.fit (the data-prior job, not a worker here) calls channel_fields'
# (importer, function, module imported): (the worker families whose worker never runs it, why).
ALLOWED = {
    (_C + 'layout_search_metrics.py', '_benchmark_cli', _C + 'prototype_metrics.py'):
        (('radius', 'head', 'design'), "the module's own benchmark command line"),
    (_W + 'data_prior.py', 'channel_fields', _W + 'design_evaluation.py'): (('radius', 'head', 'design'), _FIT),
    (_W + 'data_prior.py', 'channel_fields', _W + 'scalp_node_table.py'): (('radius', 'head', 'design'), _FIT),
    (_W + 'data_prior.py', 'channel_fields', _W + 'head_package.py'): (('radius', 'head', 'design'), _FIT),
    (_W + 'personal_head.py', 'bind', _W + 'design_evaluation.py'):
        (('head',), 'the head worker calls personal_head.head_root only'),
    (_W + 'personal_head.py', 'main', _W + 'design_evaluation.py'):
        (('head',), 'the head worker calls personal_head.head_root only'),
    (_W + 'scalp_node_table.py', 'scenario_identity', _W + 'head_model.py'):
        (('head',), 'it imports only for a conductivity scenario, which a head search never has'),
}
_INSPECTOR = ('the forward inspector the design identity pins (as the reception provider\'s CODE_PATHS do); no '
              'worker imports it')
# (configuration, hashed file no import reaches): why it is hashed.
NOT_IMPORTED = {
    ('head', RADIUS_SCRIPT): 'the radius code identity, which a head search keeps whole',
    ('personal head', RADIUS_SCRIPT): 'the radius code identity, which a head search keeps whole',
    ('shared head', RADIUS_SCRIPT): 'the radius code inherited by the shared search',
    ('shared head', HEAD_SCRIPT): 'the single-head code inherited by the shared search',
    ('shared and personal head', RADIUS_SCRIPT): 'the radius code inherited by the shared search',
    ('shared and personal head', HEAD_SCRIPT): 'the single-head code inherited by the shared search',
    ('design', 'scripts/inspect_ernie_cortical_forward.py'): _INSPECTOR,
    ('design, robustness and data prior', 'scripts/inspect_ernie_cortical_forward.py'): _INSPECTOR,
    ('personal design', 'scripts/inspect_ernie_cortical_forward.py'): _INSPECTOR,
    ('edit', 'scripts/inspect_ernie_cortical_forward.py'): _INSPECTOR,
    ('personal design', DESIGN_SCRIPT): 'the design identity\'s worker; a personal head has its own',
    ('edit', DESIGN_SCRIPT): 'the design identity\'s worker; an edit runs the editor\'s',
}


def _module_file(name: str) -> Optional[str]:
    """The repository path of module ``name`` under src/ (a package's ``__init__.py``), or None."""
    base = SRC.joinpath(*name.split('.'))
    for path in (base / '__init__.py', base.with_suffix('.py')):
        if path.is_file():
            return path.relative_to(ROOT).as_posix()
    return None


def _package(path: str) -> list[str]:
    """The package a module of src/ resolves relative imports against (a package's ``__init__.py`` is its own)."""
    if not path.startswith('src/'):
        return []
    return path[len('src/'):-len('.py')].split('/')[:-1]


def imports(path: str) -> list[tuple[str, str, tuple[str, ...]]]:
    """The imports of this project's two packages in a file: ``(scope, module, chain)`` per imported name, where ``scope`` is the
    qualified name of the function or class around it (``<module>`` at module level), ``module`` the deepest module
    the name resolves to and ``chain`` the modules importing it runs, packages first."""
    source = (ROOT / path).read_text(encoding='utf-8')
    tree = ast.parse(source, path)
    package = _package(path)
    found = []

    def names(node: ast.AST) -> list[str]:
        if isinstance(node, ast.Import):
            return [alias.name for alias in node.names]
        base = package[:len(package) - node.level + 1] if node.level else []
        module = '.'.join(base + ([node.module] if node.module else []))
        return [f'{module}.{alias.name}' for alias in node.names]

    def visit(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = scope
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = child.name if scope == '<module>' else f'{scope}.{child.name}'
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                for name in names(child):
                    if name.split('.')[0] not in ('compact_eeg', 'eeglayoutlab'):
                        continue
                    bits = name.split('.')
                    chain = tuple(dict.fromkeys(file for file in (_module_file('.'.join(bits[:i]))
                                                                  for i in range(1, len(bits) + 1))
                                                if file is not None and file != path))
                    if chain:
                        found.append((scope, chain[-1], chain))
            visit(child, inner)
    visit(tree, '<module>')
    return found


def closure(family: str, entry: str, gates: tuple[str, ...]) -> tuple[set[str], set[tuple], dict[str, tuple]]:
    """The files ``entry`` reaches with ``gates`` open: ``(reached, the GATES and ALLOWED keys met, a path of imports
    to each reached file)``."""
    reached, met, via = {entry}, set(), {entry: (entry,)}
    stack = [entry]
    while stack:
        path = stack.pop()
        for scope, module, chain in imports(path):
            key = (path, scope, module)
            if key in ALLOWED and family in ALLOWED[key][0]:
                met.add(key)
                continue
            if key in GATES:
                met.add(key)
                if GATES[key] not in gates:
                    continue
            for file in chain:
                if file not in reached:
                    reached.add(file)
                    via[file] = (*via[path], f'{scope} -> {file}')
                    stack.append(file)
    return reached, met, via


def _code(files) -> set[str]:
    return {path for path in files if path.endswith('.py')
            and path.startswith(('src/compact_eeg/', 'src/eeglayoutlab/', 'scripts/'))}


@pytest.mark.parametrize('name', list(CONFIGURATIONS))
def test_each_worker_reaches_exactly_the_code_its_identity_hashes(name):
    family, entry, gates, hashed = CONFIGURATIONS[name]
    reached, _, via = closure(family, entry, gates)
    unhashed = sorted(_code(reached) - set(hashed))
    assert not unhashed, {path: via[path] for path in unhashed}
    expected = {path for (configuration, path) in NOT_IMPORTED if configuration == name}
    assert _code(hashed) - reached == expected
    assert all((ROOT / path).is_file() for path in hashed if path.endswith('.py'))


def test_every_allowed_and_gated_import_is_an_import_a_worker_reaches():
    edges = set()
    for path in {path for *_, hashed in CONFIGURATIONS.values() for path in _code(hashed)} | {
            importer for importer, _, _ in (*ALLOWED, *GATES)}:
        edges |= {(path, scope, module) for scope, module, _ in imports(path)}
    met = set()
    for family, entry, gates, _ in CONFIGURATIONS.values():
        met |= closure(family, entry, gates)[1]
    for key in (*ALLOWED, *GATES):
        assert key in edges, ('no such import', key)
        assert key in met, ('no worker reaches this import', key)
    assert set(GATES.values()) == {gate for *_, gates, _ in CONFIGURATIONS.values() for gate in gates}
    assert {name for name, _ in NOT_IMPORTED} <= set(CONFIGURATIONS)


def _literal(tree: ast.AST, name: str, replace: Optional[dict] = None):
    """The literal value assigned to ``name`` anywhere in ``tree`` (one assignment), attributes in ``replace``
    substituted."""
    values = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name
                                                for target in node.targets):
            value = node.value
            if replace:
                value = ast.parse(ast.unparse(value), mode='eval').body
                value = ast.fix_missing_locations(_Substitute(replace).visit(value))
            values.append(ast.literal_eval(value))
    assert len(values) == 1, (name, values)
    return values[0]


class _Substitute(ast.NodeTransformer):
    def __init__(self, replace: dict) -> None:
        self.replace = replace

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        text = ast.unparse(node)
        return ast.Constant(self.replace[text]) if text in self.replace else node


def _tree(path: str) -> ast.AST:
    return ast.parse((ROOT / path).read_text(encoding='utf-8'), path)


def test_the_workers_own_code_lists_are_the_services():
    data_prior = _literal(_tree(_W + 'data_prior.py'), 'ATLAS_PATH')
    assert data_prior == DATA_PRIOR_FILES[-1]
    radius = _tree(_W + 'radius_search.py')  # LocalRadiusComputer, which records its provenance
    names = _literal(radius, 'dependency_names')
    assert len(names) == len(set(names)) and {_C + name for name in names} == set(RADIUS_WORKER_CODE)
    assert tuple(_literal(radius, 'prior_files', {'data_prior.ATLAS_PATH': data_prior})) == RADIUS_PRIOR_CODE
    head = _tree(_W + 'head_search.py')
    assert _literal(head, 'CODE_FILES') == HEAD_SEARCH_WORKFLOW
    assert _literal(head, 'PERSONAL_CODE_FILES') == PERSONAL_HEAD_SEARCH_WORKFLOW
    shared = _tree(_W + 'shared_radius_search.py')
    assert _literal(shared, 'SHARED_CODE_FILES') == SHARED_WORKFLOW
    assert RADIUS_PRIOR_CODE == (_W + '__init__.py', *DATA_PRIOR_FILES)
    assert set(DESIGN_WORKFLOW[-6:]) == {_C + name for name in ('__init__.py', 'protocol.py', 'artifacts.py',
                                                                'forward_pilot.py', 'evaluation/__init__.py',
                                                                'evaluation/lmmse.py')}


_LOADED = """
import importlib, json, sys
sys.path.insert(0, sys.argv[1])
importlib.import_module(sys.argv[2])
print(json.dumps(sorted(name for name in sys.modules if name == 'compact_eeg' or name.startswith('compact_eeg.'))))
"""
# Worker modules and the entry script whose module-level imports load them.
WORKER_MODULES = {
    'compact_eeg.local_radius_compute': RADIUS_SCRIPT,
    # LocalRadiusComputer, which the radius script takes from the request-rules module on first use.
    'compact_eeg.workflows.radius_search': RADIUS_SCRIPT,
    'compact_eeg.workflows.head_search': HEAD_SCRIPT,
    'compact_eeg.workflows.shared_radius_search': SHARED_WORKER_SCRIPT,
    'compact_eeg.workflows.design_evaluation': DESIGN_SCRIPT,
    'compact_eeg.workflows.personal_head': PERSONAL_WORKER_SCRIPT,
    'compact_eeg.workflows.electrode_editor': EDITOR_SCRIPT,
}


@pytest.mark.skipif(any(importlib.util.find_spec(name) is None for name in ('numpy', 'scipy', 'threadpoolctl')),
                    reason='the worker modules need numpy, SciPy and threadpoolctl')
@pytest.mark.parametrize('module', list(WORKER_MODULES))
def test_importing_a_worker_loads_no_module_the_static_reading_misses(module):
    output = subprocess.run([sys.executable, '-I', '-c', _LOADED, str(SRC), module], check=True,
                            capture_output=True, text=True, cwd=ROOT, env={**os.environ, 'PYTHONPATH': ''}).stdout
    loaded = {_module_file(name) for name in json.loads(output.strip().splitlines()[-1])}
    # Module-level imports only, from the worker module and its packages.
    bits = module.split('.')
    reached = {_module_file('.'.join(bits[:i])) for i in range(1, len(bits) + 1)}
    stack = list(reached)
    while stack:
        for scope, _module, chain in imports(stack.pop()):
            for file in chain if scope == '<module>' else ():
                if file not in reached:
                    reached.add(file)
                    stack.append(file)
    assert loaded <= reached, sorted(loaded - reached)
    assert _module_file(module) in loaded
