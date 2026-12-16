"""The probe of plugins (plan 0006, slice 5; ``eeglayoutlab.workers.extension_probe``, ``jobs.extensions``).

- An entry that is not enabled is listed from its metadata alone: its module is never imported (the marker its import
  would write is never written), whatever the command (the listing, the kit's check).
- Each enabled entry is loaded in a process of its own: a plugin that raises, exits, hangs (with a process of its
  own), imports a module of ``eeglayoutlab`` from outside the code tree, or breaks the resolver's rules or its
  declaration's is refused alone, with its reason, and the others are ready. A hung probe's whole session is ended.
- Entries that share a group and a name are refused, enabled or not, and none of them is imported.
- What a plugin prints at import does not reach the probe's answer.
- An interpreter that cannot be started is an error of its environment, not of an entry.
- A probe is bounded in time whatever its plugin leaves running (a process in a session of its own holding every
  descriptor), is read as soon as it answers (a startup file that leaves a thread running), and what it writes is
  bounded.
- An entry whose modules a startup file imported before the probe is ``origin``; so is one whose declaration's
  reading imports what the identity does not name.
- A load that waits its turn reads the enablement again, and loads nothing that was disabled meanwhile.
- A probe that hung or crashed leaves no temporary file behind; its failure is kept, as every answer is, under what it
  said it resolved before the import.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

from eeglayoutlab.jobs import extensions

from .probe_support import (MARKERS, METRIC, ROOT, Scratch, distribution, enable_directly, entries, gone, imports,
                            kill_listed, plugin, python, simple, within)

READY = {('noise_models', 'scratch.noise', 'ready-noise'), ('metrics', 'scratch.metric', 'ready-metric'),
         ('coordinate_formats', 'scratch.format', 'ready-format')}
OUTSIDE = '''
import importlib.util, os, sys
_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'elsewhere_impl.py')
_spec = importlib.util.spec_from_file_location('eeglayoutlab.elsewhere', _path)
_module = importlib.util.module_from_spec(_spec)
sys.modules['eeglayoutlab.elsewhere'] = _module
_spec.loader.exec_module(_module)
'''
HANG = '''
_child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])
with open(os.path.join(_MARKERS, 'hang.child'), 'w', encoding='utf-8') as _stream:
    _stream.write(str(_child.pid))
time.sleep(600)
'''
ENABLED = ('ready-noise', 'ready-metric', 'ready-format', 'broken-metric', 'exit-metric', 'crash-metric',
           'hang-metric', 'outside-metric', 'host-metric', 'no-describe', 'bad-label', 'dup-one', 'bad-name')


@pytest.fixture(scope='module')
def zoo(tmp_path_factory) -> str:
    """An environment with a plugin of each kind the probe tells apart; its interpreter."""
    scratch = Scratch(tmp_path_factory.mktemp('probe'))
    env = scratch.environment('zoo')
    site = scratch.site(env)
    simple(site, 'ready-noise', 'noise_models', 'scratch.noise',
           after="print('printed at import')\nos.write(1, b'written to the descriptor at import\\n')")
    simple(site, 'ready-metric', 'metrics', 'scratch.metric')
    simple(site, 'ready-format', 'coordinate_formats', 'scratch.format')
    simple(site, 'broken-metric', 'metrics', 'scratch.broken', after="raise RuntimeError('broken at import')")
    simple(site, 'exit-metric', 'metrics', 'scratch.exit', after='raise SystemExit(0)')
    simple(site, 'crash-metric', 'metrics', 'scratch.crash', after='os._exit(3)')
    simple(site, 'hang-metric', 'metrics', 'scratch.hang', before='import subprocess, sys, time', after=HANG)
    distribution(site, 'dep-outside', files={'dep_outside.py': OUTSIDE.lstrip(), 'elsewhere_impl.py': 'VALUE = 1\n'})
    distribution(site, 'outside-metric', files={'outside_metric.py': plugin('scratch.outside', 'metrics',
                                                                            before='import dep_outside')},
                 points={'metrics': {'scratch.outside': 'outside_metric:Plugin'}}, requires=['dep-outside'])
    simple(site, 'host-metric', 'metrics', 'scratch.host', before='from eeglayoutlab.core import jsmath')
    simple(site, 'no-describe', 'metrics', 'scratch.nodescribe',
           body=METRIC.replace('    def describe(self):\n        return {{}}\n', ''))
    simple(site, 'bad-label', 'metrics', 'scratch.badlabel',
           body=METRIC.replace("label = {{'en': 'Scratch metric'}}", "label = {{'fr': 'Mesure'}}"))
    simple(site, 'dup-one', 'metrics', 'scratch.dup')
    simple(site, 'dup-two', 'metrics', 'scratch.dup')
    simple(site, 'bad-name', 'metrics', 'Scratch.Bad')
    distribution(site, 'no-version', None, files={'no_version.py': plugin('scratch.noversion', 'metrics')},
                 points={'metrics': {'scratch.noversion': 'no_version:Plugin'}})
    simple(site, 'disabled-metric', 'metrics', 'scratch.disabled')
    return python(env)


@pytest.fixture
def markers(tmp_path, monkeypatch) -> Path:
    directory = tmp_path / 'markers'
    directory.mkdir()
    monkeypatch.setenv(MARKERS, str(directory))
    return directory


def _statuses(catalog: dict) -> dict[str, tuple]:
    return {item['distribution']: (item['status'], item.get('reason'), item.get('detail'), item.get('at'))
            for item in catalog['entries']}


def test_entries_that_are_not_enabled_are_listed_from_metadata_and_never_imported(zoo, markers):
    catalog = extensions.environment_catalog(str(ROOT), zoo)
    assert not catalog.get('error') and catalog['prefix'] == os.path.realpath(Path(zoo).parents[1])
    assert catalog['executable'] == zoo and catalog['roles'] == ['evaluation', 'search']
    found = _statuses(catalog)
    assert found.pop('dup-one') == found.pop('dup-two') == ('refused', 'duplicate', None, None)
    assert found.pop('bad-name') == ('refused', 'name', None, None)
    assert found.pop('no-version') == ('refused', 'metadata', None, None)
    assert set(found.values()) == {('disabled', 'not_enabled', None, None)} and len(found) == 12
    # Each entry as its metadata says, the distribution's metadata by its real path; the dependency has no entry.
    item = entries(catalog)[('metrics', 'scratch.metric', 'ready-metric')]
    assert (item['version'], item['target'], item['source'], item['enabled']) == ('1.0', 'ready_metric:Plugin', None,
                                                                                  False)
    [site] = Path(zoo).parents[1].glob('lib/python3.*/site-packages')
    assert item['location'] == os.path.realpath(site / 'ready_metric-1.0.dist-info')
    assert 'dep-outside' in catalog['installed'] and 'dep-outside' not in found
    # The kit's check reads it with the resolver and does not load it.
    [(environment, checked)] = extensions.check(str(ROOT), [(zoo, extensions.ROLES)], 'disabled-metric')
    assert [(item['status'], item['reason'], item['refusals'], item['findings']) for item in checked] == [
        ('disabled', 'not_enabled', [], [])]
    assert 'scratch.disabled' in checked[0]['report']
    assert list(markers.iterdir()) == []


@pytest.fixture
def private_temporary(tmp_path, monkeypatch) -> Path:
    """A temporary directory of this test's own for the service's temporary files (each probe's directory, which is
    its working directory and its ``TMPDIR`` and so holds the loader's bytecode prefix too, and each request): what
    is left there is this test's, whatever other test processes start at the same time."""
    directory = tmp_path / 'temporary'
    directory.mkdir()
    monkeypatch.setattr(tempfile, 'tempdir', str(directory))
    return directory


@pytest.fixture
def probe_directories(monkeypatch) -> list:
    """The temporary directory made for each probe."""
    made, make = [], tempfile.TemporaryDirectory

    def recorded(*arguments, **keywords):
        found = make(*arguments, **keywords)
        made.append(Path(found.name))
        return found

    monkeypatch.setattr(tempfile, 'TemporaryDirectory', recorded)
    return made


def test_each_enabled_entry_is_loaded_alone_in_a_process_of_its_own(zoo, markers, monkeypatch, private_temporary,
                                                                     probe_directories):
    enable_directly(zoo, ENABLED)
    monkeypatch.setattr(extensions, 'LOAD_SECONDS', 3.0)
    catalog = extensions.environment_catalog(str(ROOT), zoo)
    # Every probe's directory was made in this test's own, and a probe that hung or crashed leaves nothing behind
    # either.
    assert len(probe_directories) > len(ENABLED)
    assert {directory.parent for directory in probe_directories} == {private_temporary}
    assert list(private_temporary.iterdir()) == []
    found = _statuses(catalog)
    assert found == {
        'ready-noise': ('ready', None, None, None), 'ready-metric': ('ready', None, None, None),
        'ready-format': ('ready', None, None, None),
        'broken-metric': ('refused', 'load', None, None), 'exit-metric': ('refused', 'load', None, None),
        'crash-metric': ('refused', 'probe_failed', None, None), 'hang-metric': ('refused', 'timeout', None, None),
        'outside-metric': ('refused', 'origin', None, None), 'host-metric': ('refused', 'resolution', 'host', None),
        'no-describe': ('refused', 'declaration', 'method', 'describe'),
        'bad-label': ('refused', 'declaration', 'language', 'label.fr'),
        'dup-one': ('refused', 'duplicate', None, None), 'dup-two': ('refused', 'duplicate', None, None),
        'bad-name': ('refused', 'name', None, None), 'no-version': ('refused', 'metadata', None, None),
        'disabled-metric': ('disabled', 'not_enabled', None, None)}
    by = {item['distribution']: item for item in catalog['entries']}
    assert 'RuntimeError: broken at import' in by['broken-metric']['message']
    assert 'SystemExit' in by['exit-metric']['message'] and 'status 3' in by['crash-metric']['message']
    assert 'eeglayoutlab.elsewhere' in by['outside-metric']['message']
    for distribution_name in ('ready-noise', 'ready-metric', 'ready-format'):
        ready = by[distribution_name]
        assert len(ready['identity_sha256']) == 64 and len(ready['code_sha256']) == 64
        assert ready['entry']['distribution'] == distribution_name and ready['findings'] == []
        assert ready['declaration']['api'] == '>=1.0.0,<2.0.0' and 'Scratch' in ready['declaration']['label']['en']
    assert by['ready-format']['declaration']['read'] is True and by['ready-format']['declaration']['write'] is False
    assert by['ready-noise']['declaration']['option_schema']['properties']['rho']['default'] == 0.5
    # Every plugin that was imported was imported once, each in a process of its own, none in this one; what was not
    # enabled, a duplicate, or refused before the import, never was.
    loaded = {name: imports(markers, name) for name in ('scratch.noise', 'scratch.metric', 'scratch.format',
                                                        'scratch.broken', 'scratch.exit', 'scratch.crash',
                                                        'scratch.hang', 'scratch.outside', 'scratch.nodescribe',
                                                        'scratch.badlabel')}
    assert all(len(seen) == 1 for seen in loaded.values()), loaded
    pids = [seen[0][0] for seen in loaded.values()]
    assert len(set(pids)) == len(pids) and os.getpid() not in pids
    for name in ('scratch.dup', 'scratch.disabled', 'scratch.host', 'scratch.noversion', 'Scratch.Bad'):
        assert imports(markers, name) == [], name
    # The hung probe and the process its plugin started are ended.
    assert gone(loaded['scratch.hang'][0][0]) and gone(int((markers / 'hang.child').read_text()))
    assert not [name for name in sys.modules if name.startswith(('ready_', 'broken_', 'outside_', 'dep_outside'))]
    # Read again, nothing is loaded: the catalog keeps every answer while what it was read from is unchanged, the
    # probes that hung or crashed after they said what they resolved included (their preliminary line).
    started = []
    run = extensions._run
    monkeypatch.setattr(extensions, '_run', lambda root, executable, arguments, seconds: (
        started.append(arguments[0]), run(root, executable, arguments, seconds))[1])
    again = extensions.environment_catalog(str(ROOT), zoo)
    assert started == ['identify'] and again['entries'] == catalog['entries']
    assert all(len(imports(markers, name)) == 1 for name in loaded)


def test_entries_that_share_a_group_and_a_name_are_refused_enabled_or_not(tmp_path, markers):
    scratch = Scratch(tmp_path)
    env = scratch.environment('dups')
    site = scratch.site(env)
    simple(site, 'dup-one', 'metrics', 'scratch.dup')
    simple(site, 'dup-two', 'metrics', 'scratch.dup')
    distribution(site, 'dup-three', files={'dup_three.py': plugin('scratch.dup3', 'noise_models')},
                 points={'noise_models': {'scratch.dup': 'dup_three:Plugin'}})  # another group: no duplicate
    found = _statuses(extensions.environment_catalog(str(ROOT), python(env)))
    assert found == {'dup-one': ('refused', 'duplicate', None, None), 'dup-two': ('refused', 'duplicate', None, None),
                     'dup-three': ('disabled', 'not_enabled', None, None)}
    enable_directly(python(env), ['dup-one', 'dup-three'])
    found = _statuses(extensions.environment_catalog(str(ROOT), python(env)))
    assert found == {'dup-one': ('refused', 'duplicate', None, None), 'dup-two': ('refused', 'duplicate', None, None),
                     'dup-three': ('ready', None, None, None)}
    assert imports(markers, 'scratch.dup') == [] and len(imports(markers, 'scratch.dup3')) == 1
    # Once the other is gone, the enabled one is loaded.
    shutil.rmtree(site / 'dup_two-1.0.dist-info')
    (site / 'dup_two.py').unlink()
    found = _statuses(extensions.environment_catalog(str(ROOT), python(env)))
    assert found == {'dup-one': ('ready', None, None, None), 'dup-three': ('ready', None, None, None)}
    # dup-three is loaded again too: the directory its module was found in changed (its witness).
    assert len(imports(markers, 'scratch.dup')) == 1 and len(imports(markers, 'scratch.dup3')) == 2


def test_an_interpreter_that_cannot_be_started_is_an_error_of_its_environment(tmp_path):
    missing = extensions.environment_catalog(str(ROOT), str(tmp_path / 'no-such/bin/python'))
    assert (missing['error'], missing['prefix'], missing['entries']) == ('probe_failed', None, [])
    failing = tmp_path / 'failing'
    failing.write_text('#!/bin/sh\necho not json\nexit 0\n', encoding='utf-8')
    failing.chmod(0o755)
    answer = extensions.environment_catalog(str(ROOT), str(failing))
    assert answer['error'] == 'probe_failed' and 'no answer' in answer['message']
    # Nothing is kept of an environment that could not be read.
    assert not Path(extensions.catalog_path()).exists()


# --- Review of slice 5 ------------------------------------------------------------------------------------------------

DETACHED = '''
_child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True)
with open(os.path.join(_MARKERS, 'detached.children'), 'a', encoding='utf-8') as _stream:
    _stream.write(f'{_child.pid}\\n')
'''
# Every interpreter of the environment starts a thread that does not end and makes ``os._exit`` wait for ever.
LINGER = ('import threading, time; threading.Thread(target=time.sleep, args=(600,)).start()\n'
          'import os, time; os._exit = lambda code: time.sleep(600)\n')
DESCRIPTOR = '''
class _Imports:
    """A descriptor whose reading imports a module: the declaration's reading runs plugin code too."""
    def __get__(self, instance, owner):
        import dep_outside
        return {'en': 'Scratch metric'}
'''


def _env(tmp_path: Path) -> tuple[Path, Path]:
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    return env, scratch.site(env)


def test_a_probe_is_bounded_in_time_whatever_its_plugin_leaves_running(tmp_path, markers, monkeypatch):
    """A plugin that starts a process in a session of its own, which keeps every descriptor it inherited: the probe
    that answers is read at once, the probe that hangs is ended at its limit, and neither waits for that process."""
    env, site = _env(tmp_path)
    simple(site, 'detached-ready', 'metrics', 'scratch.detachedready', before='import subprocess, sys',
           after=DETACHED)
    simple(site, 'detached-hang', 'metrics', 'scratch.detachedhang', before='import subprocess, sys, time',
           after=DETACHED + 'time.sleep(600)\n')
    enable_directly(python(env), ['detached-ready', 'detached-hang'])
    monkeypatch.setattr(extensions, 'LOAD_SECONDS', 3.0)
    try:
        finished, result, elapsed = within(60, extensions.environment_catalog, str(ROOT), python(env))
        assert finished and elapsed < 12, f'{elapsed:.1f} s'
        assert _statuses(result) == {'detached-ready': ('ready', None, None, None),
                                     'detached-hang': ('refused', 'timeout', None, None)}
    finally:
        kill_listed(markers / 'detached.children')


def test_a_probe_that_answers_and_then_lingers_is_read_at_once(tmp_path, markers, monkeypatch):
    """Every interpreter of the environment starts a thread that does not end and cannot end at once (a startup
    file): each probe answers and does not exit. Its answer is taken when it is given, not at its limit, and the
    probe is ended."""
    env, site = _env(tmp_path)
    simple(site, 'linger-metric', 'metrics', 'scratch.linger')
    enable_directly(python(env), ['linger-metric'])
    (site / 'linger.pth').write_text(LINGER, encoding='utf-8')
    monkeypatch.setattr(extensions, 'READ_SECONDS', 20.0)
    monkeypatch.setattr(extensions, 'LOAD_SECONDS', 20.0)
    finished, result, elapsed = within(120, extensions.environment_catalog, str(ROOT), python(env))
    assert finished and not result.get('error') and elapsed < 10, (elapsed, result.get('error'))
    assert _statuses(result) == {'linger-metric': ('ready', None, None, None)}


def test_what_a_plugin_writes_is_bounded(tmp_path, markers, monkeypatch):
    env, site = _env(tmp_path)
    simple(site, 'loud-metric', 'metrics', 'scratch.loud',
           after="for _ in range(8):\n    os.write(1, b'o' * (1 << 20))\n    os.write(2, b'e' * (1 << 20))\n"
                 "raise RuntimeError('loud')")
    enable_directly(python(env), ['loud-metric'])
    finished, result, elapsed = within(60, extensions.environment_catalog, str(ROOT), python(env))
    assert finished
    [item] = result['entries']
    assert (item['status'], item['reason']) == ('refused', 'load') and 'loud' in item['message']
    assert len(item['message']) <= 2000


def test_an_entry_whose_modules_a_startup_file_imported_is_refused(tmp_path, markers):
    """A path file's ``import`` line runs at every start of the interpreter, before the probe: the entry's module is
    already loaded, so its import is not the probe's to watch."""
    env, site = _env(tmp_path)
    simple(site, 'preload-metric', 'metrics', 'scratch.preload')
    simple(site, 'plain-metric', 'metrics', 'scratch.plain')
    (site / 'preload.pth').write_text('import preload_metric\n', encoding='utf-8')
    enable_directly(python(env), ['preload-metric', 'plain-metric'])
    found = _statuses(extensions.environment_catalog(str(ROOT), python(env)))
    assert found == {'preload-metric': ('refused', 'origin', None, None),
                     'plain-metric': ('ready', None, None, None)}


def test_modules_imported_while_the_declaration_is_read_are_audited(tmp_path, markers):
    env, site = _env(tmp_path)
    distribution(site, 'dep-outside', files={'dep_outside.py': OUTSIDE.lstrip(), 'elsewhere_impl.py': 'VALUE = 1\n'})
    body = METRIC.replace("label = {{'en': 'Scratch metric'}}", 'label = _Imports()')
    distribution(site, 'sneaky-metric', files={'sneaky_metric.py': plugin('scratch.sneaky', 'metrics', after=DESCRIPTOR,
                                                                          body=body)},
                 points={'metrics': {'scratch.sneaky': 'sneaky_metric:Plugin'}}, requires=['dep-outside'])
    enable_directly(python(env), ['sneaky-metric'])
    [item] = extensions.environment_catalog(str(ROOT), python(env))['entries']
    assert (item['status'], item['reason']) == ('refused', 'origin') and 'eeglayoutlab.elsewhere' in item['message']


def test_a_queued_load_reads_the_enablement_again_before_it_starts(tmp_path, markers, monkeypatch):
    env, site = _env(tmp_path)
    simple(site, 'queue-one', 'metrics', 'scratch.queueone')
    simple(site, 'queue-two', 'metrics', 'scratch.queuetwo')
    enable_directly(python(env), ['queue-one', 'queue-two'])
    monkeypatch.setattr(extensions, 'PARALLEL', 1)
    run, loaded = extensions._run, []

    def disable_the_other(root, executable, arguments, seconds):
        answer = run(root, executable, arguments, seconds)
        if arguments[0] == 'load' and not loaded:
            loaded.append(arguments[1])
            found = extensions.read_enabled()
            for held in found.values():
                held.pop('queue-two' if arguments[1] == 'queue-one' else 'queue-one', None)
            extensions._write_enabled(found)
        return answer

    monkeypatch.setattr(extensions, '_run', disable_the_other)
    found = _statuses(extensions.environment_catalog(str(ROOT), python(env)))
    other = 'queue-two' if loaded == ['queue-one'] else 'queue-one'
    assert found[loaded[0]] == ('ready', None, None, None)
    assert found[other] == ('disabled', 'not_enabled', None, None)
    assert imports(markers, f'scratch.{other.replace("-", "")}') == []
