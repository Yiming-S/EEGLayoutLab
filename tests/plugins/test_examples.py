"""The three example plugins (plan 0006, slice 11; design 0006, section 9; ``examples/plugins/``).

Each example is a pure-Python setuptools distribution with its entry point, a README, fixtures and expected results.
Here they are built into wheels from copies (offline, ``pip wheel --no-index --no-deps --no-build-isolation``) and
installed into a scratch environment (``probe_support.Scratch``), never into the checkout's own; there each passes
the whole conformance kit (``testing.check_distribution`` and ``eeglayoutlab plugins check``) and its own tests,
which reproduce its expected results (bit for bit on the platform they were recorded on).

The examples are no package data: no file of ``examples/plugins/`` is a resource of the package, enters its wheel
or its source distribution, or is a fifth example of ``eeglayoutlab examples``.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
import tarfile

import pytest

from eeglayoutlab.adapters import resources
from eeglayoutlab.cli import main as cli_main

from .probe_support import ROOT, Scratch, enable_directly, python

EXAMPLES = ROOT / 'examples/plugins'
# {directory: (distribution, module, group, entry point)}
PLUGINS = {
    'distance-noise': ('eeglayoutlab-example-distance-noise', 'eeglayoutlab_example_distance_noise', 'noise_models',
                       'example.distance_noise'),
    'nearest-spacing': ('eeglayoutlab-example-nearest-spacing', 'eeglayoutlab_example_nearest_spacing', 'metrics',
                        'example.nearest_spacing'),
    'bvef-format': ('eeglayoutlab-example-bvef', 'eeglayoutlab_example_bvef', 'coordinate_formats', 'example.bvef'),
}


def test_each_example_is_a_distribution_with_its_entry_point_readme_fixtures_and_expected_results():
    assert sorted(path.name for path in EXAMPLES.iterdir() if path.is_dir()) == sorted(PLUGINS)
    assert (EXAMPLES / 'README.md').is_file()
    for directory, (distribution, module, group, name) in PLUGINS.items():
        root = EXAMPLES / directory
        text = (root / 'pyproject.toml').read_text(encoding='utf-8')
        assert f'name = "{distribution}"' in text and f'[project.entry-points."eeglayoutlab.{group}"]' in text
        assert f'"{name}" = "{module}:' in text
        assert (root / 'README.md').is_file() and (root / 'src' / module / '__init__.py').is_file()
        assert list((root / 'tests/fixtures').iterdir()), directory
        expected = json.loads((root / 'tests/expected.json').read_text(encoding='utf-8'))
        assert expected['schema'] == 'eeglayoutlab-plugin-example-expected/1'
        assert expected['recorded_on']['platform'] == 'darwin-arm64' and expected['cases']
        # Pure Python, importing what a plugin may: the standard library, eeglayoutlab.plugins, numpy (a declared
        # dependency) and its own package.
        for source in (root / 'src').rglob('*.py'):
            for node in ast.walk(ast.parse(source.read_text(encoding='utf-8'))):
                if isinstance(node, ast.ImportFrom) and node.level:
                    continue  # its own package
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module]
                    for imported in names:
                        top = imported.split('.')[0]
                        assert top in sys.stdlib_module_names or top in ('numpy', module) \
                            or imported == 'eeglayoutlab.plugins', (source, imported)


@pytest.fixture(scope='module')
def installed(tmp_path_factory) -> tuple[Scratch, Path, dict]:
    root = tmp_path_factory.mktemp('examples')
    scratch = Scratch(root)
    # Built from copies, offline, with the setuptools this interpreter has (the dev extra pins it).
    build = root / 'build'
    for directory in PLUGINS:
        shutil.copytree(EXAMPLES / directory, build / directory,
                        ignore=shutil.ignore_patterns('__pycache__', '*.egg-info', 'build'))
    scratch.pip(scratch.environment('build-env'), 'wheel', '--no-index', '--no-deps', '--no-build-isolation', '-w',
                str(root / 'wheels'), *(str(build / directory) for directory in PLUGINS))
    wheels = {}
    for directory, (_, module, _, _) in PLUGINS.items():
        found = sorted((root / 'wheels').glob(f'{module}-*.whl'))
        assert len(found) == 1, found
        wheels[directory] = found[0]
    env = scratch.environment('env')
    scratch.pip(env, 'install', '--no-index', '--no-deps', *(str(path) for path in wheels.values()))
    return scratch, env, wheels


def test_each_wheel_holds_its_package_alone(installed):
    _, _, wheels = installed
    for directory, (distribution, module, _, _) in PLUGINS.items():
        with zipfile.ZipFile(wheels[directory]) as wheel:
            tops = {name.split('/')[0] for name in wheel.namelist()}
        assert tops == {module, f'{module}-1.0.0.dist-info'}, tops


def test_each_example_passes_the_whole_kit(installed):
    scratch, env, _ = installed
    code = '''
import json, sys
from eeglayoutlab.plugins import testing
out = {}
for distribution in json.loads(sys.argv[1]):
    try:
        testing.check_distribution(distribution)
        out[distribution] = None
    except AssertionError as error:
        out[distribution] = str(error)
print(json.dumps(out))
'''
    found = json.loads(scratch.run(env, code, json.dumps([item[0] for item in PLUGINS.values()]))
                       .strip().splitlines()[-1])
    assert found == {item[0]: None for item in PLUGINS.values()}, found


def test_plugins_check_passes_each_example(installed, capsys, tmp_path, monkeypatch):
    _, env, _ = installed
    data = tmp_path / 'data'
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(data))
    distributions = [item[0] for item in PLUGINS.values()]
    enable_directly(python(env), distributions)
    for distribution in distributions:
        code = cli_main.main(['plugins', 'check', distribution, '--root', str(ROOT), '--python', python(env),
                              '--data-dir', str(data)])
        out = capsys.readouterr().out
        assert code == 0 and out.rstrip().endswith('PASS') and 'FAIL' not in out, out
        assert '  kit processes: ok' in out and '  kit hash_seed: ok' in out


def test_each_example_reproduces_its_expected_results(installed, tmp_path):
    """Each example's own tests, run where it is installed: the kit, and its expected results from its fixtures."""
    _, env, _ = installed
    environment = {key: value for key, value in os.environ.items()
                   if key not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV')
                   and not key.startswith('EEGLAYOUTLAB_CODE')}
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    for directory in PLUGINS:
        copy = tmp_path / directory
        shutil.copytree(EXAMPLES / directory / 'tests', copy / 'tests')
        done = subprocess.run([str(env / 'bin/python'), '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests'],
                              cwd=copy, env=environment, capture_output=True, text=True, timeout=900)
        assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]
        assert ' passed' in done.stdout and 'skipped' not in done.stdout, done.stdout[-2000:]


def test_the_examples_are_no_package_data_and_no_fifth_example(tmp_path):
    assert not [name for name in resources.NAMES if 'plugins' in name]
    held = ROOT / 'src/eeglayoutlab/resources/examples'
    assert sorted(str(path.relative_to(held)) for path in held.rglob('*') if path.is_file()) == sorted(
        name[len('examples/'):] for name in resources.NAMES if name.startswith('examples/'))
    # The command's examples and the regression baseline's are the four, by name.
    for path in (ROOT / 'src/eeglayoutlab/cli/examples.py', ROOT / 'tests/regression/phase4_baseline.py'):
        named = {node.value for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                 if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value[:3] in (
                     '01-', '02-', '03-', '04-', '05-')}
        assert {name.split('/')[0] for name in named} == {'01-standard64', '02-compact-search', '03-cross-head',
                                                          '04-eight-channel'}, path
    # The package built from the checkout's files, the examples beside them: neither archive holds an example plugin.
    copy = tmp_path / 'checkout'
    copy.mkdir()
    for name in ('pyproject.toml', 'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md'):
        shutil.copy2(ROOT / name, copy / name)
    for name in ('src', 'examples'):
        shutil.copytree(ROOT / name, copy / name, ignore=shutil.ignore_patterns('__pycache__', '*.egg-info', 'outputs'))
    out = tmp_path / 'dist'
    # The directory is read first: setuptools' build_meta rewrites sys.argv as it builds.
    code = ('import sys\nfrom setuptools import build_meta\nout = sys.argv[1]\n'
            'built = [build_meta.build_sdist(out), build_meta.build_wheel(out)]\n'
            "print('\\n'.join(built))\n")
    environment = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}
    environment.pop('PYTHONPATH', None)
    done = subprocess.run([sys.executable, '-c', code, str(out)], cwd=copy, env=environment, capture_output=True,
                          text=True, timeout=900)
    assert done.returncode == 0, done.stderr[-3000:]
    sdist, wheel = done.stdout.strip().splitlines()[-2:]
    with tarfile.open(out / sdist) as archive:
        members = archive.getnames()
    with zipfile.ZipFile(out / wheel) as archive:
        members += archive.namelist()
    assert any(name.endswith('eeglayoutlab/resources/examples/expected.json') for name in members)
    assert not [name for name in members if 'examples/plugins' in name or 'eeglayoutlab_example' in name
                or 'example-distance' in name or name.endswith('.bvef')], members
