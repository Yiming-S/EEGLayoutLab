#!/usr/bin/env python3
"""Read one radius-search request on another head from stdin and emit NDJSON, without files (plan 0005 slice 15).

The request is a radius request with ``head_id`` (``eeglayoutlab.workflows.head_search``). ``--head-root P`` reads the
head from a personal head's folder P (``personal_head.head_root``; the request's ``head_id`` must be P's name), else
from this root. One request per process (no ``--serve``). Lines: the loading progress, ``{"type": "progress", "stage":
"head", ...}``, the search's progress, then ``{"type": "result", "result": ...}``. A request the validator refuses
ends with ``{"type": "error", "code": "invalid_request", "message": ...}`` and status 2; a head or request the search
refuses before it runs (``head_search.HEAD_REFUSAL_CODES``) with ``{"type": "error", "code": ..., "site": ...,
"kept": ..., "needed": ..., "candidates": ..., "share": ...}`` (numbers and a site code only) and status 2; any other
failure with ``{"type": "error", "code": "compute_error", "message": ...}`` and status 1. The input object may carry
the run's wall-clock limit, ``time_limit_seconds`` (batch 3; ``local_radius_compute.split_time_limit``), which is
taken off before the request is split and validated.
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
from eeglayoutlab.workflows.head_search import HeadRadiusComputer, HeadSearchRefusal, split_request

# The scientific root R is the tree that holds ``src/eeglayoutlab``, the code this worker runs and its key hashes:
# two levels above the package as the import path names it, so that a root whose ``src`` is a link is still that
# root (the script took R from its own place in ``R/scripts``), and then its real path.
ROOT = Path(eeglayoutlab.__file__).parents[2].resolve()


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")), flush=True)


def main(argv=None):
    started = time.perf_counter()
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        head_root = None
        if args:
            if len(args) != 2 or args[0] != "--head-root":
                raise ValueError("usage: run_head_radius_compute.py [--head-root P] < request.json")
            from eeglayoutlab.workflows import personal_head
            head_root = personal_head.head_root(args[1])
        payload = sys.stdin.read(8193)
        if len(payload) > 8192:
            raise ValueError("Request exceeds 8192 characters")
        raw, limit = split_time_limit(json.loads(payload))
        head_id, ernie_raw = split_request(raw)
        request = validate_request(ernie_raw)
        if head_root is not None and head_id != head_root.name:
            raise ValueError(personal_head.MISMATCH)
    except (ValueError, TypeError) as error:
        emit({"type": "error", "code": "invalid_request", "message": str(error)})
        return 2

    def progress(**values):
        emit({"type": "progress", **values})
    try:
        with threadpool_limits(limits=2):
            computer = HeadRadiusComputer(data_files.from_environment(ROOT), head_id, request.get("min_spacing_mm", 4), head_root, progress)
            refused = computer.refusal(request)
            if refused is not None:
                raise HeadSearchRefusal(refused)
            result = computer.compute(raw, progress, time_limit_seconds=limit)
        result["total_elapsed_seconds"] = time.perf_counter() - started
        progress(stage="completed", message="本地计算完成" if result["status"] == "completed" else "本次预算未构造出完整布局", progress=1.)
        emit({"type": "result", "result": result})
        return 0
    except HeadSearchRefusal as refusal:
        emit({"type": "error", **refusal.event})
        return 2
    except Exception as error:
        emit({"type": "error", "code": "compute_error", "message": str(error)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
