"""The freshness of a selected plugin, against a warm service (plan 0006, slice 7; design 0006, section 5).

A warm ``DesignJobs`` computes a request with a noise plugin; then, in each of three windows, one change of the
plugin is made:

- between a reading of the catalog and a lookup: the lookup and the submission form another key (the selection
  reads the identity again), the old record is never a hit, and the new record holds what the new code computed;
- between the lookup (and the submission, which formed the key) and the worker's load: the worker finds the code
  is not the one keyed (``changed``), the job fails, no record is written under either key;
- between the load and the publication (the plugin waits in ``covariance`` while the change is made): the worker
  reads the identity again after its last call, or the service before it publishes (``_confirm``), and no record is
  written under either key.

The changes (``EDITS``): an edit of the module of the same size, its modification time restored (a size-and-time
check would miss it); that edit with a stale ``.pyc`` of the old source planted where Python's own check would take
it (its header names the new source's time and size); an added module the plugin imports when it is there; the entry
point retargeted to another class; and the version of a dependency. The Python interface reads the files of the
entry it loaded again after each call (``test_the_python_interface_hashes_what_it_loaded_after_each_call``). A module
imported after the load is checked as it is read (``test_an_edit_undone_before_the_last_hashing_is_seen_at_the_import``),
and the declaration of the loaded class against the entry's digest of it (``declaration_sha256``).

The plugins are installed in scratch environments only.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
from pathlib import Path
import re
import sys

import pytest

from eeglayoutlab.jobs import extensions, worker as worker_module
from eeglayoutlab.jobs.design import DesignJobs
from eeglayoutlab.jobs.kinds import design_evaluation_adapter

from plugins import noise_support as ns
from plugins.probe_support import ROOT, Scratch, distribution

EDITS = ('same_size', 'stale_pyc', 'added_module', 'retarget', 'dependency')
KEY = 'noise_models:s7.fresh'


def source(started: Path, gate: Path) -> str:
    """``ns.SOURCE`` with the classes of these tests: ``Fresh`` says in ``describe()`` its mark, the modules it found
    and its class; ``Waits`` waits in ``covariance`` until ``gate`` is there, after writing ``started``."""
    extra = ''.join(f'''
try:
    import s7extra{n}
except ImportError:
    s7extra{n} = None
''' for n in (1, 2, 3))
    classes = ''.join(f'''

class Fresh{suffix}(Exponential):
    def describe(self):
        return {{'mark': MARK, 'cls': type(self).__name__,
                 'extra': [n for n, found in ((1, s7extra1), (2, s7extra2), (3, s7extra3)) if found]}}


class Waits{suffix}(Fresh{suffix}):
    def covariance(self, scene):
        open({str(started)!r}, 'w').close()
        while not os.path.exists({str(gate)!r}):
            time.sleep(0.02)
        return super().covariance(scene)
''' for suffix in ('', '1', '2', '3'))
    head = 'import os\nimport time\n\nimport s7dep\n' + extra + "\nMARK = 'v0'\n"
    return ns.SOURCE.replace('import random\n', 'import random\n' + head, 1) + classes


class Plugin:
    """The scratch environment with ``s7-noise`` (``s7.fresh``, ``s7.waits``) and its dependency ``s7-dep``, and
    the changes of ``EDITS``, each applied as its ``n``-th."""

    def __init__(self, scratch: Scratch, root: Path):
        self.started, self.gate = root / 'started', root / 'gate'

        def dependency(site: Path) -> None:
            distribution(site, 's7-dep', '1.0', files={'s7dep.py': 'VALUE = 1\n'})

        self.env, self.python = ns.install(scratch, root, source=source(self.started, self.gate),
                                           entries={'s7.fresh': 'Fresh', 's7.waits': 'Waits'},
                                           requires=('s7-dep',), before=dependency)
        self.site = scratch.site(self.env)
        self.module = self.site / f'{ns.MODULE}.py'
        self.info = self.site / f'{ns.DISTRIBUTION.replace("-", "_")}-{ns.VERSION}.dist-info'
        self.mark = 0

    def apply(self, edit: str, n: int) -> None:
        getattr(self, edit)(n)

    def same_size(self, n: int) -> None:
        held = self.module.stat()
        text = self.module.read_text(encoding='utf-8')
        new = text.replace(f"MARK = 'v{self.mark}'", f"MARK = 'v{n}'", 1)
        assert new != text and len(new) == len(text)
        self.module.write_text(new, encoding='utf-8')
        os.utime(self.module, ns=(held.st_atime_ns, held.st_mtime_ns))
        assert self.module.stat().st_size == held.st_size and self.module.stat().st_mtime_ns == held.st_mtime_ns
        self.mark = n

    def stale_pyc(self, n: int) -> None:
        """The same-size edit, with the bytecode of the old source where Python looks for it, its header naming the
        new source's time and size (what an import that trusts the header would run)."""
        old = self.module.read_bytes()
        self.same_size(n)
        held = self.module.stat()
        code = compile(old, str(self.module), 'exec')
        data = importlib._bootstrap_external._code_to_timestamp_pyc(code, int(held.st_mtime), held.st_size)
        target = Path(importlib.util.cache_from_source(str(self.module)))
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)

    def added_module(self, n: int) -> None:
        (self.site / f's7extra{n}.py').write_text(f'VALUE = {n}\n', encoding='utf-8')
        with (self.info / 'RECORD').open('a', encoding='utf-8') as stream:
            stream.write(f's7extra{n}.py,,\n')

    def retarget(self, n: int) -> None:
        points = self.info / 'entry_points.txt'
        text = points.read_text(encoding='utf-8')
        new = re.sub(r's7noise:(Fresh|Waits)\d?\n', lambda match: f's7noise:{match[1]}{n}\n', text)
        assert new != text
        points.write_text(new, encoding='utf-8')

    def dependency(self, n: int) -> None:
        metadata = self.site / 's7_dep-1.0.dist-info/METADATA'
        text = metadata.read_text(encoding='utf-8')
        new = re.sub(r'Version: 1\.\d+', f'Version: 1.{n}', text)
        assert new != text
        metadata.write_text(new, encoding='utf-8')


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    return Scratch(tmp_path)


def _describe(result: dict, key: str = KEY) -> dict:
    return result['provenance']['extensions'][key]['describe']


async def _until_idle(jobs: DesignJobs) -> None:
    while jobs.active is not None:
        await asyncio.sleep(0.05)


@ns.REAL_BANK
@pytest.mark.parametrize('edit', EDITS)
def test_a_change_of_the_plugin_gives_another_key_or_no_record(scratch, tmp_path, monkeypatch, edit):
    plugin = Plugin(scratch, tmp_path)
    design = ns.bank_design()
    first = ns.request(design, 's7.fresh')
    pending: list = []
    original = worker_module._spawn

    async def spawn(*arguments):
        # The window between the key the submission formed and the worker's load: the change, then the worker.
        while pending:
            pending.pop()()
        return await original(*arguments)

    monkeypatch.setattr(worker_module, '_spawn', spawn)

    async def scenario() -> None:
        jobs = DesignJobs(str(ROOT), plugin.python, timeout_ms=300000)
        prepare = design_evaluation_adapter(jobs).prepare

        async def run(raw: dict):
            submitted = await jobs.submit(await prepare(raw))
            await _until_idle(jobs)
            return jobs.jobs[submitted['job']['id']]

        async def key(raw: dict) -> str:
            return (await prepare(raw))['key']

        job = await run(first)
        assert job.status == 'completed', job.message
        held = job.key
        assert (await jobs.lookup(first))['hit'] is True
        assert _describe(job.result) == {'mark': 'v0', 'cls': 'Fresh', 'extra': []}

        # 1. Between a reading of the catalog and the lookup. The catalog's entry, which the worker is given, holds the
        # declaration's digest the record names (the review of slice 7).
        catalog = extensions.environment_catalog(str(ROOT), plugin.python)
        (item,) = [entry for entry in catalog['entries'] if entry['name'] == 's7.fresh']
        assert item['entry'] == job.result['provenance']['extensions'][KEY]['entry']
        assert len(item['entry']['declaration_sha256']) == 64
        plugin.apply(edit, 1)
        assert (await jobs.lookup(first))['hit'] is False
        changed = await key(first)
        assert changed != held
        job = await run(first)
        assert job.status == 'completed' and job.key == changed and not job.cached, job.message
        assert ns.stored(changed)['result'] == job.result
        expected = {'mark': f'v{plugin.mark}', 'cls': 'Fresh1' if edit == 'retarget' else 'Fresh',
                    'extra': [1] if edit == 'added_module' else []}
        assert _describe(job.result) == expected  # the new code ran, never a stale .pyc of the old

        # 2. Between the lookup (and the key of the submission) and the worker's load.
        second = ns.request(design, 's7.fresh', seed=43)
        assert (await jobs.lookup(second))['hit'] is False
        keyed = await key(second)
        pending.append(lambda: plugin.apply(edit, 2))
        job = await run(second)
        assert job.key == keyed and job.status == 'failed', job.message
        assert '原因 changed' in job.message, job.message  # the worker's check, before the service's
        assert ns.stored(keyed) is None and ns.stored(await key(second)) is None

        # 3. Between the load and the publication.
        third = ns.request(design, 's7.waits', seed=44)
        submitted = await jobs.submit(await prepare(third))
        while not plugin.started.exists():
            assert jobs.active is not None, jobs.jobs[submitted['job']['id']].message
            await asyncio.sleep(0.05)
        plugin.apply(edit, 3)
        plugin.gate.write_text('', encoding='utf-8')
        await _until_idle(jobs)
        job = jobs.jobs[submitted['job']['id']]
        assert job.status == 'failed', job.message
        assert '原因 changed' in job.message, job.message  # the worker's check, before the service's
        assert ns.stored(job.key) is None and ns.stored(await key(third)) is None
        # The first record is still there, and is not what the current code's key names.
        assert ns.stored(held) is not None and await key(first) != held

    asyncio.run(scenario())


@ns.REAL_BANK
def test_the_python_interface_hashes_what_it_loaded_after_each_call(scratch, tmp_path):
    """The Python interface loads a plugin once in its process; after each call it reads the files of the entry it
    loaded again (code and resources): an edit on disk since the load fails the next call (``changed``, the review
    of slice 7, C), however the process imports, and a new process loads the code as it is now."""
    plugin = Plugin(scratch, tmp_path)
    raw = ns.request(ns.bank_design(), 's7.fresh')
    first, second = ns.api(plugin.python, [ns.api_keywords(raw)] * 2,
                           edit_after_first=[str(plugin.module), "MARK = 'v0'", "MARK = 'v9'"])
    assert 'v9' in plugin.module.read_text(encoding='utf-8')
    assert 'value' in first and _describe(first['value'])['mark'] == 'v0', first
    assert (second.get('error'), second.get('reason')) == ('PluginRunError', 'changed'), second
    assert str(tmp_path) not in second['message']
    # A new process loads the code as it is now: another identity.
    (third,) = ns.api(plugin.python, [ns.api_keywords(raw)])
    assert _describe(third['value'])['mark'] == 'v9'
    assert third['value']['provenance']['extensions'][KEY]['identity_sha256'] != \
        first['value']['provenance']['extensions'][KEY]['identity_sha256']
    assert sys.executable != plugin.python


SELF_EDITING = r'''
"""A plugin that edits its own helper module before importing it, and puts the bytes back before the end."""
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


class SelfEditing:
    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Self-editing', 'zh-CN': '自改'}
    description = {'en': 'Edits its helper.', 'zh-CN': '改写辅助模块。'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    capabilities = {}
    calibration = 'changes_power'

    def __init__(self, options):
        pass

    def covariance(self, scene):
        path = os.path.join(HERE, 's7help.py')
        held = open(path, 'rb').read()
        with open(path, 'wb') as stream:
            stream.write(held.replace(b'SCALE = 1.0', b'SCALE = 3.0'))
        try:
            import s7help
        finally:
            with open(path, 'wb') as stream:
                stream.write(held)
        return scene.variance_v2 * s7help.SCALE * np.eye(len(scene.xyz_mm))

    def describe(self):
        import s7help
        return {'scale': s7help.SCALE}
'''


@ns.REAL_BANK
def test_an_edit_undone_before_the_last_hashing_is_seen_at_the_import(scratch, tmp_path):
    """A module of the entry imported after the load is read once, checked against its digest and compiled as read:
    an edit made after the first hashing and undone before the last (here by the plugin itself, between its own
    reading of the bytes and its import) fails the job with ``changed`` and leaves no record (the review of slice 7,
    D). The edit is one byte of the same size: no check of times or sizes would see it."""
    env = scratch.environment('env', tmp_path)
    site = scratch.site(env)
    distribution(site, 's7-self', '0.1.0', files={'s7self.py': SELF_EDITING, 's7help.py': 'SCALE = 1.0\n'},
                 points={'noise_models': {'s7.self_editing': 's7self:SelfEditing'}})
    interpreter = ns.env_python(env)
    ns.enable_directly(interpreter, ['s7-self'])
    job, _ = ns.service(interpreter, ns.request(ns.bank_design(), 's7.self_editing'))
    assert job.status == 'failed' and '原因 changed' in job.message, job.message
    assert ns.stored(job.key) is None
    assert (site / 's7help.py').read_text(encoding='utf-8') == 'SCALE = 1.0\n'


DECLARED = r'''
"""A plugin whose label is read from a file outside its distribution, so its declaration is not decided by its code."""
import numpy as np

with open(LABEL_FILE, encoding='utf-8') as stream:
    LABEL = stream.read()


class Declared:
    api = '>=1.0.0,<2.0.0'
    label = {'en': LABEL, 'zh-CN': LABEL}
    description = {'en': 'A label from a file.', 'zh-CN': '来自文件的标签。'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    capabilities = {}
    calibration = 'marginal'

    def __init__(self, options):
        pass

    def covariance(self, scene):
        type(self).label = {'en': 'changed by a call', 'zh-CN': 'changed by a call'}
        return scene.variance_v2 * np.eye(len(scene.xyz_mm))

    def describe(self):
        return {}
'''


def declared(scratch: Scratch, root: Path) -> tuple[str, Path]:
    """An environment with ``s7.declared`` enabled; ``(interpreter, its label file)``."""
    label = root / 'label.txt'
    label.write_text('first', encoding='utf-8')
    env = scratch.environment('env', root)
    distribution(scratch.site(env), 's7-declared', '0.1.0',
                 files={'s7declared.py': DECLARED.replace('LABEL_FILE', repr(str(label)))},
                 points={'noise_models': {'s7.declared': 's7declared:Declared'}})
    interpreter = ns.env_python(env)
    ns.enable_directly(interpreter, ['s7-declared'])
    return interpreter, label


@ns.REAL_BANK
def test_a_declaration_changed_since_the_probe_fails_the_job(scratch, tmp_path):
    """The worker reads the declaration of the class it loaded and compares its digest with the entry's
    (``declaration_sha256``) before anything is computed: a label read from elsewhere that changed after the probe
    read it fails the job with ``changed``, and no record is written (the review of slice 7, decision 2). The catalog
    keeps the probe's answer while its witness holds, so the key is the one of the first label."""
    interpreter, label = declared(scratch, tmp_path)

    async def scenario():
        jobs = DesignJobs(str(ROOT), interpreter, timeout_ms=300000)
        prepared = await design_evaluation_adapter(jobs).prepare(ns.request(ns.bank_design(), 's7.declared'))
        assert prepared['ctx']['identity']['extensions']['noise_models:s7.declared']['declaration_sha256']
        label.write_text('second', encoding='utf-8')
        submitted = await jobs.submit(prepared)
        await _until_idle(jobs)
        return jobs.jobs[submitted['job']['id']]

    job = asyncio.run(scenario())
    assert job.status == 'failed' and '原因 changed' in job.message, job.message
    assert ns.stored(job.key) is None


@ns.REAL_BANK
def test_the_python_interface_compares_the_declaration_at_each_call(scratch, tmp_path):
    """The Python interface compares the declaration of the class it loaded with the one it formed the entry from, at
    each call: a call that changed its class's declaration fails the next one with ``changed``, the reason the
    service and the command line give."""
    interpreter, _ = declared(scratch, tmp_path)
    raw = ns.request(ns.bank_design(), 's7.declared')
    first, second = ns.api(interpreter, [ns.api_keywords(raw)] * 2)
    assert 'value' in first, first
    assert (second.get('error'), second.get('reason')) == ('PluginRunError', 'changed'), second
