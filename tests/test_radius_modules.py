"""Where the parts of a radius search live, and that their old home still gives their public names.

``eeglayoutlab.core.geometry.radius_domain`` is the domain and the spacing rules; ``eeglayoutlab.core.search.local_radius`` the
search with its version, budget, centre selection and constructions; ``eeglayoutlab.workflows.radius_search`` a
request's inputs, scoring engines and result (``LocalRadiusComputer``); ``eeglayoutlab.workflows.local_radius_compute`` keeps
the request rules and gives the public names of the others as the same objects. A name has one definition. The
helpers a module keeps to itself are not given by the old home, so a test that replaces one names the module that
runs it and a stale replacement fails instead of doing nothing. The numbers are checked elsewhere:
``tests/test_local_radius_compute.py`` and the service tests run the same searches as before the parts were separated.
"""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
import eeglayoutlab.workflows.local_radius_compute as lrc  # noqa: E402
from eeglayoutlab.core.geometry import radius_domain  # noqa: E402
from eeglayoutlab.core.search import local_radius  # noqa: E402
from eeglayoutlab.workflows import radius_search  # noqa: E402

DOMAIN_PUBLIC = ("MIN_ADAPTIVE_REGION_ELECTRODES", "RadiusDomain", "JointSpacing", "spacing_neighbours")
DOMAIN_PRIVATE = ("_integer_vector", "_eligible_pool_by_spacing", "_patch_pool_feasible", "_patch_union_lookup")
SEARCH_PUBLIC = ("ALGORITHM_VERSION", "SEARCH_BUDGET", "select_radius_center_combinations", "bounded_radius_search")
SEARCH_PRIVATE = ("EXACT_CONSTRUCTION_BLOCK_ROWS", "EXACT_CONSTRUCTION_CHECK_NODES", "_signal_aware_center_shortlist",
                  "_pack_region_with_backtrack", "_spacing_compatibility", "_NodeBudgetReached", "_ConstructionStopped",
                  "_exact_construction", "_initial_adaptive_layout", "_neighbor_center_proposals", "_best_field_move")
REQUEST_RULES = ("ELECTRODE_COUNTS", "MASK_ROIS", "FREE_ROIS", "TIME_LIMIT_SECONDS", "TIME_LIMIT_RANGE_SECONDS",
                 "TIME_LIMIT_MEMBER", "SEED", "SEED_NAMESPACE", "check_time_limit", "stop_last", "split_time_limit",
                 "validate_request", "search_seed", "request_rois")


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


def test_the_request_rules_give_their_own_names_and_none_of_the_search():
    """Until phase 4, slice 7 the module of the request rules also gave the public names of the search, of its
    domain and the computer under its own name. A name is taken where it is defined now, so a replacement of one
    here would replace nothing: there is none to replace."""
    used = {"MIN_ADAPTIVE_REGION_ELECTRODES"}  # the one name of the domain the rules use themselves
    for name in (*DOMAIN_PUBLIC, *DOMAIN_PRIVATE, *SEARCH_PUBLIC, *SEARCH_PRIVATE, "LocalRadiusComputer"):
        assert hasattr(lrc, name) == (name in used), name
    assert getattr(lrc, "MIN_ADAPTIVE_REGION_ELECTRODES") is radius_domain.MIN_ADAPTIVE_REGION_ELECTRODES
    assert all(hasattr(radius_domain, name) for name in DOMAIN_PUBLIC)
    assert all(hasattr(local_radius, name) for name in SEARCH_PUBLIC)
    with pytest.MonkeyPatch.context() as patch, pytest.raises(AttributeError):
        patch.setattr(lrc, "_exact_construction", None)
    assert set(lrc.__all__) <= set(REQUEST_RULES) and not hasattr(lrc, "__getattr__")
    with pytest.raises(AttributeError, match="has no attribute 'no_such_name'"):
        lrc.no_such_name


def test_each_name_has_one_definition():
    rules = _definitions(SRC / "eeglayoutlab/workflows/local_radius_compute.py")
    search = _definitions(SRC / "eeglayoutlab/core/search/local_radius.py")
    domain = _definitions(SRC / "eeglayoutlab/core/geometry/radius_domain.py")
    workflow = _definitions(SRC / "eeglayoutlab/workflows/radius_search.py")
    assert domain == {*DOMAIN_PUBLIC, *DOMAIN_PRIVATE, "__all__"}
    assert search == {*SEARCH_PUBLIC, *SEARCH_PRIVATE, "__all__"}
    assert rules == {*REQUEST_RULES, "__all__"}
    assert workflow == {"LocalRadiusComputer", "__all__"}
    modules = (rules, search, domain, workflow)
    for i, one in enumerate(modules):
        for other in modules[i + 1:]:
            assert one & other == {"__all__"}


def test_the_domain_is_geometry_only_and_the_search_does_not_import_the_workflow():
    # Since phase 4, slice 6 the domain and the search are modules of the science core (``eeglayoutlab.core``) and
    # import nothing outside it; the request rules and the workflow (``eeglayoutlab.workflows`` since slice 7) import them.
    domain = _top_level_imports(SRC / "eeglayoutlab/core/geometry/radius_domain.py")
    assert domain == {"__future__", "numpy", "scipy.sparse", "scipy.sparse.csgraph", "..search.area_budget_study",
                      ".multiregion_geometry"}
    # The search stands on the domain, the engine's scores and the scoring rules: no request, no file, no workflow.
    search = _top_level_imports(SRC / "eeglayoutlab/core/search/local_radius.py")
    assert search == {"__future__", "itertools", "math", "time", "numpy", ".area_budget_study",
                      "..geometry.radius_domain", "..metrics.layout_search_metrics", "..geometry.multiregion_geometry",
                      ".multiregion_search", "..metrics.scoring"}
    # The request rules search nothing and import nothing of the search; of the domain, the one constant they use.
    rules = _top_level_imports(SRC / "eeglayoutlab/workflows/local_radius_compute.py")
    assert rules == {"__future__", "hashlib", "json", "math", "numpy", "..core.geometry.radius_domain",
                     "..core.metrics"}
    # The workflow imports them, never the reverse; the core names nothing of the package it left.
    assert not any("workflows" in name or "compact_eeg" in name for name in (*search, *rules, *domain))
    workflow = _top_level_imports(SRC / "eeglayoutlab/workflows/radius_search.py")
    assert {".local_radius_compute", "..core.search.local_radius", "..core.geometry.radius_domain",
            "..core.metrics.layout_search_metrics"} <= workflow


@pytest.mark.parametrize("first,second", [("eeglayoutlab.workflows.radius_search", "eeglayoutlab.workflows.local_radius_compute"),
                                          ("eeglayoutlab.workflows.local_radius_compute", "eeglayoutlab.workflows.radius_search"),
                                          ("eeglayoutlab.workflows.head_search", "eeglayoutlab.workflows.local_radius_compute"),
                                          ("eeglayoutlab.core.search.local_radius", "eeglayoutlab.workflows.radius_search")])
def test_the_modules_import_in_either_order(first, second):
    program = (f"import {first}, {second}\n"
               "import eeglayoutlab.workflows.local_radius_compute as lrc, eeglayoutlab.workflows.radius_search as rs\n"
               "assert rs.LocalRadiusComputer.__module__ == rs.__name__ and not hasattr(lrc, 'LocalRadiusComputer')\n"
               "from eeglayoutlab.workflows.radius_search import LocalRadiusComputer\n"
               "print('ok')\n")
    done = subprocess.run([sys.executable, "-c", program], env={"PYTHONPATH": str(SRC), "PATH": ""}, capture_output=True,
                          text=True)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr
