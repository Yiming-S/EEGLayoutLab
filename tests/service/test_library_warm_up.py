"""The library warm-up of ``eeglayoutlab serve`` (``ServiceConfig.warm_library``, ``Service._warm_library``): once the
startup is complete, one library listing runs in a daemon thread, so that the first listing a page asks for finds
the records read. It holds up neither the startup nor the shutdown, a request that comes meanwhile waits for it
(``Library`` runs its calls one at a time) and then answers as without it, it writes nothing and says nothing when
it fails, and an application built without the flag, as the tests build it, never starts it; ``eeglayoutlab serve``
sets it."""
from __future__ import annotations

import concurrent.futures
import dataclasses
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from .key_parity_support import require

require('fastapi')
require('httpx')
require('pydantic')
require('uvicorn')

from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.server.app import Service, create_app  # noqa: E402

from .compute_support import compute_root  # noqa: E402
from .library_support import offline_datasets  # noqa: E402
from .service_support import loopback_client, service_config, synthetic_root  # noqa: E402

WARM_UP = 'library-warm-up'
LISTING = '/api/local-compute/library'


def service(tmp_path: Path, warm: bool) -> Service:
    root = tmp_path / 'root'
    if not root.exists():
        compute_root(root)
        offline_datasets(root)
    config = dataclasses.replace(service_config(root, None, tmp_path / 'workspace'),
                                 runtime=runtime_config(str(root), sys.executable, env={}), warm_library=warm)
    return create_app(config)


def tree(path: Path) -> dict[str, tuple[int, int]]:
    """Every file under ``path`` with its modification time and size."""
    return {str(file.relative_to(path)): (file.stat().st_mtime_ns, file.stat().st_size)
            for file in sorted(path.rglob('*')) if file.is_file()}


def warm_ups() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == WARM_UP]


def test_the_warm_up_lists_the_library_once_in_a_daemon_thread_and_holds_up_neither_startup_nor_shutdown(
        tmp_path, monkeypatch):
    # The answer of a service without the warm-up, for comparison.
    with loopback_client(service(tmp_path, warm=False)) as client:
        expected = client.get(LISTING)
    assert expected.status_code == 200, expected.text
    assert expected.json()['records'], 'the root lists records'
    root = tmp_path / 'root'
    before = tree(root)

    refresh, calls = Library.refresh, []
    entered, release = threading.Event(), threading.Event()

    def held(library: Library) -> None:
        # The warm-up's reading stops inside the library's lock until the test lets it go on.
        thread = threading.current_thread()
        calls.append((thread.name, thread.daemon))
        if thread.name == WARM_UP:
            entered.set()
            assert release.wait(30)
        refresh(library)

    monkeypatch.setattr(Library, 'refresh', held)
    app = service(tmp_path, warm=True)
    client = loopback_client(app)
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        with client:
            # The startup is complete although the warm-up has not finished.
            assert entered.wait(10)
            assert calls == [(WARM_UP, True)]
            assert client.get('/api/community/status').status_code == 200
            # A listing that comes meanwhile waits for the warm-up, then answers as without it.
            pending = pool.submit(client.get, LISTING)
            time.sleep(0.3)
            assert not pending.done()
            release.set()
            answer = pending.result(timeout=30)
            assert answer.status_code == 200
            assert answer.content == expected.content
            assert [name for name, _ in calls][0] == WARM_UP and len(calls) == 2
            for thread in warm_ups():
                thread.join(10)
            assert not warm_ups()
    assert tree(root) == before


def test_the_shutdown_does_not_wait_for_the_warm_up(tmp_path, monkeypatch):
    service(tmp_path, warm=False)  # builds the root
    entered, release = threading.Event(), threading.Event()
    refresh = Library.refresh

    def held(library: Library) -> None:
        if threading.current_thread().name == WARM_UP:
            entered.set()
            release.wait(30)
        refresh(library)

    monkeypatch.setattr(Library, 'refresh', held)
    try:
        with loopback_client(service(tmp_path, warm=True)):
            assert entered.wait(10)
            [thread] = warm_ups()
            assert thread.daemon
            started = time.monotonic()
        # The lifespan's shutdown is complete with the warm-up still reading.
        assert time.monotonic() - started < 5
        assert thread.is_alive()
    finally:
        release.set()
    thread.join(10)
    assert not thread.is_alive()


def test_a_failed_warm_up_says_nothing_and_the_request_reports_it(tmp_path, monkeypatch, caplog, capsys):
    service(tmp_path, warm=False)  # builds the root
    failures: list[str] = []
    done = threading.Event()

    def broken(library: Library) -> dict:
        if threading.current_thread().name == WARM_UP:
            done.set()
        raise OSError('unreadable root')

    monkeypatch.setattr(Library, 'list', broken)
    monkeypatch.setattr(threading, 'excepthook', lambda args: failures.append(str(args.exc_value)))
    caplog.set_level(logging.DEBUG, logger='eeglayoutlab')

    def logged() -> list[str]:
        return [record.getMessage() for record in caplog.records if record.name.startswith('eeglayoutlab')]

    with loopback_client(service(tmp_path, warm=True)) as client:
        assert done.wait(10)
        for thread in warm_ups():
            thread.join(10)
        assert logged() == [] and failures == []
        assert capsys.readouterr().err == ''
        answer = client.get(LISTING)
    assert answer.status_code == 500
    assert logged() == [f'library request failed: GET {LISTING}']


def test_an_application_built_without_the_flag_never_warms_up(tmp_path, monkeypatch):
    service(tmp_path, warm=False)  # builds the root
    calls: list[str] = []
    listing = Library.list

    def counted(library: Library) -> dict:
        calls.append(threading.current_thread().name)
        return listing(library)

    monkeypatch.setattr(Library, 'list', counted)
    app = service(tmp_path, warm=False)
    with loopback_client(app) as client:
        time.sleep(0.3)
        assert calls == [] and not warm_ups()
        assert client.get(LISTING).status_code == 200
    assert len(calls) == 1 and calls[0] != WARM_UP
    # The flag is off unless set: the command line sets it, the tests' configurations do not.
    assert service_config(tmp_path / 'root').warm_library is False


# eeglayoutlab serve, its warm-up reported, then stopped by a SIGTERM (the stop of a service that has started); a
# service that never warms up is stopped after 15 s all the same.
SERVE_WARMS_UP = """
import os, signal, sys, threading
from eeglayoutlab.cli import main as cli
from eeglayoutlab.server.app import Service
original = Service._warm_library
def warm(self):
    thread = original(self)
    print('warm-up', thread.name if thread is not None else None, flush=True)
    os.kill(os.getpid(), signal.SIGTERM)
    return thread
Service._warm_library = warm
timer = threading.Timer(15, os.kill, (os.getpid(), signal.SIGTERM))
timer.daemon = True
timer.start()
sys.exit(cli.main(sys.argv[1:]))
"""


def test_serve_sets_the_flag_and_starts_the_warm_up(tmp_path):
    root = synthetic_root(tmp_path / 'root')
    env = {name: value for name, value in os.environ.items() if not name.startswith('EEG_')}
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(Path(__file__).resolve().parents[2] / 'src'),
                                                      env.get('PYTHONPATH')]))
    result = subprocess.run([sys.executable, '-c', SERVE_WARMS_UP, 'serve', str(tmp_path / 'workspace'), '--root',
                             str(root), '--no-browser'], cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert f'warm-up {WARM_UP}' in result.stdout.splitlines() and 'Traceback' not in result.stderr, result.stderr
