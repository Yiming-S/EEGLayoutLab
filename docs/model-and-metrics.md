# Model and metrics

EEG Layout Lab compares electrode layouts under a fixed volume-conductor model, cortical source model, and measurement-noise model. Every relative score is normalized to a 64-channel BioSemi reference (`standard64` = 1), whose absolute reconstruction and localization errors are reported alongside the ratios.

## Head model, sources, and observations

The default head is SimNIBS subject **Ernie**. Candidate sensors sit on the admissible exterior scalp surface, and sources sit on the central cortical surface with fixed normal orientations and cortical-area weights.

For any layout X, observations and the clean reference target are:

```text
y_X = H_X j + epsilon_X
z_64 = H_64 j
```

`H_X` is the lead-field matrix in V/(A m), `j` is the vector of dipole moments, `epsilon_X` is sensor noise, and `z_64` is the clean potential at the 64 reference sensors. SimNIBS FEM with reciprocity supplies `H_X`. Comparisons remove the common voltage reference via Helmert contrasts so reference choice cannot alter the scores.

The production bank holds 5,387 scalp candidates, a 4,096-source inverse dictionary, and 256 held-out generation sources for localization. Field reconstruction is computed analytically from the source and noise covariances (independent of the short waveforms in Signal Simulation). Both layouts share the same source covariance and physical noise scale. See [method details](method-details.md) for the FEM solve, source sampling, noise calibration, and default parameters.

## Layout constraints

Default regional searches place 64 measurement electrodes (excluding reference/ground) across 1, 2, 3, 4, or 6 regions with balanced counts (64; 32+32; 22+21+21; 16+16+16+16; 11+11+11+11+10+10). Searches also support reduced channel counts (`8, 12, 16, 24, 32, 48`, ≥ 2 per region in balanced mode) and cross-region `adaptive` allocation (`R >= 2`, ≥ 4 anchors per region). Every layout is scored against the same 63-dimensional reference-free `standard64` target.

Regions grow along ROI-constrained paths on the scalp mesh edge graph and must stay disconnected. Minimum straight-line center-to-center spacing defaults to 4 mm and can be set to any value from 0.01 to 12 mm in 0.01 mm steps (electrode diameter plus edge gap). Wider spacing limits how many electrodes fit in a patch; for 6, 8, 10 and 12 mm a precomputed capacity table bounds each site/radius combination and rejects requests above the upper bound, while other spacings are not refused up front ([method details](method-details.md#minimum-spacing-and-region-capacity)). Patch area sums vertex-area weights on the native scalp mesh.

A layout is geometrically feasible when it places all requested electrodes within the allowed regions and radius while meeting the spacing and separation rules. A search that returns no layout leaves feasibility open unless `diagnostics.infeasibility_certified` is true (which certifies infeasibility on the finite candidate grid).

The production fixed-area collection (`strict_area`) spans 30 conditions: 5 region counts × 2 domains × 3 total-area caps (60, 120, 180 cm²). Area-capped and radius-capped searches define different problems and are kept separate. Electrode-editor copies that disable channels are also tracked separately from fixed-64 curves.

## Placement sites and terms

A **placement region** is the scalp area where electrodes may sit; a **source position** is a cortical dipole location. A **layout** is a set of 8–64 electrode coordinates; a **configuration** specifies region count, placement domain, and size; a **record** is a saved result.

Besides whole-scalp and low-hair free placement, 19 preset combinations come from the [retained protocol file](validation.md#retained-protocol-file), and each region can be assigned individually to any of nine coordinate-defined low-hair masks:

| Code | Site |
| --- | --- |
| PL, PR | Left, right near-postauricular region (behind the ear) |
| AL, AR | Left, right expanded periauricular region (around the ear) |
| FL, FM, FR | Left, middle, right forehead |
| OL, OR | Left, right superolateral periorbital region (above/lateral to the orbit) |

Sites follow region allocation order and may repeat if the resulting patches remain disconnected.

**Exposure screen.** Candidate scalp vertices pass a line-of-sight screen over three direction sets (128, 256, and 128 rotated rays) to drop folded inner points hidden behind the outer surface. This admits 40,041 of 52,410 scalp vertices and 4,847 of 5,387 bank candidates.

**Patches and area.** Colored 3D patches render the native vertex sets saved by the search, with each vertex carrying one-third of its adjacent triangles' area. Earlier pre-screen results remain in the historical area batch.

**Metric names.** The UI reports field reconstruction retention (`R_field`), amplitude retention in the worst 10% (`R_sens`), and relative localization utility (`R_loc`), with `G = min(R_field, R_sens, R_loc)` compared against the user threshold `AR` (`τ`).

## Three relative metrics

Each metric compares a layout against `standard64` from a different angle:

| Metric | Question |
| --- | --- |
| [Field reconstruction retention](#noise-and-reconstruction), `R_field` | How much of the clean `standard64` scalp field can be reconstructed from this layout? |
| [Amplitude retention in the lower 10% tail](#amplitude-retention-in-the-lower-10-tail), `R_sens` | For the weakest 10% of cortical sources, how much bipolar amplitude survives? |
| [Relative localization score](#relative-localization-score), `R_loc` | How well does single-source localization hold up relative to `standard64`? |

A [worked example](#worked-example) walks through all three below.

## Noise and reconstruction

Nominal SNR is 20 dB calibrated once at `standard64`, giving one physical electrode-noise scale in volts that is applied identically to the candidate layout (so a candidate with weaker brain signal has lower effective SNR).

Both layouts apply their own LMMSE estimator to reconstruct the clean reference field `z_64`:

```text
E_X = 1 - expected(||z_64 - estimated_z_64(y_X)||²)
            / expected(||z_64||²)
R_field = E_X / E_64
```

Read `R_field` alongside the absolute explained-energy values `E_X` and `E_64` (implemented in [`layout_search_metrics.py`](../src/eeglayoutlab/core/metrics/layout_search_metrics.py) and [`metrics.py`](../src/eeglayoutlab/core/metrics/metrics.py)).

### Optional noise models

Independent equal-variance noise lets closely packed electrodes average noise away, favoring dense clusters. Two optional models ([`noise_models.py`](../src/eeglayoutlab/core/metrics/noise_models.py)) test that effect:

- `spatial`: noise covariance `sigma² N` with `N = (1 - rho) I + rho exp(-d² / 2L²)`, `rho = 0.5`, and `L ∈ {10, 20, 40}` mm. Every electrode keeps the same 20 dB variance while nearby sensors become correlated. Applies to field reconstruction, radius search, and localization (`R_sens` has no noise term).
- `brain_background`: at `standard64`, half the noise power is cortical background `kappa H diag(area) Hᵀ` and half is independent sensor noise. Applies to localization only (field reconstruction already treats whole-brain activity as signal). Because background activity concentrates in a few spatial modes, whitening lowers noise in most directions and reduces `standard64` median error from 10.75 mm to ~8.6 mm—compare reference-normalized ratios across noise models rather than raw millimetres.

Search seeds exclude `noise_model`, so independent and spatial searches share the same random stream. On a typical compact layout, spatial noise shifts `R_field` modestly (`0.704` vs. `0.699 / 0.709 / 0.715` for `L = 10 / 20 / 40` mm) while shifting localization more strongly.

## Model mismatch and other heads

By default, data generation and inversion share the same head and conductivities. Two optional protocols break that symmetry.

**Conductivity mismatch** (`conductivity_scenario`, Ernie only). [`configs/conductivity_scenarios.json`](../configs/conductivity_scenarios.json) scales compact and spongy bone conductivities (tags 7 and 8) by `0.5` or `2`, each with its own scalp-node table. Observations come from the perturbed head while reconstruction and localization use the nominal Ernie model:

- **Field:** nominal LMMSE estimator applied to perturbed observations, scored against the perturbed reference field and normalized by `standard64` under the same mismatch.
- **Sensitivity:** perturbed lead fields.
- **Localization:** nominal dictionary, perturbed generation fields, and perturbed noise covariance.

Matched-model scores are preserved in provenance under `model_mismatch`.

**Other heads** (`head_id`). Each head package under `results/v2/heads/<id>/` is built from a SimNIBS `charm` segmentation by [`build_head_package.py`](../src/eeglayoutlab/workers/build_head_package.py) using the same rules as Ernie: largest skin component + exposure screen, 4,096 dictionary and 256 generation sources on the central cortical surfaces (excluding the unlabeled medial wall), a deep white-matter gauge node, and native source QA.

Candidate layouts and `standard64` map from Ernie → MNI → target head and project onto the target scalp. A head refuses a layout if any mapped electrode:

- lies > 10 mm from the target scalp before projection (mainly outer ear, face, or lowest occipital rows on some IXI heads);
- lands on a non-admissible triangle or missing table vertex;
- comes closer than 3 mm to another electrode (or `0.75 × min_spacing_mm` for 6–12 mm evaluations).

Across 356 library layouts mapped onto `ixi002`, `ixi012`, and `ixi013`, 99% of electrodes projected under 6 mm (tail up to 43 mm) and 1st-percentile nearest-neighbour spacing retained 0.75–0.83 of Ernie spacing.

Each result stores mapped coordinates (`head_xyz_mm`), minimum spacing, and projection distances under `native_qa.head`, with `forward_mode: head_scalp_node_table`. Ernie itself is packaged under this protocol as `ernie_xh` (`mapping.same_subject_as_ernie: true`). Because cross-head source sampling differs from production Ernie, use `ernie_xh` as the Ernie baseline in cross-head comparisons ([validation](validation.md#single-layout-readings)).

### Searching on another head

A radius search with `head_id` (Python service only) optimizes directly on that head instead of transferring an Ernie layout. Ernie's candidate bank maps onto the target head using the same projection, admissibility, and table screens, reading lead fields from the target head's table and scoring against the target head's sources and mapped `standard64` reference.

**Spacing cover.** Where scalp warping compresses two Ernie candidates closer than `0.75 × s` on the target head, a greedy vertex cover drops candidates (highest conflict degree first, breaking ties by larger projection distance then lower index) so every returned layout passes the head's spacing screen. On `ixi002` (4,834 of 4,847 candidates retained), this drops 100–132 candidates across 4–12 mm spacing.

**Quota.** Before searching, each requested site must keep enough candidates for its electrode share and at least 80% of its Ernie pool (e.g., on `ixi002`, AL keeps 820/861 and AR keeps 764/835); otherwise the request is refused without saving.

**Output and re-evaluation.** The returned layout stays in Ernie coordinates (`layout.xyzMm`), while scores and provenance (`provenance.head_search`) reflect the target head. Re-evaluating the layout on that head matches `R_field` to ~`1e-13` and `R_sens` exactly; `R_loc` differs slightly because each draws its own noise stream. For K = 8 in `AL + AR` (35 mm) on `ixi002`, searching directly on `ixi002` scores `0.6259 / 0.1936 / 0.2170` (`0.2316` on re-evaluation) versus `0.6042 / 0.1908 / 0.1725` for the transferred Ernie layout (+2.2 points field, +5.9 points localization). Sweeps and data priors run on Ernie only.

## Head measurements and nearest heads

The personalizer scales a layout geometrically to a subject's circumference and cephalic index (CI) without running FEM on the morphed coordinates. To show how the layout performs on anatomies of similar size and shape, **Scores on the nearest heads** evaluates the layout on the three closest packaged heads (`GET /api/design-evaluation/head-measurements`, [API formats](../contracts/api-formats.md)).

**Definition (`standard64-equator/1`).** Each head is measured on its 20-electrode 10–10 equator ring (`Fpz, Fp2, AF8, F8, FT8, T8, TP8, P8, PO8, O2, Oz, O1, PO7, P7, TP7, T7, FT7, F7, AF7, Fp1`):

- Circumference `C`: 3D perimeter of the closed 20-point polygon (0.52–0.61% shorter than a periodic spline, keeping head rankings intact; not projected onto a plane, which would shorten `C` unevenly by 3.8–7.0 mm).
- Length `L = |Oz − Fpz|`, breadth `W = |T8 − T7|`, and `CI = 100 W / L`.

| Head | C (mm) | CI | L, Fpz–Oz (mm) | W, T7–T8 (mm) |
| --- | --- | --- | --- | --- |
| Ernie (production; `ernie_xh` identical) | 600.7 | 74.72 | 211.3 | 157.9 |
| `ixi002` | 559.0 | 82.16 | 188.9 | 155.2 |
| `ixi012` | 595.4 | 78.02 | 209.0 | 163.0 |
| `ixi013` | 589.6 | 74.11 | 206.9 | 153.4 |
| `ixi015` | 584.6 | 73.95 | 205.4 | 151.9 |
| `ixi017` | 565.7 | 78.38 | 197.0 | 154.4 |
| `ixi019` | 608.4 | 76.12 | 210.3 | 160.1 |
| `ixi020` | 577.7 | 85.36 | 191.7 | 163.6 |
| `ixi035` | 582.6 | 78.98 | 201.2 | 158.9 |
| `ixi230` | 558.9 | 79.90 | 192.2 | 153.6 |
| `ixi231` | 563.3 | 78.78 | 194.1 | 152.9 |

Across the 10 IXI heads, `C` averages `578.5 ± 16.7 mm` (`558.9–608.4`) and `CI` averages `78.58 ± 3.47` (`73.95–85.36`, `r = −0.50`).

**Distance and nearest heads.** Head distance is `√((ΔC / 17 mm)² + (ΔCI / 3.5)²)` using the rounded IXI sample SDs (over the slider grid of 13,056 inputs) the set of three differs for 111 (0.85 %), their order for 290 (2.2 %) compared with the unrounded SDs. Candidates exclude Ernie (`same_subject_as_ernie: false`), while `ernie_xh` appears as a separate reference row under the same cross-head protocol. Distances above `2` are flagged as far (~1% of nearest heads and 10% of third-nearest heads in typical adult ranges `C = 530–610 mm`, `CI = 74–86`).

**What is scored.** Each nearest head and `ernie_xh` runs one standard cross-head evaluation of the source layout (independent noise, default conductivities, 6 mm shift, seed 42, layout's own spacing).

**Photo-mode CI.** Front/side photos compute CI from tragus-to-tragus width over nasion–inion length (each normalized by photo head height), which differs from equator CI by `−4.6` to `+2.9` across the 11 heads (Ernie `+2.86`). Crown height uses `L_nasion–inion = L_ellipse × (201.85 / 217.73)` so Ernie-proportioned photos reproduce Ernie coordinates within `0.04 mm`. Photo calibration requires upright landmarks, solved CI in `67–92`, and crown height in `104–152 mm`.

### Three-axis geometric fit

![Camera-invariant front and side head-photo landmark calibration, dome-preserving three-axis geometric fit, and three nearest validation heads](images/head-fit-and-photo-calibration.svg)

Given circumference `C` (`460–680 mm`), `CI = 100 W / L` (`65–95`), and crown height `H` above the inter-auricular line, [`lib/head-personalization.ts`](../webapp/lib/head-personalization.ts) solves `L` and `W` via Ramanujan's ellipse perimeter formula (`a = L / 2`, `b = W / 2`):

```text
P(L, W) = pi (a + b) (1 + 3 h / (10 + sqrt(4 - 3 h))),   h = (a - b)² / (a + b)²
L = C / P(1, CI / 100),   W = L · (CI / 100)
```

Scaling operates in Ernie's orthonormal fiducial frame (`ex` from `LPA` to `RPA`, origin closest to `Nz` on `LPA–RPA`, `ey` from `Iz` toward `Nz` orthogonalized to `ex`, `ez = ex × ey`, `H_0 ≈ 130.50 mm`), referenced to Ernie's equator ellipse (`L_0 = 217.73 mm`, `W_0 = 162.69 mm`):

```text
sx = W / W_0,   sy = L / L_0,   sz = H / H_0
```

Horizontal offsets scale by `(sx, sy)`; vertical offsets scale by `sz` above the auricular plane (`lz >= 0`) and `sqrt(sy · sz)` below it (`lz < 0`) to preserve lower peri-auricular geometry. The result checks `subject_min_spacing_mm` against the layout's minimum spacing and exports as `eeg-personalized-montage/1` CSV/JSON for cap or patch prototyping (it is not passed to FEM).

### Wearable S/M/L sizing and plunger geometry

![Five adult head archetypes, outward normal radial plunger stroke versus tangential drift decomposition, one-size versus three-size S/M/L shell modes, and three-way mount classification bounds](images/hardware-sizing-tolerance-geometry.svg)

On `/robustness`, [`lib/hardware-sizing.ts`](../webapp/lib/hardware-sizing.ts) projects any `2–64` channel layout onto five adult archetypes: `S / M / L` (`54.0 / 57.2 / 60.5 cm`) plus `dolichoM` (`CI 72.8`) and `brachyM` (`CI 84.0`) at the `M` circumference. At each `M`-tier site `p_M`, the outward plunger axis `n` is the unit normal of the cranial ellipsoid.

For every target point `c` a shell must cover—all five archetypes under `one_size_universal`, or `{p_M, p_dol, p_bra, p_M + alpha (p_S − p_M), p_M + alpha (p_L − p_M)}` with tier factor `alpha` (default `0.34`) under `three_size_sml`—the displacement `Delta = c − p_M` splits into:

```text
radial_stroke_mm    = max_c (Delta · n) - min_c (Delta · n)
tangential_drift_mm = max_c || Delta - (Delta · n) n ||
```

Sites classify into `rigid_pod` (default ≤ `3.5 / 2.5 mm`), `spring_plunger` (≤ `9.0 / 6.5 mm`), or `slotted_rail`. All 21 defaults are editable example values; the UI and `eeg-hardware-sizing-reference/1` exports tag each parameter group (`example_values_no_published_source`, `partly_example_values_no_published_source`, or `user_values`).

## Cross-session robustness

With `robustness: "standard/1"`, an evaluation adds three between-session perturbations ([`design_robustness.py`](../src/eeglayoutlab/workflows/design_robustness.py)), each scored as 20 dB LMMSE field retention relative to unperturbed `standard64` (with `standard64` scored under paired draws):

| Perturbation | Model | Draws |
| --- | --- | --- |
| Electrode dropout | Drop channels, re-reference remaining channels, retrain estimator | All 64 single removals; 32 random sets of 2, 4, and 8 |
| Unequal electrode noise | Multiply each channel's noise SD by `max(1, exp(s z))`, `z ~ N(0, 1)` (floor keeps draws ≤ nominal); estimator knows per-channel noise | `s = 0.5` and `1.0`, 32 draws each |
| Cap re-placement | Rotate cap about head centre around random axis (5 or 10 mm RMS on `standard64`) + 2 mm per-axis jitter, project onto scalp via scalp-node table | 16 per level |

Re-placement is scored twice: `fixed_estimator` (nominal estimator applied to the shifted cap) and `redigitized` (estimator retrained on the new positions). The gap shows what per-session digitization recovers. Trials landing off the admissible table are counted and skipped.

Median retentions on Ernie (seed 42):

| Perturbation | standard64 | Compact 2-region 30 mm search layout |
| --- | --- | --- |
| None (nominal) | 100.00% | 66.06% |
| 4 electrodes dropped | 99.85% | 65.90% |
| Unequal noise, `s` = 1.0 | 99.36% | 65.04% |
| Re-placement 10 mm, original estimator | 97.10% | 64.14% |
| Re-placement 10 mm, re-measured positions | 99.84% | 66.52% |

Robustness runs on nominal Ernie evaluations only (no conductivity scenario or other head); spatial noise enters every perturbation, while `brain_background` affects localization only.

### Layouts of 8 to 63 electrodes: `standard/2`

Layouts with `K = 8–63` channels use `robustness: "standard/2"` under the same 20 dB protocol and streams:

| Perturbation | Layout of K electrodes | Standard64 reference |
| --- | --- | --- |
| Electrode dropout | Each of K single removals; 32 random sets of `r1 = ceil(K/8)` and `r2 = ceil(K/4)` | 64 single removals; 32 random sets of matched fraction `m = floor(64 r / K + 1/2)` |
| Unequal electrode noise | First K of the 64 noise factors | All 64 |
| Cap re-placement | Same rotations with first K jitter rows; K-row original & redigitized estimators | Same as `standard/1` |

For `K = 8, 12, 16, 63`, random levels `(r, m)` are `(1, 8) / (2, 16)`, `(2, 11) / (3, 16)`, `(2, 8) / (4, 16)`, and `(8, 8) / (16, 16)`. Median retentions on Ernie (seed 42, two-region 35 mm `AL + AR`):

| Perturbation | standard64 | 8 electrodes | 16 electrodes |
| --- | --- | --- | --- |
| None (nominal) | 100.00% | 62.86% | 66.23% |
| One electrode removed (median) | 99.97% | 60.54% | 65.92% |
| `r1` removed (8 of reference) | 99.69% / 99.67% | 61.42% (1) | 65.46% (2) |
| `r2` removed (16 of reference) | 99.24% / 99.28% | 55.68% (2) | 64.19% (4) |
| Unequal noise, `s` = 1.0 | 99.36% | 60.45% | 64.47% |
| Re-placement 10 mm, original estimator | 97.10% | 61.17% | 64.27% |
| Re-placement 10 mm, re-measured positions | 99.84% | 62.52% | 66.28% |

## Multi-objective comparison

The library ranks layouts within a matched evaluation condition by Pareto dominance ([`lib/pareto.ts`](../webapp/lib/pareto.ts); differences within `1e-12` tie):

- **Maximized:** `R_field`, `R_sens`, `R_loc`, and robustness medians (`4` dropped, `ceil(K/8)` dropped, `s = 1.0` noise, 10 mm fixed-estimator re-placement).
- **Minimized:** localization P90, search patch area, and electrode count `K`.

Searches differing only by [seed index](method-details.md#search-seed-index) merge into one point (mean + min–max range). `standard64` is drawn as reference lines (`100%`, `64` channels) and excluded from ranking. The CLI `pareto` command applies the same ranking.

### Geometric coverage baseline

The comparison page can rank the same layout pool both by `R_field` and by **coverage distance**—the mean 3D straight-line distance (mm) from each `standard64` position to its nearest candidate electrode, shorter first. Both TypeScript ([`lib/layout-geometry-ranking.ts`](../webapp/lib/layout-geometry-ranking.ts)) and Python ([`eeglayoutlab.core.geometry.ranking`](../src/eeglayoutlab/core/geometry/ranking.py)) are parity-tested to the last bit ([`tests/cli/test_geometry_ranking.py`](../tests/cli/test_geometry_ranking.py)).

### Reading a score difference

Small score gaps under matched conditions can fall within model or Monte Carlo noise, so the comparison conclusion applies two display resolutions ([`lib/score-resolution.ts`](../webapp/lib/score-resolution.ts)):

| Score | Resolution | Smaller gap reported as |
| --- | --- | --- |
| Field retention | 1 percentage point | too small to separate the two layouts |
| Relative localization | 3 percentage points | within the variation of one layout's own score |

- **Field retention** is deterministic to `1e-15`, but switching noise assumptions shifts a compact layout's score by `0.5–1.1` points.
- **Relative localization** uses 16 Monte Carlo noise draws per source; across five seeds, Example 4's 8-electrode layout spans `0.186–0.216` (and reordering electrodes shifts it by `0.024`). Use a [`noise_seeds` study](robustness-studies.md) to compare localization reliably.

These display rules do not alter saved scores or Pareto ranks.

## Data-derived source prior

By default, every cortical source gets power proportional to its area. A data prior fits regional cortical gains and sensor-noise correlation from recorded EEG so search and evaluation match real signal structure.

**Covariance summaries.** `eeg-summary` ([`eeg_recording.py`](../src/eeglayoutlab/adapters/formats/eeg_recording.py)) reads EDF/EDF+C, BDF, BrainVision (`.vhdr`), and EEGLAB `.set` (rejecting discontinuous EDF+D/BDF+D and MATLAB v7.3). Channels map to the Ernie 10-05 cap (`T3/T4/T5/T6 → T7/T8/P7/P8`; unknown/bipolar channels skipped with reasons), units convert to µV, and recordings are processed as:

- causal 4th-order Butterworth band-pass (default 1–40 Hz) + 50/60 Hz notches (Q 30), dropping the first 2 s epoch of each segment;
- flat or outlier channels dropped (variance < `10⁻⁶` median, or robust log-variance `|z| > 5` with > 4× or < 0.25× median); a recording in which more than half of the mapped channels never change is refused, since both rules measure against the median channel;
- average-referenced 2 s epochs with log total-power robust `z > 3` or `< −4` rejected;
- output is the mean average-referenced covariance (µV²) plus input file hashes (no raw samples). Readers match MNE-Python within `2 × 10⁻¹⁶` on EDF/BDF.

**Model.** Trace-normalized summary covariance is modeled at the recorded cap positions as:

```text
C ≈ P [ Σ_r a_r H_r diag(w_r) H_rᵀ + c G_L + diag(d) ] P
```

`H_r` and `w_r` are the dictionary lead fields and area weights for the seven cortical regions (six atlas ROIs + "other", [source regions](SOURCE_ROI_VALIDATION.md)), `G_L = exp(-d² / 2L²)` is spatially correlated noise (`L ∈ {5, 10, 15, 20, 30, 40}` mm or none), `d` is per-channel noise variance, and `P` is the average-reference projector. Bounded least squares fits a common scale `s₀`, then seven gains in `[0.1, 10] s₀`, normalized to area-weighted mean 1, with `ρ = c / (c + mean d)` rounded to `0.01` (max `0.95`).

**Channels and shrinkage.** Channels present in ≥ 90% of summaries are kept. With ≥ 3 summaries, leave-one-out cross-validation selects shrinkage `t ∈ {0, 0.25, 0.5, 0.75, 1}` in `g_t = 1 + t (g − 1)` (`t = 0` falls back to the area prior).

**Use.** Passing `data_prior` multiplies dictionary and generation weights by regional gains and applies the fitted noise correlation on Ernie (keeping the 20 dB `standard64` calibration). Records under a prior only compare with the same prior and do not enter signal simulation or the electrode editor.

**Validation.** Leave-one-out comparison against the area prior across four public datasets:

| Dataset | Band (Hz) | Summaries used | Channels | Held-out summaries fitted better than area prior | Mean held-out residual, prior / area prior | Fitted noise |
| --- | --- | --- | --- | --- | --- | --- |
| Ma2022 (figshare 19228725 v1) | 1–40 | 102 | 32 | 62 | 0.584 / 0.588 | ρ = 0.36, L = 20 mm |
| | 8–30 | 96 | 32 | 61 | 0.543 / 0.550 | ρ = 0.39, L = 30 mm |
| Yang2025 (BDF) | 1–40 | 134 | 58 | 127 | 0.682 / 0.711 | independent |
| | 8–30 | 128 | 56 | 118 | 0.483 / 0.529 | independent |
| PhysioNet eegmmidb 1.0.0, runs 4, 8, 12 | 1–40 | 61 | 61 | 54 | 0.642 / 0.666 | independent |
| | 8–30 | 55 | 63 | 48 | 0.499 / 0.533 | ρ = 0.23, L = 40 mm |
| High-Gamma Dataset (Schirrmeister et al. 2017) | 1–40 | 25 | 121 | 25 | 0.609 / 0.630 | independent |
| | 8–30 | 26 | 122 | 24 | 0.499 / 0.546 | ρ = 0.28, L = 40 mm |

Leave-one-out chose `t = 1` in all cases; central gain was `1.8–3.5` and 8–30 Hz occipital gain was `2.8–5.2` (alpha). Parietal and "other" hit the `0.1` lower bound because scalp channels do not cleanly separate them from neighbours. Because in-sample residuals sit around `0.28–0.66`, treat a 7-region prior as a coarse spatial reweighting.

### Cognitive scenario presets and fMRI priors

![Seven-ROI gain profiles for the four cognitive scenario presets and the closed-form MNI152 / 3D NIfTI projection pipeline into eeg-data-prior/1](images/fmri-scenario-prior-pipeline.svg)

Without EEG recordings, the browser prior builder ([`lib/fmri-prior.ts`](../webapp/lib/fmri-prior.ts), [`lib/scenario-presets.ts`](../webapp/lib/scenario-presets.ts)) constructs `eeg-data-prior/1` weights across the same seven regions in three ways:

1. **Cognitive paradigm presets (`SCENARIO_PRIOR_PRESETS`)** (baseline floor `0.18`):

   | Preset ID | Target paradigm | `region_gain` (`[F, C, P, O, TL, TR, Other]`) | Noise (`rho`, `L`) |
   | --- | --- | --- | --- |
   | `ssvep_occipital` | Occipital SSVEP / visual BCI | `[0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804]` | `0.25`, `20 mm` |
   | `motor_imagery_smr` | Sensorimotor rhythm (SMR) / motor imagery | `[0.9251, 2.259, 1.11, 0.5547, 0.5918, 0.5918, 0.5177]` | `0.25`, `20 mm` |
   | `frontal_cognitive` | Prefrontal working memory / attention | `[1.893, 0.6513, 0.6203, 0.465, 0.729, 0.729, 0.5737]` | `0.30`, `20 mm` |
   | `auditory_sleep_ear` | Bilateral auditory / ear-EEG sleep monitoring | `[0.699, 0.8314, 0.699, 0.6044, 2.307, 2.307, 0.6423]` | `0.20`, `15 mm` |

2. **MNI152 activation peak tables (`projectMniPeaksToDataPrior`)**: Maps the 256 cortical anchors into MNI152 via a 3D affine fitted to Ernie's fiducials and 10 cap anchors, sums `|stat| · exp(−d² / 2 sigma²)` (`sigma = FWHM / 2.35482`, defaults `|stat| = 5.0`, `FWHM = 20 mm`), and averages per region.
3. **3D NIfTI-1 statistical volumes (`niftiVolumeToDataPrior`)**: Parses 3D `.nii` / `.nii.gz` `t`/`Z` maps in browser memory (≤ `64 MiB` compressed, ≤ `128 MiB` decompressed; 4D rejected), taking the max `|scl_slope · raw + scl_inter|` in each anchor's `3 × 3 × 3` voxel neighbourhood above `statThreshold` (default `1.5`).

All three map scores to `f_i = b + (1 − b) (r_i / max r)` (`b = 0.20` for peaks/NIfTI), normalize to dictionary-weighted mean 1, round to 4 significant figures in `[0.1, 10]`, and export as `eeg-data-prior/1` (`origin: "scenario_or_fmri"`) ready for `eeglayoutlab search/evaluate --data-prior`.

## Channel subsets from recordings

`channels` and **Analysis → Channel Subsets (`/channels`)** select recorded channel subsets from covariance summaries ([`lib/channel-subset.ts`](../webapp/lib/channel-subset.ts)). A subset `S` observes `|S| − 1` reference-free differences and reconstructs the full shared average-referenced cap via LMMSE `W = C Dᵀ (D C Dᵀ)⁻¹`:

```text
error = tr((I − W D) C' (I − W D)ᵀ) / tr(C')
```

Greedy rank-one selection chooses the best pair, then adds whichever channel cuts the most residual variance, using either the training covariance, the data-prior model covariance, or the area-prior model covariance (compared against 10-20 and 200 seeded random subsets, all scored with the training reconstructor). Training and test summaries cannot share a recording hash; use a subject-level split for cross-participant testing.

**Validation** (subject-level 50/50 split, 1–40 Hz, mean held-out error):

| Dataset | Channels | Summaries, training / held-out | 16 channels: data | data-prior model | area-prior model | random, median (P10–P90) | 10-20 subset (size) | data greedy at that size |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ma2022 | 32 | 47 / 55 | 0.394 | 0.403 | 0.403 | 0.445 (0.392–0.498) | 0.304 (19) | 0.318 |
| Yang2025 | 58 | 64 / 70 | 0.144 | 0.168 | 0.156 | 0.196 (0.174–0.231) | 0.134 (18) | 0.130 |
| eegmmidb | 62 | 30 / 29 | 0.187 | 0.200 | 0.190 | 0.258 (0.227–0.320) | 0.214 (18) | 0.164 |
| High-Gamma Dataset | 124 | 12 / 8 | 0.131 | 0.147 | 0.147 | 0.196 (0.163–0.256) | 0.126 (18) | 0.118 |

Greedy selection beat the random median on every dataset and size (8–32), and data-greedy beat model-based selection in almost every case (data-prior beat area-prior in only 3/15 pairs). For subset selection, use the recorded covariance directly; reserve the regional prior for layout search and evaluation.

## Amplitude retention in the lower 10% tail

For each source `q`, the largest bipolar amplitude is:

```text
A_X(q) = max_i phi_i(q) - min_i phi_i(q)
r(q) = A_X(q) / A_64(q)
R_sens = cortical-area-weighted mean of the lowest 10% mass of r(q)
```

Sources are sorted by `r(q)` and averaged by cortical area over the worst 10% tail (with the boundary source weighted to reach exactly 10%). Near-zero reference sources (`A_64(q) <= 2 × 10⁻⁸` times the max absolute average-referenced potential) are excluded and weights renormalized; if excluded sources exceed 0.1% of cortical area, `R_sens` is reported unavailable ([`layout_search_metrics.py`](../src/eeglayoutlab/core/metrics/layout_search_metrics.py)).

## Relative localization score

Localization tests 256 held-out generation sources (16 noise draws each) against the 4,096-source fixed-normal dictionary. Each error `d` (mm) maps to a linear utility:

```text
u(d) = max(0, 1 - d / 50 mm)
```

Average `u(d)` over the 16 noise draws per source, take the cortical-area-weighted lower-10% mean `U` separately for each layout, and divide: `R_loc = U_X / U_64`. Always read median and P90 errors (mm) alongside `R_loc` ([`prototype_localization.py`](../src/eeglayoutlab/core/metrics/prototype_localization.py), [`inverse_pilot.py`](../src/eeglayoutlab/core/metrics/inverse_pilot.py)).

| Localization error | Utility |
| --- | --- |
| 0 mm | 1.0 |
| 10 mm | 0.8 |
| 25 mm | 0.5 |
| 50 mm or more | 0 |

## Thresholds and search objectives

```text
G = min(R_field, R_sens, R_loc)
accepted at AR <=> each required metric >= AR
```

`AR` (`τ`) is evaluated on unrounded scores without recomputing. Default search maximizes `min(R_field, R_sens)`; `composite` adds mutual-information retention (`R_info`) and dictionary confusion-margin screening (`R_margin`, [method details](method-details.md#local-layout-search)). Out-of-sample localization is always evaluated after coordinates are frozen.

## Worked example

Example record `d474e3b2006437767104367a8860d792e0b942963d08594ced8c82d96a2d722d` (bilateral near-postauricular, 32+32 electrodes, 25 mm radius cap, 4 mm spacing, Ernie at 20 dB SNR; [`retention-example.json`](../webapp/public/data/retention-example.json)):

| Quantity | Standard64 | Example layout |
| --- | --- | --- |
| Field explained energy `E` | 99.31% | 56.76% |
| Lower-tail localization utility `U` | 0.52111 | 0.09663 |
| Median localization error | 10.92 mm | 21.98 mm |
| P90 localization error | 20.59 mm | 58.83 mm |

```text
R_field = 56.76% / 99.31% ≈ 57.15%
R_sens  = 12.50%
R_loc   = 0.09663 / 0.52111 ≈ 18.54%
G       = min(57.15%, 12.50%, 18.54%) = 12.50%
```

Here `R_sens` (`12.50%`) is the bottleneck: the layout explains 57% as much scalp field energy as `standard64`, but loses nearly 88% of bipolar amplitude on the weakest 10% of cortex. It fails at `AR = 50%` even though `R_field > 50%`, whereas it passes the model's point-estimate rule at AR = 10%.

## Reading order

1. Read `R_field` (with absolute `E_X` and `E_64`) for whole-field signal recovery.
2. Read `R_sens` to spot deep or distant cortical blind spots.
3. Read median/P90 errors (mm) and `R_loc` for source localization.
4. Compare `G` against `AR` (`τ`) to see which metric is the limiting factor.

## Source reception

Signal Simulation holds one layout fixed and passes user-chosen cortical waveforms plus synthetic ECG/EOG spatial interference fields through the matching forward matrix. See [method details](method-details.md#reception-simulation) for waveforms and display rules, and [validation](validation.md) for what each protocol covers.

## Scope of the scores

Production scores describe bounded searches on a finite candidate grid over the single Ernie head with cortical-normal sources (no deep subcortical dipoles), coordinate-defined low-hair masks, and shared generation/inversion head models unless a conductivity scenario or cross-head package is selected. They are simulation point estimates—not population confidence bounds or clinical/BCI task accuracy. See [validation](validation.md#established-limits) for the complete matrix of what is established vs. open.

| Workspace | Purpose |
| --- | --- |
| Layout design | Search and score electrode layouts under the source prior and noise model. |
| Signal simulation | Inspect reception and reconstruction for fixed sources, waveforms, and interference. |

## Method references

Full bibliography grouped by topic: [reference list](references.md).

- Nielsen JD, Puonti O, Xue R, Thielscher A, Madsen KH (2023). [Evaluating the influence of anatomical accuracy and electrode positions on EEG forward solutions](https://doi.org/10.1016/j.neuroimage.2023.120259). *NeuroImage*, 277, 120259.
- Saturnino GB, Madsen KH, Thielscher A (2019). [Electric field simulations for transcranial brain stimulation using FEM: an efficient implementation and error analysis](https://doi.org/10.1088/1741-2552/ab41ba). *Journal of Neural Engineering*, 16, 066032.
- [SimNIBS coordinate conventions](https://simnibs.github.io/simnibs/build/html/documentation/coordinates.html) and [example dataset release](https://github.com/simnibs/example-dataset/releases/tag/v4.1).

Related electrode-coverage and ear-EEG studies:

- Meiser A, Tadel F, Debener S, Bleichner MG (2020). [The sensitivity of ear-EEG: evaluating the source-sensor relationship using forward modeling](https://doi.org/10.1007/s10548-020-00793-2). *Brain Topography*, 33, 665–676.
- Song J, Davey C, Poulsen C, Luu P, Turovets S, Anderson E, Li K, Tucker D (2015). [EEG source localization: sensor density and head surface coverage](https://doi.org/10.1016/j.jneumeth.2015.08.015). *Journal of Neuroscience Methods*, 256, 9–21.
- Meiser A, Knoll AL, Bleichner MG (2024). [High-density ear-EEG for understanding ear-centered EEG](https://doi.org/10.1088/1741-2552/ad1783). *Journal of Neural Engineering*, 21, 016001.
