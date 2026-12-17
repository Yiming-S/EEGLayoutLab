"""A submission whose data is not installed (fixes A and F of the 1.0.0 review of a clean installation;
``server.routes.compute.missing_data``, ``jobs.missing_data``), over HTTP on the stand-in roots of
``compute_support``. No Node counterpart: the frozen Node host answered these with its generic 500 or with the
schema's refusal, and no recording of its answers holds such a root or such a request.

- **The base model data.** A radius search or a coordinate evaluation submitted (or looked up) while the package
  ``base`` is not installed is a 400 ``BASE_MISSING``, which the web app turns into the command that installs it;
  before, the identity's missing bank was a 500 ``internal_error``.
- **A library read.** The record listing, the editor's parents and the simulation's layouts read the bank's identity
  too: while ``base`` is not installed they keep Node's 500 ``计算记录无法读取`` (the recordings of
  ``test_library_parity`` hold a root without the bank), and the web app's record pages show the data notice; the
  fault is logged once until ``base`` is installed, not at each of the interface's reads as before.
- **The heads of a shared layout.** A shared layout whose chosen heads are not installed, or that has fewer than two
  installed heads to choose from, is a 400 that names every head package to install and the command; while two or
  more heads are installed, choosing fewer than two keeps the schema's refusal. (A chosen head missing beside
  installed ones: ``tests/cli/test_missing_data_cli.py``, on a root whose heads are whole.)
"""
from __future__ import annotations

import logging
from pathlib import Path
import traceback

import pytest

from .key_parity_support import require

require('fastapi')
require('httpx')
require('pydantic')

from eeglayoutlab.jobs.missing_data import BASE_MISSING  # noqa: E402
from eeglayoutlab.server.routes.library import UNREADABLE  # noqa: E402
from eeglayoutlab.schemas.radius_search import DESIGN_HEAD_IDS_VALUE  # noqa: E402

from .compute_support import (  # noqa: E402
    DESIGN_REQUESTS, REQUESTS, compute_root, design_compute_root, json_body, post, serving,
)

BANK = 'results/v2/current_multiregion_bank.json'
SHARED = {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}


def _answer(client, path: str, body: dict) -> tuple[int, str, str]:
    response = post(client, path, body)
    parsed = json_body(response)
    return response.status_code, parsed['error'], parsed['code']


def test_a_submission_without_the_base_model_data_is_a_refusal_that_names_the_package(
        tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """The fault the refusal replaces (the bank that cannot be read) is logged with its traceback first (finding 7 of
    the review of fix A), as every fault answered with a 500 is."""
    radius = tmp_path / 'radius'
    compute_root(radius)
    design = design_compute_root(tmp_path / 'design')
    for root, kind, request in ((radius, 'local-compute', REQUESTS['done']),
                                (design, 'design-evaluation', DESIGN_REQUESTS['done'])):
        (root / BANK).unlink()
        workspace = tmp_path / f'{kind}-workspace'
        workspace.mkdir()
        with serving(root, workspace) as (_, client):
            for endpoint in ('jobs', 'lookup'):
                caplog.clear()
                with caplog.at_level(logging.ERROR, logger='eeglayoutlab.server'):
                    assert _answer(client, f'/api/{kind}/{endpoint}', request)[:2] == (400, BASE_MISSING), \
                        (kind, endpoint)
                logged = [record for record in caplog.records
                          if record.getMessage() == 'job request failed while the base model data is not installed']
                assert len(logged) == 1 and logged[0].exc_info is not None, (kind, endpoint)
                assert BANK.rsplit('/', 1)[1] in ''.join(traceback.format_exception(*logged[0].exc_info)), \
                    (kind, endpoint)


LIBRARY_READS = ('/api/local-compute/library', '/api/electrode-editor/parents', '/api/source-reception/layouts')


def test_a_library_read_without_the_base_model_data_logs_its_fault_once(
        tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / 'root'
    compute_root(root)
    bank = (root / BANK).read_bytes()
    (root / BANK).unlink()
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    with serving(root, workspace) as (_, client):
        with caplog.at_level(logging.ERROR, logger='eeglayoutlab.server'):
            for _ in range(2):
                for path in LIBRARY_READS:
                    response = client.get(path)
                    assert (response.status_code, json_body(response)['error']) == (500, UNREADABLE), path
                # A library read that needs no bank answers between them, and the fault is still logged once.
                assert client.get('/api/electrode-editor/records').status_code == 200
        logged = [record for record in caplog.records if record.getMessage().startswith('library request failed')]
        assert len(logged) == 1 and logged[0].exc_info is not None, [record.getMessage() for record in logged]
        assert logged[0].getMessage().startswith('library request failed while the base model data is not installed')
        assert BANK.rsplit('/', 1)[1] in ''.join(traceback.format_exception(*logged[0].exc_info))

        # Installed again: the records are read without a restart.
        (root / BANK).write_bytes(bank)
        for path in LIBRARY_READS:
            assert client.get(path).status_code == 200, path


def test_a_shared_layout_without_its_heads_names_every_head_package_to_install(tmp_path: Path) -> None:
    root = tmp_path / 'root'
    compute_root(root)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    with serving(root, workspace) as (_, client):
        status, message, _ = _answer(client, '/api/local-compute/jobs',
                                     {**SHARED, 'design_head_ids': ['ixi013', 'ixi002']})
        assert status == 400
        assert message.startswith('共用布局至少需要两个已安装的设计头模，目前没有安装任何头模；未进行计算。安装命令：'
                                  'eeglayoutlab data install head-ixi002 head-ixi013'), message
        status, message, _ = _answer(client, '/api/local-compute/jobs', {**SHARED, 'design_head_ids': ['ixi002']})
        assert status == 400 and message.startswith('共用布局至少需要两个已安装的设计头模，目前没有安装任何头模')
        assert 'head-ixi002' in message

    # Two installed heads (their table pointers; the schema refuses before any is read): choosing fewer than two is
    # the person's to correct, with the schema's refusal.
    for head in ('ernie_xh', 'ixi002'):
        (root / f'results/v2/heads/{head}').mkdir(parents=True)
        (root / f'results/v2/heads/{head}/table.json').write_text('{}', encoding='utf-8')
    with serving(root, workspace) as (_, client):
        assert _answer(client, '/api/local-compute/jobs', {**SHARED, 'design_head_ids': ['ixi002']})[:2] == \
            (400, DESIGN_HEAD_IDS_VALUE)
