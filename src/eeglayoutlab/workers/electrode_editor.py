#!/usr/bin/env python3
"""The worker of the electrode editor: ``{request, parent}`` on stdin, JSON lines of progress, then the result or an
error. One thread. Implementation: eeglayoutlab.workflows.electrode_editor."""
import os
import sys

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True

from eeglayoutlab.workflows import electrode_editor  # noqa: E402 - after the thread variables

if __name__ == '__main__':
    raise SystemExit(electrode_editor.main())
