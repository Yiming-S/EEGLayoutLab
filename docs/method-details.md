# Method details

This page details how the forward model, source prior, signal simulation, and layout searches are implemented. See [Model and metrics](model-and-metrics.md) for metric definitions and [Historical studies](historical-studies.md) for earlier batches. Values below reflect the default Ernie protocol (4,096 dictionary sources, 256 generation sources).

## Signal model

Source activity `j` maps to electrode potentials through the head's forward matrix `H`:

```text
y(t) = H j(t) + epsilon(t)
y_i(t) = Σ_q H_iq j_q(t) + epsilon_i(t),   q = 1, ..., Q
```

- `j` (`Q × 1`): dipole moments along fixed cortical normals, in A m.
- `H` (`N × Q`): potential per unit dipole moment, in V/(A m).
- `epsilon`: sensor noise calibrated at `standard64` ([layout comparison](#layout-comparison)).
- `y` (`N × 1`): electrode potentials in V (displayed in µV).

Searches default to `N = 64` (or optional `electrode_count ∈ {8, 12, 16, 24, 32, 48}`), and the electrode editor adjusts active channels on parents of 8–64 electrodes. Every layout reconstructs the same 63-dimensional reference-free `standard64` field.

## Forward model

1. **Head:** SimNIBS Ernie tetrahedral volume mesh with per-tissue isotropic conductivities (varied explicitly in [conductivity scenarios](model-and-metrics.md#model-mismatch-and-other-heads)).
2. **Geometry:** Cortical-normal dipoles on the central cortical surface and point electrodes on the exterior scalp.
3. **Solution:** Quasi-static SimNIBS FEM solved by reciprocity with MUMPS.

Bank candidates reuse precomputed rows; new coordinates project onto the scalp and read from the scalp-node table or a direct FEM solve ([coordinate evaluation](#coordinate-evaluation)).

### FEM and reciprocity

Potential `phi` satisfies `div(sigma grad phi) = div J_p`, discretized via FEM with one gauge node held at zero potential. By reciprocity, injecting unit current `I` at electrode `i` (distributed over its scalp triangle via barycentric weights) and withdrawing at the gauge node yields field `E_i`:

```text
H_iq = -n_qᵀ E_i(r_q) / I
[H] = V/(A m),   [j] = A m,   [H j] = V
```

Fields are interpolated from gray-matter elements (the 108 of 4,352 Ernie sources outside gray-matter elements take the nearest gray-matter node, ≤ 1.55 mm away) and scaled by 1000 from mm⁻¹ to V/m. Implemented in `FixedMeshLeadfield.evaluate` ([`cortical_fem.py`](../src/eeglayoutlab/forward/cortical_fem.py)) following the SimNIBS [EEG leadfield tutorial](https://simnibs.github.io/simnibs/build/html/tutorial/advanced/eeg_leadfields.html).

## Source activity

| Calculation | How sources are used |
| --- | --- |
| Field reconstruction retention | Analytical expected error from source covariance (no time series generated) |
| Amplitude retention (lower 10%) | Ratio of max bipolar amplitude per column of `H` |
| Relative localization score | 256 off-dictionary sources activated individually with 16 noise draws each, scanned against the 4,096-source dictionary |
| Signal simulation | 1–6 selected sources driven by synthetic waveforms and passed through both layouts' `H` |

### Source sampling and covariance

The 4,096 dictionary sources (2,048/hemisphere) come from deterministic farthest-point sampling on the retained central cortex; the 256 generation sources (128/hemisphere) are area-weighted triangle samples (median 2.7 mm from the nearest dictionary source). Both sets are frozen in `cortical_input_arrays.npz`.

```text
E[j] = 0
C_j = a² diag(w_1, ..., w_Q),   Σ_q w_q = 1
C_yy = H C_j Hᵀ + C_epsilon
```

Here `w_q` is each source's share of cortical area and `a = 10 nA m`. A [data-derived prior](model-and-metrics.md#data-derived-source-prior) can replace the area weights. Implemented in `LayoutSearchMetrics` ([`layout_search_metrics.py`](../src/eeglayoutlab/core/metrics/layout_search_metrics.py)). Signal simulation groups generation sources into six DK40 atlas ROIs ([source ROIs](SOURCE_ROI_VALIDATION.md)).

### Waveforms

Single-source mode picks one generation source; local mode picks six within one ROI; cross-region mode picks one fixed representative per 1–6 chosen ROIs.

```text
s_q(t) = 0.65 b_0(t) + 0.50 b_q(t) + 0.30 sin(2π f_q t + φ_q)
j_q(t) = a sqrt(w̃_q) UnitRMS[ g(t) s_q(t) ]
g(t)   = 0.12 + Σ_{c ∈ {2.5, 7, 12, 17} s} exp(-0.5 ((t - c) / 0.65 s)²)
a = 10 nA m,   Σ_q w̃_q = 1,   sqrt( Σ_q mean_t j_q(t)² ) = a
```

Shared `b_0` and source-specific `b_q` are 6–18 Hz band-limited Gaussian noise (3rd-order zero-phase Butterworth, unit RMS), `f_q ∈ [9, 11]` Hz, and `φ_q` is seeded random phase. Rhythm mode sets `g(t) = 1`; burst mode applies `g(t)`. Weights are `1` (single), normalized area weights (local), or `1/K` (cross-region). Reconstruction keeps the whole-brain dictionary prior (`generate_latents` / `fit_decoders` in [`source_reception.py`](../src/eeglayoutlab/core/simulation/source_reception.py) and `_single_source_result` in [`source_reception_v2.py`](../src/eeglayoutlab/core/simulation/source_reception_v2.py)).

## Layout comparison

```text
y_B(t) = H_B j(t) + epsilon_B(t)
y_X(t) = H_X j(t) + epsilon_X(t)
z_B(t) = H_B j(t)
```

Reconstruction and localization apply Helmert contrasts `P_N` (`(N − 1) × N`, orthonormal rows orthogonal to `1`) to remove the common reference; `standard64` has 63 reference-free dimensions. Noise variance is calibrated once at `standard64` in volts:

```text
sigma² = 10^(-SNR/10) · tr( P_64 H_B C_j H_Bᵀ P_64ᵀ ) / 63
```

Both layouts use the same `sigma`, so a layout's effective SNR scales with the brain signal it captures.

## ECG and EOG

```text
y(t) = H j(t) + a_ECG(t) + a_EOG(t) + epsilon(t)
```

Signal simulation adds synthetic ECG (~72 bpm P–Q–R–S–T template, jittered 0.72–0.95 s, spread via a low-order spatial polynomial) and EOG (five jittered blinks, two eye-centered Gaussian lobes). Spatial RMS at `standard64` is calibrated to 1× (ECG) and 3× (EOG) the reference-free brain RMS, scaled by `0, 0.5, 1, 2, or 4`. ECG and EOG apply to signal simulation only.

## Default parameters

| Item | Default |
| --- | --- |
| Head and reference | Ernie FEM head; `standard64` template matched to BioSemi64 names |
| Sources | 4,096 dictionary (2,048/hemi) + 256 off-dictionary generation (128/hemi) |
| Forward banks | Candidate bank `5,387 × 4,352` (4,847 after exposure screen); reference `64 × 4,352` |
| Strength, noise, localization | `a = 10 nA m`, nominal SNR `20 dB` at `standard64`, 16 noise draws per generation source |
| Signal simulation | Scored at `200 Hz × 20 s` (4,000 samples); previewed at `50 Hz × 8 s` anti-aliased |

## Local layout search

Regional searches (`strict-radius-local/13-own-stage-merit`, [`search/local_radius.py`](../src/eeglayoutlab/core/search/local_radius.py)) place `K` electrodes (`64` default, or `8, 12, 16, 24, 32, 48`) across `R` disconnected ROI-constrained scalp graph patches with minimum chord spacing `s` (`4 mm` default, or any value from `0.01` to `12 mm` in `0.01 mm` steps).

- **Centre selection & screening:** Enumerates all centre combinations up to 256 (otherwise a 24-tuple leadfield-power/spread shortlist), seeds 2 starts per tuple (+ Schur/water-filling starts under `adaptive`), and runs 1-sweep successive halving across up to 6 tuples to keep 2 finalists.
- **Exact-construction fallback:** If bounded construction finds no layout for a balanced request (common at wide spacing + small radius), deterministic DFS tries each tuple up to `5,000,000` nodes (`SEARCH_BUDGET.exact_construction_nodes`, skipping tuples with > 4,000 pooled candidates). When all tuples are enumerated and exhausted without hitting the node or time limit, `diagnostics.infeasibility_certified` is set true.
- **Convergent refinement:** Up to 4 outer rounds per finalist alternating full-pool CVaR-pruned Fedorov coordinate ascent (up to 8 sweeps, tolerance `10⁻⁷`), coarse-to-fine centre shifts with Schur/geometric repair, and paired 2-swap unjamming for close pairs (`s` to `2.125 s`).
- **Objectives:** Default maximizes `min(R_field, R_sens)` at 20 dB; `composite` maximizes `0.55 · min(R_field, R_sens) + 0.30 · R_field + 0.15 · R_info` via Helmert block-determinant Schur updates, plus a 128-anchor dictionary cosine confusion-margin proxy (`R_margin`) during screening and finalist reranking. Final output always reports `field_relative`, `sensitivity_tail`, `localization_relative`, and `conditional_global`.
- **Deterministic work budget:** Stops at `W = exchange_candidates + 30 × exact_tail_evals + 800 × scored_layouts >= 12,000,000` (`SEARCH_BUDGET.work_budget_units`, ~72–79 s on an Apple M3 Ultra for the heaviest 6-region 80 mm adaptive composite run), making results machine-independent. `time_limit_seconds` (`30–900`, default `135`) is a wall-clock safety net outside the cache key; runs cut by it set `diagnostics.search_stop.deadline_reached` and are not cached.

### Minimum spacing and region capacity

Electrode diameter plus edge gap gives `min_spacing_mm` exactly (`0.01–12 mm` in `0.01 mm` steps; recorded as `spacing_mm`). For `s ∈ {6, 8, 10, 12}`, `configs/radius_capacity.json` ([`radius_capacity.py`](../src/eeglayoutlab/workflows/radius_capacity.py), built by `scripts/build_radius_capacity.py`) stores per-site, per-radius bounds:

- `lower`: max electrodes placed in one isolated region by farthest-point construction (monotone closure).
- `upper`: min of a greedy clique cover and LP-relaxation bound (no single region can exceed it; `null` when ≥ 64).

Requests exceeding `upper` are refused up front; requests within `lower` still may fail if nearby regions shrink their shared radius or compete for space. A spacing other than these four (or the 4 mm default) gets no capacity answer and is not refused up front.

Searches run one at a time on 2 threads with process timeout `180 s + max(0, time_limit_seconds - 135 s)`. Cache lookup runs before spawning Python and matches request, worker code closure, data packages, and runtime (platform and numerical library versions).

### Search seed index

The search seed is the little-endian 4-byte SHA-256 prefix of `strict-radius-local/3-external-exposure` plus the canonical request (excluding noise model, data prior, allocation, objective, `electrode_count`, and spacing). Optional `seed_index ∈ 1..9` (default `0`, omitted) changes both the search seed and the localization noise stream (`2026090901 + index`, matched on `standard64`).

Variation across seeds `0–2` on Ernie (`AL + AR`, 4 mm unless noted; "Sets" = distinct electrode sets across seeds `0–4`):

| Combination | Sets | Field retention | Localization retention |
| --- | --- | --- | --- |
| K = 8, 30 mm | 1 | 0.6107 (0) | 0.1666 (0.0310) |
| K = 8, 35 mm | 1 | 0.6286 (0) | 0.2012 (0.0144) |
| K = 8, 40 mm | 2 | 0.6615 (0.0178) | 0.2129 (0.0221) |
| K = 16, 35 mm | 2 | 0.6624 (0.0003) | 0.2581 (0.0412) |
| K = 16, 35 mm, 10 mm spacing | 2 | 0.6679 (0.0003) | 0.2751 (0.0380) |
| K = 8, whole surface, 2 regions, 35 mm | 3 | 0.6727 (0.0195) | 0.2046 (0.0158) |

Because localization varies across noise streams about as much as across neighbouring radii, sweeps default to 3 seeds and report mean + range.

### Sweeps and worker reuse

Sweeps (`/api/radius-sweeps`, Python service only) run up to 500 combinations of `electrode_count` × radius × region set × data prior × `seed_index` (shared noise model, quota, objective, spacing), skipping invalid/over-capacity items and submitting one combination at a time.

Ernie searches share one warm worker (`run_local_radius_compute.py --serve`) that loads the head and forward bank once and produces identical results (apart from load time). The warm worker recycles on identity/prior changes, errors/timeouts/cancels, > 3 GiB RSS, 100 requests, 60 s idle after a sweep (120 s otherwise), or before personal-head builds; with less than 2 GiB of memory available it waits 20 s more at most, and outside a sweep a worker that has computed with a data prior goes at once; it also goes when the evaluation lane computes and memory is short for both. Head searches and CLI `eeglayoutlab search` spawn one-shot workers.

## Electrode editing

Loads a saved 8–64 electrode layout with region boundaries (independent noise, no data prior). Electrodes can be disabled/re-enabled or snapped to another bank candidate in the same region (keeping ≥ 2 active electrodes and the parent's minimum spacing; 2 electrodes report localization unavailable). Evaluations share paired noise draws with the parent, pin `parent_layout_digest` (`electrode-editor-parent/1`, ignoring parent label/status changes), and are cached separately ([`electrode_editor.py`](../src/eeglayoutlab/workflows/electrode_editor.py)).

## Coordinate evaluation

Imported designs (8–64 points in Ernie native mm; [coordinate file interface](coordinate-file-interface.md)) reuse bank rows where exact, or project onto the Ernie scalp (≤ 2 mm projection, admissible triangle, ≥ `min_spacing_mm`). Non-bank rows come from `scalp-node-table` when installed, else a 1-thread direct FEM solve checking `standard64` within `10⁻⁸` and residuals/current within `10⁻⁷`.

### Grid displacement test

Each region shifts along one seeded random direction by `d ∈ {3, 6, 10}` mm across 4 deterministic trials on bank candidates via minimum-squared-distance assignment ([`design_evaluation.py`](../src/eeglayoutlab/workflows/design_evaluation.py)). Trials breaking `min_spacing_mm` are rejected without scores. Both fixed-estimator (`H_0` applied to `y_δ`) and recalibrated (`H_δ` applied to `y_δ`) explained-energy scores are reported relative to `standard64`.

### Session robustness

Adds dropout, unequal noise (`s = 0.5, 1.0`), and cap re-placement (`5, 10 mm` RMS + 2 mm jitter) on nominal Ernie at 20 dB ([`design_robustness.py`](../src/eeglayoutlab/workflows/design_robustness.py)): `standard/1` for 64 electrodes and `standard/2` for 8–63 electrodes (scaling random dropouts to `r1 = ceil(K/8)` and `r2 = ceil(K/4)` against matched fractions `m = floor(64 r / K + 1/2)` on `standard64`).

### Compute limits

Searches and v1 reception use ≤ 2 threads; v2 reception and coordinate evaluation use 1 thread (10-minute timeout for new-coordinate jobs). Searches run in one execution lane; evaluation, editing and reception in the other. The lanes overlap only when there is memory for both jobs: at least 2 GiB available, plus what the running job has not taken of its budget, about 3 GiB for a search beside a table-backed evaluation ([hardware](installation.md#hardware-memory-disk-and-processors)); otherwise the second job waits until there is, or until the first has ended.

## Reception simulation

Holds one fixed 8–64 electrode layout (default independent noise, no data prior) and drives single, 6-source local, or 1–6 cross-region sources through both `H_X` and `H_64` to reconstruct `z(t)`. Displays average-referenced potentials (shared µV color scale, no spatial interpolation) using the 50 Hz × 8 s preview while scoring on the full 200 Hz × 20 s waveforms. Evaluated new coordinates cache their `K × 4,352` forward matrix for reuse across scenarios.

## Display geometry

Scalp and central cortical surfaces come from SimNIBS Ernie (`v4.1`, CC BY-NC 4.0, [third-party notices](../THIRD_PARTY_NOTICES.md#ernie-head-model-and-derived-data)), scaled at 100 mm per display unit. Contact markers lift 1.2 mm along the surface normal for visibility only; computations always use exact unshifted coordinates.
