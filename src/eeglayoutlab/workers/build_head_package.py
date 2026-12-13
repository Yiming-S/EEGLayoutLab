#!/usr/bin/env python3
"""Build one additional head package for cross-head evaluation (native SimNIBS runtime).

Preview is the default; --execute runs the stages and writes
results/v2/heads/<head-id>/{scalp,admissibility,sources,mapping}.npz and package.json.
Stages are resumable: a finished stage is reused when its recorded inputs, including
the SHA256 of the code it runs, match. A charm m2m folder is reused only after a
recorded successful charm of the same scans and SimNIBS version; any other existing
folder is resumed only when this builder recorded the attempt, or with --charm-resume.
The package is refused when the mapped standard64 reference fails the layout screen.
package.json names the m2m folder, mesh and Ernie m2m folder by their paths under the
repository root, read without following links: a link under the root to a folder elsewhere
is recorded by its own path, so the package names no host directory. An input outside the
root is refused; link it under the root instead.

    # existing m2m folder (Ernie under the cross-head protocol)
    PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_head_package --head-id ernie_xh \\
        --m2m data/external/simnibs4_examples/m2m_ernie --dataset "SimNIBS example dataset v4.1" --subject ernie --execute
    # new subject: charm first (about 35 min, 33-39 measured; peak 34-38 GB RAM; run one at a time)
    PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_head_package --head-id ixi002 \\
        --t1 IXI002-Guys-0828-T1.nii.gz --t2 IXI002-Guys-0828-T2.nii.gz --dataset IXI --subject IXI002-Guys-0828 --execute
    # personal head (plan 0005 slice 14; the service runs this in the workspace's W/heads/<id> folder P)
    PYTHONPATH=R/src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_head_package \\
        --repository-root R --package-root P \\
        --head-id personal-0123456789ab --t1 P/inputs/t1.nii.gz --t2 P/inputs/t2.nii.gz \\
        --dataset "personal MRI" --subject personal-0123456789ab --execute

The scalp-node table is built afterwards with
``python -m eeglayoutlab.workers.build_scalp_node_table --head <head-id> --jobs 3 --execute`` (about 10 GiB per
worker, so about 30 GiB), for a personal head with ``--repository-root P``. A head's table is built by source reciprocity by
default (one solve per cortical source and ``--block-size 16``; ixi230 took 5 minutes with 1 worker); every head
table published before that method was built with node loads (``--method node-loads``), 3 workers and
``--block-size 8``.

With ``--package-root P`` (an existing directory) the package is written to ``P/results/v2/heads/<id>/``, charm
works in ``P/charm`` instead of ``R/data/external/heads/<id>``, and package.json names the m2m folder and mesh by
their paths under P; the Ernie m2m folder, the forward bank and the configuration stay in the repository root R.
A head id starting with ``personal-`` is refused without it, so nothing in R is ever named so. The preview of a
build from scans (``--t1`` without ``--execute``) also reports each scan's header as charm will judge it: its
qform and sform codes and whether the two matrices are ``np.allclose`` with charm's tolerances.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_key, "1")
# The scientific root, the tree that holds ``src/``: this file is ``src/eeglayoutlab/workers/build_head_package.py``
# there (``scripts/build_head_package.py`` until phase 4, slice 7). Started as a module the root's ``src`` is on the
# import path already; a start by the file's path needs the line below.
SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src"))

import numpy as np  # noqa: E402

# One thread and no bytecode from here on, whatever the environment gave above: the evaluation module set both
# when it was imported, a few imports further down, until phase 4 took every such setting out of the science code.
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_key] = "1"
sys.dont_write_bytecode = True

from eeglayoutlab.adapters import data_files  # noqa: E402
from eeglayoutlab.adapters.artifacts import sha256_file  # noqa: E402
from eeglayoutlab.forward.forward_pilot import deterministic_npz_bytes  # noqa: E402
from eeglayoutlab.forward import bank as forward_bank, layout_fields  # noqa: E402
from eeglayoutlab.forward import head_package as hp  # noqa: E402

ERNIE_M2M = Path("data/external/simnibs4_examples/m2m_ernie")
CODE = ("src/eeglayoutlab/workers/build_head_package.py", "src/eeglayoutlab/forward/head_package.py",
        "src/eeglayoutlab/forward/surface_admissibility.py", "src/eeglayoutlab/forward/cortical_fem.py",
        "src/eeglayoutlab/forward/scalp_node_table.py", "src/eeglayoutlab/forward/bank.py",
        "src/eeglayoutlab/forward/layout_fields.py")
# Source files each stage executes; a change re-runs the stage.
STAGE_CODE = {"scalp.npz": ("src/eeglayoutlab/forward/head_package.py",),
              "admissibility.npz": ("src/eeglayoutlab/forward/head_package.py", "src/eeglayoutlab/forward/surface_admissibility.py"),
              "sources.npz": ("src/eeglayoutlab/workers/build_head_package.py", "src/eeglayoutlab/forward/head_package.py"),
              "mapping.npz": ("src/eeglayoutlab/workers/build_head_package.py", "src/eeglayoutlab/forward/head_package.py",
                              "src/eeglayoutlab/forward/scalp_node_table.py")}
# Stage code files that moved (phase 4, slice 7): a stage finished before names the file by the path of its time.
# The builder is one of them: it was the script ``scripts/build_head_package.py`` until it became a worker.
MOVED_STAGE_CODE = {"src/compact_eeg/workflows/head_package.py": "src/eeglayoutlab/forward/head_package.py",
                    "src/compact_eeg/surface_admissibility.py": "src/eeglayoutlab/forward/surface_admissibility.py",
                    "src/compact_eeg/workflows/scalp_node_table.py": "src/eeglayoutlab/forward/scalp_node_table.py",
                    "scripts/build_head_package.py": "src/eeglayoutlab/workers/build_head_package.py"}
# Earlier versions of a stage code file whose stage code is the same as now: stages they finished are
# reused. Add the outgoing SHA256 when a change leaves every stage's computation alone; empty the
# entry when a change touches what a stage computes.
SAME_STAGE_CODE = {"src/eeglayoutlab/workers/build_head_package.py": frozenset({
    "f19914806fb2c40a5885838834ddd4e5b15afa5ccc26bbae16436a4a862e611e",  # 0.2.0: recorded input paths with links followed
    "959eb642cf62907ef9315dc6820917ace9656bde5d83de5bdb12234f40fcc01c",  # input aliases and preflight only; same stage arrays
    "4be1d2920c0c2e8ab4aa72921671e08dbb6b3e7a1b9960e957a337e7cd3a62d0",  # --package-root and the scans preview only; same stage arrays
    "0057abd5622e6bab911205fbc8dd7ae864b621f8d31222d4dba9c19aed7ef08d",  # batch 3: docstring (table method) and this list only
    "02f5afdafb541b01d455dc7ece986b0a990e53826492a6c046b1aaaacf0bf102",  # phase 4: one thread and no bytecode set here, not by an import
    "4e1aefaa8863f7683596344de1f1b189ebf8082436b4fa4985358dd873dd5b97",  # phase 4, slice 7: the modules' new places (imports, the lists above)
    "e71833623014ebfb6a56ba2f69f5ac3ad97bd0c6cba5b74289c48ab987d569e8",  # phase 4, slice 7: the last script; its own new place (the root, the lists above)
    "3a1c98be16a86176b2e1a700a9297b9e5aec2ecb9e366a9a6d46786a84cff1f5",  # phase 4, slice 7: the first worker; the bank and the source model are forward modules (an import, CODE)
    "592a9f3d2a04a1d8ffc58aa59c2e87a75b67c40cccadc50c4cec6421bc84fd83",  # phase 4, slice 9: this list only
    "797f66cd6e143341add5b4a47cd6d3e9477a32a9e91413cccc4a2b662acbb03a",  # phase 4, slice 9: the bank is read where the base package is; the same file for a root that holds it
}), "src/eeglayoutlab/forward/scalp_node_table.py": frozenset({
    # Batch 3: project() delegates to SurfaceProjector (the same bits), and the table builder gained source reciprocity;
    # the mapping stage's projection (head_package.map_points) is unchanged.
    "e6a44b44ab137ed1c35f95f8e451a8a5087974c1b2f6e08d914ebe1c8532da37",
    "fafb514e2f1df1de89b8d259e44ae2f6ede352602b25e3b3ce4db97911ad30b6",  # phase 4, slice 7: the file as it was in compact_eeg; imports only
    "2ca914e725847a4a88cdc90768b2023e752f4949eb115ca3b263ab92b9216c9a",  # phase 4, slice 7: one docstring (whose thresholds check_node_qa has)
    "c82d49f0fcd3e365be28779194b81064c078b11e9ca2eba8b7374ad3c07aae56",  # phase 4, slice 9: where a file is found (a root or a data package's directory); the same paths for a plain root
}), "src/eeglayoutlab/forward/head_package.py": frozenset({
    "168d4ea7ccface949042b24e6b75eec651f9224eba50fe9e5004099ca813c4c9",  # phase 4, slice 7: the file as it was in compact_eeg; imports only
    "d6c9d2eecadaf8c4aed4a60bf9b552665b687e36c8083480b0299645d64fa9bd",  # phase 4, slice 7: the docstring's name of the builder
}), "src/eeglayoutlab/forward/surface_admissibility.py": frozenset({
    "9cb70c883de3cf0ec380736e040246a35ea6c5ab63d882a15a93f0243d11c24d",  # phase 4, slice 7: the file as it was in compact_eeg; imports only
})}
CHARM_LABELS = Path("label_prep/tissue_labeling_upsampled.nii.gz")  # written after the MNI warps
PERSONAL_PREFIX = "personal-"
# The FEM configuration of the frozen Ernie head, which a personal head's mesh is checked against, read from the
# checkout this builder runs in; declared as every reader of a resource declares it (``adapters.resources``).
FEM_CONFIG = "configs/ernie_fem_point_pilot.json"
RESOURCES = (FEM_CONFIG,)
PERSONAL_WITHOUT_ROOT = "personal heads are built in their workspace folder; pass --package-root"
LICENSES = {"IXI": {"license": "CC BY-SA 3.0", "url": "https://brain-development.org/ixi-dataset/",
                    "attribution": "IXI dataset, https://brain-development.org/ixi-dataset/"}}


def emit(**values):
    print(json.dumps(values, ensure_ascii=False, default=str), flush=True)


def recorded_path(root, path):
    """An input's path under the repository root, as package.json records it.

    The path as given comes first, without following links, so a link under the root names a
    folder elsewhere by its own path; the path with links followed is the fallback. The table
    builder opens the mesh at the recorded path.
    """
    for candidate in (Path(os.path.abspath(path)), Path(path).resolve()):
        if candidate.is_relative_to(root):
            return candidate.relative_to(root).as_posix()
    raise SystemExit(f"{path} is outside the repository root {root}; link it under the root "
                     "(for example under data/external/) and pass that path")


def normalized(value):
    """JSON round trip: inputs compare the way stages.json stores them (tuples become lists)."""
    return json.loads(json.dumps(value))


def stage_code(name):
    return {path: sha256_file(SOURCE_ROOT / path) for path in STAGE_CODE[name]}


def write_stage(directory, name, arrays, inputs, stages):
    path = directory / name
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(deterministic_npz_bytes(arrays))
    os.replace(tmp, path)
    stages[name] = {"inputs": normalized(inputs), "sha256": sha256_file(path)}


def same_inputs(recorded, inputs):
    """Recorded stage inputs equal these, reading a code version in SAME_STAGE_CODE as the current file and a file
    that moved (MOVED_STAGE_CODE) under the path it has now."""
    code = recorded.get("code_sha256")
    if isinstance(code, dict):
        current = inputs.get("code_sha256") or {}
        code = {MOVED_STAGE_CODE.get(path, path): sha for path, sha in code.items()}
        recorded = {**recorded, "code_sha256": {
            path: current.get(path, sha) if sha in SAME_STAGE_CODE.get(path, ()) else sha for path, sha in code.items()}}
    return recorded == inputs


def reusable(directory, name, inputs, stages):
    entry = stages.get(name)
    return bool(entry and same_inputs(entry["inputs"], normalized(inputs)) and (directory / name).is_file()
                and sha256_file(directory / name) == entry["sha256"])


def charm_plan(stages, inputs, m2m_exists, mesh_sha256, labels_ready, registered, resume_requested):
    """How to obtain the m2m folder: ('reuse' | 'run' | 'adopt' | 'resume' | 'rerun', operator_asserted).

    A folder is reused only after a recorded successful charm with these inputs
    and mesh bytes, and refused when a record names other scans or another
    SimNIBS version. A record that differs only in --charm-forceqform is refused
    with that reason, except an unfinished attempt without the option retried
    with it: charm refused those headers, so charm reruns with --forceqform.
    A folder without a builder record needs --charm-resume,
    the operator's assertion that it came from these scans: a finished folder
    (mesh present) is adopted as is, otherwise charm continues it. --surfaces
    rewrites the label image after the spherical registration, so charm resumes
    at --surfaces only before that point and otherwise starts over.
    """
    inputs = normalized(inputs)
    done, attempt = stages.get("charm"), stages.get("charm_attempt")
    if m2m_exists and done and done["inputs"] == inputs and mesh_sha256 is not None and done["mesh_sha256"] == mesh_sha256:
        return "reuse", bool(done.get("operator_asserted"))
    if not m2m_exists:
        return "run", False
    def scans(entry):
        return {key: value for key, value in entry["inputs"].items() if key != "forceqform"}
    recorded = [entry for entry in (done, attempt) if entry]
    if any(scans(entry) != scans({"inputs": inputs}) for entry in recorded):
        raise SystemExit("The m2m folder was recorded for other scans or another SimNIBS version; "
                         "move it aside to rerun charm")
    wanted = bool(inputs.get("forceqform"))
    if any(bool(entry["inputs"].get("forceqform")) != wanted for entry in recorded):
        if wanted and done is None and mesh_sha256 is None and not labels_ready:
            # charm refused these headers before writing anything; --forcerun replaces the folder it left.
            return "rerun", bool(attempt.get("operator_asserted"))
        if wanted:
            raise SystemExit("The m2m folder was recorded without --charm-forceqform; drop the option to use it, "
                             "or move it aside to rerun charm")
        # Without the option charm would delete the folder (--forcerun) and then refuse the headers again.
        raise SystemExit("The m2m folder was recorded with --charm-forceqform; pass --charm-forceqform to use it, "
                         "or move it aside to rerun charm")
    if attempt is None and not resume_requested:
        raise SystemExit("The m2m folder exists without a recorded charm run of these scans and SimNIBS version; "
                         "move it aside to rerun charm, or pass --charm-resume if it came from these scans")
    if attempt is None and mesh_sha256 is not None:
        return "adopt", True
    asserted = bool(attempt.get("operator_asserted")) if attempt is not None else True
    return ("resume" if labels_ready and not registered else "rerun"), asserted


def scan_headers(t1, t2):
    """Each scan's header as charm judges it (charm_main._check_q_and_s_form): qform_code 0 is refused, and the qform
    and sform matrices must be np.allclose with rtol 1e-5 and atol 1e-6 unless --forceqform. A scan nibabel cannot
    read is reported with its error."""
    import math
    import nibabel as nib
    rows = []
    for role, path in (("t1", t1), ("t2", t2)):
        if not path:
            continue
        try:
            image = nib.load(str(path))
            header = image.header
            qform, sform = image.get_qform(), image.get_sform()
            difference = float(np.max(np.abs(np.asarray(qform, float) - np.asarray(sform, float))))
            rows.append({"role": role, "shape": [int(v) for v in image.shape],
                         "zooms_mm": [float(v) for v in header.get_zooms()[:3]],
                         "datatype": image.get_data_dtype().name,
                         "qform_code": int(header["qform_code"]), "sform_code": int(header["sform_code"]),
                         "qform_sform_max_abs_difference": difference if math.isfinite(difference) else None,
                         "allclose": bool(np.allclose(qform, sform, rtol=1e-5, atol=1e-6))})
        except Exception as error:  # noqa: BLE001 - reported per scan; the service refuses the build
            rows.append({"role": role, "error": str(error)})
    return rows


def charm_manifest_inputs(charm):
    """package.json fields describing how the charm folder was obtained."""
    return {"charm_resumed": bool(charm["operator_asserted"]), "charm_action": charm["action"],
            **({"charm_forceqform": True} if charm["inputs"].get("forceqform") else {})}


def reference_screen(head_id, eligible, rows, xyz, projection):
    """Refuse to publish a package whose mapped standard64 reference fails the layout screen."""
    screened, spacing, distance, passes = hp.layout_screen(eligible, rows, xyz, projection)
    if not passes:
        # The mapped reference normalizes every score on this head, so it must pass the layout screen.
        raise SystemExit(f"Not published: the mapped standard64 reference fails the layout screen on {head_id} "
                         f"(triangles screened: {screened}, minimum spacing {spacing:.2f} mm, "
                         f"maximum projection {distance:.2f} mm)")
    return screened, spacing, distance


def tool_environment(environment=None):
    """The environment of an external tool this builder starts (charm): this process's own without what a module
    start added to it (``eeglayoutlab.jobs.launch``: the code tree on ``PYTHONPATH``, ``PYTHONSAFEPATH``, and the code
    tree and the root it names), so that the tool runs as it did when the builder was a script. charm is a Python
    program of the native runtime with subprocesses of its own; none of them is this project's."""
    env = dict(os.environ if environment is None else environment)
    env.pop("PYTHONSAFEPATH", None)
    env.pop("EEGLAYOUTLAB_ROOT", None)
    source = Path(env.pop("EEGLAYOUTLAB_CODE_TREE", None) or SOURCE_ROOT / "src").resolve()
    kept = [entry for entry in env.get("PYTHONPATH", "").split(os.pathsep) if entry and Path(entry).resolve() != source]
    if kept:
        env["PYTHONPATH"] = os.pathsep.join(kept)
    else:
        env.pop("PYTHONPATH", None)
    return env


def charm_command(charm, head_id, action, t1, t2, force_qform=False):
    """charm reads the scan headers only when it starts from the scans, so a resume never takes --forceqform."""
    scans = [str(Path(t1).resolve()), *([str(Path(t2).resolve())] if t2 else []), *(["--forceqform"] if force_qform else [])]
    return [str(charm), head_id, *{"run": scans, "rerun": [*scans, "--forcerun"], "resume": ["--surfaces", "--mesh"]}[action]]


def check_x86_runtime():
    """charm runs SimNIBS's bundled x86_64 tools (meshfix, CAT); Apple silicon needs Rosetta 2 for them."""
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return
    import simnibs
    probe = Path(simnibs.__file__).parent / "external/bin/osx/meshfix"
    try:
        subprocess.run([str(probe)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except OSError as error:
        if error.errno == 86:  # EBADARCH: no x86_64 translation installed
            raise SystemExit("charm needs Rosetta 2 to run SimNIBS's bundled x86_64 tools on Apple silicon; install it with "
                             "'softwareupdate --install-rosetta --agree-to-license' and run this build again") from error
        raise


def run_charm(head_id, t1, t2, work, stages, save_stages, resume_requested, force_qform=False):
    """m2m folder for these scans and the charm stage entry; charm's output goes to work/charm.log."""
    import simnibs
    work.mkdir(parents=True, exist_ok=True)
    m2m = work / f"m2m_{head_id}"
    mesh = m2m / f"{head_id}.msh"
    inputs = normalized({"t1_sha256": sha256_file(t1), "t2_sha256": sha256_file(t2) if t2 else None,
                         "simnibs": simnibs.__version__, **({"forceqform": True} if force_qform else {})})
    registered = any((m2m / "surfaces" / f"{side}.sphere.reg.gii").is_file() for side in ("lh", "rh"))
    action, asserted = charm_plan(stages, inputs, m2m.exists(), sha256_file(mesh) if mesh.is_file() else None,
                                  (m2m / CHARM_LABELS).is_file(), registered, resume_requested)
    if action == "reuse":
        return m2m
    if action == "adopt":
        stages["charm"] = {"inputs": inputs, "action": action, "exit_code": None, "operator_asserted": asserted,
                           "mesh_sha256": sha256_file(mesh)}
        save_stages()
        emit(stage="charm_adopted", m2m=str(m2m))
        return m2m
    check_x86_runtime()
    command = charm_command(Path(sys.executable).parent / "charm", head_id, action, t1, t2, force_qform)
    stages.pop("charm", None)  # a recorded success describes the folder charm is about to change
    stages["charm_attempt"] = {"inputs": inputs, "operator_asserted": asserted}
    save_stages()
    emit(stage="charm_start", action=action, command=command, cwd=str(work))
    with open(work / "charm.log", "w" if action == "run" else "a") as log:
        code = subprocess.call(command, cwd=work, stdout=log, stderr=subprocess.STDOUT, env=tool_environment())
    if code != 0 or not mesh.is_file():
        raise SystemExit(f"charm failed with exit code {code}; see {work / 'charm.log'}")
    stages["charm"] = {"inputs": inputs, "action": action, "exit_code": code, "operator_asserted": asserted,
                       "mesh_sha256": sha256_file(mesh)}
    save_stages()
    return m2m


def build(args, root):
    started = time.perf_counter()
    head_id = hp.check_head_id(args.head_id)
    # A personal head's package, charm folder and recorded paths live under its own root P (plan 0005 slice 14).
    package_root = Path(args.package_root).resolve() if getattr(args, "package_root", None) else None
    if head_id.startswith(PERSONAL_PREFIX) and package_root is None:
        raise SystemExit(PERSONAL_WITHOUT_ROOT)
    out_root = package_root or root
    ernie_m2m = Path(os.path.abspath(root / args.ernie_m2m))
    recorded_ernie = recorded_path(root, ernie_m2m)
    if not args.t1:
        m2m = Path(os.path.abspath(args.m2m))
        recorded_path(out_root, m2m)
    # Refuse unusable reference inputs before creating output or starting a long charm run.
    if not ernie_m2m.is_dir() or not (ernie_m2m / "ernie.msh").is_file():
        raise SystemExit(f"--ernie-m2m must name an existing m2m folder containing ernie.msh: {ernie_m2m}")
    if sha256_file(ernie_m2m / "ernie.msh") != json.loads((root / FEM_CONFIG).read_text())["mesh_sha256"]:
        raise SystemExit("The Ernie m2m folder is not the frozen Ernie head")
    directory = out_root / hp.package_dir(head_id)
    directory.mkdir(parents=True, exist_ok=True)
    stage_path = directory / "stages.json"
    stages = json.loads(stage_path.read_text()) if stage_path.is_file() else {}
    def save_stages():
        stage_path.write_text(json.dumps(stages, indent=1))
    inputs = {}
    if args.t1:
        work = package_root / "charm" if package_root is not None else root / "data/external/heads" / head_id
        m2m = run_charm(head_id, args.t1, args.t2, work, stages, save_stages, args.charm_resume, args.charm_forceqform)
        inputs["t1_sha256"] = stages["charm"]["inputs"]["t1_sha256"]
        if args.t2:
            inputs["t2_sha256"] = stages["charm"]["inputs"]["t2_sha256"]
    # The subject name belongs to the target folder; the recorded path keeps the user's alias.
    mesh_path = m2m / f"{m2m.resolve().name.removeprefix('m2m_')}.msh"
    paths = {"m2m": recorded_path(out_root, m2m), "mesh": recorded_path(out_root, mesh_path), "ernie_m2m": recorded_ernie}
    central = [m2m / "surfaces" / f"{side}.central.gii" for side in ("lh", "rh")]
    spheres = [m2m / "surfaces" / f"{side}.sphere.reg.gii" for side in ("lh", "rh")]
    import simnibs
    templates = Path(simnibs.__file__).parent / "resources/templates"
    atlas = [(templates / f"fsaverage_surf/{side}.sphere.gii", templates / f"fsaverage_atlases/{side}.aparc_DK40.annot")
             for side in ("lh", "rh")]
    inputs.update(mesh_sha256=sha256_file(mesh_path), central_sha256=[sha256_file(p) for p in central],
                  sphere_reg_sha256=[sha256_file(p) for p in spheres],
                  atlas_sha256=[[sha256_file(p) for p in pair] for pair in atlas])
    emit(stage="inputs", m2m=str(m2m), **inputs)

    from simnibs.mesh_tools import mesh_io
    from simnibs.utils import mesh_element_properties
    mesh = mesh_io.read_msh(str(mesh_path))
    elm = (mesh.elm.elm_type, mesh.elm.tag1, mesh.elm.node_number_list)
    scalp_inputs = {"mesh_sha256": inputs["mesh_sha256"], "rule": "largest tag-1005 component", "code_sha256": stage_code("scalp.npz")}
    if not reusable(directory, "scalp.npz", scalp_inputs, stages):
        vertices, triangles, node_rows = hp.exterior_scalp(mesh.nodes.node_number, mesh.nodes.node_coord, *elm)
        write_stage(directory, "scalp.npz", {"vertices_mm": vertices, "triangles": triangles, "node_rows": node_rows}, scalp_inputs, stages)
        save_stages()
    with np.load(directory / "scalp.npz") as archive:
        scalp = {k: archive[k] for k in archive.files}
    emit(stage="scalp", vertices=len(scalp["vertices_mm"]), triangles=len(scalp["triangles"]))

    admission_inputs = {"scalp_sha256": stages["scalp.npz"]["sha256"], "directions": hp.ADMISSION_DIRECTION_COUNTS,
                        "rotation_rad": hp.ADMISSION_ROTATION_RAD, "code_sha256": stage_code("admissibility.npz")}
    if not reusable(directory, "admissibility.npz", admission_inputs, stages):
        emit(stage="admissibility_start")
        write_stage(directory, "admissibility.npz", hp.admissibility(scalp["vertices_mm"], scalp["triangles"]), admission_inputs, stages)
        save_stages()
    with np.load(directory / "admissibility.npz") as archive:
        eligible = archive["eligible_vertex_mask"].astype(bool)
        unstable = int(archive["unstable_vertex_mask"].sum())
    emit(stage="admissibility", eligible=int(eligible.sum()), vertices=len(eligible), unstable=unstable)

    conductivity = {str(int(tag)): float(mesh_element_properties.tissue_conductivities[int(tag)])
                    for tag in np.unique(mesh.elm.tag1[mesh.elm.get_tetrahedra()])}
    cond = np.zeros(mesh.elm.nr)
    for tag, value in conductivity.items():
        cond[mesh.elm.get_tetrahedra(int(tag))] = value
    gauge = hp.deep_gauge(mesh.nodes.node_coord, *elm)
    source_inputs = {"central_sha256": inputs["central_sha256"], "sphere_reg_sha256": inputs["sphere_reg_sha256"],
                     "atlas_sha256": inputs["atlas_sha256"], "protocol": hp.SOURCE_PROTOCOL,
                     "code_sha256": stage_code("sources.npz")}
    if not reusable(directory, "sources.npz", source_inputs, stages):
        import nibabel as nib
        surfaces = [mesh_io.read_gifti_surface(str(p)) for p in central]
        vertices = np.vstack([s.nodes.node_coord for s in surfaces])
        offset = len(surfaces[0].nodes.node_coord)
        faces = np.vstack([surfaces[0].elm.node_number_list[:, :3] - 1, surfaces[1].elm.node_number_list[:, :3] - 1 + offset])
        cortex = []
        for sphere, (template, annot) in zip(spheres, atlas):
            labels, _colors, names = nib.freesurfer.io.read_annot(str(annot))
            cortex.append(hp.cortex_mask(mesh_io.read_gifti_surface(str(sphere)).nodes.node_coord,
                                         mesh_io.read_gifti_surface(str(template)).nodes.node_coord,
                                         labels, [name.decode() for name in names]))
        cortex = np.concatenate(cortex)
        if len(cortex) != len(vertices):
            raise SystemExit("sphere.reg and central surfaces differ in vertex count")
        emit(stage="sources_start", cortical_vertices=len(vertices), medial_wall_vertices=int((~cortex).sum()))
        write_stage(directory, "sources.npz", hp.sample_sources(vertices, faces, cortex), source_inputs, stages)
        save_stages()
    with np.load(directory / "sources.npz") as archive:
        sources = {k: archive[k] for k in archive.files}
    emit(stage="source_qa_start")
    model, source_qa = layout_fields.checked_native_model(
        mesh, cond, scalp["vertices_mm"], scalp["triangles"], scalp["node_rows"],
        np.vstack([sources["source_xyz_mm"], sources["generation_xyz_mm"]]),
        np.vstack([sources["source_normals"], sources["generation_normals"]]),
        lambda stage, **values: None, gauge_node=gauge, exceptions=None)
    exceptions = layout_fields.source_exceptions(model)
    del model
    emit(stage="source_qa", fallback_max_mm=source_qa["fallback_distance_mm"]["maximum"], exceptions=len(exceptions))

    # The bank is a file of the base package: under the root, or where the service says the package is.
    data, pointer, report = forward_bank.load_bank(data_files.from_environment(root))
    if sha256_file(ernie_m2m / "ernie.msh") != json.loads((root / FEM_CONFIG).read_text())["mesh_sha256"]:
        raise SystemExit("The Ernie m2m folder is not the frozen Ernie head")
    same_subject = inputs["mesh_sha256"] == sha256_file(ernie_m2m / "ernie.msh")
    transforms = [ernie_m2m / "toMNI" / "Conform2MNI_nonl.nii.gz", m2m / "toMNI" / "MNI2Conform_nonl.nii.gz"]
    mapping_inputs = {"scalp_sha256": stages["scalp.npz"]["sha256"], "ernie_candidates_sha256": report["candidate_sha256"],
                      "bank_sha256": pointer["sha256"], "same_subject": same_subject,
                      "transforms_sha256": None if same_subject else [sha256_file(p) for p in transforms],
                      "code_sha256": stage_code("mapping.npz")}
    if not reusable(directory, "mapping.npz", mapping_inputs, stages):
        ernie_vertices = data["_surface_vertices_mm"]
        if same_subject:
            mapped = ernie_vertices.copy()  # identity: the package is the frozen Ernie head itself
        else:
            from simnibs import mni2subject_coords, subject2mni_coords
            emit(stage="mapping_start", vertices=len(ernie_vertices))
            mapped = mni2subject_coords(subject2mni_coords(ernie_vertices, str(ernie_m2m)), str(m2m))
        reference = hp.map_points(data["reference_xyz_mm"], ernie_vertices, data["_surface_faces"], mapped,
                                  scalp["vertices_mm"], scalp["triangles"])
        write_stage(directory, "mapping.npz", {
            "ernie_scalp_to_head_mm": np.asarray(mapped, float), "reference_xyz_mm": reference["projected_mm"],
            "reference_vertex_rows": reference["vertex_rows"], "reference_weights": reference["barycentric_weights"],
            "reference_triangle_ids": reference["triangle_ids"], "reference_projection_mm": reference["mapping_projection_mm"]},
            mapping_inputs, stages)
        save_stages()
    with np.load(directory / "mapping.npz") as archive:
        reference_xyz = archive["reference_xyz_mm"]
        reference_projection = archive["reference_projection_mm"]
        reference_rows = archive["reference_vertex_rows"]
    reference_screened, reference_spacing, _distance = reference_screen(head_id, eligible, reference_rows, reference_xyz,
                                                                        reference_projection)

    dataset = {"name": args.dataset, "subject": args.subject, **LICENSES.get(args.dataset, {})}
    manifest = {
        "schema": hp.SCHEMA, "head_id": head_id, "dataset": dataset,
        "inputs": {**inputs, **paths, "charm": bool(args.t1),
                   **(charm_manifest_inputs(stages["charm"]) if args.t1 else {})},
        "conductivity_by_tetrahedron_tag": conductivity, "conductivity_source": "simnibs.utils.mesh_element_properties defaults",
        "gauge_node_one_based": gauge, "gauge_rule": "white-matter node nearest the white-matter node centroid",
        "source_protocol": hp.SOURCE_PROTOCOL,
        "source_qa": {"fallback_distance_mm": source_qa["fallback_distance_mm"], "exceptions": exceptions,
                      "interpolation_row_sum_max_error": source_qa["interpolation_row_sum_max_error"]},
        "admission": {"rule": "external exposure screen, Ernie direction sets and acceptance", "eligible_vertices": int(eligible.sum()),
                      "vertices": int(len(eligible)), "unstable_vertices": unstable},
        "mapping": {"method": "identity (same subject)" if same_subject else "SimNIBS nonlinear Ernie->MNI->subject at Ernie scalp vertices; barycentric interpolation; projection",
                    "same_subject_as_ernie": same_subject,
                    "reference_projection_mm": {"maximum": float(reference_projection.max()), "median": float(np.median(reference_projection))},
                    "reference_minimum_spacing_mm": reference_spacing,
                    "reference_triangles_screened": reference_screened},
        "ernie": {"bank_candidate_sha256": report["candidate_sha256"]},
        "files": {name: stages[name]["sha256"] for name in hp.FILES},
        "code_sha256": {name: sha256_file(SOURCE_ROOT / name) for name in CODE},
        "simnibs": __import__("simnibs").__version__, "numpy": np.__version__,
    }
    tmp = directory / "package.json.tmp"
    tmp.write_bytes(hp.json_bytes(manifest))
    os.replace(tmp, directory / "package.json")
    package = hp.load(out_root, head_id)
    emit(stage="published", head_id=head_id, package_sha256=package.manifest_sha256, gauge=gauge,
         table_vertices=int(len(hp.table_vertices(package))), seconds=round(time.perf_counter() - started, 1),
         mapping=manifest["mapping"], source_qa=manifest["source_qa"]["fallback_distance_mm"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repository-root", default=str(SOURCE_ROOT))
    parser.add_argument("--package-root", help="an existing folder that receives results/v2/heads/<id>/ and the charm "
                                               "folder (a personal head's folder in the workspace); the Ernie inputs "
                                               "stay in the repository root")
    parser.add_argument("--head-id", required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--m2m", help="existing SimNIBS m2m folder under the repository root (a link there is fine)")
    source.add_argument("--t1", help="T1-weighted image; runs charm")
    parser.add_argument("--t2", help="T2-weighted image for charm")
    parser.add_argument("--charm-resume", action="store_true",
                        help="use an existing m2m folder with no recorded charm attempt, asserting it came from these "
                             "scans: a finished folder is adopted, otherwise charm continues it (recorded as "
                             "charm_resumed and charm_action in package.json)")
    parser.add_argument("--charm-forceqform", action="store_true",
                        help="pass --forceqform to charm, for scans whose qform and sform differ (IXI headers differ by "
                             "rounding, up to 2e-5, which charm refuses); recorded in the charm inputs and package.json")
    parser.add_argument("--ernie-m2m", default=str(ERNIE_M2M), help="full Ernie m2m with toMNI transforms, relative to the root")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if (args.charm_resume or args.charm_forceqform) and not args.t1:
        parser.error("--charm-resume and --charm-forceqform apply to charm builds (--t1)")
    if args.head_id.startswith(PERSONAL_PREFIX) and not args.package_root:
        raise SystemExit(PERSONAL_WITHOUT_ROOT)
    root = Path(args.repository_root).resolve()
    if args.package_root and not Path(args.package_root).is_dir():
        parser.error("--package-root must name an existing folder")
    out_root = Path(args.package_root).resolve() if args.package_root else root
    hp.check_head_id(args.head_id)
    emit(stage="plan", head_id=args.head_id, output=str(out_root / hp.package_dir(args.head_id)),
         charm=bool(args.t1), execute=args.execute)
    if args.t1 and not args.execute:
        emit(stage="scans", scans=scan_headers(args.t1, args.t2))
    if args.execute:
        build(args, root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
