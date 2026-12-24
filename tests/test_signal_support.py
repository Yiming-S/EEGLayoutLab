"""Python handles its signals again after SimNIBS was loaded (``tests/signal_support.py``, ``tests/conftest.py``)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys

import pytest

import signal_support

TESTS = Path(__file__).resolve().parent
# In a process of its own: what the process does with the six signals as Python starts, once SimNIBS is loaded, and
# after ``restore``; then a write to a pipe that nobody reads.
CHILD = '''
import json, os, signal, sys
sys.path.insert(0, sys.argv[1])
import signal_support
actions = lambda: [signal_support.process_action(number) for number in signal_support.TAKEN]
seen = {'start': actions()}
from simnibs.mesh_tools import mesh_io
seen['loaded'] = actions()
signal_support.restore()
seen['restored'] = actions()
read, write = os.pipe()
os.close(read)
try:
    os.write(write, b'x')
except BrokenPipeError:
    seen['closed pipe'] = 'raises'
print(json.dumps(seen))
'''


def both(number: int) -> tuple[str, str]:
    return signal_support.process_action(number), signal_support.python_action(number)


def test_the_process_action_is_read_from_the_process_itself():
    assert both(signal.SIGPIPE) == ('ignore', 'ignore')  # as Python sets it when it starts
    before = signal.signal(signal.SIGUSR1, signal.SIG_IGN)
    try:
        assert both(signal.SIGUSR1) == ('ignore', 'ignore')
        signal.signal(signal.SIGUSR1, lambda number, frame: None)
        assert both(signal.SIGUSR1) == ('handler', 'handler')
    finally:
        signal.signal(signal.SIGUSR1, before)
    process, python = both(signal.SIGUSR1)
    assert process == python
    with pytest.raises(OSError):
        signal_support.process_action(10_000)


def test_restore_gives_python_its_signals_back_after_simnibs_was_loaded():
    if importlib.util.find_spec('simnibs') is None:
        pytest.skip('SimNIBS is not installed')
    done = subprocess.run([sys.executable, '-c', CHILD, str(TESTS)], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    names = [signal.Signals(number).name for number in signal_support.TAKEN]
    start, loaded = dict(zip(names, seen['start'])), dict(zip(names, seen['loaded']))
    assert start['SIGPIPE'] == 'ignore' and set(start.values()) <= {'default', 'ignore'}
    assert seen['restored'] == seen['start'] and seen['closed pipe'] == 'raises'
    # What this guards against: with SimNIBS 4.6.0 the import takes the six (SIGHUP only when it was not ignored
    # before Python started). A SimNIBS that leaves them alone makes ``restore`` do nothing, and this line is then
    # the one to drop.
    assert loaded['SIGPIPE'] == 'handler' and set(loaded.values()) <= {'handler', 'ignore'}


def test_simnibs_can_be_loaded_in_the_process_of_the_tests():
    pytest.importorskip('simnibs')
    from simnibs.mesh_tools import mesh_io  # noqa: F401 - PETSc starts here and takes the signals


def test_the_next_test_starts_with_pythons_own_handling():
    """After the test above loaded SimNIBS here (or any test before it did), ``tests/conftest.py`` has put Python's
    handling back: without that, the process would do something else with these signals than Python holds."""
    for number in signal_support.TAKEN:
        process, python = both(number)
        assert process == python, signal.Signals(number)
    assert signal_support.process_action(signal.SIGPIPE) == 'ignore'
