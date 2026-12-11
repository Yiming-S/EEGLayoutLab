"""A warm radius worker (plan 0005 slice 11): one ``eeglayoutlab.workers.run_local_radius_compute --serve`` process answers
the runs of a sweep (since batch 2 any Ernie searches) one after another, so the forward bank is loaded once. A service
module: no part of an identity.

``await start_serve(executable, args, ...)`` spawns the process as ``jobs.worker.start_worker`` spawns a worker (the
shell off, a new session that leads its own process group, the same ``spawn`` hook for tests), with its input left
open, and returns a ``ServeWorker`` that has delivered nothing yet. ``worker.request(input, ...)`` hands one request
over (``JSON.stringify`` of it and a newline) and returns a ``ServeRequest``, which has the members
``jobs.radius.RadiusJobs`` uses of a ``jobs.worker.Worker``: ``pid``, ``child``, ``stop(reason)``, ``closed``,
``reason``, ``stderr`` and ``wait()``, and takes the same callbacks (``on_event``, ``on_log``, ``on_stderr``,
``on_error``, ``on_stop``, ``on_close``). Per request, as ``start_worker`` does per process:

- the timeout and the output bound count from the handoff; the first request's handoff is the spawn, so the load,
  its progress lines and its stderr belong to it (the load counts towards its timeout, as for a one-shot worker);
- the diagnostic is the stderr written since the handoff, its last 16,000 UTF-16 units, and the transport errors;
- ``ready`` lines are the protocol's, never events; a request completes, with status 0 and no signal, when a
  ``ready`` follows its ``result``;
- ``stop(reason)`` (first reason wins) stops the whole process: SIGTERM to its group, SIGKILL ``kill_after`` seconds
  later. If the process closes during a request, the request gets the real exit status once the whole group has
  exited; completion is forced ``timeout + 2 * kill_after`` after the handoff, as ``start_worker`` forces it.

``retire()`` ends an idle worker: its input is closed (the worker exits at the end of its input), the group gets
SIGTERM ``kill_after`` seconds later if it is still there and SIGKILL ``kill_after`` after that; ``kill()`` closes the
input and sends SIGTERM at once (the service's synchronous stop). Either is forced complete ``3 * kill_after`` after it
was asked for. ``closed`` and ``wait_closed()`` tell when the process and its group are gone; ``on_exit(worker)`` is
called then. ``served`` counts the requests handed over; ``rss_peak_bytes`` is the last peak the worker reported;
``fingerprint`` and ``data_prior`` (the prior whose engine the process holds) are the caller's.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import signal as signals
from typing import Any, Callable, Optional, Sequence

from ..schemas import jsjson
from .identity import UNDEFINED
from .worker import (KILL_AFTER_SECONDS, GROUP_POLL_SECONDS, LOG_LIMIT, STDERR_LIMIT, Outcome, WorkerError,
                     _StringDecoder, _code, _spawn, _tail, _utf8)

__all__ = ['SERVE_ARGUMENT', 'ServeRequest', 'ServeWorker', 'start_serve']

SERVE_ARGUMENT = '--serve'
_log = logging.getLogger(__name__)


class ServeRequest:
    """One request of a ``ServeWorker``: a ``jobs.worker.Worker`` as its caller sees it."""

    def __init__(self, worker: 'ServeWorker', ordinal: int, *, timeout: float, max_output_bytes: int,
                 callbacks: dict[str, Optional[Callable]]):
        loop = worker._loop
        self._worker = worker
        self.ordinal = ordinal
        """1 for the request that spawned its worker, n for the n-th request of the same process."""
        self._callbacks = callbacks
        self._max_output_bytes = max_output_bytes
        self._bytes = 0
        self._diagnostic = ''
        self._reason: Optional[str] = None
        self._closed = False
        self._result: Any = UNDEFINED
        self._result_seen = False
        self._error: Optional[str] = None
        self._done: asyncio.Future = loop.create_future()
        self._timer: Optional[asyncio.TimerHandle] = loop.call_later(timeout, self.stop, 'timeout')
        self._bound: Optional[asyncio.TimerHandle] = (
            loop.call_later(timeout + 2 * worker._kill_after, worker._give_up) if worker.process_group else None)

    @property
    def child(self) -> Any:
        return self._worker.child

    @property
    def pid(self) -> Optional[int]:
        return self._worker.pid

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def reason(self) -> Optional[str]:
        return self._reason

    @property
    def stderr(self) -> str:
        return self._diagnostic

    def stop(self, reason: str) -> bool:
        """``False`` when closed or already stopping; else the worker process is stopped (SIGTERM, SIGKILL later)."""
        if self._closed or self._reason:
            return False
        self._reason = reason
        self._call('stop', reason)
        self._worker._terminate()
        return True

    async def wait(self) -> Outcome:
        return await asyncio.shield(self._done)

    def _call(self, name: str, *args: Any) -> None:
        callback = self._callbacks.get(name)
        if callback is None:
            return
        try:
            callback(*args)
        except Exception:
            _log.exception('serve worker %s callback failed', name)

    def append_diagnostic(self, text: str) -> None:
        self._diagnostic = _tail(self._diagnostic + text, STDERR_LIMIT)
        self._call('stderr', self._diagnostic)

    def _report_error(self, error: WorkerError) -> None:
        self._error = error.message
        self.append_diagnostic(error.message)
        self._call('error', error)

    def _complete(self, code: Optional[int], signal: Optional[str], escaped: bool = False) -> None:
        if self._closed:
            return
        self._closed = True
        for timer in (self._timer, self._bound):
            if timer is not None:
                timer.cancel()
        self._timer = self._bound = None
        self._call('close', code, signal)
        if not self._done.done():
            self._done.set_result(Outcome(code=code, signal=signal, reason=self._reason, stderr=self._diagnostic,
                                          result=self._result, error=self._error, escaped=escaped))


class ServeWorker:
    """The warm process and its protocol (see the module docstring)."""

    def __init__(self, loop: asyncio.AbstractEventLoop, *, kill_after: float, process_group: bool,
                 on_exit: Optional[Callable[['ServeWorker'], None]] = None):
        self._loop = loop
        self._kill_after = kill_after
        self.process_group = process_group
        self._on_exit = on_exit
        self.child: Any = None
        self.handle: Optional[ServeRequest] = None
        self.served = 0
        self.rss_peak_bytes: Optional[int] = None
        self.load_seconds: Optional[float] = None
        self.fingerprint: Optional[str] = None
        self.data_prior: Optional[str] = None
        """Set by the caller (batch 2): ``JSON.stringify`` of the data prior it has computed with, if any."""
        self.retire_after = False
        """Set by the caller: retire once the request in progress has ended."""
        self._stdout = _StringDecoder()
        self._stderr = _StringDecoder()
        self._buffer = ''
        self._resumed = False
        self._stopping = False
        self._retiring = False
        self._drop_output = False
        self._close_seen = False
        self._closed = False
        self._escaped = False
        self._status: tuple[Optional[int], Optional[str]] = (None, None)
        self._timers: list[asyncio.TimerHandle] = []
        self._group_timer: Optional[asyncio.TimerHandle] = None
        self._done: asyncio.Future = loop.create_future()

    # --- State -------------------------------------------------------------------------------------------------

    @property
    def pid(self) -> Optional[int]:
        pid = getattr(self.child, 'pid', None)
        return pid if isinstance(pid, int) and not isinstance(pid, bool) else None

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def busy(self) -> bool:
        return self.handle is not None

    @property
    def usable(self) -> bool:
        """The process can take another request: it runs, nothing stops or retires it."""
        return not (self._closed or self._close_seen or self._stopping or self._retiring or self.child is None)

    async def wait_closed(self) -> None:
        await asyncio.shield(self._done)

    # --- Requests ----------------------------------------------------------------------------------------------

    def request(self, input: Any, *, timeout: float, max_output_bytes: int,
                on_event: Optional[Callable[[dict, Callable[[str], None]], None]] = None,
                on_log: Optional[Callable[[str], None]] = None,
                on_stderr: Optional[Callable[[str], None]] = None,
                on_error: Optional[Callable[[WorkerError], None]] = None,
                on_stop: Optional[Callable[[str], None]] = None,
                on_close: Optional[Callable[[Optional[int], Optional[str]], None]] = None) -> ServeRequest:
        """Hands ``input`` over; raises ``RuntimeError`` when the worker is busy or cannot take a request."""
        if not self.usable or self.handle is not None:
            raise RuntimeError('The warm radius worker cannot take a request.')
        self.served += 1
        handle = ServeRequest(self, self.served, timeout=timeout, max_output_bytes=max_output_bytes,
                              callbacks={'event': on_event, 'log': on_log, 'stderr': on_stderr, 'error': on_error,
                                         'stop': on_stop, 'close': on_close})
        self.handle = handle
        try:
            self.child.write(_utf8(input if isinstance(input, str) else jsjson.stringify(input)) + b'\n')
        except Exception as error:
            handle._report_error(error if isinstance(error, WorkerError) else WorkerError(str(error)))
            handle.stop('input_error')
        if not self._resumed:
            self._resumed = True
            self.child.resume()
        return handle

    def retire(self) -> None:
        """Ends the worker once it has read the end of its input; SIGTERM and SIGKILL follow if it does not."""
        if self._closed or self._retiring:
            return
        self._retiring = True
        self._close_input()
        self._timers.append(self._loop.call_later(self._kill_after, self._terminate))
        self._timers.append(self._loop.call_later(3 * self._kill_after, self._give_up))

    def kill(self) -> None:
        """The service's synchronous stop: end of input and SIGTERM now, SIGKILL ``kill_after`` later."""
        if self._closed:
            return
        if not self._retiring:
            self._retiring = True
            self._close_input()
            self._timers.append(self._loop.call_later(3 * self._kill_after, self._give_up))
        self._terminate()

    def _close_input(self) -> None:
        close = getattr(self.child, 'close_input', None)
        if close is None:
            return
        try:
            close()
        except Exception:  # noqa: BLE001 - a pipe already gone needs no end
            pass

    def _terminate(self) -> None:
        if self._closed or self._stopping:
            return
        self._stopping = True
        self._signal('SIGTERM')
        self._timers.append(self._loop.call_later(self._kill_after, self._signal, 'SIGKILL'))

    # --- Signals and the group -------------------------------------------------------------------------------

    def _signal(self, name: str) -> None:
        if self._closed:
            return
        try:
            pid = self.pid
            if self.process_group and pid is not None:
                os.killpg(pid, getattr(signals, name))
            else:
                self.child.kill(name)
        except ProcessLookupError:
            pass
        except OSError as error:
            if self.handle is not None:
                self.handle._report_error(WorkerError(f'kill {_code(error.errno)}', _code(error.errno)))

    def _group_alive(self) -> bool:
        pid = self.pid
        if not self.process_group or pid is None:
            return False
        try:
            os.killpg(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            return True

    def _poll_group(self) -> None:
        if self._closed:
            return
        if not self._group_alive():
            self._complete()
        else:
            self._group_timer = self._loop.call_later(GROUP_POLL_SECONDS, self._poll_group)

    def _complete(self) -> None:
        if self._closed:
            return
        self._closed = True
        for timer in (*self._timers, self._group_timer):
            if timer is not None:
                timer.cancel()
        code, signal = self._status
        handle, self.handle = self.handle, None
        if handle is not None:
            handle._complete(code, signal, self._escaped)
        if not self._done.done():
            self._done.set_result(None)
        if self._on_exit is not None:
            try:
                self._on_exit(self)
            except Exception:  # noqa: BLE001 - the transport is done either way
                _log.exception('serve worker exit callback failed')

    def _give_up(self) -> None:
        """The bound: stop waiting for outputs held outside the group and for members that cannot be killed."""
        if self._closed:
            return
        self._escaped = True
        self._signal('SIGKILL')
        if not self._close_seen:
            abandon = getattr(self.child, 'abandon', None)
            status = abandon() if abandon is not None else (None, None)
            self._close_seen = True
            self._status = status
            if not self._drop_output:
                self._parse(self._buffer + self._stdout.end())
            self._buffer = ''
            tail = self._stderr.end()
            if self.handle is not None:
                self.handle.append_diagnostic(tail)
        self._complete()

    # --- The child's events -------------------------------------------------------------------------------------

    def _ready(self, event: dict) -> None:
        peak = event.get('rss_peak_bytes')
        if jsjson.is_integer(peak):
            self.rss_peak_bytes = int(peak)
        load = event.get('load_seconds')
        if jsjson.is_number(load):
            self.load_seconds = float(load)

    def _parse(self, line: str) -> None:
        if not jsjson.js_trim(line):
            return
        handle = self.handle
        try:
            event = jsjson.parse(line)
        except Exception:
            event = None
        if not isinstance(event, dict):
            if handle is not None:
                handle._call('log', jsjson.slice_utf16(line, LOG_LIMIT))
            return
        if event.get('type') == 'ready':
            self._ready(event)
            if handle is not None and handle._result_seen:
                self.handle = None
                handle._complete(0, None)
            return
        if handle is None:
            return
        if event.get('type') == 'result':
            handle._result = event.get('result', UNDEFINED)
            handle._result_seen = True
        handle._call('event', event, handle.append_diagnostic)

    def feed_stdout(self, chunk: bytes) -> None:
        if not chunk or self._close_seen or self._drop_output:
            return
        handle = self.handle
        if handle is not None:
            handle._bytes += len(chunk)
            if handle._bytes > handle._max_output_bytes:
                self._drop_output = True
                handle.stop('output_limit')
                return
        text = self._stdout.write(bytes(chunk))
        self._buffer += text
        if '\n' in text:
            lines = self._buffer.split('\n')
            self._buffer = lines.pop()
            for line in lines:
                self._parse(line)

    def feed_stderr(self, chunk: bytes) -> None:
        if chunk and not self._close_seen:
            text = self._stderr.write(bytes(chunk))
            if self.handle is not None:
                self.handle.append_diagnostic(text)

    def feed_error(self, error: BaseException) -> None:
        error = error if isinstance(error, WorkerError) else WorkerError(str(error))
        if self.handle is not None:
            self.handle._report_error(error)

    def feed_stdin_error(self, error: BaseException) -> None:
        error = error if isinstance(error, WorkerError) else WorkerError(str(error))
        if self.handle is not None:
            self.handle._report_error(error)
            self.handle.stop('input_error')
        else:
            self._terminate()

    def feed_close(self, code: Optional[int], signal: Optional[str]) -> None:
        if self._close_seen:
            return
        self._close_seen = True
        self._status = (code, signal)
        if not self._drop_output:
            self._parse(self._buffer + self._stdout.end())
        self._buffer = ''
        tail = self._stderr.end()
        if self.handle is not None:
            self.handle.append_diagnostic(tail)
        if self._group_alive():
            self._signal('SIGTERM')
            self._timers.append(self._loop.call_later(self._kill_after, self._signal, 'SIGKILL'))
            self._group_timer = self._loop.call_later(GROUP_POLL_SECONDS, self._poll_group)
        else:
            self._complete()


async def start_serve(executable: str, args: Sequence[str], *, cwd: Optional[str] = None,
                      env: Optional[dict] = None, kill_after: float = KILL_AFTER_SECONDS,
                      spawn: Optional[Callable] = None,
                      on_exit: Optional[Callable[[ServeWorker], None]] = None) -> ServeWorker:
    """Spawns ``[executable, *args]`` with its three streams piped; raises ``SpawnError`` where ``start_worker`` does
    (a reported spawn error arrives as the first request's error and close, as for a one-shot worker)."""
    loop = asyncio.get_running_loop()
    worker = ServeWorker(loop, kill_after=kill_after, process_group=spawn is None and os.name == 'posix',
                         on_exit=on_exit)
    options = {'cwd': cwd, 'env': env, 'stdio': ['pipe', 'pipe', 'pipe'], 'detached': worker.process_group,
               'shell': False}
    if spawn is None:
        child = await _spawn(worker, executable, list(args), options)
    else:
        child = spawn(worker, executable, list(args), options)
        if inspect.isawaitable(child):
            child = await child
    worker.child = child
    return worker
