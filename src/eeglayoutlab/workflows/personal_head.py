"""Design evaluation on a personal head (plan 0005 slice 14).

A personal head lives in the workspace, outside the scientific root R: its folder P (``W/heads/<id>``) holds the
head package and its scalp-node table under ``P/results/v2/heads/<id>/``, as R holds the published heads. The
evaluation is ``design_evaluation``'s, unchanged: ``bind`` rebinds ``design_evaluation.head_space`` in this process
so that the head package and the table load from P, while the forward bank, the reference and every other input
stay in R. ``main`` is the worker (``eeglayoutlab.workers.personal_head_evaluation --head-root P``): the request on stdin, JSON
lines of progress, then the result or an error, as ``design_evaluation.main``, whose result names this worker's code
(``provenance.code_sha256``; phase 4, slice 14).

No other use case imports this module; its bytes enter only the identities of the workers whose
import closure holds it (``eeglayoutlab.workers.closures.json``: the personal-head evaluation and the head searches).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Callable, Optional, Sequence

__all__ = ["PERSONAL_HEAD_ID", "MISMATCH", "NOT_READY", "head_root", "bind", "main"]

PERSONAL_HEAD_ID = re.compile(r"personal-[0-9a-f]{12}")
MISMATCH = "个人头模编号与头模目录不一致"
# The service's message for a head it cannot use (eeglayoutlab.jobs.personal_heads.NOT_READY).
NOT_READY = "该个人头模不在此工作区或尚未构建完成"
# The worker this module is (eeglayoutlab.workers), whose code a result's provenance.code_sha256 is the digest of.
WORKER = "personal_head_evaluation"


def head_root(path) -> Path:
    """The real path of P: its name is a personal head id and ``P/results/v2/heads/<name>/package.json`` is a file;
    otherwise ``ValueError(NOT_READY)``."""
    root = Path(os.path.realpath(path))
    if not PERSONAL_HEAD_ID.fullmatch(root.name) or not (root / "results/v2/heads" / root.name / "package.json").is_file():
        raise ValueError(NOT_READY)
    return root


def bind(root: Path) -> Callable[[], None]:
    """Rebind ``design_evaluation.head_space`` so the head package and table load from ``root``; returns the restore.
    A request for another head than the folder's is refused (``MISMATCH``)."""
    from . import design_evaluation as de
    root = Path(root)
    original = de.head_space

    def head_space(_root, head_id, *args, **kwargs):
        if head_id != root.name:
            raise ValueError(MISMATCH)
        return original(root, head_id, *args, **kwargs)

    de.head_space = head_space
    return lambda: setattr(de, "head_space", original)


class _Arguments(argparse.ArgumentParser):
    def error(self, message):  # noqa: D401 - argparse's hook: a bad argument is an error line, not a usage text
        raise ValueError(message)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """``--head-root P`` (required). A bad argument or folder prints ``{"type": "error", "message": ...}`` and returns
    1, as ``design_evaluation.main`` reports an error; otherwise ``bind(head_root(P))`` and ``design_evaluation.main()``."""
    parser = _Arguments(add_help=False)
    parser.add_argument("--head-root", required=True)
    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
        root = head_root(args.head_root)
    except ValueError as error:
        print(json.dumps({"type": "error", "message": str(error)}, ensure_ascii=False), flush=True)
        return 1
    from . import design_evaluation as de
    restore = bind(root)
    try:
        # The result's code digest is this worker's, whose closure the identity's code is (phase 4, slice 14).
        return de.main(worker=WORKER)
    finally:
        restore()


if __name__ == "__main__":
    raise SystemExit(main())
