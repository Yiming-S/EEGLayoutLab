"""The domain of a radius search: regions on the scalp surface, and the spacing rules a layout keeps.

``RadiusDomain`` holds the surface, the candidate bank, the region masks and the radius cap: ``patches`` gives the
disconnected, non-touching region patches of a set of centres, and ``validate`` says whether a layout is legal in
them (its regions, its allocation, its minimum spacing, the patch areas). ``JointSpacing`` is the spacing rule of a
layout shared by several heads; ``spacing_neighbours`` and ``_eligible_pool_by_spacing`` say which candidates still
fit beside the electrodes placed; ``_patch_pool_feasible`` and ``_patch_union_lookup`` are the patch helpers of the
search's constructions.

Geometry only: no scoring engine, no search state and no random numbers. The search and its constructions
(``eeglayoutlab.core.search.local_radius``) call these, and ``eeglayoutlab.workflows.local_radius_compute`` still gives the public
names here (``__all__``) under its own name.
"""
from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from ..search.area_budget_study import union_area_cm2
from .multiregion_geometry import balanced_region_point_counts

__all__ = ["MIN_ADAPTIVE_REGION_ELECTRODES", "RadiusDomain", "JointSpacing", "spacing_neighbours"]

# The fewest electrodes a region keeps under adaptive allocation.
MIN_ADAPTIVE_REGION_ELECTRODES = 4


def _integer_vector(value, upper, name):
    a = np.asarray(value)
    if a.ndim != 1 or a.dtype.kind not in "iu" or not len(a) or a.min() < 0 or a.max() >= upper:
        raise ValueError(f"Invalid {name}")
    return a.astype(np.int64, copy=False)


class RadiusDomain:
    """ROI-specific distances with a common radius reduced before any disk merge."""

    def __init__(self, vertices, adjacency, bank_ids, vertex_areas, masks, centers, region_rois, radius_m,
                 *, joint_spacing=None):
        self.vertices = np.asarray(vertices, float)
        self.adjacency = adjacency.tocsr()
        self.bank_ids = _integer_vector(bank_ids, len(self.vertices), "bank indices")
        self.vertex_areas = np.asarray(vertex_areas, float)
        self.region_rois = tuple(region_rois)
        self.radius_m = float(radius_m)
        self.joint_spacing = joint_spacing
        if self.vertices.ndim != 2 or self.vertices.shape[1] != 3 or not np.all(np.isfinite(self.vertices)):
            raise ValueError("Invalid surface coordinates")
        if len(np.unique(self.bank_ids)) != len(self.bank_ids):
            raise ValueError("Duplicate bank vertex indices")
        if self.adjacency.shape != (len(self.vertices), len(self.vertices)):
            raise ValueError("Adjacency size mismatch")
        if self.vertex_areas.shape != (len(self.vertices),) or np.any(self.vertex_areas < 0) or not np.all(np.isfinite(self.vertex_areas)):
            raise ValueError("Invalid vertex areas")
        if not np.isfinite(self.radius_m) or self.radius_m <= 0:
            raise ValueError("Invalid radius cap")
        self.masks, self.centers, self.distances, self.center_rows = {}, {}, {}, {}
        graph = self.adjacency.tocoo()
        for roi in dict.fromkeys(self.region_rois):
            if roi not in masks or roi not in centers:
                raise ValueError(f"Unsupported ROI: {roi}")
            mask = np.asarray(masks[roi])
            ids = _integer_vector(centers[roi], len(self.vertices), "center shortlist")
            if mask.dtype.kind != "b" or mask.shape != (len(self.vertices),) or not np.all(mask[ids]):
                raise ValueError("Center or ROI mask invalid")
            keep = mask[graph.row] & mask[graph.col]
            restricted = csr_matrix((graph.data[keep], (graph.row[keep], graph.col[keep])), shape=self.adjacency.shape)
            self.masks[roi], self.centers[roi] = mask, ids
            self.distances[roi] = dijkstra(restricted, directed=False, indices=ids)
            self.center_rows[roi] = {int(c): i for i, c in enumerate(ids)}
        self._patch_cache = {}

    def patches(self, centers):
        key = tuple(int(c) for c in centers)
        if len(key) != len(self.region_rois) or len(set(key)) != len(key):
            return None
        if key in self._patch_cache:
            return self._patch_cache[key]
        try:
            distance = np.stack([self.distances[roi][self.center_rows[roi][c]] for roi, c in zip(self.region_rois, key, strict=True)])
        except KeyError:
            return None
        minimum = distance.min(axis=0)
        shells = np.unique(minimum[np.isfinite(minimum) & (minimum <= self.radius_m)])
        def components(radius):
            union = np.flatnonzero(minimum <= radius)
            return int(connected_components(self.adjacency[union][:, union], directed=False)[0])
        if not len(shells) or components(float(shells[0])) != len(key):
            self._patch_cache[key] = None
            return None
        lo, hi = 0, len(shells) - 1
        while lo < hi:
            middle = (lo + hi + 1) // 2
            if components(float(shells[middle])) == len(key):
                lo = middle
            else:
                hi = middle - 1
        radius = self.radius_m if lo == len(shells) - 1 else float(shells[lo])
        patches = tuple(np.flatnonzero(row <= radius) for row in distance)
        union = np.unique(np.concatenate(patches))
        result = {"radius_m": radius, "patches": patches,
            "bank_pools": tuple(np.flatnonzero(np.isin(self.bank_ids, p)) for p in patches),
            "union_area_cm2": union_area_cm2(patches, self.vertex_areas),
            "region_areas_cm2": [float(self.vertex_areas[p].sum()) for p in patches],
            "union_connected_component_count": components(radius),
            "radius_limited_by_separation": radius < self.radius_m,
            "union_vertex_count": len(union)}
        if result["union_connected_component_count"] != len(key):
            raise RuntimeError("Region component invariant violated")
        self._patch_cache[key] = result
        return result

    def validate(self, snapshot, *, spacing_m=.004, adaptive_allocation=False, total_electrodes=64):
        ids = _integer_vector(snapshot["candidate_bank_indices"], len(self.bank_ids), "layout bank indices")
        labels = _integer_vector(snapshot["region_indices"], len(self.region_rois), "region labels")
        centers = tuple(int(c) for c in snapshot["centers"])
        if len(ids) != total_electrodes or len(labels) != total_electrodes or len(np.unique(ids)) != total_electrodes:
            raise ValueError(f"Layout requires {total_electrodes} unique physical points")
        counts = np.bincount(labels, minlength=len(self.region_rois)).tolist()
        if adaptive_allocation:
            if sum(counts) != total_electrodes or any(c < MIN_ADAPTIVE_REGION_ELECTRODES for c in counts):
                raise ValueError("Adaptive regional allocation floor violated")
        elif counts != list(balanced_region_point_counts(len(self.region_rois), total_physical_nodes=total_electrodes)):
            raise ValueError("Balanced regional allocation violated")
        xyz = self.vertices[self.bank_ids[ids]]
        gap = float(np.linalg.norm(xyz[:, None] - xyz[None], axis=2)[np.triu_indices(total_electrodes, 1)].min())
        if gap + 1e-12 < spacing_m:
            raise ValueError("Minimum physical spacing violated, including repeated coordinates")
        if self.joint_spacing is not None and not self.joint_spacing.compatibility(ids)[np.triu_indices(total_electrodes, 1)].all():
            raise ValueError("Minimum physical spacing violated on a design head")
        patch = self.patches(centers)
        if patch is None or patch["union_connected_component_count"] != len(self.region_rois):
            raise ValueError("Regions overlap or touch")
        maximum = []
        for r, (roi, center) in enumerate(zip(self.region_rois, centers, strict=True)):
            rows = ids[labels == r]
            if not np.all(np.isin(rows, patch["bank_pools"][r])):
                raise ValueError("Electrode leaves its ROI-connected radius disk")
            distance = self.distances[roi][self.center_rows[roi][center], self.bank_ids[rows]]
            maximum.append(float(distance.max() * 1000))
        if max(maximum) > self.radius_m * 1000 + 1e-8:
            raise ValueError("Requested radius cap violated")
        return {"valid": True, "actual_region_counts": counts,
            "requested_radius_mm": self.radius_m * 1000, "common_graph_radius_mm": patch["radius_m"] * 1000,
            "maximum_electrode_graph_distances_mm": maximum,
            "union_area_cm2": patch["union_area_cm2"], "region_areas_cm2": patch["region_areas_cm2"],
            "minimum_chord_distance_mm": gap * 1000,
            "union_connected_component_count": patch["union_connected_component_count"],
            "radius_limited_by_separation": patch["radius_limited_by_separation"],
            "region_roi_ids": list(self.region_rois), "union_vertex_count": patch["union_vertex_count"]}


def _patch_pool_feasible(patch, allocation, adaptive_allocation, total_electrodes=64):
    if patch is None:
        return False
    pools = patch["bank_pools"]
    if adaptive_allocation:
        return sum(len(p) for p in pools) >= total_electrodes and all(len(p) >= MIN_ADAPTIVE_REGION_ELECTRODES for p in pools)
    return all(len(p) >= req for p, req in zip(pools, allocation, strict=True))


class JointSpacing:
    """Pair eligibility across aligned banks, including Ernie and every selected design head."""

    def __init__(self, positions_m, spacing_m):
        from scipy.spatial import cKDTree
        n = len(positions_m[0])
        self.conflicts = csr_matrix((n, n), dtype=bool)
        for xyz in positions_m:
            xyz = np.asarray(xyz, float)
            if xyz.shape != (n, 3) or not np.isfinite(xyz).all():
                raise ValueError("Head bank coordinates are not aligned")
            pairs = cKDTree(xyz).query_pairs(spacing_m * (1 + 1e-6), output_type="ndarray")
            if len(pairs):
                too_close = np.linalg.norm(xyz[pairs[:, 0]] - xyz[pairs[:, 1]], axis=1) + 1e-12 < spacing_m
                left, right = pairs[too_close].T
                conflicts = csr_matrix((np.ones(len(left), dtype=bool), (left, right)), shape=(n, n))
                self.conflicts = self.conflicts.maximum(conflicts).maximum(conflicts.T)
        self.conflicts.setdiag(True)  # The same electrode can never be placed twice.
        self.conflicts.sort_indices()

    def eligible(self, pool, occupied):
        blocked = np.zeros(self.conflicts.shape[0], dtype=bool)
        blocked[self.conflicts[occupied].indices] = True
        return pool[~blocked[pool]]

    def compatibility(self, rows):
        return ~self.conflicts[rows][:, rows].toarray()


def spacing_neighbours(xyz, spacing_m):
    """CSR ``(indptr, indices)``: for each row of ``xyz``, every row within ``spacing_m`` (1e-6 relative margin).

    A superset of the rows that ``_eligible_pool_by_spacing``'s test refuses; that test is then applied to them
    only, unchanged, so the filter keeps exactly the same rows in the same order."""
    from scipy.spatial import cKDTree
    lists = cKDTree(xyz).query_ball_point(xyz, spacing_m * (1 + 1e-6), return_sorted=True)
    indptr = np.zeros(len(lists) + 1, dtype=np.int64)
    np.cumsum([len(row) for row in lists], out=indptr[1:])
    indices = np.fromiter((j for row in lists for j in row), dtype=np.int64, count=int(indptr[-1]))
    return indptr, indices


def _eligible_pool_by_spacing(xyz, pool, occupied_ids, spacing_m=.004, neighbours=None):
    """Filter candidate bank indices in pool that are >= spacing_m from occupied_ids.

    ``neighbours`` (``spacing_neighbours(xyz, spacing_m)``) restricts the distance test to the pool rows near an
    occupied row; every other row passes it anyway."""
    pool = np.asarray(pool, dtype=np.int64)
    if not len(pool):
        return pool
    occupied = np.asarray(occupied_ids, dtype=np.int64)
    if not len(occupied):
        return pool
    if isinstance(neighbours, JointSpacing):
        return neighbours.eligible(pool, occupied)
    if neighbours is None:
        pool = pool[~np.isin(pool, occupied)]
        if not len(pool):
            return pool
        d2 = np.min(np.sum((xyz[pool, None, :] - xyz[occupied][None, :, :]) ** 2, axis=2), axis=1)
        return pool[np.sqrt(d2) + 1e-12 >= spacing_m]
    # 1: within spacing_m of an occupied row (from the lists), 2: occupied; pool rows are indices into xyz.
    indptr, indices = neighbours
    starts, lengths = indptr[occupied], indptr[occupied + 1] - indptr[occupied]
    offsets = np.repeat(starts - (np.cumsum(lengths) - lengths), lengths) + np.arange(int(lengths.sum()))
    mark = np.zeros(len(xyz), dtype=np.int8)
    mark[indices[offsets]] = 1
    mark[occupied] = 2
    state = mark[pool]
    free = state != 2
    pool, near = pool[free], state[free] == 1
    if not near.any():
        return pool
    keep = ~near
    tested = pool[near]
    d2 = np.min(np.sum((xyz[tested, None, :] - xyz[occupied][None, :, :]) ** 2, axis=2), axis=1)
    keep[near] = np.sqrt(d2) + 1e-12 >= spacing_m
    return pool[keep]


def _patch_union_lookup(patch, total_bank_size):
    """Disjoint union of region bank pools and O(1) bank-index -> region lookup array."""
    union_pool = np.concatenate(patch["bank_pools"]).astype(np.int64, copy=False)
    bank_to_region = np.full(total_bank_size, -1, dtype=np.int64)
    for r, pool in enumerate(patch["bank_pools"]):
        bank_to_region[pool] = int(r)
    return union_pool, bank_to_region
