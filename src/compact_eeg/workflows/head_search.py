"""Radius search on another head (plan 0005 slice 15).

The search itself is ``workflows.radius_search.LocalRadiusComputer``'s, unchanged: ``HeadRadiusComputer`` loads Ernie's
surface, admission and bank metadata as that class does, without Ernie's lead fields or engine
(``ernie_fields=False``), then rebinds the members the search reads so that the candidates are scored on another head
(an R head ``R/results/v2/heads/<id>`` or a personal head of the workspace, read from its folder P). The candidate
patches, centres, regions and the spacing rule stay on Ernie's surface; the fields, the sources, the reference, the
spatial noise kernel and localization are the head's (the cross-head protocol of ``design_evaluation.head_space``).

The bank is derived when the computer starts, never stored (spec decision B1). An Ernie candidate is kept when it is
admissible on Ernie, ``head_package.map_points`` puts it within ``LAYOUT_PROJECTION_LIMIT_MM`` of the head's scalp,
the vertices that carry it pass the head's admissibility mask and are rows of the head's scalp-node table, and the
spacing cover (``spacing_cover``, decision B2) keeps it: two candidates at least s apart on Ernie that map closer
than ``LAYOUT_SPACING_FRACTION`` x s on the head would give a layout that its own re-evaluation on the head refuses,
so the cover drops the fewest it can, greedily. Region masks follow the Ernie candidates.

A request names the head as ``head_id``; ``split_request`` takes it out before ``validate_request``, so the search
seed and the localization stream are those of the same request on Ernie. A data prior is refused (decision K12,
``HEAD_DATA_PRIOR``). Before the search, ``refusal`` refuses a request whose sites keep fewer candidates than their
electrodes or less than ``SHARE_FLOOR`` of their Ernie candidates (decision Q1). The result is in Ernie terms
(positions, bank indices, also the diagnostics' snapshots and trace, vertices, patches; decision C1) with the
head's scores, ``provenance.head_model`` naming the head, and ``provenance.head_search``, which holds counts, shares
and scalars only: no head coordinates, no path.

This module is not imported by ``compact_eeg.workflows``; its bytes enter only the identities of head searches
(``eeglayoutlab.jobs.identity.HEAD_SEARCH_WORKFLOW``). ``CODE_FILES`` lists those files (since optimization batch 3 the
modules the worker imports: no ``workflows/paths.py``, and ``forward_pilot.py``), and ``PERSONAL_CODE_FILES`` what a
search on a personal head adds.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from ..artifacts import sha256_file
from ..layout_search_metrics import LayoutSearchMetrics
from ..local_radius_compute import FREE_ROIS, MASK_ROIS, MIN_ADAPTIVE_REGION_ELECTRODES, validate_request
from . import head_package, scalp_node_table
from .radius_search import LocalRadiusComputer

__all__ = ["SCHEMA", "SHARE_FLOOR", "HEAD_DATA_PRIOR", "HEAD_REFUSAL_CODES", "PROTOCOL", "LIMITATION",
           "CODE_FILES", "PERSONAL_CODE_FILES", "SITE_ROIS", "HeadSearchRefusal", "split_request", "spacing_cover",
           "site_needs", "HeadRadiusComputer"]

SCHEMA = "head-radius-search/1"
SHARE_FLOOR = 0.80
HEAD_DATA_PRIOR = "数据先验只用于Ernie模板头；在其他头模上搜索只用面积先验"
HEAD_REFUSAL_CODES = ("head_region_capacity", "head_region_share", "head_reference_screen")
PROTOCOL = ("cross-head search: Ernie candidates mapped to the head, package sources, mapped standard64 reference, "
            "default conductivities")
# The limitation a head search adds to the radius search's (``{0}`` is the head id).
LIMITATION = ("Scores use the cross-head protocol on head {0} (package sources, mapped standard64 reference, default "
              "conductivities); compare them with evaluations on that head or a search on ernie_xh, not with scores "
              "on the Ernie template head.")
# The code of a head search beside the radius search's own (eeglayoutlab.jobs.identity.HEAD_SEARCH_WORKFLOW).
CODE_FILES = ("src/compact_eeg/workflows/__init__.py",
              "src/compact_eeg/workflows/head_package.py", "src/compact_eeg/workflows/scalp_node_table.py",
              "src/compact_eeg/workflows/head_search.py", "src/eeglayoutlab/workers/run_head_radius_compute.py",
              "src/compact_eeg/forward_pilot.py")  # scalp_node_table imports forward_pilot.deterministic_npz_bytes
# A head read from a personal head's folder: the worker resolves it with personal_head.head_root.
PERSONAL_CODE_FILES = ("src/compact_eeg/workflows/personal_head.py",)
# The 11 sites of a request: the nine preset masks and the two free modes, with their ROI names.
SITE_ROIS = {**MASK_ROIS, **FREE_ROIS}
# Members of LocalRadiusComputer this class reads or rebinds; a rename there fails here at construction.
_REBOUND = ("bank_ids", "hc", "hb", "candidate_xyz_mm", "reference_xyz_mm", "weights", "generation_weights",
            "source_xyz_mm", "generation_xyz_mm", "engine", "_engines", "_baselines", "n", "vertices", "faces",
            "masks")


class HeadSearchRefusal(ValueError):
    """A request or head the search refuses before it runs: ``event`` is the worker's error line without ``type``
    (``code`` from ``HEAD_REFUSAL_CODES``, then ``site``, ``kept``, ``needed``, ``candidates`` and ``share`` for a
    region refusal): numbers and a site code only, never text."""

    def __init__(self, event):
        super().__init__(event["code"])
        self.event = dict(event)


def split_request(raw):
    """``(head_id, request without head_id)``. ``head_id`` is required and must pass ``head_package.check_head_id``;
    a ``data_prior`` is refused with ``HEAD_DATA_PRIOR``. The rest goes through ``validate_request`` unchanged, so
    ``search_seed`` never sees the head."""
    if not isinstance(raw, dict) or "head_id" not in raw:
        raise ValueError("head_id is required for a search on another head")
    head_id = head_package.check_head_id(raw["head_id"])
    request = {key: value for key, value in raw.items() if key != "head_id"}
    if "data_prior" in request:
        raise ValueError(HEAD_DATA_PRIOR)
    return head_id, request


def spacing_cover(ernie_xyz_mm, head_xyz_mm, projection_mm, kept, spacing_mm):
    """``(drop, conflict_pairs)``: the kept candidates to drop so that no two left that are at least ``spacing_mm``
    apart on Ernie (less 1e-7 mm) come closer than ``LAYOUT_SPACING_FRACTION * spacing_mm`` on the head (less 1e-7 mm,
    the screen's tolerance), and the number of such pairs before the cover.

    A greedy vertex cover of the conflict pairs: the candidate with the most conflicts left is dropped first, ties
    going to the larger projection distance, then to the lower bank index. Deterministic, per spacing."""
    from scipy.spatial import cKDTree
    kept = np.asarray(kept, bool)
    ernie_xyz_mm, head_xyz_mm = np.asarray(ernie_xyz_mm, float), np.asarray(head_xyz_mm, float)
    floor = head_package.LAYOUT_SPACING_FRACTION * spacing_mm - 1e-7
    index = np.flatnonzero(kept)
    drop = np.zeros(len(kept), bool)
    pairs = np.array(sorted(cKDTree(head_xyz_mm[index]).query_pairs(floor)), dtype=np.int64).reshape(-1, 2)
    if not len(pairs):
        return drop, 0
    pairs = index[pairs]
    on_head = np.linalg.norm(head_xyz_mm[pairs[:, 0]] - head_xyz_mm[pairs[:, 1]], axis=1)
    on_ernie = np.linalg.norm(ernie_xyz_mm[pairs[:, 0]] - ernie_xyz_mm[pairs[:, 1]], axis=1)
    conflicts = {}
    for a, b in pairs[(on_head < floor) & (on_ernie >= spacing_mm - 1e-7)]:
        conflicts.setdefault(int(a), set()).add(int(b))
        conflicts.setdefault(int(b), set()).add(int(a))
    count = sum(len(others) for others in conflicts.values()) // 2
    while conflicts:
        worst = max(conflicts, key=lambda c: (len(conflicts[c]), float(projection_mm[c]), -c))
        drop[worst] = True
        for other in conflicts.pop(worst):
            conflicts[other].discard(worst)
            if not conflicts[other]:
                del conflicts[other]
    return drop, count


def site_needs(request):
    """``[(site, electrodes)]``: the distinct sites of a validated request in request order, each with the electrodes
    its regions must hold together: the balanced count of each region, or under adaptive allocation
    ``MIN_ADAPTIVE_REGION_ELECTRODES`` per region; a site holding every region (a free mode) holds all K."""
    regions = int(request["region_count"])
    total = int(request.get("electrode_count", 64))
    sites = list(request["mask_codes"]) if request["mode"] == "preset" else [request["mode"]] * regions
    adaptive = request.get("allocation_mode") == "adaptive"
    needs = {}
    for region, site in enumerate(sites):
        share = MIN_ADAPTIVE_REGION_ELECTRODES if adaptive else total // regions + int(region < total % regions)
        needs[site] = needs.get(site, 0) + share
    return [(site, total if sites.count(site) == regions else need) for site, need in needs.items()]


def _sha256_rows(values):
    return hashlib.sha256(np.ascontiguousarray(np.asarray(values, "<i8")).tobytes()).hexdigest()


def map_candidate_bank(template, head_root, head_id):
    """Map every Ernie bank row and screen individual points, before any pairwise spacing rule."""
    package = head_package.load(head_root, head_id)
    if not scalp_node_table.available(head_root, head=head_id):
        raise ValueError(f"头模 {head_id} 的头皮节点表尚未预计算。")
    table = scalp_node_table.load(head_root, head=head_id)
    if package.manifest["ernie"]["bank_candidate_sha256"] != template.provenance["geometry_sha256"]:
        raise ValueError(f"头模 {head_id} 的映射基于另一版本的Ernie表面。")
    mapping, eligible = package.mapping, package.admission["eligible_vertex_mask"]
    if not head_package.layout_screen(eligible, mapping["reference_vertex_rows"], mapping["reference_xyz_mm"],
                                      mapping["reference_projection_mm"])[3]:
        raise HeadSearchRefusal({"code": "head_reference_screen"})
    mapped = head_package.map_points(template.candidate_xyz_mm, template.vertices * 1000, template.faces,
                                     mapping["ernie_scalp_to_head_mm"], package.scalp["vertices_mm"],
                                     package.scalp["triangles"])
    rows = head_package.supporting_rows(mapped["vertex_rows"], mapped["barycentric_weights"])
    near = mapped["mapping_projection_mm"] <= head_package.LAYOUT_PROJECTION_LIMIT_MM
    screened = eligible[rows].all(axis=1)
    in_table = np.isin(rows, table.vertex_indices).all(axis=1)
    return package, table, mapped, rows, near, screened, in_table


def restore_ernie_diagnostics(diagnostics, ernie_indices):
    """Express kept-bank snapshots and move traces in the original Ernie bank's row IDs."""
    if not isinstance(diagnostics, dict):
        return

    def ernie(value):
        return int(ernie_indices[int(value)])

    for name in ("initial", "final"):
        snapshot = diagnostics.get(name)
        if isinstance(snapshot, dict) and isinstance(snapshot.get("candidate_bank_indices"), list):
            snapshot["candidate_bank_indices"] = [ernie(v) for v in snapshot["candidate_bank_indices"]]
    moves = {id(move): move for move in diagnostics.get("trace") or () if isinstance(move, dict)}
    for move in moves.values():
        for name in ("old_bank_row", "new_bank_row"):
            if name in move:
                move[name] = ernie(move[name])
        for name in ("old_bank_rows", "new_bank_rows"):
            if name in move:
                move[name] = [ernie(v) for v in move[name]]


class HeadRadiusComputer(LocalRadiusComputer):
    """``LocalRadiusComputer`` on another head: Ernie's bank, admission and surface from ``root``, the head package and
    table from ``head_root`` (a personal head's folder P) or ``root``, for one minimum spacing (the cover is per
    spacing). ``code_root`` (default ``root``) holds the code files whose digests the result records."""

    def __init__(self, root, head_id, spacing_mm=4, head_root=None, progress=lambda **kwargs: None, *,
                 code_root=None):
        super().__init__(root, progress, ernie_fields=False)
        missing = next((name for name in _REBOUND if not hasattr(self, name)), None)
        if missing is not None:
            raise RuntimeError(f"LocalRadiusComputer has no member {missing}, which the head search rebinds")
        self.head_id = head_package.check_head_id(head_id)
        self.spacing_mm = spacing_mm
        self.code_root = Path(code_root).resolve() if code_root is not None else self.root
        files = CODE_FILES + (PERSONAL_CODE_FILES if head_root is not None else ())
        self.head_code_sha256 = {path: sha256_file(self.code_root / path) for path in files}
        progress(stage="head", message=f"映射候选电极位置到头模 {head_id}", progress=.15)
        self._derive_bank(Path(head_root).resolve() if head_root is not None else self.root)

    def _derive_bank(self, head_root):
        from ..surface_admissibility import load_admissibility
        package, table, mapped, rows, near, screened, in_table = map_candidate_bank(self, head_root, self.head_id)
        mapping = package.mapping
        allowed = np.asarray(load_admissibility(self.root, self.provenance["geometry_sha256"])[0][self.bank_ids], bool)
        kept0 = allowed & near & screened & in_table
        drop, conflict_pairs = spacing_cover(self.candidate_xyz_mm, mapped["projected_mm"],
                                             mapped["mapping_projection_mm"], kept0, self.spacing_mm)
        kept = kept0 & ~drop
        h = table.superpose(rows[kept], mapped["barycentric_weights"][kept])
        hb = table.superpose(mapping["reference_vertex_rows"], mapping["reference_weights"])
        if not (np.all(np.isfinite(h)) and np.all(np.isfinite(hb))):
            raise ValueError("头模前向场含非有限值")
        if h.shape[1] != self.n + head_package.GENERATION_COUNT or self.n != head_package.DICTIONARY_COUNT:
            raise ValueError("head fields and Ernie's dictionary differ in their source counts")
        # Shares per site, on Ernie's masks (already restricted to Ernie's admissible vertices) at the full bank.
        self.head_sites = {}
        for site, roi in SITE_ROIS.items():
            in_site = np.asarray(self.masks[roi][self.bank_ids], bool)
            self.head_sites[site] = (int(in_site.sum()), int((in_site & kept).sum()))
        self.head_candidates = {
            "ernie_allowed": int(allowed.sum()), "kept": int(kept.sum()),
            "kept_sha256": _sha256_rows(np.flatnonzero(kept)),
            "dropped": {"projection_over_10mm": int((allowed & ~near).sum()),
                        "head_inadmissible": int((allowed & near & ~screened).sum()),
                        "outside_table": int((allowed & near & screened & ~in_table).sum()),
                        "spacing_cover": int(drop.sum())},
            "spacing_conflict_pairs": int(conflict_pairs)}
        self.head_provenance = {**package.provenance(), "table_id": table.table_id, "protocol": PROTOCOL}
        # Ernie terms of the kept candidates, for the result.
        self.ernie_index = np.flatnonzero(kept)
        self.ernie_candidate_xyz_mm = self.candidate_xyz_mm
        self.ernie_reference_xyz_mm = self.reference_xyz_mm
        self.head_projection_mm = mapped["mapping_projection_mm"][kept]
        # The members the search reads, rebound to the head.
        sources = package.sources
        self.bank_ids = self.bank_ids[kept]
        self.hc, self.hb = h, hb
        self.candidate_xyz_mm = mapped["projected_mm"][kept]
        self.reference_xyz_mm = mapping["reference_xyz_mm"]
        self.weights, self.generation_weights = sources["source_area_weights"], sources["generation_area_weights"]
        self.source_xyz_mm, self.generation_xyz_mm = sources["source_xyz_mm"], sources["generation_xyz_mm"]
        self.engine = LayoutSearchMetrics(self.hc[:, :self.n], self.hb[:, :self.n], self.weights,
                                          dictionary_xyz_mm=self.source_xyz_mm)
        self._engines = {None: self.engine}
        self._baselines = {}

    def regions(self, request):
        """``[{site, ernie_candidates, kept_candidates, share}]`` of a validated request's sites, in request order."""
        out = []
        for site, _need in site_needs(request):
            ernie, kept = self.head_sites[site]
            out.append({"site": site, "ernie_candidates": ernie, "kept_candidates": kept,
                        "share": kept / ernie if ernie else 0.0})
        return out

    def refusal(self, request):
        """The quota (decision Q1) of a validated request (without ``head_id``): ``None``, or the refusal event of the
        first site, in request order, that keeps fewer candidates than the electrodes it must hold
        (``head_region_capacity``), else of the first that keeps less than ``SHARE_FLOOR`` of its Ernie candidates
        (``head_region_share``)."""
        needs = dict(site_needs(request))
        regions = self.regions(request)
        for code, failed in (("head_region_capacity", lambda r: r["kept_candidates"] < needs[r["site"]]),
                             ("head_region_share", lambda r: r["share"] < SHARE_FLOOR)):
            region = next((r for r in regions if failed(r)), None)
            if region is not None:
                return {"code": code, "site": region["site"], "kept": region["kept_candidates"],
                        "needed": needs[region["site"]], "candidates": region["ernie_candidates"],
                        "share": region["share"]}
        return None

    def _ernie_diagnostics(self, diagnostics):
        """Every candidate index the search's diagnostics hold, mapped from the kept candidates to Ernie's bank: the
        initial and final snapshots' ``candidate_bank_indices`` and the trace's ``old_bank_row``/``new_bank_row``
        (``old_bank_rows``/``new_bank_rows`` of a paired swap), so that the record and its exports read them as the
        layout's ``candidateBankIndices`` are read."""
        restore_ernie_diagnostics(diagnostics, self.ernie_index)

    def compute(self, raw, progress=lambda **kwargs: None, *, enable_localization_proxy=True, time_limit_seconds=None):
        """The search of ``raw`` (a request with this computer's ``head_id``) on the head, in Ernie terms;
        ``time_limit_seconds`` is the run's wall-clock limit (``LocalRadiusComputer.compute``)."""
        from scipy.spatial.distance import pdist
        head_id, ernie_raw = split_request(raw)
        request = validate_request(ernie_raw)
        if head_id != self.head_id or request.get("min_spacing_mm", 4) != self.spacing_mm:
            raise ValueError("the request names another head or spacing than this computer's bank")
        refused = self.refusal(request)
        if refused is not None:
            raise HeadSearchRefusal(refused)
        result = super().compute(ernie_raw, progress, enable_localization_proxy=enable_localization_proxy,
                                 time_limit_seconds=time_limit_seconds)
        result["request"] = {**result["request"], "head_id": head_id}
        layout, on_head = result.get("layout"), None
        if layout:
            selected = np.asarray(layout["candidateBankIndices"], int)
            ernie = self.ernie_index[selected]
            on_head = {"minimum_spacing_mm": float(pdist(self.candidate_xyz_mm[selected]).min()),
                       "maximum_projection_mm": float(self.head_projection_mm[selected].max())}
            layout.update(xyzMm=self.ernie_candidate_xyz_mm[ernie].tolist(),
                          referenceXyzMm=self.ernie_reference_xyz_mm.tolist(), candidateBankIndices=ernie.tolist())
        self._ernie_diagnostics(result.get("diagnostics"))
        provenance = result["provenance"]
        # The members LocalRadiusComputer writes for Ernie name the head the scores come from (candidate_count stays
        # the size of Ernie's bank, which the layout's candidate indices index).
        provenance.update(
            head_model=f"head {head_id}, cross-head search protocol (Ernie candidates mapped to the head)",
            source_prior="the head package's frozen 4096 cortical area quadrature, the same used for optimization",
            limitations=[*provenance["limitations"], LIMITATION.format(head_id)])
        provenance["head_search"] = {
            "schema": SCHEMA, "head": {"head_id": head_id, **self.head_provenance}, "spacing_mm": self.spacing_mm,
            "share_floor": SHARE_FLOOR, "candidates": self.head_candidates, "regions": self.regions(request),
            "layout_on_head": on_head}
        provenance["code_sha256"] = {**provenance["code_sha256"], **self.head_code_sha256}
        if any(sha256_file(self.code_root / path) != digest for path, digest in self.head_code_sha256.items()):
            raise RuntimeError("Scientific source code changed during computation")
        return result
