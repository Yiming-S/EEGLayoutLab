"""Unit and integration tests for ``eeglayoutlab quickstart``, ``eeglayoutlab doctor`` and ``scripts/setup_local.py``."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest

from eeglayoutlab.cli import doctor_storage
from eeglayoutlab.cli import main as cli_main
from eeglayoutlab.cli import quickstart as quickstart_cli
from eeglayoutlab.data import cli as data_cli
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.workspace import Workspace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tests/service') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tests/service'))
from installed_support import MAIN, environment, fake_prefix, needs_non_root, read_only  # noqa: E402
from service_support import static_export  # noqa: E402
from worker_files import resources_link  # noqa: E402
from service.key_parity_support import RADIUS_JOBS  # the record trees, by the layout in force


def _write_synthetic_packages_mirror(root: Path, mirror: Path) -> None:
    """Creates synthetic ``base`` and ``scalp-node-table`` archives + ``packages.json`` in ``root/data``, which are the
    root's resources (phase 4, slice 13, step 4: ``resources_link``)."""
    resources_link(root)
    src_root = mirror.parent / 'source-root'
    (src_root / 'configs').mkdir(parents=True, exist_ok=True)
    (src_root / 'data/external/simnibs4_examples_partial/m2m_ernie').mkdir(parents=True, exist_ok=True)
    (src_root / 'results/v2/scalp_node_table/tbl_demo').mkdir(parents=True, exist_ok=True)

    sources_bytes = b'# Data sources\n'
    mesh_bytes = b'synthetic-msh-payload'
    bank_bytes = b'{"bank":"ok"}\n'
    (src_root / 'data/SOURCES.md').write_bytes(sources_bytes)
    (src_root / 'data/external/simnibs4_examples_partial/m2m_ernie/ernie.msh').write_bytes(mesh_bytes)
    (src_root / 'results/v2/current_multiregion_bank.json').write_bytes(bank_bytes)

    files_list = []
    for rel, raw in (
        ('data/SOURCES.md', sources_bytes),
        ('data/external/simnibs4_examples_partial/m2m_ernie/ernie.msh', mesh_bytes),
        ('results/v2/current_multiregion_bank.json', bank_bytes),
    ):
        files_list.append({
            'path': rel,
            'size_bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest(),
            'role': 'test',
            'source_id': 'ernie_derived',
            'original_bytes': True,
        })

    manifest_obj = {
        'schema_version': 'eeglayoutlab-data-bundle/1',
        'bundle_id': 'eeglayoutlab-data-v1',
        'total_size_bytes': sum(f['size_bytes'] for f in files_list),
        'sources': [
            {'id': 'ernie_derived', 'license': 'CC-BY-NC-4.0', 'name': 'Ernie derived'},
        ],
        'files': files_list,
    }
    manifest_text = jsjson.stringify(manifest_obj, indent=2) + '\n'
    (src_root / 'data/manifest.json').write_text(manifest_text, encoding='utf-8')
    (root / 'data').mkdir(parents=True, exist_ok=True)
    (root / 'configs').mkdir(parents=True, exist_ok=True)
    (root / 'data/manifest.json').write_text(manifest_text, encoding='utf-8')

    tbl_manifest = b'{"table": "demo"}'
    tbl_digest = hashlib.sha256(tbl_manifest).hexdigest()
    (src_root / 'results/v2/scalp_node_table/tbl_demo/manifest.json').write_bytes(tbl_manifest)
    (src_root / 'results/v2/scalp_node_table/tbl_demo/rows.npy').write_bytes(b'r' * 3000)
    (src_root / 'results/v2/scalp_node_table/tbl_demo/index.npz').write_bytes(b'i' * 100)
    (src_root / 'results/v2/current_scalp_node_table.json').write_text(
        jsjson.stringify({
            'manifest_path': 'results/v2/scalp_node_table/tbl_demo/manifest.json',
            'manifest_sha256': tbl_digest,
        }) + '\n',
        encoding='utf-8',
    )

    mirror.mkdir(parents=True, exist_ok=True)
    rc = data_cli.main([
        'data', 'build',
        '--root', str(src_root),
        '--out', str(mirror),
        '--only', 'base',
        '--only', 'scalp-node-table',
        '--archive', 'base',
        '--archive', 'scalp-node-table',
    ])
    assert rc == 0
    (root / 'data/packages.json').write_bytes((mirror / 'packages.json').read_bytes())


def test_default_workspace_path_avoids_turning_home_into_a_workspace(tmp_path: Path) -> None:
    fake_home = tmp_path / 'home'
    fake_home.mkdir()
    (fake_home / 'Documents').mkdir()

    assert quickstart_cli.default_workspace_path(str(fake_home), None, home=str(fake_home)) == str(
        fake_home / 'eeglayoutlab-workspace'
    )

    existing_ws = tmp_path / 'my-study'
    Workspace.open(str(existing_ws)).close()
    assert quickstart_cli.default_workspace_path(str(existing_ws), None, home=str(fake_home)) == str(existing_ws)

    custom = tmp_path / 'custom-ws'
    assert quickstart_cli.default_workspace_path(str(fake_home), str(custom), home=str(fake_home)) == str(custom)


def test_quickstart_installs_composes_and_reuses_store_across_environments(tmp_path: Path, monkeypatch, capsys) -> None:
    mirror = tmp_path / 'mirror'
    env1 = tmp_path / 'env1-root'
    _write_synthetic_packages_mirror(env1, mirror)
    data_store = tmp_path / 'user-data-store'
    fake_home = tmp_path / 'user-home'
    fake_home.mkdir()

    served_calls: list[argparse.Namespace] = []
    monkeypatch.setattr(cli_main, 'serve', lambda ns: served_calls.append(ns) or 0)
    monkeypatch.setenv('HOME', str(fake_home))
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(tmp_path / 'unused'))  # quickstart sets it; restored after
    monkeypatch.chdir(fake_home)

    rc = cli_main.main([
        'quickstart',
        '--root', str(env1),
        '--data-dir', str(data_store),
        '--from', str(mirror),
        '--no-browser',
    ])
    assert rc == 0
    assert len(served_calls) == 1
    assert served_calls[0].workspace == str(fake_home / 'eeglayoutlab-workspace')
    # The packages are installed and read where they are: nothing is placed in the root (phase 4, slice 9).
    assert os.environ['EEGLAYOUTLAB_DATA_DIR'] == str(data_store)
    readiness = quickstart_cli.inspect_data_readiness(str(env1))
    assert readiness.base_ready and readiness.base_present == 3 and readiness.table_ready
    assert not (env1 / 'results').exists() and (data_store / 'packages/base').is_dir()

    capsys.readouterr()
    rc2 = cli_main.main([
        'quickstart',
        '--root', str(env1),
        '--data-dir', str(data_store),
        '--no-browser',
    ])
    out2 = capsys.readouterr().out
    assert rc2 == 0 and 'Model data ready (base, scalp-node-table).' in out2

    env2 = resources_link(tmp_path / 'env2-root')
    (env2 / 'data').mkdir(parents=True)
    (env2 / 'configs').mkdir(parents=True)
    (env2 / 'data/manifest.json').write_bytes((env1 / 'data/manifest.json').read_bytes())
    (env2 / 'data/packages.json').write_bytes((env1 / 'data/packages.json').read_bytes())
    rc3 = cli_main.main([
        'quickstart',
        '--root', str(env2),
        '--data-dir', str(data_store),
        '--no-browser',
    ])
    assert rc3 == 0
    readiness2 = quickstart_cli.inspect_data_readiness(str(env2))
    assert readiness2.base_ready and readiness2.table_ready


def test_quickstart_in_source_checkout_proceeds_with_verified_base_before_zenodo(tmp_path: Path, capsys) -> None:
    mirror = tmp_path / 'mirror'
    checkout = tmp_path / 'checkout'
    _write_synthetic_packages_mirror(checkout, mirror)
    data_store = tmp_path / 'store'
    assert data_cli.main([
        'data', '--data-dir', str(data_store),
        'install', 'base',
        '--from', str(mirror),
        '--root', str(checkout),
        '--compose',
    ]) == 0
    empty_store = tmp_path / 'empty-store'
    rc = quickstart_cli.ensure_quickstart_data(
        str(checkout),
        data_dir=str(empty_store),
        mirror=None,
    )
    out = capsys.readouterr().out
    assert rc == 0 and 'Model data ready (base).' in out
    assert '.venv/bin/eeglayoutlab data install scalp-node-table --from "/path/to/model-mirror"' in out


@needs_non_root
def test_quickstart_and_doctor_refuse_an_unwritable_data_directory_not_a_read_only_prefix(tmp_path: Path) -> None:
    """Phase 4, slice 11: the records and caches are in the data directory, so that is what must be writable; a
    read-only installed prefix (0002's decision 3 refused it) is only read. Its root is the package's resources, and
    the interface and the documentation are beside the package (phase 4, slice 13, step 4)."""
    prefix = fake_prefix(tmp_path / 'P')
    data = tmp_path / 'data'
    data.mkdir()
    env = environment(EEGLAYOUTLAB_DATA_DIR=str(data))
    real = os.path.realpath(prefix.path)
    with read_only(prefix.path, prefix.site, prefix.root):
        d_res = prefix.run(MAIN, 'doctor', cwd=tmp_path, env=env)
        assert (f'[ OK ] Scientific root: {os.path.realpath(prefix.root)} (installed Conda environment)'
                in d_res.stdout), d_res.stdout
        assert f'[ OK ] Data directory: {data} (writable)' in d_res.stdout
        assert f'[ OK ] Web interface: ready ({real}/share/eeglayoutlab/web)' in d_res.stdout
        assert f'[ OK ] Local /docs/ site: built ({real}/share/eeglayoutlab/docs)' in d_res.stdout
        with read_only(data):
            q_res = prefix.run(MAIN, 'quickstart', '--no-browser', cwd=tmp_path, env=env)
            assert q_res.returncode == 2 and q_res.stderr == (
                f'eeglayoutlab: {data} is not writable. The service keeps its data packages, records and caches in the '
                f'data directory ({data}); set EEGLAYOUTLAB_DATA_DIR to a directory you can write.\n')
            d_res = prefix.run(MAIN, 'doctor', cwd=tmp_path, env=env)
            assert d_res.returncode == 1 and f'[FAIL] Data directory: {data} — not writable' in d_res.stdout
            # --data-dir names the directory doctor checks.
            other = prefix.run(MAIN, 'doctor', '--data-dir', str(tmp_path / 'other'), cwd=tmp_path, env=env)
            assert f'[ OK ] Data directory: {tmp_path / "other"} (writable)' in other.stdout


def test_doctor_reports_ready_root_data_and_static_export(tmp_path: Path, capsys) -> None:
    mirror = tmp_path / 'mirror'
    root = tmp_path / 'root'
    _write_synthetic_packages_mirror(root, mirror)
    static_dir = static_export(tmp_path / 'static')
    data_store = tmp_path / 'store'
    assert data_cli.main([
        'data', '--data-dir', str(data_store),
        'install',
        '--from', str(mirror),
        '--root', str(root),
        '--compose',
    ]) == 0

    capsys.readouterr()
    simnibs_py = ROOT / '.runtime/simnibs-4.6.0/bin/python'
    rc = cli_main.main([
        'doctor',
        '--root', str(root),
        '--static', str(static_dir),
        '--python', str(simnibs_py) if simnibs_py.is_file() else sys.executable,
    ])
    out = capsys.readouterr().out
    if simnibs_py.is_file():
        assert rc == 0, out
        assert '[ OK ] Base model data: ready (3/3 files)' in out
        assert '[ OK ] Scalp-node table: ready' in out
        assert '[ OK ] Web interface: ready' in out


def test_doctor_counts_the_conductivity_scenarios_a_root_holds_by_their_package_marker(tmp_path: Path) -> None:
    """D6 (plan 0007, slice 7): a scenario's table package is in a root when its marker is there
    (``jobs.data_packages.marker``: ``<scenario>/current.json``, beside the hashed table folders), as evaluations
    find it; a folder without one is not a scenario."""
    scenarios = tmp_path / 'root' / 'results/v2/scalp_node_table_scenarios'
    for name in ('skull_x2', 'skull_x0.5'):
        (scenarios / name / 'tbl_demo').mkdir(parents=True)
        (scenarios / name / 'current.json').write_text('{}', encoding='utf-8')
    (scenarios / 'unfinished' / 'tbl_demo').mkdir(parents=True)
    (scenarios / 'Not A Name').mkdir()
    (scenarios / 'Not A Name' / 'current.json').write_text('{}', encoding='utf-8')
    readiness = quickstart_cli.inspect_data_readiness(str(tmp_path / 'root'), str(tmp_path / 'store'))
    assert readiness.scenarios == ('skull_x0.5', 'skull_x2')


def test_install_hints_require_a_mirror_for_unpublished_dependencies(tmp_path: Path, monkeypatch, capsys) -> None:
    _write_synthetic_packages_mirror(tmp_path / 'source', tmp_path / 'mirror')
    root = tmp_path / 'source'
    static = static_export(tmp_path / 'static')
    monkeypatch.setattr(quickstart_cli, '_probe_compute_python',
                        lambda _: (True, '3.11', {'numpy', 'scipy', 'cortech', 'numba', 'nibabel'}))

    capsys.readouterr()
    assert cli_main.main(['doctor', '--root', str(root), '--static', str(static)]) == 1
    out = capsys.readouterr().out
    assert '.venv/bin/eeglayoutlab data install base --from "/path/to/model-mirror"' in out
    assert '.venv/bin/eeglayoutlab data install scalp-node-table --from "/path/to/model-mirror"' in out

    index_file = root / 'data/packages.json'
    index = jsjson.parse(index_file.read_text(encoding='utf-8'))
    entries = {entry['name']: entry for entry in index['packages']}
    entries['scalp-node-table']['urls'] = ['https://example.test/table.json']
    index_file.write_text(jsjson.stringify(index), encoding='utf-8')
    assert '--from' in quickstart_cli.model_data_install_hint(str(root), 'scalp-node-table')

    entries['base']['urls'] = ['https://example.test/base.json']
    index_file.write_text(jsjson.stringify(index), encoding='utf-8')
    monkeypatch.setattr(quickstart_cli, 'installed_form', lambda _root: True)
    assert quickstart_cli.model_data_install_hint(str(root), 'scalp-node-table') == (
        'Run this command.\neeglayoutlab data install scalp-node-table'
    )


def test_setup_local_plan_mode_runs_read_only_with_system_python() -> None:
    res = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/setup_local.py'), '--plan'],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stderr
    assert 'EEGLayoutLab local source setup' in res.stdout
    assert 'Plan complete (--plan: no files were modified).' in res.stdout



@pytest.fixture
def release_checkout(tmp_path: Path, monkeypatch) -> Path:
    """A repository on the tag v1.1.0, and `setup_local` downloading that release's interface from ``assets``."""
    import setup_local

    root = tmp_path / 'checkout'
    (root / 'webapp/dist').mkdir(parents=True)
    (root / '.gitignore').write_text('webapp/dist\n', encoding='utf-8')
    (root / 'source.txt').write_text('released', encoding='utf-8')
    git = ['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@localhost', '-c', 'commit.gpgsign=false',
           '-c', 'tag.gpgsign=false', '-c', 'core.hooksPath=/dev/null']
    for command in (['init', '-q'], ['add', '.'], ['commit', '-q', '-m', 'release'], ['tag', 'v1.1.0']):
        subprocess.run([*git, *command], check=True)
    assets = tmp_path / 'assets'
    (assets / 'client/assets').mkdir(parents=True)
    (assets / 'client/index.html').write_text('interface of v1.1.0', encoding='utf-8')
    (assets / 'client/assets/app.js').write_text('1', encoding='utf-8')
    archive = assets / 'eeglayoutlab-webapp-client-v1.1.0.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(assets / 'client', 'client')
    checksum = f'{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n'
    (assets / f'{archive.name}.sha256').write_text(checksum, encoding='utf-8')

    def download(url: str, destination: Path, label: str) -> None:
        assert url.startswith('https://github.com/Yiming-S/EEGLayoutLab/releases/download/v1.1.0/')
        shutil.copyfile(assets / url.rsplit('/', 1)[1], destination)

    monkeypatch.setattr(setup_local, '_download_https', download)
    return root


def test_setup_local_uses_the_interface_a_release_built_without_node(release_checkout: Path) -> None:
    import setup_local

    client = release_checkout / 'webapp/dist/client'
    assert setup_local._release_tag(release_checkout) == 'v1.1.0' and setup_local._unmodified(release_checkout)
    assert not setup_local._interface_ready(client, 'v1.1.0')
    setup_local._install_released_interface(client, 'v1.1.0')
    assert (client / 'index.html').read_text() == 'interface of v1.1.0' and (client / 'assets/app.js').is_file()
    assert [path.name for path in client.parent.iterdir()] == ['client']
    # The interface of one release does not serve another; one built here (no marker) always counts.
    assert setup_local._interface_ready(client, 'v1.1.0') and not setup_local._interface_ready(client, 'v1.2.0')
    assert not setup_local._interface_ready(client, None)
    (client / setup_local.INTERFACE_MARKER).unlink()
    assert setup_local._interface_ready(client, None)
    # A changed or later checkout is built with Node.js.
    (release_checkout / 'source.txt').write_text('changed', encoding='utf-8')
    assert not setup_local._unmodified(release_checkout)
    subprocess.run(['git', '-C', str(release_checkout), '-c', 'user.name=t', '-c', 'user.email=t@localhost', '-c',
                    'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', 'commit', '-qam', 'later'], check=True)
    assert setup_local._release_tag(release_checkout) is None


def test_setup_local_refuses_a_released_interface_that_does_not_match(release_checkout: Path) -> None:
    import setup_local

    client = release_checkout / 'webapp/dist/client'
    client.mkdir()
    (client / 'index.html').write_text('built here', encoding='utf-8')
    checksum = release_checkout.parent / 'assets/eeglayoutlab-webapp-client-v1.1.0.tar.gz.sha256'
    checksum.write_text(f'{"0" * 64}  archive\n', encoding='utf-8')
    with pytest.raises(setup_local.SetupError, match='does not match its SHA-256'):
        setup_local._install_released_interface(client, 'v1.1.0')
    assert (client / 'index.html').read_text() == 'built here'
    assert [path.name for path in client.parent.iterdir()] == ['client']


def _valid_queue_task(task_id: str, seq: int, status: str, **extra) -> dict:
    return {
        'id': task_id,
        'sequence': seq,
        'kind': 'local-compute',
        'key': f'{seq:064x}',
        'request': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']},
        'status': status,
        'created_at': '2026-12-08T00:00:00.000Z',
        'progress': 1 if status == 'completed' else 0,
        'cached': False,
        'catalog': {},
        **extra,
    }


def test_doctor_workspace_and_storage_readonly_inspection_redacts_token(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    mirror = tmp_path / 'mirror'
    root = tmp_path / 'root'
    _write_synthetic_packages_mirror(root, mirror)
    static_dir = static_export(tmp_path / 'static')
    data_store = tmp_path / 'store'
    assert data_cli.main([
        'data', '--data-dir', str(data_store),
        'install',
        '--from', str(mirror),
        '--root', str(root),
        '--compose',
    ]) == 0
    monkeypatch.setattr(
        quickstart_cli,
        '_probe_compute_python',
        lambda _: (True, '3.11.8', {'numpy', 'scipy', 'cortech', 'numba', 'nibabel', 'simnibs'}),
    )

    # Seed two shared computation records in the data directory --data-dir names (phase 4, slice 11), with the
    # service's own layout (the tests' keeps a root's records beside it), and one in the tests' place, not counted.
    from eeglayoutlab.jobs import records

    monkeypatch.setattr(records, 'LAYOUT', records.RecordLayout())
    k1 = 'a' * 64
    k2 = 'b' * 64
    for rel, key in (('results/radius-search', k1), ('results/design-evaluation', k2), (RADIUS_JOBS, 'c' * 64)):
        rec_dir = (root if rel == RADIUS_JOBS else data_store) / rel / key
        rec_dir.mkdir(parents=True)
        (rec_dir / 'cache.json').write_text('{"ok":true}\n', encoding='utf-8')
    # And one record of 0.x below the root, counted apart (phase 4, slice 12).
    legacy_dir = root / records.LEGACY_RECORD_DIRECTORIES['radius'] / ('f' * 64)
    legacy_dir.mkdir(parents=True)
    (legacy_dir / 'cache.json').write_text('{"ok":true}\n', encoding='utf-8')

    # Open a real workspace with live runtime.json containing a secret 64-hex token.
    ws_dir = tmp_path / 'active-ws'
    secret_token = 'c9f1e8d7b6a54321' * 4
    ws = Workspace.open(str(ws_dir))
    try:
        ws.write_runtime(43123, secret_token, str(root))

        # Populate representative workspace assets.
        proj_dir = ws_dir / 'projects' / '11111111-1111-4111-8111-111111111111'
        proj_dir.mkdir(parents=True)
        (proj_dir / 'project.json').write_text('{"schema":"research-project/1"}', encoding='utf-8')

        study_dir = ws_dir / 'studies' / '22222222-2222-4222-8222-222222222222'
        study_dir.mkdir(parents=True)
        (study_dir / 'study.json').write_text('{"schema":"eeg-robustness-study/1"}', encoding='utf-8')

        sweep_dir = ws_dir / 'sweeps' / '33333333-3333-4333-8333-333333333333'
        sweep_dir.mkdir(parents=True)
        (sweep_dir / 'sweep.json').write_text('{"schema":"eeglayoutlab-radius-sweep/1"}', encoding='utf-8')

        ann_dir = ws_dir / 'annotations' / 'electrode-names'
        ann_dir.mkdir(parents=True)
        (ann_dir / f'{"d" * 64}.json').write_text('{"schema":"eeg-electrode-annotation/1"}', encoding='utf-8')

        lbl_dir = ws_dir / 'annotations' / 'record-labels'
        lbl_dir.mkdir(parents=True)
        (lbl_dir / f'{"e" * 64}.json').write_text('{"schema":"eeglayoutlab-record-label/1"}', encoding='utf-8')

        (ws_dir / '.eeglayoutlab' / 'queue.json').write_text(
            jsjson.stringify({
                'schema': 'eeglayoutlab-queue/1',
                'sequence': 2,
                'tasks': [
                    _valid_queue_task('t1', 1, 'completed'),
                    _valid_queue_task('t2', 2, 'running'),
                ],
            }),
            encoding='utf-8',
        )

        # 1. Human-readable mode while workspace lock IS actively held by `ws` (proves zero flock contention!).
        capsys.readouterr()
        rc_text = cli_main.main([
            'doctor',
            '--root', str(root),
            '--static', str(static_dir),
            '--data-dir', str(data_store),
            '--workspace', str(ws_dir),
        ])
        captured_text = capsys.readouterr()
        assert rc_text == 0, captured_text.out
        assert secret_token not in captured_text.out
        assert secret_token not in captured_text.err
        assert '[INFO] Package cache: 2 package(s),' in captured_text.out
        assert '[INFO] Record cache: 2 cached computation(s),' in captured_text.out
        # The record of 0.3 kept below the root is counted apart, as read only (phase 4, slice 12).
        assert f'[INFO] Records of 0.3 and earlier: 1 record(s), 12 B under {root}/results/v2 (read only)' in captured_text.out
        assert f'[ OK ] Workspace: {ws_dir} (server running (PID {os.getpid()}, port 43123)' in captured_text.out
        assert '1 project(s), 1 study/studies, 1 sweep(s), 0 head(s), 1 annotation(s), 1 label(s)' in captured_text.out

        # 2. Machine-readable --json mode: verify token redaction & exact counts.
        rc_json = cli_main.main([
            'doctor',
            '--root', str(root),
            '--static', str(static_dir),
            '--data-dir', str(data_store),
            '--workspace', str(ws_dir),
            '--json',
        ])
        captured_json = capsys.readouterr()
        assert rc_json == 0
        assert secret_token not in captured_json.out
        assert secret_token not in captured_json.err
        report = jsjson.parse(captured_json.out)
        assert report['schema'] == 'eeglayoutlab-doctor/2'
        assert report['data_directory'] == {'path': str(data_store), 'writable': True, 'error': None}
        assert set(report['scientific_root']) == {'path', 'form'}
        assert report['ok'] is True
        assert report['package_store']['package_count'] == 2
        assert report['record_cache']['total_records'] == 2
        assert report['record_cache']['kinds']['radius']['records'] == 1
        assert report['record_cache']['kinds']['design']['records'] == 1
        assert report['legacy_records']['total_records'] == 1
        assert report['legacy_records']['kinds']['radius'] == {
            'directory': 'results/v2/local_app_jobs', 'records': 1, 'bytes': 12}
        assert report['workspace']['runtime']['running'] is True
        assert report['workspace']['runtime']['port'] == 43123
        assert 'token' not in report['workspace']['runtime']
        assert report['workspace']['assets']['projects']['count'] == 1
        assert report['workspace']['assets']['studies']['count'] == 1
        assert report['workspace']['assets']['sweeps']['count'] == 1
        assert report['workspace']['assets']['electrode_annotations']['count'] == 1
        assert report['workspace']['assets']['record_labels']['count'] == 1
    finally:
        ws.close()

    # 3. After server stops: unconfirmed `starting: True` task triggers recovery hint without failing exit code.
    (ws_dir / '.eeglayoutlab' / 'queue.json').write_text(
        jsjson.stringify({
            'schema': 'eeglayoutlab-queue/1',
            'sequence': 3,
            'tasks': [
                _valid_queue_task('t1', 1, 'completed'),
                _valid_queue_task('t3', 3, 'running', starting=True),
            ],
        }),
        encoding='utf-8',
    )
    capsys.readouterr()
    rc_stopped = cli_main.main([
        'doctor',
        '--root', str(root),
        '--static', str(static_dir),
        '--data-dir', str(data_store),
        '--workspace', str(ws_dir),
    ])
    out_stopped = capsys.readouterr().out
    assert rc_stopped == 0
    assert '[WARN] Workspace queue:' in out_stopped
    assert 'First confirm that no worker from an earlier run is still computing' in out_stopped
    assert '--clear-interrupted' in out_stopped

    # 4. Explicit invalid workspace fails with exit code 1 and never creates directories on disk.
    missing_ws = tmp_path / 'does-not-exist-ws'
    rc_missing = cli_main.main([
        'doctor',
        '--root', str(root),
        '--static', str(static_dir),
        '--data-dir', str(data_store),
        '--workspace', str(missing_ws),
    ])
    out_missing = capsys.readouterr().out
    assert rc_missing == 1
    assert '[FAIL] Workspace:' in out_missing
    assert not missing_ws.exists()
    assert doctor_storage.format_bytes(0) == '0 B'


def test_doctor_storage_handles_symlinks_permissions_autodetect_failures_and_queue_boot_rules(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    from eeglayoutlab.jobs.queue import INTERRUPTED_MESSAGE, boot_id as kernel_boot_id

    mirror = tmp_path / 'mirror'
    root = tmp_path / 'root'
    _write_synthetic_packages_mirror(root, mirror)
    static_dir = static_export(tmp_path / 'static')
    data_store = tmp_path / 'store'
    assert data_cli.main([
        'data', '--data-dir', str(data_store),
        'install',
        '--from', str(mirror),
        '--root', str(root),
        '--compose',
    ]) == 0
    monkeypatch.setattr(
        quickstart_cli,
        '_probe_compute_python',
        lambda _: (True, '3.11.8', {'numpy', 'scipy', 'cortech', 'numba', 'nibabel', 'simnibs'}),
    )

    ws_dir = tmp_path / 'real-ws'
    Workspace.open(str(ws_dir)).close()

    # B2 & B3: Symlinked --workspace and --data-dir resolve identically to Workspace.open and `data list`.
    ws_link = tmp_path / 'ws-link'
    ws_link.symlink_to(ws_dir)
    store_link = tmp_path / 'store-link'
    store_link.symlink_to(data_store)
    capsys.readouterr()
    rc_links = cli_main.main([
        'doctor',
        '--root', str(root),
        '--static', str(static_dir),
        '--data-dir', str(store_link),
        '--workspace', str(ws_link),
        '--json',
    ])
    rep_links = jsjson.parse(capsys.readouterr().out)
    assert rc_links == 0
    assert rep_links['ok'] is True
    assert rep_links['workspace']['valid'] is True
    assert rep_links['package_store']['exists'] is True
    assert rep_links['package_store']['package_count'] == 2

    # B1: Unreadable package directory inside D/packages is caught and reported as [FAIL] without traceback.
    if os.geteuid() != 0:
        blocked_pkg = data_store / 'packages/scalp-node-table'
        blocked_pkg.chmod(0o000)
        try:
            capsys.readouterr()
            rc_perm_json = cli_main.main([
                'doctor',
                '--root', str(root),
                '--static', str(static_dir),
                '--data-dir', str(data_store),
                '--workspace', str(ws_dir),
                '--json',
            ])
            rep_perm = jsjson.parse(capsys.readouterr().out)
            assert rc_perm_json == 1
            assert rep_perm['ok'] is False
            assert rep_perm['package_store']['error'] is not None

            rc_perm_txt = cli_main.main([
                'doctor',
                '--root', str(root),
                '--static', str(static_dir),
                '--data-dir', str(data_store),
                '--workspace', str(ws_dir),
            ])
            out_perm_txt = capsys.readouterr().out
            assert rc_perm_txt == 1
            assert '[FAIL] Package cache:' in out_perm_txt
            assert 'All required checks passed' not in out_perm_txt
        finally:
            blocked_pkg.chmod(0o755)

    # B4: Auto-detected workspace (via cwd AND via ~/eeglayoutlab-workspace) with corrupt queue.json fails with exit 1.
    corrupt_cwd_ws = tmp_path / 'corrupt-cwd-ws'
    Workspace.open(str(corrupt_cwd_ws)).close()
    (corrupt_cwd_ws / '.eeglayoutlab' / 'queue.json').write_text('{not json', encoding='utf-8')
    monkeypatch.chdir(corrupt_cwd_ws)
    capsys.readouterr()
    rc_bad_cwd = cli_main.main([
        'doctor',
        '--root', str(root),
        '--static', str(static_dir),
        '--data-dir', str(data_store),
    ])
    out_bad_cwd = capsys.readouterr().out
    assert rc_bad_cwd == 1
    assert '[FAIL] Workspace:' in out_bad_cwd
    assert 'All required checks passed' not in out_bad_cwd

    fake_home = tmp_path / 'fake-home'
    fake_home.mkdir()
    default_home_ws = fake_home / 'eeglayoutlab-workspace'
    Workspace.open(str(default_home_ws)).close()
    (default_home_ws / '.eeglayoutlab' / 'queue.json').write_text('{not json', encoding='utf-8')
    monkeypatch.setenv('HOME', str(fake_home))
    monkeypatch.chdir(fake_home)
    rc_bad_home = cli_main.main([
        'doctor',
        '--root', str(root),
        '--static', str(static_dir),
        '--data-dir', str(data_store),
    ])
    out_bad_home = capsys.readouterr().out
    assert rc_bad_home == 1
    assert '[FAIL] Workspace:' in out_bad_home
    assert 'All required checks passed' not in out_bad_home

    # B5a: Stale boot_id from before a reboot resolves residual `starting: True` & `worker_pid` without suggesting --clear-interrupted.
    current_boot = kernel_boot_id() or 'current-boot-session'
    stale_boot_ws = tmp_path / 'stale-boot-ws'
    Workspace.open(str(stale_boot_ws)).close()
    (stale_boot_ws / '.eeglayoutlab' / 'queue.json').write_text(
        jsjson.stringify({
            'schema': 'eeglayoutlab-queue/1',
            'sequence': 2,
            'boot_id': f'old-boot-before-{current_boot}',
            'tasks': [
                _valid_queue_task('t-start', 1, 'failed', message=INTERRUPTED_MESSAGE, starting=True),
                _valid_queue_task('t-pid', 2, 'failed', message=INTERRUPTED_MESSAGE, worker_pid=os.getpid()),
            ],
        }),
        encoding='utf-8',
    )
    stale_inspected = doctor_storage.inspect_workspace_readonly(
        str(stale_boot_ws),
        boot_id_fn=lambda: current_boot,
    )
    assert stale_inspected['valid'] is True
    assert stale_inspected['queue']['recovery_blocked'] is False
    assert stale_inspected['queue']['unconfirmed_starting_count'] == 0
    assert stale_inspected['queue']['blocked_pids'] == []
    assert stale_inspected['queue']['needs_attention'] is False
    assert stale_inspected['queue']['clear_hint'] is None

    # B5b: Same boot_id with a still-alive worker_pid blocks recovery, flags needs_attention, and warns to confirm worker stopped first.
    live_pid_ws = tmp_path / 'live-pid-ws'
    Workspace.open(str(live_pid_ws)).close()
    (live_pid_ws / '.eeglayoutlab' / 'queue.json').write_text(
        jsjson.stringify({
            'schema': 'eeglayoutlab-queue/1',
            'sequence': 1,
            'boot_id': current_boot,
            'tasks': [
                _valid_queue_task('t-live', 1, 'failed', message=INTERRUPTED_MESSAGE, worker_pid=os.getpid()),
            ],
        }),
        encoding='utf-8',
    )
    live_inspected = doctor_storage.inspect_workspace_readonly(
        str(live_pid_ws),
        boot_id_fn=lambda: current_boot,
    )
    assert live_inspected['valid'] is True
    assert live_inspected['queue']['recovery_blocked'] is True
    assert live_inspected['queue']['blocked_pids'] == [os.getpid()]
    assert live_inspected['queue']['needs_attention'] is True
    assert 'First confirm that no worker from an earlier run is still computing' in live_inspected['queue']['clear_hint']
    assert '--clear-interrupted' in live_inspected['queue']['clear_hint']

    if kernel_boot_id() is not None:
        capsys.readouterr()
        rc_live = cli_main.main([
            'doctor',
            '--root', str(root),
            '--static', str(static_dir),
            '--data-dir', str(data_store),
            '--workspace', str(live_pid_ws),
        ])
        out_live = capsys.readouterr().out
        assert rc_live == 0
        assert '[WARN] Workspace queue:' in out_live
        assert f'live worker group(s) ({os.getpid()})' in out_live
        assert 'First confirm that no worker from an earlier run is still computing' in out_live


@pytest.mark.parametrize('json_mode', [False, True])
def test_doctor_smoke_interrupted_ends_with_130_not_a_failed_calculation(tmp_path: Path, monkeypatch, capsys,
                                                                         json_mode: bool) -> None:
    """T41 (review of plan 0007, slice 7): a smoke calculation that Ctrl+C interrupted (its step said ``interrupted``
    and returned 130) ends ``doctor`` with 130, not as a calculation that did not match."""
    _write_synthetic_packages_mirror(tmp_path / 'source', tmp_path / 'mirror')
    root = tmp_path / 'source'
    static = static_export(tmp_path / 'static')
    monkeypatch.setattr(quickstart_cli, '_probe_compute_python',
                        lambda _: (True, '3.11', {'numpy', 'scipy', 'cortech', 'numba', 'nibabel'}))
    monkeypatch.setattr(quickstart_cli, 'inspect_data_readiness',
                        lambda *_: quickstart_cli.DataReadiness(True, 1, 1, True, (), ()))
    smoke: list[str] = []

    def interrupted(*args, **kwargs) -> int:
        smoke.append('ran')
        print('interrupted', file=sys.stderr, flush=True)
        return 130

    monkeypatch.setattr(quickstart_cli, 'run_smoke_examples', interrupted)
    capsys.readouterr()
    code = cli_main.main(['doctor', '--root', str(root), '--static', str(static), '--data-dir', str(tmp_path / 'data'),
                          '--smoke', *(['--json'] if json_mode else [])])
    captured = capsys.readouterr()
    assert smoke == ['ran'], captured.out
    assert code == 130
    assert 'did not match' not in captured.out + captured.err
    assert captured.err.count('interrupted') == 1


def test_doctor_calls_a_damaged_package_installed_but_damaged_and_reports_what_an_interrupted_install_left(
        tmp_path: Path, monkeypatch, capsys) -> None:
    """Fixes C and D (the 1.0.0 review of a clean installation) and findings 1, 4–6 of their review: an installed
    package whose file is of another size than its manifest says is "installed but damaged", with the command that
    removes and installs it again in the store and from the root doctor was given (``--data-dir``, ``--root``), never
    "missing" with an install that would do nothing; ``doctor --json`` names it in ``model_data.damaged_packages``.
    The folders an interrupted install left (of this host, by a process that has ended) are a warning with their
    size; those that may belong to an install that is still running (a name of 1.0.0 that changed lately) are named
    apart and left alone."""
    import shlex

    from eeglayoutlab.data.store import host_tag

    root = tmp_path / 'source'
    _write_synthetic_packages_mirror(root, tmp_path / 'mirror')
    static = static_export(tmp_path / 'static')
    store = tmp_path / 'store'
    assert data_cli.main(['data', '--data-dir', str(store), 'install', '--from', str(tmp_path / 'mirror'),
                          '--root', str(root)]) == 0
    monkeypatch.setattr(quickstart_cli, '_probe_compute_python',
                        lambda _: (True, '3.11', {'numpy', 'scipy', 'cortech', 'numba', 'nibabel'}))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))  # no workspace is looked for in the real home
    monkeypatch.chdir(tmp_path)
    doctor = ['doctor', '--root', str(root), '--static', str(static), '--data-dir', str(store)]
    capsys.readouterr()
    cli_main.main([*doctor, '--json'])
    assert jsjson.parse(capsys.readouterr().out)['model_data']['damaged_packages'] == []  # always there
    bank = data_cli.Store(store).find('base').path / 'results/v2/current_multiregion_bank.json'
    bank.chmod(0o644)
    bank.write_bytes(b'{}')
    ended = subprocess.Popen([sys.executable, '-c', 'pass'])
    ended.wait()
    left = store / f'packages/.staging-scalp-node-table-1.0.0-{host_tag()}-{ended.pid}-0123abcd'
    running = store / 'packages/.staging-head-ixi002-1.0.0-0123abcd'
    for folder, size in ((left, 2048), (running, 1024)):
        folder.mkdir()
        (folder / 'rows.npy').write_bytes(b'r' * size)
    assert cli_main.main(doctor) == 1
    out = capsys.readouterr().out
    data = f'.venv/bin/eeglayoutlab data --data-dir {shlex.quote(str(store))}'
    assert ('[WARN] Base model data: installed but damaged (results/v2/current_multiregion_bank.json: size 2, '
            f'manifest 14)\nRun this command from the source checkout.\n{data} remove base && {data} install base '
            f'--root {shlex.quote(str(root))} --from "/path/to/model-mirror"\nReplace /path/to/model-mirror with the '
            'model mirror directory or URL supplied by the maintainers.\n') in out
    assert 'Base model data: missing' not in out and '[ OK ] Base model data' not in out
    assert ('[WARN] Package cache: 1 folder(s) left by an interrupted install or removal, 2.0 KiB '
            f'({left.name}); the next eeglayoutlab data install or remove deletes them\n') in out
    assert ('[INFO] Package cache: 1 folder(s) of an install or removal that may still be running, 1.0 KiB '
            f'({running.name}); they are left alone\n') in out

    assert cli_main.main([*doctor, '--json']) == 1
    report = jsjson.parse(capsys.readouterr().out)
    assert report['ok'] is False and report['failures'] == 1
    assert report['model_data']['damaged_packages'] == ['base']
