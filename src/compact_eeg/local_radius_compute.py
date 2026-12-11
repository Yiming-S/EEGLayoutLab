"""The rules of a radius-search request, and the names of the search under their old home.

A request is validated here (``validate_request``), split from its run option (``split_time_limit``,
``check_time_limit``: the wall-clock limit is a safety net, never part of the request or its key), given its search
seed (``search_seed``) and its region ROIs (``request_rois``). Nothing here searches, scores or reads a file.

The parts of a search live in their own modules, and their public names are still given here:

- the search, its version, budget, centre selection and constructions: ``eeglayoutlab.core.search.local_radius``
  (``ALGORITHM_VERSION``, ``SEARCH_BUDGET``, ``select_radius_center_combinations``, ``bounded_radius_search``);
- the domain and the spacing rules: ``eeglayoutlab.core.geometry.radius_domain`` (``RadiusDomain``, ``JointSpacing``,
  ``spacing_neighbours``, ``MIN_ADAPTIVE_REGION_ELECTRODES``);
- a request's inputs, scoring engines and result: ``compact_eeg.workflows.radius_search``
  (``LocalRadiusComputer``, given on first use because that module imports this one).

What those modules keep to themselves is not given here (their underscore-prefixed helpers, the search's two
``EXACT_CONSTRUCTION_*`` tuning constants and the names they import): code and tests that replace one must name the
module that runs it.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np

from eeglayoutlab.core.geometry.radius_domain import (MIN_ADAPTIVE_REGION_ELECTRODES, JointSpacing, RadiusDomain,  # noqa: F401
                                                      spacing_neighbours)
from eeglayoutlab.core.metrics import noise_models
from eeglayoutlab.core.search.local_radius import (ALGORITHM_VERSION, SEARCH_BUDGET, bounded_radius_search,  # noqa: F401
                                                   select_radius_center_combinations)

ELECTRODE_COUNTS = (8, 12, 16, 24, 32, 48, 64)
MASK_ROIS = {
    "PL": "left_near_ear_posterolateral_approx",
    "PR": "right_near_ear_posterolateral_approx",
    "AL": "left_expanded_periauricular_approx",
    "AR": "right_expanded_periauricular_approx",
    "FL": "left_forehead_approx",
    "FM": "upper_forehead_midline_approx",
    "FR": "right_forehead_approx",
    "OL": "left_lateral_supraorbital_approx",
    "OR": "right_lateral_supraorbital_approx",
}
FREE_ROIS = {"whole_surface": "whole_scalp_control_approx", "low_hair": "approx_low_hair_proxy_unvalidated"}
# Batch 3: the run's wall-clock limit, a safety net only (a run option, never part of the request or its key).
TIME_LIMIT_SECONDS = 135
TIME_LIMIT_RANGE_SECONDS = (30, 900)
TIME_LIMIT_MEMBER = "time_limit_seconds"
SEED = 2026090901


def check_time_limit(value):
    """The run's wall-clock limit in whole seconds: ``None`` is ``TIME_LIMIT_SECONDS``; an integer (an integral float
    such as 135.0 too) from 30 to 900. Anything else (a bool, a string, 12.5, 29, 901) raises ValueError."""
    if value is None:
        return TIME_LIMIT_SECONDS
    low, high = TIME_LIMIT_RANGE_SECONDS
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or isinstance(value, float) and not (math.isfinite(value) and value.is_integer())
            or not low <= value <= high):
        raise ValueError(f"{TIME_LIMIT_MEMBER} must be an integer from {low} to {high}")
    return int(value)


def stop_last(diagnostics):
    """A result's ``diagnostics`` with ``search_stop`` (when there) moved to the end, after the members ``compute``
    adds to the search's own (batch 3, decision 1: ``search_stop`` is the last diagnostics member)."""
    if "search_stop" in diagnostics:
        diagnostics["search_stop"] = diagnostics.pop("search_stop")
    return diagnostics


def split_time_limit(raw):
    """``(raw without "time_limit_seconds", the limit)`` for the worker scripts: a worker's input object may carry the
    run's limit beside the request members; it is taken off before ``validate_request`` (``check_time_limit``)."""
    if not isinstance(raw, dict) or TIME_LIMIT_MEMBER not in raw:
        return raw, TIME_LIMIT_SECONDS
    return ({key: value for key, value in raw.items() if key != TIME_LIMIT_MEMBER},
            check_time_limit(raw[TIME_LIMIT_MEMBER]))


def validate_request(raw):
    """Strict allow-list; never silently substitute an unsupported submask."""
    allowed_fields = {
        "region_count", "radius_mm", "mode", "mask_codes",
        "noise_model", "data_prior", "allocation_mode", "objective_mode", "electrode_count", "min_spacing_mm",
        "seed_index",
    }
    if not isinstance(raw, dict) or set(raw) - allowed_fields:
        raise ValueError("Request contains unsupported fields")
    # Default iid noise, balanced quota, min objective, 64 electrodes, 4 mm spacing and seed index 0 are omitted so existing requests keep their canonical form and seed.
    noise = noise_models.normalize(raw.get("noise_model"), allow_brain_background=False)
    if "noise_model" in raw and (raw["noise_model"] is None or noise != raw["noise_model"]):
        raise ValueError("noise_model must be a non-default spatial preset in canonical form")
    prior = None
    if "data_prior" in raw:
        from .workflows.data_prior import canonical
        prior = canonical(raw["data_prior"])
        if prior != raw["data_prior"] or noise:
            raise ValueError("data_prior must be canonical and replaces noise_model")
    count, radius, mode = raw.get("region_count"), raw.get("radius_mm"), raw.get("mode")
    if type(count) is not int or count not in (1, 2, 3, 4, 6):
        raise ValueError("region_count must be one of 1, 2, 3, 4, 6")
    allocation_mode = None
    if "allocation_mode" in raw:
        if raw["allocation_mode"] != "adaptive":
            raise ValueError("allocation_mode must be 'adaptive' when provided; omit for balanced default")
        if count == 1:
            raise ValueError("allocation_mode 'adaptive' requires region_count >= 2")
        allocation_mode = "adaptive"
    objective_mode = None
    if "objective_mode" in raw:
        objective_mode = raw["objective_mode"]
        if objective_mode not in ("composite", "field"):
            raise ValueError("objective_mode must be 'composite' or 'field' when provided; omit for min default")
    electrode_count = None
    if "electrode_count" in raw:
        raw_ec = raw["electrode_count"]
        if type(raw_ec) is not int or raw_ec not in ELECTRODE_COUNTS or raw_ec == 64:
            raise ValueError("electrode_count must be one of 8, 12, 16, 24, 32, 48 when provided; omit for 64 default")
        min_req = count * MIN_ADAPTIVE_REGION_ELECTRODES if allocation_mode == "adaptive" else count * 2
        if raw_ec < min_req:
            raise ValueError(f"electrode_count {raw_ec} is too small for region_count={count} (minimum {min_req})")
        electrode_count = int(raw_ec)
    min_spacing = None  # Minimum chord spacing between electrode centres, 4 mm when omitted.
    if "min_spacing_mm" in raw:
        spacing = raw["min_spacing_mm"]
        if (type(spacing) not in (int, float) or not 0.01 <= spacing <= 12 or spacing == 4
                or round(spacing, 2) != spacing):
            raise ValueError("min_spacing_mm must be 0.01–12 mm with up to two decimals; omit for 4 mm default")
        min_spacing = int(spacing) if spacing == int(spacing) else spacing
    seed_index = None  # plan 0005 slice 12: the search seed and localization stream index, 0 when omitted
    if "seed_index" in raw:
        if type(raw["seed_index"]) is not int or not 1 <= raw["seed_index"] <= 9:
            raise ValueError("seed_index must be one of 1..9 when provided; omit for seed 0")
        seed_index = raw["seed_index"]
    if type(radius) not in (float, int) or not np.isfinite(radius) or not 15 <= radius <= 80 or radius % 5:
        raise ValueError("radius_mm must be 15..80 in steps of 5 mm")
    if mode not in (*FREE_ROIS, "preset"):
        raise ValueError("mode must be whole_surface, low_hair, or preset")
    codes = raw.get("mask_codes", [])
    if not isinstance(codes, list):
        raise ValueError("mask_codes must be a list")
    if mode == "preset":
        if len(codes) != count or any(not isinstance(c, str) or c not in MASK_ROIS for c in codes):
            raise ValueError("preset requires exactly R codes from PL, PR, AL, AR, FL, FM, FR, OL, OR; submasks are unsupported")
    elif codes:
        raise ValueError("mask_codes are only allowed in preset mode")
    return {"region_count": count, "radius_mm": int(radius), "mode": mode, "mask_codes": list(codes),
            **({"noise_model": noise} if noise else {}), **({"data_prior": prior} if prior else {}),
            **({"allocation_mode": allocation_mode} if allocation_mode else {}),
            **({"objective_mode": objective_mode} if objective_mode else {}),
            **({"electrode_count": electrode_count} if electrode_count else {}),
            **({"min_spacing_mm": min_spacing} if min_spacing else {}),
            **({"seed_index": seed_index} if seed_index else {})}


SEED_NAMESPACE = "strict-radius-local/3-external-exposure"


def search_seed(request):
    """Search seed of a validated request; scoring/quota/objective/count/spacing modes share the same seed stream.

    A ``seed_index`` (plan 0005 slice 12) is not excluded: present (1 to 9), it enters the hash and draws another
    stream; omitted (index 0), the hash is the one of before.
    """
    excluded = ("noise_model", "data_prior", "allocation_mode", "objective_mode", "electrode_count", "min_spacing_mm")
    canonical = json.dumps({k: v for k, v in request.items() if k not in excluded}, sort_keys=True, separators=(",", ":"))
    return int.from_bytes(hashlib.sha256((SEED_NAMESPACE + canonical).encode()).digest()[:4], "little")


def request_rois(request):
    return tuple(MASK_ROIS[c] for c in request["mask_codes"]) if request["mode"] == "preset" else (FREE_ROIS[request["mode"]],) * request["region_count"]


def __getattr__(name):
    """``LocalRadiusComputer`` lives in ``compact_eeg.workflows.radius_search``, which imports this module: it is
    given here on first use, under the name it has always had."""
    if name == "LocalRadiusComputer":
        from .workflows.radius_search import LocalRadiusComputer
        return LocalRadiusComputer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["LocalRadiusComputer", "RadiusDomain", "MIN_ADAPTIVE_REGION_ELECTRODES", "ELECTRODE_COUNTS", "validate_request", "search_seed",
           "request_rois", "bounded_radius_search", "select_radius_center_combinations", "spacing_neighbours",
           "TIME_LIMIT_SECONDS", "TIME_LIMIT_RANGE_SECONDS", "check_time_limit", "split_time_limit"]
