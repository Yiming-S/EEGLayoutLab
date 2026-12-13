"""Record labels (plan 0005, slice 2): ``jobs.record_labels`` and its routes, ``GET /api/record-labels`` and
``PATCH /api/record-labels/<id>``."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from .key_parity_support import require

require('fastapi')

from eeglayoutlab.jobs.record_labels import (  # noqa: E402
    DIRECTORY, NAME_UNITS, SCHEMA, RecordLabelError, RecordLabels, normalize_patch,
)
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.server.app import ServiceConfig, create_app  # noqa: E402
from eeglayoutlab.server.workspace import UserContext  # noqa: E402

from .service_support import PORT, TOKENS, asgi_request  # noqa: E402

KEY = 'a' * 64
OTHER = 'b' * 64
NOW = '2026-11-28T12:00:00.000Z'


def store(workspace: Path) -> RecordLabels:
    workspace.mkdir(exist_ok=True)
    return RecordLabels(str(workspace), now=lambda: NOW)


def label_file(workspace: Path, record_id: str = KEY) -> Path:
    return workspace.joinpath(*DIRECTORY, f'{record_id}.json')


@pytest.mark.parametrize('patch', [
    None, [], {}, {'other': 1}, {'preset_id': 'SSVEP'}, {'preset_id': '1abc'}, {'preset_id': 'a' * 65},
    {'preset_id': 3}, {'name': 3}, {'name': 'a\nb'}, {'name': 'a\x7fb'}, {'name': 'x' * (NAME_UNITS + 1)},
    {'name': '\U0001F600' * (NAME_UNITS // 2 + 1)},
])
def test_invalid_patches_are_refused(patch):
    with pytest.raises(RecordLabelError) as error:
        normalize_patch(patch)
    assert error.value.status == 400


def test_patches_trim_names_and_clear_with_null():
    assert normalize_patch({'preset_id': 'ssvep_occipital', 'name': '  左耳 SSVEP  '}) == {
        'preset_id': 'ssvep_occipital', 'name': '左耳 SSVEP'}
    assert normalize_patch({'name': '   '}) == {'name': None}
    assert normalize_patch({'preset_id': None}) == {'preset_id': None}
    assert normalize_patch({'name': '\U0001F600' * (NAME_UNITS // 2)})['name'] == '\U0001F600' * (NAME_UNITS // 2)


def test_update_merges_members_and_removes_an_empty_label(tmp_path):
    labels = store(tmp_path / 'w')
    assert labels.list() == {} and labels.get(KEY) is None
    assert labels.update(KEY, {'preset_id': 'motor_imagery_smr'}) == {
        'record_id': KEY, 'preset_id': 'motor_imagery_smr', 'updated_at': NOW}
    assert labels.update(KEY, {'name': '运动想象 8 导'}) == {
        'record_id': KEY, 'preset_id': 'motor_imagery_smr', 'name': '运动想象 8 导', 'updated_at': NOW}
    stored = json.loads(label_file(tmp_path / 'w').read_text(encoding='utf-8'))
    assert stored == {'schema': SCHEMA, 'record_id': KEY, 'preset_id': 'motor_imagery_smr', 'name': '运动想象 8 导',
                      'updated_at': NOW}
    assert label_file(tmp_path / 'w').stat().st_mode & 0o777 == 0o600
    assert (tmp_path / 'w' / DIRECTORY[0]).stat().st_mode & 0o777 == 0o700
    labels.update(OTHER, {'name': 'other'})
    assert list(labels.list()) == [KEY, OTHER]
    assert labels.update(KEY, {'preset_id': None}) == {'record_id': KEY, 'name': '运动想象 8 导', 'updated_at': NOW}
    assert labels.update(KEY, {'name': None}) is None
    assert not label_file(tmp_path / 'w').exists() and list(labels.list()) == [OTHER]
    assert labels.update(KEY, {'name': None}) is None
    with pytest.raises(RecordLabelError) as error:
        labels.update('A' * 64, {'name': 'x'})
    assert error.value.status == 400


def test_a_label_of_0x_is_read_and_written_again_in_the_version_of_1_0(tmp_path):
    """Phase 4, slice 14: a label names its record by key, so 1.0 writes ``eeglayoutlab-record-label/2``; a label of
    0.x (``/1``) is read, and an update writes it as ``/2``. A version never written is skipped as a damaged label."""
    workspace = tmp_path / 'w'
    labels = store(workspace)
    labels.update(OTHER, {'name': 'other'})
    assert SCHEMA == 'eeglayoutlab-record-label/2'
    assert json.loads(label_file(workspace).parent.joinpath(f'{OTHER}.json').read_text())['schema'] == SCHEMA
    old = {'schema': 'eeglayoutlab-record-label/1', 'record_id': KEY, 'name': 'from 0.x', 'updated_at': NOW}
    label_file(workspace).write_text(json.dumps(old), encoding='utf-8')
    assert labels.get(KEY) == {'record_id': KEY, 'name': 'from 0.x', 'updated_at': NOW}
    labels.update(KEY, {'preset_id': 'motor_imagery_smr'})
    assert json.loads(label_file(workspace).read_text()) == {**old, 'schema': SCHEMA, 'preset_id': 'motor_imagery_smr'}
    label_file(workspace).write_text(json.dumps({**old, 'schema': 'eeglayoutlab-record-label/3'}), encoding='utf-8')
    assert labels.get(KEY) is None and list(labels.list()) == [OTHER]


def test_damaged_labels_are_skipped_and_replaced(tmp_path):
    workspace = tmp_path / 'w'
    labels = store(workspace)
    labels.update(KEY, {'name': 'kept'})
    directory = label_file(workspace).parent
    (directory / f'{OTHER}.json').write_text('{"schema":"eeglayoutlab-record-label/1","record_id":"' + KEY + '"}')
    (directory / ('c' * 64 + '.json')).write_text('not json')
    (directory / 'notes.txt').write_text('stray')
    (directory / ('d' * 64 + '.json')).symlink_to(label_file(workspace))
    (directory / ('e' * 64 + '.json.0b8e5a62-2f4c-4f7e-9a51-3f9b8d7c6e5a.tmp')).write_text('{}')
    assert list(labels.list()) == [KEY]
    assert labels.get(OTHER) is None
    assert labels.update(OTHER, {'preset_id': 'frontal_cognitive'})['preset_id'] == 'frontal_cognitive'
    assert list(labels.list()) == [KEY, OTHER]


def test_a_linked_directory_is_refused(tmp_path):
    workspace = tmp_path / 'w'
    workspace.mkdir()
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    (workspace / DIRECTORY[0]).symlink_to(elsewhere)
    labels = RecordLabels(str(workspace))
    for call in (labels.list, lambda: labels.update(KEY, {'name': 'x'})):
        with pytest.raises(RecordLabelError) as error:
            call()
        assert error.value.status == 409
    assert os.listdir(elsewhere) == []


# --- Routes ------------------------------------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path):
    root, workspace = tmp_path / 'root', tmp_path / 'workspace'
    root.mkdir()
    workspace.mkdir()
    return create_app(ServiceConfig(root=str(root), port=PORT, tokens=TOKENS,
                                    user=UserContext.local(str(workspace), str(root)))), workspace


def call(app, method: str, target: str, body: object = None, csrf: bool = True, raw: bytes | None = None):
    headers = [('content-type', 'application/json')]
    if csrf:
        headers.append(('x-eeg-compute-token', TOKENS.csrf))
    data = raw if raw is not None else (b'' if body is None else jsjson.stringify(body).encode('utf-8'))
    reply = asgi_request(app, method, target, headers=headers, body=data)
    return reply.status, jsjson.parse(reply.body.decode('utf-8')) if reply.body else None


def test_routes_list_and_update_labels(app):
    service, workspace = app
    assert call(service, 'GET', '/api/record-labels') == (200, {'schema': 'eeglayoutlab-record-labels/1', 'labels': {}})
    status, body = call(service, 'PATCH', f'/api/record-labels/{KEY}', {'preset_id': 'ssvep_occipital', 'name': ' 枕部 '})
    assert status == 200 and body['label']['name'] == '枕部' and body['label']['preset_id'] == 'ssvep_occipital'
    status, body = call(service, 'GET', '/api/record-labels')
    assert status == 200 and list(body['labels']) == [KEY] and body['labels'][KEY]['name'] == '枕部'
    assert label_file(workspace).exists()
    assert call(service, 'PATCH', f'/api/record-labels/{KEY}', {'preset_id': None, 'name': ''}) == (200, {'label': None})
    assert not label_file(workspace).exists()


def test_routes_refuse_bad_requests(app):
    service, workspace = app
    assert call(service, 'PATCH', f'/api/record-labels/{KEY}', {'name': 'x'}, csrf=False) == (
        403, {'error': 'Refresh the page before saving the record name.', 'code': 'request_forbidden'})
    assert call(service, 'PATCH', f'/api/record-labels/{KEY}', {'colour': 'red'})[0] == 400
    assert call(service, 'PATCH', f'/api/record-labels/{KEY}', raw=b'{')[0] == 400
    assert call(service, 'PATCH', f'/api/record-labels/{KEY}', raw=b'{"name":"' + b'x' * 5000 + b'"}')[0] == 413
    assert call(service, 'PATCH', '/api/record-labels/' + 'A' * 64, {'name': 'x'})[0] == 404
    # Not one of Node's prefixes: a wrong method is the generic 405.
    assert call(service, 'POST', f'/api/record-labels/{KEY}', {'name': 'x'})[0] == 405
    assert not workspace.joinpath(*DIRECTORY).exists()
