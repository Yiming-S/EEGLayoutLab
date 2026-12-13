"""The search on another head (plan 0005 slice 15, ``eeglayoutlab.workflows.head_search``).

The first tests run anywhere. The native ones read the QA scratch root's published Ernie bank and the ixi002 and
ixi035 packages and tables (read-only; never the checkout's results) and are skipped without them: the K8 AL+AR 35 mm
search on ixi002 and its re-evaluation, ixi035 at 10 mm, the spacing cover at 4 to 12 mm, a personal-style folder, the
refusals and the worker process, whose peak memory stays below 4 GiB.
"""
from __future__ import annotations

import ast
import gc
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.adapters import code_identity  # noqa: E402
from eeglayoutlab.forward import head_package as hp  # noqa: E402
from eeglayoutlab.jobs import launch  # noqa: E402
from eeglayoutlab.workflows import head_search as hs  # noqa: E402
from eeglayoutlab.workflows import personal_head as ph  # noqa: E402

SCRATCH = ROOT / "artifacts/qa-k-channel-2026-11-28"  # the QA scratch root of plan 0005 (never the checkout's results)
K8 = {"region_count": 2, "radius_mm": 35, "mode": "preset", "mask_codes": ["AL", "AR"], "electrode_count": 8}
PERSONAL = "personal-0123456789ab"
GIB = 1 << 30
# The code of a head search (phase 4 plan, slice 5): the import closure of its worker, by module name. Beside the
# radius worker's modules it holds what only a head search imports, ``personal_head`` among it for every head (its
# import is inside a function: the closure follows it whether the head is read from a personal folder or not).
# ``personal_head`` imports the coordinate evaluation, so the evaluation is of this closure with what it imports
# (its robustness protocol, the LMMSE kernels, the reception forward provider). The radius worker's closure held
# those too until the evaluation was split (phase 4, slice 7): a data prior read the bank through that module.
HEAD_WORKER = "run_head_radius_compute"
HEAD_ONLY = {"eeglayoutlab.workflows.head_search", "eeglayoutlab.workflows.personal_head",
             "eeglayoutlab.workers.run_head_radius_compute",
             "eeglayoutlab.workflows.design_evaluation", "eeglayoutlab.workflows.design_robustness",
             "eeglayoutlab.core.evaluation", "eeglayoutlab.core.evaluation.lmmse",
             "eeglayoutlab.forward.reception_forward_provider", "eeglayoutlab.adapters.runtime_identity"}
NATIVE = pytest.mark.skipif(
    not all((SCRATCH / "results/v2/heads" / head / "table.json").is_file() for head in ("ixi002", "ixi035")),
    reason="needs the QA scratch root's bank and the ixi002 and ixi035 packages and tables")


def worker_module(root):
    """The head worker (``eeglayoutlab.workers.run_head_radius_compute``) loaded afresh, with ``root`` as its ROOT."""
    spec = importlib.util.spec_from_file_location("run_head_radius_compute",
                                                  ROOT / "src/eeglayoutlab/workers/run_head_radius_compute.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = Path(root)
    return module


def run_main(module, monkeypatch, capsys, raw, argv=()):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(raw)))
    status = module.main(list(argv))
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    return status, lines


# --- Without data ----------------------------------------------------------------------------------------------

def test_split_request_needs_a_head_and_refuses_a_data_prior():
    head, rest = hs.split_request({**K8, "head_id": "ixi002"})
    assert head == "ixi002" and rest == K8
    with pytest.raises(ValueError):
        hs.split_request(K8)
    with pytest.raises(ValueError):
        hs.split_request({**K8, "head_id": "IXI002"})
    with pytest.raises(ValueError, match=hs.HEAD_DATA_PRIOR):
        hs.split_request({**K8, "head_id": "ixi002", "data_prior": {"schema": "x"}})


def test_site_needs_follow_the_balanced_and_adaptive_allocations():
    assert hs.site_needs(K8) == [("AL", 4), ("AR", 4)]
    assert hs.site_needs({**K8, "electrode_count": 9}) == [("AL", 5), ("AR", 4)]
    assert hs.site_needs({**K8, "allocation_mode": "adaptive", "electrode_count": 16}) == [("AL", 4), ("AR", 4)]
    assert hs.site_needs({"region_count": 4, "radius_mm": 20, "mode": "whole_surface"}) == [("whole_surface", 64)]
    assert len(hs.SITE_ROIS) == 11


def test_spacing_cover_drops_the_most_conflicted_candidate_first():
    # 0-1 and 1-2 are 10 mm apart on Ernie and 2.5 mm on the head (under 3 mm at 4 mm); 0-2 are 5 mm apart on the
    # head and 3 is far from all. Candidate 1 covers both pairs.
    ernie = np.array([[0, 0, 0], [10, 0, 0], [20, 0, 0], [50, 0, 0]], float)
    head = np.array([[0, 0, 0], [2.5, 0, 0], [5, 0, 0], [50, 0, 0]], float)
    drop, pairs = hs.spacing_cover(ernie, head, np.zeros(4), np.ones(4, bool), 4)
    assert pairs == 2 and drop.tolist() == [False, True, False, False]
    # A pair close on Ernie too is no conflict: the spacing check of the search keeps it apart.
    drop, pairs = hs.spacing_cover(head, head, np.zeros(4), np.ones(4, bool), 4)
    assert pairs == 0 and not drop.any()
    # A tie goes to the larger projection distance, then to the lower index; a candidate not kept never conflicts.
    two = np.array([[0, 0, 0], [10, 0, 0]], float), np.array([[0, 0, 0], [1, 0, 0]], float)
    assert hs.spacing_cover(*two, np.array([0., 2.]), np.ones(2, bool), 4)[0].tolist() == [False, True]
    assert hs.spacing_cover(*two, np.zeros(2), np.ones(2, bool), 4)[0].tolist() == [True, False]
    assert hs.spacing_cover(*two, np.zeros(2), np.array([True, False]), 4)[1] == 0


def test_rebound_members_are_set_by_the_radius_computer():
    source = (ROOT / "src/eeglayoutlab/workflows/radius_search.py").read_text()
    computer = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.ClassDef) and node.name == "LocalRadiusComputer")
    assigned = {target.attr for node in ast.walk(computer) if isinstance(node, (ast.Assign, ast.AnnAssign))
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                for target in ([target] if not isinstance(target, ast.Tuple) else target.elts)
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                and target.value.id == "self"}
    assert set(hs._REBOUND) <= assigned


# What the search of the radius computer reads of the computer, by whose it is. A head search runs that search on
# another head: the head's members are bound again, the template's (the scalp the regions are defined on, the source
# count, where the files are) stay.
OF_THE_HEAD = {"bank_ids", "hc", "hb", "candidate_xyz_mm", "reference_xyz_mm", "weights", "generation_weights",
               "source_xyz_mm", "generation_xyz_mm", "engine", "_engines", "_baselines"}
OF_THE_TEMPLATE = {"vertices", "adjacency", "areas", "masks", "centers", "n", "root", "code_root", "worker", "provenance"}


def _members(source, name, methods, context):
    """The members of ``self`` that the named methods of class ``name`` read (``ast.Load``) or bind (``ast.Store``)."""
    computer = next(node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == name)
    return {node.attr for method in computer.body if isinstance(method, ast.FunctionDef) and method.name in methods
            for node in ast.walk(method) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "self" and isinstance(node.ctx, context)}


def test_a_head_search_binds_every_member_of_the_head_again():
    """Ernie's fields, weights and coordinates have the shapes of a head's, so a member that a head search left as it
    was would be read without a word. Every member the search reads is the head's, and ``_derive_bank`` binds it, or
    the template's; a member added to the computer joins one side here (phase 4 plan, slice 8)."""
    base = (ROOT / "src/eeglayoutlab/workflows/radius_search.py").read_text()
    head = (ROOT / "src/eeglayoutlab/workflows/head_search.py").read_text()
    search = ("engine_for", "_localize", "compute")
    assert _members(base, "LocalRadiusComputer", search, ast.Load) == OF_THE_HEAD | OF_THE_TEMPLATE | {"engine_for", "_localize"}
    bound = _members(head, "HeadRadiusComputer", ("_derive_bank",), ast.Store)
    assert OF_THE_HEAD <= bound and not OF_THE_TEMPLATE & bound
    assert OF_THE_HEAD <= set(hs._REBOUND)
    # The reading sees a member that is left out, and one the search starts to read.
    left = head.replace('self.weights, self.generation_weights = sources["source_area_weights"], sources["generation_area_weights"]',
                        'self.weights = sources["source_area_weights"]')
    assert left != head and OF_THE_HEAD - _members(left, "HeadRadiusComputer", ("_derive_bank",), ast.Store) == {"generation_weights"}
    more = base.replace("    def _localize(self, field, layout_id,", "    def _localize(self, field, layout_id, extra=None,", 1) \
               .replace("        engine, weights, generation = self.engine_for(model, prior) if prior is not None",
                        "        self.normals\n        engine, weights, generation = self.engine_for(model, prior) if prior is not None", 1)
    assert "normals" in _members(more, "LocalRadiusComputer", search, ast.Load)


def test_worker_refuses_a_data_prior_and_a_folder_of_another_head(monkeypatch, capsys, tmp_path):
    # Both refusals come before any data is read; ROOT is an empty folder.
    module = worker_module(tmp_path)
    status, lines = run_main(module, monkeypatch, capsys, {**K8, "head_id": "ixi002", "data_prior": {"schema": "x"}})
    assert status == 2 and lines == [{"type": "error", "code": "invalid_request", "message": hs.HEAD_DATA_PRIOR}]
    folder = tmp_path / PERSONAL
    (folder / "results/v2/heads" / PERSONAL).mkdir(parents=True)
    (folder / "results/v2/heads" / PERSONAL / "package.json").write_text("{}")
    status, lines = run_main(module, monkeypatch, capsys, {**K8, "head_id": "personal-111111111111"},
                             ["--head-root", str(folder)])
    assert status == 2 and lines == [{"type": "error", "code": "invalid_request", "message": ph.MISMATCH}]
    status, lines = run_main(module, monkeypatch, capsys, {**K8, "head_id": PERSONAL},
                             ["--head-root", str(tmp_path / "personal-222222222222")])
    assert status == 2 and lines == [{"type": "error", "code": "invalid_request", "message": ph.NOT_READY}]


@pytest.mark.parametrize("limit", [29, 901, 12.5, True, "60"])
def test_worker_refuses_a_time_limit_out_of_range_before_any_data(monkeypatch, capsys, tmp_path, limit):
    # Batch 3: the run's wall-clock limit is split off the input object first; ROOT is an empty folder.
    module = worker_module(tmp_path)
    status, lines = run_main(module, monkeypatch, capsys, {**K8, "head_id": "ixi002", "time_limit_seconds": limit})
    assert status == 2 and lines == [{"type": "error", "code": "invalid_request",
                                      "message": "time_limit_seconds must be an integer from 30 to 900"}]


@pytest.mark.parametrize(("extra", "limit"), [({}, 135), ({"time_limit_seconds": None}, 135),
                                              ({"time_limit_seconds": 30}, 30),
                                              ({"time_limit_seconds": 900.0}, 900)])
def test_worker_hands_the_time_limit_to_the_search_and_not_to_the_request(monkeypatch, capsys, tmp_path, extra,
                                                                          limit):
    calls = []

    class Computer:
        def __init__(self, root, head_id, spacing_mm, head_root, progress):
            calls.append(("init", head_id, spacing_mm, head_root))

        def refusal(self, request):
            calls.append(("refusal", request))

        def compute(self, raw, progress, *, time_limit_seconds):
            calls.append(("compute", raw, time_limit_seconds))
            return {"status": "completed"}
    module = worker_module(tmp_path)
    monkeypatch.setattr(module, "HeadRadiusComputer", Computer)
    status, lines = run_main(module, monkeypatch, capsys, {**K8, "head_id": "ixi002", **extra})
    assert status == 0 and lines[-1]["type"] == "result" and lines[-1]["result"]["status"] == "completed"
    assert calls[0] == ("init", "ixi002", 4, None) and "time_limit_seconds" not in calls[1][1]
    assert calls[2] == ("compute", {**K8, "head_id": "ixi002"}, limit)
    assert type(calls[2][2]) is int


@pytest.mark.parametrize("limit", [None, 30, 900])
def test_the_head_computer_hands_the_time_limit_to_the_radius_search(monkeypatch, limit):
    from eeglayoutlab.workflows import radius_search
    seen = {}

    class Stop(Exception):
        pass

    def recording(self, raw, progress, **kwargs):
        seen.update(raw=raw, **kwargs)
        raise Stop
    monkeypatch.setattr(radius_search.LocalRadiusComputer, "compute", recording)
    monkeypatch.setattr(hs.HeadRadiusComputer, "refusal", lambda self, request: None)
    machine = object.__new__(hs.HeadRadiusComputer)
    machine.head_id, machine.spacing_mm = "ixi002", 4
    with pytest.raises(Stop):
        machine.compute({**K8, "head_id": "ixi002"}, time_limit_seconds=limit)
    assert seen == {"raw": K8, "enable_localization_proxy": True, "time_limit_seconds": limit}


# --- Native: the scratch root's ixi002 and ixi035 ------------------------------------------------------------------

def computer(head_id, spacing_mm=4, head_root=None):
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=2):
        return hs.HeadRadiusComputer(SCRATCH, head_id, spacing_mm, head_root, code_root=ROOT)


def search(machine, request):
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=2):
        return machine.compute(request)


@pytest.fixture(scope="module")
def ixi002_k8():
    """The K8 AL+AR 35 mm search on ixi002 and what the checks need of its computer, which is then freed."""
    from eeglayoutlab.workflows.local_radius_compute import validate_request
    captured = {}
    real = hs.spacing_cover

    def recording(*args):
        captured["cover"] = tuple(np.array(value, copy=True) if isinstance(value, np.ndarray) else value
                                  for value in args)
        return real(*args)
    from eeglayoutlab.workflows import radius_search as rs
    engines, members = [], []
    real_engine, real_member = hs.LayoutSearchMetrics, np.lib.npyio.NpzFile.__getitem__

    def counting_engine(*args, **kwargs):
        engines.append(np.shape(args[0]))
        return real_engine(*args, **kwargs)

    def recording_member(self, key):
        members.append((Path(str(getattr(self.zip, "filename", ""))).name, key))
        return real_member(self, key)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(hs, "spacing_cover", recording)
        patch.setattr(hs, "LayoutSearchMetrics", counting_engine)
        patch.setattr(rs, "LayoutSearchMetrics", counting_engine)
        patch.setattr(np.lib.npyio.NpzFile, "__getitem__", recording_member)
        machine = computer("ixi002")
    result = search(machine, {**K8, "head_id": "ixi002"})
    selected = np.searchsorted(machine.ernie_index, result["layout"]["candidateBankIndices"])
    request = validate_request(K8)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(hs, "SHARE_FLOOR", 0.95)
        share_refusal = machine.refusal(request)
    machine.head_sites["AR"] = (machine.head_sites["AR"][0], 1)
    capacity_refusal = machine.refusal(request)
    data = {"result": result, "h": machine.hc[selected].copy(), "hb": machine.hb.copy(),
            "kept_ids": machine.ernie_index.copy(), "kept_vertices": machine.bank_ids.copy(),
            "masks": [np.array(machine.masks[hs.SITE_ROIS[code]], bool) for code in K8["mask_codes"]],
            "ernie_xyz": machine.ernie_candidate_xyz_mm.copy(), "head_xyz": machine.candidate_xyz_mm[selected].copy(),
            "rebound": all(hasattr(machine, name) for name in hs._REBOUND), "cover": captured["cover"],
            "share_refusal": share_refusal, "capacity_refusal": capacity_refusal,
            "engines": engines, "members": members}
    del machine
    gc.collect()
    return data


@pytest.mark.native_runtime
@NATIVE
def test_k8_search_on_ixi002_keeps_ernie_coordinates_and_the_prototype_scores(ixi002_k8):
    from scipy.spatial.distance import pdist
    result = ixi002_k8["result"]
    head = result["provenance"]["head_search"]
    assert result["status"] == "completed" and result["request"] == {**K8, "head_id": "ixi002"}
    assert list(result["request"])[-1] == "head_id"
    assert head["candidates"]["kept"] == 4703
    assert head["candidates"]["dropped"]["projection_over_10mm"] == 13
    assert head["candidates"]["dropped"]["spacing_cover"] == 131
    assert [(r["site"], r["kept_candidates"], r["ernie_candidates"]) for r in head["regions"]] == [
        ("AL", 820, 861), ("AR", 764, 835)]
    metrics = result["metrics"]
    assert metrics["field_relative"] == .6258903558216228
    assert metrics["sensitivity_tail"] == .1935638752974996
    assert metrics["localization_relative"] == .21703824213215728
    assert result["provenance"]["search_seed"] == 741392345
    xyz = np.asarray(result["layout"]["xyzMm"])
    assert np.array_equal(xyz, ixi002_k8["ernie_xyz"][result["layout"]["candidateBankIndices"]])
    assert pdist(xyz).min() >= 4 - 1e-7 and pdist(ixi002_k8["head_xyz"]).min() >= 3 - 1e-7
    assert head["layout_on_head"]["minimum_spacing_mm"] >= 3 - 1e-7
    # The code is the head worker's closure under the code root, by module name: the radius worker's modules but its
    # entry, and what only a head search imports, then the resources they declare (phase 4, slice 13, step 3), named
    # under the package's resources. No path of the root is among the names.
    code = result["provenance"]["code_sha256"]
    assert code == code_identity.digests(ROOT, HEAD_WORKER)
    assert list(code) == list(code_identity.files(ROOT, HEAD_WORKER))
    assert list(code)[:len(code_identity.modules(ROOT, HEAD_WORKER))] == list(code_identity.modules(ROOT, HEAD_WORKER))
    radius = set(code_identity.files(ROOT, "run_local_radius_compute"))
    assert set(code) - radius == HEAD_ONLY and radius - set(code) == {"eeglayoutlab.workers.run_local_radius_compute"}
    assert {"eeglayoutlab.forward.head_package", "eeglayoutlab.forward.scalp_node_table",
            "eeglayoutlab.forward.forward_pilot", "eeglayoutlab.workflows"} <= set(code)
    assert not any(name.endswith(".py") or ("/" in name and not name.startswith("eeglayoutlab/resources/"))
                   for name in code)
    text = json.dumps(head)
    assert str(SCRATCH) not in text and str(ROOT) not in text and '"/' not in text
    assert ixi002_k8["rebound"]


@pytest.mark.native_runtime
@NATIVE
def test_the_computer_never_reads_ernies_fields_and_builds_the_heads_engine_only(ixi002_k8):
    # Batch 3 (C2): LocalRadiusComputer(ernie_fields=False) leaves Ernie's candidate and reference fields in the bank
    # file; the only engine is the head's, built from the table's fields at the kept candidates.
    bank = {key for name, key in ixi002_k8["members"] if name == "multiregion_forward_bank.npz"}
    assert "source_area_weights" in bank and "dictionary_source_count" in bank
    assert not bank & {"candidate_leadfield_v_per_am", "reference_leadfield_v_per_am"}
    assert ixi002_k8["engines"] == [(len(ixi002_k8["kept_ids"]), hp.DICTIONARY_COUNT)]


@pytest.mark.native_runtime
@NATIVE
def test_diagnostics_hold_ernie_bank_indices_and_the_provenance_names_the_head(ixi002_k8):
    """Review fix: the initial and final snapshots and the trace hold Ernie bank indices, as the layout does (the
    reproducibility bundle reads the snapshots as rows of Ernie's bank), so the initial layout lies in its regions on
    Ernie; the provenance names the head, and ``candidate_count`` stays the size of Ernie's bank."""
    result = ixi002_k8["result"]
    kept, vertices, masks = ixi002_k8["kept_ids"], ixi002_k8["kept_vertices"], ixi002_k8["masks"]
    diagnostics = result["diagnostics"]
    assert diagnostics["final"]["candidate_bank_indices"] == result["layout"]["candidateBankIndices"]
    for snapshot in (diagnostics["initial"], diagnostics["final"]):
        indices = np.asarray(snapshot["candidate_bank_indices"])
        assert np.isin(indices, kept).all()
        rows = np.searchsorted(kept, indices)
        assert all(masks[label][vertex] for vertex, label in zip(vertices[rows], snapshot["region_indices"]))
    moved = [move[name] for move in diagnostics["trace"] for name in ("old_bank_row", "new_bank_row") if name in move]
    assert moved and np.isin(moved, kept).all()
    provenance = result["provenance"]
    assert provenance["head_model"].startswith("head ixi002, ") and provenance["candidate_count"] == 5387
    assert provenance["limitations"][-1] == hs.LIMITATION.format("ixi002")
    assert "Ernie single template" not in json.dumps(provenance)


@pytest.mark.native_runtime
@NATIVE
def test_reevaluation_on_ixi002_gives_the_search_fields(ixi002_k8):
    from threadpoolctl import threadpool_limits
    from eeglayoutlab.forward import bank as forward_bank
    from eeglayoutlab.workflows import design_evaluation as de
    result = ixi002_k8["result"]
    layout = result["layout"]
    design = {"schema": "eeg-electrode-design/1", "coordinate_system": "ernie_native_mm", "unit": "mm",
              "name": "head-search-k8", "xyz_mm": layout["xyzMm"], "region_indices": layout["regionIndices"]}
    with threadpool_limits(limits=1):
        evaluation = de.evaluate({"action": "evaluate", "design": design, "radius_mm": 6, "seed": 42,
                                  "head_id": "ixi002"}, root=SCRATCH)
        loaded = forward_bank.load_bank(SCRATCH)[0]
        forward, _ = de.head_space(SCRATCH, "ixi002", np.asarray(layout["xyzMm"]), loaded, lambda *a: None, 4)
    nominal, metrics = evaluation["nominal"], result["metrics"]
    assert nominal["reference_field_absolute"] == metrics["reference_field_absolute"]
    assert nominal["sensitivity_tail"] == metrics["sensitivity_tail"]
    assert abs(nominal["field_relative"] - metrics["field_relative"]) <= 1e-13 * metrics["field_relative"]
    assert forward.sources.head_id == "ixi002"  # the head's own sources, fields and space
    assert np.array_equal(forward.electrodes.potentials, ixi002_k8["h"])
    assert np.array_equal(forward.reference.potentials, ixi002_k8["hb"])
    assert np.array_equal(forward.electrodes.xyz_mm, ixi002_k8["head_xyz"])


@pytest.mark.native_runtime
@NATIVE
def test_spacing_cover_sizes_and_guarantee_at_every_spacing(ixi002_k8):
    from scipy.spatial import cKDTree
    ernie, head, projection, kept, spacing = ixi002_k8["cover"]
    assert spacing == 4
    sizes = {}
    for s in (4, 6, 8, 10, 12):
        drop, _pairs = hs.spacing_cover(ernie, head, projection, kept, s)
        sizes[s] = int(drop.sum())
        left = np.flatnonzero(kept & ~drop)
        pairs = np.array(sorted(cKDTree(head[left]).query_pairs(hp.LAYOUT_SPACING_FRACTION * s - 1e-7)),
                         dtype=np.int64).reshape(-1, 2)
        pairs = left[pairs]
        on_head = np.linalg.norm(head[pairs[:, 0]] - head[pairs[:, 1]], axis=1)
        on_ernie = np.linalg.norm(ernie[pairs[:, 0]] - ernie[pairs[:, 1]], axis=1)
        assert not np.any((on_head < hp.LAYOUT_SPACING_FRACTION * s - 1e-7) & (on_ernie >= s - 1e-7))
    assert sizes == {4: 131, 6: 132, 8: 122, 10: 107, 12: 100}


@pytest.mark.native_runtime
@NATIVE
def test_quota_refusals_name_the_first_failing_site(ixi002_k8):
    share = ixi002_k8["share_refusal"]
    assert share["code"] == "head_region_share" and share["site"] == "AR"
    assert (share["kept"], share["candidates"], share["needed"]) == (764, 835, 4)
    assert share["share"] == 764 / 835
    capacity = ixi002_k8["capacity_refusal"]
    assert capacity == {"code": "head_region_capacity", "site": "AR", "kept": 1, "needed": 4, "candidates": 835,
                        "share": 1 / 835}


@pytest.mark.native_runtime
@NATIVE
def test_k8_at_10_mm_on_ixi035():
    machine = computer("ixi035", 10)
    try:
        result = search(machine, {**K8, "min_spacing_mm": 10, "head_id": "ixi035"})
    finally:
        del machine
        gc.collect()
    assert result["status"] == "completed" and round(result["metrics"]["field_relative"], 4) == .6779
    assert [(r["site"], round(r["share"], 4)) for r in result["provenance"]["head_search"]["regions"]] == [
        ("AL", .9710), ("AR", .9617)]


def clone(source, target):
    """An APFS clone (``cp -c``) where the file system has them, else a copy."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        subprocess.run(["cp", "-c", str(source), str(target)], check=True)
    else:
        shutil.copy2(source, target)


def clone_head(head_id, root):
    """The scratch root's package and table of ``head_id`` cloned under ``root/results/v2/heads/<id>``."""
    source = SCRATCH / "results/v2/heads" / head_id
    pointer = json.loads((source / "table.json").read_text())
    target = root / "results/v2/heads" / head_id
    for name in (*hp.FILES, "package.json", "table.json"):
        clone(source / name, target / name)
    for path in (source / "table" / pointer["table_id"]).iterdir():
        clone(path, target / "table" / pointer["table_id"] / path.name)


@pytest.mark.native_runtime
@NATIVE
def test_a_head_read_from_a_personal_folder_has_the_same_fields(tmp_path):
    folder = tmp_path / PERSONAL
    clone_head("ixi002", folder)
    machine = computer("ixi002", 4, folder)
    try:
        digest = hashlib.sha256(np.ascontiguousarray(machine.hc).tobytes()).hexdigest()
        code = dict(machine.code_sha256)
    finally:
        del machine
        gc.collect()
    assert digest == "425e948193ac8183201c814f2dde63c90473b125c5611ebfa0fae6f12b762e15"
    # The code of a head read from a personal folder is the head worker's closure, which holds ``personal_head`` for
    # every head: no module is added for the folder.
    assert code == code_identity.digests(ROOT, HEAD_WORKER) and HEAD_ONLY <= set(code)
    assert set(code) == set(code_identity.files(ROOT, HEAD_WORKER))


@pytest.mark.native_runtime
@NATIVE
def test_the_worker_process_gives_the_same_result_below_4_gib(ixi002_k8, tmp_path):
    # A root R' of this checkout's code and the scratch root's data (links, read only): the worker reads its code
    # identity from R', so the scratch root needs no copy of the slice's code. Its source tree is a link to this
    # checkout's: the worker, a module of it, still takes R' as its root (two levels above ``eeglayoutlab`` as the
    # import path names it), where a script took the place of its own copy in R'/scripts. A head package must lie
    # inside the root, so ixi002 is a clone.
    root = tmp_path / "root"
    (root / "scripts").mkdir(parents=True)
    for script in (ROOT / "scripts").iterdir():
        if script.is_file():
            shutil.copy2(script, root / "scripts" / script.name)
    (root / "src").symlink_to(ROOT / "src")
    for entry in SCRATCH.iterdir():
        if entry.name not in ("src", "scripts", "results") and not entry.name.startswith("."):
            (root / entry.name).symlink_to(entry)
    for parent in ("results", "results/v2"):
        (root / parent).mkdir(exist_ok=True)
        for entry in (SCRATCH / parent).iterdir():
            if entry.name in ("v2", "heads") or entry.name.startswith("."):
                continue
            if entry.is_file():
                clone(entry, root / parent / entry.name)
            else:
                (root / parent / entry.name).symlink_to(entry)
    clone_head("ixi002", root)
    worker = "src/eeglayoutlab/workers/run_head_radius_compute.py"
    done = subprocess.run([sys.executable, "-u", *launch.target(str(root), worker)],
                          input=json.dumps({**K8, "head_id": "ixi002"}), capture_output=True, text=True,
                          env=launch.environment(str(root), worker, os.environ), cwd=root, timeout=600, check=False)
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    lines = [json.loads(line) for line in done.stdout.splitlines() if line]
    assert [line["message"] for line in lines if line.get("stage") == "head"] == ["映射候选电极位置到头模 ixi002"]
    worker, expected = lines[-1]["result"], ixi002_k8["result"]
    for name in ("request", "status", "layout", "metrics", "geometry"):
        assert worker[name] == expected[name], name
    assert worker["provenance"]["head_search"] == expected["provenance"]["head_search"]
    # The worker read its closure under R', whose sources are this checkout's: module for module the digests of the
    # computer that was given this checkout as its code root.
    assert worker["provenance"]["code_sha256"] == expected["provenance"]["code_sha256"]
    assert list(worker["provenance"]["code_sha256"]) == list(code_identity.files(ROOT, HEAD_WORKER))
    assert HEAD_ONLY <= set(worker["provenance"]["code_sha256"])
    assert peak < 4 * GIB
