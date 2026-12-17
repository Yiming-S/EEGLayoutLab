"""``GET /api/data-status``: local model-data readiness for browser onboarding notices.

Reports whether ``base`` and ``scalp-node-table`` are composed under the scientific root, whether the native
compute interpreter has ``simnibs`` installed on disk (without importing ``simnibs`` or starting MPI), and which
optional head or conductivity-scenario tables are present. The package index identifies downloads with URLs
for all their required packages. ``damaged_packages``, present only when one is, names the installed packages whose
files differ from their manifests in presence, kind or size (``jobs.missing_data.damaged_packages``): the web app
shows them as installed but damaged, with the command that removes and installs each again, rather than as missing.

Excluded from OpenAPI (``include_in_schema=False``) so ``contracts/generated/openapi.json`` and existing
``/api/<kind>/health`` and ``/api/community/status`` responses stay byte-for-byte unchanged.
No stdlib ``json`` import (``test_guards.py``).
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
from typing import TYPE_CHECKING, Any, Optional

from fastapi import FastAPI, Response

from ...adapters import resources
from ...cli.quickstart import inspect_data_readiness
from ...data.index import load_index
from ...jobs import nodepath
from ...jobs.runtime import installed_form, native_python_path, runtime_config
from ..app import json_response

if TYPE_CHECKING:
    from ..app import ServiceConfig
    from .compute import ComputeHost


def _prefix_has_simnibs(prefix: Path) -> bool:
    candidates = [
        *prefix.glob('lib/python*/site-packages/simnibs/__init__.py'),
        prefix / 'Lib' / 'site-packages' / 'simnibs' / '__init__.py',
    ]
    return any(item.is_file() for item in candidates)


def has_direct_fem(root: str, native_python: Optional[str] = None) -> bool:
    """Fast filesystem check for ``simnibs`` in the native worker environment (zero subprocess or MPI init)."""
    if native_python is None:
        managed_native = Path(native_python_path(root))
        if managed_native.exists() and (_prefix_has_simnibs(managed_native.parent)
                                        or _prefix_has_simnibs(managed_native.parent.parent)):
            return True

    target = native_python or runtime_config(root).native_python
    resolved = target if os.path.isabs(target) else (shutil.which(target) or '')
    if not resolved or not os.path.exists(resolved):
        return False

    exe_dir = Path(resolved).parent
    prefix = exe_dir.parent
    if _prefix_has_simnibs(exe_dir) or _prefix_has_simnibs(prefix):
        return True

    # Handle virtual environments created from a SimNIBS runtime with include-system-site-packages = true.
    pyvenv = prefix / 'pyvenv.cfg'
    if pyvenv.is_file():
        try:
            lines = pyvenv.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            return False
        values: dict[str, str] = {}
        for line in lines:
            key, sep, val = line.partition('=')
            if sep:
                values[key.strip().lower()] = val.strip()
        if values.get('include-system-site-packages', '').lower() == 'true' and values.get('home'):
            home_prefix = Path(values['home']).parent
            if _prefix_has_simnibs(home_prefix):
                return True
    return False


def _downloadable_packages(root: str) -> list[str]:
    """Names installable without a mirror on a cold store, based on the index alone (a resource of the package for
    ``root``: phase 4, slice 13, step 4)."""
    try:
        index = load_index(Path(resources.path('data/packages.json', root)))
        return sorted(
            entry.name
            for entry in index.entries
            if all(dependency.urls for dependency in index.resolve([entry.name]))
        )
    except ValueError:
        # A missing or invalid index must not hide the status of model data already in place.
        return []


def build_data_status(config: 'ServiceConfig', compute: Optional['ComputeHost'] = None) -> dict[str, Any]:
    readiness = inspect_data_readiness(config.root)
    from ...jobs import data_packages
    bank_exists = os.path.exists(data_packages.path(config.root, 'results/v2/current_multiregion_bank.json'))
    base_ready = bool(readiness.base_ready and bank_exists)
    rt = config.runtime
    if rt is None and compute is not None and callable(getattr(compute, 'runtime', None)):
        rt = compute.runtime()
    if rt is None:
        rt = runtime_config(config.root)
    direct_fem = has_direct_fem(config.root, rt.native_python)
    from ...jobs.missing_data import damaged_packages
    damaged = sorted(damaged_packages(config.root))
    status = {
        'schema': 'eeglayoutlab-data-status/1',
        'installed_form': installed_form(config.root),
        'cache_only': bool(config.cache_only),
        'base_ready': base_ready,
        'base_present': readiness.base_present,
        'base_total': readiness.base_total,
        'scalp_node_table_ready': readiness.table_ready,
        'direct_fem_available': direct_fem,
        'coordinate_evaluation_ready': bool(base_ready and (readiness.table_ready or direct_fem)),
        'heads': list(readiness.heads),
        'scenarios': list(readiness.scenarios),
        'downloadable_packages': _downloadable_packages(config.root),
    }
    if damaged:
        status['damaged_packages'] = damaged
    return status


def add_routes(app: FastAPI, config: 'ServiceConfig', compute: Optional['ComputeHost'] = None) -> None:
    async def endpoint() -> Response:
        return json_response(200, build_data_status(config, compute))

    app.add_api_route('/api/data-status', endpoint, methods=['GET'], include_in_schema=False, name='data_status')
