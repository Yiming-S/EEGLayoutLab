"""Interpreter identity for cache keys: Node's ``runtime/python-fingerprint.mjs``.

``runtime_identity`` is the ``runtime`` member of the design, editor, signal-reception v2, radius and head-search
identities since phase 4, slice 10: the platform and the numerical distributions of the interpreter by version and
build, read by a file of the scientific root that the service runs under that interpreter.

``python_fingerprint`` is the Node host's rule, kept for the comparisons with its recorded answers (which install
it in place of ``runtime_identity``): ``{machine, numpy, python, scipy, system}`` of the interpreter, memoized per
interpreter string for the life of the process.
"""
from __future__ import annotations

import errno
import os
import selectors
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional

from ..schemas import jsjson

__all__ = ['PROBE', 'RUNTIME_SCRIPT', 'python_fingerprint', 'runtime_identity']

# The file that reads the runtime of a key in the interpreter that computes (phase 4, slice 10): code of the
# scientific root, which the service runs and does not import (``eeglayoutlab.adapters.runtime_identity``).
RUNTIME_SCRIPT = 'src/eeglayoutlab/adapters/runtime_identity.py'

PROBE = '\n'.join([
    'import json, platform, sys',
    'versions = {}',
    'for name in ("numpy", "scipy"):',
    '    try:',
    '        versions[name] = __import__(name).__version__',
    '    except Exception:',
    '        versions[name] = None',
    'print(json.dumps({"python": sys.version.split()[0], "system": platform.system(), "machine": platform.machine(), **versions}, sort_keys=True))',
])

# execFileSync's defaults: output beyond maxBuffer (1 MiB) fails the call.
_TIMEOUT_SECONDS = 30
_MAX_BUFFER = 1024 * 1024
_READ_SIZE = 65536


# glibc's execvp goes on to the next PATH entry after these errors (and remembers EACCES); any other error ends it.
_EXECVP_SKIP = frozenset({errno.EACCES, errno.ENOENT, errno.ESTALE, errno.ENOTDIR, errno.ENODEV, errno.ETIMEDOUT})


def _exec_file(candidate: str, argv: list[str], options: dict) -> subprocess.Popen:
    """One ``execve`` of glibc's ``execvp``: a file without a ``#!`` line or binary header (``ENOEXEC``) is run
    again with ``/bin/sh``."""
    try:
        return subprocess.Popen(argv, executable=candidate, **options)
    except OSError as error:
        if error.errno != errno.ENOEXEC:
            raise
    return subprocess.Popen(['/bin/sh', candidate, *argv[1:]], **options)


def _spawn(argv: list[str], platform: str) -> subprocess.Popen:
    """libuv's spawn of ``argv``.

    On macOS libuv uses ``posix_spawn``, and Python's own search is kept. Elsewhere it calls ``execvp``, which
    Python's ``subprocess`` does not reproduce: it tries every PATH entry and reports the first error that is not
    ``ENOENT``, and it never runs a file without a ``#!`` line. glibc's ``execvp`` takes the first entry it can
    execute, skipping ``EACCES`` (a directory, a file without the x bit), and runs a file without a ``#!`` line
    with ``/bin/sh``. So off macOS the search is glibc's: PATH (``/bin:/usr/bin`` when unset), an empty entry
    being the working directory.
    """
    options = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.PIPE, 'stderr': subprocess.DEVNULL}
    if platform == 'darwin':
        return subprocess.Popen(argv, **options)
    name = argv[0]
    if '/' in name:
        return _exec_file(name, argv, options)
    if not name:
        raise OSError(errno.ENOENT, os.strerror(errno.ENOENT), name)
    denied = False
    for directory in os.environ.get('PATH', os.defpath).split(':'):
        candidate = f'{directory}/{name}' if directory else f'./{name}'
        try:
            return _exec_file(candidate, argv, options)
        except OSError as error:
            if error.errno not in _EXECVP_SKIP:
                raise
            denied = denied or error.errno == errno.EACCES
    number = errno.EACCES if denied else errno.ENOENT
    raise OSError(number, os.strerror(number), name)


def _run(python: str, args: list[str], platform: str = sys.platform) -> str:
    """``execFileSync(python, args, {encoding: 'utf8', timeout: 30000, stdio: ['ignore', 'pipe', 'ignore']})``.

    Fails, as Node's call throws, on a non-zero exit or a signal, after 30 s, and as soon as stdout passes 1 MiB:
    the child is killed then, so an interpreter that floods its output is never buffered in full.
    """
    deadline = time.monotonic() + _TIMEOUT_SECONDS
    with _spawn([python, *args], platform) as process:
        try:
            chunks: list[bytes] = []
            size = 0
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(python, _TIMEOUT_SECONDS)
                    if not selector.select(remaining):
                        continue
                    chunk = os.read(process.stdout.fileno(), _READ_SIZE)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > _MAX_BUFFER:
                        raise OSError(errno.ENOBUFS, 'stdout maxBuffer length exceeded')
                    chunks.append(chunk)
            returncode = process.wait(timeout=max(deadline - time.monotonic(), 0))
        except BaseException:
            process.kill()
            raise
    if returncode != 0:
        raise subprocess.CalledProcessError(returncode, python)
    return b''.join(chunks).decode('utf-8', errors='replace')


_memo: dict[str, Any] = {}


def python_fingerprint(python: str, run: Optional[Callable[[str, list[str]], str]] = None) -> Any:
    """``JSON.parse`` of the probe's last output line (keys machine, numpy, python, scipy, system), or
    ``{'python': None}`` when the interpreter cannot be run or prints anything else."""
    if python not in _memo:
        try:
            output = (run or _run)(python, ['-I', '-c', PROBE])
            value = jsjson.parse(jsjson.js_trim(str(output)).split('\n')[-1])
        except Exception:
            value = {'python': None}
        _memo[python] = value
    return _memo[python]


_runtime_memo: dict[tuple, tuple] = {}
_runtime_lock = threading.Lock()
# How long an interpreter that could not give its runtime is not asked again.
_FAILURE_SECONDS = 60.0


def _stamps(paths: Any) -> tuple:
    """What ``os.stat`` says of each path now: device, inode, size and the two times; ``None`` where nothing is."""
    found = []
    for path in paths:
        try:
            info = os.stat(path)
            found.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        except OSError:
            found.append(None)
    return tuple(found)


def runtime_identity(python: str, root: Optional[str] = None, fem: bool = False,
                     run: Optional[Callable[[str, list[str]], str]] = None) -> Any:
    """The ``runtime`` member of an identity (phase 4, slice 10; design 0003, sections 3 and 4): ``{platform,
    distributions}`` of the interpreter ``python``, read in that interpreter by the root's own file
    (``RUNTIME_SCRIPT``, run as ``python -I <file> [--fem]``): the conda name of the platform, and the numerical
    distributions by version and build, with those of FEM for ``fem``. No path is in it. The file is run with the
    import path a worker has (``-P``: the file's own directory is not on it; the environment is the service's, as a
    worker's is), so it reads the distributions a worker imports. An interpreter that cannot be run, or that prints
    anything else, gives ``{'python': None}``.

    The answer is remembered for ``(python, root, fem)`` while the file, the interpreter (when it is given by an
    absolute path) and the directories the file says it read (the conda records, the site directories) keep their
    stamps: an upgrade in place is seen at the next call. An answer that names a distribution by the digest of
    its files (one installed from a directory) is not remembered, since no stamp tells that one of those files
    changed; a failure is remembered for a minute, then the interpreter is asked again. One thread asks at a time."""
    from . import nodepath

    from . import launch  # the file is in the code tree C of the root (phase 4, slice 13)

    script = launch.path(nodepath.resolve(root if root is not None else '.'), RUNTIME_SCRIPT)
    key = (python, script, bool(fem))
    with _runtime_lock:
        known = _runtime_memo.get(key)
        if known is not None and known[0] == _stamps(known[1]) and (known[3] is None or time.monotonic() < known[3]):
            return known[2]
        fixed = [script, *([python] if os.path.isabs(python) else [])]
        try:
            output = (run or _run)(python, ['-P', script, *(['--fem'] if fem else [])])
            answer = jsjson.parse(jsjson.js_trim(str(output)).split('\n')[-1])
            value, watch = answer['runtime'], [*fixed, *answer['watch']]
            if (not isinstance(value, dict) or not isinstance(value.get('distributions'), dict)
                    or not isinstance(value.get('platform'), str)):
                raise ValueError('not a runtime')
            expires = None
        except Exception:
            value, watch, expires = {'python': None}, fixed, time.monotonic() + _FAILURE_SECONDS
        if expires is None and any(' files:' in str(text) for text in value['distributions'].values()):
            _runtime_memo.pop(key, None)
        else:
            _runtime_memo[key] = (_stamps(watch), watch, value, expires)
        return value
