"""The key matrix of a request with a noise-model plugin (plan 0006, slice 7), a file apart from
``test_key_matrix.py``, which crosses every built-in kind with every row.

The kind ``noise`` is the design evaluation of a request that selects the plugin ``km.a`` (``KEY``): its key is the
service's (``jobs.design.plugin_selection``, then ``design_context`` with the selection's ``extensions``), formed on
the checkout with a scratch environment that has the plugin installed and enabled. Its rows:

- **Equal** (key and identity): ``path`` (the same environment's bytes at another path), ``wheel_editable`` (the
  plugin installed from its wheel against installed editable, the same bytes), ``default`` (an option left out
  against written with its default).
- **Request only** (key differs, identity equal, the canonical requests differ at ``noise_model.options.rho`` and
  nowhere else): ``option``.
- **Identity** (the identities differ under ``extensions["noise_models:km.a"]`` only, at the member the row names):
  ``module`` and ``resource`` (``code.<name>``), ``version``, ``entry_point``, a dependency's ``dep_version``,
  ``dep_build`` (conda's record) and ``dep_editable`` (a byte of an editable dependency), at
  ``distributions.km-dep``, and ``declaration`` (``declaration_sha256``; the review of slice 7): the plugin's label,
  read from a file its code does not hash, changed with every byte of its code equal. A probe that reads the new
  declaration forms another entry, so another key, never a hit; the row reads the catalog again (``refresh``) as an
  edit of a witnessed file would. A known boundary: until something makes the catalog probe again, the key is the
  one of the declaration the probe read, and a warm record of it is a hit, which is right, since the identity is
  that of the code and the declaration it was computed with (the worker compares the declaration of the class it
  loads with the entry's digest, and fails ``changed`` when they differ).
- **Host rows** as the design kind's: ``test_key_matrix``'s rows on its trees and runtime, with the plugin's entry
  as the selection gives it (``test_the_host_rows``).
- **Negative controls**: an unselected plugin B absent, installed but not enabled, enabled, disabled again,
  upgraded, its declaration changed and read again, removed, and B's dependency changed, each leaves key and
  identity equal, for ``noise`` selecting A and
  for every built-in kind of ``test_key_matrix`` (B in the environments its runtime is read from, its enablement
  recorded for both of its interpreters).
- **Selected and gone**: a selected plugin removed or disabled is refused, even with its record warm.

The plugins are installed in scratch environments only.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
from typing import Callable, Optional

import pytest

from eeglayoutlab.jobs import design, extensions
from eeglayoutlab.jobs.identity import design_context
from eeglayoutlab.jobs.integrity import InputIntegrity

from plugins import noise_support as ns
from plugins.install_support import _installed_by_conda, conda_record
from plugins.probe_support import ROOT, Scratch, distribution, enable_directly, python as env_python

from . import test_key_matrix as km
from .test_key_matrix import runtime  # noqa: F401 - a fixture of this module too
from test_reception_forward_provider import frozen  # noqa: F401 - the native root, a fixture of this module too

KEY = 'noise_models:km.a'
REQUEST_OPTIONS = {'rho': 0.5}

MODEL = '''"""The plugin of the key matrix."""
import os

import numpy as np

import km_dep

RESOURCES = ('data/table.json',)
# The label, read from a file beside the module that no entry hashes: a declaration its code does not decide.
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'label.txt'), encoding='utf-8') as _stream:
        LABEL = _stream.read()
except OSError:
    LABEL = 'Key matrix noise'


class Model:
    api = '>=0.1.0,<0.2.0'
    label = {'en': LABEL}
    description = {'en': 'A noise model of the key matrix.'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.9, 'x-decimals': 2, 'default': 0.5,
                'x-label': {'en': 'Correlated fraction'}}}}
    capabilities = {}
    calibration = 'marginal'

    def __init__(self, options):
        self.rho = options['rho']

    def covariance(self, scene):
        return scene.variance_v2 * np.eye(len(scene.xyz_mm))

    def describe(self):
        return {}


class Other(Model):
    pass
'''
# ``label.txt`` is installed with the plugin, so that the row ``declaration`` edits a file that exists (a file added
# beside a module changes its directory's names, which the probe's witness holds, and so reads the catalog again).
FILES = {'km_noise/__init__.py': MODEL, 'km_noise/data/table.json': '{"scale": 1}\n',
         'km_noise/label.txt': 'Key matrix noise'}
POINTS = {'noise_models': {'km.a': 'km_noise:Model'}}
B_POINTS = {'noise_models': {'km.b': 'km_other:Model'}}
B_MODULE = MODEL.replace('import km_dep', 'import km_bdep').replace('RESOURCES = (\'data/table.json\',)\n', '')

_INPUTS: list = []


def inputs() -> InputIntegrity:
    """One reading of the checkout's inputs for the module (it hashes the real data once)."""
    if not _INPUTS:
        _INPUTS.append(InputIntegrity(str(ROOT)))
    return _INPUTS[0]


@dataclass
class Keyed:
    identity: dict
    key: str
    request: Optional[dict] = None


def keyed(python: str, options: Optional[dict] = None, plugin: str = 'km.a') -> Keyed:
    """The key of the evaluation that selects ``plugin`` with ``options``, as the service forms it."""
    raw = {**km.REQUEST, 'noise_model': {'kind': 'plugin', 'id': plugin,
                                         'options': REQUEST_OPTIONS if options is None else options}}
    canonical, chosen = design.plugin_selection(str(ROOT), python, raw)
    context = design_context(str(ROOT), python, inputs(), canonical, extensions=chosen.extensions())
    return Keyed(context.identity, context.key, canonical)


class Environment:
    """A scratch environment with ``km-noise`` (``km.a``; ``form``: ``wheel`` or ``editable``) and its dependency
    ``km-dep`` (``dep``: ``wheel``, ``conda`` or ``editable``), both enabled."""

    def __init__(self, scratch: Scratch, root: Path, *, form: str = 'wheel', dep: str = 'wheel'):
        self.root, self.scratch = root, scratch
        self.env = scratch.environment('env', root)
        self.site = scratch.site(self.env)
        self.python = env_python(self.env)
        if dep == 'editable':
            self.dep_source = root / 'km-dep-src'
            self.dep_source.mkdir()
            (self.dep_source / 'km_dep.py').write_text('VALUE = 1\n', encoding='utf-8')
            distribution(self.site, 'km-dep', '1.0', files={'__editable__.km_dep-1.0.pth': f'{self.dep_source}\n'},
                         direct=json.dumps({'url': self.dep_source.as_uri(), 'dir_info': {'editable': True}}))
        else:
            distribution(self.site, 'km-dep', '1.0', files={'km_dep.py': 'VALUE = 1\n'})
            if dep == 'conda':
                _installed_by_conda(self.site, 'km_dep-1.0')
                conda_record(self.env, {'name': 'km-dep', 'version': '1.0', 'build': 'pyh_0'})
        if form == 'editable':
            source = root / 'km-noise-src'
            for relative, text in FILES.items():
                (source / relative).parent.mkdir(parents=True, exist_ok=True)
                (source / relative).write_text(text, encoding='utf-8')
            self.module = source / 'km_noise/__init__.py'
            self.resource = source / 'km_noise/data/table.json'
            distribution(self.site, 'km-noise', '1.0', files={'__editable__.km_noise-1.0.pth': f'{source}\n'},
                         points=POINTS, requires=('km-dep',),
                         direct=json.dumps({'url': source.as_uri(), 'dir_info': {'editable': True}}))
        else:
            distribution(self.site, 'km-noise', '1.0', files=FILES, points=POINTS, requires=('km-dep',))
            self.module = self.site / 'km_noise/__init__.py'
            self.resource = self.site / 'km_noise/data/table.json'
        self.info = self.site / 'km_noise-1.0.dist-info'
        enable_directly(self.python, ['km-noise'])

    def key(self, options: Optional[dict] = None) -> Keyed:
        return keyed(self.python, options)

    # The plugin B, unselected, and its dependency.
    def install_b(self, version: str = '1.0') -> None:
        distribution(self.site, 'km-bdep', '1.0', files={'km_bdep.py': 'VALUE = 2\n'})
        distribution(self.site, 'km-other', version, files={'km_other.py': B_MODULE}, points=B_POINTS,
                     requires=('km-bdep',))

    def enable_b(self) -> None:
        enable_directly(self.python, ['km-other'])

    def disable_b(self) -> None:
        found = extensions.read_enabled()
        for (prefix, executable), held in found.items():
            if executable == self.python:
                held.pop('km-other', None)
                held.pop('km-bdep', None)
        extensions._write_enabled(found)


def _set_version(metadata: Path, version: str) -> None:
    text = metadata.read_text(encoding='utf-8')
    lines = [f'Version: {version}' if line.startswith('Version:') else line for line in text.splitlines()]
    metadata.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _one_byte(path: Path) -> None:
    path.write_bytes(path.read_bytes() + b' ')


def _remove(site: Path, *names: str) -> None:
    for name in names:
        target = site / name
        shutil.rmtree(target) if target.is_dir() else target.unlink()


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    return Scratch(tmp_path)


def _differences(first: Keyed, second: Keyed) -> set:
    return km.differences(first.identity, second.identity)


# --- The plugin's rows ---------------------------------------------------------------------------------------------

@ns.REAL_BANK
def test_the_equal_rows(scratch, tmp_path):
    here = Environment(scratch, tmp_path / 'a')
    first = here.key()
    # path: the same bytes at another path.
    there = Environment(scratch, tmp_path / 'b' / 'deeper' / 'place')
    assert os.path.realpath(there.site) != os.path.realpath(here.site)
    for other in (there.key(), Environment(scratch, tmp_path / 'c', form='editable').key(), here.key({})):
        assert (other.key, other.identity, other.request) == (first.key, first.identity, first.request)
    assert first.identity['extensions'][KEY]['entry_point'] == 'km_noise:Model'
    assert first.request['noise_model'] == {'kind': 'plugin', 'id': 'km.a', 'options': {'rho': 0.5}}
    assert list(first.identity)[-1] == 'extensions' and first.identity['schema'] == 'design-evaluation-cache/3'


@ns.REAL_BANK
def test_the_request_only_row(scratch, tmp_path):
    here = Environment(scratch, tmp_path)
    first, second = here.key(), here.key({'rho': 0.6})
    assert second.key != first.key and second.identity == first.identity
    assert km.differences(first.request, second.request) == {('noise_model', 'options', 'rho')}


def _module(env: Environment) -> None:
    _one_byte(env.module)


def _resource(env: Environment) -> None:
    _one_byte(env.resource)


def _version(env: Environment) -> None:
    _set_version(env.info / 'METADATA', '1.1')
    enable_directly(env.python, ['km-noise'])  # the upgrade enabled again: a version changed is not enabled


def _entry_point(env: Environment) -> None:
    points = env.info / 'entry_points.txt'
    points.write_text(points.read_text(encoding='utf-8').replace('km_noise:Model', 'km_noise:Other'),
                      encoding='utf-8')


def _dep_version(env: Environment) -> None:
    _set_version(env.site / 'km_dep-1.0.dist-info/METADATA', '1.1')


def _dep_build(env: Environment) -> None:
    records = env.env / 'conda-meta'
    (records / 'km-dep-1.0-pyh_0.json').unlink()
    conda_record(env.env, {'name': 'km-dep', 'version': '1.0', 'build': 'pyh_1'})


def _dep_editable(env: Environment) -> None:
    _one_byte(env.dep_source / 'km_dep.py')


def _declaration(env: Environment) -> None:
    """Another label, every byte of the plugin's code and metadata equal (``label.txt``, installed with the plugin,
    edited in place: no file the probe witnesses changes); the catalog is read again."""
    held = env.key()
    label = env.module.parent / 'label.txt'
    assert label.read_text(encoding='utf-8') == 'Key matrix noise'
    label.write_text('Another label', encoding='utf-8')
    assert env.key().key == held.key  # the known boundary: no probe has read the new declaration yet
    extensions.environment_catalog(str(ROOT), env.python, refresh=True)


# row: (change, the dependency's form, the member of the entry that changes).
IDENTITY_ROWS: dict[str, tuple[Callable[[Environment], None], str, tuple]] = {
    'module': (_module, 'wheel', ('code', 'km_noise')),
    'resource': (_resource, 'wheel', ('code',)),
    'version': (_version, 'wheel', ('version',)),
    'entry_point': (_entry_point, 'wheel', ('entry_point',)),
    'dep_version': (_dep_version, 'wheel', ('distributions', 'km-dep')),
    'dep_build': (_dep_build, 'conda', ('distributions', 'km-dep')),
    'dep_editable': (_dep_editable, 'editable', ('distributions', 'km-dep')),
    'declaration': (_declaration, 'wheel', ('declaration_sha256',)),
}


@ns.REAL_BANK
@pytest.mark.parametrize('row', IDENTITY_ROWS)
def test_the_identity_rows(scratch, tmp_path, row):
    change, dep, member = IDENTITY_ROWS[row]
    env = Environment(scratch, tmp_path, dep=dep)
    first = env.key()
    change(env)
    second = env.key()
    assert second.key != first.key and second.request == first.request
    found = _differences(first, second)
    allowed = ('extensions', KEY, *member)
    assert found and all(path[:len(allowed)] == allowed for path in found), (sorted(found), allowed)
    if row == 'resource':
        (path,) = found
        assert '/' in path[3] and path[3].endswith('data/table.json'), path  # a resource, not a module
    if row == 'module':
        assert found == {('extensions', KEY, 'code', 'km_noise')}
    if row == 'declaration':
        assert found == {('extensions', KEY, 'declaration_sha256')}


# --- The host's rows -----------------------------------------------------------------------------------------------

# The entry of ``km.a`` as the selection gives it (``test_the_entry_is_the_selection_s``); its digests are the bytes of
# ``FILES`` in the wheel form.
ENTRY: dict = {}


def _entry() -> dict:
    return json.loads(json.dumps(ENTRY['value']))


def noise_key(form: km.Form) -> km.Keyed:
    """The ``noise`` kind on ``test_key_matrix``'s trees: the design kind's request with the plugin selected, and the
    plugin's entry as the selection gives it."""
    config = km._config(form)
    request = {**km.REQUEST, 'noise_model': {'kind': 'plugin', 'id': 'km.a', 'options': {'rho': 0.5}}}
    context = design_context(config.repository_root, config.native_python, InputIntegrity(config.repository_root),
                             request, extensions={KEY: _entry()})
    return km.Keyed(context.identity, context.key)


@pytest.fixture
def noise_kind(monkeypatch, scratch, tmp_path_factory):
    """``test_key_matrix``'s tables with the kind ``noise``: the design kind's worker, module and thread spot, and the
    plugin's entry read from a scratch environment."""
    if 'value' not in ENTRY:
        env = Environment(scratch, tmp_path_factory.mktemp('entry'))
        _, chosen = design.plugin_selection(str(ROOT), env.python, {
            **km.REQUEST, 'noise_model': {'kind': 'plugin', 'id': 'km.a', 'options': {}}})
        ENTRY['value'] = chosen.extensions()[KEY]
    for table, value in ((km.KEYS, noise_key), (km.READS, km.READS['design']), (km.WORKERS, km.WORKERS['design']),
                         (km.MODULES, km.MODULES['design']), (km.THREAD_SPOTS, km.THREAD_SPOTS['design'])):
        monkeypatch.setitem(table, 'noise', value)


@pytest.mark.parametrize('row', (*km.EQUAL, *km.CHANGE))
def test_the_host_rows(row, tmp_path, tmp_path_factory, request, monkeypatch, runtime, noise_kind):  # noqa: F811
    first, second = km.ROWS[row](km.Cell('noise', tmp_path, tmp_path_factory, request, monkeypatch, runtime))
    assert first.identity['extensions'] == second.identity['extensions'] == {KEY: _entry()}
    if row in km.EQUAL:
        assert (second.key, second.identity) == (first.key, first.identity)
    else:
        assert second.key != first.key
        found = km.differences(first.identity, second.identity)
        allowed = km.changed('noise', row)
        assert found and {path for path in found
                          if not any(path[:len(member)] == member for member in allowed)} == set(), (sorted(found), allowed)


# --- Negative controls ---------------------------------------------------------------------------------------------

def _states(install: Callable[[str], None], enable: Callable[[], None], disable: Callable[[], None],
            upgrade: Callable[[], None], remove: Callable[[], None], dependency: Callable[[], None],
            declaration: Callable[[], None] = lambda: None) -> list:
    """The states of the unselected plugin B, in order: each a step from the one before."""
    return [('installed, not enabled', lambda: install('1.0')), ('enabled', enable), ('disabled again', disable),
            ('upgraded', upgrade), ('declaration changed and read again', declaration), ('removed', remove),
            ('dependency changed', dependency)]


@ns.REAL_BANK
def test_an_unselected_plugin_leaves_the_key_of_a_selected_one(scratch, tmp_path):
    env = Environment(scratch, tmp_path)
    first = env.key()

    def upgrade() -> None:
        _set_version(env.site / 'km_other-1.0.dist-info/METADATA', '1.1')
        env.enable_b()

    def remove() -> None:
        _remove(env.site, 'km_other.py', 'km_other-1.0.dist-info')

    def dependency() -> None:
        _set_version(env.site / 'km_bdep-1.0.dist-info/METADATA', '1.1')

    def declaration() -> None:
        before = [item for item in extensions.environment_catalog(str(ROOT), env.python)['entries']
                  if item['name'] == 'km.b']
        (env.site / 'label.txt').write_text('Another label of B', encoding='utf-8')
        after = [item for item in extensions.environment_catalog(str(ROOT), env.python, refresh=True)['entries']
                 if item['name'] == 'km.b']
        assert [item['status'] for item in after] == ['ready'], after
        assert after[0]['declaration']['label'] != before[0]['declaration']['label']
        assert after[0]['identity_sha256'] != before[0]['identity_sha256']

    for state, step in _states(env.install_b, env.enable_b, env.disable_b, upgrade, remove, dependency,
                               declaration):
        step()
        found = env.key()
        assert (found.key, found.identity, found.request) == (first.key, first.identity, first.request), state


@pytest.mark.parametrize('kind', km.KINDS)
def test_an_unselected_plugin_leaves_every_built_in_key(kind, tmp_path, tmp_path_factory, request, monkeypatch,
                                                        runtime):  # noqa: F811
    """B in both environments the built-in kinds' runtime is read from, its enablement recorded for both
    interpreters (``COMPUTE`` and ``NATIVE``, which the test never runs)."""
    cell = km.Cell(kind, tmp_path, tmp_path_factory, request, monkeypatch, runtime)
    form = cell.build()
    first = cell.key(form)
    sites = [environment.site for environment in runtime.each.values()]

    def install(version: str) -> None:
        for site in sites:
            distribution(site, 'km-bdep', '1.0', files={'km_bdep.py': 'VALUE = 2\n'})
            distribution(site, 'km-other', version, files={'km_other.py': B_MODULE}, points=B_POINTS,
                         requires=('km-bdep',))

    def enable() -> None:
        found = extensions.read_enabled()
        for python, environment in runtime.each.items():
            found[(str(environment.prefix), python)] = {
                name: {'version': '1.0', 'location': str(environment.site), 'source': None}
                for name in ('km-other', 'km-bdep')}
        extensions._write_enabled(found)

    def disable() -> None:
        extensions._write_enabled({})

    def upgrade() -> None:
        for site in sites:
            _set_version(site / 'km_other-1.0.dist-info/METADATA', '1.1')
        enable()

    def remove() -> None:
        for site in sites:
            _remove(site, 'km_other.py', 'km_other-1.0.dist-info')

    def dependency() -> None:
        for site in sites:
            _set_version(site / 'km_bdep-1.0.dist-info/METADATA', '1.1')

    for state, step in _states(install, enable, disable, upgrade, remove, dependency):
        step()
        found = cell.key(form)
        assert (found.key, found.identity) == (first.key, first.identity), state


# --- Selected and gone ---------------------------------------------------------------------------------------------

@ns.REAL_BANK
def test_a_selected_plugin_gone_is_refused_even_with_its_record_warm(scratch, tmp_path):
    env, python = ns.install(scratch, tmp_path)
    site = scratch.site(env)
    raw = ns.request(ns.bank_design(), 's7.exponential')

    async def scenario() -> None:
        from eeglayoutlab.jobs.design import DesignJobs

        jobs = DesignJobs(str(ROOT), python, timeout_ms=300000)
        submitted = await jobs.submit(raw)
        while jobs.active is not None:
            await asyncio.sleep(0.05)
        job = jobs.jobs[submitted['job']['id']]
        assert job.status == 'completed', job.message
        assert (await jobs.lookup(raw))['hit'] is True
        ns.disable(python)
        for call in (jobs.lookup, jobs.submit):
            with pytest.raises(extensions.SelectionError) as refused:
                await call(raw)
            assert refused.value.reason == 'disabled'
        enable_directly(python, [ns.DISTRIBUTION])
        assert (await jobs.lookup(raw))['hit'] is True  # the same code, enabled again: its record
        _remove(site, f'{ns.MODULE}.py', f'{ns.DISTRIBUTION.replace("-", "_")}-{ns.VERSION}.dist-info')
        for call in (jobs.lookup, jobs.submit):
            with pytest.raises(extensions.SelectionError) as refused:
                await call(raw)
            assert refused.value.reason == 'missing'
        assert ns.stored(job.key) is not None  # the record is there, and never served

    asyncio.run(scenario())
