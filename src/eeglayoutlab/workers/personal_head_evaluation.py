#!/usr/bin/env python3
"""Design evaluation on a personal head (plan 0005 slice 14): ``--head-root P``, the request on stdin. One thread.
Implementation: eeglayoutlab.workflows.personal_head."""
import os
import sys

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True

from eeglayoutlab.workflows import personal_head  # noqa: E402 - after the thread variables

if __name__ == '__main__':
    raise SystemExit(personal_head.main())
