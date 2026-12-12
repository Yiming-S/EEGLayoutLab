"""The fixed-estimator and mismatch LMMSE evaluations live in ``eeglayoutlab.core.evaluation.lmmse``.

``eeglayoutlab.workflows.design_evaluation`` held them before; it imports the two it calls and gives none of them to
others (tests/test_passed_on_names.py). The module is numerical only:
importing it sets no thread limit and no interpreter flag, and loads neither the workflow nor the service (the
workflow module set both on import until phase 4; no science module does now, tests/test_science_import.py).
"""
from pathlib import Path
import json
import os
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.core.evaluation import lmmse
from eeglayoutlab.core.metrics.metrics import helmert_contrast
from eeglayoutlab.workflows import design_evaluation, design_robustness

THREAD_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
PUBLIC = ("fixed_estimator_retention", "fixed_estimator_baseline", "mismatch_field_retention")


def test_the_workflow_module_uses_the_module_functions_and_gives_none_under_its_own_name():
    assert lmmse.__all__ == list(PUBLIC)
    # The evaluation calls two of them and imports those; it does not pass the third on (phase 4, slice 7: a name
    # is taken where it is defined).
    for name in ("fixed_estimator_retention", "mismatch_field_retention"):
        assert getattr(design_evaluation, name) is getattr(lmmse, name), name
    assert not hasattr(design_evaluation, "fixed_estimator_baseline")
    # One definition only: the workflow module no longer defines the kernels the three functions share.
    source = (ROOT / "src/eeglayoutlab/workflows/design_evaluation.py").read_text(encoding="utf-8")
    for name in (*PUBLIC, "_lmmse_transform", "_explained"):
        assert f"def {name}(" not in source, name
        assert callable(getattr(lmmse, name)), name
    # The robustness protocol takes them from their module, inside the function that needs them.
    robustness = Path(design_robustness.__file__).read_text(encoding="utf-8")
    assert "    from ..core.evaluation.lmmse import fixed_estimator_baseline, fixed_estimator_retention\n" in robustness
    assert "    from .design_evaluation import layout_engine\n" in robustness


def test_importing_the_module_sets_no_thread_limit_and_loads_no_workflow_or_service():
    program = (
        "import json, os, sys\n"
        "import eeglayoutlab.core.evaluation.lmmse\n"
        f"print(json.dumps({{'threads': [os.environ.get(name) for name in {THREAD_VARIABLES!r}],\n"
        "                  'bytecode': sys.dont_write_bytecode,\n"
        "                  'loaded': sorted(name for name in sys.modules\n"
        "                                   if name.startswith(('compact_eeg', 'eeglayoutlab', 'threadpoolctl')))}))\n"
    )
    environment = {name: value for name, value in os.environ.items() if name not in THREAD_VARIABLES}
    environment.pop("PYTHONDONTWRITEBYTECODE", None)
    environment["PYTHONPATH"] = str(ROOT / "src")
    done = subprocess.run([sys.executable, "-c", program], env=environment, capture_output=True, text=True, check=True)
    seen = json.loads(done.stdout)
    assert seen["threads"] == [None] * len(THREAD_VARIABLES)
    assert seen["bytecode"] is False
    # Since phase 4, slice 6 the kernels are in the science core: the packages above them and the two modules they
    # import (the contrast, and since slice 8 the types of the core), no workflow and no module of the service.
    assert seen["loaded"] == ["eeglayoutlab", "eeglayoutlab.core", "eeglayoutlab.core.evaluation",
                              "eeglayoutlab.core.evaluation.lmmse", "eeglayoutlab.core.metrics",
                              "eeglayoutlab.core.metrics.metrics", "eeglayoutlab.core.types"]


@pytest.mark.parametrize("k", [8, 33, 64])
def test_the_matched_mismatch_evaluation_is_the_explained_energy_of_its_own_transform(k):
    """``mismatch_field_retention`` with the true head equal to the nominal one, from the two kernels it is made of."""
    rng = np.random.default_rng(k)
    reference, weights = rng.standard_normal((64, 90)), rng.random(90) + 0.1
    nominal = reference + 0.05 * rng.standard_normal((64, 90)) if k == 64 else rng.standard_normal((k, 90))
    relative, candidate, standard = lmmse.mismatch_field_retention(nominal, nominal, reference, reference, weights)
    c, p, w = helmert_contrast(64), helmert_contrast(k), weights / weights.sum()
    target = c @ reference
    scale = np.sqrt(np.sum(target * target * w) / 63)
    target, a = target / scale, p @ nominal / scale
    assert candidate == lmmse._explained(lmmse._lmmse_transform(a, np.eye(k - 1), target, w, 0.01), a, np.eye(k - 1), target,
                                         w, 0.01)
    assert standard == lmmse._explained(lmmse._lmmse_transform(target, np.eye(63), target, w, 0.01), target, np.eye(63),
                                        target, w, 0.01)
    assert relative == candidate / standard and 0 < candidate <= standard < 1


def test_the_baseline_is_the_retention_of_the_reference_against_itself():
    rng = np.random.default_rng(5)
    reference, weights = rng.standard_normal((64, 70)), rng.random(70) + 0.1
    nominal = rng.standard_normal((12, 70))
    observed = nominal + 0.1 * rng.standard_normal((12, 70))
    baseline = lmmse.fixed_estimator_baseline(reference, weights)
    assert baseline == lmmse.fixed_estimator_retention(reference, reference, reference, weights, baseline=1.)
    assert lmmse.fixed_estimator_retention(reference, reference, reference, weights) == 1.
    assert (lmmse.fixed_estimator_retention(nominal, observed, reference, weights, baseline=baseline)
            == lmmse.fixed_estimator_retention(nominal, observed, reference, weights))
    with pytest.raises(ValueError, match="fixed-estimator fields need K nominal and observed rows and 64 reference rows"):
        lmmse.fixed_estimator_retention(nominal, observed[:11], reference, weights)
    with pytest.raises(ValueError, match="mismatch fields need K candidate rows and 64 reference rows"):
        lmmse.mismatch_field_retention(nominal, observed, reference[:63], reference, weights)
