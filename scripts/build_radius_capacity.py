#!/usr/bin/env python3
"""Build configs/radius_capacity.json, the radius search's region capacity bounds at 6, 8, 10 and 12 mm spacing.

Plan 0005 slice 9: for each region site, radius cap and spacing, the number of electrodes one region can hold, from
below (the search's maximin construction) and from above (a clique cover and a linear relaxation); see
src/eeglayoutlab/workflows/radius_capacity.py. It reads the candidate bank and surface admission of --root and
writes no file there; the table names the digests of their two pointer files, and the service ignores it once
they change. About a minute on one core.

    .venv/bin/python scripts/build_radius_capacity.py --root . --out configs/radius_capacity.json
    .venv/bin/python scripts/build_radius_capacity.py --root . --check configs/radius_capacity.json
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_key, "1")
SOURCE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE_ROOT / "src"))

from eeglayoutlab.workflows import radius_capacity as rc  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=".", help="scientific root holding results/v2 (read only)")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", help="where to write the table")
    target.add_argument("--check", help="rebuild and compare with this table; exit 1 when it differs")
    args = parser.parse_args(argv)
    started = time.perf_counter()
    table = rc.build(args.root, progress=lambda site, radius: print(
        f"{site} {radius} mm {time.perf_counter() - started:.1f}s", file=sys.stderr, flush=True) if radius == 80 else None)
    if args.check:
        stored = json.loads(Path(args.check).read_text())
        if stored != table:
            print(f"{args.check} differs from the table of {args.root}", file=sys.stderr)
            return 1
        print(f"{args.check} matches ({time.perf_counter() - started:.1f}s)")
        return 0
    rc.write(table, args.out)
    print(f"wrote {args.out} ({time.perf_counter() - started:.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
