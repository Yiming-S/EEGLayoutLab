"""Head measurements (``eeglayoutlab.jobs.head_measurements``, plan 0005 slice 13): circumference and cephalic
index of Ernie and of each head package, and ``GET /api/design-evaluation/head-measurements``.

- The standard64 names and the equator rows; Ernie's golden standard64 against the spec's table (A3), and the
  checkout's bank reference equal to it when the bank is restored.
- Synthetic shapes with known answers (a regular 20-gon, an ellipse), invariance under rotation, translation and
  scale, and the arrays that are refused.
- ``listing`` on tmp roots built with test_heads.py's package fixture: values, digests, unreadable arrays, the bank
  pointer, the order of ``heads()`` and the digest cache.
- The route: its body, its 404s and 500, and ``/heads`` unchanged. Python only: no Node counterpart, no parity.
"""
from __future__ import annotations

import hashlib
import io
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from eeglayoutlab.jobs import head_measurements as hm
from eeglayoutlab.jobs.design_heads import heads
from eeglayoutlab.jobs.integrity import BANK_POINTER, InputIntegrity
from eeglayoutlab.schemas import jsjson

from .test_heads import head_package, write

ROOT = Path(__file__).resolve().parents[2]
MAPPING = jsjson.parse((ROOT / 'webapp/public/data/ernie-mni-mapping.json').read_text(encoding='utf-8'))
GOLDEN = MAPPING['golden']['standard64']
GOLDEN_XYZ = np.asarray(GOLDEN['xyz_mm'], dtype=np.float64)
# Spec table A3: Ernie's production bank reference and golden standard64.
ERNIE = {'circumference_mm': 600.687611230426, 'cephalic_index': 74.72073031735202,
         'length_mm': 211.2575185271813, 'breadth_mm': 157.85316069382515}
KEYS = ['circumference_mm', 'cephalic_index', 'length_mm', 'breadth_mm']
ROWS = (32, 33, 34, 41, 42, 51, 52, 59, 61, 63, 28, 26, 24, 22, 15, 14, 7, 6, 1, 0)
MEASURED = 'eeglayoutlab-head-measurements/1'
OTHER_SUBJECT = {'same_subject_as_ernie': False}


def close(value: dict, expected: dict, tolerance: float = 1e-9) -> bool:
    return list(value) == KEYS and all(abs(value[key] - expected[key]) <= tolerance for key in KEYS)


def npz(**arrays: Any) -> bytes:
    buffer = io.BytesIO()
    np.savez(buffer, **arrays)
    return buffer.getvalue()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Names and rows ---------------------------------------------------------------------------------------------

def test_names_and_equator_rows():
    assert list(hm.STANDARD64) == GOLDEN['names']
    assert len(hm.EQUATOR) == 20 and len(set(hm.EQUATOR)) == 20 and set(hm.EQUATOR) <= set(hm.STANDARD64)
    assert hm.EQUATOR_ROWS == ROWS
    assert [hm.STANDARD64.index(name) for name in ('Fpz', 'Oz', 'T7', 'T8')] == [32, 28, 14, 51]
    # Fpz first, T8 a quarter round, Oz half way, T7 three quarters.
    assert [hm.EQUATOR.index(name) for name in ('Fpz', 'T8', 'Oz', 'T7')] == [0, 5, 10, 15]
    assert (hm.SCHEMA, hm.DEFINITION, hm.SCALES) == (MEASURED, 'standard64-equator/1',
                                                     {'circumference_mm': 17, 'cephalic_index': 3.5})


# --- Ernie ------------------------------------------------------------------------------------------------------

def test_ernie_golden_standard64_matches_the_table():
    for xyz in (GOLDEN['xyz_mm'], GOLDEN_XYZ):
        value = hm.equator_measurements(xyz)
        assert close(value, ERNIE)
        # The two the interface mirrors exactly (spec A3).
        assert value['circumference_mm'] == ERNIE['circumference_mm']
        assert value['cephalic_index'] == ERNIE['cephalic_index']


def test_the_checkout_bank_reference_is_the_golden_standard64():
    """Read only: one member of the checkout's forward bank."""
    pointer_path = ROOT / BANK_POINTER
    if not pointer_path.is_file():
        pytest.skip('real bank not restored')
    pointer = jsjson.parse(pointer_path.read_text(encoding='utf-8'))
    bank = ROOT / pointer['path']
    if not bank.is_file():
        pytest.skip('real bank not restored')
    with np.load(bank, allow_pickle=False) as archive:
        reference = archive['reference_xyz_mm']
    assert reference.dtype == np.float64 and np.array_equal(reference, GOLDEN_XYZ)


# --- Synthetic shapes -------------------------------------------------------------------------------------------

def on_ring(points: np.ndarray, rest: float = 1.0) -> np.ndarray:
    """A 64 x 3 array with ``points`` (20 x 3) on the equator rows and finite values elsewhere."""
    xyz = np.full((64, 3), rest)
    xyz[list(ROWS)] = points
    return xyz


def ring_angles() -> np.ndarray:
    # Fpz at the front (+y), T8 at the right (+x), Oz at the back, T7 at the left.
    return 2 * np.pi * np.arange(20) / 20


@pytest.mark.parametrize('radius', [1.0, 95.5, 1e3])
def test_a_regular_20_gon(radius):
    theta = ring_angles()
    xyz = on_ring(np.column_stack([radius * np.sin(theta), radius * np.cos(theta), np.full(20, 40.0)]))
    value = hm.equator_measurements(xyz)
    assert value['circumference_mm'] == pytest.approx(40 * radius * math.sin(math.pi / 20), rel=1e-13)
    assert value['length_mm'] == pytest.approx(2 * radius, rel=1e-14)
    assert value['breadth_mm'] == pytest.approx(2 * radius, rel=1e-14)
    assert value['cephalic_index'] == pytest.approx(100, rel=1e-13)


@pytest.mark.parametrize('a, b', [(100.0, 78.0), (95.0, 85.0), (80.0, 90.0)])
def test_an_ellipse(a, b):
    theta = ring_angles()
    ring = np.column_stack([b * np.sin(theta), a * np.cos(theta), np.zeros(20)])
    value = hm.equator_measurements(on_ring(ring))
    chords = np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1).sum()
    assert value['circumference_mm'] == pytest.approx(chords, rel=1e-13)
    assert value['length_mm'] == pytest.approx(2 * a, rel=1e-14)
    assert value['breadth_mm'] == pytest.approx(2 * b, rel=1e-14)
    assert value['cephalic_index'] == pytest.approx(100 * b / a, rel=1e-13)


def rotation(seed: int) -> np.ndarray:
    q, r = np.linalg.qr(np.random.default_rng(seed).normal(size=(3, 3)))
    q = q * np.sign(np.diag(r))
    return q if np.linalg.det(q) > 0 else -q


@pytest.mark.parametrize('seed', range(4))
def test_rotation_translation_and_scale(seed):
    rng = np.random.default_rng(100 + seed)
    moved = GOLDEN_XYZ @ rotation(seed).T + rng.normal(scale=50, size=3)
    assert close(hm.equator_measurements(moved), ERNIE)
    scale = float(rng.uniform(0.8, 1.2))
    scaled = hm.equator_measurements(GOLDEN_XYZ * scale)
    for key in ('circumference_mm', 'length_mm', 'breadth_mm'):
        assert scaled[key] == pytest.approx(ERNIE[key] * scale, rel=1e-13)
    assert scaled['cephalic_index'] == pytest.approx(ERNIE['cephalic_index'], rel=1e-13)


def replaced(row: int, value: Any) -> list:
    xyz = GOLDEN_XYZ.tolist()
    xyz[row] = value
    return xyz


@pytest.mark.parametrize('xyz', [
    GOLDEN_XYZ[:63], GOLDEN_XYZ[:, :2], np.vstack([GOLDEN_XYZ, GOLDEN_XYZ[:1]]), GOLDEN_XYZ[None],
    GOLDEN_XYZ.tolist()[:63], [row[:2] for row in GOLDEN_XYZ.tolist()], [],
    replaced(5, [math.nan, 0.0, 0.0]), replaced(28, [0.0, math.inf, 0.0]), replaced(40, [0.0, 0.0, -math.inf]),
    replaced(28, GOLDEN['xyz_mm'][32]), replaced(51, GOLDEN['xyz_mm'][14]),
    replaced(3, ['1', 2.0, 3.0]), replaced(3, [True, 2.0, 3.0]), replaced(3, None), replaced(3, 'abc'),
    replaced(3, [1.0, 2.0, 3.0, 4.0]), GOLDEN_XYZ.astype(str), GOLDEN_XYZ.astype(complex), None, 'xyz', 5,
], ids=lambda value: type(value).__name__)
def test_refused_arrays(xyz):
    assert hm.equator_measurements(xyz) is None


def test_a_nan_anywhere_is_refused():
    xyz = GOLDEN_XYZ.copy()
    xyz[3, 1] = np.nan  # row 3 (F1) is not on the equator
    assert 3 not in ROWS and hm.equator_measurements(xyz) is None
    assert hm.equator_measurements(GOLDEN_XYZ.astype(np.float32)) is not None
    assert hm.equator_measurements(np.rint(GOLDEN_XYZ).astype(np.int64)) is not None


# --- Listing ----------------------------------------------------------------------------------------------------

def measured_head(packages: Path, head_id: str, xyz: Any = None, *, data: bytes | None = None,
                  recorded: str | None = None, mapping: Any = OTHER_SUBJECT, files: Any = None) -> bytes:
    """A complete package (test_heads.py's fixture) whose ``mapping.npz`` holds ``xyz`` as ``reference_xyz_mm``
    (or the bytes ``data``) and whose ``package.json`` records ``recorded`` (default: the file's digest)."""
    if data is None:
        data = npz(reference_xyz_mm=np.asarray(xyz, dtype=np.float64), reference_projection_mm=np.zeros(64))
    package = {'head_id': head_id, 'dataset': {'name': 'IXI', 'subject': head_id.upper()}, 'mapping': mapping,
               'files': {'mapping.npz': digest(data) if recorded is None else recorded} if files is None else files}
    head_package(packages / head_id, head_id, package=package)
    write(packages / head_id / 'mapping.npz', data)
    return data


def bank(root: Path, xyz: Any, sha: str | None = None) -> None:
    data = npz(reference_xyz_mm=np.asarray(xyz, dtype=np.float64), candidate_xyz_mm=np.zeros((5, 3)))
    path = 'results/v2/campaigns/bank/multiregion_forward_bank.npz'
    write(root / path, data)
    write(root / BANK_POINTER, {'candidates': 'x', 'path': path, 'report': 'y',
                                'sha256': digest(data) if sha is None else sha})


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(hm, '_BY_DIGEST', {})
    root = tmp_path / 'root'
    packages = root / 'results/v2/heads'
    measured_head(packages, 'a-golden', GOLDEN_XYZ, mapping={'same_subject_as_ernie': True})
    measured_head(packages, 'b-small', GOLDEN_XYZ * 0.95)
    measured_head(packages, 'c-mismatch', GOLDEN_XYZ, recorded=digest(b'other'))
    measured_head(packages, 'd-no-member', data=npz(reference_projection_mm=np.zeros(64)))
    measured_head(packages, 'e-not-zip', data=b'not a zip archive')
    measured_head(packages, 'f-short', GOLDEN_XYZ[:63], mapping={'same_subject_as_ernie': 'yes'})
    measured_head(packages, 'g-no-files', GOLDEN_XYZ, mapping=None, files=[])
    measured_head(packages, 'h-pickled', data=npz(reference_xyz_mm=np.array([{'x': 1}], dtype=object)),
                  mapping={})
    head_package(packages / 'i-incomplete', 'i-incomplete', skip=('mapping.npz',))
    bank(root, GOLDEN_XYZ)
    return root


def test_listing_measures_each_listed_head(root):
    inputs = InputIntegrity(str(root))
    value = hm.listing(str(root), inputs)
    assert list(value) == ['schema', 'definition', 'scales', 'ernie', 'heads']
    assert (value['schema'], value['definition'], value['scales']) == (MEASURED, 'standard64-equator/1',
                                                                       {'circumference_mm': 17, 'cephalic_index': 3.5})
    assert close(value['ernie'], ERNIE)
    listed = heads(str(root), inputs)
    assert [{key: head[key] for key in ('head_id', 'dataset', 'subject')} for head in value['heads']] == listed
    assert [head['head_id'] for head in value['heads']] == ['a-golden', 'b-small', 'c-mismatch', 'd-no-member',
                                                           'e-not-zip', 'f-short', 'g-no-files', 'h-pickled']
    rows = {head['head_id']: head for head in value['heads']}
    assert all(list(head) == ['head_id', 'dataset', 'subject', 'same_subject_as_ernie', 'measurements']
               for head in value['heads'])
    assert rows['a-golden']['same_subject_as_ernie'] is True and close(rows['a-golden']['measurements'], ERNIE)
    small = rows['b-small']
    assert small['same_subject_as_ernie'] is False
    for key in ('circumference_mm', 'length_mm', 'breadth_mm'):
        assert small['measurements'][key] == pytest.approx(ERNIE[key] * 0.95, rel=1e-13)
    assert small['measurements']['cephalic_index'] == pytest.approx(ERNIE['cephalic_index'], rel=1e-13)
    for head_id in ('c-mismatch', 'd-no-member', 'e-not-zip', 'f-short', 'g-no-files', 'h-pickled'):
        assert rows[head_id]['measurements'] is None, head_id
    assert rows['c-mismatch']['same_subject_as_ernie'] is False
    assert [rows[head_id]['same_subject_as_ernie'] for head_id in ('f-short', 'g-no-files', 'h-pickled')] == [None] * 3
    # Without inputs, the listing builds its own.
    assert hm.listing(str(root)) == value


def test_the_body_is_json_text_with_unrounded_numbers(root):
    text = jsjson.stringify(hm.listing(str(root)))
    assert text.startswith('{"schema":"eeglayoutlab-head-measurements/1","definition":"standard64-equator/1",'
                           '"scales":{"circumference_mm":17,"cephalic_index":3.5},"ernie":{"circumference_mm":'
                           '600.687611230426,"cephalic_index":74.72073031735202,')


def test_a_package_that_cannot_be_read_again_keeps_the_head(root, monkeypatch):
    original = hm._read_json

    def failing(path: str) -> Any:
        if path.endswith('/a-golden/package.json'):
            raise OSError('gone')
        return original(path)

    monkeypatch.setattr(hm, '_read_json', failing)
    rows = {head['head_id']: head for head in hm.listing(str(root))['heads']}
    assert rows['a-golden']['same_subject_as_ernie'] is None and rows['a-golden']['measurements'] is None
    assert rows['b-small']['measurements'] is not None


@pytest.mark.parametrize('change', ['wrong-sha', 'upper-sha', 'no-pointer', 'no-bank', 'no-member', 'not-json',
                                    'no-path', 'short'])
def test_ernie_needs_the_pointer_bank_and_its_digest(root, change):
    pointer = root / BANK_POINTER
    if change == 'wrong-sha':
        bank(root, GOLDEN_XYZ, sha=digest(b'other'))
    elif change == 'upper-sha':
        bank(root, GOLDEN_XYZ)
        value = jsjson.parse(pointer.read_text(encoding='utf-8'))
        write(pointer, {**value, 'sha256': value['sha256'].upper()})
    elif change == 'no-pointer':
        pointer.unlink()
    elif change == 'no-bank':
        (root / jsjson.parse(pointer.read_text(encoding='utf-8'))['path']).unlink()
    elif change == 'no-member':
        data = npz(candidate_xyz_mm=np.zeros((5, 3)))
        write(root / 'results/v2/other.npz', data)
        write(pointer, {'path': 'results/v2/other.npz', 'sha256': digest(data)})
    elif change == 'not-json':
        write(pointer, '{path:')
    elif change == 'no-path':
        write(pointer, {'sha256': digest(b'x')})
    elif change == 'short':
        bank(root, GOLDEN_XYZ[:63])
    value = hm.listing(str(root))
    assert value['ernie'] is None
    assert len(value['heads']) == 8


def test_no_heads_directory_lists_none(tmp_path):
    root = tmp_path / 'root'
    (root / 'results/v2').mkdir(parents=True)
    assert hm.listing(str(root)) == {'schema': MEASURED, 'definition': 'standard64-equator/1',
                                     'scales': {'circumference_mm': 17, 'cephalic_index': 3.5}, 'ernie': None,
                                     'heads': []}


def test_errors_of_heads_propagate(tmp_path):
    root = tmp_path / 'root'
    write(root / 'results/v2/heads', 'not a directory')
    with pytest.raises(OSError):
        hm.listing(str(root))


# --- Cache ------------------------------------------------------------------------------------------------------

def counted_loads(monkeypatch) -> list:
    calls = []
    original = np.load

    def load(*args: Any, **kwargs: Any) -> Any:
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(np, 'load', load)
    return calls


def test_measurements_are_cached_by_digest(root, monkeypatch):
    calls = counted_loads(monkeypatch)
    inputs = InputIntegrity(str(root))
    first = hm.listing(str(root), inputs)
    # The bank and the heads whose digest matches (a, b, d, e, f, h; e and d fail and are read again).
    assert len(calls) == 7
    del calls[:]
    second = hm.listing(str(root), inputs)
    assert second == first
    assert sorted(Path(path).parent.name for path in calls) == ['d-no-member', 'e-not-zip', 'h-pickled']
    # Values handed out are copies.
    second['ernie']['circumference_mm'] = 0
    second['heads'][0]['measurements']['circumference_mm'] = 0
    assert hm.listing(str(root), inputs) == first

    # Another content, recorded with its digest: new values. Replaced by a new file, as a package build writes.
    packages = root / 'results/v2/heads'
    manifest = jsjson.parse((packages / 'a-golden/package.json').read_text(encoding='utf-8'))
    old = manifest['files']['mapping.npz']
    assert old in hm._BY_DIGEST
    data = npz(reference_xyz_mm=GOLDEN_XYZ * 1.1)
    write(packages / 'a-golden/mapping.new', data)
    (packages / 'a-golden/mapping.new').replace(packages / 'a-golden/mapping.npz')
    manifest['files']['mapping.npz'] = digest(data)
    write(packages / 'a-golden/package.json', manifest)
    rows = {head['head_id']: head for head in hm.listing(str(root), inputs)['heads']}
    assert rows['a-golden']['measurements']['circumference_mm'] == pytest.approx(ERNIE['circumference_mm'] * 1.1,
                                                                                rel=1e-13)
    # A package that still records the old digest: the file no longer has it, so the cached old values are not
    # handed out.
    manifest['files']['mapping.npz'] = old
    write(packages / 'a-golden/package.json', manifest)
    rows = {head['head_id']: head for head in hm.listing(str(root), inputs)['heads']}
    assert rows['a-golden']['measurements'] is None


def test_the_cache_is_cleared_when_full(root, monkeypatch):
    monkeypatch.setattr(hm, '_CACHE_LIMIT', 2)
    hm.listing(str(root))
    assert 0 < len(hm._BY_DIGEST) <= 2


def test_a_file_that_changes_while_it_is_read_is_not_measured(root, monkeypatch):
    original = hm._reference_xyz
    target = root / 'results/v2/heads/b-small/mapping.npz'

    def changing(path: str) -> Any:
        value = original(path)
        if path.endswith('/b-small/mapping.npz'):
            write(target, npz(reference_xyz_mm=GOLDEN_XYZ * 0.5))
        return value

    monkeypatch.setattr(hm, '_reference_xyz', changing)
    rows = {head['head_id']: head for head in hm.listing(str(root))['heads']}
    assert rows['b-small']['measurements'] is None
    assert close(rows['a-golden']['measurements'], ERNIE)
    assert all(value is None or value['circumference_mm'] > 500 for value in hm._BY_DIGEST.values())


# --- The route --------------------------------------------------------------------------------------------------

ROUTE = '/api/design-evaluation/head-measurements'


@pytest.fixture
def app(root, tmp_path):
    from .key_parity_support import require

    require('fastapi')
    require('httpx')
    require('pydantic')
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.server.app import ServiceConfig, create_app
    from eeglayoutlab.server.workspace import UserContext

    from .service_support import PORT, TOKENS

    runtime = runtime_config(str(root), 'python3', env={})
    return create_app(ServiceConfig(root=str(root), port=PORT, tokens=TOKENS,
                                    user=UserContext.local(str(tmp_path / 'workspace'), str(root)), runtime=runtime))


def get(app: Any, target: str, method: str = 'GET', headers: Any = None,
        body: bytes = b'') -> tuple[int, Any, bytes]:
    from .service_support import asgi_request

    reply = asgi_request(app, method, target, headers=headers, body=body)
    return reply.status, reply.headers, reply.body


def test_the_route_answers_the_listing(app, root):
    status, headers, body = get(app, ROUTE)
    assert status == 200
    assert headers['content-type'] == 'application/json; charset=utf-8'
    assert (headers['cache-control'], headers['x-eeg-api-version']) == ('no-store', '1')
    assert body == jsjson.stringify(hm.listing(str(root))).encode('utf-8')
    value = jsjson.parse(body.decode('utf-8'))
    assert list(value) == ['schema', 'definition', 'scales', 'ernie', 'heads']
    assert value['scales'] == {'circumference_mm': 17, 'cephalic_index': 3.5}
    assert close(value['ernie'], ERNIE) and len(value['heads']) == 8
    # No token is needed for this read; the query string is ignored.
    assert get(app, f'{ROUTE}?x=1')[2] == body


def test_the_heads_route_is_unchanged(app, root):
    status, _, body = get(app, '/api/design-evaluation/heads')
    assert status == 200
    assert body == jsjson.stringify({'heads': heads(str(root))}).encode('utf-8')
    assert all(list(head) == ['head_id', 'dataset', 'subject'] for head in jsjson.parse(body.decode())['heads'])


def test_other_paths_and_methods_are_unknown(app):
    for target in (f'{ROUTE}/', f'{ROUTE}/x', f'{ROUTE}x'):
        assert get(app, target)[::2] == (404, '{"error":"未知设计评价接口","code":"not_found"}'.encode('utf-8'))
    # Other methods, with and without the token, answer as on /heads.
    from .service_support import TOKENS

    token = [('x-eeg-compute-token', TOKENS.csrf), ('content-type', 'application/json')]
    for method, headers in (('HEAD', None), ('OPTIONS', None), ('POST', None), ('POST', token), ('PUT', token),
                            ('DELETE', token), ('PATCH', token)):
        reply = get(app, ROUTE, method, headers, b'{}' if headers else b'')
        assert reply[::2] == get(app, '/api/design-evaluation/heads', method, headers, b'{}' if headers else b'')[::2]
        assert reply[0] == (403 if method == 'POST' and headers is None else 404), method


def test_a_failure_answers_500_without_details(app, monkeypatch, caplog):
    def denied(*args: Any, **kwargs: Any) -> Any:
        raise PermissionError(13, 'Permission denied', '/secret/place')

    monkeypatch.setattr(hm, 'listing', denied)
    with caplog.at_level('ERROR', logger='eeglayoutlab.server'):
        status, _, body = get(app, ROUTE)
    assert (status, body) == (500, '{"error":"计算记录无法读取","code":"internal_error"}'.encode('utf-8'))
    assert any('library request failed' in record.getMessage() for record in caplog.records)
