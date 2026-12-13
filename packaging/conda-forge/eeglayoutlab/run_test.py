"""Package test: design 0002's installed root, interpreter, environment identity rows, data install/verify and CLI."""
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

prefix_real = pathlib.Path(os.path.realpath(sys.prefix))
root = pathlib.Path(sys.prefix) / 'share/eeglayoutlab/root'
root_real = pathlib.Path(os.path.realpath(root))

for relative in (
    'src/eeglayoutlab/adapters/paths.py',
    'src/eeglayoutlab/workflows/design_evaluation.py',
    'src/eeglayoutlab/__init__.py',
    'src/eeglayoutlab/core/metrics/metrics.py',
    'src/eeglayoutlab/workers/__init__.py',
    'src/eeglayoutlab/workers/design_evaluation.py',
    'src/eeglayoutlab/workers/run_local_radius_compute.py',
    'src/eeglayoutlab/workers/build_head_package.py',
    'src/eeglayoutlab/workers/build_scalp_node_table.py',
    'configs/ernie_fem_point_pilot.json',
    'data/manifest.json',
    'data/packages.json',
    'data/SOURCES.md',
    'webapp/public/models/ernie/source-roi.json',
    'webapp/public/data/ernie-mni-mapping.json',
    'webapp/dist/client/index.html',
    'examples/expected.json',
):
    assert (root / relative).is_file(), f'missing {relative}'
assert not list(root.rglob('__pycache__')), 'bytecode in the root tree'
# The build's .br/.gz sidecars are left out (build.sh): the service never serves them (server/static.py).
sidecars = [p for p in (root / 'webapp/dist/client').rglob('*') if p.suffix in ('.br', '.gz')]
assert not sidecars, f'precompressed sidecars in the interface: {sidecars[:3]}'

# No compact_eeg since 1.0: the science is modules of eeglayoutlab, and a worker runs the root's copy (below).
assert importlib.util.find_spec('compact_eeg') is None, 'a compact_eeg package is importable'
assert not (root / 'src/compact_eeg').exists(), 'a compact_eeg package in the root tree'

from eeglayoutlab.data.index import load_index  # noqa: E402
from eeglayoutlab.data.store import code_version  # noqa: E402
from eeglayoutlab.jobs.identity import _environment_rows  # noqa: E402
from eeglayoutlab.jobs.runtime import default_repository_root, installed_environment, runtime_config  # noqa: E402

expected_version = os.environ.get('EEG_PACKAGE_VERSION', '0.3.0')
assert code_version() == expected_version, f'{code_version()} != {expected_version}'
pkg_index = load_index(root / 'data/packages.json')
assert len(pkg_index.entries) >= 2 and 'base' in pkg_index.by_name

# Design 0002: default root, worker interpreter and environment identity rows without --root or EEG_COMPUTE_PYTHON.
clean_env = {k: v for k, v in os.environ.items() if k not in ('EEG_REPOSITORY_ROOT', 'EEG_COMPUTE_PYTHON')}
assert pathlib.Path(default_repository_root()) == root_real
cfg = runtime_config(str(root_real), env=clean_env)
expected_py = str(prefix_real / 'bin/python')
assert cfg.python == expected_py, f'{cfg.python} != {expected_py}'
assert cfg.native_python == expected_py, f'{cfg.native_python} != {expected_py}'
assert installed_environment(str(root_real)) == str(prefix_real)

rows = _environment_rows(str(prefix_real), expected_py)
assert rows[0] == 'environment:bin/python', rows[:3]
for required_pkg in ('cortech', 'nibabel', 'numba', 'numpy', 'scipy', 'llvmlite'):
    assert any(required_pkg in row and ('METADATA' in row or 'PKG-INFO' in row) for row in rows), (
        f'missing metadata row for {required_pkg} in {rows}'
    )

# The runtime of a key (phase 4, slice 10): the platform and the numerical distributions of the environment's
# interpreter by version and build, read by the root's own file, and no path.
from eeglayoutlab.jobs.fingerprint import runtime_identity  # noqa: E402
fp = runtime_identity(expected_py, str(root_real), True)
assert isinstance(fp, dict) and fp.get('platform') and isinstance(fp.get('distributions'), dict), fp
assert {'python', 'numpy', 'scipy'} <= set(fp['distributions']), fp
assert str(prefix_real) not in repr(fp), fp

# The service starts a worker as a module with R/src first on the import path (jobs.launch): the worker that runs
# is R's copy, which is the installed package's file byte for byte, and it finds R from that package's place.
from eeglayoutlab.jobs import launch  # noqa: E402
import eeglayoutlab  # noqa: E402

from eeglayoutlab.adapters import resources  # noqa: E402
from eeglayoutlab.workers import closure  # noqa: E402

installed = pathlib.Path(eeglayoutlab.__file__).resolve().parent
# R holds every module of every worker's import closure, which a key hashes and the worker imports there, and the
# manifest is the closure of R's own sources (phase 4 plan, slice 5).
closures = closure.recorded(root / 'src')['workers']
assert len(closures) >= 14, sorted(closures)
for name in closures:  # the modules, then the resources they declare (slice 13, step 3)
    declared = [f'{resources.DIRECTORY}/{resource}' for resource in closure.resources(name, root / 'src')]
    assert list(closure.digests(name, root / 'src')) == [*closures[name], *declared], name
assert closure.main(['--source', str(root / 'src'), '--check']) == 0, 'the manifest is not the closure of R/src'
# Of eeglayoutlab, R holds the package's own file, the workers and the science modules that the closures name
# (slices 6 and 7) and the package's resources, which a worker reads where its code is (slice 13), each the
# installed package's file byte for byte, and nothing of the task system.
named = {root / 'src' / path for name in closures for module, path in closure.files(name, root / 'src').items()
         if module.split('.')[0] == 'eeglayoutlab'}
shipped = {root / 'src' / resources.DIRECTORY / name for name in resources.NAMES}
assert all((installed / 'resources' / name).is_file() for name in resources.NAMES), 'resources not installed'
copies = sorted(named | shipped | set((root / 'src/eeglayoutlab/workers').glob('*.py'))
                | {root / 'src/eeglayoutlab/workers/closures.json'})
assert len(copies) > 30 and root / 'src/eeglayoutlab/__init__.py' in copies, copies
for copy in copies:
    original = installed / copy.relative_to(root / 'src/eeglayoutlab')
    assert copy.read_bytes() == original.read_bytes(), f'{copy} differs from {original}'
held = {path for path in (root / 'src/eeglayoutlab').rglob('*') if path.is_file() and '__pycache__' not in path.parts}
assert held == set(copies), f'more than the workers and their closures in R: {sorted(held - set(copies))}'
assert sorted(p.name for p in (root / 'src/eeglayoutlab').iterdir() if p.name != '__pycache__') == [
    '__init__.py', 'adapters', 'core', 'forward', 'resources', 'workers', 'workflows'], \
    'more than the workers, the science and the resources in R'
script = launch.worker('eeg_data')
probe = (
    'import sys, pathlib, eeglayoutlab, eeglayoutlab.workers.eeg_data as worker, eeglayoutlab.adapters.paths as p; '
    'root = pathlib.Path(sys.argv[1]).resolve(); '
    'assert pathlib.Path(eeglayoutlab.__file__).resolve() == root / "src/eeglayoutlab/__init__.py", eeglayoutlab.__file__; '
    'assert worker.ROOT == root == p.PROJECT_ROOT, (worker.ROOT, p.PROJECT_ROOT)'
)
assert launch.target(str(root_real), script) == ['-m', 'eeglayoutlab.workers.eeg_data']
subprocess.run([sys.executable, '-c', probe, str(root)], check=True, cwd=str(root_real),
               env=launch.environment(str(root_real), script, clean_env))

eeg_bin = str(pathlib.Path(sys.prefix) / 'bin/eeglayoutlab')
if not os.path.isfile(eeg_bin):
    eeg_bin = 'eeglayoutlab'

with tempfile.TemporaryDirectory() as tmp:
    tmp_path = pathlib.Path(tmp)
    data_dir = tmp_path / 'data-store'
    environment = {**clean_env, 'EEGLAYOUTLAB_DATA_DIR': str(data_dir)}

    listed = subprocess.run([eeg_bin, 'data', 'list'], env=environment, check=True,
                            capture_output=True, text=True).stdout
    assert 'No packages are installed.' in listed, listed

    # Compose is a checkout's tool: the installed form, which reads its packages where they are installed, refuses
    # it, also as a dry run (phase 4, slice 13, step 4).
    composed = subprocess.run([eeg_bin, 'data', 'compose', '--dry-run'], env=environment,
                              capture_output=True, text=True)
    assert composed.returncode == 2 and 'is the installed application' in composed.stderr, composed.stderr

    # Build a synthetic fixture package, install it with --no-compose, and verify SHA-256 integrity.
    sci = tmp_path / 'fixture-science'
    (sci / 'results/v2').mkdir(parents=True)
    src_bytes = (root / 'data/SOURCES.md').read_bytes()
    (sci / 'data').mkdir(parents=True)
    (sci / 'data/SOURCES.md').write_bytes(src_bytes)
    (sci / 'data/manifest.json').write_text(json.dumps({
        'schema_version': 'eeglayoutlab-data-bundle/1',
        'bundle_id': 'pkg-test',
        'files': [{
            'path': 'data/SOURCES.md',
            'size_bytes': len(src_bytes),
            'sha256': hashlib.sha256(src_bytes).hexdigest(),
        }],
    }), encoding='utf-8')
    built = tmp_path / 'built-pkgs'
    subprocess.run(
        [eeg_bin, 'data', 'build', '--root', str(sci), '--out', str(built), '--only', 'base', '--archive', 'base'],
        env=environment, check=True, capture_output=True, text=True,
    )
    subprocess.run(
        [eeg_bin, 'data', 'install', str(built / 'base-1.0.0.json'), '--no-compose', '--any-code-version'],
        env=environment, check=True, capture_output=True, text=True,
    )
    verified = subprocess.run(
        [eeg_bin, 'data', 'verify', 'base'],
        env=environment, check=True, capture_output=True, text=True,
    ).stdout
    assert 'base-1.0.0: intact' in verified, verified

    # Pure-Python coordinate design & SVG export work in the installed environment without Node or model data.
    design_out = tmp_path / 'std64.json'
    svg_dir = tmp_path / 'svg-out'
    subprocess.run(
        [eeg_bin, 'design', str(root / 'examples/01-standard64/standard64-labels.tsv'),
         '--name', 'standard64', '--out', str(design_out)],
        env=environment, check=True, capture_output=True, text=True,
    )
    subprocess.run(
        [eeg_bin, 'export', str(design_out), '--format', 'svg', '--out-dir', str(svg_dir)],
        env=environment, check=True, capture_output=True, text=True,
    )
    assert (svg_dir / 'layout.svg').is_file()

print('layout, default root, interpreter, environment rows, data verify and CLI verified as in design 0002')
