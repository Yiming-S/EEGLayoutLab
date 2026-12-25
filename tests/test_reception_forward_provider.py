"""Exact-coordinate identity and immutable native-cache checks (no real FEM)."""
from __future__ import annotations
import json
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.adapters import code_identity
from eeglayoutlab.forward import reception_forward_provider as provider
import worker_files

# The code of a native forward field (phase 4 plan, slice 5): the import closure of the design worker, by module name.
DESIGN_WORKER = "design_evaluation"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(provider._json_bytes(value))


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    rng = np.random.default_rng(451)
    sources, generation = rng.normal(size=(4096, 3)), rng.normal(size=(256, 3))
    normals, gn = rng.normal(size=(4096, 3)), rng.normal(size=(256, 3))
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    gn /= np.linalg.norm(gn, axis=1, keepdims=True)
    xyz = np.column_stack((np.arange(80) * 5., np.ones(80), np.zeros(80)))
    ref = xyz[:64] + [0., 200., 0.]
    hc, hb = rng.normal(size=(80, 4352)), rng.normal(size=(64, 4352))
    weights, gw = np.ones(4096) / 4096, np.ones(256) / 256
    source_path = tmp_path / "sources.npz"
    np.savez(source_path, source_xyz_mm=sources, source_normals=normals, source_area_weights=weights,
        generation_xyz_mm=generation, generation_normals=gn, generation_area_weights=gw)
    batch = tmp_path / "results/v2/campaigns/frozen/runs/id/batches/time"
    batch.mkdir(parents=True)
    bank_path = batch / "bank.npz"
    np.savez(bank_path, dictionary_source_count=4096, reference_leadfield_v_per_am=hb,
        reference_xyz_mm=ref, candidate_xyz_mm=xyz, candidate_leadfield_v_per_am=hc,
        source_xyz_mm=sources, source_area_weights=weights, generation_xyz_mm=generation,
        generation_area_weights=gw)
    source_sha, bank_sha = provider.sha256_file(source_path), provider.sha256_file(bank_path)
    surface_dir = tmp_path / "test_head"
    surface_dir.mkdir()
    head_paths = {"mesh": surface_dir / "head.msh", "scalp_mapping": surface_dir / "mapping.npy",
        "scalp_vertices": surface_dir / "external_scalp_vertices_m.npy",
        "scalp_triangles": surface_dir / "external_scalp_triangles.npy",
        "fem_config": tmp_path / "configs/ernie_fem_point_pilot.json"}
    head_paths["mesh"].write_bytes(b"fixture FEM mesh, never solved")
    np.save(head_paths["scalp_mapping"], np.arange(80))
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    np.save(head_paths["scalp_vertices"], xyz / 1000)
    np.save(head_paths["scalp_triangles"], faces)
    write_json(head_paths["fem_config"], {
        "mesh_path": str(head_paths["mesh"].relative_to(tmp_path)),
        "mesh_sha256": provider.sha256_file(head_paths["mesh"]),
        "external_node_mapping_path": str(head_paths["scalp_mapping"].relative_to(tmp_path)),
        "external_node_mapping_sha256": provider.sha256_file(head_paths["scalp_mapping"])})
    head = {name: provider.sha256_file(path) for name, path in head_paths.items()}
    geometry_path = tmp_path / "geometry.npz"
    np.savez(geometry_path, surface_vertices_m=xyz / 1000, surface_triangles=faces)
    geometry_sha = provider.sha256_file(geometry_path)
    admission_path = tmp_path / "admission.npz"
    np.savez(admission_path, eligible_vertex_mask=np.ones(80, dtype=bool))
    admission_pointer = tmp_path / "results/v2/current_surface_admissibility.json"
    write_json(admission_pointer, {"schema_version": "native-external-exposure/1", "path": "admission.npz",
        "sha256": provider.sha256_file(admission_path), "geometry_sha256": geometry_sha})
    report_path = batch / "report.json"
    write_json(report_path, {"array_sha256": bank_sha, "source_input_sha256": source_sha,
        "candidate_sha256": geometry_sha})
    manifest_path = bank_path.parents[2] / "run_manifest.json"
    write_json(manifest_path, {"source_inputs": "sources.npz", "identity": {"source_input_sha256": source_sha, "head_hashes": head}})
    pointer_path = tmp_path / "results/v2/current_multiregion_bank.json"
    write_json(pointer_path, {"path": str(bank_path.relative_to(tmp_path)),
        "report": str(report_path.relative_to(tmp_path)), "sha256": bank_sha, "candidates": "geometry.npz"})
    # The code the provider fingerprints, without importing native code: the manifest of the workers' closures and a
    # stand-in file for every module it names (the provider hashes the design worker's closure under the root).
    worker_files.code_tree(tmp_path)
    runtime_root = tmp_path / "native_runtime"
    runtime_files = {"python": runtime_root / "bin/python",
        "conda": runtime_root / "conda-meta/simnibs.json",
        "solver": runtime_root / "lib/libdmumps_seq.dylib"}
    locations = {"prefix": runtime_root, "executable": runtime_files["python"], "packages": {}}
    for name in provider.NATIVE_PACKAGES:
        package_root = runtime_root / "site-packages" / name
        origin = package_root / "__init__.py"
        metadata = runtime_root / "site-packages" / (name + "-1.dist-info") / "METADATA"
        runtime_files[name + "_metadata"] = metadata
        runtime_files[name + "_origin"] = origin
        locations["packages"][name] = {"version": "fixture-1", "root": package_root,
            "origin": origin, "metadata": [metadata]}
    for name in provider.SIMNIBS_SOURCE_FILES:
        runtime_files[name] = locations["packages"]["simnibs"]["root"] / name
    runtime_files["compiled"] = locations["packages"]["cortech"]["root"] / "numerical.so"
    for name, path in runtime_files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(("runtime fixture " + name).encode())
    monkeypatch.setattr(provider, "_native_runtime_locations", lambda: locations)
    # The runtime a native field's key names (phase 4, slice 10): the platform and the distributions by version and
    # build. A test changes ``frozen["runtime"]`` where it changed a file of the fixture's prefix before.
    runtime = {"platform": "fixture-64", "distributions": {name: "1.0 fixture_0" for name in (
        "python", "numpy", "scipy", "simnibs", "cortech", "mumps-seq", "libopenblas", "llvm-openmp")}}
    monkeypatch.setattr(provider, "_runtime_member", lambda: json.loads(json.dumps(runtime)))
    record = {"id": "a" * 64, "status": "completed", "dataset_id": "cache",
        "layout": {"xyzMm": xyz[:64].tolist(), "referenceXyzMm": ref.tolist(), "regionIndices": [0] * 32 + [1] * 32}}
    return {"root": tmp_path, "record": record, "xyz": xyz, "ref": ref, "hc": hc, "hb": hb,
        "source_path": source_path, "source_sha": source_sha, "head": head,
        "bank_path": bank_path, "report_path": report_path, "pointer_path": pointer_path,
        "manifest_path": manifest_path, "bank_sha": bank_sha,
        "head_paths": head_paths, "geometry_path": geometry_path,
        "admission_path": admission_path, "admission_pointer": admission_pointer,
        "runtime_files": runtime_files, "runtime_locations": locations, "runtime": runtime}


def completed_design(frozen, schema="design-evaluation/1"):
    xyz = frozen["xyz"][:64].copy()
    xyz[0, 1] += .01
    labels = [0] * 32 + [1] * 32
    result = {"schema": schema, "status": "completed", "forward_mode": "direct_fem",
        "evaluated_xyz_mm": xyz.tolist(), "request": {"design": {
            "coordinate_system": "ernie_native_mm", "unit": "mm", "xyz_mm": (xyz + [0, .1, 0]).tolist(),
            "region_indices": labels}}, "provenance": {"bank_sha256": frozen["bank_sha"]}}
    path = frozen["root"] / "results/v2/design_evaluation_jobs" / ("b" * 64) / "cache.json"
    write_json(path, {"key": "b" * 64, "result": result})
    return {"id": "b" * 64, "status": "completed", "dataset_id": "design_evaluation",
        "layout": {"xyzMm": xyz.tolist(), "referenceXyzMm": frozen["ref"].tolist(), "regionIndices": labels},
        "provenance": {"design_result": {"path": str(path.relative_to(frozen["root"])), "sha256": provider.sha256_file(path)}}}


def fake_native(frozen, *, shift=0.):
    calls = []
    def native(root, xyz, progress, spacing_mm=4):
        calls.append(np.asarray(xyz).copy())
        evaluated = xyz.copy()
        evaluated[0, 2] += shift
        return frozen["hc"][:64].copy(), evaluated, abs(shift), {
            "head_hashes": frozen["head"], "reference_relative_difference": 2e-13,
            "source_qa": {"test_stub": True}, "fem_qa": {"test_stub": True}}
    return calls, native



def table_design(frozen, table_id):
    record = completed_design(frozen)
    path = frozen["root"] / record["provenance"]["design_result"]["path"]
    payload = json.loads(path.read_text())
    payload["result"].update(forward_mode="scalp_node_table", native_qa={"scalp_node_table": {"table_id": table_id}})
    path.unlink()
    write_json(path, payload)
    record["provenance"]["design_result"]["sha256"] = provider.sha256_file(path)
    return record


def fake_table(frozen, table_id, *, head=None):
    def run(root, xyz, progress, spacing_mm):
        return frozen["hc"][:64].copy(), xyz.copy(), 0., {
            "head_hashes": head or frozen["head"], "reference_relative_difference": 1e-13,
            "scalp_node_table": {"table_id": table_id}}
    return run

def test_catalog_verifies_normals_source_order_and_identities(frozen):
    catalog, provenance = provider.load_frozen_source_catalog(frozen["root"])
    assert catalog["generation_normals"].shape == (256, 3)
    assert catalog["source_normals"].shape == (4096, 3)
    np.testing.assert_allclose(np.linalg.norm(catalog["generation_normals"], axis=1), 1., atol=1e-15)
    assert provenance["source_inputs_sha256"] == frozen["source_sha"]
    assert len(provenance["catalog_identity_sha256"]) == 64
    assert not (frozen["root"] / provider.CACHE_RELATIVE_ROOT).exists()


def test_exact_bank_never_calls_native_or_writes_cache(frozen, monkeypatch):
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("native branch called"))
    data, p = provider.load_reception_forward(frozen["root"], frozen["record"], allow_native=True)
    np.testing.assert_array_equal(data["candidate_h"], frozen["hc"][:64])
    assert p["forward_mode"] == "exact_bank" and not p["fem_recomputed"]
    assert not (frozen["root"] / provider.CACHE_RELATIVE_ROOT).exists()


def test_reference_identity_is_exact(frozen):
    record = frozen["record"]
    record["layout"]["xyzMm"] = frozen["ref"].tolist()
    data, p = provider.load_reception_forward(frozen["root"], record)
    np.testing.assert_array_equal(data["candidate_h"], data["baseline_h"])
    assert p["forward_mode"] == "exact_reference"


def test_nonbank_point_cannot_be_replaced_by_nearest(frozen):
    frozen["record"]["layout"]["xyzMm"][0][0] += 1e-10
    with pytest.raises(ValueError, match="nearest-neighbour"):
        provider.load_reception_forward(frozen["root"], frozen["record"], allow_native=True)


def test_new_design_requires_explicit_native_opt_in(frozen, monkeypatch):
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("unscheduled native branch"))
    with pytest.raises(provider.ForwardComputationRequired):
        provider.load_reception_forward(frozen["root"], completed_design(frozen))
    assert not (frozen["root"] / provider.CACHE_RELATIVE_ROOT).exists()


@pytest.mark.parametrize("schema", ["design-evaluation/1", "design-evaluation/2", "design-evaluation/3",
                                    "design-evaluation/4"])
def test_a_design_record_names_a_result_of_0x_or_of_1_0(frozen, monkeypatch, schema):
    """A coordinate evaluation of 0.x (``design-evaluation/1``) or of 1.0 (``/2``; phase 4, slice 14), or one whose
    request selected a plugin (``/3``; plan 0006, slice 6, G9), is read; a version never written is no completed
    evaluation."""
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("unscheduled native branch"))
    record = completed_design(frozen, schema)
    if schema == "design-evaluation/4":
        with pytest.raises(ValueError, match="not a completed matching evaluation"):
            provider.load_reception_forward(frozen["root"], record)
    else:
        with pytest.raises(provider.ForwardComputationRequired):
            provider.load_reception_forward(frozen["root"], record)


def test_native_archive_reuses_exact_h_and_sources_without_second_solve(frozen, monkeypatch):
    record = completed_design(frozen)
    old_design_bytes = (frozen["root"] / record["provenance"]["design_result"]["path"]).read_bytes()
    calls, native = fake_native(frozen)
    monkeypatch.setattr(provider, "_run_native", native)
    data, first = provider.load_reception_forward(frozen["root"], record, allow_native=True)
    repeated, second = provider.load_reception_forward(frozen["root"], record)
    assert len(calls) == 1 and first["forward_mode"] == "native_fem_new" and second["forward_mode"] == "native_fem_cache"
    assert first["fem_recomputed"] and not second["fem_recomputed"]
    for key in data:
        np.testing.assert_array_equal(data[key], repeated[key])
    np.testing.assert_array_equal(repeated["candidate_xyz_mm"], record["layout"]["xyzMm"])
    assert "not exposed or archived" in second["reference_field_origin"]
    manifest = json.loads((frozen["root"] / second["forward_manifest_path"]).read_text())
    assert manifest["array_identities"]["candidate_h"]["shape"] == [64, 4352]
    assert manifest["array_identities"]["generation_normals"]["shape"] == [256, 3]
    assert (frozen["root"] / record["provenance"]["design_result"]["path"]).read_bytes() == old_design_bytes


def test_reprojection_drift_is_retained_as_failure_not_qualified_cache(frozen, monkeypatch):
    record = completed_design(frozen)
    _, native = fake_native(frozen, shift=2e-7)
    monkeypatch.setattr(provider, "_run_native", native)
    with pytest.raises(ValueError, match="re-projection"):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)
    cache_root = frozen["root"] / provider.CACHE_RELATIVE_ROOT
    assert len(list(cache_root.glob("*/attempts/*/failed.json"))) == 1
    assert not list(cache_root.glob("*/cache.json"))


def test_corrupt_native_payload_never_recomputed_silently(frozen, monkeypatch):
    record = completed_design(frozen)
    calls, native = fake_native(frozen)
    monkeypatch.setattr(provider, "_run_native", native)
    _, p = provider.load_reception_forward(frozen["root"], record, allow_native=True)
    manifest = json.loads((frozen["root"] / p["forward_manifest_path"]).read_text())
    payload = frozen["root"] / manifest["payload_path"]
    payload.write_bytes(payload.read_bytes() + b"corrupt")
    with pytest.raises(ValueError, match="payload hash"):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)
    assert len(calls) == 1


@pytest.mark.parametrize("mutate", ["record_coordinate", "bytehash", "source_order", "reference", "duplicate"])
def test_integrity_failures_are_explicit(frozen, mutate):
    record = completed_design(frozen)
    if mutate == "record_coordinate":
        record["layout"]["xyzMm"][0][0] += 1e-10
    elif mutate == "bytehash":
        record["provenance"]["design_result"]["sha256"] = "0" * 64
    elif mutate == "source_order":
        with np.load(frozen["source_path"]) as archive:
            d = {k: archive[k] for k in archive.files}
        d["generation_xyz_mm"] = d["generation_xyz_mm"][::-1]
        np.savez(frozen["source_path"], **d)
        digest = provider.sha256_file(frozen["source_path"])
        for path in [frozen["report_path"], frozen["manifest_path"]]:
            value = json.loads(path.read_text())
            target = value.get("identity", value)
            target["source_input_sha256"] = digest
            write_json(path, value)
    elif mutate == "reference":
        record["layout"]["referenceXyzMm"][0][0] += 1e-10
    else:
        record["layout"]["xyzMm"][0] = record["layout"]["xyzMm"][1]
    with pytest.raises(ValueError):
        provider.load_reception_forward(frozen["root"], record)


def test_global_native_lock_does_not_start_competing_solve(frozen, monkeypatch):
    record = completed_design(frozen)
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("competing native solve"))
    with provider._native_lock(frozen["root"] / provider.CACHE_RELATIVE_ROOT):
        with pytest.raises(ValueError, match="Another native"):
            provider.load_reception_forward(frozen["root"], record, allow_native=True)


@pytest.mark.parametrize("dependency", ["python", "numpy", "scipy", "simnibs", "cortech", "mumps-seq", "libopenblas",
    "llvm-openmp", "platform", "removed", "added"])
def test_a_changed_runtime_cannot_hit_old_native_cache(frozen, monkeypatch, dependency):
    """Another version or build of a named distribution, another platform, a distribution gone or new: another key
    (design 0003, option 3b). The bytes of a file under an unchanged version and build are not in the key."""
    record = completed_design(frozen)
    calls, native = fake_native(frozen)
    monkeypatch.setattr(provider, "_run_native", native)
    _, first = provider.load_reception_forward(frozen["root"], record, allow_native=True)
    index = frozen["root"] / first["forward_cache_path"]
    old_index = index.read_bytes()
    for path in frozen["runtime_files"].values():  # bytes alone: the same runtime, the cache is read
        path.write_bytes(path.read_bytes() + b"changed bytes under the same version and build")
    provider.load_reception_forward(frozen["root"], record)
    if dependency == "platform":
        frozen["runtime"]["platform"] = "other-64"
    elif dependency == "removed":
        del frozen["runtime"]["distributions"]["simnibs"]
    elif dependency == "added":
        frozen["runtime"]["distributions"]["mkl"] = "2025.0 h1_0"
    else:
        frozen["runtime"]["distributions"][dependency] = "1.0 fixture_1"  # another build of the same version
    with pytest.raises(provider.ForwardComputationRequired):
        provider.load_reception_forward(frozen["root"], record)
    assert len(calls) == 1
    assert index.read_bytes() == old_index  # Original evidence is never overwritten.


@pytest.mark.parametrize("part", ["fem_config", "mesh", "scalp_mapping", "scalp_vertices", "scalp_triangles"])
def test_current_head_hashes_are_checked_before_native_cache_hit(frozen, monkeypatch, part):
    record = completed_design(frozen)
    calls, native = fake_native(frozen)
    monkeypatch.setattr(provider, "_run_native", native)
    provider.load_reception_forward(frozen["root"], record, allow_native=True)
    path = frozen["head_paths"][part]
    path.write_bytes(path.read_bytes() + b"head changed")
    with pytest.raises(ValueError, match="Current head"):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["eligible_mask", "pointer_protocol"])
def test_current_admission_changes_require_new_native_cache(frozen, monkeypatch, change):
    record = completed_design(frozen)
    calls, native = fake_native(frozen)
    monkeypatch.setattr(provider, "_run_native", native)
    _, first = provider.load_reception_forward(frozen["root"], record, allow_native=True)
    pointer = json.loads(frozen["admission_pointer"].read_text())
    if change == "eligible_mask":
        mask = np.ones(80, dtype=bool)
        mask[0] = False
        np.savez(frozen["admission_path"], eligible_vertex_mask=mask)
        pointer["sha256"] = provider.sha256_file(frozen["admission_path"])
    else:
        pointer["schema_version"] = "native-external-exposure/next"
    write_json(frozen["admission_pointer"], pointer)
    with pytest.raises(provider.ForwardComputationRequired):
        provider.load_reception_forward(frozen["root"], record)
    assert len(calls) == 1
    assert (frozen["root"] / first["forward_cache_path"]).is_file()


@pytest.mark.parametrize("part,match", [("admission_path", "payload SHA256"), ("geometry_path", "geometry differs")])
def test_current_admission_integrity_failure_precedes_cache_read(frozen, monkeypatch, part, match):
    record = completed_design(frozen)
    calls, native = fake_native(frozen)
    monkeypatch.setattr(provider, "_run_native", native)
    provider.load_reception_forward(frozen["root"], record, allow_native=True)
    path = frozen[part]
    path.write_bytes(path.read_bytes() + b"invalid data")
    with pytest.raises(ValueError, match=match):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["runtime", "admission"])
def test_dependency_change_during_solve_cannot_create_qualified_cache(frozen, monkeypatch, change):
    record = completed_design(frozen)
    _, native = fake_native(frozen)
    def changing_native(*args):
        result = native(*args)
        if change == "runtime":
            frozen["runtime"]["distributions"]["numpy"] = "2.0 changed_during_solve"
        else:
            pointer = json.loads(frozen["admission_pointer"].read_text())
            pointer["schema_version"] += "/changed"
            write_json(frozen["admission_pointer"], pointer)
        return result
    monkeypatch.setattr(provider, "_run_native", changing_native)
    with pytest.raises(ValueError, match="changed during forward computation"):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)
    cache_root = frozen["root"] / provider.CACHE_RELATIVE_ROOT
    assert len(list(cache_root.glob("*/attempts/*/failed.json"))) == 1
    assert not list(cache_root.glob("*/cache.json"))


def test_historical_exact_bank_and_catalog_do_not_requalify_current_admission(frozen, monkeypatch):
    frozen["admission_pointer"].write_bytes(b"no current admission")
    frozen["head_paths"]["mesh"].write_bytes(b"different current head")
    monkeypatch.setattr(provider, "_runtime_member", lambda: pytest.fail("historical path inspected native runtime"))
    catalog, _ = provider.load_frozen_source_catalog(frozen["root"])
    data, provenance = provider.load_reception_forward(frozen["root"], frozen["record"], allow_native=True)
    assert provenance["forward_mode"] == "exact_bank"
    assert catalog["generation_normals"].shape == (256, 3)
    np.testing.assert_array_equal(data["candidate_h"], frozen["hc"][:64])


@pytest.mark.parametrize("part,match", [("simnibs_metadata", "dependency is missing"), ("solver", "MUMPS solver")])
def test_native_runtime_missing_dependencies_fail_closed(frozen, part, match):
    # The reading of the native prefix file by file, which the table builder records in a table's manifest (a key
    # names the runtime by distribution since phase 4, slice 10, and no longer runs this reading).
    frozen["runtime_files"][part].unlink()
    with pytest.raises(ValueError, match=match):
        provider._native_runtime_identity()


def shared_fields(frozen):
    record = completed_design(frozen)
    xyz = np.asarray(record["layout"]["xyzMm"])
    _, native = fake_native(frozen, shift=1e-14)
    h, evaluated, _, qa = native(frozen["root"], xyz, None)
    with provider.design_forward_session(frozen["root"], xyz + [0, .1, 0]) as publish:
        publish(xyz, h, evaluated, qa)
    return record, h, evaluated


def test_design_prepared_fields_are_read_without_native_solve_or_fabricated_receipt(frozen, monkeypatch):
    record, h, evaluated = shared_fields(frozen)
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("duplicate native solve"))
    inputs, provenance = provider.load_reception_forward(frozen["root"], record)
    assert provenance["forward_mode"] == "native_fem_cache"
    assert provenance["fem_recomputed"] is False
    assert provenance["shared_forward_producer"] == "design_evaluation"
    assert "/shared_fields/" in provenance["forward_cache_path"]
    assert "native_origin_record" not in provenance
    assert inputs["candidate_h"].tobytes() == h.tobytes()
    assert inputs["baseline_h"].tobytes() == frozen["hb"].tobytes()
    assert np.asarray(provenance["evaluated_candidate_xyz_mm"]).tobytes() == evaluated.tobytes()
    assert "not exposed or archived" in provenance["reference_field_origin"]
    manifest = json.loads((frozen["root"] / provenance["forward_manifest_path"]).read_text())
    assert manifest["schema"] == provider.shared_native_forward.SCHEMA
    assert "origin_record" not in manifest
    record["provenance"]["design_result"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Design result"):
        provider.load_reception_forward(frozen["root"], record)


@pytest.mark.parametrize("file,match", [("fields.npz", "payload hash"), ("manifest.json", "manifest hash")])
def test_shared_corruption_never_triggers_silent_recalculation(frozen, monkeypatch, file, match):
    record, _, _ = shared_fields(frozen)
    _, provenance = provider.load_reception_forward(frozen["root"], record)
    path = (frozen["root"] / provenance["forward_manifest_path"]).parent / file
    path.write_bytes(path.read_bytes() + b"corrupted")
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("recomputed corruption"))
    with pytest.raises(ValueError, match=match):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)


@pytest.mark.parametrize("change", ["runtime", "code", "admission"])
def test_shared_artifact_is_invalidated_by_current_identity(frozen, change):
    record, _, _ = shared_fields(frozen)
    if change == "runtime":
        frozen["runtime"]["distributions"]["mumps-seq"] = "5.9.0 updated_0"
    elif change == "code":
        path = frozen["root"] / "src/eeglayoutlab/forward/shared_native_forward.py"
        path.write_bytes(path.read_bytes() + b"\n# updated implementation")
    else:
        pointer = json.loads(frozen["admission_pointer"].read_text())
        pointer["schema_version"] += "/next"
        write_json(frozen["admission_pointer"], pointer)
    with pytest.raises(provider.ForwardComputationRequired):
        provider.load_reception_forward(frozen["root"], record)


def test_the_code_of_a_native_field_is_the_design_workers_closure(frozen):
    """Phase 4 plan, slice 5: the native cache and the shared fields are keyed by the import closure of the design
    worker under the root, ``{module name: sha256}``; the provider keeps no list of code files. One byte of any module
    of the closure is another identity; a file outside it changes nothing (another worker's module, and the forward
    inspector script, which the provider's list named and no worker imports)."""
    root = frozen["root"]
    files = worker_files.closure_paths(DESIGN_WORKER)
    # After the modules, the resources they declare (slice 13, step 3): the FEM configuration among them.
    resources = worker_files.resource_paths(DESIGN_WORKER)
    assert "eeglayoutlab/resources/configs/ernie_fem_point_pilot.json" in resources
    code = provider._code_identities(root)
    assert code == code_identity.digests(root, DESIGN_WORKER) and list(code) == [*files, *resources]
    assert list(files) == sorted(files)
    assert all(code[name] == provider.sha256_file(root / path) for name, path in {**files, **resources}.items())
    assert {"eeglayoutlab.workflows", "eeglayoutlab.adapters.paths", "eeglayoutlab.forward.reception_forward_provider",
            "eeglayoutlab.workflows.design_evaluation", "eeglayoutlab.forward.bank",
            "eeglayoutlab.forward.layout_fields", "eeglayoutlab.forward.head_model",
            "eeglayoutlab.forward.shared_native_forward", "eeglayoutlab.workers.design_evaluation",
            "eeglayoutlab.forward.cortical_fem", "eeglayoutlab.forward.surface_admissibility", "eeglayoutlab.adapters.artifacts",
            "eeglayoutlab.forward.forward_pilot"} <= set(code)
    assert not hasattr(provider, "CODE_PATHS") and not any("/" in name for name in code if name not in resources)
    record, _, _ = shared_fields(frozen)
    outside = worker_files.closure_paths()["eeglayoutlab.workflows.source_reception"]
    assert "eeglayoutlab.workflows.source_reception" not in files
    for relative in (outside, "scripts/inspect_ernie_cortical_forward.py"):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_bytes(b"# changed, and in no closure of the design worker\n")
    assert provider._code_identities(root) == code
    assert provider.load_reception_forward(root, record)[1]["forward_mode"] == "native_fem_cache"
    for module, relative in files.items():
        saved = (root / relative).read_bytes()
        (root / relative).write_bytes(saved + b"#")
        changed = provider._code_identities(root)
        assert {name for name in code if changed[name] != code[name]} == {module}
        (root / relative).write_bytes(saved)
    # A module of the closure without its file, and a root whose manifest does not name the worker, fail: the
    # provider never computes or reads a field whose code it cannot name. A missing file is refused as the list of
    # before refused it: a ValueError, not a request to compute.
    (root / files["eeglayoutlab.forward.forward_pilot"]).unlink()
    with pytest.raises(ValueError, match="Native forward code must be existing files inside the repository") as missing:
        provider.load_reception_forward(root, record)
    assert not isinstance(missing.value, provider.ForwardComputationRequired)
    assert isinstance(missing.value.__cause__, FileNotFoundError)
    (root / code_identity.MANIFEST).write_text(
        json.dumps({"schema": code_identity.SCHEMA, "workers": {"run_source_reception": []}}), encoding="utf-8")
    with pytest.raises(ValueError, match="does not record the code of the worker design_evaluation"):
        provider.load_reception_forward(root, record)


def test_shared_input_coordinates_must_match_every_bit(frozen):
    record, _, _ = shared_fields(frozen)
    record["layout"]["xyzMm"][0][0] += 1e-12
    path = frozen["root"] / record["provenance"]["design_result"]["path"]
    saved = json.loads(path.read_text())
    saved["result"]["evaluated_xyz_mm"] = record["layout"]["xyzMm"]
    write_json(path, saved)
    record["provenance"]["design_result"]["sha256"] = provider.sha256_file(path)
    with pytest.raises(provider.ForwardComputationRequired):
        provider.load_reception_forward(frozen["root"], record)


def test_design_and_reception_share_the_global_native_lock(frozen):
    record = completed_design(frozen)
    with provider.design_forward_session(frozen["root"], record["layout"]["xyzMm"]):
        with pytest.raises(ValueError, match="Another native"):
            provider.load_reception_forward(frozen["root"], record, allow_native=True)


def test_changes_during_design_cannot_publish_shared_fields(frozen):
    record = completed_design(frozen)
    xyz = np.asarray(record["layout"]["xyzMm"])
    _, native = fake_native(frozen)
    h, evaluated, _, qa = native(frozen["root"], xyz, None)
    with pytest.raises(provider.shared_native_forward.IdentityChanged):
        with provider.design_forward_session(frozen["root"], xyz) as publish:
            frozen["runtime"]["distributions"]["mumps-seq"] = "5.9.0 updated_during_solve"
            with pytest.raises(provider.shared_native_forward.IdentityChanged, match="changed during shared"):
                publish(xyz, h, evaluated, qa)
    assert not (frozen["root"] / provider.shared_native_forward.RELATIVE_ROOT).exists()


def test_interrupted_shared_publication_never_leaves_a_cache_hit(frozen, monkeypatch):
    def interrupted(*args):
        raise OSError("interrupted before publication")
    monkeypatch.setattr(provider.shared_native_forward.os, "rename", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        shared_fields(frozen)
    cache = frozen["root"] / provider.shared_native_forward.RELATIVE_ROOT
    assert not list(cache.iterdir())


def test_repeated_shared_publication_preserves_archive_bytes(frozen):
    record, _, _ = shared_fields(frozen)
    _, first = provider.load_reception_forward(frozen["root"], record)
    path = frozen["root"] / first["forward_manifest_path"]
    before = path.read_bytes()
    shared_fields(frozen)
    assert path.read_bytes() == before


def test_different_field_for_same_shared_identity_is_rejected(frozen):
    record, h, evaluated = shared_fields(frozen)
    xyz = np.asarray(record["layout"]["xyzMm"])
    _, native = fake_native(frozen)
    _, _, _, qa = native(frozen["root"], xyz, None)
    with provider.design_forward_session(frozen["root"], xyz) as publish:
        h[0, 0] += 1e-12
        with pytest.raises(ValueError, match="different numerical bytes"):
            publish(xyz, h, evaluated, qa)


@pytest.mark.parametrize("preparation_failure", [None, "projection", "solve", "io", "identity", "corruption", "cancel"])
def test_design_preparation_retains_both_original_projection_paths(frozen, monkeypatch, preparation_failure):
    """Two fresh legacy calls must equal one prepared design call, including ULP shifts."""
    from types import SimpleNamespace
    from eeglayoutlab.forward import cortical_fem
    from eeglayoutlab.forward import layout_fields
    from eeglayoutlab.forward import head_model
    data = {"reference_xyz_mm": frozen["ref"], "reference_leadfield_v_per_am": frozen["hb"],
        "_surface_faces": np.array([[0, 1, 2]]), "_surface_vertices_mm": frozen["xyz"],
        "_eligible_surface": np.ones(80, dtype=bool)}
    with np.load(frozen["source_path"]) as source:
        data.update({name: source[name] for name in ("source_xyz_mm", "generation_xyz_mm")})
    class Surface:
        def __init__(self, *args): pass
        def project_points(self, points, **kwargs):
            points = np.asarray(points)
            return (np.zeros(len(points), dtype=int), np.zeros((len(points), 3)),
                    points + [0, 0, 1e-14], None)
    monkeypatch.setitem(sys.modules, "cortech", SimpleNamespace(Surface=Surface))
    monkeypatch.setattr(head_model, "load_head", lambda root: (None, None, frozen["xyz"],
        data["_surface_faces"], None, frozen["head"]))
    models = []
    class Model:
        def __init__(self, *args, gauge_node, progress):
            assert gauge_node == 122743  # the Ernie gauge, now always named by checked_native_model (batch 3)
            self.progress = progress
            self.timings = {"source_operator_seconds": 1., "factorization_seconds": 1.}
            self.source_qa = {"fallback_distance_mm": {"maximum": 0.},
                "interpolation_row_sum_max_error": 0., "normal_operator_constant_field_max_abs": 0.,
                "official_operator_sample_check": {"relative_frobenius_difference": 0.}}
            tags = np.ones(4352, dtype=int)
            tags[[698, 957, 1559, 3408]] = -1
            self.source_qa_arrays = {"containing_tissue_tag_or_minus_one": tags}
            self.calls = 0
            self.projections = 0
            models.append(self)
        def project(self, points):
            self.projections += 1
            if self.projections == 2 and preparation_failure == "projection":
                raise ValueError("Synthetic optional projection failure")
            points = np.asarray(points)
            projected = points + [0, 0, 2e-14]
            return SimpleNamespace(requested_mm=points, projected_mm=projected,
                triangle_ids=np.zeros(len(points), dtype=int), node_rows=np.zeros((len(points), 3), dtype=int),
                barycentric_weights=projected.copy(), distances_mm=np.linalg.norm(projected - points, axis=1))
        def evaluate(self, projection, **kwargs):
            if self.calls == 1 and preparation_failure == "solve":
                raise ValueError("Synthetic optional solve QA failure")
            if self.calls == 1 and preparation_failure == "cancel":
                raise KeyboardInterrupt("Synthetic cancellation")
            self.calls += 1
            self.progress('cortical_fem_electrode_block_complete', completed_electrodes=128, total_electrodes=128)
            h = np.vstack([frozen["hb"], np.repeat(projection.projected_mm[64:, 2, None] * 1e6, 4352, axis=1)])
            return h, {"max_relative_full_system_residual": 0., "max_relative_free_dof_residual": 0.,
                "point_transfer_reciprocity_relative_frobenius": 0.,
                "net_prescribed_current_A_per_electrode": [0.],
                "net_assembled_current_A_per_electrode": [0.],
                "reaction_current_relative_error_per_electrode": [0.]}
    monkeypatch.setattr(cortical_fem, "FixedMeshLeadfield", Model)
    pointer = json.loads(frozen["pointer_path"].read_text())
    report = json.loads(frozen["report_path"].read_text())
    xyz = frozen["xyz"][:64]
    legacy_design = layout_fields.native_field(frozen["root"], xyz, data, pointer, report, lambda *a: None)
    legacy_signal = layout_fields.native_field(frozen["root"], legacy_design[1], data, pointer, report, lambda *a: None)
    assert legacy_design[0].tobytes() != legacy_signal[0].tobytes()
    stored, progress = [], []
    def publish(*args):
        if preparation_failure == "io":
            raise OSError("Synthetic cache disk failure")
        if preparation_failure == "identity":
            raise provider.shared_native_forward.IdentityChanged("Synthetic runtime changed")
        if preparation_failure == "corruption":
            raise provider.shared_native_forward.IntegrityError("Synthetic corrupt shared artifact")
        stored.append(args)
    def compute():
        return layout_fields.native_field(frozen["root"], xyz, data, pointer, report,
            lambda value, _: progress.append(value), reception_publisher=publish)
    if preparation_failure in ("identity", "corruption", "cancel"):
        error_type = {"identity": provider.shared_native_forward.IdentityChanged,
            "corruption": provider.shared_native_forward.IntegrityError,
            "cancel": KeyboardInterrupt}[preparation_failure]
        with pytest.raises(error_type):
            compute()
        return
    optimized = compute()
    if preparation_failure is not None:
        assert optimized[0].tobytes() == legacy_design[0].tobytes()
        assert optimized[1].tobytes() == legacy_design[1].tobytes()
        assert optimized[3]["reception_preparation"]["status"] == "unavailable"
        assert stored == []
        return
    assert len(models) == 3 and models[-1].calls == 2
    for old, new in zip(legacy_design[:2], optimized[:2]):
        assert old.tobytes() == new.tobytes()
    signal_xyz, signal_h, evaluated, qa = stored[0]
    assert signal_xyz.tobytes() == legacy_design[1].tobytes()
    assert signal_h.tobytes() == legacy_signal[0].tobytes()
    assert evaluated.tobytes() == legacy_signal[1].tobytes()
    assert qa == legacy_signal[3]
    assert progress == sorted(progress)


def test_design_session_always_rechecks_identity_when_no_artifact_was_prepared(frozen):
    record = completed_design(frozen)
    with pytest.raises(provider.shared_native_forward.IdentityChanged):
        with provider.design_forward_session(frozen["root"], record["layout"]["xyzMm"]):
            frozen["runtime"]["distributions"]["mumps-seq"] = "5.9.0 changed_during_preparation"


def test_table_design_reuses_its_table_without_native_identity_or_cache(frozen, monkeypatch):
    record = table_design(frozen, "t" * 64)
    monkeypatch.setattr(provider, "_run_native", lambda *a: pytest.fail("native solve for table design"))
    monkeypatch.setattr(provider, "_native_identity", lambda *a: pytest.fail("native runtime inspected"))
    monkeypatch.setattr(provider, "_run_table", fake_table(frozen, "t" * 64))
    data, p = provider.load_reception_forward(frozen["root"], record)
    np.testing.assert_array_equal(data["candidate_h"], frozen["hc"][:64])
    assert p["forward_mode"] == "scalp_node_table" and not p["fem_recomputed"]
    assert p["design_result"]["scalp_node_table_id"] == "t" * 64
    assert not (frozen["root"] / provider.CACHE_RELATIVE_ROOT).exists()


@pytest.mark.parametrize("change", ["table", "head"])
def test_table_design_rejects_a_replaced_table_or_head(frozen, monkeypatch, change):
    record = table_design(frozen, "t" * 64)
    run = (fake_table(frozen, "u" * 64) if change == "table"
           else fake_table(frozen, "t" * 64, head={**frozen["head"], "mesh": "0" * 64}))
    monkeypatch.setattr(provider, "_run_table", run)
    with pytest.raises(ValueError, match="已更换" if change == "table" else "head identity"):
        provider.load_reception_forward(frozen["root"], record)


# --- The spacing a design was evaluated with (``min_spacing_mm``) ------------------------------------------------------

def spaced_design(frozen, mode, spacing=None, gap=3.5, step=1):
    """A completed evaluation whose first two points are ``gap`` mm apart and the others ``5 * step`` mm (64 points,
    or 40 with ``step`` 2), evaluated with ``min_spacing_mm`` ``spacing`` (``None``: the request names none, which
    is 4 mm)."""
    xyz = frozen["xyz"][:64 * step:step].copy()
    xyz[0, 0] = xyz[1, 0] - gap
    labels = [0] * (len(xyz) // 2) + [1] * (len(xyz) - len(xyz) // 2)
    request = {"design": {"coordinate_system": "ernie_native_mm", "unit": "mm", "xyz_mm": xyz.tolist(),
                          "region_indices": labels}}
    if spacing is not None:
        request["min_spacing_mm"] = spacing
    result = {"schema": "design-evaluation/2", "status": "completed", "forward_mode": mode,
        "evaluated_xyz_mm": xyz.tolist(), "request": request, "provenance": {"bank_sha256": frozen["bank_sha"]}}
    if mode == "scalp_node_table":
        result["native_qa"] = {"scalp_node_table": {"table_id": "t" * 64}}
    path = frozen["root"] / "results/v2/design_evaluation_jobs" / ("c" * 64) / "cache.json"
    write_json(path, {"key": "c" * 64, "result": result})
    return {"id": "c" * 64, "status": "completed", "dataset_id": "design_evaluation",
        "layout": {"xyzMm": xyz.tolist(), "referenceXyzMm": frozen["ref"].tolist(), "regionIndices": labels},
        "provenance": {"design_result": {"path": str(path.relative_to(frozen["root"])), "sha256": provider.sha256_file(path)}}}


@pytest.fixture
def projection(frozen, monkeypatch):
    """The provider's own ``_run_table`` and ``_run_native`` over the real ``layout_fields``: ``table_field`` and the
    spacing check of ``candidate_projector`` run as they are. Stand-ins replace only the files (the bank, the scalp, the
    table) and the native solve, which checks its points with the real projector. Returns the spacings the projector
    was given."""
    from types import SimpleNamespace
    from eeglayoutlab.forward import bank, head_model, layout_fields, scalp_node_table
    faces = np.array([[0, 1, 2]])
    data = {"reference_xyz_mm": frozen["ref"], "reference_leadfield_v_per_am": frozen["hb"],
        "_surface_faces": faces, "_surface_vertices_mm": frozen["xyz"], "_eligible_surface": np.ones(80, dtype=bool)}
    pointer, report = json.loads(frozen["pointer_path"].read_text()), json.loads(frozen["report_path"].read_text())
    monkeypatch.setattr(bank, "load_bank", lambda root, candidate_fields=True: (data, pointer, report))
    monkeypatch.setitem(sys.modules, "cortech", SimpleNamespace(Surface=lambda vertices, faces: SimpleNamespace(
        project_points=lambda points, pttris: (np.zeros(len(points), int), None, np.asarray(points, float), None))))
    monkeypatch.setattr(head_model, "load_scalp", lambda root: (frozen["xyz"], faces, None, frozen["head"]))
    monkeypatch.setattr(scalp_node_table, "project", lambda vertices, faces, points: {
        "distances_mm": np.zeros(len(points)), "projected_mm": np.asarray(points, float),
        "vertex_rows": np.zeros((len(points), 3), int), "barycentric_weights": np.full((len(points), 3), 1 / 3)})
    monkeypatch.setattr(scalp_node_table, "load", lambda root: SimpleNamespace(
        superpose=lambda rows, weights: np.vstack([frozen["hb"], frozen["hc"][:len(rows) - 64]]),
        provenance=lambda: {"table_id": "t" * 64}))
    spacings, projector = [], layout_fields.candidate_projector

    def recorded(vertices, faces, data, spacing_mm=layout_fields.DEFAULT_SPACING_MM):
        spacings.append(spacing_mm)
        return projector(vertices, faces, data, spacing_mm)
    monkeypatch.setattr(layout_fields, "candidate_projector", recorded)

    def native_field(root, points, data, pointer, report, progress, *, reception_publisher=None,
                     spacing_mm=layout_fields.DEFAULT_SPACING_MM):
        projected = layout_fields.candidate_projector(frozen["xyz"], faces, data, spacing_mm)(points)
        return frozen["hc"][:len(points)].copy(), projected, 0., {
            "head_hashes": frozen["head"], "reference_relative_difference": 2e-13,
            "source_qa": {"test_stub": True}, "fem_qa": {"test_stub": True}}
    monkeypatch.setattr(layout_fields, "native_field", native_field)
    return spacings


@pytest.mark.parametrize("mode", ["scalp_node_table", "direct_fem"])
def test_a_design_evaluated_below_4_mm_is_projected_with_its_own_spacing(frozen, projection, mode):
    """Two points 3.5 mm apart, evaluated with ``min_spacing_mm`` 3: signal simulation projects them with 3 mm, as the
    evaluation did, and does not refuse them with the 4 mm default."""
    record = spaced_design(frozen, mode, spacing=3)
    data, p = provider.load_reception_forward(frozen["root"], record, allow_native=True)
    assert projection == [3]
    assert p["forward_mode"] == ("scalp_node_table" if mode == "scalp_node_table" else "native_fem_new")
    assert data["candidate_h"].shape == (64, 4352)
    np.testing.assert_array_equal(data["candidate_h"], frozen["hc"][:64])
    np.testing.assert_array_equal(data["candidate_xyz_mm"], record["layout"]["xyzMm"])


@pytest.mark.parametrize("mode", ["scalp_node_table", "direct_fem"])
def test_the_spacing_of_a_design_is_still_checked(frozen, projection, mode):
    """The check itself stays: 4 mm for a design whose request names no spacing, the design's own otherwise."""
    with pytest.raises(ValueError) as caught:
        provider.load_reception_forward(frozen["root"], spaced_design(frozen, mode), allow_native=True)
    assert str(caught.value) == "表面投影后的电极点距小于4 mm。" and projection == [4]
    with pytest.raises(ValueError) as caught:
        provider.load_reception_forward(frozen["root"], spaced_design(frozen, mode, spacing=3.6), allow_native=True)
    assert str(caught.value) == "表面投影后的电极点距小于3.6 mm。" and projection == [4, 3.6]
    with pytest.raises(ValueError) as caught:  # 5.5 mm apart, evaluated at 6 mm: a record no evaluation writes
        provider.load_reception_forward(frozen["root"], spaced_design(frozen, mode, spacing=6, gap=5.5),
                                        allow_native=True)
    assert str(caught.value) == "表面投影后的电极点距小于6 mm。" and projection == [4, 3.6, 6]


@pytest.mark.parametrize("mode", ["scalp_node_table", "direct_fem"])
@pytest.mark.parametrize("spacing", [None, 6])
def test_a_design_of_4_mm_or_more_gives_the_fields_and_the_provenance_of_before(frozen, projection, mode, spacing):
    """A design at the 4 mm default is projected with 4, the value the provider's calls left to the default before,
    and one evaluated with more with its own, which its points keep. Neither gains a member in its provenance."""
    record = spaced_design(frozen, mode, spacing=spacing, gap=7., step=2)  # 40 points, 7 mm and 10 mm apart
    data, p = provider.load_reception_forward(frozen["root"], record, allow_native=True)
    assert projection == [4 if spacing is None else 6]
    np.testing.assert_array_equal(data["candidate_h"], frozen["hc"][:40])
    np.testing.assert_array_equal(data["baseline_h"], frozen["hb"])
    table = {"scalp_node_table_id"} if mode == "scalp_node_table" else set()
    assert set(p["design_result"]) == {"path", "sha256", "forward_mode", "frozen_coordinate_identity"} | table
    assert "spacing_mm" not in p and "min_spacing_mm" not in p
    if mode == "scalp_node_table":
        assert set(p["native_qa"]) == {"head_hashes", "reference_relative_difference", "scalp_node_table",
                                       "electrode_count", "projection_distance_mm", "superposition", "timings_seconds"}


@pytest.mark.parametrize("mode", ["scalp_node_table", "direct_fem"])
@pytest.mark.parametrize("spacing", [0, -3, 12.5, True, "3", None, float("nan")])
def test_a_saved_spacing_that_no_evaluation_writes_is_refused(frozen, projection, mode, spacing):
    record = spaced_design(frozen, mode, spacing=3)
    path = frozen["root"] / record["provenance"]["design_result"]["path"]
    payload = json.loads(path.read_text())
    payload["result"]["request"]["min_spacing_mm"] = spacing
    path.unlink()
    path.write_text(json.dumps(payload))  # with NaN, which the provider's own writer refuses
    record["provenance"]["design_result"]["sha256"] = provider.sha256_file(path)
    with pytest.raises(ValueError, match="invalid min_spacing_mm"):
        provider.load_reception_forward(frozen["root"], record, allow_native=True)
    assert projection == [] and not list((frozen["root"] / provider.CACHE_RELATIVE_ROOT).glob("*/attempts/*"))


def test_the_shared_fields_are_kept_in_the_caches_directory_and_named_from_it(tmp_path):
    """Phase 4, slice 11: a worker the service started publishes the fields a design shares with signal simulation
    in the caches' directory it was told, and names them from there; one started by hand keeps them under its root,
    named from the root. Nothing is written under the root in the first case."""
    from eeglayoutlab.adapters import data_files
    from eeglayoutlab.forward import shared_native_forward as shared

    root = tmp_path / 'root'
    root.mkdir()
    given = data_files.from_environment(root, {data_files.CACHE: str(tmp_path / 'cache')})
    assert provider.native_cache(given) == tmp_path.resolve() / 'cache/reception-forward'
    assert provider.native_cache(root) == root.resolve() / provider.CACHE_RELATIVE_ROOT
    rng = np.random.default_rng(0)
    expected = {'baseline_h': rng.normal(size=(64, 5)), 'baseline_xyz_mm': rng.normal(size=(64, 3))}
    arrays = {**expected, 'candidate_h': rng.normal(size=(64, 5)),
              'evaluated_candidate_xyz_mm': rng.normal(size=(64, 3))}
    identity = {'fields': 'synthetic'}
    for where, base, prefix in ((given, tmp_path / 'cache', 'reception-forward'),
                                (root, root, 'results/v2/reception_forward')):
        key = shared.publish(where, identity, arrays, {'producer': 'test'})
        entry = base / prefix / 'shared_fields' / key
        assert sorted(item.name for item in entry.iterdir()) == ['cache.json', 'fields.npz', 'manifest.json']
        if where is given:
            assert list(root.iterdir()) == []
        found, manifest, paths = shared.read(where, identity, expected)
        assert all(np.array_equal(found[name], arrays[name]) for name in arrays) and manifest['key'] == key
        assert paths['cache_path'] == f'{prefix}/shared_fields/{key}/cache.json'
        assert paths['manifest_path'] == f'{prefix}/shared_fields/{key}/manifest.json'


def test_a_design_record_named_by_kind_and_key_is_read_inside_the_records_directory(tmp_path):
    """Phase 4, slice 11: the reference the service sends, ``{kind, key, sha256}``, is read in the records'
    directory the service gave (``EEGLAYOUTLAB_RESULTS``), links resolved, and must stay inside the directory of
    design evaluations; a worker started by hand reads it where a root held it until 1.0. ``{path, sha256}`` is
    still read under the root."""
    from eeglayoutlab.adapters import data_files

    root, results, outside = tmp_path / "root", tmp_path / "results", tmp_path / "outside"
    key, other = "a" * 64, "b" * 64
    given = data_files.from_environment(root, {data_files.RESULTS: str(results)})
    link = {"kind": "design-evaluation", "key": key, "sha256": "0" * 64}
    for base in (results / "design-evaluation", root / "results/v2/design_evaluation_jobs"):
        (base / key).mkdir(parents=True)
        (base / key / "cache.json").write_text("{}", encoding="utf-8")
    assert provider._design_record_file(given, link, key) == (results / "design-evaluation" / key / "cache.json").resolve()
    assert provider._design_record_file(root.resolve(), link, key) == \
        (root / "results/v2/design_evaluation_jobs" / key / "cache.json").resolve()
    old = {"path": f"results/v2/design_evaluation_jobs/{key}/cache.json", "sha256": "0" * 64}
    assert provider._design_record_file(root.resolve(), old, key).name == "cache.json"
    (outside / other).mkdir(parents=True)
    (outside / other / "cache.json").write_text("{}", encoding="utf-8")
    (results / "design-evaluation" / other).symlink_to(outside / other, target_is_directory=True)
    for bad, record_id in (({**link, "key": other}, other),  # a link out of the records' directory
                           ({**link, "key": "c" * 64}, "c" * 64),  # no such record
                           (link, other),  # another record than the one named
                           ({**link, "kind": "radius-search"}, key),
                           ({**link, "path": old["path"]}, key)):
        with pytest.raises(ValueError):
            provider._design_record_file(given, bad, record_id)


def test_the_banks_mapped_copy_is_in_the_caches_directory_given_else_under_the_root(tmp_path):
    """Phase 4, slice 11: the sidecar of a bank is ``<cache>/bank-mmap/<bank sha256>`` when the service gave the
    caches' directory, and under the root for a worker started by hand."""
    from eeglayoutlab.adapters import data_files
    from eeglayoutlab.forward import bank

    root, cache = tmp_path / "root", tmp_path / "cache"
    root.mkdir()
    sha = "d" * 64
    given = data_files.from_environment(root, {data_files.CACHE: str(cache)})
    assert bank.bank_mmap_directory({"_root": given, "_bank_sha256": sha}) == cache.resolve() / "bank-mmap" / sha
    assert bank.bank_mmap_directory({"_root": root, "_bank_sha256": sha}) == root.resolve() / "results/v2/bank_mmap" / sha
