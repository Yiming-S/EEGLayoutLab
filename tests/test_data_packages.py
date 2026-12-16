"""Data packages (src/eeglayoutlab/data): manifests, catalog, archives, install, verify and remove."""
from __future__ import annotations

import errno
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tarfile

import pytest

from eeglayoutlab.data import catalog
from eeglayoutlab.data import cli as data_cli
from eeglayoutlab.data import compose
from eeglayoutlab.data.archive import archive_size, extract_archive, write_archive
from eeglayoutlab.data.manifest import PackageError, accepts, loads, parse, relative_path
from eeglayoutlab.data.store import Store, data_dir, read_source
from service.installed_support import fake_prefix, needs_non_root, read_only, root_resource, tree_state
from worker_files import resources_link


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


def _head(root: Path, head_id: str, dataset: dict, home: bool = False) -> None:
    base = f'results/v2/heads/{head_id}'
    files = {name: _write(root, f'{base}/{name}', f'{head_id}:{name}'.encode() * 50)
             for name in ('scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz')}
    package = {'schema': 'head-package/1', 'head_id': head_id, 'dataset': dataset, 'files': files}
    if home:
        package['inputs'] = {'ernie_m2m': '/Users/someone/data/m2m_ernie'}
    _write(root, f'{base}/package.json', json.dumps(package).encode())
    _write(root, f'{base}/stages.json', b'{}')
    _table(root, f'{base}/table.json', f'results/v2/heads/{head_id}/scalp_node_table/t', head_id.encode())


@pytest.fixture
def science(tmp_path: Path) -> Path:
    root = tmp_path / 'science'
    records = []
    for path, data in (('data/external/m2m_ernie/ernie.msh', b'mesh' * 1000), ('data/SOURCES.md', b'# Sources\n'),
                       ('results/v2/current_multiregion_bank.json', b'{"bank": 1}')):
        records.append({'path': path, 'size_bytes': len(data), 'sha256': _write(root, path, data)})
    _write(root, 'data/manifest.json', json.dumps({
        'schema_version': 'eeglayoutlab-data-bundle/1', 'bundle_id': 'test-bundle', 'files': records}).encode())
    _table(root, 'results/v2/current_scalp_node_table.json', 'results/v2/scalp_node_table/nominal', b'n')
    _table(root, 'results/v2/scalp_node_table_scenarios/skull_x2/current.json',
           'results/v2/scalp_node_table_scenarios/skull_x2/table', b's')
    _head(root, 'ixi002', {'name': 'IXI', 'subject': 'IXI002', 'license': 'CC BY-SA 3.0'}, home=True)
    _head(root, 'ernie_xh', {'name': 'SimNIBS example dataset v4.1', 'subject': 'ernie'})
    _write(root, 'results/v2/heads/ixi014/stages.json', b'{}')
    return root


def _by_name(science: Path, **kwargs) -> dict[str, catalog.Candidate]:
    return {c.name: c for c in catalog.discover(science, **kwargs)}


def test_catalog_finds_complete_packages_and_reports_the_rest(science: Path) -> None:
    found = _by_name(science)
    assert sorted(found) == ['base', 'head-ernie_xh', 'head-ixi002', 'head-ixi014', 'scalp-node-table',
                             'scalp-node-table-skull_x2']
    assert found['head-ixi014'].manifest is None
    assert 'incomplete head package' in found['head-ixi014'].problems[0]
    base = found['base'].manifest
    assert [entry.path for entry in base.files][1] == 'data/SOURCES.md'
    head = found['head-ixi002'].manifest
    assert head.requires == ('base',)
    assert [entry.path.rsplit('/', 1)[-1] for entry in head.files] == [
        'package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz', 'table.json', 'stages.json',
        'manifest.json', 'index.npz', 'rows.npy']
    assert {item['license'] for item in head.licenses} == {'CC-BY-SA-3.0', 'CC-BY-NC-4.0'}
    assert any('Open question' in note for note in head.notes)
    assert found['head-ixi002'].home_paths == ['results/v2/heads/ixi002/package.json (1)']
    assert found['head-ernie_xh'].home_paths == []
    assert found['scalp-node-table-skull_x2'].manifest.requires == ('base', 'scalp-node-table')


def test_catalog_refuses_files_that_differ_from_what_their_package_records(science: Path) -> None:
    _write(science, 'results/v2/heads/ixi002/mapping.npz', b'changed')
    _write(science, 'results/v2/scalp_node_table/nominal/manifest.json', b'{"table": "other"}')
    found = _by_name(science, only={'head-ixi002', 'scalp-node-table'})
    assert 'differs from the SHA-256 its package records' in found['head-ixi002'].problems[0]
    assert 'does not match the SHA-256' in found['scalp-node-table'].problems[0]


def test_the_files_of_a_package_are_one_rule(science: Path) -> None:
    """``package_files`` and ``hash_files`` are what the builders of ``discover`` list and hash (phase 4 plan, slice 9:
    the service identifies a root's packages with them), and a package name is read back to its kind."""
    found = _by_name(science)
    complete = {name: candidate.manifest for name, candidate in found.items() if candidate.manifest is not None}
    assert sorted(complete) == ['base', 'head-ernie_xh', 'head-ixi002', 'scalp-node-table', 'scalp-node-table-skull_x2']
    for name, manifest in complete.items():
        paths = catalog.package_files(science, name)
        assert paths == [entry.path for entry in manifest.files]
        assert catalog.hash_files(science, paths) == manifest.files
        assert catalog.parse_name(name)[0] == manifest.kind
    assert catalog.package_files(science, 'head-ixi002') == [
        *(f'results/v2/heads/ixi002/{name}' for name in (*catalog.HEAD_FILES, 'stages.json')),
        *(f'results/v2/heads/ixi002/scalp_node_table/t/{name}' for name in ('manifest.json', 'index.npz', 'rows.npy'))]
    assert catalog.package_files(science, 'scalp-node-table') == [
        'results/v2/current_scalp_node_table.json',
        *(f'results/v2/scalp_node_table/nominal/{name}' for name in ('manifest.json', 'index.npz', 'rows.npy'))]
    assert catalog.package_files(science, 'base')[1] == 'data/SOURCES.md' and len(catalog.package_files(science, 'base')) == 3

    # The names, and the files that decide which files a package has.
    assert (catalog.scenario_name('skull_x2'), catalog.head_name('ixi002')) == ('scalp-node-table-skull_x2', 'head-ixi002')
    assert catalog.parse_name('base') == ('base', None) and catalog.parse_name('scalp-node-table') == ('scalp-node-table', None)
    assert catalog.parse_name('scalp-node-table-skull_x0.5') == ('conductivity-scenario-table', 'skull_x0.5')
    assert catalog.parse_name('head-ernie_xh') == ('head', 'ernie_xh')
    for bad in ('', 'Base', 'base\n', 'head-', 'head-IXI002', 'head-ixi002\n', 'head-ixi.002', 'scalp-node-table-',
                'scalp-node-table-a-b', 'scalp-node-tables', 'other', None, 3):
        with pytest.raises(PackageError, match='is not the name of a data package'):
            catalog.parse_name(bad)
    assert catalog.defining_files('base') == ['data/manifest.json']
    assert catalog.defining_files('scalp-node-table') == ['results/v2/current_scalp_node_table.json']
    assert catalog.defining_files('scalp-node-table-skull_x2') == [
        'results/v2/scalp_node_table_scenarios/skull_x2/current.json']
    assert catalog.defining_files('head-ixi002') == ['results/v2/heads/ixi002/table.json',
                                                     'results/v2/heads/ixi002/stages.json']
    # While those files are what they were, the set is: a head without its stages.json is nine files.
    (science / 'results/v2/heads/ixi002/stages.json').unlink()
    assert len(catalog.package_files(science, 'head-ixi002')) == 9

    # hash_files takes the function that hashes, and gives each file to it once.
    asked = []
    entries = catalog.hash_files(science, catalog.package_files(science, 'scalp-node-table'),
                                 digest=lambda path: (asked.append(path.name), ('0' * 64, 7))[1])
    assert asked == ['current_scalp_node_table.json', 'manifest.json', 'index.npz', 'rows.npy']
    assert {(entry.sha256, entry.size) for entry in entries} == {('0' * 64, 7)}


def test_a_file_that_is_not_there_is_named_and_the_messages_are_what_they_were(science: Path) -> None:
    """``MissingFile`` is a ``PackageError`` with the paths; ``discover`` reports each with the text it always had."""
    assert _by_name(science)['head-ixi014'].problems == [
        'incomplete head package: no package.json, scalp.npz, admissibility.npz, sources.npz, mapping.npz, table.json']
    with pytest.raises(catalog.MissingFile) as caught:
        catalog.package_files(science, 'head-ixi014')
    assert caught.value.paths == tuple(f'results/v2/heads/ixi014/{name}' for name in catalog.HEAD_FILES)
    assert isinstance(caught.value, PackageError)

    pointer = 'results/v2/scalp_node_table_scenarios/skull_x2/current.json'
    (science / pointer).unlink()
    rows = 'results/v2/scalp_node_table/nominal/rows.npy'
    (science / rows).unlink()
    index = science / 'results/v2/heads/ixi002/scalp_node_table/t/index.npz'
    index.unlink()
    index.symlink_to(science / 'results/v2/heads/ixi002/mapping.npz')
    found = _by_name(science, only={'scalp-node-table-skull_x2', 'scalp-node-table', 'head-ixi002'})
    assert found['scalp-node-table-skull_x2'].problems == [
        f"{pointer}: [Errno 2] No such file or directory: '{science / pointer}'"]
    assert found['scalp-node-table'].problems == [f'{rows} is missing or not a regular file']
    assert found['head-ixi002'].problems == [
        'results/v2/heads/ixi002/scalp_node_table/t/index.npz is missing or not a regular file']
    with pytest.raises(catalog.MissingFile) as caught:
        catalog.package_files(science, 'scalp-node-table-skull_x2')
    assert caught.value.paths == (pointer,)
    with pytest.raises(catalog.MissingFile) as caught:
        catalog.hash_files(science, catalog.package_files(science, 'scalp-node-table'))
    assert caught.value.paths == (rows,)
    # A link is there, and is refused: not a missing file.
    with pytest.raises(PackageError) as caught:
        catalog.hash_files(science, catalog.package_files(science, 'head-ixi002'))
    assert not isinstance(caught.value, catalog.MissingFile)


def test_manifest_round_trip_and_validation(science: Path) -> None:
    manifest = _by_name(science, only={'head-ixi002'})['head-ixi002'].manifest
    assert loads(manifest.dumps()) == manifest
    value = json.loads(manifest.dumps())
    for change in ({'total_size': 1}, {'schema': 'other'}, {'name': 'Head'}, {'version': '1.0'},
                   {'archive': {'name': 'other.tar', 'size': 1, 'sha256': '0' * 64}}):
        with pytest.raises(PackageError):
            parse({**value, **change})
    tampered = json.loads(manifest.dumps())
    tampered['files'][0]['sha256'] = '0' * 64
    with pytest.raises(PackageError, match='content_sha256'):
        parse(tampered)
    for bad in ('../results/v2/x', '/results/v2/x', 'results/v2/../x', 'results/v2//x', 'src/x.py', 'C:/x',
                'results\\v2\\x'):
        with pytest.raises(PackageError):
            relative_path(bad)
    assert accepts('>=0.2.0,<1.0.0', '0.2.0') and not accepts('>=0.2.0,<1.0.0', '1.0.0')
    assert accepts('>=0.2.0,<2.0.0', '1.9.9') and not accepts('>=0.2.0,<2.0.0', '2.0.0')
    assert accepts('==1.2.3', '1.2.3') and not accepts('>0.2.0', '0.2.0')


def test_archive_is_deterministic_and_its_size_is_known_in_advance(science: Path, tmp_path: Path) -> None:
    manifest = _by_name(science, only={'base'})['base'].manifest
    first = write_archive(science, manifest, tmp_path / 'a.tar')
    second = write_archive(science, manifest, tmp_path / 'b.tar')
    assert first == second
    assert first[0] == archive_size(manifest) == (tmp_path / 'a.tar').stat().st_size


def test_archive_refuses_a_file_that_changed_since_hashing(science: Path, tmp_path: Path) -> None:
    manifest = _by_name(science, only={'base'})['base'].manifest
    _write(science, 'data/SOURCES.md', b'# Sources!\n')
    with pytest.raises(PackageError, match='no longer matches'):
        write_archive(science, manifest, tmp_path / 'a.tar')
    assert not list(tmp_path.glob('a.tar*'))


def _publish(science: Path, out: Path, name: str) -> Path:
    assert data_cli.main(['data', 'build', '--root', str(science), '--out', str(out), '--only', name,
                          '--archive', name]) == 0
    return out / f'{name}-1.0.0.json'


def test_install_verify_and_remove(science: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    published = _publish(science, tmp_path / 'out', 'head-ixi002')
    store_dir = tmp_path / 'store'
    store = Store(store_dir)
    installed, written = store.install(read_source(str(published)))
    assert written and installed.path == store_dir / 'packages/head-ixi002/1.0.0'
    assert (installed.path / 'results/v2/heads/ixi002/mapping.npz').read_bytes() == \
        (science / 'results/v2/heads/ixi002/mapping.npz').read_bytes()
    assert store.verify() == {'head-ixi002-1.0.0': []}
    assert store.install(read_source(str(published)))[1] is False
    assert not [p for p in (store_dir / 'packages').iterdir() if p.name.startswith('.')]

    assert data_cli.main(['data', '--data-dir', str(store_dir), 'list']) == 0
    assert 'head-ixi002  1.0.0  head' in capsys.readouterr().out
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'verify']) == 0

    # Installed files are read-only. A corrupted copy, an unlisted file and a missing file are each reported, and
    # verify exits 1.
    target = installed.path / 'results/v2/heads/ixi002/sources.npz'
    assert not stat.S_IMODE(target.stat().st_mode) & 0o222
    target.chmod(0o644)
    data = bytearray(target.read_bytes())
    data[3] ^= 1
    target.write_bytes(bytes(data))
    (installed.path / 'results/v2/heads/ixi002/extra.npy').write_bytes(b'x')
    (installed.path / 'results/v2/heads/ixi002/stages.json').unlink()
    problems = store.verify(['head-ixi002'])['head-ixi002-1.0.0']
    assert problems == ['results/v2/heads/ixi002/sources.npz: SHA-256 differs from the manifest',
                        'results/v2/heads/ixi002/stages.json: missing',
                        'results/v2/heads/ixi002/extra.npy: not in the manifest']
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'verify', 'head-ixi002']) == 1
    assert store.verify(['base']) == {'base': ['not installed']}

    store.remove('head-ixi002')
    assert store.installed() == [] and not (store_dir / 'packages/head-ixi002').exists()
    with pytest.raises(PackageError, match='not installed'):
        store.remove('head-ixi002')
    # Plan 0007, S4: a package that is not installed is refused before anything is done (exit 2, not 1).
    capsys.readouterr()
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'remove', 'head-ixi002']) == 2
    assert capsys.readouterr().err == 'eeglayoutlab data: head-ixi002 is not installed\n'


def test_install_from_a_file_address_and_from_a_root(science: Path, tmp_path: Path) -> None:
    published = _publish(science, tmp_path / 'out', 'base')
    store = Store(tmp_path / 'store')
    store.install(read_source(published.as_uri()))
    assert store.verify() == {'base-1.0.0': []}
    other = Store(tmp_path / 'store2')
    other.install(read_source(str(published)), from_root=science)
    assert other.verify() == {'base-1.0.0': []}
    with pytest.raises(PackageError, match='https:// and file://'):
        read_source('http://example.org/base-1.0.0.json')


def test_install_leaves_nothing_behind_when_the_archive_is_damaged(science: Path, tmp_path: Path) -> None:
    published = _publish(science, tmp_path / 'out', 'head-ixi002')
    archive = tmp_path / 'out/head-ixi002-1.0.0.tar'
    data = bytearray(archive.read_bytes())
    data[data.index(b'ixi002:sources.npz')] ^= 1
    archive.write_bytes(bytes(data))
    store = Store(tmp_path / 'store')
    with pytest.raises(PackageError, match='sources.npz does not match'):
        store.install(read_source(str(published)))
    assert store.installed() == []
    assert list((tmp_path / 'store/packages').iterdir()) == []


def test_install_refuses_a_code_version_the_manifest_does_not_accept(science: Path, tmp_path: Path) -> None:
    published = _publish(science, tmp_path / 'out', 'base')
    value = json.loads(published.read_text())
    value['accepts_code'] = '>=9.0.0'
    published.write_text(json.dumps(value))
    with pytest.raises(PackageError, match='needs code >=9.0.0'):
        Store(tmp_path / 'store').install(read_source(str(published)))


def _tar(members: list[tuple[tarfile.TarInfo, bytes]]) -> io.BytesIO:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.PAX_FORMAT) as tar:
        for info, data in members:
            tar.addfile(info, io.BytesIO(data) if info.isreg() else None)
    buffer.seek(0)
    return buffer


@pytest.mark.parametrize('kind', ['unlisted', 'traversal', 'symlink', 'twice'])
def test_extraction_refuses_unsafe_members(science: Path, tmp_path: Path, kind: str) -> None:
    manifest = _by_name(science, only={'base'})['base'].manifest
    members = []
    for entry in manifest.files:
        info = tarfile.TarInfo(entry.path)
        info.size = entry.size
        members.append((info, (science / entry.path).read_bytes()))
    if kind == 'twice':
        members.append(members[0])
    elif kind == 'symlink':
        link = tarfile.TarInfo(manifest.files[0].path)
        link.type, link.linkname = tarfile.SYMTYPE, '/etc/passwd'
        members[0] = (link, b'')
    else:
        info = tarfile.TarInfo('results/v2/extra.json' if kind == 'unlisted' else '../evil')
        info.size = 1
        members.insert(0, (info, b'x'))
    staging = tmp_path / 'staging'
    staging.mkdir()
    with pytest.raises(PackageError):
        extract_archive(_tar(members), manifest, staging)
    assert not (tmp_path / 'evil').exists()


def test_build_writes_the_catalog_and_the_size_report(science: Path, tmp_path: Path) -> None:
    out = tmp_path / 'out'
    assert data_cli.main(['data', 'build', '--root', str(science), '--out', str(out), '--archive', 'base']) == 0
    summary = json.loads((out / 'catalog.json').read_text())
    packages = {item['name']: item for item in summary['packages']}
    assert set(packages) == {'base', 'scalp-node-table', 'scalp-node-table-skull_x2', 'head-ixi002', 'head-ernie_xh'}
    assert packages['base']['archive_written'] and not packages['head-ixi002']['archive_written']
    assert packages['base']['archive_size'] == (out / 'base-1.0.0.tar').stat().st_size
    assert packages['head-ixi002']['home_paths'] == ['results/v2/heads/ixi002/package.json (1)']
    assert summary['not_packaged'][0]['name'] == 'head-ixi014'
    assert summary['zenodo']['fits_one_record'] is True
    assert loads((out / 'head-ixi002-1.0.0.json').read_text()).archive is None
    assert 'Zenodo accepts 50.00 GB and 100 files per record' in (out / 'report.md').read_text()
    assert str(science) not in (out / 'catalog.json').read_text()


def test_data_directory_follows_the_platform() -> None:
    assert data_dir({'EEGLAYOUTLAB_DATA_DIR': '/d'}, 'linux') == Path('/d')
    assert data_dir({'HOME': '/h'}, 'darwin') == Path('/h/Library/Application Support/EEGLayoutLab')
    assert data_dir({'HOME': '/h'}, 'linux') == Path('/h/.local/share/eeglayoutlab')
    assert data_dir({'HOME': '/h', 'XDG_DATA_HOME': '/x'}, 'linux') == Path('/x/eeglayoutlab')
    assert data_dir({'HOME': '/h', 'LOCALAPPDATA': '/l'}, 'win32') == Path('/l/EEGLayoutLab')


def _installed(science: Path, tmp_path: Path, *names: str) -> Path:
    store_dir = tmp_path / 'store'
    for name in names:
        Store(store_dir).install(read_source(str(_publish(science, tmp_path / 'out', name))))
    return store_dir


def _checkout(tmp_path: Path) -> Path:
    root = tmp_path / 'checkout'
    (root / 'configs').mkdir(parents=True)
    return root


def _files(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob('*') if not path.is_dir()}


def test_compose_links_installed_files_into_a_root(science: Path, tmp_path: Path,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    store_dir = _installed(science, tmp_path, 'base', 'head-ixi002')
    root = _checkout(tmp_path)
    _write(root, 'data/SOURCES.md', (science / 'data/SOURCES.md').read_bytes())
    command = ['data', '--data-dir', str(store_dir), 'compose', '--root', str(root)]

    # Naming the head brings in base, which it needs; the identical tracked file is left as it is.
    assert data_cli.main(command + ['head-ixi002', '--dry-run']) == 0
    assert 'Dry run' in capsys.readouterr().out and _files(root) == {'data/SOURCES.md'}
    assert data_cli.main(command + ['head-ixi002']) == 0
    out = capsys.readouterr().out
    assert 'Packages: base-1.0.0, head-ixi002-1.0.0' in out and '1 already in place' in out
    installed = Store(store_dir).find('head-ixi002')
    for entry in installed.manifest.files:
        placed, kept = root / entry.path, installed.path / entry.path
        assert os.path.samestat(placed.stat(), kept.stat())
        assert not stat.S_IMODE(placed.stat().st_mode) & 0o222
    assert not os.path.samestat((root / 'data/SOURCES.md').stat(),
                                (store_dir / 'packages/base/1.0.0/data/SOURCES.md').stat())

    # Composing again places nothing; the store is intact.
    assert data_cli.main(command) == 0
    assert '0 file(s) to place' in capsys.readouterr().out
    assert all(not problems for problems in Store(store_dir).verify().values())
    if os.geteuid() != 0:
        with pytest.raises(PermissionError):
            (root / 'results/v2/heads/ixi002/mapping.npz').write_bytes(b'changed in place')

    # Removing the package says that the root still holds links; the root keeps its files.
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'remove', 'head-ixi002']) == 0
    assert 'still hard-linked elsewhere' in capsys.readouterr().out
    assert (root / 'results/v2/heads/ixi002/mapping.npz').read_bytes() == \
        (science / 'results/v2/heads/ixi002/mapping.npz').read_bytes()


def test_compose_writes_nothing_while_a_path_conflicts(science: Path, tmp_path: Path,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    store_dir = _installed(science, tmp_path, 'base', 'head-ixi002')
    root = _checkout(tmp_path)
    _write(root, 'data/SOURCES.md', b'# Edited\n')
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    (root / 'results/v2').mkdir(parents=True)
    (root / 'results/v2/heads').symlink_to(elsewhere)
    before = _files(root)
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'compose', '--root', str(root)]) == 1
    out = capsys.readouterr().out
    assert 'Nothing was written' in out
    assert 'data/SOURCES.md: holds a different file' in out
    assert 'results/v2/heads/ixi002/package.json: results/v2/heads is a symbolic link' in out
    assert _files(root) == before and list(elsewhere.iterdir()) == []
    # A root that is no checkout, and a package that is not installed, are refused before anything is compared (exit
    # 2; plan 0007, S4).
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'compose', '--root', str(tmp_path)]) == 2
    assert 'no configs/ directory' in capsys.readouterr().err
    assert data_cli.main(['data', '--data-dir', str(store_dir), 'compose', 'head-ernie_xh', '--root', str(root)]) == 2
    assert 'not installed: head-ernie_xh' in capsys.readouterr().err


def test_compose_copies_when_a_hard_link_cannot_be_made(science: Path, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    store_dir = _installed(science, tmp_path, 'base')
    store = Store(store_dir)

    def cross_device(source: object, target: object) -> None:
        raise OSError(errno.EXDEV, 'Invalid cross-device link')

    monkeypatch.setattr(compose.os, 'link', cross_device)
    root = _checkout(tmp_path)
    outcome = compose.apply(compose.plan(store, root))
    assert (outcome.linked, outcome.copied) == (0, len(store.find('base').manifest.files))
    monkeypatch.undo()
    other = _checkout(tmp_path / 'b')
    assert compose.apply(compose.plan(store, other), copy=True).copied == outcome.copied
    for placed_root in (root, other):
        replan = compose.plan(store, placed_root)
        assert replan.place == [] and replan.conflicts == [] and len(replan.present) == outcome.copied
        placed = placed_root / 'data/external/m2m_ernie/ernie.msh'
        assert not os.path.samestat(placed.stat(), (store.find('base').path / 'data/external/m2m_ernie/ernie.msh').stat())
        assert not stat.S_IMODE(placed.stat().st_mode) & 0o222
    assert not [path for path in _files(root) if '.compose-' in path]


# --- The installed form (design 0002; phase 3 slice 2) ------------------------------------------------------------

COMPOSE = 'from eeglayoutlab.data import cli\nsys.exit(cli.main(sys.argv[1:]))\n'


def installed_refusal(root: Path) -> str:
    """What ``compose`` and ``install --compose`` say to the installed form (phase 4, slice 13, step 4)."""
    return (f'eeglayoutlab data: {os.path.realpath(root)} is the installed application, which reads its data packages '
            'where they are installed; compose places them in a checkout of EEGLayoutLab, named with --root.\n')


def test_compose_refuses_the_installed_form_and_writes_nothing(science: Path, tmp_path: Path) -> None:
    """Phase 4, slice 13, step 4: compose is a checkout's tool. In installed_support's prefix, in a fresh interpreter
    whose sys.prefix is P, compose finds the root, the package's resources, by itself (or is given it) and refuses it
    (exit 2), also with ``--dry-run``, before anything is checked or written; a checkout named with ``--root`` is
    composed as ever."""
    store_dir = _installed(science, tmp_path, 'base', 'head-ixi002')
    prefix = fake_prefix(tmp_path / 'P')
    before = tree_state(prefix.path)
    for flags in ([], ['--dry-run'], ['--root', str(prefix.root)]):
        result = prefix.run(COMPOSE, 'data', '--data-dir', str(store_dir), 'compose', *flags)
        assert (result.returncode, result.stdout, result.stderr) == (2, '', installed_refusal(prefix.root)), flags
    assert tree_state(prefix.path) == before
    assert not (prefix.site / 'data').exists() and not (prefix.path / 'data').exists()
    root = _checkout(tmp_path)
    result = prefix.run(COMPOSE, 'data', '--data-dir', str(store_dir), 'compose', '--root', str(root))
    assert result.returncode == 0, result.stderr
    assert 'Packages: base-1.0.0, head-ixi002-1.0.0' in result.stdout


@needs_non_root
def test_compose_refuses_a_read_only_root_and_writes_nothing(science: Path, tmp_path: Path,
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    store_dir = _installed(science, tmp_path, 'base')
    capsys.readouterr()
    root = _checkout(tmp_path)
    (root / 'results/v2').mkdir(parents=True)
    command = ['data', '--data-dir', str(store_dir), 'compose', '--root', str(root)]
    for blocked in (root, root / 'results/v2'):
        before = tree_state(root)
        with read_only(blocked):
            for flags in ([], ['--dry-run']):
                assert data_cli.main(command + flags) == 2
                captured = capsys.readouterr()
                assert captured.err == (f'eeglayoutlab data: {blocked} is not writable. compose places the files of '
                                        'data packages under the scientific root; use a root you can write '
                                        '(--root).\n') and captured.out == ''
        assert tree_state(root) == before
    # The installed form is refused before its root is checked for writing (phase 4, slice 13, step 4).
    prefix = fake_prefix(tmp_path / 'P')
    before = tree_state(prefix.path)
    with read_only(prefix.root):
        result = prefix.run(COMPOSE, 'data', '--data-dir', str(store_dir), 'compose')
    assert (result.returncode, result.stdout, result.stderr) == (2, '', installed_refusal(prefix.root))
    assert tree_state(prefix.path) == before


# --- Release index & install by name (phase 3 slice 8) -------------------------------------------------------------


def _build_mirror(science: Path, out: Path) -> Path:
    names = ('base', 'scalp-node-table', 'scalp-node-table-skull_x2', 'head-ernie_xh', 'head-ixi002')
    argv = ['data', 'build', '--root', str(science), '--out', str(out), '--url-base', out.as_uri()]
    for name in names:
        argv += ['--archive', name]
    assert data_cli.main(argv) == 0
    return out


def test_archive_digest_matches_write_archive_and_build_writes_packages_json(science: Path, tmp_path: Path) -> None:
    from eeglayoutlab.data.archive import archive_digest
    from eeglayoutlab.data.index import load_index

    manifest = _by_name(science, only={'base'})['base'].manifest
    streamed = archive_digest(science, manifest)
    written = write_archive(science, manifest, tmp_path / 'base.tar')
    assert streamed == written

    digest_out = tmp_path / 'digest-only'
    assert data_cli.main(['data', 'build', '--root', str(science), '--out', str(digest_out), '--digest-archives']) == 0
    assert not list(digest_out.glob('*.tar'))
    built_manifest = loads((digest_out / 'base-1.0.0.json').read_text())
    assert built_manifest.archive == {'name': 'base-1.0.0.tar', 'size': written[0], 'sha256': written[1]}
    pkg_index = load_index(digest_out / 'packages.json')
    assert set(pkg_index.by_name) == {
        'base', 'scalp-node-table', 'scalp-node-table-skull_x2', 'head-ernie_xh', 'head-ixi002',
    }
    assert pkg_index.by_name['base'].manifest_sha256 == hashlib.sha256(
        (digest_out / 'base-1.0.0.json').read_bytes()
    ).hexdigest()


def test_install_by_name_resolves_dependencies_verifies_index_and_base_and_supports_legacy_form(
    science: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mirror = _build_mirror(science, tmp_path / 'mirror')
    root = resources_link(_checkout(tmp_path))  # the bundle list and the index are the root's resources (slice 13)
    (root / 'src/compact_eeg').mkdir(parents=True)
    _write(root, 'data/manifest.json', (science / 'data/manifest.json').read_bytes())
    _write(root, 'data/packages.json', (mirror / 'packages.json').read_bytes())

    # Default set (no package names): installs base + scalp-node-table; does NOT auto-compose in a checkout.
    store_default = tmp_path / 'store-default'
    assert data_cli.main(['data', '--data-dir', str(store_default), 'install', '--root', str(root)]) == 0
    assert {item.manifest.name for item in Store(store_default).installed()} == {'base', 'scalp-node-table'}
    assert not (root / 'results/v2').exists()
    capsys.readouterr()

    # Transitive dependency resolution via --from directory mirror: scalp-node-table-skull_x2 pulls base + nominal.
    store_dep = tmp_path / 'store-dep'
    assert data_cli.main([
        'data', '--data-dir', str(store_dep), 'install', 'scalp-node-table-skull_x2',
        '--root', str(root), '--from', str(mirror),
    ]) == 0
    assert [item.manifest.name for item in Store(store_dep).installed()] == [
        'base', 'scalp-node-table', 'scalp-node-table-skull_x2',
    ]
    assert all(not problems for problems in Store(store_dep).verify().values())
    capsys.readouterr()

    # An unknown package name, and an index that cannot be read, are refused before anything is installed (exit 2;
    # plan 0007, S4).
    assert data_cli.main(['data', '--data-dir', str(store_dep), 'install', 'no-such-pkg', '--root', str(root)]) == 2
    assert 'unknown data package: no-such-pkg' in capsys.readouterr().err
    assert data_cli.main(['data', '--data-dir', str(store_dep), 'install', 'base', '--root', str(root), '--index',
                          str(tmp_path / 'no-index.json')]) == 2
    assert 'cannot read package index' in capsys.readouterr().err

    # Tampered manifest SHA-256 is refused against data/packages.json.
    tampered_mirror = tmp_path / 'tampered-mirror'
    tampered_mirror.mkdir()
    for item in mirror.iterdir():
        if item.is_file():
            (tampered_mirror / item.name).write_bytes(item.read_bytes())
    (tampered_mirror / 'head-ixi002-1.0.0.json').write_text(
        (mirror / 'head-ixi002-1.0.0.json').read_text() + '\n'
    )
    assert data_cli.main([
        'data', '--data-dir', str(store_dep), 'install', 'head-ixi002',
        '--root', str(root), '--from', str(tampered_mirror),
    ]) == 1
    assert 'differs from data/packages.json' in capsys.readouterr().err
    assert Store(store_dep).find('head-ixi002') is None

    # Mismatched R/data/manifest.json refuses base installation before extracting.
    bad_root = resources_link(_checkout(tmp_path / 'bad-root'))
    (bad_root / 'src/compact_eeg').mkdir(parents=True)
    bad_bundle = json.loads((science / 'data/manifest.json').read_text())
    bad_bundle['files'][0]['sha256'] = 'f' * 64
    _write(bad_root, 'data/manifest.json', json.dumps(bad_bundle).encode())
    _write(bad_root, 'data/packages.json', (mirror / 'packages.json').read_bytes())
    store_bad = tmp_path / 'store-bad'
    assert data_cli.main(['data', '--data-dir', str(store_bad), 'install', 'base', '--root', str(bad_root)]) == 1
    assert 'do not match' in capsys.readouterr().err
    assert Store(store_bad).installed() == []

    # Legacy single-manifest path and file:// URL still work unchanged.
    store_legacy = tmp_path / 'store-legacy'
    assert data_cli.main([
        'data', '--data-dir', str(store_legacy), 'install', str(mirror / 'head-ernie_xh-1.0.0.json'),
    ]) == 0
    assert Store(store_legacy).find('head-ernie_xh') is not None
    # A root given that cannot be used is refused (exit 2), not a traceback.
    capsys.readouterr()
    assert data_cli.main([
        'data', '--data-dir', str(store_legacy), 'install', str(mirror / 'head-ixi002-1.0.0.json'),
        '--root', str(tmp_path / 'no-root'),
    ]) == 2
    assert capsys.readouterr().err.startswith('eeglayoutlab data: ')
    assert Store(store_legacy).find('head-ixi002') is None
    # So is an EEG_REPOSITORY_ROOT that cannot be used, as ``--root`` (plan 0007, slice 7, as D8 for the import).
    for unusable in (tmp_path / 'no-root', mirror / 'packages.json'):
        with pytest.MonkeyPatch.context() as environment:
            environment.setenv('EEG_REPOSITORY_ROOT', str(unusable))
            assert data_cli.main([
                'data', '--data-dir', str(store_legacy), 'install', str(mirror / 'head-ixi002-1.0.0.json'),
            ]) == 2
        assert capsys.readouterr().err.startswith('eeglayoutlab data: ')
        assert Store(store_legacy).find('head-ixi002') is None


OLD_RANGE = '>=0.2.0,<1.0.0'


def test_the_repository_index_names_packages_that_accept_this_code() -> None:
    """Phase 4 plan, slice 16 (decision F8): the 15 packages of ``data/packages.json`` accept the range that ``data
    build`` writes, which holds the running code."""
    from eeglayoutlab.data.index import load_index
    from eeglayoutlab.data.store import code_version

    assert catalog.ACCEPTS_CODE == '>=0.2.0,<2.0.0'
    pkg_index = load_index(Path(__file__).resolve().parents[1] / 'data/packages.json')
    assert len(pkg_index.entries) == 15
    assert {entry.accepts_code for entry in pkg_index.entries} == {catalog.ACCEPTS_CODE}
    assert {entry.version for entry in pkg_index.entries} == {'1.0.0'}
    assert accepts(catalog.ACCEPTS_CODE, code_version())


def test_a_package_installed_with_its_old_range_is_used_and_each_range_decides_the_code_it_accepts(
    science: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The manifests of 0.4.0 differ from those of 0.3.0 in ``accepts_code`` alone (phase 4 plan, slice 16): the same
    archive installs with either. A package installed with its old manifest is found installed by the new index,
    kept and identified by the service; at code 1.0.0 the old range is refused and the new one accepted."""
    import dataclasses

    from eeglayoutlab.data import store as stores
    from eeglayoutlab.data.index import build_index
    from eeglayoutlab.jobs import data_packages as dp

    mirror = _build_mirror(science, tmp_path / 'mirror')
    new = loads((mirror / 'base-1.0.0.json').read_text())
    old = dataclasses.replace(new, accepts_code=OLD_RANGE)
    assert new.accepts_code == catalog.ACCEPTS_CODE and old.content_sha256 == new.content_sha256
    old_mirror = tmp_path / 'old-mirror'
    old_mirror.mkdir()
    _write(old_mirror, 'base-1.0.0.json', old.dumps().encode())
    os.link(mirror / 'base-1.0.0.tar', old_mirror / 'base-1.0.0.tar')
    _write(old_mirror, 'packages.json', build_index([old], '0.3.0').dumps().encode())

    store_dir = tmp_path / 'store'
    with monkeypatch.context() as earlier:  # installed by a 0.x version, which its old range accepts
        earlier.setattr(stores, 'code_version', lambda: '0.5.0')
        Store(store_dir).install(read_source(str(old_mirror / 'base-1.0.0.json')))
    installed = store_dir / 'packages/base/1.0.0/manifest.json'
    assert installed.read_bytes() == old.dumps().encode()

    root = resources_link(_checkout(tmp_path))
    _write(root, 'data/manifest.json', (science / 'data/manifest.json').read_bytes())
    _write(root, 'data/packages.json', (mirror / 'packages.json').read_bytes())
    for version in ('0.4.0', '1.0.0'):
        monkeypatch.setattr(stores, 'code_version', lambda version=version: version)
        monkeypatch.setattr(data_cli, 'code_version', lambda version=version: version)
        capsys.readouterr()
        assert data_cli.main(['data', '--data-dir', str(store_dir), 'install', 'base', '--root', str(root)]) == 0
        assert 'base-1.0.0 is already installed' in capsys.readouterr().out
        assert installed.read_bytes() == old.dumps().encode()
        identity = dp.PackageIdentities().from_store(store_dir, 'base')
        assert identity is not None and identity.content_sha256 == new.content_sha256

    # Code 1.0.0: the old range is refused, by the store and by an index that names it; the new range is accepted.
    with pytest.raises(PackageError, match=r'needs code >=0\.2\.0,<1\.0\.0; this is 1\.0\.0'):
        Store(tmp_path / 'store-old').install(read_source(str(old_mirror / 'base-1.0.0.json')))
    assert data_cli.main(['data', '--data-dir', str(tmp_path / 'store-old'), 'install', 'base', '--root', str(root),
                          '--index', str(old_mirror / 'packages.json'), '--from', str(old_mirror)]) == 2  # refused
    assert 'base-1.0.0 needs code >=0.2.0,<1.0.0; this is 1.0.0' in capsys.readouterr().err
    assert Store(tmp_path / 'store-old').installed() == []
    assert data_cli.main(['data', '--data-dir', str(tmp_path / 'store-new'), 'install', 'base', '--root', str(root),
                          '--from', str(mirror)]) == 0
    assert Store(tmp_path / 'store-new').verify() == {'base-1.0.0': []}

    # Code 2.0.0: the new range is refused too.
    monkeypatch.setattr(stores, 'code_version', lambda: '2.0.0')
    with pytest.raises(PackageError, match=r'needs code >=0\.2\.0,<2\.0\.0; this is 2\.0\.0'):
        Store(tmp_path / 'store-2').install(read_source(str(mirror / 'base-1.0.0.json')))


def _installed_index(root: Path, science: Path, mirror: Path) -> None:
    """The synthetic bundle list and the mirror's index among the installed package's resources, which are the
    installed form's root (phase 4, slice 13, step 4)."""
    for name, raw in (('data/manifest.json', (science / 'data/manifest.json').read_bytes()),
                      ('data/packages.json', (mirror / 'packages.json').read_bytes())):
        root_resource(root, name).write_bytes(raw)


def test_install_in_installed_form_places_nothing_in_the_root_and_refuses_compose(science: Path,
                                                                                  tmp_path: Path) -> None:
    mirror = _build_mirror(science, tmp_path / 'mirror')

    # Phase 4, slice 9: an installed package is read where it is, so installing places nothing in R, also in the
    # installed form (0002 and U19 composed there by default); since slice 13, step 4, nothing in P at all.
    prefix = fake_prefix(tmp_path / 'P')
    _installed_index(prefix.root, science, mirror)
    store_auto = tmp_path / 'store-auto'
    before = tree_state(prefix.path)
    result = prefix.run(COMPOSE, 'data', '--data-dir', str(store_auto), 'install', '--from', mirror.as_uri())
    assert result.returncode == 0, result.stderr
    real_root = Path(os.path.realpath(prefix.root))
    assert 'Root: ' not in result.stdout
    for pkg_name in ('base', 'scalp-node-table'):
        installed = Store(store_auto).find(pkg_name)
        assert installed is not None
        assert not any((real_root / entry.path).exists() for entry in installed.manifest.files)
    assert not (real_root / 'results').exists() and tree_state(prefix.path) == before
    # --no-compose is accepted and changes nothing.
    res_skip = prefix.run(
        COMPOSE, 'data', '--data-dir', str(tmp_path / 'store-skip'), 'install', 'base', '--no-compose', '--from', str(mirror)
    )
    assert res_skip.returncode == 0, res_skip.stderr
    assert Store(tmp_path / 'store-skip').find('base') is not None and not (real_root / 'results').exists()

    # --compose is refused, as the command ``compose`` is (phase 4, slice 13, step 4), before anything is installed,
    # by name and by a manifest.
    before = tree_state(prefix.path)
    store_composed = tmp_path / 'store-composed'
    for target in (['--from', mirror.as_uri()], [str(mirror / 'base-1.0.0.json')]):
        composed = prefix.run(COMPOSE, 'data', '--data-dir', str(store_composed), 'install', *target, '--compose')
        assert (composed.returncode, composed.stdout, composed.stderr) == (2, '', installed_refusal(prefix.root))
    assert not store_composed.exists() or Store(store_composed).installed() == []
    assert tree_state(prefix.path) == before


def test_resumable_remote_stream_recovers_after_midstream_drop(monkeypatch: pytest.MonkeyPatch) -> None:
    from eeglayoutlab.data import store as data_store

    payload = b'0123456789abcdef' * 64
    calls: list[int] = []

    class _FlakyStream:
        def __init__(self, start: int, fail_after: int | None) -> None:
            self._buf = io.BytesIO(payload[start:])
            self._remaining = fail_after

        def read(self, count: int = -1) -> bytes:
            if self._remaining is not None:
                if self._remaining <= 0:
                    raise OSError('simulated connection reset')
                step = min(count if count > 0 else self._remaining, self._remaining)
                self._remaining -= step
                return self._buf.read(step)
            return self._buf.read(count)

        def close(self) -> None:
            self._buf.close()

    def fake_open_url(url: str, start_byte: int = 0):
        calls.append(start_byte)
        if len(calls) == 1:
            return _FlakyStream(0, fail_after=300)
        if len(calls) == 2:
            return _FlakyStream(start_byte, fail_after=250)
        return _FlakyStream(start_byte, fail_after=None)

    monkeypatch.setattr(data_store, '_open_url', fake_open_url)
    remote_url = 'https' + '://mirror.invalid/scalp-node-table-1.0.0.tar'
    received = bytearray()
    with data_store._ResumableHttpsStream(remote_url, len(payload), max_retries=3) as stream:
        while True:
            chunk = stream.read(128)
            if not chunk:
                break
            received.extend(chunk)
    assert bytes(received) == payload
    assert calls == [0, 300, 550]


def test_verify_by_name_catches_tampered_manifest_names_and_data_dir_ignores_relative_xdg(
    science: Path, tmp_path: Path
) -> None:
    assert data_dir({'HOME': '/h', 'XDG_DATA_HOME': 'relative/path'}, 'linux') == Path('/h/.local/share/eeglayoutlab')

    store_dir = _installed(science, tmp_path, 'base')
    store = Store(store_dir)
    manifest_file = store_dir / 'packages/base/1.0.0/manifest.json'
    tampered = json.loads(manifest_file.read_text('utf-8'))
    tampered['name'] = 'other-pkg'
    tampered['archive']['name'] = 'other-pkg-1.0.0.tar'
    manifest_file.chmod(0o644)
    manifest_file.write_text(json.dumps(tampered), 'utf-8')

    # Both targeted verify(['base']) and verify(['other-pkg']) report the directory/manifest mismatch without a
    # contradictory 'not installed' entry.
    assert store.verify(['base']) == {'base-1.0.0': ['directory holds other-pkg-1.0.0']}
    assert store.verify(['other-pkg']) == {'base-1.0.0': ['directory holds other-pkg-1.0.0']}


@needs_non_root
def test_remove_and_install_cleanup_handle_unreadable_subdirs_and_refuse_symlinks(
    science: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from eeglayoutlab.data.store import _rmtree_readonly

    # 1. Unreadable 0o000 subdirectory inside an installed package raises PermissionError (never TypeError).
    store_dir = _installed(science, tmp_path, 'base')
    store = Store(store_dir)
    locked_subdir = store_dir / 'packages/base/1.0.0/results/v2'
    locked_subdir.chmod(0o000)
    try:
        with pytest.raises(PermissionError):
            store.remove('base')
    finally:
        for candidate in (store_dir / 'packages').glob('.removing-base-*'):
            sub = candidate / 'results/v2'
            if sub.exists():
                sub.chmod(0o700)
        if locked_subdir.exists():
            locked_subdir.chmod(0o700)

    # CLI `data remove` reports PermissionError cleanly with exit code 1 and no unhandled TypeError.
    cli_store_dir = _installed(science, tmp_path / 'cli', 'base')
    cli_locked = cli_store_dir / 'packages/base/1.0.0/results/v2'
    cli_locked.chmod(0o000)
    capsys.readouterr()
    try:
        rc = data_cli.main(['data', '--data-dir', str(cli_store_dir), 'remove', 'base'])
        captured = capsys.readouterr()
        assert rc == 1  # it failed once it began (plan 0007, S4)
        assert 'TypeError' not in captured.err
    finally:
        for candidate in (cli_store_dir / 'packages').glob('.removing-base-*'):
            sub = candidate / 'results/v2'
            if sub.exists():
                sub.chmod(0o700)
        if cli_locked.exists():
            cli_locked.chmod(0o700)

    # 2. _rmtree_readonly(..., ignore_errors=True) swallows PermissionError on 0o000 subdirs without TypeError,
    # so Store.install() failure cleanup never masks the original PackageError.
    staging_probe = tmp_path / 'staging-probe'
    unreadable_child = staging_probe / 'nested/blocked'
    unreadable_child.mkdir(parents=True)
    (unreadable_child / 'payload.bin').write_bytes(b'123')
    unreadable_child.chmod(0o000)
    try:
        _rmtree_readonly(staging_probe, ignore_errors=True)
    finally:
        if unreadable_child.exists():
            unreadable_child.chmod(0o700)

    # 3. Symlinked package directory is refused before rename/rmtree; external target permissions and files stay intact.
    real_store_dir = _installed(science, tmp_path / 'real', 'base')
    external_pkg = tmp_path / 'external-base-1.0.0'
    os.rename(real_store_dir / 'packages/base/1.0.0', external_pkg)
    external_pkg.chmod(0o755)
    sym_store_dir = tmp_path / 'sym-store'
    (sym_store_dir / 'packages/base').mkdir(parents=True)
    (sym_store_dir / 'packages/base/1.0.0').symlink_to(external_pkg)

    with pytest.raises(OSError) as exc_info:
        Store(sym_store_dir).remove('base')
    assert exc_info.value.errno == errno.ELOOP
    assert stat.S_IMODE(external_pkg.stat().st_mode) == 0o755
    assert (external_pkg / 'manifest.json').is_file()
    assert not list((sym_store_dir / 'packages').glob('.removing-*'))

    capsys.readouterr()
    rc_sym = data_cli.main(['data', '--data-dir', str(sym_store_dir), 'remove', 'base'])
    out_sym = capsys.readouterr()
    assert rc_sym == 1
    assert 'Removed base-1.0.0.' not in out_sym.out
    assert stat.S_IMODE(external_pkg.stat().st_mode) == 0o755




def test_an_unpublished_package_gets_no_url_and_a_name_outside_the_index_is_refused(science: Path) -> None:
    """Plan 0007, slice 7 (Q9): the packages built from Ernie are published for 1.0 while the IXI heads wait for their
    licence, so ``data build --url-base`` leaves the ``--unpublished`` ones without a URL."""
    from eeglayoutlab.data.index import build_index

    manifests = [candidate.manifest for candidate in _by_name(science, only={'base', 'head-ixi002'}).values()]
    index = build_index(iter(manifests), '1.0.0', url_base='https://example.org/files', unpublished=['head-ixi002'])
    urls = {entry.name: entry.urls for entry in index.entries}
    assert urls == {'base': ('https://example.org/files/base-1.0.0.json',), 'head-ixi002': ()}
    assert {entry.name: entry.urls for entry in build_index(manifests, '1.0.0').entries} == \
        {'base': (), 'head-ixi002': ()}
    with pytest.raises(PackageError, match='--unpublished names no package of this index: head-ixi999'):
        build_index(manifests, '1.0.0', url_base='https://example.org/files', unpublished=['head-ixi999'])
