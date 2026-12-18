"""The catalog of plugins (plan 0006, slice 5; ``jobs.extensions``, "The catalog").

Each environment's listing and each loaded entry's answer are kept in ``<data directory>/extensions/catalog.json``
and read again only where what they were read from changed:

- the listing, when the probe's code (its closure, and the host's modules it and the check of declarations run),
  the import path or the site stamp changed (a name in a directory of the path, a path file, an editable install's
  files, a distribution's metadata files, where a metadata directory really is);
- an entry's answer, when any of those changed, or its witness did (the files the resolver read, the directories it
  listed, the metadata it read, what it found missing, and a missing module found now), or the entry or its
  enablement did; the stamp kept is the probe's, of what it read, and an answer read while its files changed is
  ``changed_during_probe`` and kept by nothing;
- everything, with ``refresh`` (``eeglayoutlab plugins --refresh``); the entries of a distribution, with a set of
  names (``enable``, ``check``).

A catalog that cannot be read is read again in full, and any part of it that is not what it should be is read
again (a kept answer without its witness and stamp included); ``write=False`` (``doctor``) keeps nothing. A special
file in a directory of the path never blocks a reading.

Each listing and load is kept only when the probe read the environment of the reading throughout (its import path
and site stamp at its start and its end are the reading's ``identify``'s), else it is read once more, and an entry
is loaded twice at most; a load tried again reads the enablement again. A load that hangs or dies is kept under the
preliminary line it gave before its import (what it resolved), and loaded again when that changes; one that ended
before the line is kept by nothing. The site stamp holds the startup modules of the path and the files of what a startup file imported, so
one edited in place is read again; ``conda-meta`` is stamped by its real path.
"""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import shutil

import pytest

from eeglayoutlab.adapters.extensions import identity, options, stamps
from eeglayoutlab.jobs import extensions
from eeglayoutlab.schemas import jsjson

from .probe_support import (MARKERS, ROOT, Scratch, distribution, enable_directly, imports, plugin, python, resolved,
                            simple, within)


@pytest.fixture
def started(monkeypatch) -> list:
    """Each probe started that reads or loads: ``mode`` or ``(mode, distribution)`` (not the ``stamp`` check of
    answers as they are kept)."""
    found: list = []
    run = extensions._run

    def counted(root, executable, arguments, seconds):
        if arguments[0] != 'stamp':
            found.append(arguments[0] if arguments[0] in ('identify', 'list') else (arguments[0], arguments[1]))
        return run(root, executable, arguments, seconds)

    monkeypatch.setattr(extensions, '_run', counted)
    return found


def _taken(found: list) -> list:
    taken = list(found)
    found.clear()
    return taken


@pytest.fixture
def env(tmp_path, monkeypatch) -> Path:
    """An environment with two enabled plugins, one of which imports a dependency, and the dependency."""
    monkeypatch.setenv(MARKERS, str(tmp_path))
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    site = scratch.site(env)
    simple(site, 'first-metric', 'metrics', 'scratch.first')
    distribution(site, 'dep-x', files={'dep_x.py': 'VALUE = 1\n'})
    distribution(site, 'second-metric', files={'second_metric.py': plugin('scratch.second', 'metrics',
                                                                          before='import dep_x')},
                 points={'metrics': {'scratch.second': 'second_metric:Plugin'}}, requires=['dep-x'])
    enable_directly(python(env), ['first-metric', 'second-metric'])
    return env


def _catalog(env: Path, **options) -> dict:
    return extensions.environment_catalog(str(ROOT), python(env), **options)


def _site(env: Path) -> Path:
    [site] = env.glob('lib/python3.*/site-packages')
    return site


def test_answers_are_kept_until_what_they_were_read_from_changes(env, started, monkeypatch):
    site = _site(env)
    first = _catalog(env)
    assert [item['status'] for item in first['entries']] == ['ready', 'ready']
    assert Counter(map(str, _taken(started))) == Counter(['identify', 'list', "('load', 'first-metric')",
                                                          "('load', 'second-metric')"])
    assert _catalog(env)['entries'] == first['entries'] and _taken(started) == ['identify']
    # A plugin's module changed: its entry is loaded again, the listing and the other entry are kept.
    (site / 'first_metric.py').write_text(plugin('scratch.first', 'metrics', after='CHANGED = 1'), encoding='utf-8')
    changed = _catalog(env)
    assert _taken(started) == ['identify', ('load', 'first-metric')]
    assert changed['entries'][0]['code_sha256'] != first['entries'][0]['code_sha256']
    assert changed['entries'][1] == first['entries'][1]
    # A dependency's metadata changed: the listing is read again (its metadata is in the site stamp), and so is
    # every entry, each answer being kept with the site stamp it was read under.
    metadata = site / 'dep_x-1.0.dist-info/METADATA'
    metadata.write_text(metadata.read_text(encoding='utf-8') + 'Summary: changed\n', encoding='utf-8')
    _catalog(env)
    assert Counter(map(str, _taken(started))) == Counter(['identify', 'list', "('load', 'first-metric')",
                                                          "('load', 'second-metric')"])
    # A distribution with no entry point installed beside them: the listing is read again, and so is each entry
    # whose witness lists that directory (a module there could now hide one of theirs).
    distribution(site, 'unrelated', files={'unrelated.py': ''})
    _catalog(env)
    assert Counter(map(str, _taken(started))) == Counter(['identify', 'list', "('load', 'first-metric')",
                                                          "('load', 'second-metric')"])
    # Refreshed: everything; a set of distributions: their entries.
    _catalog(env, refresh=True)
    assert Counter(map(str, _taken(started))) == Counter(['identify', 'list', "('load', 'first-metric')",
                                                          "('load', 'second-metric')"])
    _catalog(env, refresh={'second-metric'})
    assert _taken(started) == ['identify', ('load', 'second-metric')]
    # Another probe: everything.
    monkeypatch.setattr(extensions, '_probe_code', lambda root: 'another probe')
    _catalog(env)
    assert Counter(map(str, _taken(started))) == Counter(['identify', 'list', "('load', 'first-metric')",
                                                          "('load', 'second-metric')"])


def test_enablement_changes_which_entries_are_loaded(env, started, tmp_path):
    _catalog(env)
    _taken(started)
    extensions.disable(str(ROOT), [(python(env), extensions.ROLES)], 'first-metric')
    assert _taken(started) == ['identify', 'identify']  # the disable's own reading of the prefix, then the catalog
    listed = {item['distribution']: item['status'] for item in _catalog(env)['entries']}
    assert listed == {'first-metric': 'disabled', 'second-metric': 'ready'} and _taken(started) == ['identify']
    loaded = len(imports(tmp_path, 'scratch.first'))
    extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], 'first-metric')
    assert ('load', 'first-metric') in _taken(started)
    assert len(imports(tmp_path, 'scratch.first')) == loaded + 1


def test_a_catalog_that_cannot_be_read_is_read_again_and_doctor_writes_none(env, started):
    path = Path(extensions.catalog_path())
    assert not path.exists()
    _catalog(env, write=False)
    assert not path.exists()
    _taken(started)
    _catalog(env)
    assert path.exists() and len(_taken(started)) == 4
    path.write_text('{"schema": "eeglayoutlab-extensions-catalog/2", "environments": [{', encoding='utf-8')
    entries = _catalog(env)['entries']
    assert len(_taken(started)) == 4 and [item['status'] for item in entries] == ['ready', 'ready']
    kept = jsjson.parse(path.read_text(encoding='utf-8'))
    assert kept['schema'] == 'eeglayoutlab-extensions-catalog/2' and len(kept['environments']) == 1
    environment = kept['environments'][0]
    assert (environment['prefix'], environment['executable']) == (os.path.realpath(env), python(env))
    assert sorted(probe['result']['status'] for probe in environment['probes']) == ['ready', 'ready']


def test_each_environment_has_a_record_of_its_own(tmp_path):
    scratch = Scratch(tmp_path)
    one, two = scratch.environment('one'), scratch.environment('two')
    simple(scratch.site(one), 'only-here', 'metrics', 'scratch.here')
    listed = extensions.catalog(str(ROOT), [(python(one), ('evaluation',)), (python(two), ('search',))])
    assert [(item['roles'], [entry['distribution'] for entry in item['entries']]) for item in listed] == [
        (['evaluation'], ['only-here']), (['search'], [])]
    kept = jsjson.parse(Path(extensions.catalog_path()).read_text(encoding='utf-8'))
    assert sorted(item['executable'] for item in kept['environments']) == sorted([python(one), python(two)])


def test_the_stamps_follow_what_they_are_read_from(tmp_path):
    site = tmp_path / 'site'
    info = distribution(site, 'stamped', files={'stamped.py': 'A = 1\n'})
    stamp = stamps.site([str(site)])
    (site / 'stamped.py').write_text('A = 2\n', encoding='utf-8')
    assert stamps.site([str(site)]) == stamp  # a module's bytes are not the listing's
    for change in (lambda: (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: stamped\nVersion: 2\n'),
                   lambda: (site / 'a.pth').write_text('/nowhere\n'),
                   lambda: (site / 'a.pth').write_text('/elsewhere\n'),
                   lambda: (site / 'new_module.py').write_text(''),
                   lambda: (info / 'direct_url.json').write_text('{}')):
        change()
        assert stamps.site([str(site)]) != stamp
        stamp = stamps.site([str(site)])
    assert stamps.site([str(site), str(tmp_path)]) != stamp
    witness = {'files': [str(site / 'stamped.py')], 'directories': [str(site)], 'metadata': [str(info)],
               'missing': ['gone']}
    stamp = stamps.witness(witness)
    for change in (lambda: (site / 'stamped.py').write_text('A = 3\n'),
                   lambda: (site / 'another.py').write_text(''),
                   lambda: (info / 'RECORD').write_text('changed\n'),
                   lambda: (site / 'stamped.py').unlink()):
        change()
        assert stamps.witness(witness) != stamp
        stamp = stamps.witness(witness)
    assert stamps.witness({**witness, 'missing': ['gone', 'also']}) != stamp
    # A link: by its target.
    (tmp_path / 'target-a').write_text('x')
    (tmp_path / 'target-b').write_text('x')
    (site / 'stamped.py').symlink_to(tmp_path / 'target-a')
    stamp = stamps.witness(witness)
    (site / 'stamped.py').unlink()
    (site / 'stamped.py').symlink_to(tmp_path / 'target-b')
    assert stamps.witness(witness) != stamp


def test_environments_that_disagree_are_named(tmp_path):
    def environment(*ready, error=None) -> dict:
        return {'error': error, 'entries': [{'group': 'metrics', 'name': name, 'status': 'ready',
                                              'identity_sha256': identity} for name, identity in ready]}

    assert extensions.disagreements([environment(('a.b', '1'))]) == []
    assert extensions.disagreements([environment(('a.b', '1')), environment(('a.b', '1'))]) == []
    assert extensions.disagreements([environment(('a.b', '1')), environment(('a.b', '2'), ('c.d', '3'))]) == [
        'metrics:a.b', 'metrics:c.d']
    assert extensions.disagreements([environment(('a.b', '1')), environment(error='timeout')]) == []


# --- Review of slice 5: an installed change gives a fresh answer or a named refusal, never a stale identity ----------

KEY = ('metrics', 'scratch.kept', 'kept-metric')


def _kept_env(tmp_path: Path, name: str = 'env', **options) -> tuple[Path, Path]:
    """An environment with ``kept-metric`` enabled and its first answer kept; ``(env, site)``."""
    scratch = Scratch(tmp_path)
    env = scratch.environment(name)
    site = scratch.site(env)
    simple(site, 'kept-metric', 'metrics', 'scratch.kept', **options)
    enable_directly(python(env), ['kept-metric'])
    return env, site


def _item(env: Path, root: str = str(ROOT)) -> dict:
    [item] = [entry for entry in extensions.environment_catalog(root, python(env))['entries']
              if (entry['group'], entry['name'], entry['distribution']) == KEY]
    return item


def _agrees_with_a_fresh_reading(item: dict, env: Path, root: str = str(ROOT)) -> None:
    """The entry is what a fresh reading says: refused with the resolver's code when it refuses, else ready (or
    refused for a reason of its own load) with the identity it forms now; never an identity of before."""
    fresh = resolved(python(env), KEY[2], KEY[0], KEY[1], root=root)
    if fresh['refusals']:
        assert (item['status'], item.get('reason'), item.get('detail')) == (
            'refused', 'resolution', fresh['refusals'][0]['code']), item
    elif item['status'] == 'ready':
        assert {member: item['entry'][member] for member in identity.RESOLVED} == fresh['resolved'], (item, fresh)
    else:
        assert item['status'] == 'refused' and item['reason'] == 'changed_during_probe', item


def test_a_module_put_ahead_on_the_import_path_is_read_again(tmp_path, monkeypatch):
    """PYTHONPATH names a directory that holds a module of the plugin's name: the import system finds it first."""
    env, site = _kept_env(tmp_path)
    first = _item(env)
    assert first['status'] == 'ready'
    shadow = tmp_path / 'shadow'
    shadow.mkdir()
    shutil.copy(site / 'kept_metric.py', shadow / 'kept_metric.py')
    monkeypatch.setenv('PYTHONPATH', str(shadow))
    item = _item(env)
    _agrees_with_a_fresh_reading(item, env)
    assert (item['status'], item.get('detail')) == ('refused', 'unowned')


def test_an_earlier_path_file_that_comes_to_name_a_directory_holding_the_module_is_read_again(tmp_path):
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    site = scratch.site(env)
    empty, later, holding = tmp_path / 'empty', tmp_path / 'later', tmp_path / 'holding'
    for directory in (empty, later, holding):
        directory.mkdir()
    simple(later, 'kept-metric', 'metrics', 'scratch.kept')
    (site / 'a_first.pth').write_text(f'{empty}\n', encoding='utf-8')
    (site / 'b_second.pth').write_text(f'{later}\n', encoding='utf-8')
    enable_directly(python(env), ['kept-metric'])
    assert _item(env)['status'] == 'ready'
    shutil.copy(later / 'kept_metric.py', holding / 'kept_metric.py')
    (site / 'a_first.pth').write_text(f'{holding}\n', encoding='utf-8')
    item = _item(env)
    _agrees_with_a_fresh_reading(item, env)
    assert (item['status'], item.get('detail')) == ('refused', 'unowned')


def test_an_optional_module_that_was_missing_and_is_installed_on_a_new_path_is_read_again(tmp_path, monkeypatch):
    env, site = _kept_env(tmp_path, after='try:\n    import optional_x\nexcept ImportError:\n    optional_x = None')
    first = _item(env)
    assert first['status'] == 'ready'
    extra = tmp_path / 'extra'
    distribution(extra, 'optional-x', files={'optional_x.py': 'VALUE = 1\n'})
    monkeypatch.setenv('PYTHONPATH', str(extra))
    item = _item(env)
    _agrees_with_a_fresh_reading(item, env)
    assert item['status'] == 'ready' and item['identity_sha256'] != first['identity_sha256']


FINDER = """
import importlib.machinery


class Finder:
    \"\"\"A finder of the modules of one directory that is not on the import path.\"\"\"

    def __init__(self, directory):
        self.inner = importlib.machinery.FileFinder(directory, (importlib.machinery.SourceFileLoader, ['.py']))

    def find_spec(self, name, path=None, target=None):
        return self.inner.find_spec(name) if path is None else None
"""


def test_an_optional_module_that_was_missing_and_is_found_now_is_read_again(tmp_path):
    """The import system comes to find an optional module the plugin's answer found missing, and nothing else that
    is stamped changed (a finder of a startup file looks in a directory off the import path)."""
    outside = tmp_path / 'outside'
    outside.mkdir()
    env, site = _kept_env(tmp_path, after='try:\n    import optional_y\nexcept ImportError:\n    optional_y = None')
    (site / 'outside_finder.py').write_text(FINDER, encoding='utf-8')
    (site / 'zz_outside.pth').write_text(f'import sys, outside_finder; sys.meta_path.append(outside_finder.Finder('
                                         f'{str(outside)!r}))\n', encoding='utf-8')
    first = _item(env)
    assert first['status'] == 'ready'
    (outside / 'optional_y.py').write_text('VALUE = 1\n', encoding='utf-8')
    item = _item(env)
    _agrees_with_a_fresh_reading(item, env)
    assert item != first


def test_an_answer_is_kept_only_with_the_stamp_of_what_the_probe_read(tmp_path, monkeypatch):
    """The plugin's code changes after its probe answered and before the answer is kept: the answer kept is not
    identity(before) under the stamp of after."""
    env, site = _kept_env(tmp_path)
    run, changed = extensions._run, []

    def change_after_the_load(root, executable, arguments, seconds):
        answer = run(root, executable, arguments, seconds)
        if arguments[0] == 'load' and not changed:
            changed.append(True)
            (site / 'kept_metric.py').write_text(plugin('scratch.kept', 'metrics', after='CHANGED = 1'),
                                                 encoding='utf-8')
        return answer

    monkeypatch.setattr(extensions, '_run', change_after_the_load)
    first = _item(env)
    assert changed
    _agrees_with_a_fresh_reading(first, env)
    monkeypatch.setattr(extensions, '_run', run)
    _agrees_with_a_fresh_reading(_item(env), env)


def test_a_change_of_the_hosts_interface_or_declaration_check_reads_every_entry_again(tmp_path, monkeypatch, started):
    """The catalog's stamp holds the host's code that the probe and the check of declarations run, beyond the
    probe's closure: ``eeglayoutlab.plugins`` in the code tree, and the service's ``options``."""
    root = tmp_path / 'root'
    shutil.copytree(ROOT / 'src/eeglayoutlab', root / 'src/eeglayoutlab',
                    ignore=shutil.ignore_patterns('__pycache__'))
    env, _ = _kept_env(tmp_path)
    assert _item(env, str(root))['status'] == 'ready'
    _item(env, str(root))
    started.clear()
    interface = root / 'src/eeglayoutlab/plugins/__init__.py'
    interface.write_text(interface.read_text(encoding='utf-8') + '\n# changed\n', encoding='utf-8')
    _item(env, str(root))
    assert ('load', 'kept-metric') in started
    started.clear()
    checker = tmp_path / 'options.py'
    shutil.copy(options.__file__, checker)
    monkeypatch.setattr(options, '__file__', str(checker))
    _item(env, str(root))
    started.clear()
    checker.write_text(checker.read_text(encoding='utf-8') + '\n# changed\n', encoding='utf-8')
    _item(env, str(root))
    assert ('load', 'kept-metric') in started


def test_a_metadata_directory_moved_behind_a_link_is_read_again(tmp_path):
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    site = scratch.site(env)
    (site / 'kept_metric.py').write_text(plugin('scratch.kept', 'metrics'), encoding='utf-8')
    for place in ('a', 'b'):
        info = tmp_path / place / 'kept_metric-1.0.dist-info'
        info.mkdir(parents=True)
        (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: kept-metric\nVersion: 1.0\n', encoding='utf-8')
        (info / 'entry_points.txt').write_text('[eeglayoutlab.metrics]\nscratch.kept = kept_metric:Plugin\n',
                                               encoding='utf-8')
        (info / 'RECORD').write_text('kept_metric.py,,\n', encoding='utf-8')  # relative to the directory of the link
    (site / 'kept_metric-1.0.dist-info').symlink_to(tmp_path / 'a/kept_metric-1.0.dist-info')
    enable_directly(python(env), ['kept-metric'])
    first = _item(env)
    assert first['status'] == 'ready', first
    (site / 'kept_metric-1.0.dist-info').unlink()
    (site / 'kept_metric-1.0.dist-info').symlink_to(tmp_path / 'b/kept_metric-1.0.dist-info')
    item = _item(env)
    assert (item['status'], item.get('reason')) == ('disabled', 'changed')
    assert item['location'] == os.path.realpath(tmp_path / 'b/kept_metric-1.0.dist-info')


def test_a_special_file_in_a_directory_of_the_path_does_not_block_a_reading(tmp_path, monkeypatch):
    env, site = _kept_env(tmp_path)
    fifo = site / '__editable__junk'
    os.mkfifo(fifo)
    monkeypatch.setattr(extensions, 'READ_SECONDS', 10.0)
    try:
        finished, result, elapsed = within(30, extensions.environment_catalog, str(ROOT), python(env))
        assert finished, f'the reading waited on a FIFO for {elapsed:.0f} s'
        assert [item['status'] for item in result['entries']] == ['ready']
        assert stamps.site([str(site)]) == stamps.site([str(site)])
    finally:
        try:  # a reader blocked in open() returns once a writer has come and gone
            os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
        except OSError:
            pass


@pytest.mark.parametrize('damage', ['result', 'fields', 'probes', 'listing', 'environment', 'types'])
def test_a_catalog_that_does_not_hold_what_it_should_is_read_again(tmp_path, damage):
    env, _ = _kept_env(tmp_path)
    first = _item(env)
    path = Path(extensions.catalog_path())
    kept = jsjson.parse(path.read_text(encoding='utf-8'))
    environment = kept['environments'][0]
    if damage == 'result':
        environment['probes'][0]['result'] = {'status': 'ready'}
    elif damage == 'fields':
        environment['probes'][0]['result']['declaration'] = 'not a declaration'
        environment['probes'][0]['result']['status'] = 'sideways'
    elif damage == 'probes':
        environment['probes'] = {'not': 'a list'}
    elif damage == 'listing':
        environment['listing'] = {'entries': 'oops', 'installed': 3, 'unreadable': [1]}
    elif damage == 'environment':
        kept['environments'] = [{'prefix': environment['prefix'], 'executable': environment['executable']}]
    else:
        environment['probes'][0]['key'] = 7
        environment['probes'][0]['result'] = ['ready']
    path.write_text(jsjson.stringify(kept), encoding='utf-8')
    item = _item(env)
    assert {key: item[key] for key in ('status', 'identity_sha256', 'declaration')} == {
        key: first[key] for key in ('status', 'identity_sha256', 'declaration')}
    extensions.public([{**extensions.environment_catalog(str(ROOT), python(env)), 'roles': ['evaluation']}])


# --- Second review of slice 5 -----------------------------------------------------------------------------------------

UNEQUAL = ['0' * 64, '1' * 64]  # two stamps of one probe that disagree, as when its files changed while it ran


def _loads(markers: Path) -> int:
    return len(imports(markers, 'scratch.kept'))


def test_a_load_tried_again_reads_the_enablement_again(tmp_path, monkeypatch):
    monkeypatch.setenv(MARKERS, str(tmp_path))
    env, _ = _kept_env(tmp_path)
    run, loads = extensions._run, []

    def disable_after_the_first(root, executable, arguments, seconds):
        answer = run(root, executable, arguments, seconds)
        if arguments[0] == 'load':
            loads.append(arguments[1])
            if len(loads) == 1:  # disabled, and the answer must be read again
                found = extensions.read_enabled()
                for held in found.values():
                    held.pop('kept-metric', None)
                extensions._write_enabled(found)
                answer = {**answer, 'stamps': UNEQUAL}
        return answer

    monkeypatch.setattr(extensions, '_run', disable_after_the_first)
    item = _item(env)
    assert (item['status'], item.get('reason')) == ('disabled', 'not_enabled') and _loads(tmp_path) == 1


def test_a_listing_read_while_the_environment_changed_is_not_kept(tmp_path, monkeypatch):
    """A distribution is away only while the listing reads: what is kept and shown is the environment's."""
    env, site = _kept_env(tmp_path)
    simple(site, 'other-metric', 'metrics', 'scratch.other')
    run, listed = extensions._run, []

    def away_while_listing(root, executable, arguments, seconds):
        if arguments[0] == 'list' and not listed:
            listed.append(True)
            info, aside = site / 'other_metric-1.0.dist-info', tmp_path / 'aside'
            shutil.move(str(info), str(aside))
            try:
                return run(root, executable, arguments, seconds)
            finally:
                shutil.move(str(aside), str(info))
        return run(root, executable, arguments, seconds)

    monkeypatch.setattr(extensions, '_run', away_while_listing)
    distributions = {item['distribution'] for item in extensions.environment_catalog(str(ROOT), python(env))['entries']}
    assert listed and 'other-metric' in distributions
    monkeypatch.setattr(extensions, '_run', run)
    assert 'other-metric' in {item['distribution']
                              for item in extensions.environment_catalog(str(ROOT), python(env))['entries']}


def test_a_load_read_while_the_environment_changed_is_not_kept(tmp_path, monkeypatch):
    """``sitecustomize`` imports the plugin only while its load runs (edited in place and back: no name changes, and
    nothing the resolver's witness holds): the refusal of that environment is neither shown nor kept for this one."""
    env, site = _kept_env(tmp_path)
    startup = site / 'sitecustomize.py'
    startup.write_text('VALUE = 1\n', encoding='utf-8')
    run, loaded = extensions._run, []

    def preloaded_while_loading(root, executable, arguments, seconds):
        if arguments[0] == 'load' and not loaded:
            loaded.append(True)
            startup.write_text('import kept_metric\n', encoding='utf-8')
            try:
                return run(root, executable, arguments, seconds)
            finally:
                startup.write_text('VALUE = 1\n', encoding='utf-8')
        return run(root, executable, arguments, seconds)

    monkeypatch.setattr(extensions, '_run', preloaded_while_loading)
    item = _item(env)
    assert loaded and item['status'] == 'ready', item
    monkeypatch.setattr(extensions, '_run', run)
    assert _item(env)['status'] == 'ready'


@pytest.mark.parametrize('startup', ['sitecustomize', 'path_file_module'])
def test_a_startup_module_edited_in_place_to_import_the_plugin_is_read_again(tmp_path, startup):
    """``sitecustomize``, or a module a path file's ``import`` line imports, edited in place: no name and no path
    file changes, and a fresh load refuses the plugin (``origin``), as the reading must."""
    env, site = _kept_env(tmp_path)
    module = site / ('sitecustomize.py' if startup == 'sitecustomize' else 'hook_module.py')
    module.write_text('VALUE = 1\n', encoding='utf-8')
    if startup == 'path_file_module':
        (site / 'zz_hook.pth').write_text('import hook_module\n', encoding='utf-8')
    assert _item(env)['status'] == 'ready'
    module.write_text('import kept_metric\n', encoding='utf-8')
    item = _item(env)
    assert (item['status'], item.get('reason')) == ('refused', 'origin'), item


@pytest.mark.parametrize('name', ['sitecustomize.py', 'usercustomize.py', 'sitecustomize/__init__.py',
                                  '__pycache__/usercustomize.cpython-311.pyc'])
def test_the_site_stamp_holds_the_startup_modules_of_the_path(tmp_path, name):
    """``site`` imports ``sitecustomize`` and (where the user's site is on) ``usercustomize`` from the import path at
    every start: their bytes are in the stamp of the path."""
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'VALUE = 1\n')
    stamp = stamps.site([str(tmp_path)])
    path.write_bytes(b'VALUE = 2\n')
    assert stamps.site([str(tmp_path)]) != stamp


HANGING = {'before': 'import time', 'after': 'time.sleep(600)'}


def _loads_of(started: list) -> int:
    return started.count(('load', 'kept-metric'))


def test_a_hanging_plugin_is_loaded_once_across_readings_and_again_once_its_source_is_fixed(tmp_path, monkeypatch,
                                                                                            started):
    """The timeout is kept under the probe's preliminary line (what it resolved, stamped before the import), with the
    freshness of an answer: read again, it is not loaded; its source fixed, the next reading loads it, ready."""
    env, site = _kept_env(tmp_path, **HANGING)
    monkeypatch.setattr(extensions, 'LOAD_SECONDS', 2.0)
    for _reading in range(2):
        item = _item(env)
        assert (item['status'], item['reason']) == ('refused', 'timeout'), item
    assert _loads_of(started) == 1
    [environment] = jsjson.parse(Path(extensions.catalog_path()).read_text(encoding='utf-8'))['environments']
    [kept] = environment['probes']
    assert kept['result']['reason'] == 'timeout' and kept['witness']['files'] and len(kept['stamp']) == 64
    (site / 'kept_metric.py').write_text(plugin('scratch.kept', 'metrics'), encoding='utf-8')
    item = _item(env)
    _agrees_with_a_fresh_reading(item, env)
    assert item['status'] == 'ready' and _loads_of(started) == 2


def test_a_failure_whose_source_changed_while_it_ran_is_loaded_again(tmp_path, monkeypatch):
    """The source is fixed while the load hangs: the stamp of its preliminary line is not the files' when the
    timeout would be kept, so the entry is loaded once more in the same reading, never kept against the fixed
    source."""
    env, site = _kept_env(tmp_path, **HANGING)
    monkeypatch.setattr(extensions, 'LOAD_SECONDS', 2.0)
    run, fixed = extensions._run, []

    def fixed_while_it_hangs(root, executable, arguments, seconds):
        try:
            return run(root, executable, arguments, seconds)
        except extensions.ProbeError:
            if arguments[0] == 'load' and not fixed:
                fixed.append(True)
                (site / 'kept_metric.py').write_text(plugin('scratch.kept', 'metrics'), encoding='utf-8')
            raise

    monkeypatch.setattr(extensions, '_run', fixed_while_it_hangs)
    item = _item(env)
    assert fixed
    _agrees_with_a_fresh_reading(item, env)
    assert item['status'] == 'ready'


def test_a_probe_that_ends_before_it_said_what_it_resolved_is_not_kept(tmp_path, started):
    """A startup file ends every load at the interpreter's start, before the probe resolves anything: the failure
    has no preliminary line, so nothing certifies it, and each reading loads the entry again."""
    env, site = _kept_env(tmp_path)
    (site / 'zz_end_loads.pth').write_text("import os, sys; 'load' in sys.argv and os._exit(7)\n", encoding='utf-8')
    for _reading in range(2):
        item = _item(env)
        assert (item['status'], item['reason']) == ('refused', 'probe_failed') and 'status 7' in item['message']
    assert _loads_of(started) == 2
    [environment] = jsjson.parse(Path(extensions.catalog_path()).read_text(encoding='utf-8'))['environments']
    assert environment['probes'] == []


@pytest.mark.parametrize('damage', ['probes_number', 'no_witness', 'null_witness'])
def test_a_kept_answer_that_is_not_whole_is_read_again(tmp_path, damage):
    env, site = _kept_env(tmp_path)
    assert _item(env)['status'] == 'ready'
    path = Path(extensions.catalog_path())
    kept = jsjson.parse(path.read_text(encoding='utf-8'))
    environment = kept['environments'][0]
    if damage == 'probes_number':
        environment['probes'] = 1
    elif damage == 'no_witness':
        for probe in environment['probes']:
            del probe['witness'], probe['stamp']
    else:
        for probe in environment['probes']:
            probe['witness'] = probe['stamp'] = None
    path.write_text(jsjson.stringify(kept), encoding='utf-8')
    (site / 'kept_metric.py').write_text(plugin('scratch.kept', 'metrics', after='CHANGED = 2'), encoding='utf-8')
    _agrees_with_a_fresh_reading(_item(env), env)


def test_an_entry_is_loaded_at_most_twice_in_a_reading(tmp_path, monkeypatch):
    """Answers that disagree within the probe and answers whose files change after it: two loads, then
    ``changed_during_probe``."""
    env, site = _kept_env(tmp_path)
    run, loads = extensions._run, []

    def unsettled(root, executable, arguments, seconds):
        answer = run(root, executable, arguments, seconds)
        if arguments[0] == 'load':
            loads.append(True)
            if len(loads) % 2:
                answer = {**answer, 'stamps': UNEQUAL}
            else:
                (site / 'kept_metric.py').write_text(plugin('scratch.kept', 'metrics', after=f'N = {len(loads)}'),
                                                     encoding='utf-8')
        return answer

    monkeypatch.setattr(extensions, '_run', unsettled)
    item = _item(env)
    assert len(loads) <= 2 and (item['status'], item['reason']) == ('refused', 'changed_during_probe'), len(loads)


def test_the_stamp_of_conda_meta_follows_where_it_really_is(tmp_path):
    for place in ('a', 'b'):
        (tmp_path / place / 'conda-meta').mkdir(parents=True)
        (tmp_path / place / 'conda-meta' / 'history').write_text('same\n', encoding='utf-8')
    link = tmp_path / 'env' / 'conda-meta'
    link.parent.mkdir()
    link.symlink_to(tmp_path / 'a' / 'conda-meta')
    witness = {'files': [], 'directories': [], 'metadata': [str(link)], 'missing': []}
    stamp = stamps.witness(witness)
    link.unlink()
    link.symlink_to(tmp_path / 'b' / 'conda-meta')
    assert stamps.witness(witness) != stamp


def test_concurrent_cold_catalog_readings_coalesce_list_and_load_probes(tmp_path, monkeypatch):
    import concurrent.futures
    import threading
    import time

    env, _ = _kept_env(tmp_path)
    assert not Path(extensions.catalog_path()).exists()
    real_run = extensions._run
    guard = threading.Lock()
    calls: list[str] = []

    def tracked_run(root, executable, arguments, seconds):
        with guard:
            calls.append(arguments[0])
        if arguments[0] == 'list':
            time.sleep(0.05)
        return real_run(root, executable, arguments, seconds)

    monkeypatch.setattr(extensions, '_run', tracked_run)
    barrier = threading.Barrier(4)
    role_sets = [('search',), ('evaluation',), ('search', 'evaluation'), ('format',)]

    def worker(roles):
        barrier.wait(timeout=5.0)
        return extensions.environment_catalog(str(ROOT), python(env), roles)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = [future.result() for future in [pool.submit(worker, r) for r in role_sets]]

    for roles, doc in zip(role_sets, results):
        assert doc['roles'] == list(roles)
        [entry] = [item for item in doc['entries'] if (item['group'], item['name'], item['distribution']) == KEY]
        assert entry['status'] == 'ready'
    assert calls.count('list') == 1, calls
    assert calls.count('load') == 1, calls
