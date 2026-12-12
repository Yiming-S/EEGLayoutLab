"""Scalp-node superposition table: exactness on a small FEM-like system and integrity (no native runtime)."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.forward.cortical_fem import balanced_sampling_rhs, point_sampling_matrix
from eeglayoutlab.forward import scalp_node_table as table

FROZEN = {"bank_sha256": "b" * 64, "candidate_geometry_sha256": "c" * 64, "source_inputs_sha256": "s" * 64,
          "head_hashes": {"mesh": "m" * 64}, "surface_admissibility_sha256": "a" * 64,
          "surface_admissibility_version": "native-external-exposure/1", "source_count": table.SOURCE_COUNT}
VERTICES = np.array([1, 4, 7, 9, 12])
# The ``published`` node-load fixture as the module wrote it before the reciprocity method (28d84bc).
NODE_LOADS_TABLE_ID = "be9576e48234d1d094db44d4388aa3d810ba12e182774a7623e2d7fad1bb6440"
NODE_LOADS_MANIFEST_SHA256 = "14779f41c558452a5773a0a82d10f4a2c7457e570fc8456bb02248cd98281950"
NODE_LOADS_INDEX_SHA256 = "ab2ec85135413926c722f23f21db62d589025a3932891cd2ad17e98c167b144d"


class GaugedLaplacian:
    """Weighted graph Laplacian (columns sum to zero) solved with one Dirichlet gauge node."""

    def __init__(self, node_count, gauge_row, rng):
        weights = np.triu(rng.uniform(.5, 2., size=(node_count, node_count)), 1)
        weights += weights.T
        self.A = np.diag(weights.sum(axis=1)) - weights
        self.free = np.arange(node_count) != gauge_row

    def solve(self, rhs):
        potentials = np.zeros_like(rhs, dtype=np.float64)
        potentials[self.free] = np.linalg.solve(self.A[np.ix_(self.free, self.free)], rhs[self.free])
        return potentials


def small_model(rng, node_count=12, gauge_row=5, sources=7):
    return SimpleNamespace(system=GaugedLaplacian(node_count, gauge_row, rng), gauge_row=gauge_row,
                           source_operator=rng.normal(size=(sources, node_count)),
                           mesh=SimpleNamespace(nodes=SimpleNamespace(nr=node_count)))


def test_superposed_node_rows_equal_direct_point_electrode_solve():
    rng = np.random.default_rng(7)
    model = small_model(rng)
    nodes = np.arange(12)  # includes the gauge node, as on the real scalp
    rows, qa = table.solve_node_rows(model, nodes, block_size=4)
    table.check_node_qa(qa)
    np.testing.assert_array_equal(rows[model.gauge_row], 0.)
    triangles = np.array([rng.choice(nodes, 3, replace=False) for _ in range(6)])
    triangles[0] = [model.gauge_row, 0, 1]
    weights = rng.dirichlet(np.ones(3), size=6)
    rhs = balanced_sampling_rhs(point_sampling_matrix(12, triangles, weights), model.gauge_row)
    direct = (model.source_operator @ model.system.solve(rhs)).T
    stacked = rows[np.searchsorted(nodes, triangles)]
    superposed = table.superpose_rows(stacked, weights)
    np.testing.assert_allclose(superposed, direct, rtol=0, atol=1e-12 * np.abs(direct).max())


def test_node_loads_reject_gauge_and_outside_nodes():
    with pytest.raises(ValueError):
        table.node_load_rhs(10, [1, 5], gauge_row=5)
    with pytest.raises(ValueError):
        table.node_load_rhs(10, [10], gauge_row=5)
    rhs = table.node_load_rhs(10, [1, 2], gauge_row=5)
    np.testing.assert_array_equal(rhs.sum(axis=0), [0., 0.])


def test_admissible_vertices_follow_whole_triangle_rule():
    faces = np.array([[0, 1, 2], [2, 3, 4], [4, 5, 6]])
    mask = np.array([1, 1, 1, 1, 0, 1, 1], dtype=bool)
    np.testing.assert_array_equal(table.admissible_vertices(mask, faces), [0, 1, 2])


def test_table_vertices_add_admitted_bank_vertices_on_partly_screened_triangles():
    faces = np.array([[0, 1, 2], [2, 3, 4], [4, 5, 6]])
    mask = np.array([1, 1, 1, 1, 0, 1, 1], dtype=bool)
    # Vertex 3 passes the mask but every triangle through it touches screened vertex 4.
    bank, allowed = np.array([3, 1, 4]), mask[[3, 1, 4]]
    np.testing.assert_array_equal(table.table_vertices(mask, faces, bank, allowed), [0, 1, 2, 3])
    assert "bank candidate" in table.table_identity(FROZEN)["vertex_rule"]


def test_real_bank_candidates_and_reference_stay_inside_the_table_vertices():
    """Every corner an admitted bank point or the standard64 reference can read, after the zero-weight redirect."""
    if not (ROOT / "results/v2/current_multiregion_bank.json").is_file():
        pytest.skip("real bank not restored; tests/test_conductivity_scenarios.py covers the rule synthetically")
    pytest.importorskip("cortech")
    from eeglayoutlab.forward import bank as forward_bank
    data, _pointer, _report = forward_bank.load_bank(ROOT)
    vertices, faces = data["_surface_vertices_mm"], data["_surface_faces"]
    covered = table.table_vertices(data["_eligible_surface"], faces, data["_candidate_vertex_indices"], data["_allowed_bank"])
    allowed = np.flatnonzero(data["_allowed_bank"])
    projection = table.project(vertices, faces, data["candidate_xyz_mm"][allowed])
    rows, weights = projection["vertex_rows"], projection["barycentric_weights"]
    dominant = rows[np.arange(len(rows)), weights.argmax(axis=1)]
    np.testing.assert_array_equal(dominant, data["_candidate_vertex_indices"][allowed])
    assert not np.setdiff1d(np.r_[rows[weights >= 1e-12], dominant], covered).size
    reference = table.project(vertices, faces, data["reference_xyz_mm"])["vertex_rows"]
    assert not np.setdiff1d(reference, covered).size


@pytest.fixture
def published(tmp_path, monkeypatch):
    monkeypatch.setattr(table, "frozen_identity", lambda root: FROZEN)
    rows = np.random.default_rng(3).normal(size=(len(VERTICES), table.SOURCE_COUNT))
    staging = table.create_staging(tmp_path)
    np.save(staging / table.ROWS_NAME, rows)
    qa = {name: np.full(len(VERTICES), 1e-13) for name in table.QA_ARRAYS}
    manifest = table.finalize(tmp_path, staging, VERTICES, qa, FROZEN,
                              build={"native_runtime_sha256": "r" * 64}, verification={"fixture": True})
    return {"root": tmp_path, "rows": rows, "manifest": manifest, "staging": staging}


def test_published_table_round_trips_and_superposes(published):
    root = published["root"]
    assert table.available(root) and not published["staging"].exists()
    loaded = table.load(root)
    assert loaded.table_id == published["manifest"]["table_id"] and loaded.verify_rows()
    weights = np.array([[.2, .3, .5], [1., 0., 0.]])
    vertex_rows = np.array([[1, 4, 12], [9, 7, 1]])
    expected = np.einsum("kj,kjs->ks", weights, published["rows"][np.searchsorted(VERTICES, vertex_rows)])
    np.testing.assert_array_equal(loaded.superpose(vertex_rows, weights), expected)
    assert loaded.provenance()["vertex_count"] == len(VERTICES)


def test_republishing_identical_bytes_keeps_the_same_table(published):
    root = published["root"]
    staging = table.create_staging(root)
    np.save(staging / table.ROWS_NAME, published["rows"])
    qa = {name: np.full(len(VERTICES), 1e-13) for name in table.QA_ARRAYS}
    again = table.finalize(root, staging, VERTICES, qa, FROZEN, build={"native_runtime_sha256": "r" * 64},
                           verification={"fixture": True})
    assert again["table_id"] == published["manifest"]["table_id"] and not staging.exists()


def test_tampered_row_is_rejected_when_read(published):
    root = published["root"]
    rows = np.load(root / published["manifest"]["rows"]["path"], mmap_mode="r+")
    rows[2, 100] += 1e-9
    rows.flush()
    del rows
    loaded = table.load(root)
    loaded.superpose([[1, 4, 9]], [[.2, .3, .5]])  # untouched rows still verify
    with pytest.raises(table.TableIntegrityError):
        loaded.superpose([[1, 7, 9]], [[.2, .3, .5]])
    with pytest.raises(table.TableIntegrityError):
        loaded.verify_rows()


def test_changed_frozen_inputs_require_a_rebuilt_table(published, monkeypatch):
    monkeypatch.setattr(table, "frozen_identity", lambda root: {**FROZEN, "bank_sha256": "d" * 64})
    with pytest.raises(table.TableIdentityError):
        table.load(published["root"])


def test_manifest_bytes_are_fixed_by_the_pointer(published):
    path = published["root"] / json.loads((published["root"] / table.POINTER_RELATIVE).read_text())["manifest_path"]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(table.TableIntegrityError, match="manifest SHA256"):
        table.load(published["root"])


def test_vertices_outside_the_table_are_never_approximated(published):
    with pytest.raises(table.TableIdentityError):
        table.load(published["root"]).superpose([[1, 4, 5]], [[.2, .3, .5]])


@pytest.mark.parametrize("defect", ["residual", "nonfinite"])
def test_failed_qa_or_values_never_publish(tmp_path, monkeypatch, defect):
    monkeypatch.setattr(table, "frozen_identity", lambda root: FROZEN)
    rows = np.zeros((len(VERTICES), table.SOURCE_COUNT))
    qa = {name: np.zeros(len(VERTICES)) for name in table.QA_ARRAYS}
    if defect == "residual":
        qa["relative_free_dof_residual"][1] = 1e-6
    else:
        rows[0, 0] = np.nan
    staging = table.create_staging(tmp_path)
    np.save(staging / table.ROWS_NAME, rows)
    with pytest.raises(ValueError):
        table.finalize(tmp_path, staging, VERTICES, qa, FROZEN, build={}, verification={})
    assert not table.available(tmp_path)


def test_builder_hashes_the_code_that_runs_and_the_data_it_reads(tmp_path):
    from eeglayoutlab.workers import build_scalp_node_table as builder  # a worker since phase 4, slice 7
    code = builder.code_identity(tmp_path)  # code comes from the builder's own tree, whatever --repository-root is
    assert set(code) == set(builder.BUILDER_CODE)
    # The builder names itself at its place among the workers; its tree is the one that holds ``src/``.
    own = "src/eeglayoutlab/workers/build_scalp_node_table.py"
    assert builder.BUILDER_CODE[0] == own and Path(builder.__file__).resolve() == ROOT / own
    assert builder.SOURCE_ROOT == ROOT and code[own] == table.sha256_file(ROOT / own)
    assert all(name.startswith("src/eeglayoutlab/") for name in builder.BUILDER_CODE)
    assert not (ROOT / "scripts/build_scalp_node_table.py").exists()
    assert code["src/eeglayoutlab/forward/scalp_node_table.py"] == table.sha256_file(ROOT / "src/eeglayoutlab/forward/scalp_node_table.py")
    with pytest.raises(SystemExit, match="conductivity_scenarios.json"):
        builder.code_identity(tmp_path, "skull_x2")  # a scenario build reads the repository's scenario file
    assert "configs/conductivity_scenarios.json" in builder.code_identity(ROOT, "skull_x2")


def test_node_load_builds_keep_the_bytes_of_earlier_builds(published):
    """No method member, the same index members and the same table ID as before the reciprocity method."""
    root, manifest = published["root"], published["manifest"]
    assert manifest["table_id"] == NODE_LOADS_TABLE_ID
    assert not {"method", "source_qa", "reciprocity_check"} & set(manifest)
    directory = root / table.TABLE_RELATIVE_ROOT / manifest["table_id"]
    assert hashlib.sha256((directory / table.MANIFEST_NAME).read_bytes()).hexdigest() == NODE_LOADS_MANIFEST_SHA256
    assert hashlib.sha256((directory / table.INDEX_NAME).read_bytes()).hexdigest() == NODE_LOADS_INDEX_SHA256
    with np.load(directory / table.INDEX_NAME) as index:
        assert set(index.files) == {"vertex_indices", "row_sha256", *table.QA_ARRAYS}
    assert set(table.load(root).provenance()) == {"schema", "table_id", "manifest_path", "manifest_sha256", "rows_sha256",
                                                  "vertex_count", "node_qa", "verification", "built_with"}


# --- Reciprocity: one solve per source, read at every table node ----------------------------------------------------

def reciprocal_model(rng, node_count=12, gauge_row=5, sources=7):
    """small_model with a reference-free source operator: its rows sum to zero, as the leadfield's do."""
    model = small_model(rng, node_count, gauge_row, sources)
    model.source_operator = model.source_operator - model.source_operator.mean(axis=1, keepdims=True)
    return model


def test_reciprocal_columns_equal_node_load_rows_and_pass_the_source_qa():
    rng = np.random.default_rng(11)
    model = reciprocal_model(rng)
    nodes = np.arange(12)  # includes the gauge node, as on the real scalp
    rows, _ = table.solve_node_rows(model, nodes, block_size=4)
    progress = []
    columns, qa = table.solve_source_columns(model, nodes, 0, 7, block_size=3, progress=lambda *done: progress.append(done))
    np.testing.assert_allclose(columns.T, rows, rtol=0, atol=1e-12 * np.abs(rows).max())
    np.testing.assert_array_equal(columns[:, model.gauge_row], 0.)
    assert progress == [(3, 7), (6, 7), (7, 7)]
    assert set(qa) == set(table.SOURCE_QA_ARRAYS) and all(np.shape(value) == (7,) for value in qa.values())
    assert set(table.check_source_qa(qa)) == {f"max_{name}" for name in table.SOURCE_QA_ARRAYS}
    # The last whole blocks into the caller's array (the builder's memmap shard), for some of the nodes.
    out = np.full((4, 3), np.nan)
    part, _ = table.solve_source_columns(model, nodes[[0, 3, 5]], 3, 7, block_size=3, out=out)
    assert part is out
    np.testing.assert_allclose(out, rows[[0, 3, 5], 3:7].T, rtol=0, atol=1e-12 * np.abs(rows).max())


@pytest.mark.parametrize("defect", ["residual", "gauge", "nonfinite"])
def test_reciprocal_solves_that_fail_their_checks_are_refused(defect):
    model = reciprocal_model(np.random.default_rng(11))
    exact = model.system.solve

    def solve(rhs):
        potentials = exact(rhs)
        if defect == "residual":
            return potentials * (1 + 1e-6)
        potentials[model.gauge_row if defect == "gauge" else 0] = 1e-3 if defect == "gauge" else np.nan
        return potentials

    model.system.solve = solve
    if defect == "residual":
        _, qa = table.solve_source_columns(model, np.arange(12), 0, 7, block_size=4)
        with pytest.raises(ValueError, match="reciprocal FEM residual"):
            table.check_source_qa(qa)
    else:
        with pytest.raises(RuntimeError):
            table.solve_source_columns(model, np.arange(12), 0, 7, block_size=4)


@pytest.mark.parametrize("start, stop, block_size", [(1, 7, 3), (0, 5, 3), (3, 2, 3), (0, 8, 4), (0, 7, 17), (0, 7, 0), (0, 7, 8.0)])
def test_source_columns_take_whole_global_blocks_only(start, stop, block_size):
    model = reciprocal_model(np.random.default_rng(11))
    with pytest.raises(ValueError):
        table.solve_source_columns(model, np.arange(12), start, stop, block_size=block_size)


def test_source_columns_refuse_outside_nodes_and_a_wrong_output_shape():
    model = reciprocal_model(np.random.default_rng(11))
    with pytest.raises(ValueError, match="volume nodes"):
        table.solve_source_columns(model, [0, 12], 0, 7, block_size=4)
    with pytest.raises(ValueError, match="sources x table nodes"):
        table.solve_source_columns(model, np.arange(12), 0, 7, block_size=4, out=np.empty((12, 7)))


def test_source_blocks_give_each_worker_a_run_of_whole_global_blocks():
    for block_size in range(1, 17):
        for count in range(1, 6):
            ranges = [table.source_blocks(table.SOURCE_COUNT, block_size, index, count) for index in range(count)]
            assert ranges[0][0] == 0 and ranges[-1][1] == table.SOURCE_COUNT, (block_size, count)
            assert all(previous[1] == following[0] for previous, following in zip(ranges, ranges[1:]))
            assert all(start % block_size == 0 and start < stop for start, stop in ranges)
    assert [table.source_blocks(table.SOURCE_COUNT, 16, index, 3) for index in range(3)] == [(0, 1456), (1456, 2912), (2912, 4352)]


def test_the_direct_sample_is_seeded_and_its_differences_are_per_row():
    # NumPy's legacy RandomState stream, which NEP 19 keeps stable across versions.
    assert table.sample_positions(1000).tolist() == [
        1, 7, 23, 32, 49, 97, 118, 120, 142, 144, 171, 195, 220, 238, 269, 272, 295, 309, 329, 338, 352, 383, 386,
        387, 418, 428, 451, 455, 462, 481, 504, 536, 541, 545, 558, 573, 595, 629, 630, 645, 648, 663, 674, 688, 704,
        716, 735, 755, 768, 774, 778, 787, 815, 819, 841, 844, 883, 899, 900, 907, 925, 931, 946, 972]
    np.testing.assert_array_equal(table.sample_positions(len(VERTICES)), np.arange(len(VERTICES)))  # every row of a small table
    direct = np.array([[3., 4.], [0., 0.], [0., 0.]])
    np.testing.assert_array_equal(table.sample_differences(direct, [[3., 4.5], [0., 0.], [0., 1e-300]]), [.1, 0., np.inf])
    np.testing.assert_array_equal(table.sample_differences(direct, [[3., 4.], [-0., 0.], [0., -0.]]), [0., 0., 0.])


def reciprocal_qa(**change):
    k = len(table.sample_positions(len(VERTICES)))
    return {"source": {name: np.full(table.SOURCE_COUNT, 1e-14) for name in table.SOURCE_QA_ARRAYS},
            "sample_positions": table.sample_positions(len(VERTICES)),
            "sample": {name: np.full(k, 1e-13) for name in table.QA_ARRAYS},
            "sample_relative_difference": np.full(k, 3e-13), **change}


def publish_reciprocal(root, qa, method=table.METHOD_RECIPROCITY):
    staging = table.create_staging(root)
    np.save(staging / table.ROWS_NAME, np.random.default_rng(3).normal(size=(len(VERTICES), table.SOURCE_COUNT)))
    return table.finalize(root, staging, VERTICES, qa, FROZEN, build={"method": method}, verification={"fixture": True},
                          method=method)


def test_reciprocal_table_round_trips_with_its_method_and_qa(tmp_path, monkeypatch):
    monkeypatch.setattr(table, "frozen_identity", lambda root: FROZEN)
    manifest = publish_reciprocal(tmp_path, reciprocal_qa())
    assert manifest["identity"] == table.table_identity(FROZEN)  # the method is a build detail, never identity
    assert manifest["method"] == table.METHOD_RECIPROCITY == "source-reciprocity"
    assert manifest["node_qa"] == {"max_relative_full_system_residual": 1e-13, "max_relative_free_dof_residual": 1e-13,
                                   "max_abs_net_assembled_current_A": 1e-13, "max_reaction_current_relative_error": 1e-13}
    assert manifest["source_qa"] == {f"max_{name}": 1e-14 for name in table.SOURCE_QA_ARRAYS}
    assert manifest["reciprocity_check"] == {"sampled_rows": len(VERTICES), "sample_seed": 20261201,
                                             "max_relative_row_difference": 3e-13, "tolerance": 1e-9}
    with np.load(tmp_path / manifest["index"]["path"]) as index:
        assert set(index.files) == {"vertex_indices", "row_sha256", "sample_positions", "sample_relative_difference",
                                    *(f"source_{name}" for name in table.SOURCE_QA_ARRAYS),
                                    *(f"sample_{name}" for name in table.QA_ARRAYS)}
        np.testing.assert_array_equal(index["sample_positions"], np.arange(len(VERTICES)))
    loaded = table.load(tmp_path)
    assert loaded.table_id == manifest["table_id"] and loaded.verify_rows()
    provenance = loaded.provenance()
    assert {key: provenance[key] for key in ("method", "source_qa", "reciprocity_check", "node_qa")} == {
        key: manifest[key] for key in ("method", "source_qa", "reciprocity_check", "node_qa")}
    # The same rows built with node loads have the same identity but another index, so another table.
    staging = table.create_staging(tmp_path)
    np.save(staging / table.ROWS_NAME, np.random.default_rng(3).normal(size=(len(VERTICES), table.SOURCE_COUNT)))
    node_loads = table.finalize(tmp_path, staging, VERTICES, {name: np.full(len(VERTICES), 1e-13) for name in table.QA_ARRAYS},
                                FROZEN, build={}, verification={"fixture": True})
    assert node_loads["identity"] == manifest["identity"] and node_loads["table_id"] != manifest["table_id"]


SOURCE_OK = {name: np.full(table.SOURCE_COUNT, 1e-14) for name in table.SOURCE_QA_ARRAYS}


@pytest.mark.parametrize("change, match", [
    ({"sample_relative_difference": np.full(len(VERTICES), 2e-9)}, "differ from direct node solves"),
    ({"sample_relative_difference": np.r_[np.zeros(len(VERTICES) - 1), np.nan]}, "differ from direct node solves"),
    ({"source": {**SOURCE_OK, "relative_free_dof_residual": np.full(table.SOURCE_COUNT, 2e-7)}}, "reciprocal FEM residual"),
    ({"source": {name: np.zeros(10) for name in table.SOURCE_QA_ARRAYS}}, "cover every source"),
    ({"sample": {name: np.zeros(2) for name in table.QA_ARRAYS}}, "cover every source"),
    ({"sample": {name: np.r_[np.zeros(len(VERTICES) - 1), 2e-7] for name in table.QA_ARRAYS}}, "residual/current QA"),
    ({"sample_positions": np.arange(1, len(VERTICES))}, "cover every source"),
    ({"sample_positions": np.arange(len(VERTICES))[::-1]}, "cover every source"),
    ({"extra": 1}, "cover every source"),
])
def test_reciprocal_tables_with_failed_or_incomplete_qa_never_publish(tmp_path, monkeypatch, change, match):
    monkeypatch.setattr(table, "frozen_identity", lambda root: FROZEN)
    with pytest.raises(ValueError, match=match):
        publish_reciprocal(tmp_path, reciprocal_qa(**change))
    assert not table.available(tmp_path)


def test_a_reciprocal_sample_must_be_the_seeded_one(tmp_path, monkeypatch):
    monkeypatch.setattr(table, "frozen_identity", lambda root: FROZEN)
    vertices = np.arange(100) * 3
    staging = table.create_staging(tmp_path)
    np.save(staging / table.ROWS_NAME, np.zeros((len(vertices), table.SOURCE_COUNT)))
    seeded = table.sample_positions(len(vertices))
    other = np.sort(np.r_[seeded[1:], np.setdiff1d(np.arange(len(vertices)), seeded)[0]])  # 64 sorted rows, one not seeded
    qa = {"source": SOURCE_OK, "sample_positions": other,
          "sample": {name: np.zeros(len(seeded)) for name in table.QA_ARRAYS}, "sample_relative_difference": np.zeros(len(seeded))}
    with pytest.raises(ValueError, match="seeded sample"):
        table.finalize(tmp_path, staging, vertices, qa, FROZEN, build={}, verification={}, method=table.METHOD_RECIPROCITY)
    with pytest.raises(ValueError, match="Unknown table method"):
        table.finalize(tmp_path, staging, vertices, qa, FROZEN, build={}, verification={}, method="direct")
    with pytest.raises(ValueError, match="cover every source"):  # node-load QA with the reciprocal method
        table.finalize(tmp_path, staging, vertices, {name: np.zeros(len(vertices)) for name in table.QA_ARRAYS}, FROZEN,
                       build={}, verification={}, method=table.METHOD_RECIPROCITY)
    assert not table.available(tmp_path)


# --- The builder's reciprocal workers and merge, in-process ----------------------------------------------------------

class ColumnwiseLaplacian(GaugedLaplacian):
    """Solves every right-hand side on its own, so a column's bits cannot depend on its block (as measured for MUMPS)."""

    def solve(self, rhs):
        rhs = np.asarray(rhs, dtype=np.float64)
        if rhs.ndim == 1:
            return super().solve(rhs)
        return np.column_stack([super(ColumnwiseLaplacian, self).solve(column) for column in rhs.T])


class FakeNativeModel:
    """What run_shard uses of FixedMeshLeadfield, on a small exact system with 4352 reference-free sources."""

    def __init__(self, node_rows, faces, node_count=30, gauge_row=4):
        rng = np.random.default_rng(13)  # every worker builds the same system
        self.system = ColumnwiseLaplacian(node_count, gauge_row, rng)
        operator = rng.normal(size=(table.SOURCE_COUNT, node_count))
        self.source_operator = operator - operator.mean(axis=1, keepdims=True)
        self.gauge_row, self.node_rows, self.faces = gauge_row, node_rows, faces
        self.mesh = SimpleNamespace(nodes=SimpleNamespace(nr=node_count))
        self.timings = {"factorization_seconds": 0.0}

    def prepare_solver(self):
        pass

    def close(self):
        pass

    def project(self, points, triangle_ids, barycentric_weights):
        return SimpleNamespace(triangle_ids=np.asarray(triangle_ids), barycentric_weights=np.asarray(barycentric_weights))

    def evaluate(self, projection, block_size):
        nodes = self.node_rows[self.faces[projection.triangle_ids]]
        rhs = balanced_sampling_rhs(point_sampling_matrix(self.mesh.nodes.nr, nodes, projection.barycentric_weights), self.gauge_row)
        return (self.source_operator @ self.system.solve(rhs)).T, {"max_relative_full_system_residual": 0.0}


def test_reciprocal_builds_do_not_depend_on_jobs_or_block_size(tmp_path, monkeypatch, capsys):
    from eeglayoutlab.workers import build_scalp_node_table as builder
    from eeglayoutlab.forward import reception_forward_provider as provider
    rng = np.random.default_rng(17)
    node_rows = np.r_[np.sort(rng.choice(np.r_[0:4, 5:30], 19, replace=False)), 4]  # the gauge node is a table node too
    vertices = np.arange(len(node_rows))
    faces = np.array([rng.choice(len(vertices), 3, replace=False) for _ in range(8)])
    weights = rng.dirichlet(np.ones(3), size=8)
    reference = {"points": np.zeros((8, 3)), "triangle_ids": np.arange(8), "barycentric_weights": weights}
    monkeypatch.setattr(builder, "plan", lambda root, head=None: (None, vertices))
    monkeypatch.setattr(builder, "head_model", lambda root, head, progress: (
        FakeNativeModel(node_rows, faces), {"fallback_distance_mm": {"maximum": 0.}}, faces, reference, {"head_package": "x" * 64}))
    monkeypatch.setattr(builder, "hp", SimpleNamespace(load=lambda root, head: SimpleNamespace(scalp={"node_rows": node_rows})))
    monkeypatch.setattr(provider, "_native_runtime_identity", lambda: {"packages": {"simnibs": {"version": "4.6.0"}}})
    monkeypatch.setattr(table, "frozen_identity", lambda root: FROZEN)
    assert [builder.sample_worker(jobs) for jobs in (1, 2, 3)] == [0, 1, 1]
    assert builder.default_method("ixi230") == table.METHOD_RECIPROCITY and builder.default_method(None) == table.METHOD_NODE_LOADS
    built = {}
    for jobs, block_size in ((3, 16), (1, 8)):
        root = tmp_path / f"jobs{jobs}"
        staging = table.create_staging(root)
        for index in range(jobs):
            builder.run_shard(root, staging, index, jobs, block_size, head="fake", method=table.METHOD_RECIPROCITY)
        shards = [json.loads((staging / f"shard-{index}.json").read_text()) for index in range(jobs)]
        assert [shard["sources"] for shard in shards] == [list(table.source_blocks(table.SOURCE_COUNT, block_size, index, jobs))
                                                         for index in range(jobs)]
        rows, qa, merged_reference = builder.merge_reciprocal(staging, vertices, jobs, block_size)
        superposed = table.superpose_rows(np.asarray(rows)[merged_reference["reference_vertex_rows"]], merged_reference["reference_weights"])
        direct = merged_reference["reference_direct_h"]
        assert np.linalg.norm(superposed - direct) / np.linalg.norm(direct) < 1e-12
        built[jobs] = np.array(rows)
        del rows
        for path in staging.glob("shard-*"):
            path.unlink()
        built[jobs, "manifest"] = table.finalize(root, staging, vertices, qa, FROZEN, {"jobs": jobs}, {"fixture": True},
                                                 method=table.METHOD_RECIPROCITY)
    np.testing.assert_array_equal(built[3], built[1])
    assert built[3, "manifest"]["table_id"] == built[1, "manifest"]["table_id"]
    assert built[3, "manifest"]["reciprocity_check"]["sampled_rows"] == len(vertices)
    model = FakeNativeModel(node_rows, faces)
    direct_rows, _ = table.solve_node_rows(model, node_rows, block_size=8)
    np.testing.assert_allclose(built[1], direct_rows, rtol=0, atol=1e-12 * np.abs(direct_rows).max())
    np.testing.assert_array_equal(built[1][-1], 0.)  # the gauge's row
    emitted = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    progress = [line for line in emitted if line.get("stage") == "sources"]
    assert progress and all(set(line) == {"shard", "stage", "completed", "total"} for line in progress)
    assert {(line["shard"], line["total"]) for line in progress if line["completed"] == line["total"]} == {
        (0, 1456), (1, 1456), (2, 1440), (0, 4352)}
    assert sum(line.get("stage") == "node_sample_complete" for line in emitted) == 2
