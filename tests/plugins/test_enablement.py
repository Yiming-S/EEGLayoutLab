"""Enablement (plan 0006, slice 5; ``jobs.extensions``, "Environments" and "Enablement").

A distribution is enabled in an environment, keyed by the real path of its ``sys.prefix`` and its executable as one
path per environment (G10, ``executable_path``), as it is installed there: its version, the real path of its metadata
and the directory it was installed from. So:

- an upgrade disables it (``changed``) until it is enabled again, and nothing of the new version is imported before;
- a moved environment is another environment, where nothing is enabled;
- the same version reinstalled elsewhere (another directory of the path, another source) is ``changed``;
- an editable install stays enabled while its code changes, and its identity follows the code;
- two environments over one base interpreter are enabled apart;
- one venv is one environment however its executable is spelled (``python3``, ``/var`` or ``/private/var``), and a
  venv and its base interpreter stay two; ``doctor`` names an enablement under another executable of the environment;
- commands at once lose none of their changes (a lock around each read, change and write);
- an enablement file that cannot be read (one that names an environment twice included) enables nothing, is said,
  and is never replaced;
- a FIFO in place of the enablement, the catalog or the lock blocks nothing: the enablement is unreadable, the
  catalog is read again, the lock is ``unwritable``.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from eeglayoutlab.cli import quickstart
from eeglayoutlab.jobs import extensions
from eeglayoutlab.jobs.runtime import RuntimeConfig

from eeglayoutlab.schemas import jsjson

from .probe_support import MARKERS, ROOT, Scratch, entries, imports, plugin, project, python, simple, within

KEY = ('metrics', 'scratch.enabled', 'enabled-metric')


@pytest.fixture
def scratch(tmp_path, monkeypatch) -> Scratch:
    monkeypatch.setenv(MARKERS, str(tmp_path))
    return Scratch(tmp_path)


def _one(python_path: str) -> list:
    return [(python_path, extensions.ROLES)]


def _entry(python_path: str) -> dict:
    [environment] = extensions.catalog(str(ROOT), _one(python_path))
    return entries(environment)[KEY]


def _status(item: dict) -> tuple:
    return item['status'], item.get('reason')


def test_an_upgrade_is_disabled_until_it_is_enabled_again(scratch, tmp_path):
    env = scratch.environment('env')
    site = scratch.site(env)
    simple(site, 'enabled-metric', 'metrics', 'scratch.enabled')
    [environment] = extensions.enable(str(ROOT), _one(python(env)), 'Enabled_Metric')  # any spelling of the name
    assert _status(entries(environment)[KEY]) == ('ready', None)
    recorded = extensions.read_enabled()
    assert recorded == {(os.path.realpath(env), python(env)): {'enabled-metric': {
        'version': '1.0', 'location': os.path.realpath(site / 'enabled_metric-1.0.dist-info'), 'source': None}}}
    # The upgrade: another version, as an installer replaces it.
    shutil.rmtree(site / 'enabled_metric-1.0.dist-info')
    simple(site, 'enabled-metric', 'metrics', 'scratch.enabled', version='1.1')
    item = _entry(python(env))
    assert _status(item) == ('disabled', 'changed') and item['enabled'] is True and item['version'] == '1.1'
    assert len(imports(tmp_path, 'scratch.enabled')) == 1
    [environment] = extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    assert _status(entries(environment)[KEY]) == ('ready', None)
    assert len(imports(tmp_path, 'scratch.enabled')) == 2
    assert extensions.read_enabled()[(os.path.realpath(env), python(env))]['enabled-metric']['version'] == '1.1'
    # Disabled, it is listed and not loaded.
    [environment] = extensions.disable(str(ROOT), _one(python(env)), 'enabled-metric')
    assert _status(entries(environment)[KEY]) == ('disabled', 'not_enabled')
    assert extensions.read_enabled() == {} and len(imports(tmp_path, 'scratch.enabled')) == 2


def test_a_moved_environment_is_another_environment(scratch, tmp_path):
    env = scratch.environment('env')
    simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    key = (os.path.realpath(env), python(env))
    moved = tmp_path / 'moved'
    shutil.move(str(env), str(moved))
    item = _entry(python(moved))
    assert _status(item) == ('disabled', 'not_enabled') and item['enabled'] is False
    assert list(extensions.read_enabled()) == [key]
    shutil.move(str(moved), str(env))
    assert _status(_entry(python(env))) == ('ready', None)


def test_the_same_version_installed_elsewhere_is_changed(scratch, tmp_path):
    env = scratch.environment('env')
    site = scratch.site(env)
    simple(site, 'enabled-metric', 'metrics', 'scratch.enabled')
    extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    # Into another directory of the import path.
    shutil.rmtree(site / 'enabled_metric-1.0.dist-info')
    (site / 'enabled_metric.py').unlink()
    elsewhere = tmp_path / 'elsewhere'
    simple(elsewhere, 'enabled-metric', 'metrics', 'scratch.enabled')
    (site / 'elsewhere.pth').write_text(f'{elsewhere}\n', encoding='utf-8')
    item = _entry(python(env))
    assert _status(item) == ('disabled', 'changed')
    assert item['location'] == os.path.realpath(elsewhere / 'enabled_metric-1.0.dist-info')
    extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    assert _status(_entry(python(env))) == ('ready', None)
    # From another source directory, at the same place: its direct_url.json says so.
    (elsewhere / 'enabled_metric-1.0.dist-info/direct_url.json').write_text(
        '{"url": "file:///somewhere/else", "dir_info": {}}', encoding='utf-8')
    item = _entry(python(env))
    assert _status(item) == ('disabled', 'changed') and item['source'] == 'file:///somewhere/else'
    assert len(imports(tmp_path, 'scratch.enabled')) == 2


def test_an_editable_install_stays_enabled_while_its_code_changes(scratch, tmp_path):
    env = scratch.environment('env')
    source = project(tmp_path / 'projects' / 'enabled-metric', 'enabled-metric', 'metrics', 'scratch.enabled')
    scratch.pip(env, 'install', '--no-index', '--no-deps', '--no-build-isolation', '-e', str(source))
    [environment] = extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    first = entries(environment)[KEY]
    assert _status(first) == ('ready', None) and first['source'] == source.resolve().as_uri()
    # The code changes; the installation does not.
    module = source / 'enabled_metric.py'
    module.write_text(plugin('scratch.enabled', 'metrics', after='CHANGED = True'), encoding='utf-8')
    second = _entry(python(env))
    assert _status(second) == ('ready', None)
    assert (second['version'], second['location'], second['source']) == (first['version'], first['location'],
                                                                         first['source'])
    assert second['code_sha256'] != first['code_sha256'] and second['identity_sha256'] != first['identity_sha256']
    assert len(imports(tmp_path, 'scratch.enabled')) == 2


def test_two_environments_over_one_base_interpreter_are_enabled_apart(scratch, tmp_path):
    one, two = scratch.environment('one'), scratch.environment('two')
    assert os.path.realpath(python(one)) == os.path.realpath(python(two))
    for env in (one, two):
        simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    extensions.enable(str(ROOT), _one(python(one)), 'enabled-metric')
    assert _status(_entry(python(one))) == ('ready', None)
    assert _status(_entry(python(two))) == ('disabled', 'not_enabled')
    assert list(extensions.read_enabled()) == [(os.path.realpath(one), python(one))]
    # Both at once: each as it is installed there.
    extensions.enable(str(ROOT), [(python(one), ('evaluation',)), (python(two), ('search',))], 'enabled-metric')
    assert sorted(extensions.read_enabled()) == sorted([(os.path.realpath(one), python(one)),
                                                        (os.path.realpath(two), python(two))])
    extensions.disable(str(ROOT), _one(python(two)), 'enabled-metric')
    assert list(extensions.read_enabled()) == [(os.path.realpath(one), python(one))]


def test_one_environment_is_one_executable_however_it_is_spelled(scratch, tmp_path):
    """G10, canonical: the real path of the executable's directory and its name, links followed while they stay in
    the environment (``python3`` -> ``python``) and not out of it (``python`` -> the base interpreter)."""
    env = scratch.environment('env')
    simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    canonical = python(env)
    assert os.path.dirname(canonical) == os.path.realpath(env / 'bin') and os.path.islink(canonical)
    assert not os.path.realpath(canonical).startswith(os.path.realpath(env) + os.sep)  # its link leaves the venv
    assert os.path.islink(env / 'bin/python3') and os.path.islink(env / 'bin/python')
    for spelled in (str(env / 'bin/python'), str(env / 'bin/python3'), f'{env}/bin/../bin/python3',
                    str(env / 'bin/python3.11')):
        if os.path.lexists(spelled):
            assert extensions.executable_path(spelled) == canonical, spelled
    if str(tmp_path).startswith('/private/'):  # macOS: /var is /private/var
        assert extensions.executable_path(str(tmp_path).removeprefix('/private') + '/env/bin/python3') == canonical
    extensions.enable(str(ROOT), _one(str(env / 'bin/python3')), 'enabled-metric')
    assert list(extensions.read_enabled()) == [(os.path.realpath(env), canonical)]
    assert _status(_entry(python(env))) == ('ready', None)
    # The project's two interpreters stay two environments: the venv's link to its base leaves the venv.
    venv, base = ROOT / '.venv/bin/python', ROOT / '.runtime/simnibs-4.6.0/bin/python'
    if venv.exists() and base.exists():
        assert extensions.executable_path(str(venv)) != extensions.executable_path(str(base))
        assert os.path.dirname(extensions.executable_path(str(venv))) == os.path.realpath(ROOT / '.venv/bin')


def test_concurrent_changes_of_the_enablement_are_all_kept(scratch, tmp_path):
    """Commands at once, each a read, a change and a write of ``enabled.json``: none undoes another's."""
    env = scratch.environment('env')
    site = scratch.site(env)
    names = [f'race-{index}' for index in range(3)]
    for name in names:
        simple(site, name, 'metrics', f'scratch.{name.replace("-", "")}')
    data = os.environ['EEGLAYOUTLAB_DATA_DIR']

    def run_all(action: str) -> None:
        started = [subprocess.Popen([sys.executable, '-c', 'import sys; from eeglayoutlab.cli.main import main; '
                                     'sys.exit(main(sys.argv[1:]))', 'plugins', action, name, '--root', str(ROOT),
                                     '--python', python(env), '--data-dir', data],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for name in names]
        for process in started:
            _, err = process.communicate(timeout=120)
            assert process.returncode == 0, err.decode()

    for _ in range(2):
        run_all('enable')
        assert sorted(next(iter(extensions.read_enabled().values()), {})) == names
        run_all('disable')
        assert extensions.read_enabled() == {}


def test_a_doctor_names_an_enablement_under_another_executable_of_the_environment(scratch, tmp_path):
    env = scratch.environment('env')
    simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    other = env / 'bin/pyalt'  # a launcher of its own, in the same prefix
    other.write_text('#!/bin/sh\nexec "$(dirname "$0")/python" "$@"\n', encoding='utf-8')
    other.chmod(0o755)
    extensions.enable(str(ROOT), _one(str(other)), 'enabled-metric')
    assert _status(_entry(python(env))) == ('disabled', 'not_enabled')
    lines: list[str] = []
    cfg = RuntimeConfig(repository_root=str(ROOT), python=python(env), native_python=python(env))
    quickstart._doctor_plugins(str(ROOT), cfg, True, lines.append)
    assert any(line.startswith('[WARN]') and extensions.executable_path(str(other)) in line for line in lines), lines


def test_an_enablement_that_cannot_be_read_enables_nothing_and_is_not_overwritten(scratch):
    env = scratch.environment('env')
    simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    path = Path(extensions.enabled_path())
    path.parent.mkdir(parents=True)
    for text in ('{"schema": "eeglayoutlab-extensions-enabled/1", "environments": [',
                 '{"schema": "eeglayoutlab-extensions-enabled/1", "environments": [{"prefix": 3}]}',
                 '{"schema": "other", "environments": []}'):
        path.write_text(text, encoding='utf-8')
        assert extensions.read_enabled() == {} and extensions.enablement_state() == 'unreadable'
        assert _status(_entry(python(env))) == ('disabled', 'not_enabled')
        for action in (extensions.enable, extensions.disable):
            with pytest.raises(extensions.ExtensionsError) as raised:
                action(str(ROOT), _one(python(env)), 'enabled-metric')
            assert raised.value.reason == 'enablement_unreadable'
            assert path.read_text(encoding='utf-8') == text
    path.unlink()
    assert extensions.enablement_state() == 'missing'
    extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    assert extensions.enablement_state() == 'ok' and _status(_entry(python(env))) == ('ready', None)


def test_an_enablement_that_names_an_environment_twice_cannot_be_read(scratch):
    env = scratch.environment('env')
    simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    record = {'version': '1.0', 'location': '/nowhere', 'source': None}
    key = {'prefix': os.path.realpath(env), 'executable': python(env)}
    path = Path(extensions.enabled_path())
    path.parent.mkdir(parents=True)
    text = jsjson.stringify({'schema': extensions.ENABLED_SCHEMA, 'environments': [
        {**key, 'distributions': {'first-metric': record}}, {**key, 'distributions': {'second-metric': record}}]})
    path.write_text(text, encoding='utf-8')
    assert extensions.enablement_state() == 'unreadable' and extensions.read_enabled() == {}
    with pytest.raises(extensions.ExtensionsError) as raised:
        extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
    assert raised.value.reason == 'enablement_unreadable' and path.read_text(encoding='utf-8') == text


@pytest.mark.parametrize('name', ['enabled.json', 'catalog.json', '.lock'])
def test_a_special_file_in_place_of_a_file_of_the_data_directory_blocks_nothing(scratch, name):
    env = scratch.environment('env')
    simple(scratch.site(env), 'enabled-metric', 'metrics', 'scratch.enabled')
    directory = Path(extensions.enabled_path()).parent
    directory.mkdir(parents=True)
    fifo = directory / name
    os.mkfifo(fifo)

    def enable() -> str:
        try:
            extensions.enable(str(ROOT), _one(python(env)), 'enabled-metric')
        except extensions.ExtensionsError as error:
            return error.reason
        return 'enabled'

    try:
        finished, state, _ = within(30, extensions.enablement_state)
        assert finished and state == ('unreadable' if name == 'enabled.json' else 'missing')
        finished, listed, _ = within(60, extensions.catalog, str(ROOT), _one(python(env)))
        assert finished and [item['status'] for item in listed[0]['entries']] == ['disabled']
        finished, reason, _ = within(60, enable)
        assert finished and reason == {'enabled.json': 'enablement_unreadable', 'catalog.json': 'enabled',
                                       '.lock': 'unwritable'}[name], reason
    finally:
        try:
            os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
        except OSError:
            pass
