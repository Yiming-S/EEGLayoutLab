"""The code a worker ran, for a result's provenance and for the keys of the workers' own caches.

A worker's code is its import closure within this project: the modules its entry reaches through import statements.
``eeglayoutlab.workers.closure`` reads it from the sources at build time and records it for every worker in the
manifest ``src/eeglayoutlab/workers/closures.json`` of the scientific root. This module only reads that manifest and
hashes the files it lists, under the root the worker computes on; the service does the same for the key
(``eeglayoutlab.jobs.identity.code_digests``), so the two agree file for file. No list of code files is kept here.
"""
from __future__ import annotations

import json
from pathlib import Path

from .artifacts import sha256_file

MANIFEST = "src/eeglayoutlab/workers/closures.json"
SCHEMA = "eeglayoutlab-worker-closures/1"


def modules(root, worker: str) -> tuple[str, ...]:
    """The module names of ``worker``'s closure, as the manifest under ``root`` records them (sorted)."""
    path = Path(root) / MANIFEST
    manifest = json.loads(path.read_text(encoding="utf-8"))
    workers = manifest.get("workers") if isinstance(manifest, dict) and manifest.get("schema") == SCHEMA else None
    listed = workers.get(worker) if isinstance(workers, dict) else None
    if not isinstance(listed, list) or not listed or not all(isinstance(name, str) for name in listed):
        raise ValueError(f"{path} does not record the code of the worker {worker}")
    return tuple(listed)


def files(root, worker: str) -> dict[str, Path]:
    """``{module name: file}`` of ``worker``'s closure under ``root/src``: a package's ``__init__.py``, else the
    module's own file."""
    source = Path(root) / "src"
    out = {}
    for module in modules(root, worker):
        package = source / module.replace(".", "/") / "__init__.py"
        out[module] = package if package.is_file() else source / (module.replace(".", "/") + ".py")
    return out


def digests(root, worker: str) -> dict[str, str]:
    """``{module name: sha256}`` over ``worker``'s closure under ``root``, in the manifest's order."""
    return {module: sha256_file(path) for module, path in files(root, worker).items()}
