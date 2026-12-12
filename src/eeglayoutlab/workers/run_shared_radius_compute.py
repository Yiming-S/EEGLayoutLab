#!/usr/bin/env python3
"""Read one shared radius request from stdin and emit progress and its result as NDJSON."""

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
from eeglayoutlab.workflows.local_radius_compute import split_time_limit
from eeglayoutlab.workflows.head_search import HeadSearchRefusal
from eeglayoutlab.workflows.shared_radius_search import compute_shared_radius, split_request

# The scientific root R is the tree that holds ``src/eeglayoutlab``, the code this worker runs and its key hashes:
# two levels above the package as the import path names it, so that a root whose ``src`` is a link is still that
# root (the script took R from its own place in ``R/scripts``), and then its real path.
ROOT = Path(eeglayoutlab.__file__).parents[2].resolve()


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")), flush=True)


def parse_head_roots(args, head_ids):
    roots = {}
    if len(args) % 2 or any(flag != "--head-root" for flag in args[::2]):
        raise ValueError("usage: run_shared_radius_compute.py [--head-root ID=ABSOLUTE_PATH]... < request.json")
    if args:
        from eeglayoutlab.workflows import personal_head

        for item in args[1::2]:
            head_id, separator, path = item.partition("=")
            if not separator or not Path(path).is_absolute() or head_id not in head_ids or head_id in roots:
                raise ValueError("each --head-root needs a distinct design head ID and an absolute path")
            root = personal_head.head_root(path)
            if root.name != head_id:
                raise ValueError(personal_head.MISMATCH)
            roots[head_id] = root
    return roots


def main(argv=None):
    started = time.perf_counter()
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        payload = sys.stdin.read(8193)
        if len(payload) > 8192:
            raise ValueError("Request exceeds 8192 characters")
        raw, limit = split_time_limit(json.loads(payload))
        head_ids, _ = split_request(raw)
        head_roots = parse_head_roots(args, head_ids)
    except (ValueError, TypeError) as error:
        emit({"type": "error", "code": "invalid_request", "message": str(error)})
        return 2

    def progress(**values):
        emit({"type": "progress", **values})

    try:
        with threadpool_limits(limits=2):
            result = compute_shared_radius(data_files.from_environment(ROOT), raw, head_roots, progress, time_limit_seconds=limit)
        result["total_elapsed_seconds"] = time.perf_counter() - started
        message = "本地计算完成" if result["status"] == "completed" else result["message"]
        progress(stage="completed", message=message, progress=1.0)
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
