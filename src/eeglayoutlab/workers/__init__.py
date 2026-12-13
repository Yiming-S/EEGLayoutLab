"""The workers: each module here is a process the service or the command line starts as
``python -u -m eeglayoutlab.workers.<name>``, with the scientific root's ``src`` first on the import path and the
working directory off it (``eeglayoutlab.jobs.launch``).

A worker module holds what belongs to the process: its arguments, what it reads on stdin and writes on stdout, the
thread variables and ``sys.dont_write_bytecode``, which it sets before it imports anything numerical (the two
head builders, scripts until phase 4, slice 7, keep the order they had: the thread variables first, the bytecode
flag after numpy). The calculation is in ``eeglayoutlab.workflows``, ``forward``, ``adapters`` and ``core``. A worker imports nothing of the
task system: under the compute interpreter only this package and those four need to be importable, and the
scientific root holds no more of ``eeglayoutlab`` than the modules the workers' import closures name.

The service names the code tree C a worker must run from (``EEGLAYOUTLAB_CODE_TREE``, phase 4 plan, slice 13), and the
key it computed hashes C's files. ``python -m`` imports this package before the worker's first line, so a worker
that imported ``eeglayoutlab`` from anywhere else stops here, before it computes. Nothing else runs here.
"""
import os as _os

if _os.environ.get('EEGLAYOUTLAB_CODE_TREE') and (
        _os.path.realpath(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))
        != _os.path.realpath(_os.environ['EEGLAYOUTLAB_CODE_TREE'])):
    raise SystemExit('工作进程导入的 eeglayoutlab 不在服务指定的代码树 '
                     f"{_os.environ['EEGLAYOUTLAB_CODE_TREE']} 中：{_os.path.dirname(_os.path.dirname(__file__))}")
