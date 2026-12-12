#!/usr/bin/env python3
"""Read one local radius-design request from stdin and emit NDJSON, without files.

With ``--serve`` (plan 0005 slice 11) the worker loads the forward bank once and then answers one request per stdin
line: after the load it emits ``{"type":"ready","served":0,...}``; for each line it emits the progress lines, the
result and ``{"type":"ready","served":n,"rss_peak_bytes":...}``; end of input ends it with status 0. A line over
8,192 characters or a request the validator refuses ends it with status 2, a failed computation with status 1, and a
failed write to stdout (its reader is gone) with status 3. Results are those of the one-request mode, apart from the
elapsed times; ``total_elapsed_seconds`` counts from the moment the line was read. ``rss_peak_bytes`` is null
where Python has no ``resource`` module (Windows); the one-request mode does not import it.

The input object (the stdin text, or one line in the serve mode) may carry the run's wall-clock limit,
``time_limit_seconds`` (batch 3; ``local_radius_compute.split_time_limit``): it is taken off before the request is
validated and passed to ``compute``, never part of the request. An invalid limit is an invalid request.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
import time

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[name] = "2"
sys.dont_write_bytecode = True

from threadpoolctl import threadpool_limits
import eeglayoutlab
from eeglayoutlab.adapters import data_files
from eeglayoutlab.workflows.local_radius_compute import split_time_limit, validate_request
from eeglayoutlab.workflows.radius_search import LocalRadiusComputer

# The scientific root R is the tree that holds ``src/eeglayoutlab``, the code this worker runs and its key hashes:
# two levels above the package as the import path names it, so that a root whose ``src`` is a link is still that
# root (the script took R from its own place in ``R/scripts``), and then its real path.
ROOT = Path(eeglayoutlab.__file__).parents[2].resolve()


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")), flush=True)


def main():
    started = time.perf_counter()
    try:
        payload = sys.stdin.read(8193)
        if len(payload) > 8192:
            raise ValueError("Request exceeds 8192 characters")
        raw, limit = split_time_limit(json.loads(payload))
        request = validate_request(raw)
    except (ValueError, TypeError) as error:
        emit({"type": "error", "code": "invalid_request", "message": str(error)})
        return 2
    def progress(**values):
        emit({"type": "progress", **values})
    try:
        with threadpool_limits(limits=2):
            computer = LocalRadiusComputer(data_files.from_environment(ROOT), progress)
            result = computer.compute(request, progress, time_limit_seconds=limit)
        result["total_elapsed_seconds"] = time.perf_counter() - started
        progress(stage="completed", message="本地计算完成" if result["status"] == "completed" else "本次预算未构造出完整布局", progress=1.)
        emit({"type": "result", "result": result})
        return 0
    except Exception as error:
        emit({"type": "error", "code": "compute_error", "message": str(error)})
        return 1


def send(value):
    """``emit`` for the serve mode: a reader that has gone away (the service stopped) ends the worker at once."""
    try:
        emit(value)
    except OSError:
        os._exit(3)


def rss_peak_bytes():
    """The peak resident set size, ``None`` where Python has no ``resource`` module (Windows): ``ru_maxrss`` is in
    bytes on macOS and in KiB on Linux. Imported here, so the one-request mode never needs the module."""
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


def serve():
    def progress(**values):
        send({"type": "progress", **values})
    with threadpool_limits(limits=2):
        loading = time.perf_counter()
        try:
            computer = LocalRadiusComputer(data_files.from_environment(ROOT), progress)
        except Exception as error:
            send({"type": "error", "code": "compute_error", "message": str(error)})
            return 1
        send({"type": "ready", "served": 0, "load_seconds": time.perf_counter() - loading,
              "rss_peak_bytes": rss_peak_bytes()})
        served = 0
        while True:
            line = sys.stdin.readline(8194)
            if not line:
                return 0
            started = time.perf_counter()
            try:
                if len(line) > 8193 or not line.endswith("\n"):
                    raise ValueError("Request exceeds 8192 characters")
                raw, limit = split_time_limit(json.loads(line))
                request = validate_request(raw)
            except (ValueError, TypeError) as error:
                send({"type": "error", "code": "invalid_request", "message": str(error)})
                return 2
            try:
                result = computer.compute(request, progress, time_limit_seconds=limit)
                result["total_elapsed_seconds"] = time.perf_counter() - started
                progress(stage="completed", message="本地计算完成" if result["status"] == "completed" else "本次预算未构造出完整布局", progress=1.)
                send({"type": "result", "result": result})
            except Exception as error:
                send({"type": "error", "code": "compute_error", "message": str(error)})
                return 1
            served += 1
            send({"type": "ready", "served": served, "rss_peak_bytes": rss_peak_bytes()})


if __name__ == "__main__":
    raise SystemExit(serve() if sys.argv[1:] == ["--serve"] else main())
