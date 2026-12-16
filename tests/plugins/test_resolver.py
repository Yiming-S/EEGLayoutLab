"""The resolver of a plugin's code and dependencies (plan 0006, slice 3; design 0006, section 5).

The plugins are real installs in scratch environments (``install_support``): wheels by ``pip install --no-index
--no-deps``, editable installs by ``pip install -e --no-build-isolation`` (a static ``.pth`` and a finder), and the
layouts pip cannot make written beside them. The resolver runs in each environment's own interpreter, as it runs in
the one that computes; ``test_the_entry_follows_every_change_of_what_the_plugin_runs`` changes what one environment
installed, a fresh process for each change. The rules it reads with are held here too, in this process, on
directories the tests write.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

from eeglayoutlab.adapters import runtime_identity
from eeglayoutlab.adapters.extensions import installed, options, resolver
from eeglayoutlab.schemas import jsjson

from .install_support import ALPHA, BETA, PROJECTS, _site_packages


def _kinds(document: dict) -> dict[str, tuple]:
    return {found['module']: (found['kind'], found['distribution'], found['line']) for found in document['imports']}


def _refusals(document: dict) -> list[tuple]:
    return [(found['code'], Path(found['file']).name if found['file'] else None, found['line'])
            for found in document['refusals']]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_groups_and_the_runtime_are_the_hosts():
    assert resolver.GROUPS == options.GROUPS
    assert resolver.RUNTIME == {name.lower().replace('_', '-') for name in
                                (*runtime_identity.DISTRIBUTIONS, *runtime_identity.FEM_DISTRIBUTIONS)}
    assert {'numpy', 'scipy', 'matplotlib', 'threadpoolctl', 'simnibs', 'tbb'} <= resolver.RUNTIME
    assert set(resolver.FINDINGS).isdisjoint(resolver.REFUSALS) and len(set(resolver.REFUSALS)) == 23
    assert {'reserved_name', 'path_change', 'too_large', 'vanished', 'aliased_import'} <= set(resolver.REFUSALS)
    assert resolver.FINDINGS == ('dynamic_code', 'loader_call', 'resource_anchor')
    with pytest.raises(ValueError, match='group'):
        resolver.resolve('alpha-noise', 'noise_model', 'scratch.alpha')


def test_the_installs_are_the_kinds_they_stand_for(installs):
    """A static ``.pth`` (the src layout), a finder (the flat layout), both editable; wheels with file lists."""
    editable = _site_packages(installs.editable_env)
    static = (editable / '__editable__.alpha_noise-0.1.0.pth').read_text(encoding='utf-8').splitlines()
    assert [Path(line).resolve() for line in static] == [(installs.projects / 'alpha-noise/src').resolve()]
    finder = (editable / '__editable__.beta_metric-0.2.0.pth').read_text(encoding='utf-8')
    assert finder.startswith('import __editable___beta_metric_0_2_0_finder')
    for name in ('alpha_noise-0.1.0', 'beta_metric-0.2.0'):
        direct = json.loads((editable / f'{name}.dist-info/direct_url.json').read_text(encoding='utf-8'))
        assert direct['dir_info'] == {'editable': True}
    wheels = _site_packages(installs.wheels_env)
    for name in PROJECTS:
        assert len(list(wheels.glob(f'{name.replace("-", "_")}-*.dist-info/RECORD'))) == 1, name
    assert 'archive_info' in json.loads((wheels / 'alpha_noise-0.1.0.dist-info/direct_url.json').read_text(
        encoding='utf-8'))


def test_every_import_is_classified(resolved):
    alpha = resolved[ALPHA]
    assert alpha['refusals'] == [] and alpha['findings'] == []
    assert _kinds(alpha) == {
        # The entry point's module and the package above it, which the metadata names: no line.
        'alpha_noise': ('own', 'alpha-noise', None),
        'alpha_noise.model': ('own', 'alpha-noise', None),
        'alpha_noise.helpers': ('own', 'alpha-noise', 9),
        'json': ('stdlib', None, 1),
        'importlib': ('stdlib', None, 2),
        'importlib.resources': ('stdlib', None, 2),
        'numpy': ('runtime', 'numpy', 4),
        # ``from eeglayoutlab import plugins`` (line 5) and ``import eeglayoutlab.plugins``: the interface.
        'eeglayoutlab.plugins': ('host', None, 5),
        'dep_a': ('distribution', 'dep-a', 8),
        # An optional import of what is not installed: reported, and it runs nothing.
        'not_installed_anywhere': ('missing', None, 12),
    }
    assert alpha['missing'] == ['not_installed_anywhere']
    assert set(alpha['modules']) == {'alpha_noise', 'alpha_noise.model', 'alpha_noise.helpers'}
    assert list(alpha['resources']) == ['alpha-noise/alpha_noise/data/table.json']
    assert alpha['resolved']['entry_point'] == 'alpha_noise.model:Alpha'
    # The code: each module and the resource by the digest of its bytes, modules first.
    files = PROJECTS['alpha-noise']
    assert alpha['resolved']['code'] == {
        'alpha_noise': hashlib.sha256(files['src/alpha_noise/__init__.py'].encode()).hexdigest(),
        'alpha_noise.helpers': hashlib.sha256(files['src/alpha_noise/helpers.py'].encode()).hexdigest(),
        'alpha_noise.model': hashlib.sha256(files['src/alpha_noise/model.py'].encode()).hexdigest(),
        'alpha-noise/alpha_noise/data/table.json':
            hashlib.sha256(files['src/alpha_noise/data/table.json'].encode()).hexdigest()}
    # Its dependencies enter by a conda record and by their archives' digests: no file of theirs is hashed.
    assert alpha['files'] == sorted([*alpha['modules'].values(), *alpha['resources'].values()])
    site = os.path.realpath(alpha['modules']['alpha_noise']).rsplit(os.sep, 2)[0]
    assert site in alpha['directories'] and os.path.join(site, 'alpha_noise') in alpha['directories']
    assert list(alpha['resolved']) == ['distribution', 'version', 'entry_point', 'code', 'distributions']


def test_markers_true_and_false_and_extras_named_and_not(resolved, installs):
    """dep-a requires dep-b where ``python_version >= "3"`` (true here), dep-c where it is false, and dep-d with its
    extra ``fast``: alpha-noise names ``dep-a[fast]``, beta-metric and gamma-metric ``dep-a``. numpy, the runtime's,
    is left out wherever it is required."""
    archive = {name: f'1.0 sha256:{_sha256(installs.wheels[name])}' for name in ('dep-a', 'dep-c', 'dep-d')}
    assert resolved[ALPHA]['distributions'] == {'dep-a': archive['dep-a'], 'dep-b': '1.0 pyh_0',
                                                'dep-d': archive['dep-d']}
    for key in (BETA, 'gamma-metric metrics scratch.gamma'):
        assert resolved[key]['distributions'] == {'dep-a': archive['dep-a'], 'dep-b': '1.0 pyh_0'}, key
    # What the code imports enters whatever a marker says: dyn-plugin imports dep_c by name.
    assert resolved['dyn-plugin metrics scratch.dyn']['distributions'] == {'dep-b': '1.0 pyh_0',
                                                                           'dep-c': archive['dep-c']}
    # ``allowed``: what the code may run, the runtime's included.
    assert resolved[ALPHA]['allowed'] == ['alpha-noise', 'dep-a', 'dep-b', 'dep-d', 'numpy']
    assert resolved[BETA]['allowed'] == ['beta-metric', 'dep-a', 'dep-b', 'numpy']


def test_a_value_comes_from_a_conda_record_or_the_archive(resolved, installs):
    """dep-b was installed by conda (its INSTALLER), and the prefix has a record of it under conda's spelling,
    ``dep_b-1.0-pyh_0``; the others enter by the digest of the wheel they were installed from."""
    assert resolved[ALPHA]['distributions']['dep-b'] == '1.0 pyh_0'
    assert resolved[ALPHA]['distributions']['dep-a'] == f'1.0 sha256:{_sha256(installs.wheels["dep-a"])}'


def test_a_namespace_package_of_its_own_and_a_shared_one(resolved):
    gamma = resolved['gamma-metric metrics scratch.gamma']
    assert gamma['refusals'] == []
    assert _kinds(gamma)['gammans'] == ('namespace', 'gamma-metric', None)
    assert list(gamma['resolved']['code']) == ['gammans.metric']  # a namespace package has no file and no entry
    shared = resolved['ns-plugin metrics scratch.plug']
    assert [found['code'] for found in shared['refusals']] == ['shared_namespace']
    assert 'sharedns' in shared['refusals'][0]['message'] and 'ns-other' in shared['refusals'][0]['message']
    assert shared['resolved'] is None and shared['code_sha256'] is None


def test_two_owners_no_owner_and_an_egg_without_a_file_list(resolved):
    stray = resolved['stray-plugin metrics scratch.stray']
    assert _refusals(stray) == [('two_owners', 'stray_plugin.py', 1), ('unowned', 'stray_plugin.py', 2),
                                ('no_file_list', 'stray_plugin.py', 3)]
    messages = [found['message'] for found in stray['refusals']]
    assert 'twin-one and twin-two' in messages[0] and 'loose.py' in messages[1]
    assert messages[2].endswith('eggdep has none')
    # A plugin whose own .egg-info has no file list and no top_level.txt is refused by its name.
    legacy = resolved['legacy-plugin metrics scratch.legacy']
    assert [found['code'] for found in legacy['refusals']] == ['no_file_list']
    assert legacy['refusals'][0]['message'].startswith('legacy-plugin has no file list')
    assert legacy['refusals'][0]['file'].endswith('.egg-info')


def test_an_import_of_eeglayoutlab_other_than_the_interface_is_refused(resolved):
    host = resolved['host-plugin metrics scratch.host']
    assert _refusals(host) == [('host', 'host_plugin.py', 2), ('host', 'host_plugin.py', 3)]
    assert host['refusals'][0]['message'].startswith('eeglayoutlab.core is of eeglayoutlab, which a plugin imports')
    assert host['refusals'][1]['message'].startswith('eeglayoutlab.plugins.testing is of eeglayoutlab')
    assert _kinds(host)['eeglayoutlab.plugins'] == ('host', None, 1)


def test_exec_and_a_loader_are_reported_and_import_module_is_followed(resolved):
    dyn = resolved['dyn-plugin metrics scratch.dyn']
    assert dyn['refusals'] == [] and dyn['resolved'] is not None
    assert [(found['code'], found['line']) for found in dyn['findings']] == [('dynamic_code', 5), ('loader_call', 9)]
    # The literal names are followed, under the name an import gives the function and under its own.
    kinds = _kinds(dyn)
    assert kinds['dep_b'] == ('distribution', 'dep-b', 6) and kinds['json'] == ('stdlib', None, 7)
    assert kinds['dep_c'] == ('distribution', 'dep-c', 8)


def test_what_the_reading_cannot_follow_is_refused_with_its_line(resolved):
    computed = resolved['computed-plugin metrics scratch.computed']
    assert sorted(_refusals(computed), key=lambda found: found[2]) == [
        ('star_import', '__init__.py', 2), ('relative_import', '__init__.py', 3),
        ('computed_import', '__init__.py', 6)]


def test_an_unknown_distribution_or_entry_point_is_refused(resolved):
    assert [found['code'] for found in resolved['no-such-plugin metrics scratch.none']['refusals']] == [
        'not_installed']
    wrong = resolved['alpha-noise metrics scratch.alpha']  # alpha is a noise model
    assert [found['code'] for found in wrong['refusals']] == ['entry_point']
    assert wrong['version'] == '0.1.0' and wrong['resolved'] is None


def test_the_report_says_what_it_read(installs):
    output = installs.run(installs.wheels_env, '''
import sys
from eeglayoutlab.adapters.extensions import resolver
for distribution, group, name in (('alpha-noise', 'noise_models', 'scratch.alpha'), ('host-plugin', 'metrics',
                                                                                    'scratch.host')):
    print(resolver.main([distribution, group, name]))
    print('---')
print(resolver.main(['alpha-noise', 'noise_models', 'scratch.alpha', '--json']))
''')
    alpha, host, document = output.split('---\n')[:3]
    assert alpha.startswith('noise_models:scratch.alpha of alpha-noise 0.1.0: alpha_noise.model:Alpha')
    assert '  runtime      numpy [numpy]' in alpha and '  missing      not_installed_anywhere' in alpha
    assert 'optional imports not found: not_installed_anywhere' in alpha
    assert '  dep-b 1.0 pyh_0' in alpha and alpha.rstrip().endswith('resolved\n0')
    assert 'host_plugin.py:2: eeglayoutlab.core is of eeglayoutlab' in host
    assert host.rstrip().endswith('refused\n1')
    # The JSON document, written without Python's json: what json reads back.
    text, code = document.rstrip().rsplit('\n', 1)
    assert code == '0' and json.loads(text)['resolved']['distribution'] == 'alpha-noise'


def test_the_entry_follows_every_change_of_what_the_plugin_runs(installs, tmp_path):
    """Design 0006, section 5: a change of anything the plugin runs changes its entry, or the plugin is refused by a
    named reason; never the same entry. Each change below is read by a fresh process (``install_support``,
    ``Installs.mutable``)."""
    env, sources = installs.mutable(tmp_path)
    site = _site_packages(env)
    query = ('delta-noise', 'noise_models', 'scratch.delta')

    def document() -> dict:
        return installs.resolve(env, [query])[' '.join(query)]

    def append(path: Path, text: str = '# changed\n') -> None:
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write(text)

    def at(entry: dict, where: tuple) -> object:
        for key in where:
            entry = entry[key]
        return entry

    before = document()
    assert before['refusals'] == [] and before['findings'] == []
    entry = before['resolved']
    assert sorted(entry['code']) == ['delta-noise/delta_noise/data/values.json', 'delta_noise', 'delta_noise.helpers',
                                     'delta_noise.model', 'delta_noise.tables', 'deltaparent']
    values = entry['distributions']
    # tbb is the runtime's; dep-k, which it requires, enters; dep-h through dep-f[more], named late by dep-g.
    assert sorted(values) == ['dep-e', 'dep-f', 'dep-g', 'dep-h', 'dep-i', 'dep-j', 'dep-k']
    assert values['dep-e'].startswith('1.0 files:')  # editable, though conda's INSTALLER and a record name it
    assert values['dep-h'].startswith('1.0 files:') and values['dep-k'].startswith('1.0 files:')
    assert values['dep-i'] == '1.0 pyh_1'
    assert values['dep-f'] == f'1.0 sha256:{_sha256(installs.wheels["dep-f"])}'
    kinds = _kinds(before)
    assert kinds['tbb'] == ('runtime', 'tbb', 5) and kinds['deltaparent'] == ('own', 'delta-noise', 6)
    assert kinds['deltaparent.child'] == ('distribution', 'dep-j', 6)
    assert kinds['delta_noise.helpers'] == ('own', 'delta-noise', 8)
    assert kinds['delta_noise.tables'] == ('own', 'delta-noise', 9) and kinds['dep_i'] == ('distribution', 'dep-i', 10)
    assert before['missing'] == ['delta_fast']
    # The witnesses of freshness: the editable dependencies' files and directories, and the import path's.
    assert str((sources / 'dep-e/src/dep_e/data.bin').resolve()) in before['files']
    assert str((sources / 'dep-e/src/dep_e').resolve()) in before['directories']
    assert str(site.resolve()) in before['directories']
    info = site / 'delta_noise-0.4.0.dist-info'
    again = tmp_path / 'again'
    steps = [
        ('the plugin\'s module', lambda: append(site / 'delta_noise/model.py'), ('code', 'delta_noise.model')),
        ('its resource', lambda: append(site / 'delta_noise/data/values.json', ' '),
         ('code', 'delta-noise/delta_noise/data/values.json')),
        ('its entry point\'s target', lambda: (info / 'entry_points.txt').write_text(
            (info / 'entry_points.txt').read_text(encoding='utf-8').replace('model:Delta\n', 'model:DeltaTwo\n'),
            encoding='utf-8'), ('entry_point',)),
        ('an editable dependency\'s module', lambda: append(sources / 'dep-e/src/dep_e/__init__.py'),
         ('distributions', 'dep-e')),
        ('its data', lambda: append(sources / 'dep-e/src/dep_e/data.bin'), ('distributions', 'dep-e')),
        ('its compiled file', lambda: append(sources / 'dep-e/src/dep_e/_fast.abi3.so'), ('distributions', 'dep-e')),
        ('a wheel installed again at its version', lambda: installs.pip(
            env, 'install', '--no-index', '--no-deps', '--force-reinstall', str(installs.dep_f_again(again))),
         ('distributions', 'dep-f')),
        ('what a distribution of the runtime requires', lambda: append(sources / 'dep-k/dep_k/__init__.py'),
         ('distributions', 'dep-k')),
        ('what an extra named late requires', lambda: append(sources / 'dep-h/dep_h.py'), ('distributions', 'dep-h')),
        ('a package of the plugin above a module of another', lambda: append(site / 'deltaparent/__init__.py'),
         ('code', 'deltaparent')),
        ('a module reached by a fromlist', lambda: append(site / 'delta_noise/helpers.py'),
         ('code', 'delta_noise.helpers')),
        ('a resource anchor', lambda: append(site / 'delta_noise/tables/__init__.py'), ('code', 'delta_noise.tables')),
    ]
    for label, change, where in steps:
        change()
        after = document()
        assert after['refusals'] == [], label
        assert after['resolved'] != before['resolved'], label
        assert at(after['resolved'], where) != at(before['resolved'], where), label
        before = after
    assert before['resolved']['entry_point'] == 'delta_noise.model:DeltaTwo'
    # A module that appears on the path where an optional import looked: it is no distribution's, and refused.
    (site / 'delta_fast.py').write_text('FAST = 1\n', encoding='utf-8')
    after = document()
    assert _refusals(after) == [('unowned', 'model.py', 13)] and after['resolved'] is None


# --- The rules, on directories written here ---------------------------------------------------------------------------

def _distribution(site: Path, name: str, version: str = '1.0', *, requires: tuple = (), files: tuple = (),
                  extras: tuple = (), points: str = '', direct: object = None, installer: str = '',
                  top_level: tuple = ()) -> Path:
    info = site / f'{name.replace("-", "_")}-{version}.dist-info'
    info.mkdir(parents=True)
    metadata = ['Metadata-Version: 2.1', f'Name: {name}', f'Version: {version}',
                *(f'Provides-Extra: {extra}' for extra in extras), *(f'Requires-Dist: {item}' for item in requires)]
    (info / 'METADATA').write_text('\n'.join(metadata) + '\n', encoding='utf-8')
    (info / 'RECORD').write_text(''.join(f'{path},,\n' for path in (*files, f'{info.name}/METADATA',
                                                                     f'{info.name}/RECORD')), encoding='utf-8')
    if points:
        (info / 'entry_points.txt').write_text(points, encoding='utf-8')
    if direct is not None:
        (info / 'direct_url.json').write_text(direct if isinstance(direct, str) else json.dumps(direct),
                                              encoding='utf-8')
    if installer:
        (info / 'INSTALLER').write_text(installer + '\n', encoding='utf-8')
    if top_level:
        (info / 'top_level.txt').write_text(''.join(f'{item}\n' for item in top_level), encoding='utf-8')
    for path in files:
        if not (site / path).exists():
            (site / path).parent.mkdir(parents=True, exist_ok=True)
            (site / path).write_text('', encoding='utf-8')
    return info


def _editable(site: Path, name: str, directory: Path, top_level: tuple, version: str = '1.0', **options) -> Path:
    """An editable install by a static path file that adds ``directory`` to the import path."""
    pth = f'__editable__.{name.replace("-", "_")}-{version}.pth'
    (site / pth).parent.mkdir(parents=True, exist_ok=True)
    (site / pth).write_text(f'{directory}\n', encoding='utf-8')
    return _distribution(site, name, version, files=(pth,), top_level=top_level,
                         direct={'url': directory.as_uri(), 'dir_info': {'editable': True}}, **options)


def _finder(site: Path, name: str, mapping: dict[str, str], version: str = '1.0') -> Path:
    """An editable install by setuptools' finder, which maps top-level modules to their paths."""
    module = f'__editable___{name.replace("-", "_")}_{version.replace(".", "_")}_finder'
    pth = f'__editable__.{name.replace("-", "_")}-{version}.pth'
    (site / pth).parent.mkdir(parents=True, exist_ok=True)
    (site / pth).write_text(f'import {module}; {module}.install()\n', encoding='utf-8')
    (site / f'{module}.py').write_text(f'MAPPING: dict[str, str] = {mapping!r}\nNAMESPACES: dict = {{}}\n',
                                       encoding='utf-8')
    return _distribution(site, name, version, files=(pth, f'{module}.py'),
                         direct={'url': Path(next(iter(mapping.values()))).parent.as_uri(),
                                 'dir_info': {'editable': True}})


def test_file_lists_come_first_and_an_editable_install_owns_its_source_roots_alone(tmp_path):
    """A checkout's ``.venv`` lies in the checkout, an editable project whose package is in ``src``: the checkout's
    other files are no distribution's. A project inside the checkout holds its own files; of one project installed
    twice, the first stands. A file is matched however its path is spelled: through a link, or in another case on a
    volume that ignores case."""
    outer = tmp_path / 'checkout'
    site = outer / '.venv/lib/site-packages'
    later = tmp_path / 'later-site'
    _distribution(site, 'listed', files=('listed/__init__.py',))
    (outer / 'src/outer_pkg').mkdir(parents=True)
    (outer / 'src/outer_pkg/__init__.py').write_text('', encoding='utf-8')
    _editable(site, 'outer-project', outer / 'src', ('outer_pkg',))
    inner = outer / 'scratch/inner'
    (inner / 'inner').mkdir(parents=True)
    (inner / 'inner/__init__.py').write_text('', encoding='utf-8')
    _finder(site, 'inner-project', {'inner': str(inner / 'inner')})
    _editable(later, 'outer-project', outer / 'src', ('outer_pkg',), '0.9')
    (outer / 'tool.py').write_text('', encoding='utf-8')
    environment = resolver.Environment([str(site), str(later)])
    names = lambda path: [(owner.name, owner.version) for owner in environment.owners(str(path))]  # noqa: E731
    assert names(site / 'listed/__init__.py') == [('listed', '1.0')]
    assert names(inner / 'inner/__init__.py') == [('inner-project', '1.0')]
    assert names(outer / 'src/outer_pkg/__init__.py') == [('outer-project', '1.0')]
    assert names(outer / 'tool.py') == [] and names(outer / 'src/other.py') == []
    assert names(tmp_path / 'elsewhere.py') == []
    assert [found.first for found in environment.installed if found.name == 'outer-project'] == [True, False]
    (tmp_path / 'alias').symlink_to(site, target_is_directory=True)
    assert names(tmp_path / 'alias/listed/__init__.py') == [('listed', '1.0')]
    if installed._ignores_case(str(site)):
        assert names(str(site / 'listed/__init__.py').upper()) == [('listed', '1.0')]
        assert names(str(outer / 'src/outer_pkg/__init__.py').upper()) == [('outer-project', '1.0')]


def _graph(tmp_path: Path, requires: tuple, others: dict, imported: tuple = ('dep-one',),
           host: frozenset = frozenset({'eeglayoutlab'})) -> tuple:
    site = tmp_path / 'site'
    _distribution(site, 'plugin-x', requires=requires)
    for name, (dependency_requires, extras) in others.items():
        _distribution(site, name, requires=dependency_requires, extras=extras)
    environment = resolver.Environment([str(site)])
    entering, allowed, refusals = resolver._dependencies(
        environment, environment.first['plugin-x'], [environment.first[name] for name in imported], host)
    return sorted(entering), sorted(allowed), [(found.code, found.message) for found in refusals]


def test_every_requirement_in_effect_is_followed_and_only_the_runtime_and_the_host_are_left_out(tmp_path):
    entering, allowed, refusals = _graph(tmp_path, ('dep-one[Fast.Path]', 'own-requirement'), {
        'dep-one': (('dep-two; python_version >= "3"', 'dep-three; python_version < "3"',
                     'dep-four; extra == "fast-path"', 'dep-five; extra == "slow"', 'numpy'), ('fast-path', 'slow')),
        'dep-two': (('dep-six; extra == "fast-path"',), ()),
        'numpy': (('dep-seven', 'scipy; python_version < "3"'), ()),
        'dep-three': ((), ()), 'dep-four': ((), ()), 'dep-five': ((), ()), 'dep-six': ((), ()),
        'dep-seven': ((), ()), 'own-requirement': ((), ()),
    })
    # The extra is normalized (PEP 685) where it is named and where a marker tests it; it is dep-one's alone. The
    # plugin's own requirement enters; numpy, the runtime's, does not, and what it requires (dep-seven) does.
    assert entering == ['dep-four', 'dep-one', 'dep-seven', 'dep-two', 'own-requirement']
    assert allowed == ['dep-four', 'dep-one', 'dep-seven', 'dep-two', 'numpy', 'own-requirement', 'plugin-x']
    assert refusals == []


def test_a_requirement_in_effect_that_is_not_installed_is_refused(tmp_path):
    _, _, refusals = _graph(tmp_path, ('not-installed; sys_platform != "nowhere"', 'eeglayoutlab>=0.4'),
                            {'dep-one': (('numpy',), ())})
    # numpy is required and not installed here; the host's own name is the host, installed or not.
    assert [(code, message.split(',')[0]) for code, message in refusals] == [
        ('requirement', 'dep-one requires numpy'), ('requirement', 'plugin-x requires not-installed; sys_platform != '
                                                                   '"nowhere"')]


def test_an_extra_named_late_in_a_cycle_is_followed(tmp_path):
    entering, _, refusals = _graph(tmp_path, (), {
        'dep-f': (('dep-g', 'dep-h; extra == "more"'), ('more',)),
        'dep-g': (('dep-f[more]',), ()), 'dep-h': ((), ())}, imported=('dep-f',))
    assert entering == ['dep-f', 'dep-g', 'dep-h'] and refusals == []


def test_the_hosts_requirements_are_followed_though_it_does_not_enter(tmp_path):
    entering, allowed, refusals = _graph(tmp_path, ('eeglayoutlab',), {
        'compact-host': (('dep-nine', 'numpy; python_version < "3"'), ()), 'dep-nine': ((), ())},
        imported=(), host=frozenset({'eeglayoutlab', 'compact-host'}))
    assert entering == ['dep-nine'] and 'compact-host' in allowed and refusals == []


def test_a_requirement_that_cannot_be_read_is_refused(tmp_path):
    _, _, refusals = _graph(tmp_path, ('dep-one',), {'dep-one': (('dep-two; python_version >>> "3"',), ())})
    assert [code for code, _ in refusals] == ['requirement'] and refusals[0][1].startswith('dep-one requires')


def test_a_refused_resolution_gives_no_entry():
    refused = resolver.resolve('no-such-distribution', 'metrics', 'scratch.none', environment=resolver.Environment([]))
    assert [found.code for found in refused.refusals] == ['not_installed']
    with pytest.raises(resolver.ResolutionError, match='no distribution no-such-distribution'):
        refused.resolved()
    with pytest.raises(resolver.ResolutionError):
        refused.entry('f' * 64)
    assert refused.document()['resolved'] is None and refused.report().endswith('refused')


SYNTH = '''\
import builtins
import importlib
import importlib.util
from importlib import import_module as im
from eeglayoutlab import plugins, core
from eeglayoutlab.plugins import NoiseModel
from . import parts
from .gone import nothing
import synth_plugin_x.native
import synth_plugin_x.broken
builtins.exec('x = 1')
im('json')
getattr(importlib, 'import_module')('os')
importlib.util.spec_from_file_location('m', 'm.py')
RESOURCES = ('data/kept.txt', 'data/unlisted.txt')


class Synth:
    api = '>=1.0.0,<2.0.0'
'''


def test_the_reading_of_a_plugins_code_in_this_process(tmp_path, monkeypatch):
    """A plugin written here, read in this process: each refusal and finding of the reading, at its line."""
    import importlib.machinery
    site = tmp_path / 'site'
    native = f'synth_plugin_x/native{importlib.machinery.EXTENSION_SUFFIXES[0]}'
    files = ('synth_plugin_x/__init__.py', 'synth_plugin_x/parts.py', native, 'synth_plugin_x/broken.py',
             'synth_plugin_x/data/kept.txt')
    _distribution(site, 'synth-plugin-x', files=files,
                  points='[eeglayoutlab.metrics]\nscratch.synth = synth_plugin_x:Synth\n')
    package = site / 'synth_plugin_x'
    (package / '__init__.py').write_text(SYNTH, encoding='utf-8')
    (package / 'parts.py').write_text('VALUE = 1\n', encoding='utf-8')
    (package / 'broken.py').write_text('VALUE = 1\ndef (:\n', encoding='utf-8')
    (package / 'data/unlisted.txt').write_text('not in the file list\n', encoding='utf-8')
    monkeypatch.syspath_prepend(str(site))
    resolution = resolver.resolve('synth-plugin-x', 'metrics', 'scratch.synth',
                                  environment=resolver.Environment([str(site)]))
    where = lambda found: (found.code, Path(found.file).name if found.file else None, found.line)  # noqa: E731
    assert sorted(map(where, resolution.refusals), key=str) == sorted([
        ('host', '__init__.py', 5), ('missing_module', '__init__.py', 8), ('compiled', '__init__.py', 9),
        ('aliased_import', '__init__.py', 13), ('syntax', 'broken.py', 2), ('resources', '__init__.py', None)],
        key=str)
    assert 'data/unlisted.txt' in [found.message for found in resolution.refusals if found.code == 'resources'][0]
    # ``im``, the name an import binds to import_module, is called directly; ``getattr(importlib, ...)`` is refused.
    assert [where(found) for found in resolution.findings] == [
        ('dynamic_code', '__init__.py', 11), ('loader_call', '__init__.py', 14)]
    kinds = {found.module: found.kind for found in resolution.imports}
    assert kinds['eeglayoutlab.plugins'] == 'host' and kinds['synth_plugin_x.parts'] == 'own'
    assert kinds['json'] == kinds['os'] == 'stdlib'  # the aliased imports' literal names, followed
    assert list(resolution.resources) == ['synth-plugin-x/synth_plugin_x/data/kept.txt']
    assert not any(found.module.startswith('eeglayoutlab.core') for found in resolution.imports)


READING = '''\
import importlib
from importlib import resources as res
from importlib import import_module
import sys
from sys import path as search_path
import pkgutil

parts = __import__('synth_reading', globals(), None, ['parts'], 0)
sub = __import__('sub', globals(), None, ['inner'], 1)
near = importlib.import_module('.near', __package__)
far = import_module('.far', 'synth_reading')
table = res.files('synth_reading.tables')
anchored = res.read_text('synth_reading_dep', 'x.txt')
computed = res.files(sys.argv[0])
listed = __import__('synth_reading', fromlist=FROM)
levelled = __import__('x', globals(), None, (), LEVEL)
try:
    import optional_absent_x
except ImportError:
    optional_absent_x = None
import required_absent_x
from synth_reading import ghost
import synth_reading.ghost
import tbb.extra
import {stdlib}
sys.path.append('/tmp')
search_path.insert(0, 'x')
sys.meta_path[0:0] = []
__path__ = pkgutil.extend_path(__path__, __name__)
RESOURCES = ('data/kept.txt', 'data/link.txt')


class Reading:
    api = '>=1.0.0,<2.0.0'
'''


def _unimported_stdlib_module() -> str:
    """A module of the standard library that is a source file and that this process has not imported."""
    for name in ('colorsys', 'sched', 'netrc', 'tabnanny', 'pyclbr', 'mailcap', 'chunk'):
        spec = importlib.util.find_spec(name) if name in sys.stdlib_module_names else None
        if spec is not None and name not in sys.modules and str(spec.origin).endswith('.py'):
            return name
    raise AssertionError('no module of the standard library to stand in for')


def test_what_an_import_names_is_followed_by_pythons_rules(tmp_path, monkeypatch):
    """``__import__``'s fromlist and level, ``import_module`` against a package, resource anchors, optional imports
    and the names a ``from`` statement takes; a plugin's module under a name of the runtime or of the standard
    library; code that changes where modules are imported from; a resource that leaves its package."""
    stdlib = _unimported_stdlib_module()
    site = tmp_path / 'site'
    (tmp_path / 'outside.txt').write_text('outside\n', encoding='utf-8')
    package = site / 'synth_reading'
    files = {'synth_reading/__init__.py': READING.replace('{stdlib}', stdlib), 'synth_reading/parts.py': '',
             'synth_reading/sub/__init__.py': '', 'synth_reading/sub/inner.py': '', 'synth_reading/near.py': '',
             'synth_reading/far.py': '', 'synth_reading/tables/__init__.py': '', 'synth_reading/data/kept.txt': 'k',
             'tbb/extra.py': '', f'{stdlib}.py': ''}
    for relative, text in files.items():
        (site / relative).parent.mkdir(parents=True, exist_ok=True)
        (site / relative).write_text(text, encoding='utf-8')
    (package / 'data/link.txt').symlink_to(tmp_path / 'outside.txt')
    _distribution(site, 'synth-reading', files=(*files, 'synth_reading/data/link.txt'),
                  points='[eeglayoutlab.metrics]\nscratch.reading = synth_reading:Reading\n')
    _distribution(site, 'synth-reading-dep', files=('synth_reading_dep/__init__.py',))
    _distribution(site, 'tbb', files=('tbb/__init__.py',))  # a distribution of the runtime's, by its name
    monkeypatch.syspath_prepend(str(site))
    resolution = resolver.resolve('synth-reading', 'metrics', 'scratch.reading',
                                  environment=resolver.Environment([str(site)]))
    where = lambda found: (found.code, found.line)  # noqa: E731
    assert sorted(map(where, resolution.refusals), key=str) == sorted([
        ('resources', 14), ('computed_import', 15), ('computed_import', 16), ('missing_module', 21),
        ('missing_module', 23), ('reserved_name', 24), ('reserved_name', 25), ('path_change', 26),
        ('path_change', 27), ('path_change', 28), ('path_change', 29), ('path_change', 29), ('resources', None)],
        key=str)
    messages = {found.line: found.message for found in resolution.refusals}
    assert 'sys.argv[0]' in messages[14] and 'tbb.extra' in messages[24] and stdlib in messages[25]
    assert messages[27].startswith('sys.path is changed') and 'leaves its package directory' in messages[None]
    kinds = {found.module: (found.kind, found.line) for found in resolution.imports}
    assert {name: kinds[name] for name in kinds if name.startswith('synth_reading.')} == {
        'synth_reading.parts': ('own', 8), 'synth_reading.sub': ('own', 9), 'synth_reading.sub.inner': ('own', 9),
        'synth_reading.near': ('own', 10), 'synth_reading.far': ('own', 11), 'synth_reading.tables': ('own', 12)}
    assert kinds['synth_reading_dep'] == ('distribution', 13) and kinds['tbb'] == ('runtime', 24)
    assert kinds['optional_absent_x'] == ('missing', 18) and resolution.missing == ('optional_absent_x',)
    assert 'synth_reading.ghost' not in kinds  # a name taken from a package, then an import of it as a module
    assert list(resolution.resources) == ['synth-reading/synth_reading/data/kept.txt']
    # Without a declared resource, a computed anchor is a finding, not a refusal.
    (package / '__init__.py').write_text('from importlib import resources\nresources.files(NAME)\n\n\n'
                                         'class Reading:\n    api = 1\n', encoding='utf-8')
    again = resolver.resolve('synth-reading', 'metrics', 'scratch.reading',
                             environment=resolver.Environment([str(site)]))
    assert again.refusals == () and [where(found) for found in again.findings] == [('resource_anchor', 2)]


def test_a_module_too_large_or_a_file_that_vanishes_is_refused_by_name(tmp_path, monkeypatch):
    site = tmp_path / 'site'
    files = {'synth_small/__init__.py': 'from . import big\nRESOURCES = ("r.txt",)\n',
             'synth_small/big.py': '# ' + 'x' * 300 + '\n', 'synth_small/r.txt': 'r'}
    for relative, text in files.items():
        (site / relative).parent.mkdir(parents=True, exist_ok=True)
        (site / relative).write_text(text, encoding='utf-8')
    _distribution(site, 'synth-small', files=tuple(files),
                  points='[eeglayoutlab.metrics]\nscratch.small = synth_small:Small\n')
    monkeypatch.syspath_prepend(str(site))
    monkeypatch.setattr(installed, 'SOURCE_LIMIT', 100)

    def gone(path: str) -> str:
        raise installed.Vanished(f'{path} is gone')

    monkeypatch.setattr(installed, 'hash_file', gone)
    resolution = resolver.resolve('synth-small', 'metrics', 'scratch.small',
                                  environment=resolver.Environment([str(site)]))
    assert sorted((found.code, Path(found.file).name) for found in resolution.refusals) == [
        ('too_large', 'big.py'), ('vanished', 'r.txt')]
    with pytest.raises(installed.Vanished):
        installed.files_digest([str(tmp_path / 'no-such-root')])


def test_broken_metadata_never_crashes_and_is_refused_by_name_only_where_needed(tmp_path, monkeypatch):
    site = tmp_path / 'site'
    api = 'class Plugin:\n    api = ">=1.0.0,<2.0.0"\n'
    for name in ('fine_plugin', 'needy_plugin', 'loose_plugin', 'points_plugin', 'bytes_plugin'):
        (site / name).mkdir(parents=True)
        (site / f'{name}/__init__.py').write_text(api, encoding='utf-8')
    (site / 'loose_plugin/__init__.py').write_text('import loose_x\n' + api, encoding='utf-8')
    (site / 'loose_x.py').write_text('', encoding='utf-8')
    point = '[eeglayoutlab.metrics]\nscratch.{0} = {0}_plugin:Plugin\n'
    broken = {
        'blank-record': lambda info: (info / 'RECORD').write_text('a.py,,\n\nb.py,,\n', encoding='utf-8'),
        'short-row': lambda info: (info / 'RECORD').write_text('a.py,,\nb.py,\n', encoding='utf-8'),
        'huge-field': lambda info: (info / 'RECORD').write_text('a' * 200_000 + '.py,,\n', encoding='utf-8'),
        'deep-url': lambda info: (info / 'direct_url.json').write_text(
            '{"url": "file:///x", "archive_info": ' + '[' * 100 + ']' * 100 + '}', encoding='utf-8'),
        'bad-url': lambda info: (info / 'direct_url.json').write_text(
            '{"url": "file://[bad", "dir_info": {"editable": true}}', encoding='utf-8'),
        'root-url': lambda info: (info / 'direct_url.json').write_text(
            '{"url": "file:///", "dir_info": {"editable": true}}', encoding='utf-8'),
        'not-json': lambda info: (info / 'direct_url.json').write_bytes(b'{"url": "\xff"'),
        'no-name': lambda info: (info / 'METADATA').write_text('Metadata-Version: 2.1\nVersion: 1.0\n',
                                                               encoding='utf-8'),
        'long-header': lambda info: (info / 'METADATA').write_text('Name: long-header\nVersion: 1.0\n'
                                                                   + 'X: ' + 'y' * (2 << 20) + '\n',
                                                                   encoding='utf-8'),
    }
    for name, breaking in broken.items():
        breaking(_distribution(site, name))
    root_site = tmp_path / 'root-site'
    _distribution(root_site, 'root-pth', files=('__editable__.root_pth-1.0.pth',),
                  direct={'url': (tmp_path / 'x').as_uri(), 'dir_info': {'editable': True}})
    (root_site / '__editable__.root_pth-1.0.pth').write_text('/\n', encoding='utf-8')
    _distribution(site, 'fine-plugin', files=('fine_plugin/__init__.py',), points=point.format('fine'))
    _distribution(site, 'needy-plugin', files=('needy_plugin/__init__.py',), points=point.format('needy'),
                  requires=tuple(broken))
    _distribution(site, 'loose-plugin', files=('loose_plugin/__init__.py',), points=point.format('loose'))
    _distribution(site, 'points-plugin', files=('points_plugin/__init__.py',),
                  points='[eeglayoutlab.metrics]\nnot a line\n')
    info = _distribution(site, 'bytes-plugin', files=('bytes_plugin/__init__.py',))
    (info / 'entry_points.txt').write_bytes(b'[eeglayoutlab.metrics]\nscratch.bytes = bytes_plugin:Plugin \xff\n')
    monkeypatch.syspath_prepend(str(site))
    environment = resolver.Environment([str(site), str(root_site)])
    for name in [*broken, 'root-pth']:
        assert environment.unreadable(environment.first[name]), name

    def resolved(name: str) -> resolver.Resolution:
        return resolver.resolve(f'{name}-plugin', 'metrics', f'scratch.{name}', environment=environment)

    assert resolved('fine').refusals == () and resolved('fine').resolved()['code']
    needy = resolved('needy')
    assert {found.code for found in needy.refusals} == {'metadata'}
    assert sorted(found.message.split(' ')[0] for found in needy.refusals) == sorted(broken)
    loose = resolved('loose')
    assert [found.code for found in loose.refusals] == ['metadata'] and 'blank-record' in loose.refusals[0].message
    for name in ('points', 'bytes'):
        refused = resolver.resolve(f'{name}-plugin', 'metrics', f'scratch.{name}', environment=environment)
        assert [found.code for found in refused.refusals] == ['entry_point'], name
        assert 'cannot be read' in refused.refusals[0].message, name


def test_direct_url_json_is_read_as_json_parse_reads_it():
    for text in ('{"url": "file:///x", "dir_info": {"editable": true}}', ' {"a": {"b": []}, "c": null} ',
                 '[1, 2.5, -0, 1e3, "a\\u00e9\\ud83d\\ude00\\n", false, true]', '"\\ud800"'):
        assert installed.json_value(text) == jsjson.parse(text), text
    for text in ('', '{', '{"a" 1}', '[1,]', 'NaN', '{"a": 1} x', '"\x01"', '[' * 40 + ']' * 40, '01', "{'a': 1}"):
        with pytest.raises(ValueError):
            installed.json_value(text)
    assert installed.json_value('[' * 30 + ']' * 30) is not None


def test_the_value_of_a_dependency(tmp_path, monkeypatch):
    """Design 0003, section 3, for a plugin's dependencies: a conda record where conda installed it and it is not
    editable, else its files where it was installed from a directory (or is an egg), the archive's digest, the
    commit, the wheel's tag."""
    prefix = tmp_path / 'prefix'
    (prefix / 'conda-meta').mkdir(parents=True)
    for record in ('dep_conda-2.0-py_7.json', 'dep_editable-1.0-py_0.json', 'other-9-x.json'):
        (prefix / 'conda-meta' / record).write_text('{}', encoding='utf-8')
    monkeypatch.setattr(runtime_identity, '_prefixes', lambda: [str(prefix)])
    site = tmp_path / 'site'
    source = tmp_path / 'source'
    (source / 'dep_editable').mkdir(parents=True)
    (source / 'dep_editable/__init__.py').write_text('X = 1\n', encoding='utf-8')
    (source / 'dep_editable/__pycache__').mkdir()
    (source / 'dep_editable/__pycache__/x.pyc').write_bytes(b'cache')
    _distribution(site, 'dep-conda', '2.0', installer='conda',
                  direct={'url': 'file:///home/conda/feedstock/work', 'dir_info': {}})
    _editable(site, 'dep-editable', source, ('dep_editable',), installer='conda')
    _distribution(site, 'dep-archive', direct={'url': 'file:///w/dep.whl', 'archive_info': {
        'hash': 'sha256=' + 'a' * 64, 'hashes': {'sha256': 'a' * 64}}})
    _distribution(site, 'dep-vcs', direct={'url': 'https://example.invalid/r.git',
                                           'vcs_info': {'vcs': 'git', 'commit_id': 'abc123'}})
    (_distribution(site, 'dep-wheel') / 'WHEEL').write_text('Wheel-Version: 1.0\nTag: py3-none-any\n',
                                                             encoding='utf-8')
    _distribution(site, 'dep-pip')
    eggs = tmp_path / 'eggs'
    (eggs / 'dep_egg').mkdir(parents=True)
    (eggs / 'dep_egg/__init__.py').write_text('', encoding='utf-8')
    for name, top_level in (('dep_egg', 'dep_egg\n'), ('dep_bare', None)):
        info = eggs / f'{name}.egg-info'
        info.mkdir()
        (info / 'PKG-INFO').write_text(f'Name: {name}\nVersion: 1.0\n', encoding='utf-8')
        if top_level:
            (info / 'top_level.txt').write_text(top_level, encoding='utf-8')
    environment = resolver.Environment([str(site), str(eggs)])
    value = lambda name: environment.value(environment.first[name])[0]  # noqa: E731
    assert value('dep-conda') == '2.0 py_7'
    digest = installed.files_digest([str(source / 'dep_editable')])[0]
    assert value('dep-editable') == f'1.0 files:{digest}'
    assert value('dep-archive') == f'1.0 sha256:{"a" * 64}' and value('dep-vcs') == '1.0 vcs:abc123'
    assert value('dep-wheel') == '1.0 py3-none-any' and value('dep-pip') == '1.0 pip'
    assert value('dep-egg').startswith('1.0 files:')
    with pytest.raises(installed.Unreadable, match='top_level'):
        value('dep-bare')
    _, files, directories = environment.value(environment.first['dep-editable'])
    assert files == [str((source / 'dep_editable/__init__.py').resolve())]
    assert directories == [str((source / 'dep_editable').resolve())]


def test_files_digest_is_of_every_file_below_its_roots_and_of_no_path(tmp_path):
    one, two = tmp_path / 'one/pkg', tmp_path / 'elsewhere/deeper/pkg'
    for root in (one, two):
        (root / 'sub').mkdir(parents=True)
        (root / '__init__.py').write_text('X = 1\n', encoding='utf-8')
        (root / 'data.bin').write_bytes(b'\x00data')
        (root / 'sub/_fast.abi3.so').write_bytes(b'\x7fELF')
    digest = installed.files_digest([str(one)])[0]
    assert digest == installed.files_digest([str(two)])[0]
    (one / '__pycache__').mkdir()
    (one / '__pycache__/x.cpython-311.pyc').write_bytes(b'cache')
    assert installed.files_digest([str(one)])[0] == digest
    seen = {digest}
    for path, data in ((one / 'data.bin', b'other'), (one / 'sub/_fast.abi3.so', b'other'), (one / 'new.txt', b'')):
        path.write_bytes(data)
        seen.add(installed.files_digest([str(one)])[0])
    assert len(seen) == 4
