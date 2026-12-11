"""A worker in a test's scientific root, where the service starts it (phase 4 plan, slice 3).

The service names a worker by its file relative to the root (``jobs.design.WORKER_SCRIPT`` and the like) and
``jobs.launch`` starts a file under ``src/`` as its module, with ``R/src`` first on the import path. A stand-in must
therefore be a module of a package: ``plant`` writes the file and the ``__init__.py`` of each package above it, so
that the stand-in and not the real worker is what ``python -m eeglayoutlab.workers.<name>`` finds. Under
``frozen_node_rules`` the same names are the Node host's scripts, and ``plant`` writes the file alone, as the roots of
the recorded comparisons have it.

Read a worker's name when it is used (``design.WORKER_SCRIPT``, not a name imported from the module): the rules a
test runs under decide it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from eeglayoutlab.jobs import launch

__all__ = ['plant', 'packages', 'command']


def plant(root: Union[str, Path], script: str, text: Union[str, bytes]) -> Path:
    """Write ``text`` as the worker ``script`` of ``root``; returns the file."""
    path = Path(root) / script
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding='utf-8')
    packages(root, script)
    return path


def packages(root: Union[str, Path], script: str) -> None:
    """For a worker module (a file under ``launch.WORKERS``), the ``__init__.py`` of ``eeglayoutlab`` and of
    ``eeglayoutlab.workers`` under ``root/src``, empty, where there is none. Nothing for any other file: a root's
    ``src/compact_eeg`` holds exactly the files a test gives it, since its listing enters Node's code identity."""
    if not script.startswith(launch.WORKERS):
        return
    package = (Path(root) / script).parent
    while package != Path(root) / launch.SOURCE:
        marker = package / '__init__.py'
        if not marker.exists():
            marker.write_text('', encoding='utf-8')
        package = package.parent


def command(root: Union[str, Path], script: str, *arguments: str) -> list[str]:
    """What follows the interpreter when the service starts ``script`` unbuffered: ``['-u', '-m', <module>, ...]``
    for a module, ``['-u', '<root>/<script>', ...]`` for a script."""
    return ['-u', *launch.target(str(root), script), *arguments]
