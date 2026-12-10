"""One recorder of the host's command line for each test of this directory (``cli_support.NodeCliRecorder``)."""
from __future__ import annotations

import pytest

from . import cli_support


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    if call.when == 'call':
        item.node_cli_test_passed = outcome.get_result().passed


@pytest.fixture(autouse=True)
def _node_cli_recorder(request, tmp_path):
    recorder = cli_support.NodeCliRecorder(request.node.nodeid.replace('tests/cli/', ''), tmp_path)
    cli_support._RECORDER = recorder
    yield
    cli_support._RECORDER = None
    if getattr(request.node, 'node_cli_test_passed', False):  # a failed test says what failed; its calls are not kept
        recorder.finish()
