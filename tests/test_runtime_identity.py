"""The runtime of a calculation as its key names it (``eeglayoutlab.adapters.runtime_identity``; phase 4 plan, slice
10; design 0003, sections 3 and 4).

- The platform by its conda name.
- A distribution of the list by the version and build of its conda record; without a record by its metadata, the
  version and the wheel tag; installed from a directory, by the digest of its files; one that is not there is not
  named. ``matplotlib`` is the record ``matplotlib-base``. The distributions of FEM only when asked.
- A virtual environment is read with the prefix it stands on.
- What is not in the list changes nothing: another record, another file of a distribution under the same version
  and build, the place of the prefix.
- The module imports the standard library only, and its script prints one line of JSON without a path in the
  runtime.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from eeglayoutlab.adapters import runtime_identity as ri

SOURCE = Path(ri.__file__)


def record(prefix: Path, name: str, version: str, build: str) -> Path:
    path = prefix / 'conda-meta' / f'{name}-{version}-{build}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'name': name, 'version': version, 'build': build, 'depends': []}), encoding='utf-8')
    return path


def distribution(site: Path, name: str, version: str, tags: tuple = (), direct: object = None,
                 files: dict = {}) -> Path:
    directory = site / f'{name}-{version}.dist-info'
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'METADATA').write_text(f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\nName: body\n',
                                        encoding='utf-8')
    if tags:
        (directory / 'WHEEL').write_text('Wheel-Version: 1.0\n' + ''.join(f'Tag: {tag}\n' for tag in tags),
                                         encoding='utf-8')
    if direct is not None:
        (directory / 'direct_url.json').write_text(json.dumps(direct), encoding='utf-8')
    lines = []
    for relative, body in files.items():
        (site / relative).parent.mkdir(parents=True, exist_ok=True)
        (site / relative).write_text(body, encoding='utf-8')
        lines.append(f'"{relative}",sha256=x,1\n' if ',' in relative else f'{relative},sha256=x,1\n')
    # As pip writes it: the metadata files, ``direct_url.json`` among them, are listed too.
    listed = [f'{directory.name}/{name},sha256=x,1\n' for name in ('METADATA', 'WHEEL', 'direct_url.json')
              if (directory / name).is_file()]
    (directory / 'RECORD').write_text(''.join(lines) + ''.join(listed) + f'{directory.name}/RECORD,,\n',
                                      encoding='utf-8')
    return directory


@pytest.fixture
def prefix(tmp_path, monkeypatch):
    """A conda prefix with a site directory, as the interpreter's own."""
    root = tmp_path / 'P'
    site = root / 'lib/python3.11/site-packages'
    site.mkdir(parents=True)
    monkeypatch.setattr(sys, 'prefix', str(root))
    monkeypatch.setattr(sys, 'base_prefix', str(root))
    monkeypatch.setattr(sys, 'path', [str(site)])
    monkeypatch.setattr(ri.platform, 'system', lambda: 'Linux')
    monkeypatch.setattr(ri.platform, 'machine', lambda: 'x86_64')
    return root, site


def test_the_platform_has_its_conda_name():
    assert [ri.conda_platform(*pair) for pair in (('Darwin', 'arm64'), ('Darwin', 'x86_64'), ('Linux', 'x86_64'),
                                                 ('Linux', 'aarch64'), ('Linux', 'arm64'), ('Windows', 'AMD64'),
                                                 ('Linux', 'ppc64le'), ('Plan9', 'mips'))] == [
        'osx-arm64', 'osx-64', 'linux-64', 'linux-aarch64', 'linux-aarch64', 'win-64', 'linux-ppc64le', 'plan9-mips']
    assert ri.conda_platform() == ri.identity()['platform']


def test_a_distribution_is_named_by_its_record_else_by_its_metadata(prefix):
    root, site = prefix
    record(root, 'python', '3.11.14', 'h18782d2_3_cpython')
    record(root, 'numpy', '2.3.0', 'py311h4379d9d_0')
    record(root, 'libopenblas', '0.3.34', 'openmp_h4f80526_1')
    record(root, 'matplotlib-base', '3.10.8', 'py311h29553df_0')
    record(root, 'mumps-seq', '5.8.2', 'h49d0c1d_2')
    record(root, 'openssl', '3.5.0', 'h1_0')
    distribution(site, 'numpy', '2.3.0', direct={'url': 'file:///build/numpy.whl', 'archive_info': {}})
    distribution(site, 'numba', '0.64.0', ('cp311-cp311-macosx_11_0_arm64',))
    distribution(site, 'nibabel', '5.3.3', ('py3-none-any',))
    distribution(site, 'threadpoolctl', '3.6.0')
    distribution(site, 'simnibs', '4.6.0', ('cp311-cp311-manylinux_2_28_x86_64', 'cp311-cp311-manylinux2014_x86_64'),
                 direct={'url': 'file:///cache/simnibs-4.6.0.whl', 'archive_info': {'hash': 'sha256=abc'}})
    distribution(site, 'rich', '13.9.0', ('py3-none-any',))
    plain = ri.identity()
    assert plain == {'platform': 'linux-64', 'distributions': {
        'libopenblas': '0.3.34 openmp_h4f80526_1', 'matplotlib': '3.10.8 py311h29553df_0',
        'nibabel': '5.3.3 py3-none-any', 'numba': '0.64.0 cp311-cp311-macosx_11_0_arm64',
        'numpy': '2.3.0 py311h4379d9d_0', 'python': '3.11.14 h18782d2_3_cpython', 'threadpoolctl': '3.6.0 pip'}}
    assert list(plain['distributions']) == sorted(plain['distributions'])
    fem = ri.identity(fem=True)
    assert {name: value for name, value in fem['distributions'].items() if name not in plain['distributions']} == {
        'mumps-seq': '5.8.2 h49d0c1d_2',
        'simnibs': '4.6.0 cp311-cp311-manylinux_2_28_x86_64.cp311-cp311-manylinux2014_x86_64'}
    # A wheel file a distribution was installed from is no modification: the record, or the tag, stands.
    assert 'files:' not in json.dumps(fem)
    # What is not of the list changes nothing: another record, an unlisted distribution, bytes under one version.
    record(root, 'ca-certificates', '2026.1.1', 'h_0')
    distribution(site, 'requests', '2.32.0', ('py3-none-any',))
    (site / 'numpy-2.3.0.dist-info/METADATA').write_text('Name: numpy\nVersion: 2.3.0\nX-Changed: yes\n', encoding='utf-8')
    assert ri.identity() == plain and ri.identity(fem=True) == fem
    # Another build of one version, and another version, are another runtime.
    (root / 'conda-meta/numpy-2.3.0-py311h4379d9d_0.json').unlink()
    record(root, 'numpy', '2.3.0', 'py311h4379d9d_1')
    assert ri.identity()['distributions']['numpy'] == '2.3.0 py311h4379d9d_1'
    # The site directory is what is imported: a distribution there with another version than the record (pip
    # installed over conda) names itself.
    distribution(site, 'scipy', '1.18.0', ('cp311-cp311-linux_x86_64',))
    record(root, 'scipy', '1.17.1', 'py311_1')
    assert ri.identity()['distributions']['scipy'] == '1.18.0 cp311-cp311-linux_x86_64'
    (root / 'conda-meta/scipy-1.17.1-py311_1.json').unlink()
    record(root, 'scipy', '1.18.0', 'py311_0')
    assert ri.identity()['distributions']['scipy'] == '1.18.0 py311_0'
    shutil.rmtree(site / 'scipy-1.18.0.dist-info')
    (root / 'conda-meta/scipy-1.18.0-py311_0.json').unlink()
    # Without its record the metadata names it; without either it is not named; Python is always named.
    (root / 'conda-meta/numpy-2.3.0-py311h4379d9d_1.json').unlink()
    assert ri.identity()['distributions']['numpy'] == '2.3.0 pip'
    (root / 'conda-meta/python-3.11.14-h18782d2_3_cpython.json').unlink()
    without = ri.identity()['distributions']
    assert without['python'].startswith(f'{sys.version_info.major}.{sys.version_info.minor}.') and 'scipy' not in without
    assert ri.watched() == [os.path.realpath(root / 'conda-meta'), os.path.realpath(site)]


def test_a_distribution_installed_from_a_directory_is_named_by_its_files(prefix, tmp_path):
    root, site = prefix
    distribution(site, 'cortech', '0.1', ('cp311-cp311-linux_x86_64',),
                 direct={'url': 'file:///home/me/cortech', 'dir_info': {}},
                 files={'cortech/__init__.py': 'one', 'cortech/core.so': 'two'})
    first = ri.identity()['distributions']['cortech']
    assert first.startswith('0.1 files:') and len(first) == len('0.1 files:') + 64
    (site / 'cortech/core.so').write_text('changed', encoding='utf-8')
    second = ri.identity()['distributions']['cortech']
    assert second != first and second.startswith('0.1 files:')
    (site / 'cortech/core.so').write_text('two', encoding='utf-8')
    assert ri.identity()['distributions']['cortech'] == first
    # Where it was installed from is not in the digest: the same files from another directory are the same.
    (site / 'cortech-0.1.dist-info/direct_url.json').write_text(
        json.dumps({'url': 'file:///srv/build/cortech', 'dir_info': {}}), encoding='utf-8')
    assert ri.identity()['distributions']['cortech'] == first
    # A file whose name has a comma is read, not taken for missing.
    distribution(site, 'numba', '0.64.0', direct={'url': 'file:///x', 'dir_info': {}}, files={'numba/a,b.py': 'one'})
    comma = ri.identity()['distributions']['numba']
    (site / 'numba/a,b.py').write_text('other', encoding='utf-8')
    assert ri.identity()['distributions']['numba'] != comma
    # A distribution that is not of the list is not read at all, whatever its directory holds.
    distribution(site, 'project', '1.0', direct={'url': f'file://{tmp_path}', 'dir_info': {'editable': True}})
    listed_only = ri.identity()
    (tmp_path / 'new_module.py').write_text('x', encoding='utf-8')
    assert ri.identity() == listed_only
    # One installed from a repository is named by its commit; an egg by its version.
    distribution(site, 'llvmlite', '0.47.0.dev0', ('cp311-cp311-linux_x86_64',),
                 direct={'url': 'https://github.com/numba/llvmlite', 'vcs_info': {'vcs': 'git', 'commit_id': 'abc123'}})
    assert ri.identity()['distributions']['llvmlite'] == '0.47.0.dev0 vcs:abc123'
    egg = site / 'threadpoolctl-3.5.0-py3.11.egg-info'
    egg.mkdir()
    (egg / 'PKG-INFO').write_text('Metadata-Version: 1.2\nName: threadpoolctl\nVersion: 3.5.0\n', encoding='utf-8')
    assert ri.identity()['distributions']['threadpoolctl'] == '3.5.0 egg'
    # An editable one, whose files are where it was installed from (a place with a space in its name too).
    source = tmp_path / 'check out'
    (source / 'nibabel').mkdir(parents=True)
    (source / 'nibabel/__init__.py').write_text('a', encoding='utf-8')
    distribution(site, 'nibabel', '5.3.3', ('py3-none-any',),
                 direct={'url': 'file://' + str(source).replace(' ', '%20'), 'dir_info': {'editable': True}})
    editable = ri.identity()['distributions']['nibabel']
    (source / 'nibabel/__init__.py').write_text('b', encoding='utf-8')
    assert ri.identity()['distributions']['nibabel'] != editable and editable.startswith('5.3.3 files:')
    # Hidden directories and build directories of the source are not walked.
    changed = ri.identity()['distributions']['nibabel']
    for skipped in ('.git/hooks', 'node_modules/x', 'build/lib'):
        (source / skipped).mkdir(parents=True)
        (source / skipped / 'm.py').write_text('x', encoding='utf-8')
    assert ri.identity()['distributions']['nibabel'] == changed


def test_a_virtual_environment_is_read_with_the_prefix_it_stands_on(prefix, tmp_path, monkeypatch):
    root, site = prefix
    record(root, 'numpy', '2.3.0', 'py311_0')
    distribution(site, 'numba', '0.64.0', ('cp311-cp311-linux_x86_64',))
    standing = ri.identity()
    venv = tmp_path / 'venv'
    venv_site = venv / 'lib/python3.11/site-packages'
    venv_site.mkdir(parents=True)
    monkeypatch.setattr(sys, 'prefix', str(venv))
    monkeypatch.setattr(sys, 'path', [str(venv_site), str(site)])
    assert ri.identity() == standing
    # A distribution of the environment itself comes before the prefix's.
    distribution(venv_site, 'numba', '0.65.0', ('cp311-cp311-linux_x86_64',))
    assert ri.identity()['distributions']['numba'] == '0.65.0 cp311-cp311-linux_x86_64'
    assert ri.identity()['distributions']['numpy'] == '2.3.0 py311_0'
    # The same prefix at another place is the same runtime.
    moved = tmp_path / 'elsewhere/P'
    moved.parent.mkdir()
    os.rename(root, moved)
    monkeypatch.setattr(sys, 'base_prefix', str(moved))
    monkeypatch.setattr(sys, 'path', [str(venv_site), str(moved / 'lib/python3.11/site-packages')])
    assert ri.identity()['distributions']['numpy'] == '2.3.0 py311_0'


def test_the_module_is_the_standard_librarys_and_its_script_prints_one_line():
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    imported = {node.module if isinstance(node, ast.ImportFrom) else alias.name
                for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
    assert imported == {'__future__', 'csv', 'hashlib', 'json', 'os', 'platform', 'sys', 'urllib.parse', 'urllib.request'}
    done = subprocess.run([sys.executable, '-P', str(SOURCE), '--fem'], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stderr == '' and done.stdout.count('\n') == 1
    answer = json.loads(done.stdout)
    assert list(answer) == ['runtime', 'watch'] and list(answer['runtime']) == ['distributions', 'platform']
    assert {'python', 'numpy'} <= set(answer['runtime']['distributions'])
    assert not any(os.sep in value for value in answer['runtime']['distributions'].values())
    assert all(os.path.isabs(path) for path in answer['watch'])
    # Reading the runtime loads no numerical library.
    loaded = subprocess.run([sys.executable, '-I', '-c', 'import runpy, sys; sys.argv = ["x"]; '
                             f'runpy.run_path({str(SOURCE)!r}); print(sorted(n for n in sys.modules if n.split(".")[0] in '
                             '("numpy", "scipy", "numba", "simnibs")))'], capture_output=True, text=True, timeout=60)
    assert loaded.stdout.strip().splitlines()[-1] == '[]', loaded.stdout + loaded.stderr
