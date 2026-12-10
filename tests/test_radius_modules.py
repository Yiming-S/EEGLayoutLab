"""Where the parts of a radius search live, and that the search module still gives their names.

``compact_eeg.geometry.radius_domain`` is the domain and the spacing rules; ``compact_eeg.workflows.radius_search``
is a request's inputs, scoring engines and result (``LocalRadiusComputer``); ``compact_eeg.local_radius_compute``
keeps the request rules, the centre selection, the constructions and the search. A name has one definition, and the
search module gives the moved ones as the same objects, so its callers and the tests that replace a function there
reach the code that runs. The numbers are checked elsewhere: ``tests/test_local_radius_compute.py`` and the service
tests run the same searches as before the parts were separated.
"""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
import compact_eeg.local_radius_compute as lrc  # noqa: E402
from compact_eeg.geometry import radius_domain  # noqa: E402
from compact_eeg.workflows import radius_search  # noqa: E402

DOMAIN_NAMES = ("MIN_ADAPTIVE_REGION_ELECTRODES", "RadiusDomain", "JointSpacing", "spacing_neighbours",
                "_eligible_pool_by_spacing", "_patch_pool_feasible", "_patch_union_lookup")


def _top_level_imports(path: Path) -> set[str]:
    found = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ImportFrom):
            found.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def _definitions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return ({node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
            | {target.id for node in tree.body if isinstance(node, ast.Assign)
               for target in node.targets if isinstance(target, ast.Name)})


def test_the_search_module_gives_the_moved_names_as_the_same_objects():
    for name in DOMAIN_NAMES:
        assert getattr(lrc, name) is getattr(radius_domain, name), name
    assert lrc.LocalRadiusComputer is radius_search.LocalRadiusComputer
    from compact_eeg.local_radius_compute import LocalRadiusComputer, RadiusDomain  # the old imports
    assert LocalRadiusComputer is radius_search.LocalRadiusComputer and RadiusDomain is radius_domain.RadiusDomain
    assert set(lrc.__all__) <= set(dir(lrc)) | {"LocalRadiusComputer"}
    with pytest.raises(AttributeError, match="has no attribute 'no_such_name'"):
        lrc.no_such_name


def test_each_name_has_one_definition():
    search = _definitions(SRC / "compact_eeg/local_radius_compute.py")
    domain = _definitions(SRC / "compact_eeg/geometry/radius_domain.py")
    workflow = _definitions(SRC / "compact_eeg/workflows/radius_search.py")
    assert set(DOMAIN_NAMES) | {"_integer_vector"} <= domain
    assert workflow >= {"LocalRadiusComputer"} and "LocalRadiusComputer" not in search
    for one, other in ((search, domain), (search, workflow), (domain, workflow)):
        assert one & other == {"__all__"}
    # What stays with the search: the request rules, the centre selection, the constructions and the search.
    assert {"validate_request", "search_seed", "select_radius_center_combinations", "_pack_region_with_backtrack",
            "_exact_construction", "_spacing_compatibility", "bounded_radius_search", "SEARCH_BUDGET",
            "ALGORITHM_VERSION"} <= search


def test_the_domain_is_geometry_only_and_the_search_does_not_import_the_workflow():
    domain = _top_level_imports(SRC / "compact_eeg/geometry/radius_domain.py")
    assert domain == {"__future__", "numpy", "scipy.sparse", "scipy.sparse.csgraph", "..area_budget_study",
                      "..multiregion_geometry"}
    search = _top_level_imports(SRC / "compact_eeg/local_radius_compute.py")
    assert ".geometry.radius_domain" in search and ".scoring" in search
    assert not any("workflows" in name for name in search)  # the workflow imports the search, never the reverse
    workflow = _top_level_imports(SRC / "compact_eeg/workflows/radius_search.py")
    assert {"..local_radius_compute", "..geometry.radius_domain", "..layout_search_metrics"} <= workflow


@pytest.mark.parametrize("first,second", [("compact_eeg.workflows.radius_search", "compact_eeg.local_radius_compute"),
                                          ("compact_eeg.local_radius_compute", "compact_eeg.workflows.radius_search"),
                                          ("compact_eeg.workflows.head_search", "compact_eeg.local_radius_compute")])
def test_the_modules_import_in_either_order(first, second):
    program = (f"import {first}, {second}\n"
               "import compact_eeg.local_radius_compute as lrc, compact_eeg.workflows.radius_search as rs\n"
               "assert lrc.LocalRadiusComputer is rs.LocalRadiusComputer\n"
               "from compact_eeg.local_radius_compute import LocalRadiusComputer\n"
               "print('ok')\n")
    done = subprocess.run([sys.executable, "-c", program], env={"PYTHONPATH": str(SRC), "PATH": ""}, capture_output=True,
                          text=True)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr
