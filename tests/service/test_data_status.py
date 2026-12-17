"""Tests for ``GET /api/data-status`` local model-data readiness inspection."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from eeglayoutlab.data import cli as data_cli
from eeglayoutlab.data.index import DataIndex, IndexEntry
from eeglayoutlab.data.store import Store, read_source
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.app import create_app
from worker_files import resources_link

from .service_support import loopback_client, service_config


def _write_manifest_root(root: Path, *, with_base: bool, with_table: bool, with_simnibs: bool) -> None:
    # The bundle list and the package index are resources of the package (phase 4, slice 13, step 4): those planted
    # at the checkout's paths are the root's.
    resources_link(root)
    (root / 'data').mkdir(parents=True, exist_ok=True)
    (root / 'results' / 'v2').mkdir(parents=True, exist_ok=True)
    bank_rel = 'results/v2/current_multiregion_bank.json'
    bank_bytes = b'{"ok":true}\n'
    manifest = {
        'schema': 'eeglayoutlab-data-manifest/1',
        'files': [
            {
                'path': bank_rel,
                'size_bytes': len(bank_bytes),
            },
        ],
    }
    (root / 'data' / 'manifest.json').write_text(jsjson.stringify(manifest), encoding='utf-8')
    if with_base:
        (root / bank_rel).write_bytes(bank_bytes)
    if with_table:
        (root / 'results' / 'v2' / 'current_scalp_node_table.json').write_text('{"ok":true}\n', encoding='utf-8')
    if with_simnibs:
        py = root / '.runtime' / 'simnibs-4.6.0' / 'bin' / 'python'
        simnibs_init = (
            root / '.runtime' / 'simnibs-4.6.0' / 'lib' / 'python3.11' / 'site-packages' / 'simnibs' / '__init__.py'
        )
        py.parent.mkdir(parents=True, exist_ok=True)
        simnibs_init.parent.mkdir(parents=True, exist_ok=True)
        py.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
        py.chmod(0o755)
        simnibs_init.write_text('# stub\n', encoding='utf-8')
    else:
        py = root / '.runtime' / 'compute-linux-64' / 'bin' / 'python'
        py.parent.mkdir(parents=True, exist_ok=True)
        py.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
        py.chmod(0o755)


def _get_status(root: Path, *, authenticated: bool = True, cache_only: bool = False) -> tuple[int, Any]:
    app = create_app(replace(service_config(root), cache_only=cache_only))
    with loopback_client(app, authenticate=authenticated) as client:
        res = client.get('/api/data-status')
        return res.status_code, jsjson.parse(res.text)


def test_data_status_requires_session_cookie(tmp_path: Path) -> None:
    _write_manifest_root(tmp_path, with_base=False, with_table=False, with_simnibs=False)
    code, body = _get_status(tmp_path, authenticated=False)
    assert code == 401
    assert body['code'] == 'authentication_required'


def test_data_status_reports_missing_base_and_table_and_simnibs_states(tmp_path: Path) -> None:
    # 1. Empty installation: neither base nor scalp-node-table installed, no SimNIBS.
    r1 = tmp_path / 'empty'
    _write_manifest_root(r1, with_base=False, with_table=False, with_simnibs=False)
    code, body = _get_status(r1)
    assert code == 200
    assert body == {
        'schema': 'eeglayoutlab-data-status/1',
        'installed_form': False,
        'cache_only': False,
        'base_ready': False,
        'base_present': 0,
        'base_total': 1,
        'scalp_node_table_ready': False,
        'direct_fem_available': False,
        'coordinate_evaluation_ready': False,
        'heads': [],
        'scenarios': [],
        'downloadable_packages': [],
    }

    # 2. Base installed on Linux/Conda without SimNIBS and without scalp-node-table.
    r2 = tmp_path / 'base_only_no_fem'
    _write_manifest_root(r2, with_base=True, with_table=False, with_simnibs=False)
    code, body = _get_status(r2)
    assert code == 200
    assert body['base_ready'] is True
    assert body['scalp_node_table_ready'] is False
    assert body['direct_fem_available'] is False
    assert body['coordinate_evaluation_ready'] is False

    # 3. Base + scalp-node-table installed without SimNIBS -> coordinate evaluation ready.
    r3 = tmp_path / 'base_and_table'
    _write_manifest_root(r3, with_base=True, with_table=True, with_simnibs=False)
    (r3 / 'results' / 'v2' / 'heads' / 'ixi002').mkdir(parents=True)
    (r3 / 'results' / 'v2' / 'heads' / 'ixi002' / 'table.json').write_text('{}\n', encoding='utf-8')
    (r3 / 'results' / 'v2' / 'scalp_node_table_scenarios' / 'skull_x2').mkdir(parents=True)
    # A scenario is there by its package's marker, the pointer an evaluation reads (plan 0007, slice 7, D6).
    (r3 / 'results' / 'v2' / 'scalp_node_table_scenarios' / 'skull_x2' / 'current.json').write_text('{}\n',
                                                                                                 encoding='utf-8')
    code, body = _get_status(r3)
    assert code == 200
    assert body['base_ready'] is True
    assert body['scalp_node_table_ready'] is True
    assert body['direct_fem_available'] is False
    assert body['coordinate_evaluation_ready'] is True
    assert body['heads'] == ['ixi002']
    assert body['scenarios'] == ['skull_x2']

    # 4. Base + SimNIBS managed runtime without scalp-node-table -> direct FEM available, coordinate evaluation ready.
    r4 = tmp_path / 'base_with_simnibs'
    _write_manifest_root(r4, with_base=True, with_table=False, with_simnibs=True)
    code, body = _get_status(r4, cache_only=True)
    assert code == 200
    assert body['cache_only'] is True
    assert body['base_ready'] is True
    assert body['scalp_node_table_ready'] is False
    assert body['direct_fem_available'] is True
    assert body['coordinate_evaluation_ready'] is True


def test_downloadable_packages_require_urls_for_the_entire_dependency_chain(tmp_path: Path) -> None:
    _write_manifest_root(tmp_path, with_base=False, with_table=False, with_simnibs=False)
    base = IndexEntry('base', '1.0.0', 'base', '>=0.3.0', (), 0, 0, 'a' * 64, 'b' * 64)
    table = replace(base, name='scalp-node-table', kind='scalp-node-table', requires=('base',),
                    urls=('https://example.test/table.json',))
    head = replace(base, name='head-ernie_xh', kind='head', requires=('scalp-node-table',),
                   urls=('https://example.test/head.json',))
    missing_url = replace(head, name='head-ixi002', urls=())
    index_path = tmp_path / 'data/packages.json'
    index_path.write_text(DataIndex('0.3.0', (base, table, head, missing_url)).dumps(), encoding='utf-8')
    code, body = _get_status(tmp_path)
    assert code == 200
    assert body['downloadable_packages'] == []

    base = replace(base, urls=('https://example.test/base.json',))
    index_path.write_text(DataIndex('0.3.0', (base, table, head, missing_url)).dumps(), encoding='utf-8')
    code, body = _get_status(tmp_path)
    assert code == 200
    assert body['downloadable_packages'] == ['base', 'head-ernie_xh', 'scalp-node-table']


def test_invalid_package_index_does_not_hide_installed_data(tmp_path: Path) -> None:
    _write_manifest_root(tmp_path, with_base=True, with_table=False, with_simnibs=False)
    (tmp_path / 'data/packages.json').write_text('{invalid index', encoding='utf-8')
    code, body = _get_status(tmp_path)
    assert code == 200
    assert body['base_ready'] is True
    assert body['downloadable_packages'] == []


def _install_base(source: Path, store: Path) -> Path:
    """Builds a small ``base`` package from ``source`` and installs it into the store ``store``; returns its path."""
    records = []
    for path, data in (('data/external/m2m_ernie/ernie.msh', b'mesh' * 100), ('data/SOURCES.md', b'# Sources\n'),
                       ('results/v2/current_multiregion_bank.json', b'{"bank": 1}')):
        (source / path).parent.mkdir(parents=True, exist_ok=True)
        (source / path).write_bytes(data)
        records.append({'path': path, 'size_bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    (source / 'data/manifest.json').write_text(json.dumps({
        'schema_version': 'eeglayoutlab-data-bundle/1', 'bundle_id': 'test-bundle', 'files': records}), 'utf-8')
    out = source.parent / 'out'
    assert data_cli.main(['data', 'build', '--root', str(source), '--out', str(out), '--only', 'base',
                          '--archive', 'base']) == 0
    installed, _ = Store(store).install(read_source(str(out / 'base-1.0.0.json')))
    return installed.path


def test_data_status_names_installed_packages_that_are_damaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix D (the 1.0.0 review of a clean installation): an installed package whose file is missing or of another
    size than its manifest says is listed in ``damaged_packages``, which the web app shows as installed but damaged
    with the command that repairs it; the member is absent while nothing is damaged."""
    store = tmp_path / 'store'
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(store))
    package = _install_base(tmp_path / 'source', store)
    root = tmp_path / 'root'
    _write_manifest_root(root, with_base=False, with_table=False, with_simnibs=False)
    code, body = _get_status(root)
    assert code == 200 and 'damaged_packages' not in body
    bank = package / 'results/v2/current_multiregion_bank.json'
    bank.chmod(0o644)
    bank.write_bytes(b'{}')
    code, body = _get_status(root)
    assert code == 200 and body['damaged_packages'] == ['base']
    bank.unlink()
    code, body = _get_status(root)
    assert code == 200 and body['damaged_packages'] == ['base']
