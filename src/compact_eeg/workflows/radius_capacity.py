"""Capacity bounds of the radius search's regions at a minimum electrode spacing (plan 0005 slice 9).

For each region site (the nine preset masks ``PL`` ... ``OR`` and the two free modes ``whole_surface`` and
``low_hair``), each radius cap of the search (15 to 80 mm in steps of 5) and each non-default spacing (6, 8, 10 and
12 mm), the table gives two numbers of electrodes that one region of that site can hold, the maximum over the site's
centers:

- ``lower``: what the search's first construction reaches, a maximin greedy packing: it starts at the pool node
  nearest (by chord) to the center and repeatedly adds the node farthest from those chosen among the nodes at least
  the spacing away, the first index on ties. A region of that size can be built.
- ``upper``: a bound no packing can exceed, the minimum of a greedy clique cover and the floor of a linear relaxation
  (``max sum x``, ``0 <= x <= 1``, ``sum x <= 1`` over each clique of that cover, each ball of half the spacing and
  each conflicting pair; HiGHS). The relaxation's value is taken from its duals by weak duality, ``sum y + sum_j
  max(0, 1 - (A'y)_j)``, which bounds every allowed ``x`` whatever the solver's tolerances (1e-9 for the float sums;
  the build stops if it lies more than 0.01 below the solver's optimum). Centers are visited in descending cover size,
  and the visit stops when the cover cannot exceed the best bound so far.

A center's pool is every bank node whose ROI-restricted mesh-path distance from it is at most the radius cap, so it
contains every region pool the search can use with that center (``RadiusDomain.patches`` shrinks the radius only), and
two nodes conflict as in ``RadiusDomain.validate``: when their chord plus 1e-12 m is below the spacing. The bounds are
then closed under monotonicity (the true capacity grows with the radius and shrinks with the spacing): ``upper`` takes
the minimum over larger radii and smaller spacings, ``lower`` the maximum over smaller radii and larger spacings. A
``lower`` of 64 or more is written 64 and its ``upper`` ``null``; an ``upper`` of 64 or more is ``null`` too (no
request of at most 64 electrodes can be refused there). Exact integer programs were not used: they ran for more than
eight CPU minutes without finishing on the larger pools, and time-limited ones are not deterministic.

The table is built once per candidate bank with ``scripts/build_radius_capacity.py`` and stored as
``configs/radius_capacity.json``; it names the digests of the two pointer files (bank and surface admission) it was
built from, and the service (``eeglayoutlab.jobs.radius_capacity``) uses it only while they match. It is no key input:
no request key or search result depends on it.
"""
from __future__ import annotations

import json
from pathlib import Path
import time

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from compact_eeg.artifacts import sha256_file
from compact_eeg.local_radius_compute import FREE_ROIS, MASK_ROIS
from eeglayoutlab.core.geometry.packing_pilot import build_surface_edge_graph
from compact_eeg.surface_admissibility import load_admissibility

SCHEMA = 'eeglayoutlab-radius-capacity/1'
BANK_POINTER = 'results/v2/current_multiregion_bank.json'
ADMISSION_POINTER = 'results/v2/current_surface_admissibility.json'
TABLE_RELATIVE = 'configs/radius_capacity.json'
RADII_MM = tuple(range(15, 81, 5))
SPACINGS_MM = (6, 8, 10, 12)
CAP = 64
CONFLICT_TOLERANCE_M = 1e-12  # RadiusDomain.validate: gap + 1e-12 < spacing is a violation
LP_TOLERANCE = 0.01  # how far the dual bound may lie below the solver's optimum before the build stops
DUAL_TOLERANCE = 1e-9  # rounding of the dual bound's float sums

__all__ = ['SCHEMA', 'TABLE_RELATIVE', 'RADII_MM', 'SPACINGS_MM', 'CAP', 'site_rois', 'load_geometry',
           'maximin_count', 'clique_cover', 'lp_upper_bound', 'build', 'close']


def site_rois():
    """The sites of the table, in catalog order: the preset masks, then the free modes, each with its ROI."""
    return {**MASK_ROIS, **FREE_ROIS}


def load_geometry(root):
    """The search's surface, bank, ROI masks and centers (``LocalRadiusComputer``'s restrictions), and the digests
    the table names."""
    root = Path(root).resolve()
    pointer_path = root / BANK_POINTER
    pointer = json.loads(pointer_path.read_text())
    geometry_path = root / pointer['candidates']
    candidates_sha = sha256_file(geometry_path)
    report = json.loads((root / pointer['report']).read_text())
    if candidates_sha != report['candidate_sha256']:
        raise ValueError('Candidate geometry SHA256 mismatch')
    eligible, admission = load_admissibility(root, candidates_sha)
    with np.load(geometry_path, allow_pickle=False) as g:
        vertices, faces, bank_ids = g['surface_vertices_m'], g['surface_triangles'], g['candidate_vertex_indices']
        masks = {str(name): g['surface_roi_masks'][:, i] & eligible for i, name in enumerate(g['roi_names'])}
        centers = {k.removeprefix('centers_'): g[k] for k in g.files if k.startswith('centers_')}
    centers = {name: ids[masks[name][ids]] for name, ids in centers.items()}
    bank = {'pointer_sha256': sha256_file(pointer_path), 'candidates_sha256': candidates_sha,
            'admission_pointer_sha256': sha256_file(root / ADMISSION_POINTER),
            'admissibility_sha256': admission['surface_admissibility_sha256']}
    return {'vertices': vertices, 'faces': faces, 'bank_ids': bank_ids, 'masks': masks, 'centers': centers,
            'bank': bank}


def maximin_count(xyz, pool, first, spacing_m):
    """Electrodes of the maximin greedy packing of ``pool`` (bank rows) from ``first`` at ``spacing_m``."""
    count = 1
    gap = np.linalg.norm(xyz[pool] - xyz[first], axis=1)
    while True:
        ok = gap + CONFLICT_TOLERANCE_M >= spacing_m
        if not ok.any():
            return count
        k = int(np.argmax(np.where(ok, gap, -1.0)))
        count += 1
        gap = np.minimum(gap, np.linalg.norm(xyz[pool] - xyz[pool[k]], axis=1))


def _conflict(distance, spacing_m):
    return distance + CONFLICT_TOLERANCE_M < spacing_m


def clique_cover(points, spacing_m, tree=None):
    """A greedy cover of ``points`` by cliques of the conflict graph: points in x, y, z order, each uncovered one
    starting a clique that takes its uncovered neighbours nearest first while every member conflicts with it."""
    tree = cKDTree(points) if tree is None else tree
    remaining = np.ones(len(points), bool)
    cover = []
    for i in np.lexsort((points[:, 2], points[:, 1], points[:, 0])):
        if not remaining[i]:
            continue
        near = np.array(tree.query_ball_point(points[i], spacing_m), dtype=np.int64)
        near = near[remaining[near]]
        near = near[np.argsort(np.linalg.norm(points[near] - points[i], axis=1), kind='stable')]
        members = [int(i)]
        for j in near:
            if j != i and np.all(_conflict(np.linalg.norm(points[members] - points[j], axis=1), spacing_m)):
                members.append(int(j))
        remaining[members] = False
        cover.append(members)
    return cover


def lp_upper_bound(points, spacing_m, cover=None):
    """The floor of the weak-duality bound of the clique relaxation of the largest packing of ``points``, and the
    cover size."""
    tree = cKDTree(points)
    cover = clique_cover(points, spacing_m, tree) if cover is None else cover
    balls = [b for b in (tree.query_ball_point(p, (spacing_m - 2 * CONFLICT_TOLERANCE_M) / 2) for p in points)
             if len(b) > 1]
    pairs = tree.query_pairs(r=spacing_m, output_type='ndarray')
    if len(pairs):
        pairs = pairs[_conflict(np.linalg.norm(points[pairs[:, 0]] - points[pairs[:, 1]], axis=1), spacing_m)]
    rows, cols, r = [], [], 0
    for clique in (*cover, *balls):
        rows += [r] * len(clique)
        cols += list(clique)
        r += 1
    for a, b in pairs:
        rows += [r, r]
        cols += [int(a), int(b)]
        r += 1
    n = len(points)
    if r == 0:
        return n, len(cover)
    matrix = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(r, n)).tocsr()
    solved = linprog(-np.ones(n), A_ub=matrix, b_ub=np.ones(r), bounds=(0, 1), method='highs')
    if solved.status != 0:
        raise RuntimeError(f'capacity relaxation failed: {solved.message}')
    # Weak duality: for any y >= 0, sum x <= sum y + sum_j max(0, 1 - (A'y)_j) for every x the constraints allow,
    # so the solver's duals give a bound that its tolerances cannot make too small.
    y = np.maximum(-solved.ineqlin.marginals, 0.0)
    bound = float(np.sum(y) + np.sum(np.maximum(1.0 - matrix.T @ y, 0.0)))
    if bound < -solved.fun - LP_TOLERANCE:
        raise RuntimeError('capacity relaxation duals do not bound the solution')
    return int(np.floor(bound + DUAL_TOLERANCE)), len(cover)


def _site_cells(geometry, roi, progress):
    """Raw (lower, upper) per (radius, spacing) of one site; ``upper`` is ``inf`` where it was not computed."""
    vertices, bank_ids = geometry['vertices'], geometry['bank_ids']
    xyz = vertices[bank_ids]
    mask = geometry['masks'][roi]
    graph = geometry['adjacency'].tocoo()
    keep = mask[graph.row] & mask[graph.col]
    restricted = csr_matrix((graph.data[keep], (graph.row[keep], graph.col[keep])), shape=graph.shape)
    ids = geometry['centers'][roi]
    distance = dijkstra(restricted, directed=False, indices=ids)[:, bank_ids]
    lower, upper = {}, {}
    for radius in RADII_MM:
        pools = [np.flatnonzero(distance[i] <= radius / 1000) for i in range(len(ids))]
        firsts = [int(p[np.argmin(np.linalg.norm(xyz[p] - vertices[c], axis=1))]) if len(p) else None
                  for p, c in zip(pools, ids)]
        for spacing in SPACINGS_MM:
            spacing_m = spacing / 1000
            greedy = max((maximin_count(xyz, p, f, spacing_m) for p, f in zip(pools, firsts) if f is not None),
                         default=0)
            lower[radius, spacing] = greedy
            if greedy >= CAP:
                upper[radius, spacing] = np.inf
                continue
            covers = [clique_cover(xyz[p], spacing_m) if len(p) else [] for p in pools]
            sizes = [len(c) for c in covers]
            best = 0
            for k in np.argsort(-np.asarray(sizes), kind='stable'):
                if sizes[k] <= best:
                    break
                bound, _ = lp_upper_bound(xyz[pools[k]], spacing_m, covers[k])
                best = max(best, min(bound, sizes[k]))
            upper[radius, spacing] = best
        progress(roi, radius)
    return lower, upper


def close(lower, upper):
    """The monotone closures and the cap: ``{str(spacing): {'lower': [...], 'upper': [...]}}`` over ``RADII_MM``."""
    out = {}
    for spacing in SPACINGS_MM:
        lows, ups = [], []
        for radius in RADII_MM:
            low = max(lower[r, s] for r in RADII_MM if r <= radius for s in SPACINGS_MM if s >= spacing)
            up = min(upper[r, s] for r in RADII_MM if r >= radius for s in SPACINGS_MM if s <= spacing)
            if low > up:
                raise RuntimeError(f'capacity bounds cross at {radius} mm, {spacing} mm: {low} > {up}')
            lows.append(int(min(low, CAP)))
            ups.append(None if low >= CAP or up >= CAP else int(up))
        out[str(spacing)] = {'lower': lows, 'upper': ups}
    return out


def build(root, progress=lambda site, radius: None):
    """The capacity table of ``root``'s candidate bank (the format of ``configs/radius_capacity.json``)."""
    geometry = load_geometry(root)
    geometry['adjacency'] = build_surface_edge_graph(geometry['vertices'], geometry['faces']).adjacency.tocsr()
    sites = {}
    for code, roi in site_rois().items():
        lower, upper = _site_cells(geometry, roi, lambda _roi, radius: progress(code, radius))
        sites[code] = close(lower, upper)
    return {'schema': SCHEMA, 'bank': geometry['bank'], 'radii_mm': list(RADII_MM), 'spacings_mm': list(SPACINGS_MM),
            'sites': sites}


def write(table, path):
    """The table as stored: two-space indented JSON with each list of numbers on one line."""
    text = json.dumps(table, indent=2)
    lines, out, buffer = text.split('\n'), [], None
    for line in lines:
        stripped = line.strip()
        if buffer is not None:
            buffer.append(stripped)
            if stripped.startswith(']'):
                head, *items, tail = buffer
                out.append(head + ', '.join(item.rstrip(',') for item in items) + tail)
                buffer = None
            continue
        if stripped.endswith('[') and not stripped.endswith('{['):
            buffer = [line]
            continue
        out.append(line)
    Path(path).write_text('\n'.join(out) + '\n')


if __name__ == '__main__':  # pragma: no cover - scripts/build_radius_capacity.py is the entry point
    raise SystemExit('run scripts/build_radius_capacity.py')
