#!/usr/bin/env python3
"""Build the precomputed scalp-node FEM superposition table on a qualified native host.

Preview is the default. --execute computes the row of every table vertex
(scalp_node_table.VERTEX_RULE): the normal leadfield for +1 A at the vertex's volume node and
-1 A at the gauge node, with the qualified single-threaded MUMPS path (one factorization per
worker). --method source-reciprocity (the default for --head) solves once per source,
T[s]^T against the gauge, and reads the solution at every table node (the gauge-reduced
system is symmetric, so this is the same row); each worker takes a run of whole source
blocks, and a seeded sample of table rows (scalp_node_table.RECIPROCITY_SAMPLE_COUNT) is also
solved directly as node loads and must agree within 1e-9 per row. --method node-loads (the default for the Ernie nominal and
scenario tables, whose published bytes it reproduces) solves a unit load per table vertex.
The builder merges worker shards, verifies the table against a direct FEM solve of the
standard64 reference, and atomically publishes it together with its pointer. Each worker
needs roughly 10 GiB of RAM.

    PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_scalp_node_table --jobs 4
    PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_scalp_node_table --jobs 4 --execute
    PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_scalp_node_table --verify
    PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_scalp_node_table --head ID --jobs 3 --execute

--conductivity-scenario NAME builds the data-generating table of a named scenario
in configs/conductivity_scenarios.json under results/v2/scalp_node_table_scenarios/NAME
with its own pointer. Its standard64 check is against a direct FEM solve with the
same conductivities; the difference from the nominal bank is recorded, not gated.

--head ID builds the table of an additional head package (eeglayoutlab.workers.build_head_package)
under results/v2/heads/ID/table, checked against a direct FEM solve of the mapped
standard64 reference on that head. A source-reciprocity build solves every source in the
same right-hand-side block whatever --jobs is.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_key] = "1"
# The scientific root, the tree that holds ``src/``: this file is ``src/eeglayoutlab/workers/build_scalp_node_table.py``
# there (``scripts/build_scalp_node_table.py`` until phase 4, slice 7). Started as a module the root's ``src`` is on
# the import path already; a shard (``build``) and a start by the file's path need the line below.
SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src"))

import numpy as np  # noqa: E402

# No bytecode from here on: the evaluation module set this when it was imported, a few imports further down, until
# phase 4 took every such setting out of the science code (the thread variables are set above).
sys.dont_write_bytecode = True

from eeglayoutlab.adapters.artifacts import sha256_file  # noqa: E402
from eeglayoutlab.forward import bank as forward_bank, layout_fields  # noqa: E402
from eeglayoutlab.forward import head_package as hp  # noqa: E402
from eeglayoutlab.forward import scalp_node_table as snt  # noqa: E402

BUILDER_CODE = ("src/eeglayoutlab/workers/build_scalp_node_table.py", "src/eeglayoutlab/forward/scalp_node_table.py",
                "src/eeglayoutlab/forward/bank.py", "src/eeglayoutlab/forward/layout_fields.py",
                "src/eeglayoutlab/forward/head_model.py",
                "src/eeglayoutlab/forward/cortical_fem.py", "src/eeglayoutlab/forward/head_package.py",
                "src/eeglayoutlab/forward/surface_admissibility.py", "src/eeglayoutlab/forward/forward_pilot.py",
                "src/eeglayoutlab/forward/reception_forward_provider.py")
SCENARIO_CONFIG = "configs/conductivity_scenarios.json"
SCENARIO_DATA = (SCENARIO_CONFIG,)  # read from --repository-root, like the head and bank
# The resource this builder reads beside those of the modules it imports (``adapters.resources``), declared as every
# reader declares its own; a builder runs in a checkout, where the file and its copy are held equal.
RESOURCES = (SCENARIO_CONFIG,)
SUPERPOSITION_TOLERANCE = 1e-9  # relative Frobenius, table vs direct FEM at standard64
SECONDS_PER_NODE = (0.08, 0.34)  # wall s x jobs / rows of the 30 builds of 2026-11-20..30: 0.082-0.135, 0.337 contended
# Reciprocity: one right-hand side per source (the same cost as a node load, measured on a submesh), plus each
# worker's mesh, source operator, assembly, factorization, reference and sample (ixi230, 2026-12-01: 308 s with 1
# worker and 192 s with 2, so about 0.053 s per source and 77 s of setup; Ernie's setup is about twice a head's).
SECONDS_PER_SOURCE = (0.05, 0.34)
SETUP_SECONDS = (60, 160)
PROGRESS_SECONDS = 15
MERGE_ROWS = 4096
METHODS = (snt.METHOD_RECIPROCITY, snt.METHOD_NODE_LOADS)


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def plan(root, head=None):
    if head is not None:
        return None, hp.table_vertices(hp.load(root, head))
    data, _pointer, _report = forward_bank.load_bank(root)
    vertices = snt.table_vertices(data["_eligible_surface"], data["_surface_faces"],
                                  data["_candidate_vertex_indices"], data["_allowed_bank"])
    return data, vertices


def code_identity(root, scenario=None):
    """SHA256 of the code that runs (workers import this script's tree) and of the data files read from ``root``."""
    files = [(SOURCE_ROOT, name) for name in BUILDER_CODE] + [(Path(root), name) for name in (SCENARIO_DATA if scenario else ())]
    missing = [str(base / name) for base, name in files if not (base / name).is_file()]
    if missing:
        raise SystemExit(f"Builder files missing: {missing}")
    return {name: sha256_file(base / name) for base, name in files}


def head_model(root, head, progress):
    """Native model of a head package: its mesh, default conductivities, sources and gauge."""
    from simnibs.mesh_tools import mesh_io
    package = hp.load(root, head)
    m = package.manifest
    mesh_path = (root / m["inputs"]["mesh"]) if not Path(m["inputs"]["mesh"]).is_absolute() else Path(m["inputs"]["mesh"])
    if sha256_file(mesh_path) != m["inputs"]["mesh_sha256"]:
        raise ValueError("Head package mesh differs from its manifest")
    mesh = mesh_io.read_msh(str(mesh_path))
    cond = np.zeros(mesh.elm.nr)
    for tag, value in m["conductivity_by_tetrahedron_tag"].items():
        cond[mesh.elm.get_tetrahedra(int(tag))] = value
    s = package.sources
    model, source_qa = layout_fields.checked_native_model(
        mesh, cond, package.scalp["vertices_mm"], package.scalp["triangles"], package.scalp["node_rows"],
        np.vstack([s["source_xyz_mm"], s["generation_xyz_mm"]]), np.vstack([s["source_normals"], s["generation_normals"]]),
        progress, gauge_node=package.gauge_node, exceptions=m["source_qa"]["exceptions"])
    reference = {"triangle_ids": package.mapping["reference_triangle_ids"], "barycentric_weights": package.mapping["reference_weights"],
                 "points": package.mapping["reference_xyz_mm"]}
    return model, source_qa, package.scalp["triangles"], reference, {"head_package": package.manifest_sha256}


def shard_vertices(vertices, index, count):
    return np.array_split(vertices, count)[index]


def sample_worker(count):
    """The worker that solves the direct node-load sample: not worker 0, which solves the reference."""
    return min(1, count - 1)


def default_method(head):
    return snt.METHOD_RECIPROCITY if head is not None else snt.METHOD_NODE_LOADS


def progress_reporter(index, stage):
    last = [time.perf_counter()]
    def report(done, total):
        if time.perf_counter() - last[0] > PROGRESS_SECONDS or done == total:
            last[0] = time.perf_counter()
            emit(shard=index, stage=stage, completed=done, total=total)
    return report


def run_shard(root, staging, index, count, block_size, scenario=None, head=None, method=snt.METHOD_NODE_LOADS):
    """One worker: factorize once, solve its share of nodes (or sources), write rows (columns) and QA."""
    from threadpoolctl import threadpool_info, threadpool_limits
    from eeglayoutlab.forward.head_model import load_head
    from eeglayoutlab.forward import reception_forward_provider as provider
    started = time.perf_counter()
    every = plan(root, head)[1]
    vertices = shard_vertices(every, index, count) if method == snt.METHOD_NODE_LOADS else every
    progress = lambda stage, **values: emit(shard=index, stage=stage)  # noqa: E731
    if head is not None:
        model, source_qa, faces, reference_points, head_hashes = head_model(root, head, progress)
        mapping = hp.load(root, head).scalp["node_rows"]
    else:
        data, pointer, report = forward_bank.load_bank(root)
        mesh, cond, surface, faces, mapping, head_hashes = load_head(root, scenario)
        if not np.array_equal(faces, data["_surface_faces"]) or not np.allclose(surface, data["_surface_vertices_mm"], rtol=0, atol=1e-9):
            raise ValueError("Native and screened surface indexing differ")
        sources, normals = layout_fields.frozen_sources(root, pointer, report, data, head_hashes)
        model, source_qa = layout_fields.checked_native_model(mesh, cond, surface, faces, mapping, sources, normals, progress)
        if model.gauge_node != snt.GAUGE_NODE_ONE_BASED:
            raise ValueError("Native gauge differs from the table definition")
        reference_points = {"points": data["reference_xyz_mm"]}
    extra = {}
    with threadpool_limits(limits=1):
        model.prepare_solver()
        pools = threadpool_info()
        if any(p["num_threads"] != 1 for p in pools):
            raise ValueError("Native FEM thread limit could not be enforced")
        if index == 0:
            # Direct reference solve along native_field's path, for the table check.
            projection = model.project(reference_points["points"], **{k: v for k, v in reference_points.items() if k != "points"})
            reference_h, reference_qa = model.evaluate(projection, block_size=4)
            extra = {"reference_direct_h": reference_h,
                     "reference_vertex_rows": faces[projection.triangle_ids],
                     "reference_weights": projection.barycentric_weights}
            emit(shard=index, stage="reference_direct_complete",
                 max_relative_residual=reference_qa["max_relative_full_system_residual"])
        if method == snt.METHOD_NODE_LOADS:
            rows, qa = snt.solve_node_rows(model, mapping[vertices], block_size=block_size,
                                           progress=progress_reporter(index, "nodes"))
        else:
            if index == sample_worker(count):
                positions = snt.sample_positions(len(vertices))
                sample_rows, sample_qa = snt.solve_node_rows(model, mapping[vertices[positions]], block_size=block_size)
                snt.check_node_qa(sample_qa)
                extra.update(sample_positions=positions, sample_rows=sample_rows,
                             **{f"sample_{name}": value for name, value in sample_qa.items()})
                emit(shard=index, stage="node_sample_complete", rows=int(len(positions)))
            start, stop = snt.source_blocks(snt.SOURCE_COUNT, block_size, index, count)
            columns = np.lib.format.open_memmap(staging / f"shard-{index}-sources.npy", mode="w+", dtype="<f8",
                                                shape=(stop - start, len(vertices)))
            _, qa = snt.solve_source_columns(model, mapping[vertices], start, stop, block_size=block_size, out=columns,
                                             progress=progress_reporter(index, "sources"))
            columns.flush()
            del columns
    if method == snt.METHOD_NODE_LOADS:
        snt.check_node_qa(qa)
        np.save(staging / f"shard-{index}-rows.npy", rows)
        np.savez(staging / f"shard-{index}-qa.npz", vertex_indices=vertices, **qa, **extra)
        share = {"vertices": int(len(vertices))}
    else:
        snt.check_source_qa(qa)
        np.savez(staging / f"shard-{index}-qa.npz", source_range=np.array([start, stop]), **qa, **extra)
        share = {"sources": [start, stop]}
    info = {"shard": index, **share, "seconds": time.perf_counter() - started,
            "timings": dict(model.timings), "threadpools": pools, "head_hashes": head_hashes,
            "source_qa_fallback_max_mm": source_qa["fallback_distance_mm"]["maximum"]}
    if index == 0:
        runtime = provider._native_runtime_identity()
        info.update(native_runtime_sha256=provider._json_sha(runtime), python=sys.version,
                    numpy=np.__version__, simnibs=runtime["packages"]["simnibs"]["version"])
    (staging / f"shard-{index}.json").write_text(json.dumps(info, ensure_ascii=False))
    model.close()


def forward(stream, index):
    for line in stream:
        sys.stdout.write(f"[worker {index}] {line}")
        sys.stdout.flush()


def merge_reciprocal(staging, vertices, jobs, block_size):
    """Transpose the workers' sources x nodes shards into rows.npy; the source and sample QA.

    A table node at the gauge reads the gauge potential, which solve_source_columns checks is exactly 0.
    """
    rows = np.lib.format.open_memmap(staging / snt.ROWS_NAME, mode="w+", dtype="<f8", shape=(len(vertices), snt.SOURCE_COUNT))
    source = {name: np.empty(snt.SOURCE_COUNT) for name in snt.SOURCE_QA_ARRAYS}
    reference = sample = None
    for index in range(jobs):
        start, stop = snt.source_blocks(snt.SOURCE_COUNT, block_size, index, jobs)
        part = np.load(staging / f"shard-{index}-sources.npy", mmap_mode="r")
        if part.shape != (stop - start, len(vertices)) or part.dtype != np.dtype("<f8"):
            raise ValueError("Worker shard covers unexpected sources")
        for first in range(0, len(vertices), MERGE_ROWS):
            rows[first:first + MERGE_ROWS, start:stop] = part[:, first:first + MERGE_ROWS].T
        del part
        with np.load(staging / f"shard-{index}-qa.npz") as archive:
            if archive["source_range"].tolist() != [start, stop]:
                raise ValueError("Worker shard covers unexpected sources")
            for name in snt.SOURCE_QA_ARRAYS:
                source[name][start:stop] = archive[name]
            if index == 0:
                reference = {k: archive[k] for k in ("reference_direct_h", "reference_vertex_rows", "reference_weights")}
            if index == sample_worker(jobs):
                sample = {k: archive[k] for k in archive.files if k.startswith("sample_")}
    rows.flush()
    positions = sample["sample_positions"]
    difference = snt.sample_differences(sample["sample_rows"], rows[positions])
    qa = {"source": source, "sample_positions": positions, "sample_relative_difference": difference,
          "sample": {name: sample[f"sample_{name}"] for name in snt.QA_ARRAYS}}
    return rows, qa, reference


def build(root, jobs, block_size, scenario=None, head=None, method=snt.METHOD_NODE_LOADS):
    started = time.perf_counter()
    frozen = None if head is not None else snt.frozen_identity(root)
    identity = snt.expected_identity(root, scenario, head)
    _data, vertices = plan(root, head)
    code = code_identity(root, scenario)
    staging = snt.create_staging(root, scenario, head)
    emit(stage="start", vertices=int(len(vertices)), jobs=jobs, method=method,
         **({"sources": snt.SOURCE_COUNT} if method == snt.METHOD_RECIPROCITY else {}), staging=str(staging))
    workers = []
    for index in range(jobs):
        # A shard is started by this file's path, not as a module (``-m``): isolated mode (``-I``) ignores
        # ``PYTHONPATH``, so the package would not be found; the file puts its root's ``src`` on the path itself.
        command = [sys.executable, "-I", str(Path(__file__).resolve()), "--repository-root", str(root),
                   "--shard", f"{index}/{jobs}", "--staging", str(staging), "--block-size", str(block_size),
                   "--method", method,
                   *(["--conductivity-scenario", scenario] if scenario else []), *(["--head", head] if head else [])]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        thread = threading.Thread(target=forward, args=(process.stdout, index), daemon=True)
        thread.start()
        workers.append((process, thread))
    codes = [process.wait() for process, _thread in workers]
    for _process, thread in workers:
        thread.join()
    failed = [index for index, code in enumerate(codes) if code != 0]
    if failed:
        raise SystemExit(f"Workers failed: {failed}; staging kept for inspection at {staging}")
    shards = [json.loads((staging / f"shard-{index}.json").read_text()) for index in range(jobs)]
    if method == snt.METHOD_RECIPROCITY:
        rows, qa, reference = merge_reciprocal(staging, vertices, jobs, block_size)
        worst = float(np.max(qa["sample_relative_difference"]))
        emit(stage="merged", sample_max_relative_row_difference=worst)
        if not worst <= snt.RECIPROCITY_TOLERANCE:
            raise SystemExit(f"Reciprocal rows differ from direct node solves ({worst}); staging kept at {staging}")
    else:
        rows = np.lib.format.open_memmap(staging / snt.ROWS_NAME, mode="w+", dtype="<f8", shape=(len(vertices), snt.SOURCE_COUNT))
        qa = {name: np.empty(len(vertices)) for name in snt.QA_ARRAYS}
        offset, reference = 0, None
        for index in range(jobs):
            part = np.load(staging / f"shard-{index}-rows.npy")
            with np.load(staging / f"shard-{index}-qa.npz") as archive:
                if not np.array_equal(archive["vertex_indices"], shard_vertices(vertices, index, jobs)):
                    raise ValueError("Worker shard covers unexpected vertices")
                for name in snt.QA_ARRAYS:
                    qa[name][offset:offset + len(part)] = archive[name]
                if index == 0:
                    reference = {k: archive[k] for k in ("reference_direct_h", "reference_vertex_rows", "reference_weights")}
            rows[offset:offset + len(part)] = part
            offset += len(part)
        rows.flush()
    positions = np.searchsorted(vertices, reference["reference_vertex_rows"])
    if not np.array_equal(vertices[positions], reference["reference_vertex_rows"]):
        raise ValueError("Standard64 reference triangles are outside the admissible table vertices")
    superposed = snt.superpose_rows(np.asarray(rows[positions.reshape(-1)]).reshape(*positions.shape, snt.SOURCE_COUNT),
                                    reference["reference_weights"])
    direct = reference["reference_direct_h"]
    verification = {
        "standard64_superposition_vs_direct_fem_relative_frobenius": float(np.linalg.norm(superposed - direct) / np.linalg.norm(direct)),
        "tolerance_superposition_vs_direct": SUPERPOSITION_TOLERANCE}
    if head is None:
        bank = forward_bank.load_bank(root)[0]["reference_leadfield_v_per_am"]
        verification.update({
            "standard64_superposition_vs_bank_relative_frobenius": float(np.linalg.norm(superposed - bank) / np.linalg.norm(bank)),
            "standard64_direct_fem_vs_bank_relative_frobenius": float(np.linalg.norm(direct - bank) / np.linalg.norm(bank)),
            # A scenario head differs from the nominal bank by design; that difference is descriptive.
            "tolerance_vs_bank": 1e-8 if scenario is None else None})
    else:
        # A head package has no frozen bank; its only reference check is the direct solve on that head.
        verification["reference"] = "mapped standard64 on the head package"
    if (verification["standard64_superposition_vs_direct_fem_relative_frobenius"] > SUPERPOSITION_TOLERANCE
            or (scenario is None and head is None and verification["standard64_superposition_vs_bank_relative_frobenius"] > 1e-8)):
        raise SystemExit(f"Table verification failed: {verification}; staging kept at {staging}")
    del rows
    for path in staging.glob("shard-*"):
        path.unlink()
    if snt.expected_identity(root, scenario, head) != identity:
        raise SystemExit("Frozen bank/head/admission identity changed during the build")
    if head is None and any(s["head_hashes"] != frozen["head_hashes"] for s in shards):
        raise SystemExit("Worker head hashes differ from the frozen head")
    first = shards[0]
    build_info = {"jobs": jobs, "block_size": block_size, "seconds": time.perf_counter() - started,
                  **({"method": method} if method != snt.METHOD_NODE_LOADS else {}),
                  "workers": [{k: s[k] for k in ("shard", "vertices", "sources", "seconds", "timings") if k in s} for s in shards],
                  "native_runtime_sha256": first["native_runtime_sha256"], "simnibs": first["simnibs"],
                  "numpy": first["numpy"], "python": first["python"], "thread_limit": 1,
                  "builder_code_sha256": code}
    manifest = snt.finalize(root, staging, vertices, qa, frozen, build_info, verification, scenario, head, method=method)
    table = snt.load(root, scenario, head)
    table.verify_rows()
    emit(stage="published", table_id=manifest["table_id"], rows=manifest["rows"]["path"],
         gib=round((root / manifest["rows"]["path"]).stat().st_size / 2**30, 3),
         node_qa=manifest["node_qa"], **{k: manifest[k] for k in ("method", "source_qa", "reciprocity_check") if k in manifest},
         verification=verification, seconds=round(build_info["seconds"], 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repository-root", default=str(SOURCE_ROOT))
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--block-size", type=int, default=None, help="right-hand sides per solve (default 16 for "
                        "source-reciprocity, 8 for node-loads)")
    parser.add_argument("--method", choices=METHODS, help="default: source-reciprocity with --head, otherwise node-loads")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--verify", action="store_true", help="rehash the current table and check its identity")
    parser.add_argument("--conductivity-scenario", help="named data-generating scenario (configs/conductivity_scenarios.json)")
    parser.add_argument("--head", help="head package ID (results/v2/heads/ID)")
    parser.add_argument("--shard", help=argparse.SUPPRESS)
    parser.add_argument("--staging", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = Path(args.repository_root).resolve()
    method = args.method or default_method(args.head)
    block_size = args.block_size if args.block_size is not None else (16 if method == snt.METHOD_RECIPROCITY else 8)
    if args.shard:
        index, count = (int(v) for v in args.shard.split("/"))
        run_shard(root, Path(args.staging).resolve(), index, count, block_size, args.conductivity_scenario, args.head, method)
        return 0
    if args.verify:
        table = snt.load(root, args.conductivity_scenario, args.head)
        table.verify_rows()
        emit(stage="verified", **table.provenance())
        return 0
    if not 1 <= args.jobs <= 16 or not 1 <= block_size <= 16:
        parser.error("--jobs and --block-size must be between 1 and 16")
    _data, vertices = plan(root, args.head)
    gib = len(vertices) * snt.SOURCE_COUNT * 8 / 2**30
    if method == snt.METHOD_RECIPROCITY:
        hours = [(setup + snt.SOURCE_COUNT * s / args.jobs) / 3600 for setup, s in zip(SETUP_SECONDS, SECONDS_PER_SOURCE)]
    else:
        hours = [len(vertices) * s / args.jobs / 3600 for s in SECONDS_PER_NODE]
    emit(stage="plan", repository_root=str(root), vertices=int(len(vertices)), table_gib=round(gib, 2),
         jobs=args.jobs, method=method, block_size=block_size, worker_ram_gib_each=10,
         estimated_hours=[round(h, 2) for h in hours],
         output=str(root / snt.table_root(args.conductivity_scenario, args.head)),
         pointer=str(root / snt.pointer_relative(args.conductivity_scenario, args.head)), head=args.head,
         conductivity_scenario=snt.scenario_identity(root, args.conductivity_scenario), execute=args.execute)
    if args.execute:
        build(root, args.jobs, block_size, args.conductivity_scenario, args.head, method)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
