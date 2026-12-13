"""The workers: each module here is a process the service or the command line starts from the code tree C, the
directory that holds the package ``eeglayoutlab`` the service runs (``eeglayoutlab.jobs.launch``), with the working
directory off the import path. In a checkout C is its ``src``, put first on the import path, and a worker starts as
``python -u -m eeglayoutlab.workers.<name>``. In the installed form C is the environment's ``site-packages``, which is
never put on the import path, and a worker starts as ``python -u -c LOADER eeglayoutlab.workers.<name>``
(``jobs.launch.LOADER``): the loader imports ``eeglayoutlab`` alone from C and runs the worker as ``-m`` does, so any
interpreter, the environment's or another that computes, runs the package the key names with its own numpy.

A worker module holds what belongs to the process: its arguments, what it reads on stdin and writes on stdout, the
thread variables and ``sys.dont_write_bytecode``, which it sets before it imports anything numerical (the two
head builders, scripts until phase 4, slice 7, keep the order they had: the thread variables first, the bytecode
flag after numpy). The calculation is in ``eeglayoutlab.workflows``, ``forward``, ``adapters`` and ``core``. A worker imports nothing of the
task system: under the compute interpreter only this package and those four need to be importable.

A calculation's key names its worker's code by module (phase 4 plan, slices 5 and 14): the worker's import closure,
recorded in ``closures.json`` (``eeglayoutlab.workers.closure``), and the resources its modules declare, each by the
digest of its file in C. The runtime inspectors (``inspect_reception_runtime``, and
``inspect_reception_runtime_snapshot`` with the ``runtime_identity_watch`` it imports) are tools since slice 14: their
closures and their digest are in no key of the service.

The service names C (``EEGLAYOUTLAB_CODE_TREE``, phase 4 plan, slice 13). This package is imported before the
worker's first line, under ``-m`` and under the loader alike, so a worker that imported ``eeglayoutlab`` from anywhere
else stops here, before it computes. Nothing else runs here.
"""
import os as _os

if _os.environ.get('EEGLAYOUTLAB_CODE_TREE') and (
        _os.path.realpath(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))
        != _os.path.realpath(_os.environ['EEGLAYOUTLAB_CODE_TREE'])):
    raise SystemExit('工作进程导入的 eeglayoutlab 不在服务指定的代码树 '
                     f"{_os.environ['EEGLAYOUTLAB_CODE_TREE']} 中：{_os.path.dirname(_os.path.dirname(__file__))}")
