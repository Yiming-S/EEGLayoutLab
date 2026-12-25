"""Personal heads (plan 0005 slice 14): the build service ``server.personal_heads`` with stubbed steps, the upload
check and the requirements of ``jobs.personal_heads``.

``STUB`` stands in for the builder and the table builder. The two are workers of the scientific root since phase 4,
slice 7 (``eeglayoutlab.workers.build_head_package`` and ``build_scalp_node_table``), so the bench plants the stub
as those two modules of its root (``worker_files.plant``) and the service starts them with its own commands, as
modules with the root's ``src`` first on the import path (``jobs.launch``); a test of the ``commands`` option gives
one of them as a script instead. The stub reads the scenario in ``scenario.json`` (the folder is written into it
when it is planted), appends each call (mode, argv, pid, working folder, and how it was started: its module, its
file, the head of the import path and the start's environment) to ``calls.jsonl``, emits the JSON lines of the real
builders (the table's shard lines with their ``[worker N] `` prefix), writes charm's log markers, and on request
waits for a file, holds (sleeping, with a sleeping grandchild in its process group, optionally ignoring ``SIGTERM``)
or fails with the real builders' last stderr line. At the package and table steps it writes a synthetic package and
table into P that ``design_heads.heads`` lists and ``head_measurements`` measures. The services run on their own
event loop (``asyncio.run``) and are asked through ``PersonalHeadService.handle``; the routes and the lifespan are
checked through the application at the end.
"""
from __future__ import annotations

import asyncio
import dataclasses
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import struct
import subprocess
import sys
import time
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from eeglayoutlab.jobs import launch
from eeglayoutlab.jobs import personal_heads as ph
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server import personal_heads as service_module
from eeglayoutlab.server.app import create_app
from eeglayoutlab.server.personal_heads import PersonalHeadService

import worker_files

from .compute_support import compute_root
from .service_support import loopback_client, service_config

PREFIX = '/api/personal-heads'
BOOT = 'boot-test'
SETTLE = 30.0

STUB = r'''import hashlib
import io
import json
import math
import os
import signal
import subprocess
import sys
import time

SCENARIO, MODE, ARGS = __SCENARIO__, __MODE__, sys.argv[1:]
HERE = os.path.dirname(SCENARIO)
STARTED_AS = {'module': __spec__.name if __spec__ is not None else None, 'file': __file__, 'first': sys.path[0],
              'package': getattr(sys.modules.get('eeglayoutlab'), '__file__', None),
              'env': {name: os.environ.get(name) for name in ('PYTHONPATH', 'PYTHONSAFEPATH',
                                                              'PYTHONDONTWRITEBYTECODE', 'PYTHONUNBUFFERED')}}
# A stub never outlives a failed test by long: waits and holds end after LIFETIME seconds.
LIFETIME = 300
STARTED = time.monotonic()


def load():
    with open(SCENARIO, encoding='utf-8') as handle:
        return json.load(handle)


def emit(**values):
    sys.stdout.write(json.dumps(values) + '\n')
    sys.stdout.flush()


def option(name):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else None


def note(entry):
    with open(os.path.join(HERE, 'calls.jsonl'), 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(entry) + '\n')


def wait(name):
    path = os.path.join(HERE, name)
    while not os.path.exists(path):
        if time.monotonic() - STARTED > LIFETIME:
            sys.exit(97)
        time.sleep(0.02)


def hold(step):
    if step.get('ignore_term'):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    child = subprocess.Popen([sys.executable, '-c', 'import time\nfor _ in range(%d): time.sleep(1)' % LIFETIME])
    # The tests read the file as soon as it exists: rename it into place only once it holds the whole pid.
    with open(os.path.join(HERE, 'grandchild.pid.tmp'), 'w') as handle:
        handle.write(str(child.pid))
    os.replace(os.path.join(HERE, 'grandchild.pid.tmp'), os.path.join(HERE, 'grandchild.pid'))
    emit(stage='holding', grandchild=child.pid)
    while time.monotonic() - STARTED < LIFETIME:
        time.sleep(0.05)
    sys.exit(97)


def fail(text, code=1):
    sys.stderr.write('Traceback (most recent call last):\n  File "x", line 1\n' if 'QA failed' in text else '')
    sys.stderr.write(text + '\n')
    sys.stderr.flush()
    sys.exit(code)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = data if isinstance(data, bytes) else json.dumps(data).encode()
    with open(path, 'wb') as handle:
        handle.write(data)
    return data


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package(root, head, forceqform):
    import numpy
    base = os.path.join(root, 'results', 'v2', 'heads', head)
    xyz = numpy.array([[90 * math.cos(2 * math.pi * i / 64), 70 * math.sin(2 * math.pi * i / 64), 0.5 * i]
                       for i in range(64)])
    buffer = io.BytesIO()
    numpy.savez(buffer, reference_xyz_mm=xyz)
    mapping = write(os.path.join(base, 'mapping.npz'), buffer.getvalue())
    for name in ('scalp.npz', 'admissibility.npz', 'sources.npz'):
        write(os.path.join(base, name), name.encode())
    write(os.path.join(base, 'package.json'), {
        'head_id': head, 'dataset': {'name': option('--dataset'), 'subject': option('--subject')},
        'files': {'mapping.npz': sha(mapping)}, 'admission': {'eligible_vertices': 30, 'vertices': 32},
        'mapping': {'reference_minimum_spacing_mm': 24.5, 'reference_projection_mm': {'maximum': 2.5},
                    'same_subject_as_ernie': False},
        'source_qa': {'fallback_distance_mm': {'maximum': 1.25}}, 'simnibs': '4.6.0',
        'gauge_node_one_based': 1234, 'inputs': {'charm_forceqform': True} if forceqform else {}})


def table(root, head, corrupt):
    base = os.path.join(root, 'results', 'v2', 'heads', head)
    tid = 'a' * 64
    manifest = write(os.path.join(base, 'table', tid, 'manifest.json'), {'rows': {'shape': [30, 4352]}})
    write(os.path.join(base, 'table', tid, 'index.npz'), b'index')
    write(os.path.join(base, 'table', tid, 'rows.npy'), b'rows')
    write(os.path.join(base, 'table.json'), {
        'manifest_path': 'results/v2/heads/%s/table/%s/manifest.json' % (head, tid),
        'manifest_sha256': '0' * 64 if corrupt else sha(manifest), 'schema': 'scalp-node-superposition/1',
        'table_id': tid})


cfg = load()
execute = '--execute' in ARGS
note({'mode': MODE, 'args': ARGS, 'pid': os.getpid(), 'cwd': os.getcwd(), **STARTED_AS})
if MODE == 'builder' and not execute:
    step = cfg.get('check', {})
    emit(stage='plan', head_id=option('--head-id'), execute=False)
    if step.get('hold'):
        hold(step)
    if 'exit' in step:
        fail(step.get('stderr', 'check failed'), step['exit'])
    rows = step.get('scans')
    if rows is None:
        rows = [{'role': role, 'shape': [64, 64, 64], 'zooms_mm': [2.0, 2.0, 2.0], 'datatype': 'int16',
                 'qform_code': 1, 'sform_code': 1, 'qform_sform_max_abs_difference': 0.0, 'allclose': True}
                for role in ('t1', 't2') if option('--' + role)]
    emit(stage='scans', scans=rows)
    sys.exit(0)
if MODE == 'builder':
    step = cfg.get('package', {})
    root, head = option('--package-root'), option('--head-id')
    charm = os.path.join(root, 'charm')
    os.makedirs(charm, exist_ok=True)
    emit(stage='plan', head_id=head, execute=True)
    if step.get('adopted'):
        emit(stage='charm_adopted', m2m=os.path.join(charm, 'm2m_' + head))
    else:
        emit(stage='charm_start', action='run', command=['charm'], cwd=charm)
        with open(os.path.join(charm, 'charm.log'), 'w') as log:
            for marker in step.get('markers', []):
                log.write('[' + str(time.time()) + '] ' + marker + '\n')
                log.flush()
    if step.get('wait'):
        wait(step['wait'])
    if step.get('hold'):
        hold(step)
    if 'charm_exit' in step:
        fail('charm failed with exit code %d; see %s' % (step['charm_exit'], os.path.join(charm, 'charm.log')))
    for stage in ('inputs', 'scalp', 'admissibility_start', 'admissibility', 'sources_start', 'source_qa_start',
                  'source_qa', 'mapping_start'):
        emit(stage=stage)
    if 'fail' in step:
        fail(step['fail'])
    package(root, head, '--charm-forceqform' in ARGS)
    emit(stage='published', head_id=head, package_sha256='x')
    sys.exit(0)
step = cfg.get('table', {})
root, head = option('--repository-root'), option('--head')
emit(stage='plan', vertices=30, output=root)
staging = os.path.join(root, 'results', 'v2', 'heads', head, 'table', '.staging-x')
if 'nodes' in step:  # a node-load build: one load per table node
    emit(stage='start', vertices=30, jobs=3, method='node-loads', staging=staging)
    lines = [['nodes', *line] for line in step['nodes']]
else:  # the reciprocal build the service asks for: one solve per source
    emit(stage='start', vertices=30, jobs=3, method=option('--method'), sources=4352, staging=staging)
    lines = [['sources', *line] for line in step.get('sources', [[0, 1456, 1456], [1, 1456, 1456], [2, 1440, 1440]])]
for stage, shard, completed, total in lines:
    sys.stdout.write('[worker %d] ' % shard + json.dumps({'shard': shard, 'stage': stage, 'completed': completed,
                                                         'total': total}) + '\n')
    sys.stdout.flush()
if step.get('wait'):
    wait(step['wait'])
if step.get('hold'):
    hold(step)
if 'exit' in step:
    fail(step.get('stderr', 'Workers failed: [1]; staging kept for inspection at ' + root), step['exit'])
table(root, head, step.get('corrupt', False))
emit(stage='published', table_id='a' * 64)
'''

OK_ROWS = [{'id': name, 'ok': True} for name in ('platform', 'rosetta', 'runtime', 'ernie', 'paths')] + [
    {'id': 'memory', 'ok': True, 'value': 64.0}, {'id': 'disk', 'ok': True, 'value': 100.0}]


class FakeRequirements:
    """Requirement rows that all pass unless ``refusal`` names a failing row."""

    def __init__(self) -> None:
        self.refusal: Optional[dict] = None
        self.calls = 0

    def rows(self, cache_only: bool = False) -> list[dict]:
        self.calls += 1
        rows = [dict(row) for row in OK_ROWS]
        if self.refusal is not None:
            rows = [self.refusal if row['id'] == self.refusal['id'] else row for row in rows]
        if cache_only:
            rows.append({'id': 'service', 'ok': False, 'message': ph.R7})
        return rows


MODULES = {'builder': 'eeglayoutlab.workers.build_head_package', 'table': 'eeglayoutlab.workers.build_scalp_node_table'}


def stand_in(scenario: Path, mode: str) -> str:
    """The stub as the stand-in for the command ``mode`` (``builder`` or ``table``), reading ``scenario``."""
    return STUB.replace('__SCENARIO__', repr(str(scenario))).replace('__MODE__', repr(mode))


def module_environment(root: Path) -> dict:
    """What a step's process has of the four variables when the service starts the root's worker: the root's ``src``
    first on the import path, before anything this process inherited; the working folder off it; no bytecode;
    unbuffered output."""
    inherited = os.environ.get('PYTHONPATH')
    return {'PYTHONPATH': os.pathsep.join([str(root / 'src'), *([inherited] if inherited else [])]),
            'PYTHONSAFEPATH': '1', 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1'}


class Bench:
    """A root with the stub as its two builders, a workspace and the stub's scenario."""

    def __init__(self, tmp_path: Path, scenario: Optional[dict] = None):
        self.base = tmp_path
        self.root = tmp_path / 'root'
        self.root.mkdir(exist_ok=True)
        self.workspace = tmp_path / 'workspace'
        # The stub's folder: its scenario, the calls it notes and the files its waits and holds use.
        self.stub = tmp_path / 'stub' / 'stub.py'
        self.stub.parent.mkdir(exist_ok=True)
        self.scenario_path = self.stub.parent / 'scenario.json'
        # The root's two builders, where the service names them: modules of the root's own package.
        assert service_module.SCRIPTS == {'builder': 'src/eeglayoutlab/workers/build_head_package.py',
                                          'table': 'src/eeglayoutlab/workers/build_scalp_node_table.py'}
        for mode, script in service_module.SCRIPTS.items():
            assert launch.module(script) == MODULES[mode]
            worker_files.plant(self.root, script, stand_in(self.scenario_path, mode))
        self.set(scenario or {})
        self.requirements = FakeRequirements()
        self.lock = tmp_path / 'data' / 'head-build.lock'

    def set(self, scenario: dict) -> None:
        self.scenario_path.write_text(json.dumps(scenario), encoding='utf-8')

    def touch(self, name: str) -> None:
        (self.stub.parent / name).write_text('go', encoding='utf-8')

    def calls(self) -> list[dict]:
        path = self.stub.parent / 'calls.jsonl'
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]

    def grandchild(self) -> int:
        return int((self.stub.parent / 'grandchild.pid').read_text())

    def options(self, **extra: Any) -> dict:
        # No ``commands``: the service starts the root's two workers with its own.
        return {'requirements': self.requirements,
                'lock_path': str(self.lock), 'poll_seconds': 0.02, 'write_seconds': 0.0, 'grace_seconds': 0.5,
                'boot_id': lambda: BOOT, **extra}

    def service(self, **extra: Any) -> PersonalHeadService:
        return PersonalHeadService(str(self.root), sys.executable, str(self.workspace), **self.options(**extra))

    def folder(self, id: str) -> Path:
        return Path(os.path.realpath(self.workspace)) / 'heads' / id

    def record(self, id: str) -> dict:
        return json.loads((self.folder(id) / 'head.json').read_text(encoding='utf-8'))


def run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


async def call(service: PersonalHeadService, method: str, path: str, body: Any = None, *,
               content_type: Optional[str] = 'application/json', headers: Optional[dict] = None,
               query: bool = False) -> tuple[int, Any]:
    if isinstance(body, bytes):
        data = body
    elif body is None:
        data = b''
    else:
        data = jsjson.stringify(body).encode('utf-8')

    async def stream():
        if data:
            yield data

    status, raw = await service.handle(method, path, query=query, content_type=content_type, body=stream(),
                                       headers=headers or {})
    return status, jsjson.parse(raw.decode('utf-8'))


async def create(service: PersonalHeadService, label: str = 'Subject A') -> str:
    status, body = await call(service, 'POST', PREFIX, {'label': label})
    assert status == 201, body
    return body['head']['id']


async def put_scan(service: PersonalHeadService, id: str, role: str, data: bytes, name: str = 'scan.nii.gz',
                   **headers: str) -> tuple[int, Any]:
    return await call(service, 'PUT', f'{PREFIX}/{id}/scans/{role}', data, content_type='application/octet-stream',
                      headers={'content-length': str(len(data)), 'x-eeg-file-name': name, **headers})


async def draft(service: PersonalHeadService, t2: bool = False) -> str:
    id = await create(service)
    status, body = await put_scan(service, id, 't1', gzip.compress(nifti1()), 'sub%20T1.nii.gz')
    assert status == 200, body
    if t2:
        status, body = await put_scan(service, id, 't2', nifti1(), 'T2.nii')
        assert status == 200, body
    return id


async def head(service: PersonalHeadService, id: str) -> dict:
    status, body = await call(service, 'GET', f'{PREFIX}/{id}')
    assert status == 200, body
    return body


async def settle(service: PersonalHeadService, id: str, statuses: tuple[str, ...], samples: Optional[list] = None,
                 condition: Any = None, limit: float = SETTLE) -> dict:
    deadline = time.monotonic() + limit
    while True:
        body = await head(service, id)
        if samples is not None:
            samples.append(body['head'])
        if body['head']['status'] in statuses and (condition is None or condition(body['head'])):
            return body
        if time.monotonic() > deadline:
            raise AssertionError(f'the head did not reach {statuses}: {body}')
        await asyncio.sleep(0.01)


async def start(service: PersonalHeadService, id: str, operation: str = 'build') -> tuple[int, Any]:
    return await call(service, 'POST', f'{PREFIX}/{id}/{operation}', {})


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        os.waitpid(pid, os.WNOHANG)  # our own child: reap it
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


async def gone(pid: int, limit: float = 10.0) -> None:
    deadline = time.monotonic() + limit
    while alive(pid):
        if time.monotonic() > deadline:
            raise AssertionError(f'process {pid} is still alive')
        await asyncio.sleep(0.02)


# --- NIfTI headers ------------------------------------------------------------------------------------------------------

def nifti1(shape: tuple = (64, 64, 64), voxel: tuple = (2.0, 2.0, 2.0), datatype: int = 4, bitpix: int = 16,
           units: int = 2, order: str = '<', magic: bytes = b'n+1\0', dims: Optional[tuple] = None,
           short: int = 0) -> bytes:
    header = bytearray(348)
    struct.pack_into(order + 'i', header, 0, 348)
    struct.pack_into(order + '8h', header, 40, *(dims or (3, *shape, 1, 1, 1, 1)))
    struct.pack_into(order + '2h', header, 70, datatype, bitpix)
    struct.pack_into(order + '8f', header, 76, 1.0, *voxel, 1.0, 1.0, 1.0, 1.0)
    struct.pack_into(order + 'f', header, 108, 352.0)
    header[123] = units
    header[344:348] = magic
    voxels = shape[0] * shape[1] * shape[2]
    return bytes(header) + bytes(4) + bytes(max(0, voxels * bitpix // 8 - short))


def nifti2(shape: tuple = (64, 64, 64), voxel: tuple = (2.0, 2.0, 2.0), magic: bytes = b'n+2\0\r\n\x1a\n') -> bytes:
    header = bytearray(540)
    struct.pack_into('<i', header, 0, 540)
    header[4:12] = magic
    struct.pack_into('<2h', header, 12, 16, 32)
    struct.pack_into('<8q', header, 16, 3, *shape, 1, 1, 1, 1)
    struct.pack_into('<8d', header, 104, 1.0, *voxel, 1.0, 1.0, 1.0, 1.0)
    struct.pack_into('<q', header, 168, 544)
    struct.pack_into('<i', header, 500, 2)
    return bytes(header) + bytes(4) + bytes(shape[0] * shape[1] * shape[2] * 4)


def inspect(tmp_path: Path, data: bytes, name: str = 'scan.nii', **options: Any) -> dict:
    path = tmp_path / name
    path.write_bytes(data)
    return ph.inspect_scan(str(path), **options)


def refused(tmp_path: Path, data: bytes, **options: Any) -> str:
    with pytest.raises(ph.ScanError) as caught:
        inspect(tmp_path, data, **options)
    return caught.value.message


def test_nifti_check_accepts_single_file_nifti1_and_nifti2_images_gzip_or_not(tmp_path):
    for data in (nifti1(), nifti1(order='>'), nifti2()):
        for compressed in (False, True):
            found = inspect(tmp_path, gzip.compress(data) if compressed else data)
            assert found['gzip'] is compressed and found['shape'] == [64, 64, 64]
            assert found['voxel_mm'] == [2.0, 2.0, 2.0]
    assert inspect(tmp_path, nifti2())['format'] == 'nifti2'
    assert inspect(tmp_path, nifti1(order='>'))['datatype'] == 'int16'
    assert inspect(tmp_path, nifti1(dims=(4, 64, 64, 64, 1, 1, 1, 1)))['shape'] == [64, 64, 64]


def test_nifti_check_refuses_each_rule_with_its_message(tmp_path):
    assert refused(tmp_path, nifti1(magic=b'ni1\0')) == ph.U5
    assert refused(tmp_path, nifti2(magic=b'ni2\0\r\n\x1a\n')) == ph.U5
    assert refused(tmp_path, b'not an image at all' * 40) == ph.U4
    assert refused(tmp_path, nifti1(magic=b'xx1\0')) == ph.U4
    assert refused(tmp_path, nifti1(dims=(2, 64, 64, 1, 1, 1, 1, 1))) == ph.U6.format('64×64')
    assert refused(tmp_path, nifti1(dims=(4, 64, 64, 64, 2, 1, 1, 1))) == ph.U6.format('64×64×64×2')
    assert refused(tmp_path, nifti1(shape=(63, 64, 64))) == ph.U7.format('63×64×64')
    assert refused(tmp_path, nifti1(voxel=(0.25, 2.0, 2.0))) == ph.U8.format('0.25×2×2')
    # IXI014's T2: 256 x 256 x 28 at 0.898 x 0.898 x 4.98 mm (refused for its slice thickness).
    assert refused(tmp_path, nifti1(shape=(256, 256, 28), voxel=(0.8984375, 0.8984375, 4.977778))) == \
        ph.U8.format('0.8984×0.8984×4.978')
    assert refused(tmp_path, nifti1(shape=(64, 64, 64), voxel=(1.40625, 2.0, 2.0))) == ph.U9.format('90×128×128')
    assert refused(tmp_path, nifti1(datatype=32, bitpix=64)) == ph.U10.format(32)
    assert refused(tmp_path, nifti1(datatype=4, bitpix=8)) == ph.U10.format(4)
    assert refused(tmp_path, nifti1(units=1)) == ph.U12
    assert refused(tmp_path, nifti1(short=10)) == ph.U11
    broken = bytearray(gzip.compress(nifti1()))
    broken[-8] ^= 0xff  # the CRC
    assert refused(tmp_path, bytes(broken)) == ph.U11
    assert refused(tmp_path, gzip.compress(nifti1())[:-100]) == ph.U11
    assert refused(tmp_path, gzip.compress(nifti1()), decompressed_limit=100_000) == ph.U14


# --- Records ---------------------------------------------------------------------------------------------------------

def test_ids_records_modes_and_validation(tmp_path):
    bench = Bench(tmp_path)

    async def scenario():
        service = bench.service()
        await service.ready()
        id = await draft(service)
        assert ph.PERSONAL_HEAD_ID.fullmatch(id)
        folder = bench.folder(id)
        for path, mode in ((folder.parent, 0o700), (folder, 0o700), (folder / 'head.json', 0o600),
                           (folder / 'inputs', 0o700), (folder / 'inputs' / 't1.nii.gz', 0o600)):
            assert stat.S_IMODE(path.stat().st_mode) == mode, path
        record = bench.record(id)
        assert ph.validate_record(record, id) == record
        assert ph.read_record(str(folder), id) == record
        assert record['revision'] == 2 and record['scans']['t1']['name'] == 'sub T1.nii.gz'
        for broken in ({**record, 'revision': 0}, {**record, 'status': 'odd'}, {**record, 'extra': 1},
                       {**record, 'label': ' padded '}, {**record, 'id': 'personal-000000000000'},
                       {**record, 'scans': {'t1': {**record['scans']['t1'], 'file': 't2.nii'}, 't2': None}},
                       {**record, 'status': 'ready'}):
            with pytest.raises(ph.Damaged):
                ph.validate_record(broken, id)
        status, body = await call(service, 'GET', f'{PREFIX}/{id}')
        assert status == 200 and 'revision' not in body['head'] and body['log_tail'] is None
        await service.aclose()

    run(scenario())


def test_unreadable_heads_are_listed_refused_and_deletable_and_temporaries_go_at_start(tmp_path):
    bench = Bench(tmp_path)

    async def first():
        service = bench.service()
        id = await create(service)
        await service.aclose()
        return id

    id = run(first())
    heads = Path(os.path.realpath(bench.workspace)) / 'heads'
    damaged = heads / 'personal-0123456789ab'
    damaged.mkdir(mode=0o700)
    (damaged / 'head.json').write_text('{"not": "a record"}', encoding='utf-8')
    (heads / 'personal-aaaaaaaaaaaa').mkdir(mode=0o700)  # no record at all
    (heads / 'notes').mkdir()  # not a head: ignored
    (bench.folder(id) / 'head.json.0f3c2d4e-1a2b-4c3d-8e9f-0a1b2c3d4e5f.tmp').write_text('x')
    (bench.folder(id) / 'inputs').mkdir(mode=0o700)
    (bench.folder(id) / 'inputs' / '.upload-0f3c2d4e-1a2b-4c3d-8e9f-0a1b2c3d4e5f.tmp').write_text('x')
    deleted = heads / f'.deleted-{id}-0f3c2d4e-1a2b-4c3d-8e9f-0a1b2c3d4e5f'
    (deleted / 'inputs').mkdir(parents=True)

    async def second():
        service = bench.service()
        await service.ready()
        status, body = await call(service, 'GET', PREFIX)
        assert status == 200
        assert body['schema'] == 'eeglayoutlab-personal-heads/1' and body['active'] is None
        assert body['requirements'] == OK_ROWS
        listed = {head['id']: head['status'] for head in body['heads']}
        assert listed == {id: 'draft', 'personal-0123456789ab': 'unreadable', 'personal-aaaaaaaaaaaa': 'unreadable'}
        assert body['heads'][0]['id'] == id  # readable heads first, newest first
        assert await call(service, 'GET', f'{PREFIX}/personal-0123456789ab') == (
            409, {'error': service_module.S4, 'code': 'compute_busy'})
        assert await call(service, 'DELETE', f'{PREFIX}/personal-0123456789ab') == (
            200, {'deleted': 'personal-0123456789ab'})
        await service.aclose()
        deadline = time.monotonic() + 10
        while deleted.exists() or any(p.name.startswith('.deleted-') for p in heads.iterdir()):
            assert time.monotonic() < deadline
            await asyncio.sleep(0.02)

    run(second())
    assert sorted(p.name for p in bench.folder(id).iterdir()) == ['head.json', 'inputs']
    assert list((bench.folder(id) / 'inputs').iterdir()) == []
    assert not damaged.exists()


# --- Upload ---------------------------------------------------------------------------------------------------------

def test_upload_transport_and_scan_replacement(tmp_path):
    bench = Bench(tmp_path)

    async def scenario():
        service = bench.service()
        id = await create(service)
        url = f'{PREFIX}/{id}/scans/t1'
        image = nifti1()
        assert await call(service, 'PUT', url, image, content_type='application/json',
                          headers={'content-length': str(len(image))}) == (
            415, {'error': service_module.U1, 'code': 'unsupported_media_type'})
        assert await call(service, 'PUT', url, image, content_type='application/octet-stream') == (
            400, {'error': service_module.U2, 'code': 'invalid_request'})
        assert await call(service, 'PUT', url, image, content_type='application/octet-stream',
                          headers={'content-length': str(2 ** 30 + 1)}) == (
            413, {'error': service_module.U3, 'code': 'request_too_large'})
        assert not (bench.folder(id) / 'inputs').exists()  # nothing written
        for declared in (len(image) + 1, len(image) - 1):
            assert await call(service, 'PUT', url, image, content_type='application/octet-stream',
                              headers={'content-length': str(declared)}) == (
                400, {'error': service_module.U13, 'code': 'invalid_request'})
        assert await put_scan(service, id, 't1', nifti1(voxel=(4.0, 2.0, 2.0))) == (
            400, {'error': ph.U8.format('4×2×2'), 'code': 'invalid_request'})
        assert list((bench.folder(id) / 'inputs').iterdir()) == []
        status, body = await put_scan(service, id, 't1', gzip.compress(image), 'a.nii.gz')
        assert status == 200 and body['head']['scans']['t1']['file'] == 't1.nii.gz'
        status, body = await put_scan(service, id, 't1', image, 'b.nii')
        scan = body['head']['scans']['t1']
        assert status == 200 and scan == {
            'file': 't1.nii', 'name': 'b.nii', 'bytes': len(image), 'sha256': hashlib.sha256(image).hexdigest(),
            'format': 'nifti1', 'gzip': False, 'shape': [64, 64, 64], 'voxel_mm': [2.0, 2.0, 2.0],
            'datatype': 'int16'}
        assert sorted(p.name for p in (bench.folder(id) / 'inputs').iterdir()) == ['t1.nii']
        status, body = await put_scan(service, id, 't2', gzip.compress(nifti2()), 'T2%2F..%2Fx.nii.gz')
        assert status == 200 and body['head']['scans']['t2']['name'] == 'x.nii.gz'
        status, body = await call(service, 'DELETE', f'{PREFIX}/{id}/scans/t2')
        assert status == 200 and body['head']['scans']['t2'] is None
        assert sorted(p.name for p in (bench.folder(id) / 'inputs').iterdir()) == ['t1.nii']
        assert (await call(service, 'DELETE', f'{PREFIX}/{id}/scans/t1'))[0] == 405
        # A concurrent upload to the same head.
        gate = asyncio.Event()

        async def slow():
            yield image[:1000]
            await gate.wait()
            yield image[1000:]

        first = asyncio.ensure_future(service.handle(
            'PUT', url, query=False, content_type='application/octet-stream', body=slow(),
            headers={'content-length': str(len(image))}))
        await asyncio.sleep(0.05)
        assert await put_scan(service, id, 't1', image) == (409, {'error': service_module.S14,
                                                                  'code': 'compute_busy'})
        assert (await call(service, 'DELETE', f'{PREFIX}/{id}'))[0] == 409
        gate.set()
        assert (await first)[0] == 200
        await service.aclose()

    run(scenario())


# --- Requirements ---------------------------------------------------------------------------------------------------

def requirement_root(path: Path) -> Path:
    mesh = path / 'data/external/simnibs4_examples/m2m_ernie/ernie.msh'
    mesh.parent.mkdir(parents=True)
    mesh.write_bytes(b'ernie mesh')
    (mesh.parent / 'toMNI').mkdir()
    (mesh.parent / 'toMNI/Conform2MNI_nonl.nii.gz').write_bytes(b'warp')
    (path / 'configs').mkdir()
    (path / 'configs/ernie_fem_point_pilot.json').write_text(
        json.dumps({'mesh_sha256': hashlib.sha256(b'ernie mesh').hexdigest()}))
    return worker_files.resources_link(path)  # its configuration is what it holds (phase 4, slice 13)


def probes(**replace: Any) -> ph.Probes:
    values = {'platform': lambda: 'darwin', 'machine': lambda: 'arm64', 'rosetta': lambda: True,
              'memory': lambda: 64 * ph.GIB, 'disk_free': lambda path: 100 * ph.GIB,
              'runtime': lambda root, python: True, 'clock': time.monotonic}
    values.update(replace)
    return ph.Probes(**values)


def test_activity_monitor_memory_formula():
    page = 16384
    assert ph.activity_monitor_available(96 * ph.GIB, page, internal=2_000_000, purgeable=100_000, wired=300_000,
                                         compressor=200_000) == 96 * ph.GIB - (2_000_000 - 100_000 + 300_000
                                                                              + 200_000) * page
    assert ph.available_memory() is None or ph.available_memory() > 0


def test_requirements_refuse_each_with_its_message(tmp_path):
    root = requirement_root(tmp_path / 'root')
    workspace = tmp_path / 'workspace'

    def refusal(probe: ph.Probes, root: Path = root, workspace: Path = workspace) -> Optional[str]:
        rows = ph.Requirements(str(root), sys.executable, str(workspace), probe).rows()
        assert [row['id'] for row in rows] == ['platform', 'rosetta', 'runtime', 'ernie', 'paths', 'memory', 'disk']
        found = ph.first_refusal(rows)
        return found['message'] if found else None

    assert refusal(probes()) is None
    assert refusal(probes(platform=lambda: 'linux')) == ph.R1.format('linux')
    assert refusal(probes(rosetta=lambda: False)) == ph.R2
    assert refusal(probes(machine=lambda: 'x86_64', rosetta=lambda: False)) is None
    assert refusal(probes(runtime=lambda root, python: False)) == ph.R3
    assert refusal(probes(memory=lambda: 40 * ph.GIB)) == ph.R5.format('40.0')
    assert refusal(probes(memory=lambda: None)) == ph.R5B
    assert refusal(probes(disk_free=lambda path: 5 * ph.GIB)) == ph.R6.format('5.0')
    # The values are rounded down: a row just below its bound never shows the bound (47.97 GiB reads 47.9).
    assert refusal(probes(memory=lambda: int(47.97 * ph.GIB))) == ph.R5.format('47.9')
    assert refusal(probes(disk_free=lambda path: int(5.98 * ph.GIB))) == ph.R6.format('5.9')
    rows = ph.Requirements(str(root), sys.executable, str(workspace),
                           probes(memory=lambda: 48 * ph.GIB, disk_free=lambda path: int(230.19 * ph.GIB))).rows()
    assert rows[-2:] == [{'id': 'memory', 'ok': True, 'value': 48.0}, {'id': 'disk', 'ok': True, 'value': 230.1}]
    assert refusal(probes(), workspace=tmp_path / 'my workspace') == ph.R8
    (root / 'data/external/simnibs4_examples/m2m_ernie/ernie.msh').write_bytes(b'another mesh')
    assert refusal(probes()) == ph.R4B
    (root / 'data/external/simnibs4_examples/m2m_ernie/toMNI/Conform2MNI_nonl.nii.gz').unlink()
    assert refusal(probes()) == ph.R4
    rows = ph.Requirements(str(root), sys.executable, str(workspace), probes()).rows(cache_only=True)
    assert rows[-1] == {'id': 'service', 'ok': False, 'message': ph.R7}
    # Rosetta: a pass is remembered 10 minutes, a failure 30 s.
    now, answers = [0.0], []
    probe = probes(clock=lambda: now[0], rosetta=lambda: answers.append(1) or False)
    requirements = ph.Requirements(str(root), sys.executable, str(workspace), probe)
    requirements.rows()
    now[0] = 29
    requirements.rows()
    now[0] = 31
    requirements.rows()
    assert len(answers) == 2


def test_build_is_refused_by_requirements_and_in_cache_only_mode(tmp_path):
    bench = Bench(tmp_path)

    async def scenario():
        service = bench.service()
        id = await draft(service)
        bench.requirements.refusal = {'id': 'memory', 'ok': False, 'value': 40.0, 'message': ph.R5.format('40.0')}
        assert await start(service, id) == (409, {'error': ph.R5.format('40.0'), 'code': 'compute_busy'})
        assert bench.record(id)['status'] == 'draft' and not bench.lock.read_bytes()
        await service.aclose()
        service = bench.service(cache_only=True)
        assert await start(service, id) == (503, {'error': ph.R7, 'code': 'service_unavailable'})
        status, body = await call(service, 'GET', PREFIX)
        assert body['requirements'][-1] == {'id': 'service', 'ok': False, 'message': ph.R7}
        await service.aclose()

    run(scenario())


def test_idle_warm_search_processes_are_not_counted_against_a_build(tmp_path):
    """Batch 2: a radius search's warm process idles up to 2 minutes after the search, and the available memory leaves
    out what it holds. A build retires it (and waits) before it counts; a listing does when the memory row is its only
    failing row and that memory could make it pass, then counts again; otherwise the process stays for the next
    search."""
    bench = Bench(tmp_path)
    state: dict[str, Any] = {'total': 49.0, 'held': 2 * ph.GIB, 'disk': True}
    events: list[str] = []

    class Memory(FakeRequirements):
        def rows(self, cache_only: bool = False) -> list[dict]:
            events.append('rows')
            available = state['total'] - state['held'] / ph.GIB
            rows = [{'id': 'memory', 'ok': False, 'value': available, 'message': ph.R5.format(f'{available:.1f}')}
                    if row['id'] == 'memory' and available < ph.MEMORY_REQUIRED_GIB else row
                    for row in super().rows(cache_only)]
            return [row if row['id'] != 'disk' or state['disk'] else
                    {'id': 'disk', 'ok': False, 'value': 1.0, 'message': ph.R6.format('1.0')} for row in rows]

    async def release() -> None:
        events.append('release')
        state['held'] = 0

    bench.requirements = Memory()

    async def listed(service: PersonalHeadService) -> dict:
        events.clear()
        status, body = await call(service, 'GET', PREFIX)
        assert status == 200, body
        return next(row for row in body['requirements'] if row['id'] == 'memory')

    async def scenario():
        service = bench.service(release_memory=release, held_memory=lambda: state['held'])
        # 47.0 GiB available, 2 GiB in the idle process: retired, counted again.
        assert (await listed(service))['ok'] and events == ['rows', 'release', 'rows'] and state['held'] == 0
        # 38.0 GiB: the process could not make it pass, so it stays.
        state.update(total=40.0, held=2 * ph.GIB)
        assert (await listed(service))['value'] == 38.0 and events == ['rows'] and state['held']
        # Another row fails too, or no process holds anything: nothing is retired.
        state.update(total=49.0, disk=False)
        assert not (await listed(service))['ok'] and events == ['rows'] and state['held']
        state.update(disk=True, held=0)
        state['total'] = 47.0
        assert not (await listed(service))['ok'] and events == ['rows']
        # A build retires the process before it counts, also when the memory suffices with it.
        id = await draft(service)
        state.update(total=60.0, held=2 * ph.GIB, disk=False)
        events.clear()
        assert await start(service, id) == (409, {'error': ph.R6.format('1.0'), 'code': 'compute_busy'})
        assert events == ['release', 'rows'] and state['held'] == 0
        await service.aclose()
        # A service without the hooks (the default) retires nothing.
        state.update(total=49.0, held=2 * ph.GIB, disk=True)
        service = bench.service()
        assert not (await listed(service))['ok'] and events == ['rows']
        await service.aclose()
        # Cache-only: the service row fails as well.
        service = bench.service(cache_only=True, release_memory=release, held_memory=lambda: state['held'])
        assert not (await listed(service))['ok'] and events == ['rows']
        await service.aclose()

    run(scenario())


# --- The build ------------------------------------------------------------------------------------------------------

def package_calls(bench: Bench) -> list[list[str]]:
    return [call['args'] for call in bench.calls() if call['mode'] == 'builder' and '--execute' in call['args']]


def test_a_build_runs_its_stages_in_order_and_verifies_the_head(tmp_path):
    bench = Bench(tmp_path, {'package': {'markers': [m[0] for m in service_module.CHARM_MARKERS[:5]], 'wait': 'go'},
                             'table': {'sources': [[0, 1088, 1456], [1, 1088, 1456], [2, 0, 1440]], 'wait': 'table-go'}})

    async def scenario():
        service = bench.service()
        id = await draft(service, t2=True)
        status, body = await start(service, id)
        assert status == 200 and body['head']['status'] == 'running'
        assert body['head']['build']['attempt'] == 1 and 'process' not in body['head']['build']
        samples: list = []
        status, listing = await call(service, 'GET', PREFIX)
        assert listing['active'] == id
        found = await settle(service, id, ('running',), samples,
                             lambda h: h['build']['stage'] == 'charm' and h['build']['step'] == 'mesh')
        assert found['head']['build']['stage_progress'] == 0.58
        assert found['log_tail'].startswith('--- attempt 1: package')
        bench.touch('go')
        found = await settle(service, id, ('running',), samples,
                             lambda h: h['build']['stage'] == 'table' and h['build']['step'] == 'source_solves'
                             and h['build']['step_detail']['completed'] == 2176)
        assert found['head']['build']['step_detail'] == {'completed': 2176, 'total': 4352}
        assert found['head']['build']['stage_progress'] == 0.5
        bench.touch('table-go')
        found = await settle(service, id, ('ready', 'failed'), samples)
        ready = found['head']
        assert ready['status'] == 'ready', ready
        progress = [sample['build']['progress'] for sample in samples]
        assert progress == sorted(progress) and progress[-1] == 1
        assert list(ready['build']['stages']) == ['check', 'charm', 'package', 'table', 'verify']
        assert ready['build']['forceqform'] is False and ready['error'] is None
        assert ready['package'] == {
            'package_sha256': hashlib.sha256((bench.folder(id) / f'results/v2/heads/{id}/package.json')
                                             .read_bytes()).hexdigest(),
            'table_id': 'a' * 64, 'table_manifest_sha256': ready['package']['table_manifest_sha256'],
            'gauge_node_one_based': 1234, 'eligible_vertices': 30, 'vertices': 32, 'table_rows': 30,
            'source_qa_fallback_max_mm': 1.25, 'reference_projection_max_mm': 2.5,
            'reference_minimum_spacing_mm': 24.5, 'same_subject_as_ernie': False, 'charm_forceqform': False,
            'simnibs': '4.6.0'}
        assert set(ready['measurements']) == set(ph.MEASUREMENT_KEYS) and ready['disk_bytes'] > 0
        status, listing = await call(service, 'GET', PREFIX)
        assert listing['active'] is None
        # The steps' commands and working folder.
        calls = bench.calls()
        folder = str(bench.folder(id))
        assert [c['mode'] for c in calls] == ['builder', 'builder', 'table'] and all(c['cwd'] == folder for c in calls)
        # Each step is the root's worker, started as its module (phase 4 plan, slice 7): the root's ``src`` first
        # on the import path, the working folder P off it, and the package that was imported the root's own.
        assert service.commands == {name: [sys.executable, '-u', '-m', module] for name, module in MODULES.items()}
        assert service.given_commands == frozenset()
        assert [c['module'] for c in calls] == [MODULES['builder'], MODULES['builder'], MODULES['table']]
        assert [c['file'] for c in calls] == [str(bench.root / service_module.SCRIPTS[c['mode']]) for c in calls]
        assert all(c['env'] == module_environment(bench.root) for c in calls)
        assert all(c['first'] == str(bench.root / 'src') != folder for c in calls)
        assert all(c['package'] == str(bench.root / 'src/eeglayoutlab/__init__.py') for c in calls)
        assert not list(bench.root.rglob('__pycache__'))
        check, package, table = (c['args'] for c in calls)
        assert check == ['--repository-root', str(bench.root), '--package-root', folder, '--head-id', id,
                         '--t1', f'{folder}/inputs/t1.nii.gz', '--t2', f'{folder}/inputs/t2.nii',
                         '--dataset', 'personal MRI', '--subject', id]
        assert package == check + ['--execute']
        assert table == ['--repository-root', folder, '--head', id, '--jobs', '3', '--block-size', '16',
                         '--method', 'source-reciprocity', '--execute']
        # Ready heads are immutable; the lock is released; the record names no absolute path.
        assert (await put_scan(service, id, 't2', nifti1()))[1]['error'] == service_module.S8
        assert (await start(service, id))[1]['error'] == service_module.S6
        assert (await start(service, id, 'resume'))[1]['error'] == service_module.S7
        assert (await start(service, id, 'cancel'))[1]['error'] == service_module.S13
        assert not bench.lock.read_bytes()
        text = (bench.folder(id) / 'head.json').read_text(encoding='utf-8')
        assert str(tmp_path) not in text and os.path.realpath(tmp_path) not in text and '"/' not in text
        # What the steps wrote (charm's folder, the package, the table) is as private as the record and the scans:
        # folders 0700 and files 0600 whatever the service's umask (the live build found 0755/0644 there).
        modes = {path: stat.S_IMODE(path.lstat().st_mode) for path in bench.folder(id).rglob('*')}
        assert any('charm' in path.parts for path in modes) and any(path.name == 'rows.npy' for path in modes)
        assert {str(path): oct(mode) for path, mode in modes.items()
                if mode != (0o700 if path.is_dir() else 0o600)} == {}
        await service.aclose()

    run(scenario())


def test_a_given_command_replaces_a_worker_and_gets_nothing_of_the_root(tmp_path):
    """The ``commands`` option (for tests) gives an argv prefix in the place of a builder. What it gives is started
    as it is written, with the step's arguments, folder and log, and without the module start's environment: it is
    not a module of the root. The builder it does not give stays the root's worker."""
    bench = Bench(tmp_path)
    given = tmp_path / 'given' / 'table_stand_in.py'
    given.parent.mkdir()
    given.write_text(stand_in(bench.scenario_path, 'table'), encoding='utf-8')
    environment = {'A': 'b', 'PYTHONPATH': '/x', 'PYTHONUNBUFFERED': ''}
    assert service_module.STEP_ENV == {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1'}
    assert service_module.step_environment(str(bench.root), 'table', environment, True) == {
        'A': 'b', 'PYTHONPATH': '/x', **service_module.STEP_ENV}
    assert service_module.step_environment(str(bench.root), 'table', environment) == {
        'A': 'b', 'PYTHONPATH': os.pathsep.join([str(bench.root / 'src'), '/x']), 'PYTHONSAFEPATH': '1',
        'EEGLAYOUTLAB_CODE_TREE': str(bench.root / 'src'), 'EEGLAYOUTLAB_ROOT': str(bench.root),
        **service_module.STEP_ENV, **launch.data_directories(str(bench.root))}
    assert environment == {'A': 'b', 'PYTHONPATH': '/x', 'PYTHONUNBUFFERED': ''}
    assert service_module.default_commands(str(bench.root), '/native/python') == {
        name: ['/native/python', '-u', '-m', module] for name, module in MODULES.items()}

    async def scenario():
        service = bench.service(commands={'table': (sys.executable, '-u', str(given))})
        assert service.commands == {'builder': [sys.executable, '-u', '-m', MODULES['builder']],
                                    'table': [sys.executable, '-u', str(given)]}
        assert service.given_commands == frozenset({'table'})
        id = await draft(service)
        assert (await start(service, id))[0] == 200
        found = await settle(service, id, ('ready', 'failed'))
        assert found['head']['status'] == 'ready', found['head']
        check, package, table = bench.calls()
        folder = str(bench.folder(id))
        assert [c['mode'] for c in (check, package, table)] == ['builder', 'builder', 'table']
        assert all(c['cwd'] == folder for c in (check, package, table))
        for step in (check, package):
            assert step['module'] == MODULES['builder'] and step['env'] == module_environment(bench.root)
            assert step['first'] == str(bench.root / 'src')
        # The given command: a script, with what this process has of the import path and nothing of the root.
        assert table['module'] is None and table['file'] == str(given) and table['package'] is None
        if not os.environ.get('PYTHONSAFEPATH'):  # the script's folder heads its import path, as for any script
            assert table['first'] == str(given.parent)
        assert table['env'] == {'PYTHONPATH': os.environ.get('PYTHONPATH'), 'PYTHONSAFEPATH': os.environ.get('PYTHONSAFEPATH'),
                                'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1'}
        assert table['args'] == ['--repository-root', folder, '--head', id, '--jobs', '3', '--block-size', '16',
                                 '--method', 'source-reciprocity', '--execute']
        assert (bench.folder(id) / 'logs/table.log').read_text(encoding='utf-8').startswith('--- attempt 1: table')
        await service.aclose()

    run(scenario())


def test_a_node_load_table_build_reports_its_nodes(tmp_path):
    """A table builder that reports per-node solves (``--method node-loads``) still shows its progress."""
    bench = Bench(tmp_path, {'table': {'nodes': [[0, 4, 10], [1, 6, 10], [2, 0, 10]], 'wait': 'table-go'}})

    async def scenario():
        service = bench.service()
        id = await draft(service)
        assert (await start(service, id))[0] == 200
        found = await settle(service, id, ('running',), None,
                             lambda h: h['build']['stage'] == 'table' and h['build']['step'] == 'nodes'
                             and h['build']['step_detail']['completed'] == 10)
        assert found['head']['build']['step_detail'] == {'completed': 10, 'total': 30}
        assert found['head']['build']['stage_progress'] == 1 / 3
        bench.touch('table-go')
        assert (await settle(service, id, ('ready', 'failed')))['head']['status'] == 'ready'
        await service.aclose()

    run(scenario())


def test_the_check_step_decides_forceqform_or_refuses_back_to_draft(tmp_path):
    bench = Bench(tmp_path)
    row = {'role': 't1', 'shape': [64, 64, 64], 'zooms_mm': [2.0, 2.0, 2.0], 'datatype': 'int16', 'qform_code': 1,
           'sform_code': 1, 'qform_sform_max_abs_difference': 2.2e-5, 'allclose': False}

    async def scenario():
        service = bench.service()
        id = await draft(service)
        bench.set({'check': {'scans': [row]}})
        assert (await start(service, id))[0] == 200
        ready = (await settle(service, id, ('ready', 'failed')))['head']
        assert ready['status'] == 'ready' and ready['build']['forceqform'] is True
        assert ready['package']['charm_forceqform'] is True and package_calls(bench)[-1][-1] == '--charm-forceqform'
        assert ready['build']['check']['scans'] == [row]
        for scans, code, message in (
                ([{**row, 'qform_sform_max_abs_difference': 0.01}], 'qform_sform', service_module.C2.format('T1', '0.01')),
                ([{**row, 'qform_code': 0}], 'qform_code', service_module.C1.format('T1')),
                ([{'role': 't1', 'error': 'Cannot read FOLDER/inputs/t1.nii.gz'}], 'unreadable',
                 service_module.C3.format('T1')),
                ([], 'unreadable', service_module.C3.format('T1'))):
            other = await draft(service)
            scans = json.loads(json.dumps(scans).replace('FOLDER', str(bench.folder(other))))
            bench.set({'check': {'scans': scans}})
            assert (await start(service, other))[0] == 200
            back = (await settle(service, other, ('draft',)))['head']
            assert back['build'] is None and back['error']['code'] == code and back['error']['message'] == message
            assert back['error']['stage'] == 'check' and back['error']['log'] == 'logs/check.log'
            if code == 'unreadable' and scans:
                assert back['error']['detail'] == 'Cannot read inputs/t1.nii.gz'
            assert not bench.lock.read_bytes()
            # The scans can be replaced, which clears the error.
            status, body = await put_scan(service, other, 't1', nifti1())
            assert status == 200 and body['head']['error'] is None
        bench.set({'check': {'exit': 1, 'stderr': 'nibabel is missing'}})
        other = await draft(service)
        await start(service, other)
        back = (await settle(service, other, ('draft',)))['head']
        assert back['error'] == {'stage': 'check', 'code': 'check', 'message': service_module.F7.format('检查影像'),
                                 'detail': 'nibabel is missing', 'log': 'logs/check.log'}
        await service.aclose()

    run(scenario())


def test_failures_map_to_their_messages_and_keep_the_files(tmp_path):
    bench = Bench(tmp_path)
    markers = [m[0] for m in service_module.CHARM_MARKERS[:4]]
    cases = [
        ({'package': {'markers': markers, 'charm_exit': 1}}, 'charm', 'charm',
         service_module.F1.format('皮层表面', '1'), 'charm failed with exit code 1; see charm/charm.log'),
        ({'package': {'markers': markers[:1], 'charm_exit': 3}}, 'charm', 'charm',
         service_module.F1.format('配准与分割', '3'), None),
        ({'package': {'fail': 'ValueError: Native source interpolation QA failed'}}, 'package', 'source_qa',
         service_module.F2, 'ValueError: Native source interpolation QA failed'),
        ({'package': {'fail': 'Not published: the mapped standard64 reference fails the layout screen on x'}},
         'package', 'reference_screen', service_module.F3,
         'Not published: the mapped standard64 reference fails the layout screen on x'),
        ({'package': {'fail': 'charm needs Rosetta 2 to run SimNIBS tools'}}, 'package', 'rosetta', ph.R2, None),
        ({'package': {'fail': 'The m2m folder was recorded for other scans'}}, 'package', 'package',
         service_module.F7.format('头模包'), 'The m2m folder was recorded for other scans'),
        ({'table': {'exit': 1}}, 'table', 'table', service_module.F4, 'Workers failed: [1]; staging kept for '
                                                                      'inspection at .'),
        ({'table': {'corrupt': True}}, 'verify', 'verify', service_module.F5, None),
    ]

    async def scenario():
        service = bench.service()
        for scenario_value, stage, code, message, detail in cases:
            bench.set(scenario_value)
            id = await draft(service)
            await start(service, id)
            failed = (await settle(service, id, ('failed', 'ready')))['head']
            error = failed['error']
            assert failed['status'] == 'failed' and (error['stage'], error['code'], error['message']) == (
                stage, code, message), failed
            if detail is not None:
                assert error['detail'] == detail
            assert error['log'] == f'logs/{ {"charm": "package"}.get(stage, stage)}.log'
            assert (bench.folder(id) / 'inputs/t1.nii.gz').exists() and failed['finished_at'] is not None
            body = await head(service, id)
            assert body['log_tail'] and '--- attempt 1' in body['log_tail']
            assert not bench.lock.read_bytes()
        await service.aclose()

    run(scenario())


def test_service_logs_withhold_error_text_which_stays_in_the_head_folder(tmp_path, caplog):
    """An unexpected error's text can name the head's files: the service log gets its type and frames only, and
    the whole traceback goes to ``logs/service.log`` in P (spec 1c)."""
    bench = Bench(tmp_path)

    async def scenario():
        service = bench.service()
        id = await draft(service)
        secret = str(bench.folder(id) / 'inputs' / 't1.nii.gz')

        async def failing(build):
            raise FileNotFoundError(2, 'No such file or directory', secret)
        service._table = failing
        await start(service, id)
        failed = (await settle(service, id, ('failed', 'ready')))['head']
        assert (failed['status'], failed['error']['code']) == ('failed', 'internal')
        assert secret not in json.dumps(failed)

        async def broken(*args, **kwargs):
            raise PermissionError(13, 'Permission denied', secret)
        service._dispatch = broken
        assert await call(service, 'GET', f'{PREFIX}/{id}') == (
            500, {'error': service_module.INTERNAL, 'code': 'internal_error'})
        await service.aclose()
        return id, secret

    with caplog.at_level('WARNING', logger='eeglayoutlab.server'):
        id, secret = run(scenario())
    logged = caplog.text
    assert 'FileNotFoundError (text withheld)' in logged and 'PermissionError (text withheld)' in logged
    assert secret not in logged and str(bench.workspace) not in logged and 'personal head request failed' in logged
    kept = (bench.folder(id) / 'logs/service.log').read_text(encoding='utf-8')
    assert secret in kept and 'FileNotFoundError' in kept and kept.startswith(f'--- personal head {id}: the build')
    assert stat.S_IMODE((bench.folder(id) / 'logs/service.log').stat().st_mode) == 0o600


def test_a_step_killed_from_outside_is_f11(tmp_path):
    bench = Bench(tmp_path, {'package': {'hold': True}})

    async def scenario():
        service = bench.service()
        id = await draft(service)
        await start(service, id)
        await settle(service, id, ('running',), condition=lambda h: (bench.stub.parent / 'grandchild.pid').exists())
        pid = [c['pid'] for c in bench.calls() if '--execute' in c['args']][-1]
        os.kill(pid, signal.SIGKILL)
        failed = (await settle(service, id, ('failed',)))['head']
        assert failed['error']['code'] == 'killed' and failed['error']['message'] == service_module.F11.format(9)
        await gone(bench.grandchild())
        await service.aclose()

    run(scenario())


def test_cancel_kills_the_process_group(tmp_path):
    bench = Bench(tmp_path, {'package': {'hold': True}})

    async def scenario():
        service = bench.service()
        id = await draft(service)
        await start(service, id)
        await settle(service, id, ('running',), condition=lambda h: (bench.stub.parent / 'grandchild.pid').exists())
        grandchild = bench.grandchild()
        # A cancelled build ends by itself once its process group is gone (about 50 ms after SIGTERM here), and a head
        # that is no longer being built may be deleted. So the build is held until the requests that must find it
        # still cancelling are answered: the real termination runs in full and then waits for ``answered``. Without
        # the hold, slow record writes let the build end first (once in 398 CI jobs; about one run in three with 16
        # started together). The wait is bounded, so a service that made a request wait for the build would fail the
        # test, not hang it.
        answered, terminate, lasted = asyncio.Event(), service._terminate, []

        async def held(pid):
            began = time.monotonic()
            await terminate(pid)
            lasted.append(time.monotonic() - began)
            await asyncio.wait_for(answered.wait(), SETTLE)
        service._terminate = held
        status, body = await start(service, id, 'cancel')
        assert status == 200 and body['head']['status'] == 'cancelling'
        assert await call(service, 'DELETE', f'{PREFIX}/{id}') == (
            409, {'error': service_module.S9, 'code': 'compute_busy'})
        answered.set()
        cancelled = (await settle(service, id, ('cancelled',)))['head']
        assert cancelled['error'] is None
        await gone(grandchild)
        assert (await start(service, id, 'cancel'))[1]['error'] == service_module.S13
        # A stub that ignores SIGTERM is killed after the grace period.
        (bench.stub.parent / 'grandchild.pid').unlink()
        bench.set({'package': {'hold': True, 'ignore_term': True}})
        other = await draft(service)
        await start(service, other)
        await settle(service, other, ('running',),
                     condition=lambda h: (bench.stub.parent / 'grandchild.pid').exists())
        answered, lasted = asyncio.Event(), []  # held again, until the second cancel has found the build
        await start(service, other, 'cancel')
        assert (await start(service, other, 'cancel'))[1]['head']['status'] == 'cancelling'
        answered.set()
        await settle(service, other, ('cancelled',))
        assert lasted[0] >= 0.5  # the termination itself: SIGTERM, the grace period, SIGKILL
        await gone(bench.grandchild())
        await service.aclose()

    run(scenario())


def test_cancel_of_a_build_whose_final_record_is_being_written_is_not_running(tmp_path, monkeypatch):
    """A cancel just after the build ended, while its final record is written (``_finishing``), answers S13 from the
    record in memory: read from the disk, the rename could land between ``read_record``'s lstat and its open and
    answer S4 (plan 0007, slice 4; the flaky S13 of ``test_cancel_kills_the_process_group``)."""
    bench = Bench(tmp_path, {})

    async def scenario():
        service = bench.service()
        id = await draft(service)
        folder, record = await service._record(id)
        service._finishing[id] = SimpleNamespace(id=id, folder=folder, record={**record, 'status': 'cancelled'})

        def damaged(*args: Any) -> Any:
            raise ph.Damaged()
        monkeypatch.setattr(ph, 'read_record', damaged)  # the rename between lstat and open
        assert (await start(service, id, 'cancel'))[1]['error'] == service_module.S13
        del service._finishing[id]
        assert (await start(service, id, 'cancel'))[1]['error'] == service_module.S4
        await service.aclose()

    run(scenario())


def test_resume_reruns_the_package_step_and_the_table(tmp_path):
    bench = Bench(tmp_path, {'table': {'exit': 1}})

    async def scenario():
        service = bench.service()
        id = await draft(service)
        await start(service, id)
        await settle(service, id, ('failed',))
        while id in service._finishing:  # the resume then reads the record back from head.json
            await asyncio.sleep(0.01)
        staging = bench.folder(id) / f'results/v2/heads/{id}/table/.staging-old'
        staging.mkdir(parents=True)
        bench.set({})
        status, body = await start(service, id, 'resume')
        assert status == 200 and body['head']['build']['attempt'] == 2 and body['head']['build']['stage'] == 'charm'
        ready = (await settle(service, id, ('ready', 'failed')))['head']
        assert ready['status'] == 'ready' and not staging.exists()
        assert [c['mode'] for c in bench.calls()] == ['builder', 'builder', 'table', 'builder', 'table']
        assert len(package_calls(bench)) == 2  # the check was not run again
        assert list(ready['build']['stages']) == ['check', 'charm', 'package', 'table', 'verify']
        # The attempt read back from head.json (a JSON number, parsed as a float) is counted as an integer: the
        # step logs' headers say "attempt 2", not "attempt 2.0" (seen in the live build).
        for step in ('package', 'table'):
            log = (bench.folder(id) / f'logs/{step}.log').read_text(encoding='utf-8')
            assert [line.split(':')[0] for line in log.splitlines() if line.startswith('--- attempt')] == [
                '--- attempt 1', '--- attempt 2']
        await service.aclose()

    run(scenario())


def test_shutdown_interrupts_the_build(tmp_path):
    bench = Bench(tmp_path, {'package': {'hold': True}})

    async def scenario():
        service = bench.service()
        id = await draft(service)
        await start(service, id)
        await settle(service, id, ('running',), condition=lambda h: (bench.stub.parent / 'grandchild.pid').exists())
        await service.aclose()
        record = bench.record(id)
        assert record['status'] == 'failed' and record['error'] == {
            'stage': 'charm', 'code': 'interrupted', 'message': service_module.F6, 'detail': None, 'log': None}
        assert record['build']['process'] is None
        await gone(bench.grandchild())
        assert (await call(service, 'GET', PREFIX))[0] == 503
        return id

    id = run(scenario())

    async def again():
        service = bench.service()
        bench.set({})
        assert (await start(service, id, 'resume'))[0] == 200
        assert (await settle(service, id, ('ready', 'failed')))['head']['status'] == 'ready'
        await service.aclose()

    run(again())



def test_a_shutdown_during_a_cancel_records_the_cancel(tmp_path):
    bench = Bench(tmp_path, {'package': {'hold': True, 'ignore_term': True}})

    async def scenario():
        service = bench.service(grace_seconds=1.5)
        id = await draft(service)
        await start(service, id)
        await settle(service, id, ('running',), condition=lambda h: (bench.stub.parent / 'grandchild.pid').exists())
        assert (await start(service, id, 'cancel'))[1]['head']['status'] == 'cancelling'
        await asyncio.sleep(0.3)  # the step ignores SIGTERM: the cancel is waiting for the grace period
        await service.aclose()
        record = bench.record(id)
        assert record['status'] == 'cancelled' and record['error'] is None and record['build']['process'] is None
        await gone(bench.grandchild())

    run(scenario())


def test_a_rename_while_the_build_ends_keeps_the_end(tmp_path):
    bench = Bench(tmp_path)

    async def scenario():
        service = bench.service()
        write = service._write_sync

        def slow(id: str, data: bytes) -> None:
            if b'"status":"ready"' in data and b'"label":"Renamed"' not in data:
                time.sleep(1.0)  # the build's last write, on a slow disk
            write(id, data)

        service._write_sync = slow
        id = await draft(service)
        await start(service, id)
        deadline = time.monotonic() + SETTLE
        while service.active is not None:
            assert time.monotonic() < deadline
            await asyncio.sleep(0.005)
        assert id in service._finishing and bench.record(id)['status'] == 'running'
        status, body = await call(service, 'PATCH', f'{PREFIX}/{id}', {'label': 'Renamed'})
        assert status == 200 and body['head']['status'] == 'ready' and body['head']['label'] == 'Renamed'
        await service.io.flush()
        record = bench.record(id)
        assert record['status'] == 'ready' and record['label'] == 'Renamed'
        assert (await head(service, id))['head']['status'] == 'ready'
        await service.aclose()

    run(scenario())

def running_record(bench: Bench, id: str, pid: int, boot: str, status: str = 'running') -> Path:
    folder = Path(os.path.realpath(bench.workspace)) / 'heads' / id
    folder.mkdir(parents=True, mode=0o700)
    now = '2026-11-30T10:00:00.000Z'
    record = {'schema': ph.SCHEMA, 'id': id, 'label': 'L', 'status': status, 'created_at': now, 'updated_at': now,
              'finished_at': None, 'revision': 3, 'scans': {'t1': None, 't2': None},
              'build': {'attempt': 1, 'stage': 'charm', 'step': None, 'step_detail': None, 'stage_progress': 0.1,
                        'progress': 0.07, 'started_at': now, 'stage_started_at': now, 'forceqform': False,
                        'check': None, 'stages': {}, 'process': {'pid': pid, 'boot_id': boot, 'step': 'package',
                                                                 'started_at': now}},
              'error': None, 'package': None, 'measurements': None, 'disk_bytes': None}
    (folder / 'head.json').write_text(json.dumps(record), encoding='utf-8')
    return folder


def sleeper(*args: str) -> subprocess.Popen:
    # Bounded like the stub's holds, so that a failed test leaves nothing running for long.
    return subprocess.Popen([sys.executable, '-c', 'import time\nfor _ in range(300): time.sleep(1)', *args],
                            start_new_session=True)


def test_restart_recovery_kills_only_the_orphans_of_this_boot_that_name_the_head(tmp_path):
    bench = Bench(tmp_path)
    bench.workspace.mkdir()
    orphan_id, stranger_id, old_id, cancelling_id = (f'personal-{c * 12}' for c in 'abcd')
    orphan = sleeper(str(Path(os.path.realpath(bench.workspace)) / 'heads' / orphan_id))
    stranger = sleeper('unrelated')
    old = sleeper(str(Path(os.path.realpath(bench.workspace)) / 'heads' / old_id))
    probed: list = []
    try:
        running_record(bench, orphan_id, orphan.pid, BOOT)
        running_record(bench, stranger_id, stranger.pid, BOOT)
        running_record(bench, old_id, old.pid, 'another-boot')
        running_record(bench, cancelling_id, 999_999, BOOT, status='cancelling')

        def commands(pgid: int) -> list:
            probed.append(pgid)
            return service_module.group_commands(pgid)

        async def scenario():
            service = bench.service(group_commands=commands)
            await service.ready()
            await service.aclose()

        run(scenario())
        assert orphan.wait(timeout=10) is not None
        assert stranger.poll() is None and old.poll() is None
        assert old.pid not in probed and stranger.pid in probed
        for id in (orphan_id, stranger_id, old_id):
            record = bench.record(id)
            assert record['status'] == 'failed' and record['error']['code'] == 'interrupted'
            assert record['build']['process'] is None and record['revision'] == 4
        assert bench.record(cancelling_id)['status'] == 'cancelled'
    finally:
        for process in (orphan, stranger, old):
            process.kill()
            process.wait()


def test_one_build_per_workspace_and_per_mac(tmp_path):
    bench = Bench(tmp_path, {'package': {'hold': True}})

    async def scenario():
        service = bench.service()
        first, second = await draft(service), await draft(service)
        await start(service, first)
        assert await start(service, second) == (409, {'error': service_module.S1, 'code': 'compute_busy'})
        assert await call(service, 'DELETE', f'{PREFIX}/{first}') == (
            409, {'error': service_module.S9, 'code': 'compute_busy'})
        await settle(service, first, ('running',),
                     condition=lambda h: (bench.stub.parent / 'grandchild.pid').exists())
        note = json.loads(bench.lock.read_text())
        assert note['head_dir'] == str(bench.folder(first)) and note['boot_id'] == BOOT
        assert note['pid'] == [c['pid'] for c in bench.calls() if '--execute' in c['args']][-1]
        await start(service, first, 'cancel')
        await settle(service, first, ('cancelled',))
        assert not bench.lock.read_bytes()
        # The Mac lock held by another process.
        holder = subprocess.Popen([sys.executable, '-c', (
            'import fcntl, os, sys\n'
            f'fd = os.open({str(bench.lock)!r}, os.O_RDWR | os.O_CREAT)\n'
            'fcntl.flock(fd, fcntl.LOCK_EX)\n'
            'print("locked", flush=True)\n'
            'sys.stdin.read()\n')], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            assert holder.stdout.readline().strip() == 'locked'
            assert await start(service, second) == (409, {'error': service_module.S2, 'code': 'compute_busy'})
        finally:
            holder.stdin.close()
            holder.wait()
        # An orphan of a crashed service recorded in the lock file.
        other = tmp_path / 'other-workspace' / 'heads' / 'personal-ffffffffffff'
        orphan = sleeper(str(other))
        try:
            bench.lock.write_text(json.dumps({'pid': orphan.pid, 'boot_id': BOOT, 'head_dir': str(other),
                                              'started_at': '2026-11-30T10:00:00.000Z'}))
            assert await start(service, second) == (409, {'error': service_module.S2, 'code': 'compute_busy'})
            bench.lock.write_text(json.dumps({'pid': orphan.pid, 'boot_id': 'another-boot', 'head_dir': str(other),
                                              'started_at': '2026-11-30T10:00:00.000Z'}))
            bench.set({})
            assert (await start(service, second))[0] == 200
            await settle(service, second, ('ready',))
        finally:
            orphan.kill()
            orphan.wait()
        await service.aclose()

    run(scenario())


def test_api_labels_limits_and_transport(tmp_path):
    bench = Bench(tmp_path)

    async def scenario():
        service = bench.service(limits={'heads': 3})
        for label in ('', '   ', 'x' * 81, 'a\tb', 5):
            assert await call(service, 'POST', PREFIX, {'label': label}) == (
                400, {'error': service_module.S11, 'code': 'invalid_request'})
        assert await call(service, 'POST', PREFIX, {}) == (400, {'error': service_module.S11,
                                                                 'code': 'invalid_request'})
        assert (await call(service, 'POST', PREFIX, {'label': 'a', 'other': 1}))[0] == 400
        assert (await call(service, 'POST', PREFIX, {'label': 'a'}, content_type='text/plain'))[0] == 415
        assert (await call(service, 'POST', PREFIX, {'label': 'a' * 5000}))[0] == 413
        status, body = await call(service, 'POST', PREFIX, {'label': '  Subject 01  '})
        id = body['head']['id']
        assert status == 201 and body['head']['label'] == 'Subject 01' and body['head']['status'] == 'draft'
        status, body = await call(service, 'PATCH', f'{PREFIX}/{id}', {'label': ' 受试者 二 '})
        assert status == 200 and body['head']['label'] == '受试者 二' and bench.record(id)['label'] == '受试者 二'
        await create(service, 'two')
        await create(service, 'three')
        assert await call(service, 'POST', PREFIX, {'label': 'four'}) == (
            409, {'error': service_module.S5, 'code': 'compute_busy'})
        assert await call(service, 'GET', PREFIX, query=True) == (
            400, {'error': service_module.S12, 'code': 'invalid_request'})
        assert await call(service, 'PUT', PREFIX) == (405, {'error': service_module.S12,
                                                            'code': 'method_not_allowed'})
        for path in (f'{PREFIX}/personal-xyz', f'{PREFIX}/ixi002', f'{PREFIX}/{id}/scans/t3',
                     f'{PREFIX}/{id}/scans/t1/extra'):
            assert await call(service, 'GET', path) == (404, {'error': service_module.S3, 'code': 'not_found'})
        assert (await call(service, 'GET', f'{PREFIX}/personal-000000000000'))[0] == 404
        assert (await call(service, 'GET', f'{PREFIX}/{id}/build'))[0] == 405
        assert (await call(service, 'POST', f'{PREFIX}/{id}/rebuild', {}))[0] == 405
        assert await call(service, 'POST', f'{PREFIX}/{id}/build', {'now': True}) == (
            400, {'error': service_module.S12, 'code': 'invalid_request'})
        assert await start(service, id) == (409, {'error': service_module.S10, 'code': 'compute_busy'})
        assert await call(service, 'DELETE', f'{PREFIX}/{id}') == (200, {'deleted': id})
        assert not bench.folder(id).exists()
        assert (await call(service, 'GET', f'{PREFIX}/{id}'))[0] == 404
        await service.aclose()

    run(scenario())


# --- Through the application --------------------------------------------------------------------------------------------

def test_routes_claim_the_prefix_and_answer_404_until_the_service_starts(tmp_path):
    root = tmp_path / 'root'
    compute_root(root)
    bench = Bench(tmp_path)
    config = dataclasses.replace(service_config(root, None, bench.workspace),
                                 runtime=runtime_config(str(root), sys.executable, env={}))
    app = create_app(config)
    app.compute.personal_head_options.update(bench.options())
    client = loopback_client(app, csrf=True)
    answer = client.get(PREFIX)
    assert answer.status_code == 404 and answer.json() == {'error': '个人头模不存在', 'code': 'not_found'}
    assert answer.headers['x-eeg-api-version'] == '1' and answer.headers['cache-control'] == 'no-store'
    with client:
        answer = client.post(PREFIX, content=b'{"label":"A"}', headers={'content-type': 'application/json'})
        assert answer.status_code == 201, answer.text
        id = answer.json()['head']['id']
        image = gzip.compress(nifti1())
        answer = client.put(f'{PREFIX}/{id}/scans/t1', content=image,
                            headers={'content-type': 'application/octet-stream', 'x-eeg-file-name': 'T1%20a.nii.gz'})
        assert answer.status_code == 200, answer.text
        assert answer.json()['head']['scans']['t1']['name'] == 'T1 a.nii.gz'
        answer = client.get(f'{PREFIX}?x=1')
        assert answer.status_code == 400
        answer = client.get(PREFIX)
        assert answer.status_code == 200 and answer.json()['heads'][0]['id'] == id
        assert app.compute.personal_heads is not None
        # Batch 2: the radius search's idle warm processes give way to a build (test_serve_worker.py).
        heads, radius = app.compute.personal_heads, app.compute.radius
        assert heads.release_memory == radius.retire_serve and heads.held_memory == radius.idle_serve_bytes
        assert radius.memory_wanted() is False
        heads.active = object()
        assert radius.memory_wanted() is True
        heads.active = None
    assert app.compute.personal_heads.closed
