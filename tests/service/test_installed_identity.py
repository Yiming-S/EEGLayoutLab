"""Installed environment identity rows (design 0002, change 3; phase 3, slice 3).

Tests both in process (via ``prefix`` and ``package_file`` parameters, with ``installed_support.imported``) and in
subprocesses running the installed package from ``installed_support.fake_prefix``. Since phase 4, slice 13, step 4 the
installed form has no scientific root: its root is the package's resources, and its data is a store's
(``installed_support.fill_store``).

- checkout identities and keys remain byte-identical even while a fake prefix exists;
- ``InputIntegrity`` refuses ``environment:`` rows without an ``environment`` base, resolves only ``environment:``
  rows against the real path of P when given, and refuses links leaving P;
- ``_environment_rows`` emits ``environment:bin/python``, ``environment:conda-meta/<name>.json`` for the numerical
  closure only (U16, sorted with ``nodepath.js_sort``), and ``METADATA`` / ``llvmlite`` ``PKG-INFO`` under the
  running interpreter's ``lib/pythonX.Y/site-packages``;
- environment rows enter D only when in the installed form and ``python`` is ``<real P>/bin/python`` (not with
  ``EEG_COMPUTE_PYTHON``, an explicit interpreter, a managed runtime, or another R), beside the ``runtime``
  fingerprint, which since optimization batch 3 enters on darwin too;
- changing ``numpy`` ``METADATA`` or a closure ``conda-meta`` record changes D, E, V2 and St keys, while changing
  or adding records outside the closure (``eeglayoutlab``'s own record or service-only packages) leaves all four
  keys unchanged;
- the data composed in the folder 0.x left in P is never read: an identity names the store's packages, or none.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

import pytest

from eeglayoutlab.adapters import resources
from eeglayoutlab.jobs import nodefs, nodepath
from eeglayoutlab.jobs.fingerprint import runtime_identity
from eeglayoutlab.jobs.identity import IdentityError, _environment_rows, design_context
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.runtime import installed_environment, runtime_config
from eeglayoutlab.schemas import jsjson

from .installed_support import (
    CLOSURE_RECORDS, DIST_INFO, EGG_INFO, OTHER_RECORDS, PYTHON_VERSION, SITE, VERSION,
    environment, fake_prefix, fill_store, imported, legacy_folder, record_name, root_resource,
)
from .key_parity_support import design_root, digest

DESIGN = {
    'schema': 'eeg-electrode-design/1',
    'coordinate_system': 'ernie_native_mm',
    'unit': 'mm',
    'name': 'installed-test',
    'xyz_mm': [[(i % 8) * 6, (i // 8) * 6, 0] for i in range(64)],
    'region_indices': [int(i >= 32) for i in range(64)],
}
REQUEST = {'action': 'evaluate', 'design': DESIGN, 'radius_mm': 6, 'seed': 42}


FEM_CONFIG = 'configs/ernie_fem_point_pilot.json'


def _installed_data(prefix, scratch: Path, monkeypatch) -> tuple[Path, Path]:
    """The synthetic data of ``design_root`` for the installed form P (phase 4, slice 13, step 4): its packages in a
    store, which this process reads (``EEGLAYOUTLAB_DATA_DIR``), and its configuration among P's resources, which
    this process reads for the installed form's root (``installed_support.imported``). Returns the synthetic root and
    the store."""
    synthetic = Path(design_root(scratch / 'synthetic', table=True))
    store = fill_store(synthetic, scratch / 'store')
    shutil.copyfile(synthetic / FEM_CONFIG, root_resource(prefix.root, FEM_CONFIG))
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(store))
    imported(prefix, monkeypatch)
    return synthetic, store


def _expected_environment_rows(version: str = PYTHON_VERSION) -> list[str]:
    site = f'lib/python{version}/site-packages'
    closure_files = nodepath.js_sort(record_name(name, ver, build) for name, ver, build, _ in CLOSURE_RECORDS)
    dist_rows = [
        f'environment:{site}/{name}-{ver}.dist-info/METADATA'
        for name, ver in sorted(DIST_INFO, key=lambda item: item[0])
    ]
    egg_rows = [
        f'environment:{site}/{name}-{ver}-py{version}.egg-info/PKG-INFO'
        for name, ver in EGG_INFO
    ]
    return ['environment:bin/python', *(f'environment:conda-meta/{f}' for f in closure_files), *dist_rows, *egg_rows]


def test_environment_rows_order_closure_filter_and_interpreter_version(tmp_path):
    prefix = fake_prefix(tmp_path / 'P')
    rows = _environment_rows(str(prefix.path))
    assert rows == _expected_environment_rows()
    # None of OTHER_RECORDS (eeglayoutlab, matplotlib-base, fastapi-core, starlette, uvicorn, h11) or history enters.
    for name, ver, build, _ in OTHER_RECORDS:
        assert f'environment:conda-meta/{record_name(name, ver, build)}' not in rows
    assert 'environment:conda-meta/history' not in rows
    assert f'environment:{SITE}/eeglayoutlab-{VERSION}.dist-info/METADATA' not in rows

    # Site-packages path follows the interpreter's X.Y version, not a literal python3.11: another version than the one
    # running the tests (the fake prefix is laid out for that one, PYTHON_VERSION).
    other = '3.13' if PYTHON_VERSION != '3.13' else '3.12'
    alt_site = prefix.path / f'lib/python{other}/site-packages'
    shutil.copytree(prefix.site, alt_site)
    shutil.move(alt_site / f'llvmlite-0.46.0-py{PYTHON_VERSION}.egg-info', alt_site / f'llvmlite-0.46.0-py{other}.egg-info')
    rows_other = _environment_rows(str(prefix.path), python_version=other)
    assert rows_other == _expected_environment_rows(other)


def test_checkout_identity_and_integrity_are_unchanged_while_a_fake_prefix_exists(tmp_path):
    root = design_root(tmp_path / 'checkout', table=True)
    # Capture checkout identity & key before any fake prefix exists.
    cfg_before = runtime_config(root, env={})
    ctx_before = design_context(cfg_before.repository_root, cfg_before.native_python,
                                InputIntegrity(cfg_before.repository_root), REQUEST)
    text_before = jsjson.stringify(ctx_before.identity)

    prefix = fake_prefix(tmp_path / 'P')
    # Even when passing prefix=P, a package inside a checkout produces no environment base and byte-identical D.
    assert installed_environment(root, prefix=str(prefix.path)) is None
    assert installed_environment(str(prefix.root), prefix=str(prefix.path)) is None
    cfg_after = runtime_config(root, env={}, prefix=str(prefix.path))
    inputs_after = InputIntegrity(cfg_after.repository_root)
    ctx_after = design_context(cfg_after.repository_root, cfg_after.native_python, inputs_after, REQUEST,
                               prefix=str(prefix.path))
    assert jsjson.stringify(ctx_after.identity) == text_before
    assert ctx_after.key == ctx_before.key
    assert 'digests' not in ctx_after.identity and 'environment:' not in text_before  # no rows: phase 4, slice 14

    # Without an environment base, InputIntegrity refuses any environment: row.
    with pytest.raises(IdentityError, match='^输入文件超出本项目$'):
        inputs_after.digest('environment:bin/python')


def test_installed_integrity_containment_and_override_precedence(tmp_path, monkeypatch):
    prefix = fake_prefix(tmp_path / 'real/P')
    _installed_data(prefix, tmp_path, monkeypatch)
    pkg = str(prefix.site / 'eeglayoutlab/jobs/runtime.py')
    where = {'prefix': str(prefix.path), 'package_file': pkg}

    env_base = installed_environment(str(prefix.root), **where)
    assert env_base == os.path.realpath(prefix.path)
    cfg = runtime_config(str(prefix.root), env={}, **where)
    inputs = InputIntegrity(cfg.repository_root, env_base)
    ctx = design_context(cfg.repository_root, cfg.native_python, inputs, REQUEST, **where)

    # Phase 4, slice 10: the environment is in a key as ``runtime`` alone (its platform and distributions): no
    # ``environment:`` row, no interpreter path. (The rows of 0002 are the Node-era rule; ``_environment_rows`` has
    # its own test above.)
    # No rows at all since slice 14.
    assert 'digests' not in ctx.identity and 'environment:' not in repr(ctx.identity) and 'python' not in ctx.identity
    assert ctx.identity['runtime'] == runtime_identity(cfg.native_python, cfg.repository_root, True)
    assert str(tmp_path) not in jsjson.stringify(ctx.identity)

    # Through a linked prefix spelling, keys and rows match the real prefix identically.
    (tmp_path / 'linked-P').symlink_to(prefix.path)
    linked_where = {
        'prefix': str(tmp_path / 'linked-P'),
        'package_file': str(tmp_path / 'linked-P' / SITE / 'eeglayoutlab/jobs/runtime.py'),
    }
    linked_cfg = runtime_config(str(tmp_path / 'linked-P' / SITE / 'eeglayoutlab/resources'), env={}, **linked_where)
    linked_inputs = InputIntegrity(linked_cfg.repository_root,
                                   installed_environment(linked_cfg.repository_root, **linked_where))
    linked_ctx = design_context(linked_cfg.repository_root, linked_cfg.native_python, linked_inputs, REQUEST,
                                **linked_where)
    assert linked_ctx.key == ctx.key

    # EEG_COMPUTE_PYTHON or explicit python: no environment rows.
    for override_cfg in (
        runtime_config(str(prefix.root), env={'EEG_COMPUTE_PYTHON': '/custom/python'}, **where),
        runtime_config(str(prefix.root), python='/explicit/python', env={}, **where),
    ):
        override_ctx = design_context(override_cfg.repository_root, override_cfg.native_python, inputs, REQUEST,
                                      **where)
        assert 'digests' not in override_ctx.identity and 'environment:' not in repr(override_ctx.identity)

    # Another root (--root /other): installed_environment is None and no environment rows enter.
    other_root = design_root(tmp_path / 'other', table=True)
    assert installed_environment(other_root, **where) is None
    other_cfg = runtime_config(other_root, env={}, **where)
    other_ctx = design_context(other_cfg.repository_root, other_cfg.native_python,
                               InputIntegrity(other_cfg.repository_root), REQUEST, **where)
    assert 'digests' not in other_ctx.identity and 'environment:' not in repr(other_ctx.identity)

    # Non-prefixed rows still cannot escape R (the package's resources) into P, and environment: rows cannot escape
    # P via '..' or symlink.
    assert (Path(cfg.repository_root) / '../../../../../conda-meta/history').is_file()
    with pytest.raises(IdentityError, match='^输入文件超出本项目$'):
        inputs.digest('../../../../../conda-meta/history')
    (tmp_path / 'real/outside').write_text('outside\n', encoding='utf-8')
    with pytest.raises(IdentityError, match='^输入文件超出本项目$'):
        inputs.digest('environment:../outside')


def test_installed_keys_follow_the_runtime_member_and_nothing_of_the_prefix(tmp_path, monkeypatch):
    """Phase 4, slice 10. In the installed form the keys of an evaluation and of a search hold the member
    ``runtime`` that the interpreter gives of itself, and nothing else of the prefix: a record that is not of the
    listed distributions, the prefix's place and the interpreter's path change no key; another version or build of
    a listed distribution changes them. (How the member is read from a prefix is tests/test_runtime_identity.py's;
    an edit, version 2 of signal simulation and a study are built on the evaluation's identity.)"""
    from eeglayoutlab.jobs import identity as identity_module
    from eeglayoutlab.jobs import radius as radius_module

    prefix = fake_prefix(tmp_path / 'P')
    _installed_data(prefix, tmp_path, monkeypatch)
    pkg = str(prefix.site / 'eeglayoutlab/jobs/runtime.py')
    where = {'prefix': str(prefix.path), 'package_file': pkg}
    cfg = runtime_config(str(prefix.root), env={}, **where)
    runtime = {'platform': 'linux-64', 'distributions': {'numpy': '2.3.0 py311_0', 'python': '3.11.14 h_0'}}
    asked = []

    def given(python, root=None, fem=False, run=None):
        asked.append((python, root, fem))
        return jsjson.parse(jsjson.stringify(runtime))

    monkeypatch.setattr(identity_module, 'runtime_identity', given)
    monkeypatch.setattr(radius_module, 'runtime_identity', given)

    def keys():
        inputs = InputIntegrity(cfg.repository_root, installed_environment(cfg.repository_root, **where))
        design = design_context(cfg.repository_root, cfg.native_python, inputs, REQUEST, **where)
        search = radius_module.RadiusCache(cfg.repository_root, cfg.python).identity_for({'region_count': 2})
        assert design.identity['runtime'] == runtime == search[0]['runtime']
        assert str(tmp_path) not in jsjson.stringify([design.identity, search[0]])
        return design.key, search[1]

    root_resource(Path(cfg.repository_root), 'configs/single_head_optimization.json').write_text('{}', encoding='utf-8')
    base = keys()
    assert (cfg.native_python, cfg.repository_root, True) in asked and (cfg.python, cfg.repository_root, False) in asked
    # A record of the prefix that the member does not name: no key changes.
    (prefix.conda_meta / 'rich-13.9.0-pyhd8ed1ab_0.json').write_text(
        '{"name": "rich", "version": "13.9.0", "build": "pyhd8ed1ab_0", "depends": []}\n', encoding='utf-8')
    assert keys() == base
    # Another build of a listed distribution, and another platform: every key changes.
    runtime['distributions']['numpy'] = '2.3.0 py311_1'
    rebuilt = keys()
    assert rebuilt[0] != base[0] and rebuilt[1] != base[1]
    runtime['platform'] = 'osx-arm64'
    moved = keys()
    assert moved[0] != rebuilt[0] and moved[1] != rebuilt[1]


IDENTITY_PROBE = """
from eeglayoutlab.jobs.identity import design_context
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.runtime import installed_environment, legacy_root, repository_root, runtime_config
from eeglayoutlab.schemas import jsjson
root = repository_root()
config = runtime_config(root)
answer = {'root': root, 'legacy': legacy_root(root)}
try:
    context = design_context(root, config.native_python, InputIntegrity(root, installed_environment(root)),
                             jsjson.parse(sys.argv[1]))
    answer.update(key=context.key, data=sorted(context.identity['data']))
except Exception as error:
    answer.update(error=str(error))
print(jsjson.stringify(answer))
"""


def test_the_data_composed_where_0x_left_its_records_is_never_read(tmp_path):
    """Phase 4, slice 13, step 4. In P, 0.x left a scientific root with its records in ``results/v2`` and the data
    ``compose`` placed beside them (the bank's pointer, the table, ``data/external``, the configurations). The
    installed form reads that folder for its records alone: without a package in the store an evaluation's identity
    fails, and with one it is the store's, the same whether the folder is there or not."""
    prefix = fake_prefix(tmp_path / 'P')
    synthetic = Path(design_root(tmp_path / 'synthetic', table=True))
    shutil.copyfile(synthetic / FEM_CONFIG, root_resource(prefix.root, FEM_CONFIG))
    folder = legacy_folder(prefix)
    for relative in ('results/v2', 'data', 'configs'):
        shutil.copytree(synthetic / relative, folder / relative, dirs_exist_ok=True)
    assert (folder / 'results/v2/current_multiregion_bank.json').is_file() and (folder / 'data/external').is_dir()
    store = tmp_path / 'store'
    store.mkdir()
    real_root = os.path.realpath(prefix.root)

    def probe() -> dict:
        result = prefix.run(IDENTITY_PROBE, jsjson.stringify(REQUEST),
                            env=environment(EEGLAYOUTLAB_DATA_DIR=str(store)))
        assert result.returncode == 0, result.stderr
        return jsjson.parse(result.stdout)

    # Without the package the bank's pointer is looked for under the root, where it is not, as without a root.
    refused = probe()
    assert {**refused, 'error': None} == {'root': real_root, 'legacy': os.path.realpath(folder), 'error': None}
    assert refused['error'].endswith(f"{real_root}/results/v2/current_multiregion_bank.json'"), refused
    fill_store(synthetic, store)
    composed = probe()
    assert composed['legacy'] == os.path.realpath(folder) and 'error' not in composed, composed
    assert composed['data'] == ['base', 'scalp-node-table']
    shutil.rmtree(folder)
    assert probe() == {**composed, 'legacy': None}
