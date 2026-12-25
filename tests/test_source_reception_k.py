"""Signal simulation with a candidate layout of 8 to 64 electrodes (plan 0005 slice 8).

Synthetic forward fields (the frozen 256 generation sources and their atlas, a small dictionary) stand in for the
bank, so no data bundle or native runtime is needed. A 64-electrode candidate runs the operations of before: every
mode's result, its progress messages and the numerical functions equal those of the slice 7 workers bit for bit, which
are copied below verbatim (``ORIGINAL_V1``: source_reception.py's request check, ``average_reference``, ``helmert``
and ``fit_decoders`` to ``simulate``; ``ORIGINAL_V2``: source_reception_v2.py's constants to ``_generation_geometry``
and ``_single_source_result`` to ``simulate``). A candidate of K = 8 to 63 electrodes follows the rules of the slice,
each replicated here independently of the worker's code: its decoder is the LMMSE estimator of the clean standard64
target from its own common average (a pseudo-inverse over its K rows), its noise the first K rows of its stream, its
ECG/EOG maps the analytic maps at its K coordinates under the standard64 calibration, and every condition's
candidate scores follow; the standard64 side equals that of a 64-electrode candidate bit for bit. Nested candidates
made of the first K standard64 rows lose expected reconstruction error monotonically up to the standard64 itself.
The forward provider returns one row per point of a K record on each of its paths (bank, scalp-node table, native
solve and its cache), and the refusals keep their messages.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import types
from typing import Callable

import numpy as np
import pytest
import scipy
from scipy.signal import butter, resample_poly, sosfiltfilt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eeglayoutlab.adapters import code_identity  # noqa: E402
from eeglayoutlab.forward import reception_forward_provider as provider  # noqa: E402
from eeglayoutlab.workflows import source_reception as workflow_v1  # noqa: E402 - the inputs of a root and the run
from eeglayoutlab.workflows import source_reception_v2 as workflow_v2  # noqa: E402
from eeglayoutlab.adapters import source_roi as workflow_roi  # noqa: E402
from eeglayoutlab.core.simulation import source_reception as legacy  # noqa: E402 - the calculation
from eeglayoutlab.core.simulation import source_reception_v2 as sr  # noqa: E402
from eeglayoutlab.core.simulation import source_roi  # noqa: E402

from test_reception_forward_provider import fake_table, frozen, write_json  # noqa: E402,F401 - the frozen-bank fixture
import worker_files  # noqa: E402

# The slice 7 workers (src/compact_eeg/workflows/source_reception.py and source_reception_v2.py before plan 0005
# slice 8), verbatim.
ORIGINAL_V1 = r'''
SCHEMA_VERSION = "source-reception/1"
ALGORITHM_VERSION = "source-reception-ernie-coordinate-stress-v1"
SAMPLE_RATE = 200
DURATION = 20
PREVIEW_RATE = 50
PREVIEW_DURATION = 8
SOURCE_MOMENT_AM = 1e-8
NOMINAL_PRIOR_SNR_DB = 20
RELATIVE_DENOMINATOR_EPSILON = 1e-8
STRENGTHS = (0., .5, 1., 2., 4.)
REGION_ANCHORS_MM = {
    "frontal": (0., 75., 40.),
    "central": (0., 0., 70.),
    "parietal": (0., -32., 64.),
    "occipital": (0., -65., 20.),
    "temporal_left": (-52., 12., 9.),
    "temporal_right": (52., 12., 9.),
}
CONDITIONS = ("clean", "ecg", "eog", "mixed")
COMPONENTS = ("brain", "ecg", "eog", "noise")


def validate_request(value: object) -> dict:
    fields = {"record_id", "brain_region", "waveform", "artifact_scale", "seed"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Request must contain exactly record_id, brain_region, waveform, artifact_scale, seed")
    if not isinstance(value["record_id"], str) or not re.fullmatch(r"[0-9a-f]{64}", value["record_id"]):
        raise ValueError("record_id must be a lowercase 64-character SHA256 identifier")
    if not isinstance(value["brain_region"], str) or value["brain_region"] not in REGION_ANCHORS_MM:
        raise ValueError("Unsupported coordinate-proxy brain_region")
    if value["waveform"] not in ("burst", "rhythm"):
        raise ValueError("waveform must be burst or rhythm")
    scale = value["artifact_scale"]
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or scale not in STRENGTHS:
        raise ValueError("artifact_scale must be 0, 0.5, 1, 2, or 4")
    seed = value["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 9999:
        raise ValueError("seed must be an integer between 0 and 9999")
    return dict(value)


def average_reference(x: np.ndarray) -> np.ndarray:
    a = np.asarray(x, dtype=np.float64)
    if a.ndim != 2 or not np.all(np.isfinite(a)):
        raise ValueError("Signals must be finite channel-by-time/column arrays")
    return a - a.mean(axis=0, keepdims=True)


def helmert(n: int = 64) -> np.ndarray:
    w = np.zeros((n - 1, n))
    for i in range(1, n):
        w[i - 1, :i] = 1 / np.sqrt(i * (i + 1))
        w[i - 1, i] = -i / np.sqrt(i * (i + 1))
    return w


def fit_decoders(baseline_h: np.ndarray, candidate_h: np.ndarray, area_weights: np.ndarray) -> dict:
    """Train ONLY on the all-brain dictionary, independent-area prior and noise.

    There is intentionally no argument for test sources, brain region, time
    series, test covariance, ECG or EOG. Both decoders target the same clean,
    average-referenced standard-64 field. The full-rank 63D Helmert system avoids
    treating 64 average-referenced channels as independent observations.
    """
    b, x = np.asarray(baseline_h, float), np.asarray(candidate_h, float)
    w = np.asarray(area_weights, float)
    if b.ndim != 2 or b.shape[0] != 64 or x.shape != b.shape or w.shape != (b.shape[1],):
        raise ValueError("Decoder dictionary must be matching 64-channel matrices and one area weight per source")
    if not all(np.all(np.isfinite(a)) for a in (b, x, w)) or np.any(w < 0) or w.sum() <= 0:
        raise ValueError("Invalid decoder dictionaries or nonnegative area weights")
    w = w / w.sum()
    contrast = helmert()
    hb, hx = contrast @ b, contrast @ x
    signal_std = float(SOURCE_MOMENT_AM * np.sqrt(np.sum(hb ** 2 * w) / 63))
    if not np.isfinite(signal_std) or signal_std <= 0:
        raise ValueError("Baseline prior must have nonzero reference-free signal power")
    hb = hb * (SOURCE_MOMENT_AM / signal_std)
    hx = hx * (SOURCE_MOMENT_AM / signal_std)
    ratio = 10 ** (-NOMINAL_PRIOR_SNR_DB / 10)
    cbb = (hb * w) @ hb.T
    cbx = (hb * w) @ hx.T
    cxx = (hx * w) @ hx.T
    db = np.linalg.solve(cbb + ratio * np.eye(63), cbb.T).T
    dx = np.linalg.solve(cxx + ratio * np.eye(63), cbx.T).T
    return {"baseline": contrast.T @ db @ contrast, "candidate": contrast.T @ dx @ contrast,
            "signal_std_v": signal_std, "noise_std_v": signal_std * np.sqrt(ratio)}


def select_patch(xyz: np.ndarray, region: str, count: int = 6) -> tuple[np.ndarray, dict]:
    if region not in REGION_ANCHORS_MM:
        raise ValueError("Unknown coordinate source region")
    xyz = np.asarray(xyz, float)
    if xyz.ndim != 2 or xyz.shape[1] != 3 or len(xyz) < count or not np.all(np.isfinite(xyz)):
        raise ValueError("Invalid off-dictionary source geometry")
    anchor = np.asarray(REGION_ANCHORS_MM[region])
    ids = np.argsort(np.sum((xyz - anchor) ** 2, axis=1), kind="stable")[:count]
    selected = xyz[ids]
    return ids, {
        "region": region, "selection_method": "six nearest generation-source positions to a fixed Ernie coordinate anchor; not an anatomical atlas or connected cortical ROI",
        "coordinate_axes": "X right, Y anterior, Z superior; Ernie model coordinates in mm",
        "anchor_xyz_mm": anchor.tolist(), "xyz_mm": selected.tolist(), "patch_count": count,
        "generation_source_indices": ids.tolist(),
        "maximum_anchor_distance_mm": float(np.linalg.norm(selected - anchor, axis=1).max()),
        "maximum_pair_distance_mm": float(np.linalg.norm(selected[:, None] - selected[None, :], axis=2).max()),
        "source_orientation": "the fixed cortical normals already represented by the FEM bank columns",
    }


def _unit_rms(x: np.ndarray) -> np.ndarray:
    x = x - x.mean(axis=-1, keepdims=True)
    rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True))
    if np.any(rms <= np.finfo(float).tiny):
        raise ValueError("Cannot normalize a zero-power latent waveform")
    return x / rms


def generate_latents(seed: int, waveform: str, patch_weights: np.ndarray) -> dict:
    if waveform not in ("burst", "rhythm"):
        raise ValueError("Unknown waveform")
    weights = np.asarray(patch_weights, float)
    if weights.ndim != 1 or not len(weights) or np.any(weights < 0) or not np.isfinite(weights).all() or weights.sum() <= 0:
        raise ValueError("Invalid generation patch weights")
    streams = np.random.SeedSequence(seed).spawn(4)
    rng, artifact_rng = np.random.default_rng(streams[0]), np.random.default_rng(streams[1])
    t = np.arange(SAMPLE_RATE * DURATION) / SAMPLE_RATE
    sos = butter(3, (6, 18), btype="bandpass", fs=SAMPLE_RATE, output="sos")
    narrow = sosfiltfilt(sos, rng.normal(size=(len(weights) + 1, len(t))), axis=-1)
    phase = rng.uniform(-np.pi, np.pi, size=(len(weights), 1))
    source = .65 * _unit_rms(narrow[:1]) + .50 * _unit_rms(narrow[1:])
    source += .3 * np.sin(2 * np.pi * (10 + rng.uniform(-1, 1, size=(len(weights), 1))) * t + phase)
    if waveform == "burst":
        envelope = .12 + sum(np.exp(-.5 * ((t - center) / .65) ** 2) for center in (2.5, 7., 12., 17.))
        source *= envelope
    source = _unit_rms(source) * SOURCE_MOMENT_AM * np.sqrt(weights / weights.sum())[:, None]
    beats, cursor = [], .55
    while cursor < DURATION + .6:
        beats.append(cursor)
        cursor += float(np.clip(60 / 72 + artifact_rng.normal(0, .025), .72, .95))
    ecg = np.zeros_like(t)
    # Explicitly synthetic P-Q-R-S-T template, not a measured ECG trace.
    for beat in beats:
        for offset, width, height in ((-.19, .035, .12), (-.035, .009, -.15), (0, .012, 1.), (.035, .012, -.25), (.24, .070, .30)):
            ecg += height * np.exp(-.5 * ((t - beat - offset) / width) ** 2)
    blink_times = np.array([1.8, 5.7, 9.6, 13.4, 17.3]) + artifact_rng.uniform(-.12, .12, 5)
    eog = sum(np.exp(-.5 * ((t - event) / .115) ** 2) - .16 * np.exp(-.5 * ((t - event - .30) / .19) ** 2) for event in blink_times)
    return {"time_s": t, "source_am": source, "ecg": _unit_rms(ecg), "eog": _unit_rms(eog),
            "ecg_beat_times_s": beats, "blink_times_s": blink_times.tolist(),
            "noise_baseline": np.random.default_rng(streams[2]).normal(size=(64, len(t))),
            "noise_candidate": np.random.default_rng(streams[3]).normal(size=(64, len(t)))}


def raw_artifact_map(xyz: np.ndarray, kind: str) -> np.ndarray:
    """Fixed-coordinate analytic fields, NOT cardiac or ocular FEM lead fields.

    These functions never use a layout-specific extent, bounding box, mean or
    variance. Only the standard64 map is subsequently calibrated once.
    """
    xyz = np.asarray(xyz, float)
    x, y, z = (xyz / 100).T
    if kind == "ecg":
        return .65 * z - .30 * y + .25 * x + .25 * x * z + .20 * y ** 2
    if kind == "eog":
        widths = np.array([48., 45., 55.])
        left = np.exp(-.5 * np.sum(((xyz - [-30., 100., 22.]) / widths) ** 2, axis=1))
        right = np.exp(-.5 * np.sum(((xyz - [30., 100., 22.]) / widths) ** 2, axis=1))
        return left + .9 * right
    raise ValueError("Unknown artifact kind")


def artifact_maps(baseline_xyz: np.ndarray, candidate_xyz: np.ndarray, signal_std_v: float) -> tuple[dict, dict]:
    maps, calibration = {}, {}
    for kind, factor in (("ecg", 1.), ("eog", 3.)):
        b = raw_artifact_map(baseline_xyz, kind)
        x = raw_artifact_map(candidate_xyz, kind)
        denominator = float(np.sqrt(np.mean((b - b.mean()) ** 2)))
        if denominator <= 1e-12:
            raise ValueError("Artifact calibration cannot use a constant standard-64 spatial map")
        coefficient = signal_std_v * factor / denominator
        maps[kind] = {"baseline": average_reference(b[:, None])[:, 0] * coefficient,
                      "candidate": average_reference(x[:, None])[:, 0] * coefficient}
        calibration[kind] = {"raw_baseline_spatial_rms": denominator, "shared_voltage_coefficient_v": coefficient,
                             "unit_scale_baseline_rms_to_prior_contrast_std": factor}
    return maps, calibration


def metrics_for(target: np.ndarray, reconstruction: np.ndarray, brain: np.ndarray, artifact: np.ndarray, noise: np.ndarray | None = None) -> dict:
    target_power = float(np.mean(np.asarray(target) ** 2))
    if target_power <= 1e-30 or not np.isfinite(target_power):
        nmse = explained = None
    else:
        nmse = float(np.mean((reconstruction - target) ** 2) / target_power)
        explained = 1. - nmse
    brain_power, artifact_power = float(np.mean(brain ** 2)), float(np.mean(artifact ** 2))
    noise_power = None if noise is None else float(np.mean(noise ** 2))
    ratio = 10 * float(np.log10(brain_power / artifact_power)) if brain_power > 0 and artifact_power > 0 else None
    return {"nmse": nmse, "explained_energy": explained, "brain_artifact_ratio_db": ratio,
            "brain_noise_ratio_db": 10 * float(np.log10(brain_power / noise_power)) if brain_power > 0 and noise_power is not None and noise_power > 0 else None,
            "brain_power_uv2": brain_power * 1e12, "artifact_power_uv2": artifact_power * 1e12,
            "noise_power_uv2": None if noise_power is None else noise_power * 1e12}


def relative_field(candidate: float | None, baseline: float | None) -> float | None:
    if candidate is None or baseline is None or not np.isfinite(candidate) or not np.isfinite(baseline) or baseline <= RELATIVE_DENOMINATOR_EPSILON:
        return None
    return float(candidate / baseline)


def evaluate_condition(parts: dict, target: np.ndarray, condition: str, scale: float) -> dict:
    if condition not in CONDITIONS:
        raise ValueError("Unknown condition")
    if not np.isfinite(scale) or scale < 0:
        raise ValueError("Artifact scale must be nonnegative and finite")
    active = () if condition == "clean" else ("ecg", "eog") if condition == "mixed" else (condition,)
    result = {"condition": condition, "artifact_scale": float(scale)}
    for side in ("baseline", "candidate"):
        p = parts[side]
        artifact = sum((p[k] * scale for k in active), np.zeros_like(target))
        reconstructed = p["reconstructed_brain"] + p["reconstructed_noise"]
        reconstructed = reconstructed + sum((p["reconstructed_" + k] * scale for k in active), np.zeros_like(target))
        result[side] = metrics_for(target, reconstructed, p["brain"], artifact, p["noise"])
    result["field_retention"] = relative_field(result["candidate"]["explained_energy"], result["baseline"]["explained_energy"])
    return result


def preview(array: np.ndarray, multiplier: float = 1.) -> list:
    # Filter all 20 seconds first, then crop: prevents aliasing and artificial
    # endpoint discontinuities at the end of the eight-second display window.
    reduced = resample_poly(np.asarray(array) * multiplier, PREVIEW_RATE, SAMPLE_RATE, axis=-1)
    return np.round(reduced[..., :PREVIEW_DURATION * PREVIEW_RATE], 6).tolist()


def simulate(inputs: dict, request: dict, progress: Callable[..., None] = lambda **kwargs: None) -> dict:
    n = inputs["dictionary_count"]
    b, x = np.asarray(inputs["baseline_h"]), np.asarray(inputs["candidate_h"])
    if b.shape != x.shape or b.shape[0] != 64 or not np.isfinite(b).all() or not np.isfinite(x).all():
        raise ValueError("Candidate and baseline fields must describe exactly the same finite source columns")
    progress(stage="decoder", progress=.20, message="冻结全脑先验与共同噪声，拟合两套场重建器")
    decoders = fit_decoders(b[:, :n], x[:, :n], inputs["area_weights"])
    ids, source_info = select_patch(inputs["generation_xyz_mm"], request["brain_region"])
    source_info["bank_source_indices"] = (n + ids).tolist()
    latents = generate_latents(request["seed"], request["waveform"], inputs["generation_area_weights"][ids])
    maps, calibration = artifact_maps(inputs["baseline_xyz_mm"], inputs["candidate_xyz_mm"], decoders["signal_std_v"])
    progress(stage="propagation", progress=.40, message="同一皮层源、心搏与眨眼分别传递到两套64点布局")
    parts = {}
    for side, h in (("baseline", b), ("candidate", x)):
        p = {"brain": average_reference(h[:, n + ids] @ latents["source_am"]),
             "ecg": maps["ecg"][side][:, None] * latents["ecg"],
             "eog": maps["eog"][side][:, None] * latents["eog"],
             "noise": average_reference(latents["noise_" + side] * decoders["noise_std_v"])}
        p.update({"reconstructed_" + kind: decoders[side] @ p[kind] for kind in COMPONENTS})
        parts[side] = p
    target = parts["baseline"]["brain"]
    current_scale = request["artifact_scale"]
    progress(stage="evaluation", progress=.60, message="按200Hz完整20秒波形计算四条件及干扰强度曲线")
    conditions = [evaluate_condition(parts, target, kind, 0. if kind == "clean" else current_scale) for kind in CONDITIONS]
    curve = [evaluate_condition(parts, target, "clean", 0)]
    curve.extend(evaluate_condition(parts, target, kind, scale) for kind in ("ecg", "eog", "mixed") for scale in STRENGTHS)
    amplitude_b = float(np.sqrt(np.mean(np.ptp(target, axis=0) ** 2)))
    amplitude_x = float(np.sqrt(np.mean(np.ptp(parts["candidate"]["brain"], axis=0) ** 2)))
    progress(stage="preview", progress=.80, message="生成50Hz抗混叠显示预览；评价指标保持全采样率")
    waveforms = {"time_s": (np.arange(PREVIEW_DURATION * PREVIEW_RATE) / PREVIEW_RATE).tolist(),
                 "source_nam": preview(latents["source_am"], 1e9),
                 "ecg_latent": preview(latents["ecg"]), "eog_latent": preview(latents["eog"])}
    for side in ("baseline", "candidate"):
        waveforms[side] = {kind + "_uv": preview(values, 1e6 * (current_scale if kind in ("ecg", "eog", "reconstructed_ecg", "reconstructed_eog") else 1.)) for kind, values in parts[side].items()}
    source_info.update(waveform=request["waveform"], source_moment_norm_rms_nam=SOURCE_MOMENT_AM * 1e9,
                       patch_area_weights=(inputs["generation_area_weights"][ids] / inputs["generation_area_weights"][ids].sum()).tolist())
    return {
        "schema_version": SCHEMA_VERSION, "status": "completed", "request": request,
        "protocol": {"sample_rate_hz": SAMPLE_RATE, "duration_s": DURATION,
            "preview_rate_hz": PREVIEW_RATE, "preview_duration_s": PREVIEW_DURATION,
            "preview_filter": "scipy.signal.resample_poly 200-to-50 Hz anti-alias FIR, first 8 seconds, microvolt values rounded to 6 decimals; never used for metrics",
            "physical_electrode_count": 64, "independent_reference_dimensions": 63,
            "reference": "separate common-average reference for each 64-electrode layout; receiver index is not a common physical channel",
            "reconstruction_target": "same clean average-referenced standard64 brain field, excluding ECG, EOG and sensor noise",
            "source_prior": "4096 all-brain fixed-normal dictionary sources, independent covariance moment^2 times normalized cortical-area weights",
            "decoder": "frozen clean-prior LMMSE with common physical electrode-noise variance; no test-ROI, test-waveform or artifact training",
            "artifact_model": "hypothetical fixed-coordinate smooth ECG and EOG projections; not cardiac, torso or ocular FEM and not empirical artifact validation",
            "brain_attenuation": "already contained in the FEM lead fields; no additional distance attenuation factor",
            "noise": "independent Gaussian physical electrode noise; equal sigma across both layouts and all conditions; common random draws reused across artifact strengths",
            "nominal_prior_snr_db": NOMINAL_PRIOR_SNR_DB,
            "physical_electrode_noise_std_uv": decoders["noise_std_v"] * 1e6,
            "baseline_prior_contrast_signal_std_uv": decoders["signal_std_v"] * 1e6,
            "artifact_calibration": calibration,
            "relative_denominator_epsilon": RELATIVE_DENOMINATOR_EPSILON,
            "ar_scope": "field_retention only under this source and artifact condition; not the prior three-metric G or classification/localization accuracy",
            "curve_uses_same_brain_and_noise": True, "display_artifacts_already_scaled": True,
            "same_model_limitation": "Both layouts use the same Ernie head and conductivity model; held-out source coordinates do not constitute independent-head validation",
            "identity_noise": "Same-coordinate layouts use independent noise realizations in the live experiment; exact identity tests separately use noiseless/common-noise observations",
        },
        "source": source_info,
        "events": {"ecg_beat_times_s": latents["ecg_beat_times_s"], "blink_times_s": latents["blink_times_s"]},
        "metrics": {"pure_brain_amplitude_ratio": amplitude_x / amplitude_b if amplitude_b > 1e-15 else None,
                    "amplitude_definition": "ratio of temporal RMS maximum bipolar amplitude of the clean multiactive brain field; not percent cortex coverage",
                    "baseline_clean_bipolar_rms_uv": amplitude_b * 1e6, "candidate_clean_bipolar_rms_uv": amplitude_x * 1e6},
        "conditions": conditions, "strength_curve": curve, "waveforms": waveforms,
    }
'''

ORIGINAL_V2 = r'''
SCHEMA_VERSION = "source-reception/2"
ALGORITHM_VERSION = "source-reception-fixed-normal-v4-dk-roi"
CATALOG_SCHEMA_VERSION = "source-catalog/1"
GENERATION_COUNT = 256
CROSS_REGION_ORDER = ("frontal", "central", "parietal", "occipital", "temporal_left", "temporal_right")
COORDINATE_SYSTEM = "Ernie MRI coordinates: X right, Y anterior, Z superior; millimetres"
DEPENDENCY_PATHS = (
    "src/compact_eeg/workflows/__init__.py",
    "src/compact_eeg/workflows/paths.py",
    "src/compact_eeg/workflows/source_reception.py",
    "src/compact_eeg/workflows/source_reception_v2.py",
    "src/compact_eeg/workflows/source_roi.py",
    "src/compact_eeg/workflows/reception_forward_provider.py",
    "scripts/source_reception.py",
    "scripts/source_reception_v2.py",
    "scripts/run_source_reception_v2.py",
    "scripts/reception_forward_provider.py",
)


def validate_request(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("A v2 source request must be an object")
    mode = value.get("mode")
    if mode not in ("single_source", "multi_source", "cross_region"):
        raise ValueError("mode must be single_source, multi_source or cross_region")
    specific = {"single_source": "source_index", "multi_source": "brain_region", "cross_region": "brain_regions"}[mode]
    fields = {"record_id", "mode", specific, "waveform", "artifact_scale", "seed"}
    if "region_definition" in value:
        fields.add("region_definition")
        if value["region_definition"] != source_roi.DEFINITION_ID:
            raise ValueError("Unsupported source ROI definition")
    if set(value) != fields:
        raise ValueError(f"{mode} requires exactly {', '.join(sorted(fields))}; direction and arbitrary coordinates are not accepted")
    if mode == "single_source":
        index = value["source_index"]
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < GENERATION_COUNT:
            raise ValueError("source_index must be an integer from 0 through 255")
    if mode == "cross_region":
        regions = value["brain_regions"]
        if (not isinstance(regions, list) or not 1 <= len(regions) <= len(CROSS_REGION_ORDER)
                or any(not isinstance(region, str) or region not in CROSS_REGION_ORDER for region in regions)
                or len(set(regions)) != len(regions)):
            raise ValueError("brain_regions must contain one to six unique supported coordinate-region names")
    # Reuse v1 bounds for the unchanged physical and stochastic parameters.
    legacy.validate_request({
        "record_id": value["record_id"],
        "brain_region": value.get("brain_region", "frontal"),
        "waveform": value["waveform"], "artifact_scale": value["artifact_scale"],
        "seed": value["seed"],
    })
    result = dict(value)
    if mode == "cross_region":
        result["brain_regions"] = [region for region in CROSS_REGION_ORDER if region in value["brain_regions"]]
    return result


def cross_region_representatives(xyz: np.ndarray) -> list[dict]:
    """Assign all six anchors before selecting a subset, with stable unique IDs.

    Each anchor takes the nearest still-unassigned generation source in canonical
    region order. Equal distances choose the lowest source index. This explicit
    collision rule is a coordinate-proxy selection, not anatomical parcellation.
    """
    xyz = np.asarray(xyz, dtype=np.float64)
    if xyz.shape != (GENERATION_COUNT, 3) or not np.isfinite(xyz).all():
        raise ValueError("Cross-region representatives require the frozen 256 generation-source positions")
    available = np.ones(GENERATION_COUNT, dtype=bool)
    representatives = []
    for region in CROSS_REGION_ORDER:
        anchor = np.asarray(legacy.REGION_ANCHORS_MM[region], dtype=np.float64)
        distance_sq = np.sum((xyz - anchor) ** 2, axis=1)
        index = int(np.argmin(np.where(available, distance_sq, np.inf)))
        available[index] = False
        representatives.append({"source_region": region, "generation_source_index": index,
                                "anchor_xyz_mm": anchor.tolist(), "xyz_mm": xyz[index].tolist(),
                                "anchor_distance_mm": float(np.sqrt(distance_sq[index]))})
    return representatives


def select_cross_region_sources(xyz: np.ndarray, regions: list[str], dictionary_count: int) -> tuple[np.ndarray, np.ndarray, dict]:
    """Canonical selected subset of the full six-anchor assignment; equal power."""
    if (not isinstance(regions, list) or not 1 <= len(regions) <= len(CROSS_REGION_ORDER)
            or any(not isinstance(region, str) or region not in CROSS_REGION_ORDER for region in regions)
            or len(set(regions)) != len(regions)):
        raise ValueError("brain_regions must contain one to six unique supported coordinate-region names")
    selected = [entry for entry in cross_region_representatives(xyz) if entry["source_region"] in regions]
    ids = np.asarray([entry["generation_source_index"] for entry in selected], dtype=int)
    count = len(selected)
    weights = np.full(count, 1. / count, dtype=np.float64)
    return ids, weights, {
        "mode": "cross_region", "region": "cross_region",
        "source_regions": [entry["source_region"] for entry in selected],
        "selection_method": "one nearest unassigned generation source per coordinate anchor in fixed six-region order; full assignment computed before subset selection; not an anatomical atlas",
        "representative_assignment_order": list(CROSS_REGION_ORDER),
        "coordinate_axes": COORDINATE_SYSTEM,
        "anchor_xyz_mm": [entry["anchor_xyz_mm"] for entry in selected],
        "xyz_mm": [entry["xyz_mm"] for entry in selected],
        "anchor_distances_mm": [entry["anchor_distance_mm"] for entry in selected],
        "patch_count": count, "generation_source_indices": ids.tolist(),
        "bank_source_indices": (dictionary_count + ids).tolist(),
        "patch_area_weights": weights.tolist(),
        "source_power_weights": weights.tolist(),
        "source_weight_definition": "equal 1/K source-moment power weights, not cortical-area weights",
        "source_power_normalization": "sum of per-source mean-square moments equals SOURCE_MOMENT_AM squared; sensor field power need not stay constant",
    }


def _generation_geometry(catalog: dict) -> tuple[np.ndarray, np.ndarray]:
    xyz = np.asarray(catalog["generation_xyz_mm"], dtype=np.float64)
    normals = np.asarray(catalog["generation_normals"], dtype=np.float64)
    if xyz.shape != (GENERATION_COUNT, 3) or normals.shape != xyz.shape:
        raise ValueError("The frozen generation catalog must contain 256 xyz and normal vectors")
    if not np.isfinite(xyz).all() or not np.isfinite(normals).all():
        raise ValueError("Source geometry must be finite")
    if not np.allclose(np.linalg.norm(normals, axis=1), 1., atol=1e-6, rtol=0):
        raise ValueError("Source normals must be the unit normals used by the frozen forward model")
    return xyz, normals


def _single_source_result(inputs: dict, request: dict, progress: Callable[..., None]) -> dict:
    n = int(inputs["dictionary_count"])
    b, x = np.asarray(inputs["baseline_h"]), np.asarray(inputs["candidate_h"])
    xyz, _ = _generation_geometry(inputs)
    if b.shape != (64, n + GENERATION_COUNT) or x.shape != b.shape or not np.isfinite(b).all() or not np.isfinite(x).all():
        raise ValueError("Both forward matrices must share the complete prior and generation-source columns")
    index = request["source_index"]
    progress(stage="decoder", progress=.20, message="保持全脑先验与共同噪声；单源选择不参与重建器拟合")
    decoders = legacy.fit_decoders(b[:, :n], x[:, :n], inputs["area_weights"])
    latents = legacy.generate_latents(request["seed"], request["waveform"], np.ones(1))
    maps, calibration = legacy.artifact_maps(inputs["baseline_xyz_mm"], inputs["candidate_xyz_mm"], decoders["signal_std_v"])
    progress(stage="propagation", progress=.40, message="以原始皮层法向传播同一单源到两套64点布局")
    parts = {}
    for side, h in (("baseline", b), ("candidate", x)):
        p = {"brain": legacy.average_reference(h[:, n + index:n + index + 1] @ latents["source_am"]),
             "ecg": maps["ecg"][side][:, None] * latents["ecg"],
             "eog": maps["eog"][side][:, None] * latents["eog"],
             "noise": legacy.average_reference(latents["noise_" + side] * decoders["noise_std_v"])}
        p.update({"reconstructed_" + kind: decoders[side] @ p[kind] for kind in legacy.COMPONENTS})
        parts[side] = p
    target = parts["baseline"]["brain"]
    scale = request["artifact_scale"]
    progress(stage="evaluation", progress=.60, message="以完整20秒200Hz数据评价四条件和16个曲线点")
    conditions = [legacy.evaluate_condition(parts, target, kind, 0. if kind == "clean" else scale)
                  for kind in legacy.CONDITIONS]
    curve = [legacy.evaluate_condition(parts, target, "clean", 0.)]
    curve.extend(legacy.evaluate_condition(parts, target, kind, strength)
                 for kind in ("ecg", "eog", "mixed") for strength in legacy.STRENGTHS)
    amplitude_b = float(np.sqrt(np.mean(np.ptp(target, axis=0) ** 2)))
    amplitude_x = float(np.sqrt(np.mean(np.ptp(parts["candidate"]["brain"], axis=0) ** 2)))
    progress(stage="preview", progress=.80, message="生成抗混叠显示预览；分数不使用降采样数据")
    waveforms = {
        "time_s": (np.arange(legacy.PREVIEW_DURATION * legacy.PREVIEW_RATE) / legacy.PREVIEW_RATE).tolist(),
        "source_nam": legacy.preview(latents["source_am"], 1e9),
        "ecg_latent": legacy.preview(latents["ecg"]), "eog_latent": legacy.preview(latents["eog"]),
    }
    for side in ("baseline", "candidate"):
        waveforms[side] = {kind + "_uv": legacy.preview(values, 1e6 * (scale if kind in (
            "ecg", "eog", "reconstructed_ecg", "reconstructed_eog") else 1.)) for kind, values in parts[side].items()}
    return {
        "status": "completed", "request": request,
        "source": {"mode": "single_source", "region": "single_source", "source_index": index,
                   "selection_method": "explicit original off-dictionary generation source index; no source snapping or direction fitting",
                   "coordinate_axes": COORDINATE_SYSTEM, "xyz_mm": xyz[index:index + 1].tolist(),
                   "patch_count": 1, "generation_source_indices": [index], "bank_source_indices": [n + index],
                   "waveform": request["waveform"], "source_moment_norm_rms_nam": legacy.SOURCE_MOMENT_AM * 1e9,
                   "patch_area_weights": [1.]},
        "protocol": {
            "sample_rate_hz": legacy.SAMPLE_RATE, "duration_s": legacy.DURATION,
            "preview_rate_hz": legacy.PREVIEW_RATE, "preview_duration_s": legacy.PREVIEW_DURATION,
            "preview_filter": "v1 resample_poly 200-to-50 Hz anti-alias filter; first eight seconds only; never used for metrics",
            "physical_electrode_count": 64, "independent_reference_dimensions": 63,
            "reference": "separate common-average reference for each layout; reconstruction target is the same standard64 clean brain field",
            "reconstruction_target": "same clean average-referenced standard64 brain field, excluding ECG/EOG and sensor noise",
            "source_prior": "unchanged full-brain dictionary with independent moment^2 times normalized cortical-area covariance; not conditioned on selected source",
            "decoder": "v1 frozen clean-prior LMMSE with common physical electrode-noise variance; no selected-source or artifact training",
            "artifact_model": "unchanged hypothetical fixed-coordinate ECG/EOG fields, not measured or physiological cardiac/ocular forward models",
            "artifact_calibration": calibration,
            "brain_attenuation": "included in the FEM column; no additional distance decay",
            "noise": "same physical sigma for both layouts; independent layout draws reused across all artifact conditions and strengths",
            "nominal_prior_snr_db": legacy.NOMINAL_PRIOR_SNR_DB,
            "physical_electrode_noise_std_uv": decoders["noise_std_v"] * 1e6,
            "baseline_prior_contrast_signal_std_uv": decoders["signal_std_v"] * 1e6,
            "relative_denominator_epsilon": legacy.RELATIVE_DENOMINATOR_EPSILON,
            "ar_scope": "only the selected source and artifact condition's field-retention ratio; not all-brain coverage, localization, or classification accuracy",
            "curve_uses_same_brain_and_noise": True, "display_artifacts_already_scaled": True,
            "same_model_limitation": "shared Ernie anatomy and solver; off-dictionary does not mean independent-head validation",
            "identity_noise": "layout noise realizations remain independent; exact identity tests use common observations",
        },
        "events": {"ecg_beat_times_s": latents["ecg_beat_times_s"], "blink_times_s": latents["blink_times_s"]},
        "metrics": {"pure_brain_amplitude_ratio": amplitude_x / amplitude_b if amplitude_b > 1e-15 else None,
                    "amplitude_definition": "temporal RMS maximum bipolar clean-brain amplitude ratio, not cortical area coverage",
                    "baseline_clean_bipolar_rms_uv": amplitude_b * 1e6,
                    "candidate_clean_bipolar_rms_uv": amplitude_x * 1e6},
        "conditions": conditions, "strength_curve": curve, "waveforms": waveforms,
    }


def _cross_region_result(inputs: dict, request: dict, progress: Callable[..., None], selection=None) -> dict:
    """Additive branch: the legacy single/cluster simulation paths stay intact."""
    n = int(inputs["dictionary_count"])
    b, x = np.asarray(inputs["baseline_h"]), np.asarray(inputs["candidate_h"])
    xyz, _ = _generation_geometry(inputs)
    if b.shape != (64, n + GENERATION_COUNT) or x.shape != b.shape or not np.isfinite(b).all() or not np.isfinite(x).all():
        raise ValueError("Both forward matrices must share the complete prior and generation-source columns")
    ids, weights, source = selection if selection is not None else select_cross_region_sources(xyz, request["brain_regions"], n)
    progress(stage="decoder", progress=.20, message="保持全脑先验与共同噪声；所选测试源不参与重建器拟合")
    decoders = legacy.fit_decoders(b[:, :n], x[:, :n], inputs["area_weights"])
    latents = legacy.generate_latents(request["seed"], request["waveform"], weights)
    maps, calibration = legacy.artifact_maps(inputs["baseline_xyz_mm"], inputs["candidate_xyz_mm"], decoders["signal_std_v"])
    progress(stage="propagation", progress=.40, message="将所选固定法向源共同传播到两套64点布局")
    parts = {}
    for side, h in (("baseline", b), ("candidate", x)):
        p = {"brain": legacy.average_reference(h[:, n + ids] @ latents["source_am"]),
             "ecg": maps["ecg"][side][:, None] * latents["ecg"],
             "eog": maps["eog"][side][:, None] * latents["eog"],
             "noise": legacy.average_reference(latents["noise_" + side] * decoders["noise_std_v"])}
        p.update({"reconstructed_" + kind: decoders[side] @ p[kind] for kind in legacy.COMPONENTS})
        parts[side] = p
    target, scale = parts["baseline"]["brain"], request["artifact_scale"]
    progress(stage="evaluation", progress=.60, message="以完整20秒200Hz数据评价四条件和16个曲线点")
    conditions = [legacy.evaluate_condition(parts, target, kind, 0. if kind == "clean" else scale)
                  for kind in legacy.CONDITIONS]
    curve = [legacy.evaluate_condition(parts, target, "clean", 0.)]
    curve.extend(legacy.evaluate_condition(parts, target, kind, strength)
                 for kind in ("ecg", "eog", "mixed") for strength in legacy.STRENGTHS)
    amplitude_b = float(np.sqrt(np.mean(np.ptp(target, axis=0) ** 2)))
    amplitude_x = float(np.sqrt(np.mean(np.ptp(parts["candidate"]["brain"], axis=0) ** 2)))
    progress(stage="preview", progress=.80, message="生成抗混叠显示预览；分数不使用降采样数据")
    waveforms = {
        "time_s": (np.arange(legacy.PREVIEW_DURATION * legacy.PREVIEW_RATE) / legacy.PREVIEW_RATE).tolist(),
        "source_nam": legacy.preview(latents["source_am"], 1e9),
        "ecg_latent": legacy.preview(latents["ecg"]), "eog_latent": legacy.preview(latents["eog"]),
    }
    for side in ("baseline", "candidate"):
        waveforms[side] = {kind + "_uv": legacy.preview(values, 1e6 * (scale if kind in (
            "ecg", "eog", "reconstructed_ecg", "reconstructed_eog") else 1.)) for kind, values in parts[side].items()}
    source.update(waveform=request["waveform"], source_moment_norm_rms_nam=legacy.SOURCE_MOMENT_AM * 1e9)
    return {
        "status": "completed", "request": request, "source": source,
        "protocol": {
            "sample_rate_hz": legacy.SAMPLE_RATE, "duration_s": legacy.DURATION,
            "preview_rate_hz": legacy.PREVIEW_RATE, "preview_duration_s": legacy.PREVIEW_DURATION,
            "preview_filter": "v1 resample_poly 200-to-50 Hz anti-alias filter; first eight seconds only; never used for metrics",
            "physical_electrode_count": 64, "independent_reference_dimensions": 63,
            "reference": "separate common-average reference for each layout; reconstruction target is the same standard64 clean brain field",
            "reconstruction_target": "same clean average-referenced standard64 brain field, excluding ECG/EOG and sensor noise",
            "source_prior": "unchanged full-brain dictionary with independent moment^2 times normalized cortical-area covariance; not conditioned on selected regions",
            "decoder": "v1 frozen clean-prior LMMSE with common physical electrode-noise variance; no selected-region or artifact training",
            "artifact_model": "unchanged hypothetical fixed-coordinate ECG/EOG fields, not measured or physiological cardiac/ocular forward models",
            "artifact_calibration": calibration,
            "brain_attenuation": "included in the FEM columns; no additional distance decay",
            "noise": "same physical sigma for both layouts; independent layout draws reused across all artifact conditions and strengths",
            "nominal_prior_snr_db": legacy.NOMINAL_PRIOR_SNR_DB,
            "physical_electrode_noise_std_uv": decoders["noise_std_v"] * 1e6,
            "baseline_prior_contrast_signal_std_uv": decoders["signal_std_v"] * 1e6,
            "relative_denominator_epsilon": legacy.RELATIVE_DENOMINATOR_EPSILON,
            "ar_scope": "only the selected cross-region source mixture and artifact condition's field-retention ratio; not all-brain coverage, localization, or classification accuracy",
            "curve_uses_same_brain_and_noise": True, "display_artifacts_already_scaled": True,
            "same_model_limitation": "shared Ernie anatomy and solver; off-dictionary does not mean independent-head validation",
            "identity_noise": "layout noise realizations remain independent; exact identity tests use common observations",
            "cross_region_source_count": len(ids), "cross_region_power_weights": "equal 1/K; fixed total source-moment mean-square energy",
            "cross_region_waveforms": "existing partly shared stochastic rhythm/burst model; source waveforms are not assumed independent",
        },
        "events": {"ecg_beat_times_s": latents["ecg_beat_times_s"], "blink_times_s": latents["blink_times_s"]},
        "metrics": {"pure_brain_amplitude_ratio": amplitude_x / amplitude_b if amplitude_b > 1e-15 else None,
                    "amplitude_definition": "temporal RMS maximum bipolar clean-brain amplitude ratio, not cortical area coverage",
                    "baseline_clean_bipolar_rms_uv": amplitude_b * 1e6,
                    "candidate_clean_bipolar_rms_uv": amplitude_x * 1e6},
        "conditions": conditions, "strength_curve": curve, "waveforms": waveforms,
    }


def simulate(inputs: dict, raw_request: object, progress: Callable[..., None] = lambda **kwargs: None) -> dict:
    request = validate_request(raw_request)
    _, normals = _generation_geometry(inputs)
    if request.get("region_definition"):
        result = _cross_region_result(inputs, request, progress, source_roi.select_sources(inputs, request))
        result["protocol"].update(
            region_definition=source_roi.DEFINITION_ID,
            atlas_sha256=inputs["source_atlas"]["sha256"],
            source_grouping_rule=inputs["source_atlas"]["definition"]["rule"],
            source_power_weights=result["source"]["source_weight_definition"],
            ar_scope="selected source mixture and artifact condition's field-retention ratio",
        )
        if request["mode"] != "cross_region":
            for key in ("cross_region_source_count", "cross_region_power_weights", "cross_region_waveforms"):
                result["protocol"].pop(key, None)
    elif request["mode"] == "multi_source":
        legacy_request = {key: value for key, value in request.items() if key != "mode"}
        result = legacy.simulate(inputs, legacy_request, progress)
        result["request"] = request
        result["source"]["mode"] = "multi_source"
    elif request["mode"] == "cross_region":
        result = _cross_region_result(inputs, request, progress)
    else:
        result = _single_source_result(inputs, request, progress)
    ids = np.asarray(result["source"]["generation_source_indices"], dtype=int)
    result["schema_version"] = SCHEMA_VERSION
    result["source"]["normals_mri"] = normals[ids].tolist()
    result["source"]["orientation_mode"] = "fixed_cortical_normal"
    result["source"]["source_orientation"] = "original immutable unit cortical normals used to compute these FEM columns"
    result["protocol"].update(
        experiment_mode=request["mode"], orientation_mode="fixed_cortical_normal",
        free_orientation_supported=False, legacy_numerical_engine=legacy.ALGORITHM_VERSION,
        source_geometry=("original frozen off-dictionary positions and normals; ROI membership from native parent-face DK40 labels" if request.get("region_definition") else "legacy coordinate-proxy source selection; original frozen positions and normals"),
    )
    return result
'''


def _originals() -> tuple[types.SimpleNamespace, types.SimpleNamespace]:
    v1 = {'np': np, 're': re, 'hashlib': hashlib, 'json': json, 'sys': sys, 'scipy': scipy, 'butter': butter, 'resample_poly': resample_poly, 'sosfiltfilt': sosfiltfilt,
          'Callable': Callable, 'Path': Path, '__name__': 'slice7_source_reception'}
    exec('from __future__ import annotations\n' + ORIGINAL_V1, v1)  # noqa: S102 - the slice 7 code, verbatim
    old_v1 = types.SimpleNamespace(**{name: value for name, value in v1.items() if not name.startswith('__')})
    v2 = {'np': np, 'Path': Path, 'sys': sys, 'scipy': scipy, 'Callable': Callable, 'legacy': old_v1, 'source_roi': source_roi,
          '__name__': 'slice7_source_reception_v2'}
    exec('from __future__ import annotations\n' + ORIGINAL_V2, v2)  # noqa: S102
    return old_v1, types.SimpleNamespace(**{name: value for name, value in v2.items() if not name.startswith('__')})


OLD_V1, OLD_V2 = _originals()
N = 80  # dictionary sources of the synthetic fields
T = legacy.SAMPLE_RATE * legacy.DURATION
ATLAS = json.loads((ROOT / workflow_roi.ATLAS_PATH).read_text())
COMMON = {'record_id': '2' * 64, 'waveform': 'burst', 'artifact_scale': 1, 'seed': 2026}
PLAIN = {'record_id': '2' * 64, 'waveform': 'rhythm', 'artifact_scale': 2, 'seed': 7}
ATLAS_ID = {'region_definition': source_roi.DEFINITION_ID}
REQUESTS = {
    'single': {**COMMON, 'mode': 'single_source', 'source_index': 2, **ATLAS_ID},
    'single-plain': {**PLAIN, 'mode': 'single_source', 'source_index': 17},
    'multi': {**COMMON, 'mode': 'multi_source', 'brain_region': 'frontal', **ATLAS_ID},
    'multi-plain': {**PLAIN, 'mode': 'multi_source', 'brain_region': 'occipital'},  # the v1 engine
    'cross': {**COMMON, 'mode': 'cross_region', 'brain_regions': ['frontal', 'occipital'], **ATLAS_ID},
    'cross-plain': {**PLAIN, 'mode': 'cross_region', 'brain_regions': ['temporal_left', 'central', 'parietal']},
}
COUNTS = (8, 16, 63)


def inputs(k: int = 64, seed: int = 510) -> dict:
    """Worker inputs on the frozen generation sources and their atlas: a 64-row standard64 field and a candidate of
    the first ``k`` rows of a 64-row field, at the first ``k`` of 64 coordinates."""
    rng = np.random.default_rng(seed)
    values = {
        'dictionary_count': N, 'area_weights': rng.uniform(.5, 1.5, N),
        'generation_xyz_mm': np.asarray([s['xyz_mm'] for s in ATLAS['generation_sources']]),
        'generation_normals': np.asarray([s['normal'] for s in ATLAS['generation_sources']]),
        'generation_area_weights': rng.uniform(.5, 1.5, 256) / 256,
        'baseline_h': rng.normal(size=(64, N + 256)) * 100,
        'candidate_h': (rng.normal(size=(64, N + 256)) * 60)[:k].copy(),
        'baseline_xyz_mm': rng.normal(size=(64, 3)) * [45, 65, 35] + [0, 10, 30],
        'candidate_xyz_mm': (rng.normal(size=(64, 3)) * [20, 10, 15] + [0, 75, 30])[:k].copy(),
    }
    values['source_atlas'] = workflow_roi.load_atlas(ROOT, values, ATLAS['source_inputs_sha256'])
    return values


def run(simulate: Callable, values: dict, request: dict) -> tuple[dict, list]:
    events: list = []
    result = simulate(values, request, lambda **event: events.append(event))
    return result, events


def text(value: object) -> str:
    """The worker's JSON (its key order and the shortest float repr: equal texts are equal bits)."""
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


# The versions of a result: the slice 7 workers' and 1.0's (phase 4, slice 14), which gave each kind a name of its own.
VERSIONS = {'source-reception/1': legacy.SCHEMA_VERSION, 'source-reception/2': sr.SCHEMA_VERSION}


def at_one_zero(result: dict) -> dict:
    """A slice 7 worker's ``result`` with the version 1.0 writes in its place: what the worker of now must return."""
    return {**result, 'schema_version': VERSIONS[result['schema_version']]}


# --- 64 electrodes: the operations of before -----------------------------------------------------------------------

@pytest.mark.parametrize('name', REQUESTS)
def test_a_64_electrode_candidate_simulates_every_mode_as_the_slice_7_worker(name):
    new, new_events = run(sr.simulate, inputs(), REQUESTS[name])
    old, old_events = run(OLD_V2.simulate, inputs(), REQUESTS[name])
    assert old['schema_version'] == 'source-reception/2' and new['schema_version'] == 'source-reception-v2/2'
    assert text(new) == text(at_one_zero(old))
    assert new_events == old_events
    assert new['protocol']['physical_electrode_count'] == 64
    assert new['protocol']['independent_reference_dimensions'] == 63


def test_the_v1_engine_and_its_functions_are_those_of_the_slice_7_worker():
    values = inputs()
    request = {key: value for key, value in PLAIN.items()} | {'brain_region': 'parietal'}
    new, new_events = run(legacy.simulate, values, request)
    old, old_events = run(OLD_V1.simulate, inputs(), request)
    assert old['schema_version'] == 'source-reception/1' and new['schema_version'] == 'source-reception-v1/2'
    assert text([new, new_events]) == text([at_one_zero(old), old_events])
    b, x, w = values['baseline_h'][:, :N], values['candidate_h'][:, :N], values['area_weights']
    new, old = legacy.fit_decoders(b, x, w), OLD_V1.fit_decoders(b, x, w)
    assert new.keys() == old.keys() and all(np.array_equal(new[key], old[key]) for key in new)
    for args in ((2026, 'burst', np.ones(1)), (7, 'rhythm', np.array([.2, .3, .5]))):
        new, old = legacy.generate_latents(*args), OLD_V1.generate_latents(*args)
        assert new.keys() == old.keys()
        assert all(np.array_equal(new[key], old[key]) for key in new)
        assert np.array_equal(legacy.generate_latents(*args, 64)['noise_candidate'], old['noise_candidate'])
    new = legacy.artifact_maps(values['baseline_xyz_mm'], values['candidate_xyz_mm'], 3e-7)
    old = OLD_V1.artifact_maps(values['baseline_xyz_mm'], values['candidate_xyz_mm'], 3e-7)
    assert new[1] == old[1]
    assert all(np.array_equal(new[0][kind][side], old[0][kind][side]) for kind in new[0] for side in new[0][kind])


# --- K electrodes: the rules, replicated independently ---------------------------------------------------------------

def projector(n: int) -> np.ndarray:
    """The common-average projector of ``n`` channels."""
    return np.eye(n) - np.full((n, n), 1 / n)


def prior(values: dict) -> dict:
    """The prior and noise of the standard64 calibration: moment^2 times the normalized area weights, and the
    physical noise sigma that puts the standard64 prior contrast at 20 dB."""
    b = values['baseline_h'][:, :N]
    w = values['area_weights'] / values['area_weights'].sum()
    m2 = legacy.SOURCE_MOMENT_AM ** 2
    signal_var = m2 * np.trace(projector(64) @ (b * w) @ b.T @ projector(64)) / 63
    return {'w': w, 'm2': m2, 'sigma': float(np.sqrt(signal_var * 10 ** (-legacy.NOMINAL_PRIOR_SNR_DB / 10))),
            'signal': float(np.sqrt(signal_var))}


def lmmse(values: dict, x: np.ndarray) -> np.ndarray:
    """The LMMSE decoder (64 x K) of the clean average-referenced standard64 target from the average-referenced
    observation of the K-row candidate field ``x`` with white physical noise, by pseudo-inverse."""
    p = prior(values)
    b, k = values['baseline_h'][:, :N], len(x)
    pb, px = projector(64), projector(k)
    cross = p['m2'] * pb @ (b * p['w']) @ x[:, :N].T @ px
    observed = p['m2'] * px @ (x[:, :N] * p['w']) @ x[:, :N].T @ px + p['sigma'] ** 2 * px
    return cross @ np.linalg.pinv(observed, rcond=1e-12, hermitian=True)


def risk(values: dict, x: np.ndarray, decoder: np.ndarray) -> float:
    """The expected squared reconstruction error of ``decoder`` under the prior and the noise."""
    p = prior(values)
    b, k = values['baseline_h'][:, :N], len(x)
    pb, px = projector(64), projector(k)
    czz = p['m2'] * pb @ (b * p['w']) @ b.T @ pb
    cyz = p['m2'] * px @ (x[:, :N] * p['w']) @ b.T @ pb
    cyy = p['m2'] * px @ (x[:, :N] * p['w']) @ x[:, :N].T @ px + p['sigma'] ** 2 * px
    return float(np.trace(czz) - 2 * np.trace(decoder @ cyz) + np.trace(decoder @ cyy @ decoder.T))


def relative(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a - b) / np.linalg.norm(b))


@pytest.mark.parametrize('k', COUNTS)
def test_the_decoder_of_a_k_electrode_candidate_is_the_lmmse_estimator_of_the_standard64_target(k):
    values, full = inputs(k), inputs()
    b, w = values['baseline_h'][:, :N], values['area_weights']
    decoders = legacy.fit_decoders(b, values['candidate_h'][:, :N], w)
    assert decoders['candidate'].shape == (64, k)
    assert relative(decoders['candidate'], lmmse(values, values['candidate_h'])) < 1e-9
    # It sees only the candidate's own contrasts: a common offset of its K channels is not received.
    assert np.abs(decoders['candidate'] @ np.ones(k)).max() < 1e-12 * np.abs(decoders['candidate']).max()
    # The standard64 side and the calibration do not depend on the candidate.
    reference = legacy.fit_decoders(b, full['candidate_h'][:, :N], w)
    assert np.array_equal(decoders['baseline'], reference['baseline'])
    assert (decoders['signal_std_v'], decoders['noise_std_v']) == (reference['signal_std_v'], reference['noise_std_v'])
    p = prior(values)
    assert abs(decoders['noise_std_v'] / p['sigma'] - 1) < 1e-12 and abs(decoders['signal_std_v'] / p['signal'] - 1) < 1e-12


def test_the_independent_decoder_reproduces_the_64_electrode_decoders():
    values = inputs()
    decoders = legacy.fit_decoders(values['baseline_h'][:, :N], values['candidate_h'][:, :N], values['area_weights'])
    assert relative(decoders['candidate'], lmmse(values, values['candidate_h'])) < 1e-9
    assert relative(decoders['baseline'], lmmse(values, values['baseline_h'])) < 1e-9


def test_nested_candidates_of_standard64_rows_lose_expected_error_up_to_standard64():
    """A candidate of the first K standard64 rows and coordinates: its contrasts are functions of those of the
    larger sets, so its expected error does not fall below theirs, and at 64 it is the standard64 decoder."""
    values = inputs()
    b = values['baseline_h']
    risks = []
    for k in (8, 12, 16, 32, 48, 63):
        decoder = legacy.fit_decoders(b[:, :N], b[:k, :N], values['area_weights'])['candidate']
        risks.append(risk(values, b[:k], decoder))
        # No other decoder of these K channels does better (it is the LMMSE one).
        assert risks[-1] <= risk(values, b[:k], lmmse(values, b[:k]) * (1 + 1e-3)) * (1 + 1e-12)
    full = legacy.fit_decoders(b[:, :N], b[:, :N], values['area_weights'])
    assert np.array_equal(full['candidate'], full['baseline'])
    risks.append(risk(values, b, full['candidate']))
    assert all(later <= earlier * (1 + 1e-9) for earlier, later in zip(risks, risks[1:])), risks
    assert risks[0] > risks[-1]


@pytest.mark.parametrize('k', COUNTS)
def test_the_candidate_noise_is_the_first_k_rows_of_its_stream(k):
    for seed, waveform, weights in ((2026, 'burst', np.ones(1)), (7, 'rhythm', np.array([.1, .2, .3, .4]))):
        full, latents = legacy.generate_latents(seed, waveform, weights), legacy.generate_latents(seed, waveform, weights, k)
        stream = np.random.SeedSequence(seed).spawn(4)[3]
        assert np.array_equal(latents['noise_candidate'], np.random.default_rng(stream).normal(size=(k, T)))
        assert np.array_equal(latents['noise_candidate'], full['noise_candidate'][:k])
        assert latents.keys() == full.keys()
        for name in latents:
            if name != 'noise_candidate':
                assert np.array_equal(latents[name], full[name]), name


def ecg(xyz: np.ndarray) -> np.ndarray:
    x, y, z = (np.asarray(xyz) / 100).T
    return .65 * z - .30 * y + .25 * x + .25 * x * z + .20 * y ** 2


def eog(xyz: np.ndarray) -> np.ndarray:
    xyz = np.asarray(xyz)
    width = np.array([48., 45., 55.])
    return sum(scale * np.exp(-.5 * np.sum(((xyz - centre) / width) ** 2, axis=1))
               for scale, centre in ((1., [-30., 100., 22.]), (.9, [30., 100., 22.])))


@pytest.mark.parametrize('k', COUNTS)
def test_the_artifact_maps_of_a_k_electrode_candidate_are_taken_at_its_coordinates_under_the_standard64_calibration(k):
    values, full = inputs(k), inputs()
    maps, calibration = legacy.artifact_maps(values['baseline_xyz_mm'], values['candidate_xyz_mm'], 3e-7)
    maps64, calibration64 = legacy.artifact_maps(full['baseline_xyz_mm'], full['candidate_xyz_mm'], 3e-7)
    assert calibration == calibration64
    for kind, field, factor in (('ecg', ecg, 1.), ('eog', eog, 3.)):
        raw_b = field(values['baseline_xyz_mm'])
        coefficient = 3e-7 * factor / np.sqrt(np.mean((raw_b - raw_b.mean()) ** 2))
        raw_x = field(values['candidate_xyz_mm'])
        assert maps[kind]['candidate'].shape == (k,)
        assert np.allclose(maps[kind]['candidate'], (raw_x - raw_x.mean()) * coefficient, rtol=1e-12, atol=0)
        assert np.array_equal(maps[kind]['baseline'], maps64[kind]['baseline'])


def replicate(values: dict, request: dict, result: dict) -> dict:
    """The candidate's scores of a K-electrode run, from the rules alone: the sources the result names, the latents
    of the request's seed with the candidate's first K noise rows, the analytic maps, the LMMSE decoder."""
    k, n = len(values['candidate_h']), N
    p = prior(values)
    ids = np.asarray(result['source']['generation_source_indices'])
    weights = np.asarray(result['source']['patch_area_weights'])
    latents = legacy.generate_latents(request['seed'], request['waveform'], weights)
    noise = np.random.default_rng(np.random.SeedSequence(request['seed']).spawn(4)[3]).normal(size=(k, T))
    pb, px = projector(64), projector(k)
    target = pb @ values['baseline_h'][:, n + ids] @ latents['source_am']
    received = {'brain': px @ values['candidate_h'][:, n + ids] @ latents['source_am'], 'noise': px @ noise * p['sigma']}
    for kind, field, factor in (('ecg', ecg, 1.), ('eog', eog, 3.)):
        raw_b = field(values['baseline_xyz_mm'])
        coefficient = p['signal'] * factor / np.sqrt(np.mean((raw_b - raw_b.mean()) ** 2))
        received[kind] = (px @ field(values['candidate_xyz_mm']) * coefficient)[:, None] * latents[kind]
    decoder = lmmse(values, values['candidate_h'])
    scores = {}
    for condition in result['conditions'] + result['strength_curve']:
        name, scale = condition['condition'], condition['artifact_scale']
        active = () if name == 'clean' else ('ecg', 'eog') if name == 'mixed' else (name,)
        artifact = sum((received[kind] * scale for kind in active), np.zeros((k, T)))
        estimate = decoder @ (received['brain'] + received['noise'] + artifact)
        scores[(name, scale)] = {
            'explained_energy': 1 - np.mean((estimate - target) ** 2) / np.mean(target ** 2),
            'brain_power_uv2': np.mean(received['brain'] ** 2) * 1e12,
            'noise_power_uv2': np.mean(received['noise'] ** 2) * 1e12,
            'artifact_power_uv2': np.mean(artifact ** 2) * 1e12}
    amplitude = np.sqrt(np.mean(np.ptp(received['brain'], axis=0) ** 2)) * 1e6
    return {'scores': scores, 'amplitude_uv': amplitude}


@pytest.mark.parametrize('k', COUNTS)
@pytest.mark.parametrize('name', REQUESTS)
def test_a_k_electrode_candidate_is_scored_by_the_rules_against_an_unchanged_standard64_side(name, k):
    values, request = inputs(k), REQUESTS[name]
    result, events = run(sr.simulate, values, request)
    reference, reference_events = run(sr.simulate, inputs(), request)
    # Format: K received candidate channels, 64 reconstructed, the 64 of standard64; the members of a 64 result.
    assert text(list(result)) == text(list(reference))
    waves = result['waveforms']
    for trace, rows in waves['candidate'].items():
        assert len(rows) == (64 if trace.startswith('reconstructed_') else k), trace
        assert all(len(row) == legacy.PREVIEW_RATE * legacy.PREVIEW_DURATION for row in rows)
    assert all(len(rows) == 64 for rows in waves['baseline'].values())
    assert waves['baseline'] == reference['waveforms']['baseline']
    for key in ('time_s', 'source_nam', 'ecg_latent', 'eog_latent'):
        assert waves[key] == reference['waveforms'][key]
    assert result['source'] == reference['source'] and result['events'] == reference['events']
    # The protocol states K and K - 1 and the candidate's rules; everything else is the 64-electrode protocol.
    protocol, base = result['protocol'], reference['protocol']
    assert list(protocol) == list(base)
    assert (protocol['physical_electrode_count'], protocol['independent_reference_dimensions']) == (k, k - 1)
    assert protocol['decoder'] == base['decoder'] + (
        f"; the {k}-electrode candidate's decoder maps its {k - 1} Helmert contrasts to the 63 standard64 target contrasts")
    assert protocol['noise'] == base['noise'] + f'; the {k}-electrode candidate takes the first {k} rows of its 64-row noise stream'
    changed = {'physical_electrode_count', 'independent_reference_dimensions', 'decoder', 'noise'}
    if name == 'multi-plain':  # the v1 engine names both layouts
        changed.add('reference')
        assert protocol['reference'] == (f'separate common-average reference for the standard64 layout and the '
                                         f'{k}-electrode candidate; receiver index is not a common physical channel')
    assert {key: value for key, value in protocol.items() if key not in changed} == \
        {key: value for key, value in base.items() if key not in changed}
    # The standard64 side is that of a 64-electrode candidate, bit for bit; the candidate follows the rules.
    expected = replicate(values, request, result)
    for condition, other in zip(result['conditions'] + result['strength_curve'],
                                reference['conditions'] + reference['strength_curve']):
        assert text(condition['baseline']) == text(other['baseline'])
        candidate = condition['candidate']
        rule = expected['scores'][(condition['condition'], condition['artifact_scale'])]
        assert abs(candidate['explained_energy'] - rule['explained_energy']) < 1e-9
        assert abs(candidate['nmse'] - (1 - rule['explained_energy'])) < 1e-9
        for key in ('brain_power_uv2', 'noise_power_uv2', 'artifact_power_uv2'):
            assert abs(candidate[key] - rule[key]) <= 1e-9 * max(rule[key], 1e-30), key
        baseline_energy = condition['baseline']['explained_energy']
        assert condition['field_retention'] == (candidate['explained_energy'] / baseline_energy
                                                if baseline_energy > legacy.RELATIVE_DENOMINATOR_EPSILON else None)
    metrics = result['metrics']
    assert metrics['baseline_clean_bipolar_rms_uv'] == reference['metrics']['baseline_clean_bipolar_rms_uv']
    assert abs(metrics['candidate_clean_bipolar_rms_uv'] / expected['amplitude_uv'] - 1) < 1e-9
    # The propagation message names both counts; the other messages are those of 64.
    messages = [event['message'] for event in events]
    others = [event['message'] for event in reference_events]
    assert len(messages) == len(others)
    differing = [(a, b) for a, b in zip(messages, others) if a != b]
    assert len(differing) == 1 and '64点布局' in differing[0][1]
    assert differing[0][0] == differing[0][1].replace('两套64点布局', f'标准64点与{k}点布局')


# --- Refusals -------------------------------------------------------------------------------------------------------

def message(call: Callable) -> str:
    with pytest.raises(ValueError) as caught:
        call()
    return str(caught.value)


def test_64_electrode_refusals_keep_their_messages():
    values = inputs()
    b, x, w = values['baseline_h'][:, :N], values['candidate_h'][:, :N], values['area_weights']
    for args in ((b[:63], x, w), (b, x[:, :-1], w), (b, x, w[:-1]), (b, x[:7], w), (b, np.vstack([x, x[:1]]), w)):
        assert message(lambda: legacy.fit_decoders(*args)) == message(lambda: OLD_V1.fit_decoders(*args)) == \
            'Decoder dictionary must be matching 64-channel matrices and one area weight per source'
    for change in ({'candidate_h': values['candidate_h'][:, :-1]}, {'candidate_h': values['candidate_h'][:7]},
                   {'baseline_h': values['baseline_h'][:63]}):
        for name in ('single-plain', 'cross-plain'):
            changed = {**inputs(), **change}
            assert message(lambda: sr.simulate(changed, REQUESTS[name])) == \
                message(lambda: OLD_V2.simulate({**inputs(), **change}, REQUESTS[name]))
        assert message(lambda: legacy.simulate({**inputs(), **change}, {**PLAIN, 'brain_region': 'frontal'})) == \
            message(lambda: OLD_V1.simulate({**inputs(), **change}, {**PLAIN, 'brain_region': 'frontal'}))


def test_k_electrode_refusals_name_the_count():
    values = inputs(16)
    b, x, w = values['baseline_h'][:, :N], values['candidate_h'][:, :N], values['area_weights']
    assert message(lambda: legacy.fit_decoders(b, x, w[:-1])) == (
        'Decoder dictionary must be a 64-channel baseline and a 16-channel candidate over the same sources and one '
        'area weight per source')
    assert message(lambda: sr.simulate({**values, 'candidate_h': values['candidate_h'][:, :-1]},
                                       REQUESTS['single-plain'])) == \
        'Both forward matrices must share the complete prior and generation-source columns'
    for rows in (7, 65, True, 16.0):
        assert message(lambda: legacy.generate_latents(1, 'burst', np.ones(1), rows)) == \
            'The candidate must have 8 to 64 noise rows'
    for k in (7, 64):
        assert message(lambda: legacy.candidate_protocol({}, k)) == 'A candidate protocol needs 8 to 63 electrodes'
    # v1 requests stay 64-point: a K layout is refused before any file is read.
    record = {'id': '3' * 64, 'status': 'completed',
              'layout': {'xyzMm': values['candidate_xyz_mm'].tolist(), 'referenceXyzMm': values['baseline_xyz_mm'].tolist()}}
    request = {'record_id': '3' * 64, 'brain_region': 'frontal', 'waveform': 'burst', 'artifact_scale': 1, 'seed': 1}
    assert message(lambda: workflow_v1.load_inputs(ROOT / 'missing-root', {'request': request, 'record': record})) == \
        'layout.xyzMm must contain exactly 64 finite 3D millimetre coordinates'


# --- The forward provider for K records ------------------------------------------------------------------------------

def k_record(frozen: dict, rows: list[int], *, labels: list[int] | None = None) -> dict:
    return {'id': 'c' * 64, 'status': 'completed', 'dataset_id': 'cache',
            'request': {'electrode_count': len(rows)},
            'layout': {'xyzMm': frozen['xyz'][rows].tolist(), 'referenceXyzMm': frozen['ref'].tolist(),
                       'regionIndices': labels or [i % 2 for i in range(len(rows))]}}


def k_design(frozen: dict, count: int, forward_mode: str = 'direct_fem', table_id: str | None = None) -> dict:
    """A completed design evaluation of ``count`` points, the first off the bank (as completed_design for 64)."""
    xyz = frozen['xyz'][:count].copy()
    xyz[0, 1] += .01
    labels = [i % 2 for i in range(count)]
    result = {'schema': 'design-evaluation/1', 'status': 'completed', 'forward_mode': forward_mode,
              'evaluated_xyz_mm': xyz.tolist(), 'request': {'design': {
                  'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'xyz_mm': (xyz + [0, .1, 0]).tolist(),
                  'region_indices': labels}}, 'provenance': {'bank_sha256': frozen['bank_sha']}}
    if table_id is not None:
        result['native_qa'] = {'scalp_node_table': {'table_id': table_id}}
    key = 'd' * 64
    path = frozen['root'] / 'results/v2/design_evaluation_jobs' / key / 'cache.json'
    write_json(path, {'key': key, 'result': result})
    return {'id': key, 'status': 'completed', 'dataset_id': 'design_evaluation',
            'layout': {'xyzMm': xyz.tolist(), 'referenceXyzMm': frozen['ref'].tolist(), 'regionIndices': labels},
            'provenance': {'design_result': {'path': str(path.relative_to(frozen['root'])),
                                             'sha256': provider.sha256_file(path)}}}


@pytest.mark.parametrize('count', (8, 16, 63))
def test_a_k_search_reads_its_bank_rows_in_its_order(frozen, monkeypatch, count):
    monkeypatch.setattr(provider, '_run_native', lambda *a: pytest.fail('native branch called'))
    rows = list(range(79, 79 - count, -1))
    data, p = provider.load_reception_forward(frozen['root'], k_record(frozen, rows), allow_native=True)
    assert data['candidate_h'].shape == (count, 4352) and data['baseline_h'].shape == (64, 4352)
    np.testing.assert_array_equal(data['candidate_h'], frozen['hc'][rows])
    np.testing.assert_array_equal(data['candidate_xyz_mm'], frozen['xyz'][rows])
    assert p['forward_mode'] == 'exact_bank' and p['candidate_bank_indices'] == rows and not p['fem_recomputed']
    assert p['candidate_coordinate_identity']['shape'] == [count, 3]
    assert not (frozen['root'] / provider.CACHE_RELATIVE_ROOT).exists()


def test_a_k_evaluation_solves_its_points_once_and_reads_its_native_cache(frozen, monkeypatch):
    record = k_design(frozen, 16)
    calls = []

    def native(root, xyz, progress, spacing_mm):
        calls.append(np.asarray(xyz).copy())
        return frozen['hc'][:16].copy(), xyz.copy(), 0., {
            'head_hashes': frozen['head'], 'reference_relative_difference': 2e-13,
            'source_qa': {'test_stub': True}, 'fem_qa': {'test_stub': True}}
    monkeypatch.setattr(provider, '_run_native', native)
    with pytest.raises(provider.ForwardComputationRequired):
        provider.load_reception_forward(frozen['root'], record)
    data, first = provider.load_reception_forward(frozen['root'], record, allow_native=True)
    repeated, second = provider.load_reception_forward(frozen['root'], record)
    assert len(calls) == 1 and calls[0].shape == (16, 3)
    assert (first['forward_mode'], second['forward_mode']) == ('native_fem_new', 'native_fem_cache')
    for key in data:
        np.testing.assert_array_equal(data[key], repeated[key])
    np.testing.assert_array_equal(data['candidate_h'], frozen['hc'][:16])
    manifest = json.loads((frozen['root'] / second['forward_manifest_path']).read_text())
    assert manifest['array_identities']['candidate_h']['shape'] == [16, 4352]
    assert manifest['array_identities']['evaluated_candidate_xyz_mm']['shape'] == [16, 3]
    assert len(second['evaluated_candidate_xyz_mm']) == 16


def test_a_k_evaluation_from_the_scalp_node_table_reuses_that_table(frozen, monkeypatch):
    record = k_design(frozen, 8, 'scalp_node_table', 'table-1')

    def table(root, xyz, progress, spacing_mm):
        return frozen['hc'][:8].copy(), xyz.copy(), 0., {
            'head_hashes': frozen['head'], 'reference_relative_difference': 1e-13,
            'scalp_node_table': {'table_id': 'table-1'}}
    monkeypatch.setattr(provider, '_run_table', table)
    monkeypatch.setattr(provider, '_run_native', lambda *a: pytest.fail('native branch called'))
    data, p = provider.load_reception_forward(frozen['root'], record)
    assert p['forward_mode'] == 'scalp_node_table' and len(p['evaluated_candidate_xyz_mm']) == 8
    np.testing.assert_array_equal(data['candidate_h'], frozen['hc'][:8])
    monkeypatch.setattr(provider, '_run_table', fake_table(frozen, 'table-1'))  # 64 field rows for 8 points
    assert message(lambda: provider.load_reception_forward(frozen['root'], record)) == \
        'Candidate forward field must be finite 8x4352'

    def moved(root, xyz, progress, spacing_mm):  # 64 evaluated coordinates for 8 points
        return frozen['hc'][:8].copy(), frozen['xyz'].copy(), 0., {
            'head_hashes': frozen['head'], 'reference_relative_difference': 1e-13,
            'scalp_node_table': {'table_id': 'table-1'}}
    monkeypatch.setattr(provider, '_run_table', moved)
    assert message(lambda: provider.load_reception_forward(frozen['root'], record)) == \
        'table evaluated coordinates must be a finite 8x3 array'


def test_k_records_are_refused_with_their_count(frozen, monkeypatch):
    record = k_record(frozen, list(range(16)))
    record['layout']['xyzMm'][3] = record['layout']['xyzMm'][2]
    assert message(lambda: provider.load_reception_forward(frozen['root'], record)) == \
        'Record requires 16 distinct physical coordinates'
    for rows in (list(range(7)), list(range(65))):
        record = k_record(frozen, rows)
        assert message(lambda: provider.load_reception_forward(frozen['root'], record)) == \
            'record coordinates must be a finite 64x3 array'
    record = k_design(frozen, 16)

    def native(root, xyz, progress, spacing_mm):  # a solve of the wrong row count
        return frozen['hc'][:64].copy(), xyz.copy(), 0., {
            'head_hashes': frozen['head'], 'reference_relative_difference': 2e-13}
    monkeypatch.setattr(provider, '_run_native', native)
    assert message(lambda: provider.load_reception_forward(frozen['root'], record, allow_native=True)) == \
        'Candidate forward field must be finite 16x4352'
    # The design's own coordinates are checked with its count.
    path = frozen['root'] / record['provenance']['design_result']['path']
    payload = json.loads(path.read_text())
    payload['result']['evaluated_xyz_mm'] = payload['result']['evaluated_xyz_mm'][:15]
    path.unlink()
    write_json(path, payload)
    record['provenance']['design_result']['sha256'] = provider.sha256_file(path)
    assert message(lambda: provider.load_reception_forward(frozen['root'], record)) == \
        'frozen evaluated coordinates must be a finite 16x3 array'


def test_a_k_search_runs_end_to_end_through_the_v2_worker(frozen):
    """``run_experiment`` on the frozen bank: the record's K rows reach the simulation, whose result keeps the
    record's layout and has K received candidate channels. The code it records is the closure of the v2 worker under
    the root (the ``frozen`` root holds the manifest and a stand-in file for every module), by module name."""
    rows = list(range(8, 24))
    record = k_record(frozen, rows)
    request = {'record_id': record['id'], 'mode': 'single_source', 'source_index': 5, 'waveform': 'burst',
               'artifact_scale': 1, 'seed': 2026}
    result = workflow_v2.run_experiment(frozen['root'], {'request': request, 'record': record})
    assert result['layout'] == {key: record['layout'][key] for key in ('xyzMm', 'referenceXyzMm', 'regionIndices')}
    assert result['provenance']['candidate_bank_indices'] == rows
    assert len(result['waveforms']['candidate']['brain_uv']) == 16
    assert len(result['waveforms']['candidate']['reconstructed_brain_uv']) == 64
    assert result['protocol']['physical_electrode_count'] == 16
    code = result['provenance']['code_sha256']
    assert code == code_identity.digests(frozen['root'], 'run_source_reception_v2')
    assert list(code) == [*worker_files.closure_paths('run_source_reception_v2'),
                          *worker_files.resource_paths('run_source_reception_v2')]
    assert {'eeglayoutlab.workflows.source_reception_v2',
            'eeglayoutlab.adapters.source_roi', 'eeglayoutlab.forward.reception_forward_provider',
            'eeglayoutlab.adapters.paths', 'eeglayoutlab.core.simulation.source_reception',
            'eeglayoutlab.core.simulation.source_reception_v2', 'eeglayoutlab.core.simulation.source_roi',
            'eeglayoutlab.workers.run_source_reception_v2'} <= set(code)
    # One byte of a module of the closure is another code identity; without the manifest the worker cannot name its
    # code and the experiment fails before it simulates.
    module = frozen['root'] / 'src/eeglayoutlab/adapters/source_roi.py'
    module.write_bytes(module.read_bytes() + b'#')
    changed = workflow_v2.run_experiment(frozen['root'], {'request': request, 'record': record})
    changed = changed['provenance']['code_sha256']
    assert {name for name in code if changed[name] != code[name]} == {'eeglayoutlab.adapters.source_roi'}
    (frozen['root'] / code_identity.MANIFEST).unlink()
    with pytest.raises((FileNotFoundError, ValueError)):
        workflow_v2.run_experiment(frozen['root'], {'request': request, 'record': record})
