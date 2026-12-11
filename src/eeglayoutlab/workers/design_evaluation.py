#!/usr/bin/env python3
"""The worker of a coordinate evaluation: the request on stdin, JSON lines of progress, then the result or an error.
One thread. Implementation: eeglayoutlab.workflows.design_evaluation."""
import os
import sys

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True

from eeglayoutlab.workflows import design_evaluation  # noqa: E402 - after the thread variables

if __name__ == '__main__':
    raise SystemExit(design_evaluation.main())
