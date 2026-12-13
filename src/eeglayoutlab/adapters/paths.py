"""The root a worker computes on, shared by App workflows; callers can pass an explicit root.

The service names it to every worker it starts (``ROOT_ENVIRONMENT``, phase 4 plan, slice 13), since the code a
worker runs need not be in it: the code tree C (``adapters.resources.code_tree``) is the root's ``src`` only when the
root holds the package. A worker started otherwise computes on the checkout that holds this package, as before.
No cwd dependence and no automatic migration of scientific artifacts.
"""
import os
from pathlib import Path
from typing import Mapping, Optional

# Set by ``eeglayoutlab.jobs.launch`` for a worker module: the root, and the code tree the worker must import from.
ROOT_ENVIRONMENT = "EEGLAYOUTLAB_ROOT"
CODE_TREE_ENVIRONMENT = "EEGLAYOUTLAB_CODE_TREE"


def project_root(environ: Optional[Mapping[str, str]] = None) -> Path:
    """The root the service named (``ROOT_ENVIRONMENT``), resolved, else the checkout that holds this package."""
    given = (os.environ if environ is None else environ).get(ROOT_ENVIRONMENT)
    return Path(given).resolve() if given else Path(__file__).resolve().parents[3]


PROJECT_ROOT = project_root()
NATIVE_RUNTIME_RELATIVE = Path(".runtime/simnibs-4.6.0")
