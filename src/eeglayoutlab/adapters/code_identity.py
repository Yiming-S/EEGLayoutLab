"""The code a worker ran, for a result's provenance and for the keys of the workers' own caches.

A worker's code is its import closure within this project: the modules its entry reaches through import statements.
``eeglayoutlab.workers.closure`` reads it from the sources at build time and records it for every worker in the
manifest ``eeglayoutlab/workers/closures.json`` of the code tree C (``adapters.resources.code_tree``: the root's
``src`` when the root holds the package, else the directory of the package imported, which the service named;
phase 4 plan, slice 13). This module only reads that manifest and hashes the files it lists, in the C of the root the
worker computes on; the service does the same for the key (``eeglayoutlab.jobs.identity.code_digests``), so the two
agree file for file. No list of code files is kept here.

The resources the closure's modules declare (``RESOURCES``; slice 13, step 3) are part of it: the manifest records
them beside the modules, and they are named ``eeglayoutlab/resources/<name>`` after the modules.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import resources
from .artifacts import sha256_file

MANIFEST = "src/eeglayoutlab/workers/closures.json"
SCHEMA = "eeglayoutlab-worker-closures/2"


def _recorded(root, worker: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The module names of ``worker``'s closure and the resources they declare, as the manifest under ``root``
    records them (each sorted)."""
    path = Path(resources.code_tree(root)) / MANIFEST[len("src/"):]
    manifest = json.loads(path.read_text(encoding="utf-8"))
    valid = isinstance(manifest, dict) and manifest.get("schema") == SCHEMA
    workers, declared = (manifest.get("workers"), manifest.get("resources")) if valid else (None, None)
    listed = workers.get(worker) if isinstance(workers, dict) else None
    named = declared.get(worker) if isinstance(declared, dict) else None
    if (not isinstance(listed, list) or not listed or not all(isinstance(name, str) for name in listed)
            or not isinstance(named, list) or not all(isinstance(name, str) for name in named)):
        raise ValueError(f"{path} does not record the code of the worker {worker}")
    return tuple(listed), tuple(named)


def modules(root, worker: str) -> tuple[str, ...]:
    """The module names of ``worker``'s closure, as the manifest under ``root`` records them (sorted)."""
    return _recorded(root, worker)[0]


def files(root, worker: str) -> dict[str, Path]:
    """``{name: file}`` of ``worker``'s closure in the code tree of ``root``: for a module a package's
    ``__init__.py``, else the module's own file; then each declared resource, ``eeglayoutlab/resources/<name>``."""
    source = Path(resources.code_tree(root))
    listed, named = _recorded(root, worker)
    out = {}
    for module in listed:
        package = source / module.replace(".", "/") / "__init__.py"
        out[module] = package if package.is_file() else source / (module.replace(".", "/") + ".py")
    for name in named:
        out[f"{resources.DIRECTORY}/{name}"] = source / resources.DIRECTORY / name
    return out


def digests(root, worker: str) -> dict[str, str]:
    """``{name: sha256}`` over ``worker``'s closure under ``root`` (``files``), in its order."""
    return {module: sha256_file(path) for module, path in files(root, worker).items()}
