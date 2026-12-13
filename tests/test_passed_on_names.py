"""A name is taken from the module that defines it (phase 4 plan, slice 7, decision 3).

Two use-case modules import names of the science core for their own use: the request rules of the radius search
(``workflows.local_radius_compute``: one constant of the domain, the noise models) and the coordinate evaluation
(``workflows.design_evaluation``: two LMMSE kernels, the metrics engine; the digest of a file too until phase 4,
slice 14). Until this slice
they also gave further names of the core under their own (the search and its domain, the computer, the third
kernel), and code and tests took them there.
No file takes a name of the core through either module now: not in an import, not as an attribute of the module
under an alias, not in a string that names it.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
# {module: the names that are not its own}: what it once passed on and what it imports for its own use.
NOT_ITS_OWN = {
    'local_radius_compute': {'MIN_ADAPTIVE_REGION_ELECTRODES', 'JointSpacing', 'RadiusDomain', 'spacing_neighbours',
                             'ALGORITHM_VERSION', 'SEARCH_BUDGET', 'bounded_radius_search',
                             'select_radius_center_combinations', 'LocalRadiusComputer', 'noise_models'},
    'design_evaluation': {'fixed_estimator_baseline', 'fixed_estimator_retention', 'mismatch_field_retention',
                          'LayoutSearchMetrics', 'sha256_file'},
}
PACKAGE = 'eeglayoutlab.workflows'


def _imports(node: ast.AST, path: Path, aliases: dict[str, str], found: list[str]) -> None:
    """Reads one import statement: a name of ``NOT_ITS_OWN`` taken from its module is a finding, and an alias of
    one of the two modules is remembered (another module under the same alias forgets it)."""
    if isinstance(node, ast.ImportFrom):
        origin = (node.module or '').rsplit('.', 1)[-1]
        for alias in node.names:
            bound = alias.asname or alias.name
            if origin in NOT_ITS_OWN and alias.name in NOT_ITS_OWN[origin]:
                found.append(f'{path}:{node.lineno}: from {node.module} import {alias.name}')
            if alias.name in NOT_ITS_OWN and (node.level or (node.module or '').endswith('workflows')):
                aliases[bound] = alias.name
            else:
                aliases.pop(bound, None)
    elif isinstance(node, ast.Import):
        for alias in node.names:
            module = alias.name.rsplit('.', 1)[-1]
            bound = alias.asname or alias.name
            if module in NOT_ITS_OWN and alias.name.startswith(PACKAGE):
                aliases[bound] = module
            else:
                aliases.pop(bound, None)


def _walk(node: ast.AST, path: Path, aliases: dict[str, str], found: list[str]) -> None:
    """Walks a body in order; a function has the aliases of the module and its own (one name may be two modules in
    two functions of a file)."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.Import, ast.ImportFrom)):
            _imports(child, path, aliases, found)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            _walk(child, path, dict(aliases), found)
        else:
            if isinstance(child, ast.Attribute):
                module = aliases.get(ast.unparse(child.value))
                if module is not None and child.attr in NOT_ITS_OWN[module]:
                    found.append(f'{path}:{child.lineno}: {ast.unparse(child.value)}.{child.attr}')
            _walk(child, path, aliases, found)


def taken(path: Path, text: str) -> list[str]:
    """The uses in ``text`` of a name of ``NOT_ITS_OWN`` through its module."""
    found: list[str] = []
    _walk(ast.parse(text, str(path)), path, {}, found)
    for module, names in NOT_ITS_OWN.items():
        for name in sorted(names):
            for match in re.finditer(r"[\'\"][\w.]*%s\.%s[\'\"]" % (module, name), text):
                found.append(f'{path}: the string {match.group(0)}')
    return found


def test_no_file_takes_a_name_of_the_core_through_the_two_modules():
    found, read = [], 0
    for directory in ('src', 'scripts', 'tests', 'packaging', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
            if path.stem in NOT_ITS_OWN and path.parent.name == 'workflows' or path == Path(__file__):
                continue  # the module's own use of what it imports; this file's examples
            read += 1
            found += taken(path.relative_to(ROOT), path.read_text(encoding='utf-8'))
    assert found == []
    assert read > 300


def test_the_two_modules_import_only_what_they_use():
    """What is left of the names that are not their own is what their code calls: no import is kept to pass on."""
    kept = {'local_radius_compute': {'MIN_ADAPTIVE_REGION_ELECTRODES', 'noise_models'},
            # (``sha256_file`` went in phase 4, slice 14: a result names its worker's code by ``code_identity``.)
            'design_evaluation': {'fixed_estimator_retention', 'mismatch_field_retention', 'LayoutSearchMetrics'}}
    for module, names in NOT_ITS_OWN.items():
        text = (ROOT / 'src/eeglayoutlab/workflows' / f'{module}.py').read_text(encoding='utf-8')
        tree = ast.parse(text)
        imported = {alias.asname or alias.name for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
                    for alias in node.names}
        assert imported & names == kept[module], module
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert kept[module] <= used, module  # each is called or read in the module's own code
        assert '__getattr__' not in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}, module


def test_the_reading_sees_each_way_of_taking_a_name():
    sample = (
        'from eeglayoutlab.workflows.local_radius_compute import RadiusDomain, validate_request\n'
        'from eeglayoutlab.workflows import local_radius_compute as lrc, design_evaluation\n'
        'import eeglayoutlab.workflows.design_evaluation as de\n'
        'from . import local_radius_compute\n'
        'lrc.SEARCH_BUDGET, lrc.validate_request, de.fixed_estimator_baseline(1), design_evaluation.evaluate\n'
        'local_radius_compute.LocalRadiusComputer\n'
        "patch('eeglayoutlab.workflows.design_evaluation.mismatch_field_retention')\n"
        'from eeglayoutlab.core.search.local_radius import SEARCH_BUDGET\n')
    found = taken(Path('sample.py'), sample)
    assert [entry.split(': ', 1)[1] for entry in found] == [
        'from eeglayoutlab.workflows.local_radius_compute import RadiusDomain', 'lrc.SEARCH_BUDGET',
        'de.fixed_estimator_baseline', 'local_radius_compute.LocalRadiusComputer',
        "the string 'eeglayoutlab.workflows.design_evaluation.mismatch_field_retention'"]
