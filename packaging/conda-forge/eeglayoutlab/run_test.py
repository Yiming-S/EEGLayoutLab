"""Package test: the installed form without a scientific root (phase 4, slice 13, step 4). The package and its
resources in site-packages, the interface and the documentation in share/eeglayoutlab, the default root and
interpreter, the environment's rows, a worker's start, data install/verify and the command line."""
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

prefix_real = pathlib.Path(os.path.realpath(sys.prefix))
shared = pathlib.Path(sys.prefix) / 'share/eeglayoutlab'

import eeglayoutlab  # noqa: E402
from eeglayoutlab.adapters import resources  # noqa: E402
from eeglayoutlab.data.index import load_index  # noqa: E402
from eeglayoutlab.data.store import code_version  # noqa: E402
from eeglayoutlab.jobs import launch  # noqa: E402
from eeglayoutlab.jobs.identity import _environment_rows  # noqa: E402
from eeglayoutlab.jobs.runtime import (  # noqa: E402
    checkout_root, default_repository_root, docs_dir, installed_environment, installed_form, interface_dir,
    legacy_root, package_root, runtime_config,
)
from eeglayoutlab.workers import closure  # noqa: E402

installed = pathlib.Path(eeglayoutlab.__file__).resolve().parent
site = installed.parent

# No scientific root: the installed root of 0.3 and earlier is not made, the package is in no checkout, and no compact_eeg is left.
assert not (shared / 'root').exists(), 'a scientific root in the environment'
assert checkout_root() is None, f'{installed} is in a checkout'
assert site.name == 'site-packages', site
assert importlib.util.find_spec('compact_eeg') is None, 'a compact_eeg package is importable'

# The interface and the documentation beside the package, where serve finds them (jobs.runtime.interface_dir and
# docs_dir), without the .br/.gz sidecars of the build: the service never serves them (server/static.py).
web = shared / 'web'
assert (web / 'index.html').is_file(), 'the interface is not installed'
assert (web / 'THIRD_PARTY_WEB_LICENSES.txt').is_file(), 'the web licenses are not installed'
sidecars = [p for p in web.rglob('*') if p.suffix in ('.br', '.gz')]
assert not sidecars, f'precompressed sidecars in the interface: {sidecars[:3]}'
if (shared / 'docs').exists():  # built when mkdocs is available (build.sh)
    assert (shared / 'docs/index.html').is_file(), 'the documentation site has no index.html'

# Every resource is package data, read where the code is.
assert all((installed / 'resources' / name).is_file() for name in resources.NAMES), 'resources not installed'
# The package is typed (PEP 561), so that a plugin's author can check it against eeglayoutlab.plugins.
assert (installed / 'py.typed').is_file(), 'py.typed is not installed'

expected_version = os.environ.get('EEG_PACKAGE_VERSION', '1.1.0')
assert code_version() == expected_version, f'{code_version()} != {expected_version}'
pkg_index = load_index(pathlib.Path(resources.path('data/packages.json')))
assert len(pkg_index.entries) >= 2 and 'base' in pkg_index.by_name

# The default root is the package's resources, which is the installed form; the worker interpreter is the
# environment's own, with no --root or EEG_COMPUTE_PYTHON.
clean_env = {k: v for k, v in os.environ.items() if k not in ('EEG_REPOSITORY_ROOT', 'EEG_COMPUTE_PYTHON')}
root = package_root()
assert root == os.path.realpath(installed / 'resources') == os.path.realpath(resources.base(None)), root
assert default_repository_root() == root and installed_form(root)
cfg = runtime_config(root, env=clean_env)
expected_py = str(prefix_real / 'bin/python')
assert cfg.python == expected_py, f'{cfg.python} != {expected_py}'
assert cfg.native_python == expected_py, f'{cfg.native_python} != {expected_py}'
assert installed_environment(root) == str(prefix_real)
assert interface_dir(root) == str(prefix_real / 'share/eeglayoutlab/web')
assert docs_dir(root) == str(prefix_real / 'share/eeglayoutlab/docs')
assert legacy_root(root) is None, 'records of 0.3 or earlier in a new environment'

rows = _environment_rows(str(prefix_real), expected_py)
assert rows[0] == 'environment:bin/python', rows[:3]
for required_pkg in ('cortech', 'nibabel', 'numba', 'numpy', 'scipy', 'llvmlite'):
    assert any(required_pkg in row and ('METADATA' in row or 'PKG-INFO' in row) for row in rows), (
        f'missing metadata row for {required_pkg} in {rows}'
    )

# The runtime of a key (phase 4, slice 10): the platform and the numerical distributions of the environment's
# interpreter by version and build, read by the package's own file, and no path.
from eeglayoutlab.jobs.fingerprint import runtime_identity  # noqa: E402
fp = runtime_identity(expected_py, root, True)
assert isinstance(fp, dict) and fp.get('platform') and isinstance(fp.get('distributions'), dict), fp
assert {'python', 'numpy', 'scipy'} <= set(fp['distributions']), fp
assert str(prefix_real) not in repr(fp), fp

# The code a key hashes is the installed package's: every module of every worker's import closure and the resources
# they declare (slice 13, step 3), and the manifest is the closure of the installed sources (phase 4 plan, slice 5).
closures = closure.recorded(site)['workers']
assert len(closures) >= 14, sorted(closures)
for name in closures:
    declared = [f'{resources.DIRECTORY}/{resource}' for resource in closure.resources(name, site)]
    assert list(closure.digests(name, site)) == [*closures[name], *declared], name
assert closure.main(['--source', str(site), '--check']) == 0, 'the manifest is not the closure of the package'

# The service starts a worker with its code tree, site-packages, named and not put on the import path, through the
# loader that imports the installed package alone (jobs.launch.LOADER): the worker imports the installed package and
# computes on the root the service names, under the environment's interpreter or another one.
script = launch.worker('eeg_data')
assert launch.target(root, script) == ['-c', launch.LOADER, 'eeglayoutlab.workers.eeg_data']
assert launch.code_tree(root) == str(site), launch.code_tree(root)
worker_env = launch.environment(root, script, clean_env)
assert worker_env.get('PYTHONPATH') == clean_env.get('PYTHONPATH'), worker_env.get('PYTHONPATH')
probe = (
    'import sys, pathlib, eeglayoutlab, eeglayoutlab.workers.eeg_data as worker, eeglayoutlab.adapters.paths as p; '
    'assert pathlib.Path(eeglayoutlab.__file__).resolve() == pathlib.Path(sys.argv[1]) / "__init__.py", '
    'eeglayoutlab.__file__; '
    'assert worker.ROOT == p.PROJECT_ROOT == pathlib.Path(sys.argv[2]), (worker.ROOT, p.PROJECT_ROOT)'
)
subprocess.run([cfg.python, '-c', probe, str(installed), root], check=True, cwd=root, env=worker_env)
# An interpreter that has no eeglayoutlab of its own (here the environment's without its site-packages, -S) runs the
# package's module through the loader.
loaded = subprocess.run([cfg.python, '-S', '-u', '-c', launch.LOADER, 'eeglayoutlab.adapters.resources', '--help'],
                        cwd=root, env=worker_env, capture_output=True, text=True)
assert loaded.returncode == 0 and 'usage' in loaded.stdout, (loaded.returncode, loaded.stderr)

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
    fixture = b'a file of the package test\n'
    (sci / 'data/external/fixture').mkdir(parents=True)
    (sci / 'data/external/fixture/file.txt').write_bytes(fixture)
    (sci / 'data/manifest.json').write_text(json.dumps({
        'schema_version': 'eeglayoutlab-data-bundle/1',
        'bundle_id': 'pkg-test',
        'files': [{
            'path': 'data/external/fixture/file.txt',
            'size_bytes': len(fixture),
            'sha256': hashlib.sha256(fixture).hexdigest(),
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

    # Pure-Python coordinate design & SVG export work in the installed environment without Node or model data, from
    # the example's input among the resources.
    design_out = tmp_path / 'std64.json'
    svg_dir = tmp_path / 'svg-out'
    subprocess.run(
        [eeg_bin, 'design', resources.path('examples/01-standard64/standard64-labels.tsv'),
         '--name', 'standard64', '--out', str(design_out)],
        env=environment, check=True, capture_output=True, text=True,
    )
    subprocess.run(
        [eeg_bin, 'export', str(design_out), '--format', 'svg', '--out-dir', str(svg_dir)],
        env=environment, check=True, capture_output=True, text=True,
    )
    assert (svg_dir / 'layout.svg').is_file()

print('layout without a scientific root, default root, interpreter, environment rows, worker start, data verify and '
      'CLI verified')
