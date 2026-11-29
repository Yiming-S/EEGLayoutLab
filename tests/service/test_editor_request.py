"""``schemas.electrode_editor.normalize_editor_request`` is Node's ``normalizeEditorRequest`` (phase 2 slice 6),
messages included.

The variants are those of the schema parity corpus (``tests/schema_parity/formats/electrode-editor.mjs``), which
records Node's message for every rejected request. ``tests/test_schema_parity.py`` and
``tests/test_schema_service.py`` already compare acceptance and canonical bytes through the registry; here the
messages, which the Node host returns from ``POST /api/electrode-editor/jobs``.

Plan 0005 slice 7 (decision K2): an evaluation carries 8 to 64 slots, one per electrode of its parent. The variants of
8 to 63 slots that Node refuses only for their count are listed in ``tests/schema_parity/divergences.json`` and are
accepted here with their listed canonical text; those both refuse keep Node's message, except that a valid list of 8
to 63 slots with fewer than two active ones gets ``TOO_FEW_ACTIVE`` where Node gives ``SLOTS`` (``K_MESSAGES``).
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

from schema_parity_support import FORMATS, body_text, expected_outcome, is_divergent, needs_node, require

require('pydantic')

from eeglayoutlab.schemas import electrode_editor as editor, jsjson  # noqa: E402
from eeglayoutlab.schemas.electrode_editor import normalize_editor_request  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = FORMATS.get('electrode-editor', [])
MESSAGES = {editor.INVALID_REQUEST, editor.PREPARATION_FIELDS, editor.PROTOCOL, editor.SLOTS, editor.TOO_FEW_ACTIVE}
PARENT, DIGEST = 'a' * 64, 'b' * 64
# Plan 0005 slice 7: variants both refuse, where Python checks the active count of 8 to 63 valid slots and Node
# refuses the count first (combo-72 is a random combination of 63 slots, one of them active).
K_MESSAGES = {name: editor.TOO_FEW_ACTIVE
              for name in ('combo-72', 'k8-one-active', 'k8-none-active', 'k16-one-active', 'k63-none-active')}


def _outcome(value):
    try:
        return jsjson.stringify(normalize_editor_request(value)), None
    except ValueError as error:
        return None, str(error)


def _evaluate(**overrides):
    return {'action': 'evaluate', 'parent_id': PARENT, 'parent_digest': DIGEST, 'seed': 2026,
            'slots': [{'bank_index': i, 'enabled': True} for i in range(64)], **overrides}


@needs_node
@pytest.mark.parametrize('variant', [v for v in VARIANTS if v['parsed']], ids=lambda v: v['name'])
def test_normalize_editor_request_gives_node_canonical_or_node_message(variant):
    value = jsjson.parse(body_text(variant))
    before = copy.deepcopy(value)
    if is_divergent('electrode-editor', variant):
        assert _outcome(value) == (expected_outcome('electrode-editor', variant)['canonical'], None)
        assert 8 <= len(value['slots']) < 64
    else:
        assert _outcome(value) == (variant['canonical'], K_MESSAGES.get(variant['name'], variant.get('error')))
    assert value == before


@needs_node
def test_the_k_departures_are_the_listed_ones():
    names = {variant['name'] for variant in VARIANTS}
    assert set(K_MESSAGES) <= names
    for variant in VARIANTS:
        if variant['name'] in K_MESSAGES:
            assert variant['error'] == editor.SLOTS and not is_divergent('electrode-editor', variant)
    listed = {variant['name'] for variant in VARIANTS if is_divergent('electrode-editor', variant)}
    assert {'slots-count-32', 'slots-count-62', 'slots-count-63', 'k8', 'k16', 'k63'} <= listed
    assert not listed & {'slots-count-2', 'slots-count-65', 'k7', 'k65-disabled', 'base-evaluate'}


@needs_node
def test_the_variants_reach_every_node_message():
    assert {variant['error'] for variant in VARIANTS if 'error' in variant} == MESSAGES


@needs_node
def test_canonical_requests_normalize_to_themselves():
    for variant in VARIANTS:
        expected = expected_outcome('electrode-editor', variant)
        if expected['accepted']:
            assert _outcome(jsjson.parse(expected['canonical'])) == (expected['canonical'], None)


def test_an_evaluation_takes_8_to_64_slots_with_at_least_two_active():
    """Plan 0005 slice 7: one slot per parent electrode; the count against the parent is the context's check."""
    for count in (8, 9, 16, 48, 63, 64):
        request = _evaluate(slots=[{'bank_index': 3 * i, 'enabled': i % 3 != 1} for i in range(count)])
        assert normalize_editor_request(request) == request
        pair = _evaluate(slots=[{'bank_index': i, 'enabled': i in (0, count - 1)} for i in range(count)])
        assert normalize_editor_request(pair) == pair
        assert _outcome(_evaluate(slots=[{'bank_index': i, 'enabled': i == 1} for i in range(count)])) == (
            None, editor.TOO_FEW_ACTIVE)
        assert _outcome(_evaluate(slots=[{'bank_index': i, 'enabled': False} for i in range(count)])) == (
            None, editor.TOO_FEW_ACTIVE)
        bad = [{'bank_index': i, 'enabled': False} for i in range(count)]
        bad[-1] = {'bank_index': -1, 'enabled': True}
        assert _outcome(_evaluate(slots=bad)) == (None, editor.SLOTS)  # the slots before the active count
    for count in (0, 2, 7, 65, 128):
        assert _outcome(_evaluate(slots=[{'bank_index': i, 'enabled': True} for i in range(count)])) == (
            None, editor.SLOTS)
    assert (editor.MIN_SLOT_COUNT, editor.SLOT_COUNT) == (8, 64)


def test_python_values_follow_javascript_values():
    slots = tuple({'bank_index': i, 'enabled': i > 0} for i in range(64))
    request = _evaluate(slots=slots)
    assert normalize_editor_request(request)['slots'] == [dict(slot) for slot in slots]
    assert _outcome({'action': 'prepare', 'parent_id': PARENT}) == (f'{{"action":"prepare","parent_id":"{PARENT}"}}', None)
    assert _outcome(_evaluate(seed=2026.0))[1] is None
    assert _outcome(_evaluate(seed=True)) == (None, editor.PROTOCOL)
    assert _outcome(_evaluate(seed=10**400)) == (None, editor.PROTOCOL)
    assert _outcome(_evaluate(seed=float('nan'))) == (None, editor.PROTOCOL)
    assert _outcome({'action': 'prepare', 'parent_id': PARENT + '\n'}) == (None, editor.INVALID_REQUEST)
    for bad in ({'bank_index': True, 'enabled': True}, {'bank_index': 10**400, 'enabled': True},
                {'bank_index': 1, 'enabled': 1}, {'bank_index': float('inf'), 'enabled': True}, ('bank_index', 'enabled')):
        assert _outcome(_evaluate(slots=[bad, *slots[1:]])) == (None, editor.SLOTS)
    for falsy in (None, False, 0, 0.0, ''):
        assert _outcome(falsy) == (None, editor.INVALID_REQUEST)
    assert _outcome({'action': 'prepare', 'parent_id': PARENT, 1: 2}) == (None, editor.PREPARATION_FIELDS)
    assert _outcome(_evaluate(slots=[{'bank_index': i, 'enabled': i == 5} for i in range(64)])) == (None, editor.TOO_FEW_ACTIVE)


def test_a_deeply_nested_value_is_rejected_without_a_traceback(monkeypatch):
    require('fastapi')
    require('httpx')
    from .service_support import loopback_client, make_app

    caught = []
    monkeypatch.setattr(sys, 'unraisablehook', caught.append)
    client = loopback_client(make_app(ROOT), csrf=True)
    deep = '{"a":' * 3000 + '1' + '}' * 3000
    slots = jsjson.stringify(_evaluate()['slots'])
    for body in ('{"action":' + deep + ',"parent_id":"' + PARENT + '"}',
                 '{"action":"prepare","parent_id":"' + PARENT + '","extra":' + deep + '}',
                 '{"action":"evaluate","parent_id":"' + PARENT + '","parent_digest":"' + DIGEST + '","seed":' + deep
                 + ',"slots":' + slots + '}',
                 '{"action":"evaluate","parent_id":"' + PARENT + '","parent_digest":"' + DIGEST + '","seed":2026,"slots":['
                 + deep + ']}',
                 '{"action":"evaluate","parent_id":"' + PARENT + '","parent_digest":"' + DIGEST + '","seed":2026,"slots":'
                 + slots.replace('"enabled":true', '"enabled":' + deep, 1) + '}'):
        response = client.post('/api/normalize/electrode-editor', content=body.encode(),
                               headers={'content-type': 'application/json'})
        assert response.status_code == 400 and response.json()['code'] == 'invalid_request'
        assert response.json()['error'].endswith(_outcome(jsjson.parse(body))[1])
    assert caught == []
