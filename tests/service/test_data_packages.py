"""The service identifies a data package from a root and from the store (``eeglayoutlab.jobs.data_packages``; phase 4
plan, slice 9, step 1). Nothing builds an identity with it yet.

- The names: ``base``, ``scalp-node-table``, ``scalp-node-table-<scenario>``, ``head-<id>``, and for a personal head
  ``head-personal-<12 hexadecimal digits>``.
- One digest wherever the bytes are: a root, the store under any version label, and the manifest that the catalog
  builds for those files give the SHA-256 of the sorted lines ``<sha256> <size> <path>``, which the tests compute by
  hand over the files they list themselves.
- A root is read as it is found (a file that differs from what a pointer or the bundle's list records has the
  digest of what it is); the store is checked as ``eeglayoutlab data verify`` checks it.
- Absent or refused: the nominal table without its pointer (or not installed) is ``None``; everything else that
  keeps a package from being identified is a ``DataPackageError`` with its message.
- The memo: an unchanged package is given again without opening a file; a touched file is read again, a changed one
  gives another digest (a root) or a refusal (the store), also when its modification time is put back; what decides
  the set of files is watched too; a table that appears where there was none, and a package that is whole again
  after a refusal, are identified; a file that changes while it is read is refused; two threads read once.
- On the QA scratch root, where it is there: the published digests of ``data/packages.json``.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import threading
import time
from typing import Iterator, Optional

import pytest

from eeglayoutlab.data import catalog
from eeglayoutlab.data import manifest as manifests
from eeglayoutlab.data import store as stores
from eeglayoutlab.jobs import data_packages as dp
from eeglayoutlab.jobs.identity import IdentityError

REPOSITORY = Path(__file__).resolve().parents[2]
SCRATCH = REPOSITORY / 'artifacts/qa-k-channel-2026-11-28'  # the QA scratch root of plan 0005; read only
PERSONAL = 'personal-0123456789ab'
SCENARIO = 'skull_x2'
BUNDLE = 'data/manifest.json'
NOMINAL_POINTER = 'results/v2/current_scalp_node_table.json'
SCENARIO_POINTER = f'results/v2/scalp_node_table_scenarios/{SCENARIO}/current.json'


def _head_files(head_id: str) -> list[str]:
    base = f'results/v2/heads/{head_id}'
    return [*(f'{base}/{name}' for name in ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz',
                                            'mapping.npz', 'table.json', 'stages.json')),
            f'{base}/table/t1/manifest.json', f'{base}/table/t1/index.npz', f'{base}/table/t1/rows.npy']


# The files of each package of the synthetic root, written out here: the catalog's rule is not asked.
FILES = {
    'base': ['data/external/m2m_ernie/ernie.msh', 'data/SOURCES.md', 'results/v2/current_multiregion_bank.json'],
    'scalp-node-table': [NOMINAL_POINTER, 'results/v2/scalp_node_table/nominal/manifest.json',
                         'results/v2/scalp_node_table/nominal/index.npz',
                         'results/v2/scalp_node_table/nominal/rows.npy'],
    f'scalp-node-table-{SCENARIO}': [SCENARIO_POINTER,
                                     f'results/v2/scalp_node_table_scenarios/{SCENARIO}/table/manifest.json',
                                     f'results/v2/scalp_node_table_scenarios/{SCENARIO}/table/index.npz',
                                     f'results/v2/scalp_node_table_scenarios/{SCENARIO}/table/rows.npy'],
    'head-ixi002': _head_files('ixi002'),
}
PERSONAL_FILES = _head_files(PERSONAL)
NAMES = sorted(FILES)


def _write(root: Path, path: str, data: bytes) -> str:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _table(root: Path, pointer: str, directory: str, seed: bytes) -> None:
    digest = _write(root, f'{directory}/manifest.json', b'{"table": "%s"}' % seed)
    _write(root, f'{directory}/index.npz', seed * 100)
    _write(root, f'{directory}/rows.npy', seed * 3000)
    _write(root, pointer, json.dumps({'manifest_path': f'{directory}/manifest.json', 'manifest_sha256': digest}).encode())


def _head(root: Path, head_id: str) -> None:
    base = f'results/v2/heads/{head_id}'
    files = {name: _write(root, f'{base}/{name}', f'{head_id}:{name}'.encode() * 50)
             for name in ('scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz')}
    _write(root, f'{base}/package.json', json.dumps({'schema': 'head-package/1', 'head_id': head_id, 'files': files,
                                                     'dataset': {'name': 'IXI', 'subject': head_id}}).encode())
    _write(root, f'{base}/stages.json', b'{}')
    _table(root, f'{base}/table.json', f'{base}/table/t1', head_id.encode())


@pytest.fixture
def science(tmp_path: Path) -> Path:
    """A root with ``base`` (three files), the nominal table, a scenario's table and a head."""
    root = tmp_path / 'science'
    records = []
    for path, data in zip(FILES['base'], (b'mesh' * 1000, b'# Sources\n', b'{"bank": 1}')):
        records.append({'path': path, 'size_bytes': len(data), 'sha256': _write(root, path, data)})
    _write(root, BUNDLE, json.dumps({'schema_version': 'eeglayoutlab-data-bundle/1', 'bundle_id': 'test-bundle',
                                     'files': records}).encode())
    _table(root, NOMINAL_POINTER, 'results/v2/scalp_node_table/nominal', b'n')
    _table(root, SCENARIO_POINTER, f'results/v2/scalp_node_table_scenarios/{SCENARIO}/table', b's')
    _head(root, 'ixi002')
    return root


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A personal head's folder ``W/heads/<id>``: the head under the paths a root has, beside what else a build
    leaves there."""
    path = tmp_path / 'workspace/heads' / PERSONAL
    _head(path, PERSONAL)
    _write(path, 'head.json', b'{"status": "ready"}')
    _write(path, 'inputs/t1.nii.gz', b'scan')
    _write(path, 'logs/package.log', b'done\n')
    return path


def _expected(root: Path, paths: list[str]) -> str:
    """The manifest's formula, by hand: the SHA-256 of the sorted lines ``<sha256> <size> <path>``."""
    lines = []
    for path in paths:
        data = (root / path).read_bytes()
        lines.append(f'{hashlib.sha256(data).hexdigest()} {len(data)} {path}\n')
    return hashlib.sha256(''.join(sorted(lines)).encode()).hexdigest()


def _manifest(root: Path, name: str, version: str = '1.0.0') -> manifests.Manifest:
    found = {candidate.name: candidate for candidate in catalog.discover(root, version, {name})}
    assert found[name].manifest is not None, found[name].problems
    return found[name].manifest


def _install(root: Path, data_dir: Path, name: str, version: str = '1.0.0') -> Path:
    """Installs ``name`` of ``root`` under ``data_dir`` as the data commands do; returns the installed directory."""
    installed, written = stores.Store(data_dir).install(stores.Source(_manifest(root, name, version), ''),
                                                        from_root=root, check_code=False)
    assert written and installed.path == data_dir / 'packages' / name / version
    return installed.path


def _rewrite(path: Path, data: bytes) -> None:
    """Other bytes in the same file, with another modification time whatever the clock's step is."""
    before = path.stat()
    path.chmod(stat.S_IMODE(before.st_mode) | 0o200)
    path.write_bytes(data)
    if path.stat().st_mtime_ns == before.st_mtime_ns:
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1000))


def _flipped(data: bytes) -> bytes:
    """``data`` with one byte changed and its length kept. A table's pointer stays a pointer to its table: the byte
    is one of the digest it records."""
    at = data.index(b'"manifest_sha256": "') + 20 if b'"manifest_sha256": "' in data else 0
    return data[:at] + bytes([data[at] ^ 1]) + data[at + 1:]


def _touch(path: Path) -> None:
    info = path.stat()
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 1_000_000))


# Every ``open`` of the process while a test listens, whatever function opens (``open``, ``io.open``, ``os.open``).
# An audit hook cannot be taken off again, so it is put on at the first use and does nothing between two uses.
_LISTENING: Optional[list] = None
_HOOKED = False


def _audit(event: str, arguments: tuple) -> None:
    if _LISTENING is not None and event == 'open' and isinstance(arguments[0], (str, bytes, os.PathLike)):
        _LISTENING.append(os.path.realpath(os.fsdecode(arguments[0])))


@contextlib.contextmanager
def opened(under: Path) -> Iterator[list[str]]:
    """The files under ``under`` that were opened meanwhile, relative to it."""
    global _LISTENING, _HOOKED
    if not _HOOKED:
        sys.addaudithook(_audit)
        _HOOKED = True
    found: list[str] = []
    _LISTENING = everything = []
    try:
        yield found
    finally:
        _LISTENING = None
        base = os.path.realpath(under)
        found.extend(os.path.relpath(path, base) for path in everything if path.startswith(base + os.sep))


@pytest.fixture
def hashed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the files whose bytes were hashed, by the root form and by ``verify``."""
    names: list[str] = []
    plain = manifests.sha256_file

    def counted(path):
        names.append(Path(path).name)
        return plain(path)

    monkeypatch.setattr(dp, 'sha256_file', counted)
    monkeypatch.setattr(stores, 'sha256_file', counted)
    return names


def _refused(call, message: str, missing: tuple = ()) -> dp.DataPackageError:
    with pytest.raises(dp.DataPackageError) as caught:
        call()
    assert str(caught.value) == message
    assert caught.value.missing == missing
    assert isinstance(caught.value, IdentityError)
    return caught.value


# --- The names -------------------------------------------------------------------------------------------------------

def test_the_names_of_the_packages_a_request_can_use(science: Path, folder: Path) -> None:
    assert (dp.BASE, dp.NOMINAL_TABLE, dp.OPTIONAL) == ('base', 'scalp-node-table', ('scalp-node-table',))
    assert dp.scenario_table('skull_x0.5') == 'scalp-node-table-skull_x0.5'
    assert dp.head('ixi002') == 'head-ixi002' and dp.head('ernie_xh') == 'head-ernie_xh'
    assert dp.head(PERSONAL) == 'head-personal-0123456789ab'
    # They are the names the catalog publishes under.
    assert {dp.BASE, dp.NOMINAL_TABLE, dp.scenario_table(SCENARIO), dp.head('ixi002')} == \
        {candidate.name for candidate in catalog.discover(science)} == set(FILES)
    assert [candidate.name for candidate in catalog.discover(folder)][-1] == dp.head(PERSONAL)
    for bad in ('Skull', 'skull x2', '../x', 'skull_x2\n', '', 5, None, ['skull_x2']):
        with pytest.raises(IdentityError, match='^电导率情景名称无效$'):
            dp.scenario_table(bad)
    for bad in ('IXI002', 'ixi002/..', 'ixi.002', 'ixi002\n', '', 7, None):
        with pytest.raises(IdentityError, match='^头模编号无效$'):
            dp.head(bad)
    identities = dp.PackageIdentities()
    for bad in ('nothing', 'head-', 'head-IXI', 'scalp-node-table-', 'base\n', 'Base', 3, None):
        assert _refused(lambda: identities.from_root(science, bad), f'数据包名称无效：{bad}').package == bad
        assert _refused(lambda: identities.from_store(science, bad), f'数据包名称无效：{bad}').package == bad


# --- One digest wherever the bytes are -------------------------------------------------------------------------------

@pytest.mark.parametrize('name', NAMES)
def test_a_root_the_store_and_the_manifest_give_one_digest(science: Path, tmp_path: Path, name: str) -> None:
    expected = _expected(science, FILES[name])
    published = _manifest(science, name)
    assert published.content_sha256 == expected and [entry.path for entry in published.files] == FILES[name]
    identities = dp.PackageIdentities()

    found = identities.from_root(science, name)
    assert found.content_sha256 == expected
    assert (found.name, found.source, found.directory) == (name, 'root', os.path.realpath(science))
    assert found.files == published.files
    assert found.digests() == {path: hashlib.sha256((science / path).read_bytes()).hexdigest() for path in FILES[name]}

    directory = _install(science, tmp_path / 'store', name)
    installed = identities.from_store(tmp_path / 'store', name)
    assert installed.content_sha256 == expected
    assert (installed.name, installed.source, installed.directory) == (name, 'store', os.path.realpath(directory))
    assert installed.files == published.files and installed.digests() == found.digests()

    # Another version label, the same bytes: the same digest.
    assert _install(science, tmp_path / 'other', name, '2.5.0').name == '2.5.0'
    assert identities.from_store(tmp_path / 'other', name).content_sha256 == expected
    # A root reached by another spelling is the same root.
    (tmp_path / 'link').symlink_to(science)
    assert identities.from_root(tmp_path / 'link', name) is found
    assert identities.from_root(str(science) + '/', name) is found


def test_a_personal_head_is_identified_in_its_folder(folder: Path, tmp_path: Path) -> None:
    name = dp.head(PERSONAL)
    identities = dp.PackageIdentities()
    found = identities.from_root(folder, name)
    assert found.content_sha256 == _expected(folder, PERSONAL_FILES) == _manifest(folder, name).content_sha256
    assert (found.name, found.source, found.directory) == ('head-personal-0123456789ab', 'root', os.path.realpath(folder))
    assert [entry.path for entry in found.files] == PERSONAL_FILES and len(PERSONAL_FILES) == 10
    # What else the folder holds is no part of the head.
    _rewrite(folder / 'head.json', b'{"status": "failed"}')
    (folder / 'logs/package.log').unlink()
    assert dp.PackageIdentities().from_root(folder, name).content_sha256 == found.content_sha256
    # One byte of the head is.
    _rewrite(folder / PERSONAL_FILES[4], _flipped((folder / PERSONAL_FILES[4]).read_bytes()))
    assert identities.from_root(folder, name).content_sha256 == _expected(folder, PERSONAL_FILES) != found.content_sha256
    # The folder holds this head and no other.
    _refused(lambda: identities.from_root(folder, dp.head('ixi002')),
             '数据包 head-ixi002 不完整：缺少 ' + '、'.join(
                 f'results/v2/heads/ixi002/{file}' for file in catalog.HEAD_FILES),
             tuple(f'results/v2/heads/ixi002/{file}' for file in catalog.HEAD_FILES))


def test_a_root_is_read_as_it_is_found(science: Path) -> None:
    """Nothing is compared with what a pointer, a ``package.json`` or the bundle's list records of another file: a
    table, a head or a bank built in place has the digest of what it is (the author side refuses each of these)."""
    changes = {'scalp-node-table': 'results/v2/scalp_node_table/nominal/manifest.json',
               f'scalp-node-table-{SCENARIO}': f'results/v2/scalp_node_table_scenarios/{SCENARIO}/table/manifest.json',
               'head-ixi002': 'results/v2/heads/ixi002/mapping.npz', 'base': FILES['base'][0]}
    for name, path in changes.items():
        _rewrite(science / path, b'built here')
        candidate = catalog.discover(science, only={name})[0]
        assert candidate.manifest is None and candidate.problems
        assert dp.PackageIdentities().from_root(science, name).content_sha256 == _expected(science, FILES[name])


# --- Absent or refused -----------------------------------------------------------------------------------------------

def test_the_nominal_table_may_be_absent_and_nothing_else(science: Path, tmp_path: Path) -> None:
    identities = dp.PackageIdentities()
    empty = tmp_path / 'empty'
    empty.mkdir()
    assert identities.from_root(empty, dp.NOMINAL_TABLE) is None
    assert identities.from_store(empty, dp.NOMINAL_TABLE) is None
    assert identities.from_root(tmp_path / 'nowhere', dp.NOMINAL_TABLE) is None
    # The other packages are named because a request needs them.
    _refused(lambda: identities.from_root(empty, 'base'), '数据包 base 不完整：缺少 data/manifest.json', (BUNDLE,))
    _refused(lambda: identities.from_root(empty, dp.scenario_table(SCENARIO)),
             f'数据包 scalp-node-table-{SCENARIO} 不完整：缺少 {SCENARIO_POINTER}', (SCENARIO_POINTER,))
    six = tuple(f'results/v2/heads/ixi002/{file}' for file in catalog.HEAD_FILES)
    _refused(lambda: identities.from_root(empty, 'head-ixi002'), '数据包 head-ixi002 不完整：缺少 ' + '、'.join(six), six)
    for name in ('base', dp.scenario_table(SCENARIO), 'head-ixi002'):
        assert _refused(lambda: identities.from_store(empty, name), f'数据包 {name} 尚未安装').package == name
    # The pointer alone is the nominal table's absence: without it the table is absent whatever else is there, and
    # with it the table is whole or refused.
    (science / NOMINAL_POINTER).rename(science / 'pointer')
    assert identities.from_root(science, dp.NOMINAL_TABLE) is None
    (science / 'pointer').rename(science / NOMINAL_POINTER)
    rows = FILES['scalp-node-table'][3]
    (science / rows).unlink()
    _refused(lambda: identities.from_root(science, dp.NOMINAL_TABLE), f'数据包 scalp-node-table 不完整：缺少 {rows}', (rows,))


@pytest.mark.parametrize('name', NAMES)
def test_a_missing_file_is_refused_by_a_root_and_by_the_store(science: Path, tmp_path: Path, name: str) -> None:
    whole = dp.PackageIdentities().from_root(science, name).content_sha256
    directory = _install(science, tmp_path / 'store', name)
    for path in FILES[name]:
        if (name, path) == ('scalp-node-table', NOMINAL_POINTER):
            continue  # its absence is the table's (the test above)
        data = (science / path).read_bytes()
        (science / path).unlink()
        identities = dp.PackageIdentities()
        if path.endswith('/stages.json'):
            # The catalog's rule: a head has its stages.json or none, and is another package without it.
            nine = [other for other in FILES[name] if other != path]
            assert identities.from_root(science, name).content_sha256 == _expected(science, nine) != whole
        else:
            _refused(lambda: identities.from_root(science, name), f'数据包 {name} 不完整：缺少 {path}', (path,))
        _write(science, path, data)
        assert identities.from_root(science, name).content_sha256 == whole  # a refusal is not remembered

        # The store holds what its manifest lists, stages.json too.
        (directory / path).unlink()
        _refused(lambda: identities.from_store(tmp_path / 'store', name),
                 f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: {path}: missing'
                 f'；可运行 eeglayoutlab data verify {name} 查看')
        _write(directory, path, data)
        assert identities.from_store(tmp_path / 'store', name).content_sha256 == whole


def test_two_missing_files_of_a_head_are_told_together(science: Path) -> None:
    for file in ('scalp.npz', 'table.json'):
        (science / 'results/v2/heads/ixi002' / file).unlink()
    missing = ('results/v2/heads/ixi002/scalp.npz', 'results/v2/heads/ixi002/table.json')
    _refused(lambda: dp.from_root(science, 'head-ixi002'), '数据包 head-ixi002 不完整：缺少 ' + '、'.join(missing), missing)


def test_what_a_root_cannot_be_identified_from(science: Path) -> None:
    identities = dp.PackageIdentities()
    rows = science / FILES['scalp-node-table'][3]
    data = rows.read_bytes()
    rows.unlink()
    rows.symlink_to(science / FILES['scalp-node-table'][2])
    _refused(lambda: identities.from_root(science, 'scalp-node-table'),
             f'数据包 scalp-node-table 无法识别：{FILES["scalp-node-table"][3]} is missing or not a regular file')
    rows.unlink()
    rows.write_bytes(data)
    for text, line in (('{"manifest_path": "results/v2/x/list.json"}', f'{NOMINAL_POINTER} names no table manifest'),
                       ('{"manifest_path": "../manifest.json"}', "unsafe path '../manifest.json'"),
                       ('{"manifest_path": "src/manifest.json"}',
                        'src/manifest.json is outside data/external/ and results/v2/'),
                       ('[]', f'{NOMINAL_POINTER} names no table manifest')):
        _rewrite(science / NOMINAL_POINTER, text.encode())
        _refused(lambda: identities.from_root(science, 'scalp-node-table'), f'数据包 scalp-node-table 无法识别：{line}')
    _rewrite(science / NOMINAL_POINTER, b'{')
    assert str(_refused_any(lambda: identities.from_root(science, 'scalp-node-table'))).startswith(
        f'数据包 scalp-node-table 无法识别：{NOMINAL_POINTER}: ')
    # The bundle's list: another schema, and shapes the catalog does not read to the end.
    bundle = json.loads((science / BUNDLE).read_text())
    _rewrite(science / BUNDLE, json.dumps({**bundle, 'schema_version': 'other/1'}).encode())
    _refused(lambda: identities.from_root(science, 'base'),
             '数据包 base 无法识别：data/manifest.json is not an eeglayoutlab-data-bundle/1 manifest')
    for value in ([], None, {'schema_version': bundle['schema_version']},
                  {**bundle, 'files': 3}, {**bundle, 'files': ['x']}, {**bundle, 'files': [{'size_bytes': 1}]}):
        _rewrite(science / BUNDLE, json.dumps(value).encode())
        _refused(lambda: identities.from_root(science, 'base'), '数据包 base 无法识别：data/manifest.json 的格式无效')
    _rewrite(science / BUNDLE, json.dumps({**bundle, 'files': [{'path': 'configs/x.json'}]}).encode())
    _refused(lambda: identities.from_root(science, 'base'),
             '数据包 base 无法识别：configs/x.json is outside data/external/ and results/v2/')
    # A file that cannot be read.
    if os.geteuid() != 0:
        _rewrite(science / BUNDLE, json.dumps(bundle).encode())
        mesh = science / FILES['base'][0]
        mesh.chmod(0)
        try:
            _refused(lambda: identities.from_root(science, 'base'),
                     f'数据包 base 无法读取：{os.path.realpath(mesh)}: Permission denied')
        finally:
            mesh.chmod(0o644)
        assert identities.from_root(science, 'base').content_sha256 == _expected(science, FILES['base'])


def _refused_any(call) -> dp.DataPackageError:
    with pytest.raises(dp.DataPackageError) as caught:
        call()
    return caught.value


@pytest.mark.parametrize('name', NAMES)
def test_one_changed_byte_is_another_digest_in_a_root_and_a_refusal_in_the_store(
        science: Path, tmp_path: Path, name: str) -> None:
    identities = dp.PackageIdentities()
    whole = identities.from_root(science, name).content_sha256
    directory = _install(science, tmp_path / 'store', name)
    assert identities.from_store(tmp_path / 'store', name).content_sha256 == whole
    seen = {whole}
    for path in FILES[name]:
        data = (science / path).read_bytes()
        _rewrite(science / path, _flipped(data))
        changed = identities.from_root(science, name).content_sha256
        assert changed == _expected(science, FILES[name]) and changed not in seen
        seen.add(changed)
        _rewrite(science / path, data)
        assert identities.from_root(science, name).content_sha256 == whole

        _rewrite(directory / path, _flipped(data))
        _refused(lambda: identities.from_store(tmp_path / 'store', name),
                 f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: {path}: SHA-256 differs from the manifest'
                 f'；可运行 eeglayoutlab data verify {name} 查看')
        _rewrite(directory / path, data)
        assert identities.from_store(tmp_path / 'store', name).content_sha256 == whole
    assert len(seen) == len(FILES[name]) + 1


def test_what_the_store_refuses(science: Path, tmp_path: Path) -> None:
    name = 'head-ixi002'
    data_dir = tmp_path / 'store'
    directory = _install(science, data_dir, name)
    identities = dp.PackageIdentities()
    whole = identities.from_store(data_dir, name).content_sha256
    verify = f'；可运行 eeglayoutlab data verify {name} 查看'

    # A file the manifest does not list, a link among them.
    extra = directory / 'results/v2/heads/ixi002/extra.npy'
    extra.write_bytes(b'x')
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: results/v2/heads/ixi002/extra.npy: not in the manifest' + verify)
    extra.unlink()
    extra.symlink_to(directory / FILES[name][0])
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: results/v2/heads/ixi002/extra.npy: not in the manifest' + verify)
    extra.unlink()
    assert identities.from_store(data_dir, name).content_sha256 == whole

    # Another size, and several problems at once.
    scalp = directory / FILES[name][1]
    data = scalp.read_bytes()
    _rewrite(scalp, data + b'!')
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: {FILES[name][1]}: size {len(data) + 1}, '
             f'manifest {len(data)}' + verify)
    extra.write_bytes(b'x')
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: {FILES[name][1]}: size {len(data) + 1}, '
             f'manifest {len(data)}（共 2 项）' + verify)
    extra.unlink()
    _rewrite(scalp, data)

    # A manifest that cannot be read, or that is another package's.
    manifest = directory / 'manifest.json'
    text = manifest.read_text()
    _rewrite(manifest, b'{')
    assert str(_refused_any(lambda: identities.from_store(data_dir, name))).startswith(
        f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: manifest: manifest is not JSON')
    _rewrite(manifest, text.replace('"1.0.0"', '"1.0.1"').encode())
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: directory holds {name}-1.0.1' + verify)
    _rewrite(manifest, text.encode())
    assert identities.from_store(data_dir, name).content_sha256 == whole

    # Two versions (the store installs one; a copy made by hand is not chosen between).
    (directory.parent / '1.1.0').mkdir()
    _refused(lambda: identities.from_store(data_dir, name), f'数据包 {name} 安装了多个版本（1.0.0、1.1.0），只能保留一个')
    (directory.parent / '1.1.0').rmdir()
    assert identities.from_store(data_dir, name).content_sha256 == whole
    # A package's directory without a version is no installation.
    _refused(lambda: identities.from_store(data_dir, 'base'), '数据包 base 尚未安装')
    (data_dir / 'packages/base').mkdir()
    _refused(lambda: identities.from_store(data_dir, 'base'), '数据包 base 尚未安装')
    (data_dir / 'packages/scalp-node-table').mkdir()
    assert identities.from_store(data_dir, 'scalp-node-table') is None


# --- The memo --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('name', NAMES)
def test_an_unchanged_package_is_given_again_without_opening_a_file(science: Path, tmp_path: Path, hashed: list,
                                                                    name: str) -> None:
    data_dir = tmp_path / 'store'
    directory = _install(science, data_dir, name)
    identities = dp.PackageIdentities()
    files = [Path(path).name for path in FILES[name]]

    with opened(science) as read:
        first = identities.from_root(science, name)
    assert set(FILES[name]) <= set(read) and sorted(hashed) == sorted(files)  # the listening hears a first reading
    del hashed[:]
    with opened(tmp_path) as read:
        for _ in range(3):
            assert identities.from_root(science, name) is first
    assert read == [] and hashed == []

    with opened(directory) as read:
        installed = identities.from_store(data_dir, name)
    assert {'manifest.json', *FILES[name]} <= set(read) and sorted(hashed) == sorted(files)
    del hashed[:]
    with opened(tmp_path) as read:
        for _ in range(3):
            assert identities.from_store(data_dir, name) is installed
    assert read == [] and hashed == []
    # Each memo is its own: another object reads again.
    assert dp.PackageIdentities().from_root(science, name) == first and sorted(hashed) == sorted(files)


@pytest.mark.parametrize('name', NAMES)
def test_a_touched_file_is_read_again_and_gives_the_same_digest(science: Path, tmp_path: Path, hashed: list,
                                                                name: str) -> None:
    data_dir = tmp_path / 'store'
    directory = _install(science, data_dir, name)
    identities = dp.PackageIdentities()
    first, installed = identities.from_root(science, name), identities.from_store(data_dir, name)
    for path in FILES[name]:
        del hashed[:]
        _touch(science / path)
        again = identities.from_root(science, name)
        assert Path(path).name in hashed and again == first and again is not first
        del hashed[:]
        assert identities.from_root(science, name) is again and hashed == []
        first = again

        _touch(directory / path)
        again = identities.from_store(data_dir, name)
        assert Path(path).name in hashed and again == installed and again is not installed
        del hashed[:]
        assert identities.from_store(data_dir, name) is again and hashed == []
        installed = again
    # The installed manifest is one of the store's files.
    _touch(directory / 'manifest.json')
    assert identities.from_store(data_dir, name) is not installed and hashed


def test_other_bytes_under_the_old_modification_time_are_seen(science: Path, tmp_path: Path) -> None:
    """The stamp holds the change time, which no program sets: a file rewritten with the same length and its
    modification time put back is still another file."""
    name = 'scalp-node-table'
    data_dir = tmp_path / 'store'
    directory = _install(science, data_dir, name)
    identities = dp.PackageIdentities()
    whole = identities.from_root(science, name).content_sha256
    assert identities.from_store(data_dir, name).content_sha256 == whole
    index = FILES[name][2]
    for base in (science, directory):
        path = base / index
        before, data = path.stat(), path.read_bytes()
        path.chmod(0o644)
        for _ in range(400):  # until the clock has moved, whatever its step
            path.write_bytes(_flipped(data))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            after = path.stat()
            if after.st_ctime_ns != before.st_ctime_ns:
                break
            time.sleep(0.005)
        assert (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) == \
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
    assert identities.from_root(science, name).content_sha256 == _expected(science, FILES[name]) != whole
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: {index}: SHA-256 differs from the manifest'
             f'；可运行 eeglayoutlab data verify {name} 查看')


def test_the_files_that_decide_the_set_are_watched(science: Path, hashed: list) -> None:
    identities = dp.PackageIdentities()
    # The bundle's list is no file of ``base``, and decides which are.
    base = identities.from_root(science, 'base')
    bundle = json.loads((science / BUNDLE).read_text())
    extra = 'data/external/m2m_ernie/extra.bin'
    _write(science, extra, b'more')
    assert identities.from_root(science, 'base') is base  # a file the list does not name is not the package's
    _rewrite(science / BUNDLE, json.dumps({**bundle, 'files': [*bundle['files'], {'path': extra}]}).encode())
    longer = identities.from_root(science, 'base')
    assert longer.content_sha256 == _expected(science, [*FILES['base'], extra]) != base.content_sha256
    _rewrite(science / BUNDLE, json.dumps(bundle).encode())
    assert identities.from_root(science, 'base') == base
    del hashed[:]
    _touch(science / BUNDLE)
    assert identities.from_root(science, 'base') == base and len(hashed) == 3

    # A list that is a link is watched where it leads.
    kept = science.parent / 'kept/bundle.json'
    kept.parent.mkdir()
    (science / BUNDLE).rename(kept)
    (science / BUNDLE).symlink_to(kept)
    linked = identities.from_root(science, 'base')
    assert linked == base and identities.from_root(science, 'base') is linked
    _rewrite(kept, json.dumps({**bundle, 'files': bundle['files'][:2]}).encode())
    assert identities.from_root(science, 'base').content_sha256 == _expected(science, FILES['base'][:2])

    # A head has its stages.json or none.
    head = identities.from_root(science, 'head-ixi002')
    stages = science / 'results/v2/heads/ixi002/stages.json'
    stages.unlink()
    without = identities.from_root(science, 'head-ixi002')
    assert len(without.files) == 9 and without.content_sha256 != head.content_sha256
    assert identities.from_root(science, 'head-ixi002') is without
    stages.write_bytes(b'{}')
    assert identities.from_root(science, 'head-ixi002') == head

    # A pointer that names another table.
    table = identities.from_root(science, 'scalp-node-table')
    _table(science, NOMINAL_POINTER, 'results/v2/scalp_node_table/second', b'2')
    other = identities.from_root(science, 'scalp-node-table')
    second = [NOMINAL_POINTER, *(f'results/v2/scalp_node_table/second/{file}' for file in ('manifest.json', 'index.npz',
                                                                                             'rows.npy'))]
    assert [entry.path for entry in other.files] == second
    assert other.content_sha256 == _expected(science, second) != table.content_sha256

    # A table that appears where there was none: an absence is not remembered.
    (science / NOMINAL_POINTER).unlink()
    assert identities.from_root(science, 'scalp-node-table') is None
    _table(science, NOMINAL_POINTER, 'results/v2/scalp_node_table/nominal', b'n')
    assert identities.from_root(science, 'scalp-node-table') == table


def test_the_store_sees_a_file_that_is_added_and_a_package_that_is_replaced(science: Path, tmp_path: Path,
                                                                            hashed: list) -> None:
    name = 'scalp-node-table'
    data_dir = tmp_path / 'store'
    directory = _install(science, data_dir, name)
    identities = dp.PackageIdentities()
    installed = identities.from_store(data_dir, name)
    extra = directory / 'results/v2/scalp_node_table/nominal/note.txt'
    extra.write_bytes(b'')
    assert str(_refused_any(lambda: identities.from_store(data_dir, name))).startswith(
        f'数据包 {name} 的已安装文件与其清单不符：{name}-1.0.0: results/v2/scalp_node_table/nominal/note.txt: not in')
    extra.unlink()
    assert identities.from_store(data_dir, name) == installed
    # Removed and installed again under another label, with other bytes.
    stores.Store(data_dir).remove(name)
    assert identities.from_store(data_dir, name) is None
    _table(science, NOMINAL_POINTER, 'results/v2/scalp_node_table/second', b'2')
    _install(science, data_dir, name, '1.2.0')
    again = identities.from_store(data_dir, name)
    assert again.content_sha256 == dp.PackageIdentities().from_root(science, name).content_sha256 != installed.content_sha256
    assert again.directory.endswith('/packages/scalp-node-table/1.2.0')


def test_a_file_that_changes_while_it_is_read_is_refused(science: Path, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    name = 'scalp-node-table'
    data_dir = tmp_path / 'store'
    directory = _install(science, data_dir, name)
    rows = FILES[name][3]
    plain = manifests.sha256_file
    armed = [True]

    def written_meanwhile(path):
        result = plain(path)
        if armed[0] and Path(path).name == 'rows.npy':
            _rewrite(Path(path), _flipped(Path(path).read_bytes()))
        return result

    monkeypatch.setattr(dp, 'sha256_file', written_meanwhile)
    monkeypatch.setattr(stores, 'sha256_file', written_meanwhile)
    identities = dp.PackageIdentities()
    _refused(lambda: identities.from_root(science, name), f'数据包 {name} 的文件正在变化：{rows}')
    _refused(lambda: identities.from_store(data_dir, name),
             f'数据包 {name} 的文件正在变化：{os.path.realpath(directory)}')
    armed[0] = False
    # Nothing was remembered of either: the root is read as it is now, and the store's copy no longer matches.
    assert identities.from_root(science, name).content_sha256 == _expected(science, FILES[name])
    assert 'SHA-256 differs from the manifest' in str(_refused_any(lambda: identities.from_store(data_dir, name)))

    # The file that decides the set, changed while the files it names are read.
    bundle = science / BUNDLE

    def list_written_meanwhile(path):
        _touch(bundle)
        return plain(path)

    monkeypatch.setattr(dp, 'sha256_file', list_written_meanwhile)
    _refused(lambda: identities.from_root(science, 'base'), '数据包 base 的文件正在变化：data/manifest.json')


@pytest.mark.parametrize('form', ['root', 'store'])
def test_two_threads_that_ask_at_once_read_once(science: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                form: str) -> None:
    name = 'head-ixi002'
    data_dir = tmp_path / 'store'
    _install(science, data_dir, name)
    plain = manifests.sha256_file
    read: list[str] = []

    def slow(path):
        read.append(Path(path).name)
        time.sleep(0.02)
        return plain(path)

    monkeypatch.setattr(dp, 'sha256_file', slow)
    monkeypatch.setattr(stores, 'sha256_file', slow)
    identities = dp.PackageIdentities()
    start = threading.Barrier(4)
    answers: list = []

    def ask() -> None:
        start.wait()
        answers.append(identities.from_root(science, name) if form == 'root' else identities.from_store(data_dir, name))

    threads = [threading.Thread(target=ask) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(answers) == 4 and all(answer is answers[0] for answer in answers)
    assert len(read) == 10 and answers[0].content_sha256 == _expected(science, FILES[name])


def test_the_process_has_one_memo(science: Path, tmp_path: Path, hashed: list) -> None:
    _install(science, tmp_path / 'store', 'base')
    first = dp.from_root(science, 'base')
    assert dp.IDENTITIES.from_root(science, 'base') is first and dp.from_root(science, 'base') is first
    installed = dp.from_store(tmp_path / 'store', 'base')
    assert dp.IDENTITIES.from_store(tmp_path / 'store', 'base') is installed and len(hashed) == 6
    assert installed.content_sha256 == first.content_sha256 and installed is not first


# --- The real packages -----------------------------------------------------------------------------------------------

REAL = ('base', 'scalp-node-table', 'head-ixi002', 'scalp-node-table-skull_x2')
PUBLISHED = pytest.mark.skipif(
    not all((SCRATCH / path).is_file() for path in (
        BUNDLE, 'results/v2/current_multiregion_bank.json', NOMINAL_POINTER, SCENARIO_POINTER,
        'results/v2/heads/ixi002/table.json')),
    reason="needs the QA scratch root's base bundle, tables and the ixi002 package")


@pytest.mark.data_bundle
@PUBLISHED
def test_the_packages_of_the_scratch_root_have_their_published_digests(hashed: list) -> None:
    index = {entry['name']: entry for entry in json.loads((REPOSITORY / 'data/packages.json').read_text())['packages']}
    identities = dp.PackageIdentities()
    for name in REAL:
        found = identities.from_root(SCRATCH, name)
        assert found.content_sha256 == index[name]['content_sha256'], name
        assert sum(entry.size for entry in found.files) == index[name]['total_size']
        assert len(found.files) == {'base': 21, 'head-ixi002': 10}.get(name, 4)
    del hashed[:]
    with opened(SCRATCH) as read:
        again = [identities.from_root(SCRATCH, name).content_sha256 for name in REAL]
    assert again == [index[name]['content_sha256'] for name in REAL] and read == [] and hashed == []
