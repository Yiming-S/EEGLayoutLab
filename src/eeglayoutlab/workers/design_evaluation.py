#!/usr/bin/env python3
"""The worker of a coordinate evaluation: the request on stdin, JSON lines of progress, then the result or an error.
One thread. Implementation: eeglayoutlab.workflows.design_evaluation.

Plan 0006, slice 7: it runs the plugins the service selected for the job, named in ``EEGLAYOUTLAB_EXTENSIONS``
(``adapters.extensions.running``, which loads and checks them); without that variable no plugin is loaded. It imports
``eeglayoutlab.plugins``, the interface a plugin imports, at the top, so that module is in its code and every key of
the evaluation holds it. When a plugin is selected, before any plugin's code is imported, its event lines move to a
descriptor of their own and standard output (the descriptor and ``sys.stdout``) is standard error's for the rest of
the process, as in the probe (``extension_probe``): nothing a plugin writes, buffered or not, at any time, is an
event. A run without plugins writes its events to standard output, as before."""
import json
import os
import sys

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True

import eeglayoutlab.plugins  # noqa: E402,F401 - the interface of plugins is code of this worker (plan 0006, slice 7)
from eeglayoutlab.adapters.extensions import running  # noqa: E402
from eeglayoutlab.workflows import design_evaluation  # noqa: E402 - after the thread variables


def selected_plugins():
    """The plugins the service selected for this job (``None`` for none), taken off the environment so that nothing
    the job starts inherits them."""
    text = os.environ.pop(running.ENVIRONMENT, None)
    return None if text is None else running.Plugins.from_payload(json.loads(text))


def private_events():
    """The event stream on a descriptor of its own (a copy of standard output's), with descriptor 1 and
    ``sys.stdout`` standard error's from now on."""
    sys.stdout.flush()
    events = os.fdopen(os.dup(1), 'w', encoding='utf-8')
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return events


if __name__ == '__main__':
    try:
        plugins = selected_plugins()
    except ValueError as error:
        print(json.dumps({'type': 'error', 'message': str(error)}, ensure_ascii=False), flush=True)
        raise SystemExit(1)
    raise SystemExit(design_evaluation.main(plugins=plugins,
                                            events=private_events() if plugins is not None else None))
