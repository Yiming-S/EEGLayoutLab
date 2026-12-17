"""The example plugins in the four CI tiers (plan 0006, slice 12; design 0006, P16).

``scripts/plugin_examples.py`` does each tier's work and the workflows call it:

- ``checks.yml``: the plugin tests run in the Python job, where a missing tool fails them (``EEG_REQUIRE_SCHEMA_PARITY``
  set there): an install never skips (``install_support``), and nor do the plugin tests that need Node or the
  service extra. After them the web bundle is built without and with the examples installed and enabled, and the two
  are the same bytes (``bundle``).
- ``package.yml``: a job builds the three wheels, and the installed environment, with ``pip`` of its own, installs,
  enables and checks them and runs the three groups through its command line, Python interface and service
  (``installed``).
- ``data.yml``: the examples are installed into the table environment and run on real data against their records
  (``tests/plugins/test_examples_real_data.py``).
- ``browser.yml``: they are installed and enabled before the writable precompute, the fixture builder computes their
  three groups (``--plugins``), and Chrome opens them under ``--cache-only`` (``check-plugins-browser.mjs``).

Here: the workflows' steps, the script's offline wheels and installs into an interpreter without pip, its refusal of a
first build with the examples present, its comparison of two bundles, and the no-skip rule, each in a scratch
environment or a pytest of its own.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import time
import tomllib
from typing import Iterable, Optional
import zipfile

import pytest

import plugin_examples

from .probe_support import ROOT, Scratch

WORKFLOWS = ROOT / '.github/workflows'


def _workflow(name: str) -> dict:
    import yaml  # type: ignore[import-untyped]

    return yaml.safe_load((WORKFLOWS / name).read_text(encoding='utf-8'))


def _runs(job: dict) -> list[str]:
    return [step.get('run', '') for step in job['steps']]


def _index(job: dict, text: str) -> int:
    found = [index for index, run in enumerate(_runs(job)) if text in run]
    assert len(found) == 1, (text, found)
    return found[0]


# --- The workflows -----------------------------------------------------------------------------------------------

def test_the_fast_tier_compares_the_bundle_after_the_tests():
    job = _workflow('checks.yml')['jobs']['python']
    tests = _index(job, "python -m pytest -m 'not data_bundle and not native_runtime'")
    assert job['steps'][tests]['env']['EEG_REQUIRE_SCHEMA_PARITY'] == '1'
    compared = _index(job, 'scripts/plugin_examples.py bundle')
    # After the tests, which must not see the examples installed in their interpreter.
    assert compared > tests
    step = job['steps'][compared]
    assert 'RUNNER_TEMP' in step['env']['EEGLAYOUTLAB_DATA_DIR'] or 'runner.temp' in step['env']['EEGLAYOUTLAB_DATA_DIR']
    assert '--python' in step['run']
    # The interface job is unchanged: it builds once and compares nothing.
    assert not any('plugin_examples' in run for run in _runs(_workflow('checks.yml')['jobs']['interface']))


def test_the_package_tier_builds_the_wheels_and_runs_them_installed():
    workflow = _workflow('package.yml')
    assert set(workflow['jobs']) == {'build-packages', 'example-wheels', 'verify-installed'}
    wheels = workflow['jobs']['example-wheels']
    built = wheels['steps'][_index(wheels, 'scripts/plugin_examples.py wheels')]
    uploaded = [step for step in wheels['steps'] if str(step.get('uses', '')).startswith('actions/upload-artifact')]
    assert len(uploaded) == 1 and uploaded[0]['with']['name'] == 'plugin-example-wheels'
    assert uploaded[0]['with']['if-no-files-found'] == 'error'
    assert '--offline' in built['run']  # with the dev extra's setuptools (below)
    verify = workflow['jobs']['verify-installed']
    assert sorted(verify['needs']) == ['build-packages', 'example-wheels']
    # The script is kept before the checkout is removed; the installed environment gets pip explicitly.
    meta = _runs(verify)[_index(verify, 'rm -rf checkout-meta')]
    assert meta.index('checkout-meta/scripts/plugin_examples.py') < meta.index('rm -rf checkout-meta')
    created = _runs(verify)[_index(verify, 'micromamba create -y -p "$RUNNER_TEMP/eeg-installed"')]
    assert created.split()[-2:] == ['eeglayoutlab', 'pip']
    examples = _index(verify, '"$EEG_BIN" examples run')
    form = _index(verify, 'plugin_examples.py" installed')
    assert form > examples
    run = _runs(verify)[form]
    assert '"$RUNNER_TEMP/eeg-installed/bin/python"' in run and '--prefix "$RUNNER_TEMP/eeg-installed"' in run
    assert '--wheels "$RUNNER_TEMP/artifacts/plugin-example-wheels"' in run
    assert 'export EEGLAYOUTLAB_DATA_DIR="$HOME/eeglayoutlab-data-store"' in run
    assert 'checkout' not in run.replace('checkout-meta', '')


def test_the_data_tier_runs_the_examples_on_real_data_after_its_other_steps():
    job = _workflow('data.yml')['jobs']['data']
    steps = _runs(job)
    examples = _index(job, 'eeglayoutlab examples run --skip-cross-head')
    plugins = _index(job, 'tests/plugins/test_examples_real_data.py')
    # The last step only reports the job's result (PASS or FAIL) in its summary.
    assert plugins == len(steps) - 2 > examples
    assert job['steps'][-1]['if'] == 'always()' and 'GITHUB_STEP_SUMMARY' in steps[-1]
    run = steps[plugins]
    assert 'scripts/plugin_examples.py wheels' in run and '--offline' in run
    assert 'scripts/plugin_examples.py install --python "$COMPUTE"' in run
    assert '.runtime/compute-linux-64/bin/python' in run and 'compute-macos-arm64/bin/python' in run
    assert 'EEG_PLUGIN_EXAMPLES_PYTHON="$COMPUTE"' in run and "-m data_bundle" in run
    # The host interpreter runs the test, which computes in the table environment.
    assert 'python -m pytest tests/plugins/test_examples_real_data.py' in run


def test_the_browser_tier_installs_the_examples_before_the_precompute_and_opens_them_cached():
    job = _workflow('browser.yml')['jobs']['browser']
    steps = _runs(job)
    installed = _index(job, 'scripts/plugin_examples.py install')
    precompute = _index(job, 'build-browser-fixtures.mjs')
    chrome = _index(job, 'check-coordinate-review-browser.mjs')
    assert installed < precompute < chrome
    assert '--enable' in steps[installed] and '--root "$GITHUB_WORKSPACE"' in steps[installed]
    assert 'compute-linux-64/bin/python' in steps[installed] and 'compute-macos-arm64/bin/python' in steps[installed]
    assert '--plugins' in steps[precompute]
    assert 'node scripts/check-plugins-browser.mjs --cache-only' in steps[chrome]
    builder = (ROOT / 'webapp/scripts/build-browser-fixtures.mjs').read_text(encoding='utf-8')
    assert "args[i] === '--plugins'" in builder and 'EEG_PLUGIN_NOISE_KEY' in builder
    assert (ROOT / 'webapp/scripts/check-plugins-browser.mjs').is_file()


# --- The script --------------------------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def wheels(tmp_path_factory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp('wheels')
    environment = os.environ.copy()
    # Offline, with the setuptools of this interpreter (the dev extra pins it), as the data tier builds them.
    done = subprocess.run([sys.executable, str(ROOT / 'scripts/plugin_examples.py'), 'wheels', str(out), '--offline'],
                          capture_output=True, text=True, env=environment, timeout=600)
    assert done.returncode == 0, done.stdout + done.stderr
    found = plugin_examples.wheels_in(out)
    assert [str(path) for path in found.values()] == done.stdout.split('PASS')[0].strip().splitlines()[-3:]
    return found


def test_the_script_builds_one_wheel_of_each_example_holding_its_package_alone(wheels):
    assert sorted(wheels) == sorted(plugin_examples.EXAMPLES)
    for directory, (distribution, module, _, _) in plugin_examples.EXAMPLES.items():
        assert wheels[directory].name == f'{module}-1.0.0-py3-none-any.whl'
        with zipfile.ZipFile(wheels[directory]) as wheel:
            assert {name.split('/')[0] for name in wheel.namelist()} == {module, f'{module}-1.0.0.dist-info'}
    # And the examples' directories are left as they were: copies were built.
    for directory in plugin_examples.EXAMPLES:
        assert not list((plugin_examples.EXAMPLES_DIRECTORY / directory).glob('**/*.egg-info'))
        assert not (plugin_examples.EXAMPLES_DIRECTORY / directory / 'build').exists()


def test_the_script_installs_into_an_interpreter_without_pip(wheels, tmp_path):
    scratch = Scratch(tmp_path)
    env = scratch.environment('compute')  # python -m venv --without-pip
    python = str(env / 'bin/python')
    assert not list(scratch.site(env).glob('pip*'))
    assert plugin_examples.installed_versions(python) == {name: None for name in plugin_examples.DISTRIBUTIONS}
    plugin_examples.install(python, wheels.values())
    assert plugin_examples.installed_versions(python) == {name: plugin_examples.VERSION for name in plugin_examples.DISTRIBUTIONS}


def test_the_bundle_check_refuses_a_first_build_with_the_examples_present(wheels, tmp_path, monkeypatch):
    scratch = Scratch(tmp_path)
    env = scratch.environment('present')
    plugin_examples.install(str(env / 'bin/python'), [wheels['nearest-spacing']])
    built = []
    monkeypatch.setattr(plugin_examples, 'build_bundle', lambda *arguments: built.append(arguments))
    with pytest.raises(plugin_examples.Failure, match='eeglayoutlab-example-nearest-spacing'):
        plugin_examples.bundle(str(env / 'bin/python'), tmp_path)
    assert built == []


def test_the_bundle_check_and_the_runs_need_a_data_directory_of_their_own(monkeypatch, tmp_path):
    monkeypatch.delenv('EEGLAYOUTLAB_DATA_DIR')
    for call in (lambda: plugin_examples.bundle(sys.executable, None),
                 lambda: plugin_examples.run(tmp_path, sys.executable, tmp_path / 'work'),
                 lambda: plugin_examples.installed(tmp_path, tmp_path, tmp_path / 'work')):
        with pytest.raises(plugin_examples.Failure, match='EEGLAYOUTLAB_DATA_DIR'):
            call()
    assert list(tmp_path.iterdir()) == []


def test_two_bundles_are_compared_by_every_file_name_and_byte(tmp_path):
    def tree(name: str, files: dict[str, bytes]) -> Path:
        for relative, data in files.items():
            (tmp_path / name / relative).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name / relative).write_bytes(data)
        return tmp_path / name

    same = {'index.html': b'<html>', '_next/static/a.js': b'a', 'models/x.bin.br': b'\x00\x01'}
    a, b = plugin_examples.digest(tree('a', same)), plugin_examples.digest(tree('b', same))
    assert a == b and sorted(a) == sorted(same)
    assert plugin_examples.differences(a, b) == []
    changed = plugin_examples.digest(tree('c', {**same, '_next/static/a.js': b'b', 'extra.txt': b''}))
    del changed['models/x.bin.br']
    assert plugin_examples.differences(a, changed) == [
        'only without the examples: models/x.bin.br', 'only with the examples: extra.txt',
        'differs: _next/static/a.js']
    (tmp_path / 'link').mkdir()
    (tmp_path / 'link/index.html').symlink_to(tmp_path / 'a/index.html')
    with pytest.raises(plugin_examples.Failure, match='link'):
        plugin_examples.digest(tmp_path / 'link')


def test_both_builds_take_one_build_id_and_deployment_id():
    """Without them no two builds of one tree are the same bytes: vinext draws a random build ID (a directory and the
    manifests and pages that name it) and a random RSC compatibility ID. The web app's configuration takes the build
    ID from ``EEG_WEB_BUILD_ID`` and keeps the random one without it."""
    config = (ROOT / 'webapp/next.config.ts').read_text(encoding='utf-8')
    assert "generateBuildId: async () => process.env.EEG_WEB_BUILD_ID?.trim() || null" in config
    assert "output: 'export'" in config
    environment = plugin_examples.build_environment(sys.executable)
    assert environment['EEG_WEB_BUILD_ID'] == environment['NEXT_DEPLOYMENT_ID'] == plugin_examples.BUILD_ID
    assert environment['PATH'].split(os.pathsep)[0] == str(Path(sys.executable).parent)


@pytest.mark.parametrize('fails', [False, True])
def test_the_bundle_check_leaves_the_tree_as_npm_run_build_does(wheels, tmp_path, monkeypatch, fails):
    """The deployment ID moves the fonts' addresses (``/_next/static/fonts/...?dpl=``), so neither checked build may
    be left to be served: a plain ``npm run build`` follows, also after a failure."""
    scratch = Scratch(tmp_path)
    python = str(scratch.environment('absent') / 'bin/python')
    directory = next(iter(wheels.values())).parent
    builds, plain = [], []

    def build_bundle(environment: dict) -> dict:
        builds.append(environment['NEXT_DEPLOYMENT_ID'])
        if fails and len(builds) == 2:
            raise plugin_examples.Failure('the second build failed')
        return {'index.html': 'same'}

    real_run = plugin_examples._run

    def run(command: list, **keywords):
        if command[0] != 'npm':
            return real_run(command, **keywords)
        environment = keywords['environment']
        plain.append((command, 'NEXT_DEPLOYMENT_ID' in environment, 'EEG_WEB_BUILD_ID' in environment,
                      keywords['cwd']))

    monkeypatch.setattr(plugin_examples, 'build_bundle', build_bundle)
    monkeypatch.setattr(plugin_examples, 'enable', lambda *arguments, **keywords: None)
    monkeypatch.setattr(plugin_examples, '_run', run)
    monkeypatch.setattr(plugin_examples, 'install', lambda *arguments: None)
    monkeypatch.delenv('NEXT_DEPLOYMENT_ID', raising=False)
    if fails:
        with pytest.raises(plugin_examples.Failure, match='second build'):
            plugin_examples.bundle(python, directory)
    else:
        plugin_examples.bundle(python, directory)
    assert builds == [plugin_examples.BUILD_ID] * 2
    assert plain == [(['npm', 'run', 'build'], False, False, ROOT / 'webapp')]


def test_the_records_of_real_data_are_compared_as_slice_11_settled():
    """A metric's outputs bit for bit where platform and numpy are the recorded ones, elsewhere within a relative
    1e-12; the host's numbers within 1e-6 everywhere (as examples/expected.json); the design, requests, names and the
    files written exact everywhere."""
    design = {'name': 'plugin examples 16', 'xyz_mm': [[1.0, 2.0, 3.0]]}
    case = {'name': 'scope region', 'extension_metrics': [{'id': 'example.nearest_spacing', 'options': {}}],
            'outputs': {'nearest_median_mm': 56.5, 'nearest_min_mm': None}, 'nominal': {'field_relative': 0.9}}
    files = {'name': 'write defaults', 'options': {}, 'files': {'a.bvef': '0' * 64}}
    here = {'platform': 'darwin-arm64', 'python': '3.11.14', 'numpy': '2.3.0'}
    record = {'schema': 'eeglayoutlab-plugin-example-real-data/1', 'recorded_on': here,
              'design': plugin_examples._design_summary(design), 'cases': [case, files]}
    compare = plugin_examples.compare
    assert compare('x', record, [case, files], design, here) == []
    elsewhere = {**here, 'platform': 'linux-x86_64'}
    host = {**case, 'nominal': {'field_relative': 0.9 + 9e-7}}
    own = {**case, 'outputs': {'nearest_median_mm': 56.5 * (1 + 9e-13), 'nearest_min_mm': None}}
    assert compare('x', record, [host, files], design, elsewhere) == []
    assert compare('x', record, [own, files], design, elsewhere) == []
    assert compare('x', record, [host, files], design, here) == []  # the host's numbers: 1e-6 everywhere
    assert len(compare('x', record, [own, files], design, here)) == 1  # the plugin's: bit for bit where recorded
    assert len(compare('x', record, [{**case, 'nominal': {'field_relative': 0.9 + 2e-6}}, files], design,
                       here)) == 1
    too_far = {**case, 'outputs': {'nearest_median_mm': 56.5 * (1 + 2e-12), 'nearest_min_mm': None}}
    assert len(compare('x', record, [too_far, files], design, elsewhere)) == 1
    assert len(compare('x', record, [{**case, 'nominal': {'field_relative': 0.9 + 2e-6}}, files], design,
                       elsewhere)) == 1
    other_file = {**files, 'files': {'a.bvef': '1' * 64}}
    assert len(compare('x', record, [case, other_file], design, elsewhere)) == 1
    moved = {**design, 'xyz_mm': [[1.0, 2.0, 3.0000001]]}
    assert len(compare('x', record, [case, files], moved, elsewhere)) == 1  # the design is data: exact
    assert len(compare('x', record, [case], design, here)) == 1  # a case missing


# --- No skip in CI ----------------------------------------------------------------------------------------------

def _pytest(node: str, tmp_path: Path, *, required: bool, path: str | None = None,
            hidden: str | None = None) -> subprocess.CompletedProcess:
    environment = {key: value for key, value in os.environ.items() if key != 'EEG_REQUIRE_SCHEMA_PARITY'}
    if required:
        environment['EEG_REQUIRE_SCHEMA_PARITY'] = '1'
    if path is not None:
        environment['PATH'] = path
    if hidden is not None:
        site = tmp_path / 'hide'
        site.mkdir(exist_ok=True)
        (site / 'sitecustomize.py').write_text(f'import sys\nsys.modules[{hidden!r}] = None\n', encoding='utf-8')
        kept = [str(Path(ROOT / item).resolve()) for item in environment.get('PYTHONPATH', '').split(os.pathsep) if item]
        environment['PYTHONPATH'] = os.pathsep.join([str(site), *kept])
    return subprocess.run([sys.executable, '-B', '-m', 'pytest', node, '-q', '-p', 'no:cacheprovider', '-rs'],
                          capture_output=True, text=True, cwd=ROOT, env=environment, timeout=600)


def _without_node() -> str:
    return os.pathsep.join(entry for entry in os.environ.get('PATH', '').split(os.pathsep)
                           if entry and not (Path(entry) / 'node').exists())


@pytest.mark.parametrize('node, hidden', [
    ('tests/service/test_extensions_route.py::'
     'test_serve_lists_the_plugins_of_the_computing_environment_not_its_own', 'uvicorn'),
    ('tests/test_conversion_provenance.py::test_the_page_checks_files_and_names_as_the_host_does', None),
    ('tests/test_conversion_provenance.py::test_the_three_validators_of_v4_agree', None),
])
def test_a_plugin_test_missing_its_tool_fails_in_ci_and_skips_elsewhere(node, hidden, tmp_path):
    """Node or the service extra missing: a skip without ``EEG_REQUIRE_SCHEMA_PARITY``, a failure with it (CI)."""
    path = None if hidden else _without_node()
    if path is not None:
        assert shutil.which('node', path=path) is None
    elsewhere = _pytest(node, tmp_path, required=False, path=path, hidden=hidden)
    assert elsewhere.returncode == 0 and '1 skipped' in elsewhere.stdout, elsewhere.stdout + elsewhere.stderr
    in_ci = _pytest(node, tmp_path, required=True, path=path, hidden=hidden)
    assert in_ci.returncode != 0 and 'skipped' not in in_ci.stdout, in_ci.stdout + in_ci.stderr
    assert 'EEG_REQUIRE_SCHEMA_PARITY=1' in in_ci.stdout + in_ci.stderr


# --- The review of slice 12 --------------------------------------------------------------------------------------

def _dev_pin(name: str) -> str:
    """The version of ``name`` that pyproject.toml's dev extra pins (``name==version``)."""
    extras = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['optional-dependencies']
    pins = [item.split('==', 1)[1] for item in extras['dev'] if item.split('==', 1)[0] == name]
    assert len(pins) == 1, extras['dev']
    return pins[0]


def _pytest_commands(run: str) -> list[dict]:
    """Each ``... -m pytest ...`` command of a step's script: its interpreter, variables, paths, ``--ignore``s and
    ``-m`` expression."""
    found = []
    for line in run.replace('\\\n', ' ').splitlines():
        words = shlex.split(line)
        at = next((index for index in range(len(words) - 1) if words[index:index + 2] == ['-m', 'pytest']), None)
        if at is None:
            continue
        head = words[:at]
        variables = dict(word.split('=', 1) for word in head if re.match(r'^[A-Z_][A-Z0-9_]*=', word))
        interpreter = [word for word in head if not re.match(r'^[A-Z_][A-Z0-9_]*=', word) and not word.startswith('-')]
        command: dict = {'interpreter': interpreter[0], 'variables': variables, 'paths': [], 'ignore': [],
                         'expression': None}
        rest = iter(words[at + 2:])
        for word in rest:
            if word == '-m':
                command['expression'] = next(rest)
            elif word == '-p':
                next(rest)
            elif word.startswith('--ignore='):
                command['ignore'].append(word.split('=', 1)[1])
            elif not word.startswith('-'):
                command['paths'].append(word)
        found.append(command)
    return found


def _selects(expression: Optional[str], marks: Iterable[str]) -> bool:
    """Whether pytest's ``-m expression`` selects a test with ``marks`` (names joined by and, or, not)."""
    if expression is None:
        return True
    marks = set(marks)
    words = re.findall(r'\w+|[()]', expression)
    return eval(' '.join(word if word in ('and', 'or', 'not', '(', ')') else repr(word in marks)  # noqa: S307
                         for word in words))


def _covers(command: dict, file: str) -> bool:
    def under(path: str) -> bool:
        return file == path or file.startswith(path.rstrip('/') + '/')
    return any(under(path) for path in command['paths']) and not any(under(path) for path in command['ignore'])


COLLECTOR = r'''
"""What pytest collected, with each test's marks, after every other hook marked and deselected (test_ci_tiers.py)."""
import json
import os

import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    with open(os.environ['CI_TIERS_COLLECTED'], 'w', encoding='utf-8') as stream:
        json.dump([{'id': item.nodeid, 'marks': sorted({mark.name for mark in item.iter_markers()}),
                    'skips': [str(mark.kwargs.get('reason', '')) for mark in item.iter_markers('skipif')]}
                   for item in items], stream)
'''


def _collected(paths: list[str], tmp_path: Path, *arguments: str) -> list[dict]:
    (tmp_path / 'ci_tiers_collected.py').write_text(COLLECTOR, encoding='utf-8')
    out = tmp_path / 'collected.json'
    kept = [str(Path(ROOT / item).resolve()) for item in os.environ.get('PYTHONPATH', '').split(os.pathsep) if item]
    environment = {**os.environ, 'CI_TIERS_COLLECTED': str(out),
                   'PYTHONPATH': os.pathsep.join([str(tmp_path), *kept])}
    done = subprocess.run([sys.executable, '-B', '-m', 'pytest', '--collect-only', '-q', '-p', 'no:cacheprovider',
                           '-p', 'ci_tiers_collected', *arguments, *paths], capture_output=True, text=True, cwd=ROOT,
                          env=environment, timeout=600)
    assert done.returncode in (0, 5), done.stdout[-3000:] + done.stderr[-3000:]
    return json.loads(out.read_text(encoding='utf-8'))


def _on_the_bank(item: dict) -> bool:
    """A test gated on the real forward bank: ``REAL_BANK``'s mark, or a skip whose reason names the bank."""
    return 'real_bank' in item['marks'] or any('bank' in reason.lower() for reason in item['skips'])


def _bank_files() -> list[str]:
    return sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / 'tests').rglob('test_*.py')
                  if path.name != 'test_ci_tiers.py' and 'REAL_BANK' in path.read_text(encoding='utf-8'))


def test_the_real_bank_has_one_gate_and_no_test_skips_for_it_inline():
    """``REAL_BANK`` (``noise_support``) is the one gate on the real bank, so its marks reach every test it gates; a
    test that skipped for the bank in its body would carry none of them (the review of slice 12, H1)."""
    defined = sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / 'tests').rglob('*.py')
                     if re.search(r'^REAL_BANK\s*=', path.read_text(encoding='utf-8'), re.M))
    assert defined == ['tests/plugins/noise_support.py']
    inline = [f'{name}:{number}' for name in _bank_files()
              for number, line in enumerate((ROOT / name).read_text(encoding='utf-8').splitlines(), 1)
              if re.search(r'pytest\.skip\(.*bank', line, re.I)]
    assert inline == []


def test_every_test_on_the_real_bank_runs_in_the_data_tier(tmp_path):
    """The tests gated on the real bank carry ``data_bundle`` and ``real_bank``, never ``native_runtime``; one pytest
    command of the data tier selects each of them, where a missing bank fails them (``EEG_REQUIRE_REAL_BANK``) and a
    missing tool too (``EEG_REQUIRE_SCHEMA_PARITY``), in a virtual environment over the table environment with the dev
    and service extras, before the example plugins are installed into that environment; the general ``data_bundle``
    command, in the same interpreter, selects none of them (the review of slice 12, H1). That interpreter is made in a
    step of its own before both: the table environment alone has no pydantic, so pytest could not collect the tests
    there (the tier's first real run, 2026-12-17)."""
    files = _bank_files()
    items = _collected(files, tmp_path)
    gated = [item for item in items if _on_the_bank(item)]
    assert len(files) >= 11 and len(gated) >= 250, (files, len(gated))
    unmarked = sorted(item['id'] for item in gated
                      if not {'data_bundle', 'real_bank'} <= set(item['marks']) or 'native_runtime' in item['marks'])
    assert unmarked == [], f'{len(unmarked)} tests on the real bank lack the data tier\'s marks: {unmarked[:5]}'
    job = _workflow('data.yml')['jobs']['data']
    steps = job['steps']
    commands = [(index, command) for index, step in enumerate(steps) for command in _pytest_commands(step.get('run', ''))]
    by = {item['id']: [(index, command) for index, command in commands
                       if _covers(command, item['id'].split('::')[0]) and _selects(command['expression'], item['marks'])]
          for item in gated}
    assert sorted(name for name, found in by.items() if len(found) != 1) == []
    (index, command), = {(index, id(command)): (index, command) for found in by.values()
                         for index, command in found}.values()
    step = steps[index]
    assert step.get('env', {}).get('EEG_REQUIRE_REAL_BANK') == '1'
    assert step.get('env', {}).get('EEG_REQUIRE_SCHEMA_PARITY') == '1'
    assert command['paths'] == ['tests'] and command['ignore'] == []
    assert command['interpreter'] == '$RUNNER_TEMP/plugin-tests/bin/python'
    made = _index(job, '-m venv --system-site-packages')
    run = steps[made]['run']
    assert '"$TABLE_PY" -m venv --system-site-packages "$RUNNER_TEMP/plugin-tests"' in run
    assert '"$RUNNER_TEMP/plugin-tests/bin/python" -m pip install -e \'.[dev,service]\'' in run
    assert '.runtime/compute-linux-64/bin/python' in run and 'compute-macos-arm64/bin/python' in run
    examples = _index(job, 'scripts/plugin_examples.py install')
    general_index = _index(job, '--ignore=tests/service')
    assert made < general_index < _index(job, 'eeglayoutlab examples run --skip-cross-head') < index < examples
    general_run = steps[general_index]['run']
    general = [command for command in _pytest_commands(general_run) if command['ignore'] == ['tests/service']]
    assert len(general) == 1 and general[0]['interpreter'] == '$TEST_PY'
    assert 'TEST_PY="$RUNNER_TEMP/plugin-tests/bin/python"' in general_run
    assert not any(_selects(general[0]['expression'], item['marks']) for item in gated)


def test_a_missing_bank_skips_its_tests_and_fails_them_where_it_is_required(tmp_path):
    """``REAL_BANK`` on a function, a class and a module, in a tree without the bank: selected by the data tier's
    expression and skipped, or, with ``EEG_REQUIRE_REAL_BANK=1`` (the data tier), failed (the review of slice 12,
    H1)."""
    tree = tmp_path / 'tree'
    (tree / 'tests/plugins').mkdir(parents=True)
    for name in ('__init__.py', 'noise_support.py', 'probe_support.py', 'install_support.py'):
        shutil.copy(ROOT / 'tests/plugins' / name, tree / 'tests/plugins' / name)
    (tree / 'tests/test_on_the_bank.py').write_text(textwrap.dedent('''
        from plugins.noise_support import REAL_BANK


        @REAL_BANK
        def test_function():
            pass


        @REAL_BANK
        class TestClass:
            def test_method(self):
                pass
        '''), encoding='utf-8')
    (tree / 'tests/test_module_on_the_bank.py').write_text(
        'from plugins.noise_support import REAL_BANK\n\npytestmark = REAL_BANK\n\n\ndef test_in_module():\n    pass\n',
        encoding='utf-8')
    environment = {key: value for key, value in os.environ.items() if key != 'EEG_REQUIRE_REAL_BANK'}
    environment['PYTHONPATH'] = os.pathsep.join([str(tree / 'tests'), str(ROOT / 'src')])

    def pytest_run(**variables: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, '-B', '-m', 'pytest', 'tests', '-m',
                               'data_bundle and real_bank and not native_runtime', '-q', '-rs', '-p', 'no:cacheprovider',
                               '-W', 'ignore::pytest.PytestUnknownMarkWarning', '--rootdir', str(tree)],
                              capture_output=True, text=True, cwd=tree, env={**environment, **variables}, timeout=600)

    elsewhere = pytest_run()
    assert elsewhere.returncode == 0 and '3 skipped' in elsewhere.stdout, elsewhere.stdout + elsewhere.stderr
    assert 'real bank not restored' in elsewhere.stdout
    required = pytest_run(EEG_REQUIRE_REAL_BANK='1')
    assert required.returncode != 0 and 'skipped' not in required.stdout, required.stdout + required.stderr
    assert 'EEG_REQUIRE_REAL_BANK=1' in required.stdout + required.stderr


def test_the_data_tier_s_macos_table_environment_has_the_pinned_pytest():
    """The table environments hold the dev extra's ``pytest``: ubuntu's lock, and the macOS environment is given the
    same version (the review of slice 12, M1). The general ``data_bundle`` step runs it in the virtual environment over
    the table environment, whose dev extra pins the same version."""
    version = _dev_pin('pytest')
    assert f'/pytest-{version}-' in (ROOT / 'configs/runtime/conda-linux-64.explicit.txt').read_text(encoding='utf-8')
    job = _workflow('data.yml')['jobs']['data']
    created = _runs(job)[_index(job, 'micromamba create -y -p "$RUNNER_TEMP/compute-macos-arm64"')]
    assert f'pytest={version}' in created.split()
    general = _runs(job)[_index(job, '--ignore=tests/service')]
    assert 'TEST_PY="$RUNNER_TEMP/plugin-tests/bin/python"' in general and '"$TEST_PY" -B -m pytest' in general


def test_install_enables_only_in_the_data_directory_it_is_given(wheels, tmp_path, monkeypatch, capsys):
    """``install --enable`` writes the enablement into ``EEGLAYOUTLAB_DATA_DIR``, or into the default data
    directory when ``--default-data-dir`` asks for it (the browser tier's runner); neither, or both, is refused before
    anything is installed. ``install`` alone needs no data directory (the data tier) (the review of slice 12, L1)."""
    calls: list[str] = []
    monkeypatch.setattr(plugin_examples, 'install', lambda python, wheels: calls.append('install'))
    monkeypatch.setattr(plugin_examples, 'enable', lambda *arguments, **keywords: calls.append('enable'))
    base = ['install', '--python', sys.executable, '--wheels', str(next(iter(wheels.values())).parent)]
    monkeypatch.delenv('EEGLAYOUTLAB_DATA_DIR')
    assert plugin_examples.main([*base, '--enable']) == 1 and calls == []
    assert 'EEGLAYOUTLAB_DATA_DIR' in capsys.readouterr().err
    assert plugin_examples.main(base) == 0 and calls == ['install']
    calls.clear()
    assert plugin_examples.main([*base, '--enable', '--default-data-dir']) == 0 and calls == ['install', 'enable']
    calls.clear()
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(tmp_path))
    assert plugin_examples.main([*base, '--enable']) == 0 and calls == ['install', 'enable']
    calls.clear()
    assert plugin_examples.main([*base, '--enable', '--default-data-dir']) == 1 and calls == []
    with pytest.raises(SystemExit):
        plugin_examples.main([*base, '--default-data-dir'])
    job = _workflow('browser.yml')['jobs']['browser']
    assert '--enable --root "$GITHUB_WORKSPACE" --default-data-dir' in _runs(job)[_index(job, 'plugin_examples.py install')]
    fixtures = (ROOT / 'webapp/scripts/helpers/plugin-fixtures.mjs').read_text(encoding='utf-8')
    assert "enable them in the service's data directory (EEGLAYOUTLAB_DATA_DIR=<its data directory>" in fixtures


def test_the_bundle_check_leaves_the_interpreter_as_it_found_it(wheels, tmp_path, monkeypatch):
    """The examples go into a scratch environment made from ``--python``, first on PATH for the second build, and
    removed after: ``--python`` holds none of them afterwards, and a second check passes (the review of slice 12,
    L2)."""
    scratch = Scratch(tmp_path)
    python = str(scratch.environment('kept') / 'bin/python')
    directory = next(iter(wheels.values())).parent
    absent = {name: None for name in plugin_examples.DISTRIBUTIONS}
    seen: list[tuple[str, dict]] = []

    def build_bundle(environment: dict) -> dict:
        first = str(Path(environment['PATH'].split(os.pathsep)[0]) / 'python')
        seen.append((first, plugin_examples.installed_versions(first)))
        return {'index.html': 'same'}

    real_run = plugin_examples._run
    monkeypatch.setattr(plugin_examples, 'build_bundle', build_bundle)
    monkeypatch.setattr(plugin_examples, '_run',
                        lambda command, **keywords: None if command[0] == 'npm' else real_run(command, **keywords))
    for _ in range(2):
        plugin_examples.bundle(python, directory)
        (first, without), (second, with_) = seen[-2:]
        assert first == python and without == absent
        assert second != python and with_ == {name: plugin_examples.VERSION for name in plugin_examples.DISTRIBUTIONS}
        assert not Path(second).exists()
        assert plugin_examples.installed_versions(python) == absent


def test_a_recorded_field_the_run_did_not_give_is_a_difference():
    """Every field of a recorded case must be found, and every field found must be recorded (the review of slice 12,
    L5)."""
    design = {'name': 'plugin examples 16', 'xyz_mm': [[1.0, 2.0, 3.0]]}
    case = {'name': 'scope region', 'extension_metrics': [{'id': 'example.nearest_spacing', 'options': {}}],
            'outputs': {'nearest_median_mm': 56.5, 'nearest_min_mm': None}, 'nominal': {'field_relative': 0.9}}
    here = {'platform': 'darwin-arm64', 'python': '3.11.14', 'numpy': '2.3.0'}
    record = {'schema': 'eeglayoutlab-plugin-example-real-data/1', 'recorded_on': here,
              'design': plugin_examples._design_summary(design), 'cases': [case]}
    bare = {'name': 'scope region', 'extension_metrics': case['extension_metrics']}
    found = plugin_examples.compare('x', record, [bare], design, here)
    assert len(found) == 1 and 'nominal' in found[0] and 'outputs' in found[0], found
    found = plugin_examples.compare('x', record, [{**case, 'extra': 1}], design, here)
    assert len(found) == 1 and 'extra' in found[0], found


class _Reached(Exception):
    pass


def test_an_install_that_is_not_the_examples_source_is_refused(wheels, tmp_path, monkeypatch):
    """The installed examples must be the source in ``examples/plugins``: each module's bytes and the entry points,
    besides the version. The data tier's run (and its ``--record``) refuses a stale install before it enables anything
    (the review of slice 12, L6)."""
    scratch = Scratch(tmp_path)
    python = str(scratch.environment('stale') / 'bin/python')
    plugin_examples.install(python, wheels.values())
    edited = tmp_path / 'examples'
    shutil.copytree(plugin_examples.EXAMPLES_DIRECTORY, edited, ignore=shutil.ignore_patterns('__pycache__'))
    module = edited / 'nearest-spacing/src/eeglayoutlab_example_nearest_spacing/__init__.py'
    module.write_text(module.read_text(encoding='utf-8') + '\n# changed after the wheel was built\n', encoding='utf-8')
    monkeypatch.setattr(plugin_examples, 'EXAMPLES_DIRECTORY', edited)

    def reached(*arguments, **keywords):
        raise _Reached('the run enabled a stale install')

    monkeypatch.setattr(plugin_examples, 'enable', reached)
    for record in (False, True):
        with pytest.raises(plugin_examples.Failure, match='eeglayoutlab_example_nearest_spacing/__init__.py'):
            plugin_examples.run(tmp_path / 'root', python, tmp_path / f'work-{record}', record=record)
    assert plugin_examples.stale(python, plugin_examples.CHECKOUT / 'examples/plugins') == []
    (edited / 'bvef-format/src/eeglayoutlab_example_bvef/extra.py').write_text('', encoding='utf-8')
    project = edited / 'distance-noise/pyproject.toml'
    project.write_text(project.read_text(encoding='utf-8').replace('"example.distance_noise"', '"example.renamed"'),
                       encoding='utf-8')
    found = plugin_examples.stale(python, edited)
    assert len(found) == 3, found
    assert any('eeglayoutlab_example_nearest_spacing/__init__.py' in item for item in found)
    assert any('eeglayoutlab_example_bvef/extra.py' in item for item in found)
    assert any('entry points' in item and 'example.renamed' in item for item in found)


def test_the_example_wheels_are_built_offline_with_the_dev_extra_s_setuptools():
    """The installed form's wheels are built as the data and browser tiers build them: the setuptools that the dev
    extra pins, no index and no build isolation (G2; the review of slice 12, L4)."""
    job = _workflow('package.yml')['jobs']['example-wheels']
    built = _runs(job)[_index(job, 'scripts/plugin_examples.py wheels')]
    lines = [line.strip() for line in built.splitlines() if line.strip()]
    assert lines[0] == f"python -m pip install 'setuptools=={_dev_pin('setuptools')}'"
    assert lines[1].startswith('python scripts/plugin_examples.py wheels ') and lines[1].endswith(' --offline')


def _push_gate():
    import importlib.util

    spec = importlib.util.spec_from_file_location('push_gate_under_test', ROOT / '.githooks/push_gate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('failed', [False, True])
def test_the_push_gate_compares_the_bundle_after_its_checks_as_fast_checks_does(tmp_path, monkeypatch, failed):
    """The push gate runs Fast checks' steps, the bundle's comparison too: after the interface and the tests, only
    when they passed, with the gate's interpreter and a data directory and temporary directory of the gate's own,
    removed after (the review of slice 12, L3)."""
    gate_module = _push_gate()
    gate = gate_module.Gate.__new__(gate_module.Gate)
    gate.sha, gate.home, gate.tree = 'f' * 40, tmp_path / '.push-gate', tmp_path / '.push-gate/tree'
    gate.logs, gate.stamps, gate.failures, gate.started = gate.home / 'logs', gate.home / 'stamps', [], time.monotonic()
    python = gate.tree / '.venv-gate/bin/python'
    order: list = []
    monkeypatch.setattr(gate, 'prepare_tree', lambda: order.append('tree'))
    monkeypatch.setattr(gate, 'prepare_python', lambda: python)
    monkeypatch.setattr(gate, 'prepare_node', lambda: order.append('node'))
    monkeypatch.setattr(gate, 'build_interface', lambda: order.append('build'))

    def run_checks(given):
        order.append('checks')
        if failed:
            (gate.logs / 'pytest.log').write_text('FAILED tests/test_x.py::test_x\n', encoding='utf-8')
            gate.failures.append(('pytest 1/1', gate.logs / 'pytest.log'))

    def check(name, command, cwd=None, env=None):
        data, temporary = Path(env['EEGLAYOUTLAB_DATA_DIR']), Path(env['TMPDIR'])
        order.append((name, command, cwd, data.is_dir(), data.parent == temporary,
                      temporary.parent == gate.home / 'tmp', 'PYTHONPATH' in env, 'VIRTUAL_ENV' in env))
        order.append(temporary)
        return True

    monkeypatch.setattr(gate, 'run_checks', run_checks)
    monkeypatch.setattr(gate, 'check', check)
    monkeypatch.setenv('PYTHONPATH', 'src')
    gate.run()
    if failed:
        assert order == ['tree', 'node', 'build', 'checks']
        return
    assert order[:4] == ['tree', 'node', 'build', 'checks']
    assert order[4] == ('bundle', [str(python), 'scripts/plugin_examples.py', 'bundle', '--python', str(python)],
                        gate.tree, True, True, True, False, False)
    assert not order[5].exists()  # the gate's temporary directory of the comparison is gone
    docstring = gate_module.__doc__
    assert 'scripts/plugin_examples.py bundle' in docstring


@pytest.mark.parametrize('uv', [True, False])
def test_the_push_gate_s_interpreter_has_the_pip_that_the_bundle_s_comparison_runs(tmp_path, monkeypatch, uv):
    """scripts/plugin_examples.py builds the wheels and installs them with its own interpreter's pip, as setup-python's
    has it in Fast checks; uv makes the gate's environment without pip, so the gate adds the one that the base
    interpreter carries (ensurepip, no index), and an environment made before is made again (its stamp)."""
    gate_module = _push_gate()
    gate = gate_module.Gate.__new__(gate_module.Gate)
    gate.main_root, gate.home, gate.tree = tmp_path, tmp_path / '.push-gate', tmp_path / '.push-gate/tree'
    gate.stamps = gate.home / 'stamps'
    gate.stamps.mkdir(parents=True)
    gate.tree.mkdir()
    (gate.tree / 'pyproject.toml').write_text('[project]\n', encoding='utf-8')
    base = tmp_path / 'base/bin/python'
    monkeypatch.setattr(gate_module, 'base_python', lambda root: base)
    monkeypatch.setattr(gate_module.shutil, 'which', lambda name: '/bin/uv' if uv and name == 'uv' else None)
    steps: list = []
    monkeypatch.setattr(gate, 'step', lambda name, command, cwd=None: steps.append(command))
    python = gate.prepare_python()
    assert python == gate.tree / '.venv-gate/bin/python'
    installs = [command for command in steps if '.[dev,service]' in command]
    assert len(installs) == 1
    if uv:
        assert steps[-1] == [str(python), '-m', 'ensurepip'] and steps.index(installs[0]) == len(steps) - 2
    else:
        assert steps[0] == [str(base), '-m', 'venv', '--clear', str(gate.tree / '.venv-gate')]
        assert [str(python), '-m', 'ensurepip'] not in steps
    # The stamp of an environment that uv made before, without pip, is not this one's.
    old = gate_module._digest((gate.tree / 'pyproject.toml').read_bytes(), str(base).encode())
    assert gate.stamp('venv') != old
