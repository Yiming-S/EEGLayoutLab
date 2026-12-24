"""Python's own handling of signals, after a library replaced it for the whole process.

SimNIBS starts PETSc when it is imported, and PETSc installs its own handler, in C, for twelve signals (SimNIBS
4.6.0): the faults, and SIGHUP, SIGPIPE, SIGQUIT, SIGTERM, SIGURG and SIGUSR1. Python does not see that:
``signal.getsignal`` still answers what Python set. From then on a write to a pipe whose reader has closed it does
not raise ``BrokenPipeError``: PETSc reports "Caught signal number 13" and ends the process with status 15. In the
tests that ended a whole run without a summary: ``tests/service/test_worker.py`` writes to such a pipe, and it did so
after ``tests/test_head_package.py`` had loaded SimNIBS in the same process.

``restore`` installs again what Python holds for those six signals; ``tests/conftest.py`` calls it around every
test once SimNIBS is loaded. The faults are left to PETSc: its report of one says as much as any other.
"""
from __future__ import annotations

import ctypes
import signal
import threading

# The signals PETSc takes that are not faults (those a platform lacks are left out).
TAKEN = tuple(getattr(signal, name) for name in ('SIGHUP', 'SIGPIPE', 'SIGQUIT', 'SIGTERM', 'SIGURG', 'SIGUSR1')
              if hasattr(signal, name))


def process_action(number: int) -> str:
    """What the process does with the signal ``number``, whoever set it (``sigaction``): ``'default'``,
    ``'ignore'`` or ``'handler'``."""
    libc = ctypes.CDLL(None, use_errno=True)
    libc.sigaction.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    current = ctypes.create_string_buffer(512)  # a struct sigaction begins with the handler on macOS and Linux
    if libc.sigaction(int(number), None, current) != 0:
        raise OSError(ctypes.get_errno(), f'sigaction({int(number)})')
    handler = ctypes.cast(current, ctypes.POINTER(ctypes.c_void_p)).contents.value or 0
    return {0: 'default', 1: 'ignore'}.get(handler, 'handler')


def python_action(number: int) -> str:
    """What Python holds for the signal ``number``, in the words of ``process_action``."""
    handler = signal.getsignal(number)
    return 'default' if handler is signal.SIG_DFL else 'ignore' if handler is signal.SIG_IGN else 'handler'


def restore() -> None:
    """Installs again what Python holds for ``TAKEN``. Python sets a handler only from its main thread, so
    elsewhere this does nothing."""
    if threading.current_thread() is not threading.main_thread():
        return
    for number in TAKEN:
        handler = signal.getsignal(number)
        if handler is not None:  # ``None``: set by other code before Python took notice, and not Python's to set
            signal.signal(number, handler)
