"""What the resolver makes of a change of what is installed, and of code it refuses, each read by a fresh interpreter
(plan 0006, slice 3, the second review of its fixes): a change of anything a plugin runs gives another entry or a
refusal that names it, never the same entry.

Each test writes a directory of distributions here, and ``_fresh`` runs ``python -I -B`` with it added as a site
directory (``site.addsitedir``, so its path files are read), on the import path of the interpreter that runs the tests
(the host and the runtime installed there). Nothing is imported from what the test wrote but by the resolver's
reading, which imports nothing of it.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

from eeglayoutlab.adapters import import_reading

from .test_resolver import _distribution, _editable, _finder

PLUGIN = 'class P:\n    api = ">=0.1.0,<0.2.0"\n'
FRESH = '''
import json, site, sys
for directory in json.loads(sys.argv[1]):
    site.addsitedir(directory)
from eeglayoutlab.adapters.extensions import installed, resolver
payload = json.loads(sys.argv[2])
'''
RESOLVE = '''
environment = resolver.Environment()
print(resolver._json({' '.join(query): resolver.resolve(*query, environment=environment).document()
                      for query in payload}))
'''
VALUES = '''
environment = installed.Environment()
found = {}
for name in payload:
    try:
        found[name] = environment.value(environment.first[name])[0]
    except installed.Unreadable as error:
        found[name] = f'{type(error).__name__}: {error}'
print(resolver._json(found))
'''


def _fresh(code: str, directories: list[Path], payload: object = None) -> object:
    done = subprocess.run([sys.executable, '-I', '-B', '-c', FRESH + textwrap.dedent(code),
                           json.dumps([str(directory) for directory in directories]), json.dumps(payload)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def _resolve(directories: list[Path], name: str) -> dict:
    """The document of the plugin ``name`` (its entry point ``scratch.x`` of ``metrics``), read afresh."""
    return _fresh(RESOLVE, directories, [[name, 'metrics', 'scratch.x']])[f'{name} metrics scratch.x']


def _values(directories: list[Path], *names: str) -> dict:
    return _fresh(VALUES, directories, list(names))


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text, encoding='utf-8')


def _plugin(site: Path, name: str, files: dict[str, str], **options) -> None:
    """The plugin ``name``, whose file list holds ``files`` and whose entry point is ``<package>:P``."""
    _write(site, files)
    _distribution(site, name, files=tuple(files),
                  points=f'[eeglayoutlab.metrics]\nscratch.x = {name.replace("-", "_")}:P\n', **options)


def _codes(document: dict) -> list[tuple]:
    return sorted((found['code'], found['line']) for found in document['refusals'])


def _append(path: Path, text: str = '# changed\n') -> None:
    with open(path, 'a', encoding='utf-8') as stream:
        stream.write(text)


def test_files_are_hashed_through_links_inside_the_roots_by_no_path_of_the_machine(tmp_path):
    """1. An editable dependency is its files, read through a link that stays inside its roots (an absolute link
    included): two copies of one tree are one value; a link out of the roots, one that leads nowhere and a directory
    that cannot be read are refused by name."""
    def project(root: Path) -> Path:
        _write(root, {'src/dep_link/__init__.py': 'X = 1\n', 'src/dep_link/data/table.txt': 'one\n'})
        os.symlink(str((root / 'src/dep_link/data').resolve()), root / 'src/dep_link/alias')
        return root
    first, second = project(tmp_path / 'first'), project(tmp_path / 'elsewhere/second')
    sites = []
    for name, root in (('site', first), ('site-two', second)):
        site = tmp_path / name
        _editable(site, 'dep-link', root / 'src', ('dep_link',))
        _plugin(site, 'p-link', {'p_link/__init__.py': 'import dep_link\n' + PLUGIN})
        sites.append(site)
    before = _resolve([sites[0]], 'p-link')
    assert before['refusals'] == [] and before['distributions']['dep-link'].startswith('1.0 files:')
    assert _resolve([sites[1]], 'p-link')['identity_sha256'] == before['identity_sha256']
    assert str((first / 'src/dep_link/data/table.txt').resolve()) in before['files']
    # A link to another file inside the roots: another value.
    os.remove(first / 'src/dep_link/alias')
    os.symlink('__init__.py', first / 'src/dep_link/alias')
    after = _resolve([sites[0]], 'p-link')
    assert after['refusals'] == [] and after['identity_sha256'] != before['identity_sha256']
    # Out of the roots, nowhere, unreadable: refused.
    (tmp_path / 'outside.txt').write_text('outside\n', encoding='utf-8')
    for target, code in ((str(tmp_path / 'outside.txt'), 'metadata'), ('missing.txt', 'vanished')):
        os.remove(first / 'src/dep_link/alias')
        os.symlink(target, first / 'src/dep_link/alias')
        refused = _resolve([sites[0]], 'p-link')
        assert [found['code'] for found in refused['refusals']] == [code], target
        assert 'dep_link/alias' in refused['refusals'][0]['message'] and refused['entry'] is None
    os.remove(first / 'src/dep_link/alias')
    os.chmod(first / 'src/dep_link/data', 0)
    try:
        if os.access(first / 'src/dep_link/data', os.R_OK):
            pytest.skip('this user reads a directory without the permission (root)')
        refused = _resolve([sites[0]], 'p-link')
    finally:
        os.chmod(first / 'src/dep_link/data', 0o755)
    assert [found['code'] for found in refused['refusals']] == ['vanished']
    assert 'cannot be listed' in refused['refusals'][0]['message']


def test_a_finders_mapping_is_in_the_value(tmp_path):
    """2. Two modules a finder maps to each other's directories: the same files, another value."""
    site = tmp_path / 'site'
    _write(tmp_path / 'project', {'x/__init__.py': 'A = 1\n', 'y/__init__.py': 'B = 2\n'})
    _finder(site, 'dep-map', {'dep_map_one': str(tmp_path / 'project/x'), 'dep_map_two': str(tmp_path / 'project/y')})
    before = _values([site], 'dep-map')['dep-map']
    assert before.startswith('1.0 files:')
    swapped = {'dep_map_one': str(tmp_path / 'project/y'), 'dep_map_two': str(tmp_path / 'project/x')}
    (site / '__editable___dep_map_1_0_finder.py').write_text(f'MAPPING: dict[str, str] = {swapped!r}\n'
                                                             'NAMESPACES: dict = {}\n', encoding='utf-8')
    after = _values([site], 'dep-map')['dep-map']
    assert after.startswith('1.0 files:') and after != before


def test_a_header_is_read_without_case_and_an_eggs_requirements_from_its_header(tmp_path):
    """3. ``name``, ``version`` and ``requires-dist`` in lower case are the fields; an egg's ``Requires-Dist`` in its
    ``PKG-INFO`` is its requirements; a requirement in effect that is not installed is refused, and installing it
    forms the entry."""
    site, eggs = tmp_path / 'site', tmp_path / 'eggs'
    _plugin(site, 'p-case', {'p_case/__init__.py': 'import dep_case\nimport dep_egg_case\n' + PLUGIN})
    _write(site, {'dep_case.py': ''})
    info = _distribution(site, 'dep-case', files=('dep_case.py',))
    (info / 'METADATA').write_text('metadata-version: 2.1\nname: dep-case\nversion: 1.0\nrequires-dist: dep-absent-x\n',
                                   encoding='utf-8')
    _write(eggs, {'dep_egg_case.py': '', 'dep_egg_case.egg-info/top_level.txt': 'dep_egg_case\n',
                  'dep_egg_case.egg-info/PKG-INFO': 'Metadata-Version: 1.2\nName: dep-egg-case\nVersion: 1.0\n'
                                                    'Requires-Dist: dep-absent-y\n'})
    refused = _resolve([site, eggs], 'p-case')
    assert sorted(found['message'].split(',')[0] for found in refused['refusals']) == [
        'dep-case requires dep-absent-x', 'dep-egg-case requires dep-absent-y']
    assert {found['code'] for found in refused['refusals']} == {'requirement'}
    for name in ('dep-absent-x', 'dep-absent-y'):
        _distribution(site, name)
    formed = _resolve([site, eggs], 'p-case')
    assert formed['refusals'] == [] and {'dep-case', 'dep-egg-case', 'dep-absent-x', 'dep-absent-y'} <= set(
        formed['distributions'])


def test_the_packages_above_a_name_a_fromlist_takes_run(tmp_path):
    """4. ``__import__('p', fromlist=['sub.missing'])`` runs ``p/sub/__init__.py``: it is the plugin's code."""
    site = tmp_path / 'site'
    _plugin(site, 'p-from', {'p_from/__init__.py': "m = __import__('p_from', fromlist=['sub.missing'])\n" + PLUGIN,
                             'p_from/sub/__init__.py': 'S = 1\n'})
    before = _resolve([site], 'p-from')
    assert before['refusals'] == [] and sorted(before['entry']['code']) == ['p_from', 'p_from.sub']
    _append(site / 'p_from/sub/__init__.py')
    after = _resolve([site], 'p-from')
    assert after['entry']['code']['p_from.sub'] != before['entry']['code']['p_from.sub']


ALIASES = '''\
import importlib
import importlib.resources
import sys
from sys import modules
search = sys.path
get = importlib.resources.files
load = getattr(importlib, 'import_module')
same = sys
modules['p_alias_fake'] = None
importlib.resources.files(sys.argv[0])
spec = importlib.util.find_spec
'''
READS = '''\
import sys
import importlib
from importlib import import_module as load
if 'json' in sys.modules and sys.modules.get('json') is sys.modules['json']:
    PATHS = list(sys.path) + [entry for entry in sys.meta_path]
FROZEN = getattr(sys, 'frozen', False) and hasattr(importlib, 'metadata')
for entry in sys.path_hooks:
    pass
JSON = load('json')
'''


def test_a_use_of_an_import_function_or_of_the_import_path_other_than_a_call_or_a_read_is_refused(tmp_path):
    """5. Each line of ``ALIASES`` is refused at its line; what ``READS`` does is read and call."""
    site = tmp_path / 'site'
    _plugin(site, 'p-alias', {'p_alias/__init__.py': ALIASES + PLUGIN})
    _plugin(site, 'p-reads', {'p_reads/__init__.py': READS + PLUGIN})
    refused = _resolve([site], 'p-alias')
    assert _codes(refused) == [('aliased_import', 6), ('aliased_import', 7), ('aliased_import', 11),
                               ('path_change', 5), ('path_change', 8), ('path_change', 9)]
    messages = {found['line']: found['message'] for found in refused['refusals']}
    assert messages[5].startswith('sys.path is used other than by a read')
    assert messages[9].startswith('sys.modules is changed')
    # The anchor computed at run time is a finding (the plugin declares no resources).
    assert [(found['code'], found['line']) for found in refused['findings']] == [('resource_anchor', 10)]
    reads = _resolve([site], 'p-reads')
    assert reads['refusals'] == [] and reads['findings'] == [] and reads['entry'] is not None


def test_a_plugin_declares_its_resources_as_string_literals(tmp_path):
    """6. A plugin's ``RESOURCES`` is a tuple of string literals or one string literal (the resolver reads it
    strictly); the closures of the workers are read as before (``workers.closure``, names and lists)."""
    text = "NAME = 'data/a.txt'\nRESOURCES = (NAME, 'data/b.txt')\n"
    assert import_reading.declarations(ast.parse(text), 'm.py') == ['data/a.txt', 'data/b.txt']
    assert import_reading.declarations(ast.parse("RESOURCES = ['data/a.txt']\n"), 'm.py') == ['data/a.txt']
    for refused_text in (text, "RESOURCES = ['data/a.txt']\nRESOURCES[0] = 'data/b.txt'\n",
                         "RESOURCES = ('data/a.txt', 1)\n"):
        with pytest.raises(ValueError, match='string literals'):
            import_reading.declarations(ast.parse(refused_text), 'm.py', strict=True)
    site = tmp_path / 'site'
    data = {'p_res/data/a.txt': 'a\n', 'p_res/data/b.txt': 'b\n'}
    _plugin(site, 'p-res', {'p_res/__init__.py': "RESOURCES = ['data/a.txt']\nRESOURCES[0] = 'data/b.txt'\n" + PLUGIN,
                            **data})
    refused = _resolve([site], 'p-res')
    assert [found['code'] for found in refused['refusals']] == ['resources']
    assert 'string literals' in refused['refusals'][0]['message']
    _write(site, {'p_res/__init__.py': "RESOURCES = 'data/a.txt'\n" + PLUGIN})
    formed = _resolve([site], 'p-res')
    assert formed['refusals'] == [] and list(formed['resources']) == ['p-res/p_res/data/a.txt']
    _append(site / 'p_res/data/a.txt')
    assert _resolve([site], 'p-res')['identity_sha256'] != formed['identity_sha256']


def test_the_witnesses_name_every_distribution_reached_and_the_links_on_the_way(tmp_path):
    """7. ``metadata`` names the runtime's distributions the plugin reaches too; a resource reached through a link
    lists the link and the directory that holds it, and a change of the link's target is another entry."""
    site = tmp_path / 'site'
    _plugin(site, 'p-wit', {'p_wit/__init__.py': "import numpy\nRESOURCES = ('data/r.txt',)\n" + PLUGIN,
                            'p_wit/real.txt': 'one\n', 'p_wit/other.txt': 'two\n'})
    (site / 'p_wit/data').mkdir()
    os.symlink('../real.txt', site / 'p_wit/data/r.txt')
    info = site / 'p_wit-1.0.dist-info'
    with open(info / 'RECORD', 'a', encoding='utf-8') as stream:
        stream.write('p_wit/data/r.txt,,\n')
    before = _resolve([site], 'p-wit')
    assert before['refusals'] == [], before['refusals']
    assert 'numpy' in before['allowed'] and 'numpy' not in before['distributions']
    assert any(os.path.basename(path).startswith('numpy-') for path in before['metadata'])
    assert str(site / 'p_wit/data/r.txt') in before['files'] and str(site / 'p_wit/data') in before['directories']
    os.remove(site / 'p_wit/data/r.txt')
    os.symlink('../other.txt', site / 'p_wit/data/r.txt')
    assert _resolve([site], 'p-wit')['identity_sha256'] != before['identity_sha256']


def test_a_namespace_directory_inside_a_regular_package_is_read(tmp_path):
    """8. ``p/inner/`` without ``__init__.py`` inside the package ``p``: its module is the plugin's code."""
    site = tmp_path / 'site'
    _plugin(site, 'p-nsd', {'p_nsd/__init__.py': 'from p_nsd.inner import model\n' + PLUGIN,
                            'p_nsd/inner/model.py': 'M = 1\n'})
    before = _resolve([site], 'p-nsd')
    assert before['refusals'] == [] and sorted(before['entry']['code']) == ['p_nsd', 'p_nsd.inner.model']
    assert {found['module']: found['kind'] for found in before['imports']}['p_nsd.inner'] == 'namespace'
    _append(site / 'p_nsd/inner/model.py')
    assert _resolve([site], 'p-nsd')['identity_sha256'] != before['identity_sha256']


def test_an_optional_relative_from_import_not_found_is_missing(tmp_path):
    """9. ``try: from . import _fast`` with ``except ImportError``: ``_fast`` is missing; a module that appears there
    is read (here no distribution's, so refused)."""
    site = tmp_path / 'site'
    _plugin(site, 'p-opt', {'p_opt/__init__.py': 'try:\n    from . import _fast\nexcept ImportError:\n'
                                                 '    _fast = None\n' + PLUGIN})
    before = _resolve([site], 'p-opt')
    assert before['refusals'] == [] and before['missing'] == ['p_opt._fast']
    (site / 'p_opt/_fast.py').write_text('FAST = 1\n', encoding='utf-8')
    after = _resolve([site], 'p-opt')
    assert [(found['code'], found['line']) for found in after['refusals']] == [('unowned', 2)]


def test_a_path_file_with_a_nul_byte_is_unreadable_and_refused_only_where_needed(tmp_path):
    """10. A line of an editable install's path file with a NUL byte: that distribution is unreadable, a plugin
    that requires it is refused by its name, and one that does not is read."""
    site = tmp_path / 'site'
    _distribution(site, 'dep-nul', files=('__editable__.dep_nul-1.0.pth',),
                  direct={'url': (tmp_path / 'x').as_uri(), 'dir_info': {'editable': True}})
    (site / '__editable__.dep_nul-1.0.pth').write_text('/tmp/a\x00b\n', encoding='utf-8')
    _plugin(site, 'p-nul', {'p_nul/__init__.py': PLUGIN}, requires=('dep-nul',))
    _plugin(site, 'p-fine', {'p_fine/__init__.py': PLUGIN})
    refused = _resolve([site], 'p-nul')
    assert [found['code'] for found in refused['refusals']] == ['metadata']
    assert refused['refusals'][0]['message'].startswith('dep-nul cannot be read') and 'NUL' in \
        refused['refusals'][0]['message']
    assert _resolve([site], 'p-fine')['refusals'] == []


def test_a_file_is_owned_by_every_list_that_names_it_by_any_path(tmp_path):
    """11. A file one distribution lists through a link and another directly, and a third by a hard link: three
    owners."""
    site = tmp_path / 'site'
    _plugin(site, 'p-own', {'p_own/__init__.py': 'import shared_mod\n' + PLUGIN})
    _write(site, {'shared_mod.py': 'X = 1\n'})
    os.symlink('shared_mod.py', site / 'alias_mod.py')
    _distribution(site, 'dep-direct', files=('shared_mod.py',))
    _distribution(site, 'dep-linked', files=('alias_mod.py',))
    refused = _resolve([site], 'p-own')
    assert _codes(refused) == [('two_owners', 1)]
    assert 'dep-direct and dep-linked' in refused['refusals'][0]['message']
    os.link(site / 'shared_mod.py', site / 'hard_mod.py')
    _distribution(site, 'dep-hard', files=('hard_mod.py',))
    message = _resolve([site], 'p-own')['refusals'][0]['message']
    assert all(name in message for name in ('dep-direct', 'dep-linked', 'dep-hard'))


def test_a_name_of_thirty_components_is_read_at_once(tmp_path):
    """12. The packages above a module are classified once each: a name of thirty components reads in moments."""
    site = tmp_path / 'site'
    parts = [f'q{index}' for index in range(30)]
    files = {f'p_deep/{"/".join(parts[:count])}/__init__.py': '' for count in range(1, 31)}
    _plugin(site, 'p-deep', {'p_deep/__init__.py': f'import p_deep.{".".join(parts)}\n' + PLUGIN, **files})
    timed = _fresh('''
        import time
        started = time.monotonic()
        resolution = resolver.resolve('p-deep', 'metrics', 'scratch.x')
        print(resolver._json({'seconds': str(time.monotonic() - started), 'code': len(resolution.code),
                              'refusals': [str(found) for found in resolution.refusals]}))
        ''', [site])
    assert timed['refusals'] == [] and timed['code'] == 31
    assert float(timed['seconds']) < 5
