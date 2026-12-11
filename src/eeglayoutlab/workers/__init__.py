"""The workers: each module here is a process the service or the command line starts as
``python -u -m eeglayoutlab.workers.<name>``, with the scientific root's ``src`` first on the import path and the
working directory off it (``eeglayoutlab.jobs.launch``).

A worker module holds what belongs to the process: its arguments, what it reads on stdin and writes on stdout, the
thread variables and ``sys.dont_write_bytecode``, which it sets before it imports anything numerical. The
calculation is in ``compact_eeg``. A worker imports nothing else of ``eeglayoutlab`` than this package: under the
compute interpreter only this package and ``compact_eeg`` need to be importable.
"""
