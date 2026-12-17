"""``eeglayoutlab plugins`` (plan 0006, slice 5; ``cli/plugins.py``) and the plugins of ``doctor``.

- ``plugins`` lists each environment's entries with their statuses and reason codes (0; 1 when an environment cannot
  be probed); ``--refresh`` reads everything again.
- ``enable`` and ``disable`` change the enablement of the data directory (``--data-dir``); what cannot be done exits
  2 with its reason code: ``not_installed``, ``no_entry_points``, ``metadata``, ``not_enabled``.
- ``check`` runs the kit so far: 0 when it passes, 1 when it fails, 2 with ``not_installed``, ``no_entry_points``,
  ``not_an_entry`` or a usage error, and 2 with ``not_enabled`` for an entry it does not load (never a pass, and
  never a failure, whatever the resolver found in it).
- ``doctor`` names the plugins the interpreters disagree on, as a warning that is no failure, and writes no catalog.
- The listing and ``doctor`` name the path files that run code at every start of an interpreter (outside the plugin
  system), an editable install's finder and setuptools' exact ``distutils-precedence.pth`` aside; a path file is
  read whole and split as Python splits it.
- An enablement that cannot be written is ``unwritable`` (1); one that cannot be read is said
  (``enablement_unreadable``), and ``enable`` and ``disable`` leave it as it is (2).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from eeglayoutlab.cli import main as cli_main
from eeglayoutlab.cli import quickstart
from eeglayoutlab.jobs import extensions
from eeglayoutlab.jobs.runtime import RuntimeConfig, managed_python
from plugins.probe_support import (MARKERS, METRIC, ROOT, Scratch, distribution, imports, plugin, python, simple)


# A metric that computes, so that the whole kit, which ``check`` runs on an entry it loads, passes it (slice 11).
WORKING_METRIC = METRIC.replace('raise NotImplementedError',
                                "return {{'value_mm': float(len(layout.xyz_mm))}}")


@pytest.fixture(scope='module')
def env(tmp_path_factory) -> Path:
    scratch = Scratch(tmp_path_factory.mktemp('plugins-command'))
    env = scratch.environment('env')
    site = scratch.site(env)
    simple(site, 'cli-metric', 'metrics', 'scratch.cli', body=WORKING_METRIC)
    simple(site, 'broken-metric', 'metrics', 'scratch.broken', after="raise RuntimeError('broken at import')")
    distribution(site, 'dep-only', files={'dep_only.py': ''})
    distribution(site, 'no-version', None, files={'no_version.py': plugin('scratch.noversion', 'metrics')},
                 points={'metrics': {'scratch.noversion': 'no_version:Plugin'}})
    return env


def _run(capsys, *arguments: str) -> tuple[int, str, str]:
    code = cli_main.main(['plugins', *arguments])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_the_command_lists_enables_checks_and_disables(env, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv(MARKERS, str(tmp_path))
    data = tmp_path / 'data'
    common = ('--root', str(ROOT), '--python', python(env), '--data-dir', str(data))
    code, out, err = _run(capsys, *common)
    assert code == 0 and err == ''
    # ``--python`` replaces the search interpreter; a managed runtime of the root stays the evaluation one (1.0.0
    # review: the label had said ``evaluation, search`` there too). Both cases: the test below.
    roles = 'search' if managed_python(str(ROOT)) is not None else 'evaluation, search'
    assert f'{python(env)} ({roles})' in out
    lines = [line.split() for line in out.splitlines() if line.startswith('  ')]
    assert ['disabled', 'metrics', 'scratch.cli', 'cli-metric', '1.0', 'not_enabled'] in lines
    assert ['refused', 'metrics', 'scratch.noversion', 'no-version', '?', 'metadata'] in lines
    assert 'Enable with: eeglayoutlab plugins enable cli-metric' in out
    code, out, err = _run(capsys, 'enable', 'cli-metric', *common)
    assert code == 0 and 'Enabled cli-metric.' in out and 'ready' in out and 'broken' not in out
    assert Path(extensions.enabled_path()) == data / 'extensions/enabled.json' and (data / 'extensions').is_dir()
    code, out, err = _run(capsys, 'check', 'cli-metric', *common)
    assert code == 0 and 'loaded: its declaration is accepted' in out and out.rstrip().endswith('PASS')
    assert 'scratch.cli' in out and '  kit values: ok' in out and '  kit processes: ok' in out
    code, out, err = _run(capsys, 'check', 'cli-metric', 'metrics', 'scratch.cli', *common)
    assert code == 0
    # A plugin that is not enabled is read and not loaded; one that is and breaks fails the check.
    code, out, err = _run(capsys, 'check', 'broken-metric', *common)
    assert code == 2 and err.startswith('eeglayoutlab: not_enabled: ') and 'PASS' not in out, (out, err)
    assert 'not loaded: not enabled' in out
    assert imports(tmp_path, 'scratch.broken') == []
    assert _run(capsys, 'enable', 'broken-metric', *common)[0] == 0
    code, out, err = _run(capsys, 'check', 'broken-metric', *common)
    assert code == 1 and 'refused: load' in out and 'RuntimeError: broken at import' in out and 'FAIL' in out
    code, out, err = _run(capsys, '--refresh', *common)
    assert code == 0 and ['ready', 'metrics', 'scratch.cli', 'cli-metric', '1.0'] in [
        line.split() for line in out.splitlines()]
    code, out, err = _run(capsys, 'disable', 'cli-metric', *common)
    assert code == 0 and 'Disabled cli-metric.' in out and 'not_enabled' in out


@pytest.mark.parametrize('arguments,reason', [
    (('enable', 'no-such-plugin'), 'not_installed'),
    (('enable', 'dep-only'), 'no_entry_points'),
    (('enable', 'no-version'), 'metadata'),
    (('disable', 'cli-metric'), 'not_enabled'),
    (('check', 'no-such-plugin'), 'not_installed'),
    (('check', 'dep-only'), 'no_entry_points'),
    (('check', 'cli-metric', 'metrics', 'scratch.none'), 'not_an_entry'),
    (('check', 'cli-metric', 'noise_models', 'scratch.cli'), 'not_an_entry'),
    (('check', 'cli-metric', 'metrics'), 'usage'),
])
def test_what_cannot_be_done_exits_2_with_its_reason(env, capsys, arguments, reason):
    code, out, err = _run(capsys, *arguments, '--root', str(ROOT), '--python', python(env))
    assert code == 2 and err.startswith(f'eeglayoutlab: {reason}: '), err


def test_an_environment_that_cannot_be_probed_exits_1(capsys, tmp_path):
    missing = str(tmp_path / 'none/bin/python')
    code, out, err = _run(capsys, '--root', str(ROOT), '--python', missing)
    assert code == 1 and 'cannot be probed: probe_failed' in out
    for action in ('enable', 'check'):
        code, out, err = _run(capsys, action, 'cli-metric', '--root', str(ROOT), '--python', missing)
        assert code == 1 and err.startswith('eeglayoutlab: probe_failed: '), err


def test_a_group_that_is_none_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as raised:
        cli_main.main(['plugins', 'check', 'x', 'colours', 'a.b'])
    assert raised.value.code == 2


def test_doctor_names_the_plugins_the_interpreters_disagree_on(env, tmp_path):
    other = Scratch(tmp_path).environment('other')
    extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], 'cli-metric')
    lines: list[str] = []
    cfg = RuntimeConfig(repository_root=str(ROOT), python=python(other), native_python=python(env))
    catalog = Path(extensions.catalog_path())
    catalog.unlink()
    report = quickstart._doctor_plugins(str(ROOT), cfg, True, lines.append)
    assert report['probed'] is True and report['disagree'] == ['metrics:scratch.cli']
    assert [item['roles'] for item in report['environments']] == [['evaluation'], ['search']]
    assert report['environments'][0]['ready'] == ['metrics:scratch.cli'] and report['environments'][1]['ready'] == []
    assert lines[0].startswith('[INFO] Plugins (evaluation): 1 ready, ') and lines[1].startswith('[INFO] Plugins ('
                                                                                               'search): 0 ready')
    assert lines[2] == '[WARN] Plugins differ between the interpreters: metrics:scratch.cli'
    assert not catalog.exists()
    lines.clear()
    report = quickstart._doctor_plugins(str(ROOT), cfg, False, lines.append)
    assert report == {'probed': False, 'environments': [], 'disagree': []} and lines[0].startswith('[INFO]')
    lines.clear()
    cfg = RuntimeConfig(repository_root=str(ROOT), python=str(tmp_path / 'none'), native_python=python(env))
    report = quickstart._doctor_plugins(str(ROOT), cfg, True, lines.append)
    assert report['disagree'] == [] and report['environments'][1]['error'] == 'probe_failed'
    assert lines[1].startswith('[WARN] Plugins (search): ') and 'cannot be probed (probe_failed)' in lines[1]


def test_startup_files_that_run_code_are_named_by_the_listing_and_the_doctor(tmp_path, capsys):
    """Python runs a path file's ``import`` lines in every interpreter of the environment, before any plugin is
    considered: outside the plugin system, so named; an editable install's finder line is not, nor setuptools'
    ``distutils-precedence.pth`` when its bytes are exactly setuptools' (another line in it is named)."""
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    site = scratch.site(env)
    simple(site, 'cli-metric', 'metrics', 'scratch.cli')
    (site / 'zz_hook.pth').write_text('import os; os.environ.setdefault("SCRATCH_HOOK", "1")\n', encoding='utf-8')
    (site / 'a_path_only.pth').write_text(f'{tmp_path}\n', encoding='utf-8')
    (site / '__editable__.thing-1.0.pth').write_text(
        'import __editable___thing_1_0_finder; __editable___thing_1_0_finder.install()\n', encoding='utf-8')
    (site / '__editable___thing_1_0_finder.py').write_text('def install():\n    pass\n', encoding='utf-8')
    name, exact = extension_probe_precedence()
    (site / name).write_bytes(exact)  # setuptools' own: benign
    (tmp_path / name).write_bytes(exact.replace(b'add_shim(); ', b'add_shim(); __import__("os").getpid(); '))
    code, out, err = _run(capsys, '--root', str(ROOT), '--python', python(env), '--data-dir', str(tmp_path / 'd'))
    assert code == 0
    hooks = [line for line in out.splitlines() if 'startup_hook' in line]
    assert any(line.endswith('zz_hook.pth runs code at every start of this interpreter, outside the plugin system')
               for line in hooks), out
    # The scratch environment's own path file that adds the test interpreter's site-packages runs code too.
    assert any('_inherit_test_interpreter.pth' in line for line in hooks)
    assert not any('a_path_only' in line or '__editable__' in line for line in hooks), hooks
    flagged = [line for line in hooks if 'distutils-precedence.pth' in line]
    assert len(flagged) == 1 and f' {tmp_path}/distutils-precedence.pth ' in flagged[0], hooks
    lines: list[str] = []
    cfg = RuntimeConfig(repository_root=str(ROOT), python=python(env), native_python=python(env))
    quickstart._doctor_plugins(str(ROOT), cfg, True, lines.append)
    warned = [line for line in lines if line.startswith('[WARN]') and 'zz_hook.pth' in line]
    assert len(warned) == 1 and 'outside the plugin system' in warned[0], lines
    assert 'a_path_only' not in warned[0] and '__editable__' not in warned[0]
    assert warned[0].count('distutils-precedence.pth') == 1 and f'{tmp_path}/distutils-precedence.pth' in warned[0]


def extension_probe_precedence() -> tuple[str, bytes]:
    """``SETUPTOOLS_PRECEDENCE`` of the probe, read from its source (importing the worker would set its
    environment in this process), held equal to what this checkout's setuptools installed."""
    import ast

    source = (ROOT / 'src/eeglayoutlab/workers/extension_probe.py').read_text(encoding='utf-8')
    [value] = [ast.literal_eval(node.value) for node in ast.parse(source).body if isinstance(node, ast.Assign)
               and [getattr(target, 'id', None) for target in node.targets] == ['SETUPTOOLS_PRECEDENCE']]
    for installed in ROOT.glob('.venv/lib/python3.*/site-packages/distutils-precedence.pth'):
        assert installed.read_bytes() == value[1]
    return value


def test_a_data_directory_that_cannot_be_written_is_a_named_error(env, capsys, tmp_path):
    data = tmp_path / 'data'
    (data / 'extensions').mkdir(parents=True)
    (data / 'extensions').chmod(0o500)
    try:
        code, out, err = _run(capsys, 'enable', 'cli-metric', '--root', str(ROOT), '--python', python(env),
                              '--data-dir', str(data))
        assert code == 1 and err.startswith('eeglayoutlab: unwritable: '), (code, err)
        code, out, err = _run(capsys, '--root', str(ROOT), '--python', python(env), '--data-dir', str(data))
        assert code == 0
    finally:
        (data / 'extensions').chmod(0o700)


def test_an_enablement_that_cannot_be_read_is_said_and_kept(env, capsys, tmp_path):
    data = tmp_path / 'data'
    (data / 'extensions').mkdir(parents=True)
    path = data / 'extensions/enabled.json'
    path.write_text('{"schema": "eeglayoutlab-extensions-enabled/1", "environ', encoding='utf-8')
    common = ('--root', str(ROOT), '--python', python(env), '--data-dir', str(data))
    code, out, err = _run(capsys, *common)
    assert code == 0 and 'enablement_unreadable' in err and str(path) in err, err
    for action in ('enable', 'disable'):
        code, out, err = _run(capsys, action, 'cli-metric', *common)
        assert code == 2 and err.startswith('eeglayoutlab: enablement_unreadable: '), err
    assert path.read_text(encoding='utf-8') == '{"schema": "eeglayoutlab-extensions-enabled/1", "environ'


def test_a_check_of_a_disabled_entry_with_a_finding_exits_2_with_its_reason(capsys, tmp_path):
    """Not loaded, so not checked: the resolver's finding is reported, and the entry neither passes nor fails."""
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    simple(scratch.site(env), 'found-metric', 'metrics', 'scratch.found', after="exec('VALUE = 1')")
    code, out, err = _run(capsys, 'check', 'found-metric', '--root', str(ROOT), '--python', python(env),
                          '--data-dir', str(tmp_path / 'd'))
    assert 'dynamic_code' in out and 'NOT CHECKED' in out and 'FAIL' not in out, out
    assert code == 2 and 'eeglayoutlab: not_enabled:' in err, (code, err)


def test_path_files_are_read_whole_and_split_as_python_splits_them(tmp_path):
    """Python runs an ``import`` line anywhere in a path file, and splits lines at ``\\r`` and (3.13) at every line
    boundary ``str.splitlines`` knows; 3.13 drops a byte-order mark."""
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    site = scratch.site(env)
    files = {'late.pth': b'#' + b'x' * (2 << 20) + b'\nimport os\n', 'return.pth': b'/nowhere\rimport os\n',
             'feed.pth': b'/nowhere\x0cimport os\n', 'mark.pth': b'\xef\xbb\xbfimport os\n',
             'quiet.pth': b'#' + b'x' * (2 << 20) + b'\n/nowhere\n'}
    for name, data in files.items():
        (site / name).write_bytes(data)
    startup = {Path(path).name for path in extensions.environment_catalog(str(ROOT), python(env))['startup']}
    assert {'late.pth', 'return.pth', 'feed.pth', 'mark.pth'} <= startup and 'quiet.pth' not in startup, startup


def test_python_is_labelled_with_the_roles_the_runtime_configuration_gives_it(tmp_path, monkeypatch):
    """Fix G (the 1.0.0 review of a clean installation): ``--python PATH`` replaces the search interpreter; where the
    root has a managed runtime, that runtime stays the evaluation interpreter (``runtime_config``), so ``PATH`` is
    labelled ``search`` alone, and ``evaluation, search`` only where the root has none."""
    import sys

    from eeglayoutlab.cli import plugins as plugins_cli

    monkeypatch.delenv('EEG_COMPUTE_PYTHON', raising=False)
    given = extensions.executable_path(sys.executable)
    plain = tmp_path / 'plain'
    plain.mkdir()
    assert plugins_cli.environments(str(plain), sys.executable) == [(given, ('evaluation', 'search'))]
    managed = tmp_path / 'managed'
    (managed / '.runtime/simnibs-4.6.0/bin').mkdir(parents=True)
    (managed / '.runtime/simnibs-4.6.0/bin/python').write_text('#!/bin/sh\n', encoding='utf-8')
    assert plugins_cli.environments(str(managed), sys.executable) == [(given, ('search',))]
    assert plugins_cli.environments(str(managed), str(managed / '.runtime/simnibs-4.6.0/bin/python')) == \
        [(extensions.executable_path(str(managed / '.runtime/simnibs-4.6.0/bin/python')), ('evaluation', 'search'))]
