# Method details

This page describes how the forward model, the source prior, the simulated signals and the layout computations are implemented. [Model and metrics](model-and-metrics.md) defines the comparison and the three metrics. [Historical studies](historical-studies.md) describes earlier batches that keep their own protocols.

The values below are those of the current default Ernie protocol, with 4,096 dictionary sources and 256 generation sources. Interpret each result under the protocol, source counts and noise settings recorded with it.

## Signal model

The application first specifies the source activity `j`, then computes the electrode signals with the forward matrix `H` of the head:

```text
y(t) = H j(t) + epsilon(t)
y_i(t) = Σ_q H_iq j_q(t) + epsilon_i(t),   q = 1, ..., Q
```

- `j`: the signed strength of each source along its fixed cortical normal. Positions and orientations are encoded in `H`; the components of `j` are current dipole moments in A m.
- `H`: one column per source at a fixed position and orientation, one row per electrode. An entry is the potential produced by a unit dipole moment, in V/(A m).
- `epsilon`: noise added to the electrode observations. The main metrics use independent Gaussian electrode noise calibrated at the standard 64-electrode layout ([layout comparison](#layout-comparison)).
- `y`: the sum of all source contributions at each electrode plus noise, in V. The interface shows waveforms in µV.

For N electrodes and Q sources, `H` is N × Q, `j(t)` is Q × 1 and `y(t)` is N × 1. Automatic regional searches use N = 64 by default (or an optional `electrode_count` in `{8, 12, 16, 24, 32, 48}`), and the electrode editor can also change the number of active electrodes on a parent layout of 8 to 64 electrodes; in every case the reconstruction target remains the standard64 field.

## Forward model

1. Head: the SimNIBS Ernie volume mesh, whose tetrahedra carry tissue labels.
2. Conductivity: one isotropic conductivity per tissue label. These are model parameters, not values inferred from observations. [Conductivity scenarios](model-and-metrics.md#model-mismatch-and-other-heads) change them on purpose.
3. Geometry: source positions and fixed normals on the central cortical surface, point electrodes on the exterior scalp surface.
4. Solution: SimNIBS FEM with reciprocity gives the potential at each electrode for a unit dipole at each source. These responses form `H`.

Positions in the candidate bank reuse their bank rows. Removing electrodes selects the remaining rows; moving an electrode to another candidate selects that candidate's row. A new coordinate is projected onto the scalp and its row is computed ([coordinate evaluation](#coordinate-evaluation)). Scores of an old layout are never interpolated.

`H` already contains the effects of tissue conductivity, source orientation and source position. It is a fixed quasi-static matrix: no separate distance-decay factor, propagation delay or frequency-dependent tissue filter is applied.

### FEM and reciprocity

The potential satisfies the quasi-static equation

```text
div( sigma(r) grad phi(r) ) = div J_p(r)
```

`sigma` is the tissue conductivity, `phi` the potential and `J_p` the primary current density in continuous space. `J_p` and the discrete dipole moments `j` are different physical quantities. FEM discretizes the equation into a sparse linear system, which is factorized and solved with MUMPS. One fixed gauge node of the volume mesh is held at zero potential.

By reciprocity, the solver injects a normalization current `I` at the electrode and withdraws it at the gauge node. It solves for the field `E_i` and evaluates the component along the source normal `n_q` at the source position `r_q`:

```text
H_iq = -n_qᵀ E_i(r_q) / I
[H] = V/(A m),   [j] = A m,   [H j] = V
```

The injected current is a computational device, not a stimulation. A point electrode distributes it over the three nodes of its scalp triangle with barycentric weights, and its potential is read with the same weights. The field at a source is interpolated from the gray-matter elements, as in the SimNIBS leadfield workflow, and projected onto the normal. On Ernie, 108 of the 4,352 sources do not lie inside a gray-matter element and take the field of the nearest gray-matter node, at most 1.55 mm away. The raw `H` is referenced to the gauge node; metrics and displays apply their own reference when they use it. Gradients are computed per millimetre, so the code multiplies by 1000 to obtain V/m.

The implementation is `FixedMeshLeadfield.evaluate` in [`cortical_fem.py`](../src/compact_eeg/cortical_fem.py). The theory and workflow follow the SimNIBS [EEG leadfield documentation](https://simnibs.github.io/simnibs/build/html/tutorial/advanced/eeg_leadfields.html).

## Source activity

The four kinds of calculation use the source model differently:

| Calculation | Use of source activity |
| --- | --- |
| Field reconstruction retention | The expected reconstruction error is computed analytically from the source covariance. No time series is generated. |
| Amplitude retention (lower 10%) | Each unit-source column of `H` is compared by its largest potential difference. The common source amplitude cancels in the ratio. |
| Relative localization score | Off-dictionary test sources are activated one at a time with repeated noise; the fixed dictionary is scanned and the position error is computed. |
| Signal simulation | Time series for 1–6 selected sources are generated and passed through both layouts' `H` to compute observations and reconstructions. |

The layout metrics are therefore not computed from the waveform that signal simulation plays. Layout evaluation uses the fixed source prior; signal simulation evaluates specified sources, waveforms and interference.

### Source sampling and covariance

Dictionary sources are native vertices of the central cortical surface. They are chosen by deterministic farthest-point sampling within the retained cortical domain of each hemisphere, 2,048 per hemisphere, and keep their original normals. Generation sources, 128 per hemisphere, are drawn with probability proportional to cortical triangle area and placed inside the drawn triangle. Their normal is interpolated from the triangle's vertex normals and normalized. A generation source lies a median 2.7 mm from its nearest dictionary source. Off-dictionary means a different position on the same head, not an independent head model.

Both sets are frozen in the cortical input archive (`cortical_input_arrays.npz`), whose SHA-256 the forward bank records. The script that prepared the archive is not part of the repository.

```text
E[j] = 0
C_j = a² diag(w_1, ..., w_Q),   Σ_q w_q = 1
C_yy = H C_j Hᵀ + C_epsilon
```

`w_q` is the share of retained cortical area assigned to source q, and `a` = 10 nA m is the dipole-moment scale. The diagonal covariance makes the source coefficients uncorrelated under this prior, each with variance `a² w_q`. The area weights belong to the prior; they are not multiplied into the raw `H`. Observation covariances are computed with the same reference transform as the observations.

The prior allocates variance by retained cortical area and gives no extra weight to a task region. The prior and the waveforms are simulation specifications, not estimates from MI or P300 recordings. A [data-derived prior](model-and-metrics.md#data-derived-source-prior) can replace the area weights when a request names one. The metric engine is `LayoutSearchMetrics` in [`layout_search_metrics.py`](../src/compact_eeg/layout_search_metrics.py).

Signal simulation groups the generation sources into six research regions defined by DK40 atlas labels; see [source ROIs](SOURCE_ROI_VALIDATION.md).

### Waveforms

Single-source mode selects one frozen generation source. Local mode selects six generation sources within one chosen ROI; cross-region mode activates one fixed representative in each of 1–6 chosen ROIs. The atlas label of a source's original parent triangle decides its ROI; coordinate anchors only rank the eligible sources within an ROI. All modes keep the cortical normals of the forward bank.

```text
s_q(t) = 0.65 b_0(t) + 0.50 b_q(t) + 0.30 sin(2π f_q t + φ_q)
j_q(t) = a sqrt(w̃_q) UnitRMS[ g(t) s_q(t) ]
g(t)   = 0.12 + Σ_{c ∈ {2.5, 7, 12, 17} s} exp(-0.5 ((t - c) / 0.65 s)²)
a = 10 nA m,   Σ_q w̃_q = 1,   sqrt( Σ_q mean_t j_q(t)² ) = a
```

- `b_0` is shared by all sources and `b_q` belongs to source q. Both are Gaussian noise band-limited to 6–18 Hz (third-order Butterworth, applied forward and backward), each demeaned and scaled to unit RMS before mixing. The shared component makes the source waveforms correlated.
- `f_q` is drawn between 9 and 11 Hz and `φ_q` is a random phase. A fixed seed makes the generation reproducible.
- Rhythm mode uses `g(t) = 1`. Burst mode multiplies by the envelope `g(t)`; `UnitRMS` then demeans each source and scales it to unit RMS. The 0.65 s is the standard deviation of each Gaussian bump, not the length of a burst. Both modes have the same strength scale.
- The weights are `w̃ = 1` for one source, the normalized generation-area weights of the six selected sources in local mode, and `w̃_q = 1/K` for K cross-region sources. A single source has an RMS moment of 10 nA m. For several sources, the root of the summed mean-square moments is 10 nA m; each source is weaker.

The reconstruction keeps the whole-brain dictionary prior; it is not refitted to the test waveforms. The implementation is `generate_latents` and `fit_decoders` in [`source_reception.py`](../src/compact_eeg/workflows/source_reception.py), and `_single_source_result` in [`source_reception_v2.py`](../src/compact_eeg/workflows/source_reception_v2.py).

## Layout comparison

The standard64 layout B and the evaluated layout X receive the same sources:

```text
y_B(t) = H_B j(t) + epsilon_B(t)
y_X(t) = H_X j(t) + epsilon_X(t)
z_B(t) = H_B j(t)
```

Both share the anatomy, the tissue parameters and the source specification; only the electrode coordinates differ, and they determine `H_B` and `H_X`. Both reconstructions estimate the same clean target `z_B`. A different measurement position does not change the target.

Reconstruction and localization remove the common reference with Helmert contrasts. The contrast `P_N` is an (N − 1) × N matrix whose orthonormal rows are orthogonal to the all-ones vector. N electrodes therefore give N − 1 independent potential differences, and the standard64 target has 63 dimensions. Waveform displays use each layout's own average reference instead.

The noise is calibrated once at the standard64 layout under the dictionary prior and kept in volts:

```text
sigma² = 10^(-SNR/10) · tr( P_64 H_B C_j H_Bᵀ P_64ᵀ ) / 63
```

Both layouts use the same physical noise standard deviation `sigma`, so a layout's actual SNR changes with the brain signal it receives. Equal noise strength does not mean identical noise samples. Whether draws are paired depends on the protocol: the electrode editor pairs them by electrode slot, while the [radius batch](historical-studies.md#radius-batch) draws them independently per layout.

## ECG and EOG

```text
y(t) = H j(t) + a_ECG(t) + a_EOG(t) + epsilon(t)
```

ECG uses a synthetic P–Q–R–S–T template repeated at about 72 beats per minute, with beat intervals jittered between 0.72 and 0.95 s. EOG uses a synthetic blink waveform at five jittered times. Fixed functions of the electrode coordinates spread them over both layouts: a low-order polynomial for ECG and two Gaussian lobes centred near the eyes for EOG. These functions define interference conditions. They are not outputs of a cardiac, torso or ocular FEM.

Each spatial map is calibrated once at standard64. After the mean is removed, its spatial RMS at standard64 is set to 1 (ECG) or 3 (EOG) times the standard64 reference-free brain-signal standard deviation under the source prior. The same voltage coefficient is applied to the evaluated layout, and both maps are average referenced. The strength control multiplies the interference by 0, 0.5, 1, 2 or 4. It changes neither `H` nor the reconstruction, and comparisons across strengths reuse the same brain signals and noise samples.

Layout metrics include only the specified measurement noise. ECG and EOG conditions are evaluated in signal simulation only ([reception simulation](#reception-simulation)).

## Default parameters

| Item | Default |
| --- | --- |
| Head and reference | One anatomical Ernie FEM head. Standard64 uses template coordinates in Ernie space matched to the BioSemi64 channel names. |
| Sources | 4,096 dictionary sources (2,048 per hemisphere) and 256 off-dictionary generation sources (128 per hemisphere), with fixed normals in the retained cortical domain. |
| Forward banks | Candidate bank 5,387 × 4,352; reference bank 64 × 4,352. The 4,352 columns are the dictionary and generation sources together; they are never all active at once. The exposure screen leaves 4,847 candidates selectable. |
| Strength, noise and localization | Source scale `a` = 10 nA m; nominal SNR 20 dB, calibrated at standard64. Localization tests the 256 generation sources one at a time, with 16 noise realizations per source. |
| Signal simulation | Scored waveforms: 200 Hz for 20 s (4,000 samples). Display preview: the first 8 s at 50 Hz, anti-aliased. Scores use the full waveforms. |

These values do not describe the historical batches or the separate 512-new-source reevaluation; each record states its own protocol.

## Local layout search

The layout page calls the computation service, which runs the Python search. By default the search places 64 electrodes (or an optional `electrode_count` in `{8, 12, 16, 24, 32, 48}`), with a 4 mm minimum straight-line spacing (or an optional `min_spacing_mm` of 6, 8, 10 or 12 mm, below) and a nominal standard64 SNR of 20 dB. The forward bank holds 5,387 candidate positions, of which the [exposure screen](model-and-metrics.md#placement-sites-and-terms) admits 4,847. Changing the radius, the regions or the electrode count starts a new search in the screened domain, reusing the FEM rows of the candidates.

Each region is grown by ROI-constrained paths on the edge graph of the scalp surface. The regions must form exactly R connected components that do not touch on the original surface adjacency graph. The radius control sets a common upper bound; where regions would connect, the actual radius is reduced. Both the actual radius and the area are reported. Ear-adjacent and low-hair regions are coordinate masks.

The search budget of `strict-radius-local/10-final-deadline-check` ([`local_radius_compute.py`](../src/compact_eeg/local_radius_compute.py)) is:

- Region centres: every combination of candidate centres when there are at most 256; otherwise a leadfield-power and chord-spread shortlist of up to 24 feasible combinations.
- Initial screening: 2 seeded initial layouts per combination (plus sequential Schur + lower-CVaR water-filling starts on top tuples when `allocation_mode` is `"adaptive"`), followed by successive-halving 1-sweep full-pool screening across up to 6 distinct centre tuples to retain the top 2 finalists.
- Exact-construction fallback (0.3.0): when the bounded construction builds no layout for any combination of a balanced request, which happens mostly at wide spacing and small radius, a deterministic depth-first search (regions in order, candidates in bank order) looks for a layout in each combination, in the combinations' order, within 5,000,000 nodes per request (`SEARCH_BUDGET.exact_construction_nodes`); a combination whose regions hold more than 4,000 candidates together is skipped. The search's geometry validator checks each layout it finds, which then starts the unchanged screening and refinement. It runs under the run's own work budget and time limit, checked before each combination, between blocks of 256 rows of its spacing table and every 256 nodes, and once more after the table's last block, when a search ends without a layout and before the verdict; a run that reaches the time limit there is a cut run like any other (`search_stop.deadline_reached`), and it proves nothing. Adaptive allocation does not use it. A request whose bounded construction builds a layout never reaches it and keeps its result: of 324 test requests (8 and 16 electrodes at 8–12 mm, five 16-electrode requests at 4 mm, seven single-region 8-electrode requests), the 200 the search completed came back identical, and 25 of the 124 without a layout got one, at most 5.6 s later. When every centre combination of the request was enumerated and each was searched to the end without a layout, the result is a proof that the candidate grid holds no layout (`diagnostics.infeasibility_certified`; 69 of the 99 requests still without one); a request that stopped at the node budget (30) proves nothing.
- Alternating convergent refinement (up to 4 outer rounds per finalist, bounded by the work budget below): full-pool exact CVaR-pruned Fedorov coordinate ascent (up to 8 sweeps with dirty-epoch skipping until 1-opt convergence at tolerance 10⁻⁷), alternating with coarse-to-fine region-centre shifts that automatically repair evicted out-of-disk electrodes via sequential Schur addition (or geometric tail repair) and 2-sweep polish, followed by local paired 2-swap unjamming for tightly spaced pairs (same-region pairs between s and 2.125 s apart, with replacements within 5 s of either electrode; 4–8.5 mm and 20 mm at the default s = 4 mm).
- Electrode count & regional channel quota: `K = 64` by default (omitted in canonical requests), or an optional `electrode_count ∈ {8, 12, 16, 24, 32, 48}` reconstructing the same clean 63-dimensional `standard64` target field under fixed `standard64` physical noise calibration (`K` active electrodes yield `K − 1` reference-free Helmert contrasts). Balanced `K / R` (`≥ 2` per region) by default; when `allocation_mode: "adaptive"` is selected for `R ≥ 2` (`K ≥ 4R`), each region preserves at least 4 anchor electrodes while remaining channels exchange freely across regions during water-filling initialization, Fedorov ascent, centre-shift repair and paired 2-swap unjamming.
- Search objective: by default, the lower of field retention and amplitude retention at 20 dB (`min(R_field, R_sens)`). When `objective_mode: "composite"` is selected, the inner Fedorov exchange maximizes `0.55 · min(R_field, R_sens) + 0.30 · R_field + 0.15 · R_info`, where `R_info` is the mutual information in the layout’s `K − 1` reference-free contrasts divided by that in standard64’s 63 contrasts. The search computes the ratio via orthogonal Helmert block-determinant Schur updates (`log det(P_k K_S P_kᵀ) = log det(K_S) + log(1_kᵀ K_S⁻¹ 1_k) - log k`) with exact two-stage Schur + lower-CVaR dual upper-bound pruning, while Stage 1 centre-tuple / multi-start screening and Stage 3 finalist reranking additionally incorporate a deterministic non-local dictionary cosine confusion-margin proxy (`R_margin`, built strictly from 128 farthest-point anchors of the 4,096 optimization dictionary sources with zero access to the 256 off-dictionary generation test sources).
- Work budget (since 0.3.0, optimization batch 3): the search counts its work as W = exchange candidates + 30 × exact tail evaluations + 800 × scored layouts, three counters that only grow, and stops once W reaches 12,000,000 (`SEARCH_BUDGET.work_budget_units`). W is checked at the 12 points where the search checked the clock before, the budget first and the run's time limit second, so a search that ends by itself or at the budget gives the same result on every machine and under any load, for the same request, code, data and numerical runtime. The weights follow a least-squares fit of search time to the three counters over 70 runs (1 : 46 : 728). The budget is 1.18 times the largest W of a search that finished before the former 135 s deadline ({2 regions, 80 mm, whole surface, adaptive, composite}: 10.18 million units in 84 s) and 2.75 times the largest stored search's (4.37 million). On the reference Mac (Apple M3 Ultra) the heaviest requests stop after 72–79 s of search at a load of about 2.5: {6 regions, 80 mm, whole surface, adaptive, composite} stops at 12,077,480 units after 73 s (87–88 s at a load of 13) with objective 0.903425, where the 135 s deadline had reached 0.925790. The run's time limit `time_limit_seconds` (whole seconds from 30 to 900, default 135) is only a safety net: a run option that enters neither the request, its key nor the result's request. A search it cuts first is flagged and not cached (below). `diagnostics.search_stop`, `{work_units, work_budget_units, budget_reached, deadline_reached, time_limit_seconds}`, the last member of `diagnostics`, says which ended the search, and `provenance.search_budget` records the budget and the weights.

### Minimum spacing and region capacity

The minimum spacing s is the straight-line (chord) distance between electrode centres, so an electrode of diameter d needs s ≥ d plus the edge gap kept between neighbours. It is 4 mm by default; a request may name `min_spacing_mm` 6, 8, 10 or 12 (plan 0005 slice 9, decision K8; 4 and `null` are dropped, so earlier requests keep their keys). The region design page takes an electrode diameter and an edge gap (0–12 mm in steps of 0.5 mm) and uses the smallest available spacing not below their sum; its presets are labelled by the spacing they give and fill in example dry-electrode values (8 mm: a 6 mm diameter plus a 2 mm gap; 10 mm: 8 + 2; 12 mm: 10 + 2). Every construction, exchange, repair and check of the search uses s in place of 4 mm, and the search seed does not depend on it. The record keeps s as `spacing_mm` and the provenance as `minimum_chord_spacing_mm`.

Wider spacing limits how many electrodes a region can hold. `configs/radius_capacity.json` ([`radius_capacity.py`](../src/compact_eeg/workflows/radius_capacity.py), built by `scripts/build_radius_capacity.py`) gives, for each preset mask, each free mode, each radius cap and each spacing of 6–12 mm, two counts over the region pools the search can use (the bank nodes within the radius of a centre, by ROI-restricted path length):

- `lower`: the most electrodes the search's own trial-0 farthest-point construction placed in one region of that site, over all centres, at this radius or a smaller one and at this spacing or a wider one (the monotone closure); one region of that site, on its own, can be built with that many;
- `upper`: over all centres, the smaller of a greedy clique cover and the rounded-down weak-duality bound of the linear relaxation of the packing problem; no region of that site can hold more. It is left out (`null`) at 64 or more.

Both counts are deterministic and monotone in radius and spacing. At 10 mm the left extended periauricular region (`AL`) holds 8–10 electrodes at a 20 mm radius, 14–20 at 30 mm and 25–40 at 40 mm; the whole scalp 10–14, 19–32 and 34–55. Before a search at a spacing other than 4 mm, the page and `eeglayoutlab search` read the table. A balanced request is refused when a region needs more electrodes than its upper bound, and an adaptive one when a region's bound is below 4 or the bounds add up to fewer than K. When every region needs at most its lower bound (adaptive: every lower bound is at least 4 and they add up to K), the verdict is `regions_fit`: each region on its own has room for its share. That is no promise for the layout, because the bounds are per site: the regions also keep the spacing between them, two regions of one site or of overlapping sites share one area, the common radius shrinks when regions would touch, and the search tries a finite set of centre tuples. At 10 mm with 64 electrodes, FL + FR at 60 mm and PL + PL at 80 mm need 32 per region, within each region's lower bound (32 and 41), and the search, its exact-construction fallback included, constructs no layout for either. Otherwise the verdict is `uncertain`. Only a refusal is certain, and a search without a layout proves nothing unless its result says `infeasibility_certified`. The table names the bank and admission pointers it was built from and is not used with another bank; a 4 mm request is never checked.

The chosen search objective is fixed before optimization begins; final evaluation always reports the same three protocol metrics (`field_relative`, `sensitivity_tail`, `localization_relative`) and their minimum `conditional_global`. Localization is computed after the coordinates are frozen, with the 4,096-source dictionary and the 256 generation sources at 16 noise realizations each. The search covers these centres and within-region proposals. It certifies no global optimum on the continuous surface, and infeasibility only on the candidate grid, when the exact-construction fallback has searched every centre combination to the end.

One job runs at a time, with 2 threads. Its process is stopped after 180 s plus the excess of the run's time limit over 135 s (345 s at 300 s, 945 s at 900 s). The time limit is set under **Time limit (s)** (时间上限（秒）) in the panel's **Compute automatically after changes (off by default)** details, 30–900 s in steps of 5 s; it is kept only in this browser (`localStorage` key `eeglayoutlab.timeLimitSeconds`), and the sweep form shows the same value. Results are looked up before anything is computed, also when automatic computation is off. A hit restores the coordinates and scores; Python starts only when no matching record exists. The match covers the parameters, the scientific code identity (since 0.3.0 the worker script, its configuration, the bank and admission pointers and the 16 modules the worker imports, plus `workflows/__init__.py` and the data-prior files with a prior), the interpreter's runtime fingerprint (on macOS too since 0.3.0) and the forward data identity; the time limit is not part of it. Changing AR only re-evaluates the three threshold decisions. The browser sends computations to the service. In the current local application the service and Python workers run on the same computer as the browser. The interface shows a disconnected status when the service is unavailable.

Completed results, including bounded searches that constructed no layout, are stored in the service's result files. They survive restarts and stay valid when AR changes. Cancelled, failed and timed-out jobs keep only their logs and enter no cache. A search the time limit cut (`diagnostics.search_stop.deadline_reached`) keeps its result in its job but enters no cache either: the page shows it with 已达到时间上限：显示的是截至此时的最佳布局，未保存到结果库；可提高时间上限后重新计算。 ("Time limit reached: this is the best layout found so far. It was not saved to the result library; raise the time limit and compute again."), offers no link to a layout page, comparison, signal simulation or the electrode editor for it, and the task list shows its message without **Open result**. A lookup never answers with it, and submitting the request again computes it again. A cut search that constructed no layout says so in place of the sentence that the record will be reused, and offers no **Load search record** button. A change of input files triggers the model and data version checks. Older records remain readable and their original parameters can be restored. The current search also reuses successful, uncut results from the supported previous search versions when the request, data and numerical runtime match. The service recomputes their no-layout, cut or invalid results.

The record list shows the strict-area and radius layouts read-only. The historical filter shows the 342 layouts of the [radius batch](historical-studies.md#radius-batch), whose regions may overlap. The total-area results use the same 4,096-source dictionary and 256 generation sources. Curves of different protocols are drawn separately.

### Search seed index

The search is deterministic: one request gives one layout. Its seed is the first 4 bytes (little-endian) of the SHA-256 of `strict-radius-local/3-external-exposure` followed by the canonical request without its noise model, data prior, allocation, objective, electrode count and spacing, so these share one seed (AL + AR at 35 mm: 741392345). The seed picks the shortlist of centre combinations and the initial layouts. A request may name `seed_index` 1–9 (plan 0005 slice 12; Python service and command line only, the Node host refuses the field). Index 0 is the default and is dropped from the canonical request, so a request of before keeps its bytes, key, seed and scores. A non-zero index stays in the hashed request and draws another seed (AL + AR at 35 mm, index 2: 1485197238, for every electrode count and spacing). The index also chooses the noise stream of the localization: the frozen layout and the standard64 reference are both localized with stream `2026090901 + index`, so a seed is compared with a reference of its own stream. The provenance records `search_seed`, `localization_noise_seed` and, for a non-zero index, `seed_index`. A warm worker (below) caches the standard64 reference per noise model, data prior and noise stream, so a seed-0 search after a seed-2 one equals a fresh seed-0 search. The library label of a search at index N ends with `· 搜索种子N` ("search seed N"); the index is kept only in the record's request.

In the prototype on the Ernie bank, the seed mattered for localization more than for the field (AL + AR and a 4 mm spacing unless named; the mean over seeds 0–2 with the min–max range in brackets; "sets" counts the distinct electrode sets of seeds 0–4):

| Combination | Sets | Field retention | Localization retention |
| --- | --- | --- | --- |
| K = 8, 30 mm | 1 | 0.6107 (0) | 0.1666 (0.0310) |
| K = 8, 35 mm | 1 | 0.6286 (0) | 0.2012 (0.0144) |
| K = 8, 40 mm | 2 | 0.6615 (0.0178) | 0.2129 (0.0221) |
| K = 16, 35 mm | 2 | 0.6624 (0.0003) | 0.2581 (0.0412) |
| K = 16, 35 mm, 10 mm spacing | 2 | 0.6679 (0.0003) | 0.2751 (0.0380) |
| K = 8, whole surface, 2 regions, 35 mm | 3 | 0.6727 (0.0195) | 0.2046 (0.0158) |

Several seeds often return the same electrode set in another order: their layout ids differ, and their field agrees to 1e-15. Much of the localization range comes from the noise stream alone: the seed-0 layout of each row, scored under the 5 streams, has a range of 0.016–0.062, while the reference's utility varies by about 1.8 %. The range over seeds is about as large as the difference between neighbouring combinations (K = 8 from 30 to 35 mm: +0.035; from 35 to 40 mm: +0.012, with overlapping ranges). When a seed finds another set, field and amplitude retention can change by as much as one 5 mm radius step. A single search therefore does not separate neighbouring combinations by localization; the sweep below runs 3 seeds by default and shows the mean with its range, and ranks nothing.

### Sweeps and worker reuse

A sweep (plan 0005 slice 11; Python service only, `/api/radius-sweeps`) runs the product of a few values of the search parameters: 1–7 electrode counts, 1–14 radii, 1–36 region sets (a preset combination or a free-centre mode with its region count), 1–4 data priors and 1–10 seed indices of 0–9 (slice 12; `[0]` when the input names none, the sweep of before), with one noise model, allocation, objective and minimum spacing for all of them, at most 500 combinations. Each combination is the radius search of that request, with the same key, record and result as a search submitted on its own; a seed-0 run's request has no `seed_index`, so the stored result of that search, made on its own or by a one-seed sweep, serves it. Before anything runs, every combination is checked: one the search refuses is listed as invalid and one the region capacity table refuses (above) as refused; neither is computed. The others run one after another through the service's queue as the local user's tasks. A sweep submits its next combination only when its previous one has ended, so a task the user submits meanwhile waits for at most one sweep run. A combination whose record exists ends at once from that record. At most one sweep runs at a time. A sweep stops when the code or model identity changes after it was created (the remaining combinations fail), pauses when the queue refuses work or a record write fails, and resumes by itself after a service restart, running again the combination the restart interrupted. A sweep paused by a failed write still reads as running in its record, which a restart would resume, so no other sweep starts until that record has been written again.

Every search on the Ernie head that the Python service runs, a sweep's runs included, goes to one warm worker: `run_local_radius_compute.py --serve` loads the head model and the forward bank once and then computes one request after another. Each request is computed exactly as by a worker started for it alone, with 2 threads and the job's timeout (180 s plus the excess of its time limit over 135 s; a non-default limit reaches the worker with the request as its top-level member `time_limit_seconds`, which the worker takes off before checking the request), so the result equals that worker's in every field except the three elapsed times. `total_elapsed_seconds` counts from the moment the warm worker read the request, so it leaves out the load that a worker started for one request includes; `elapsed_seconds` (the computation) and `diagnostics.dictionary_margin_proxy.elapsed_seconds` (the time spent in margin evaluations) differ only by timing. The worker is used again only after a completed run or a run that constructed no layout. A new worker is started when the code identity, the numerical runtime, the data-prior files or the bank and admission pointers differ from those at the worker's start, or when a search names a data prior other than the one the worker has computed with. The worker is ended after a failed, timed-out or cancelled run, once its peak resident memory exceeds 3 GiB, after 100 requests, 60 s after a sweep's run or 120 s after any other search without a new request, at the end of a sweep, within 0.5 s once another kind of computation holds the permit, the queue is paused or a personal head is being built, before a personal head's build counts the available memory, and when the service stops; while idle it holds no permit and no lock. A search on another head and `eeglayoutlab search` start a worker of their own, as before. A served search's job record names the worker (`worker: {mode: "serve", reused, served}`). The run's time limit starts with the computation, after the load, in both modes. A search that ends by itself or at the work budget gives the same result on every machine and in both modes. Only a search that reaches the time limit (`diagnostics.search_stop.deadline_reached`) depends on the machine's speed, and only for such a search does reusing the worker's data-prior engine matter, which skips that engine's construction (about 2.7 s) inside the limit; its result is not cached.

## Electrode editing

The editor loads a recorded layout of K = 8 to 64 electrodes that has saved region boundaries and was searched under independent noise: a 64-electrode strict-area or radius layout, or a radius-search layout of 8 to 63 electrodes (`electrode_count`, plan 0005 slice 7) searched without a data prior: a data prior reweights the sources by region, while the editor scores every layout under the area source prior and independent noise. Its K electrode slots keep stable numbers in the parent's order, and an evaluation names all K of them. The interface shows the slots of a 64-electrode parent as `E01`–`E64`; those of a smaller parent carry the names its layout page shows (its saved electrode names when the editor is opened with them, otherwise the nearest unused 10-05 labels of its coordinates) and keep them when moved, and the JSON export of such an evaluation adds the active slots' `electrode_names`.

- Disabling an electrode removes it, and a disabled electrode can be enabled again; no electrode is added beyond the parent's K or redistributed. The region areas do not change.
- A moved electrode snaps to a bank candidate with an existing FEM row, inside the recorded region of its slot and the exposure screen.
- At least 2 electrodes must stay active, distinct and at least 4 mm apart (a radius parent searched at a wider `min_spacing_mm` keeps that spacing).

Evaluation uses only the forward rows of the active electrodes and recomputes the reference-free contrasts, the estimator and the metrics. N active electrodes give N − 1 reference-free dimensions; the target remains the 63-dimensional clean standard64 field. The noise keeps its standard64 calibration and is not rescaled when electrodes are removed.

Standard64, the original layout and the edited layout are re-evaluated under one protocol. Localization uses the 4,096 dictionary sources, the 256 generation sources and 16 noise realizations per source. Noise is drawn for the 64 slots of the standard64 stream. A parent of K electrodes takes the first K of these physical channels (all 64 for a 64-electrode parent), and an edited layout the same draws of its active slots, each re-referenced before scoring; an edit that keeps every slot therefore scores exactly as its parent. With 2 electrodes there is only one potential difference, so a source of unknown amplitude cannot be localized and localization is reported as unavailable.

Drafts and evaluated results are stored separately. Editing invalidates the earlier scores. An evaluation names the digest of its parent's layout: its points, region labels, region patches, reference, minimum spacing and the digests that pin its strict-area report, region geometry and surface admission (`electrode-editor-parent/1`; since 0.3.0, not of the whole library record). An evaluation is refused when that layout has changed since the preparation, not when the parent's status or label changes. Evaluations have their own cache and do not enter the fixed-64 curves. An edited layout cannot be passed to signal simulation, which takes searched and evaluated layouts only. The implementation is [`electrode_editor.py`](../src/compact_eeg/workflows/electrode_editor.py).

## Coordinate evaluation

The layout comparison shows the two records, their evaluation conditions, and the requirements set for each metric. It exports a Markdown report, the full JSON and the coordinates of each layout (8 to 64 electrodes) as CSV. For a coordinate evaluation, the minimum spacing is measured from the evaluated points. The comparison can also show the search area when an existing search with those exact coordinates and regions used the same head and model inputs and has a uniquely determined area.

Imported coordinates are evaluated in the Ernie native frame, in millimetres: X to the right, Y anterior, Z superior. The template records the frame, the units, the 8 to 64 points and the zero-based region labels: 64 points in balanced regions, or 8 to 63 in 1, 2, 3, 4 or 6 regions of at least 2 electrodes each, in any allocation (plan 0005, decision K4). Files in MNI space, in a digitizer head frame or in a montage format are first mapped onto Ernie ([coordinate file interface](coordinate-file-interface.md)). The 3D preview shows the input only and produces no score.

On evaluation, points in the candidate bank reuse their FEM rows. Other points are projected onto the Ernie scalp:

- the projection may move a point by at most 2 mm;
- the projected triangle must pass the exposure screen;
- the projected electrodes must be at least 4 mm apart, or at least the request's `min_spacing_mm` (6, 8, 10 or 12 mm), which also applies to the submitted coordinates.

Their rows come from the published scalp-node table when it is installed ([architecture](architecture.md#execution-and-records)), otherwise from a direct FEM solve on one thread. The direct solve recomputes the standard64 rows as well; they must match the forward bank within a relative difference of 10⁻⁸. Its relative residuals and current-conservation errors must stay below 10⁻⁷. Results keep the evaluated coordinates, and the 3D view switches between the input and the evaluated positions. Localization uses the 4,096-source dictionary, the 256 generation sources and 16 paired noise realizations per source. The new scores are shown apart from the scores of the original record.

### Grid displacement test

The displacement test uses only bank candidates ([`design_evaluation.py`](../src/compact_eeg/workflows/design_evaluation.py)). Each region receives one random unit direction, and each electrode a target at displacement d (3, 6 or 10 mm) along its region's direction. One distinct admissible candidate per electrode (64, or the 8 to 63 of a smaller layout since plan 0005 slice 5), each within d of its electrode's original position, is assigned to the targets by minimizing the total squared distance to target. Every electrode of the layout must itself be a bank point. Four trials use deterministic seeds and are never redrawn because of their scores.

Each trial reports the actual displacement, the target error, the fraction of unmoved electrodes and the minimum spacing. A trial whose spacing falls below 4 mm (or below the request's `min_spacing_mm`) keeps its coordinates and the reason, without scores. The comparison page lists every trial's coordinates and exports each trial that passed the spacing check as a coordinate-import CSV; a rejected trial's points are closer than the spacing, which an evaluation at that spacing refuses, so it has no such export. The original region labels are kept; patch boundaries and connectivity are not recertified.

```text
y_0 = H_0 j + epsilon,   y_δ = H_δ j + epsilon,   z = H_64 j
recalibrated:  the LMMSE estimator of H_δ, applied to y_δ
original:      the fixed LMMSE estimator of H_0, applied to y_δ
E = 1 - expected(||z - estimate(y_δ)||²) / expected(||z||²)
```

Both estimators target the clean standard64 field, and the physical noise scale is unchanged. A layout of K < 64 electrodes is seen through its K−1 reference-free contrasts (with K×K noise correlations under spatial noise), the standard64 target through its 63; its recalibrated score uses the radius search's definitions, as its nominal score does. The retention divides `E` by the standard64 value. These are expected errors under the source covariance, not results of finite training samples. The fixed estimator's explained-energy score can be negative: its error then exceeds that of predicting zero. [Repeated evaluation studies](robustness-studies.md#protocols) run the test over several seeds and radii, for layouts of 8 to 64 electrodes (since plan 0005 slice 6).

### Session robustness

An evaluation with `robustness` adds three between-session perturbations, each scored as field retention relative to the unperturbed standard64 reference at 20 dB, with standard64 scored beside the layout from the same seeded streams ([model and metrics](model-and-metrics.md#cross-session-robustness), [`design_robustness.py`](../src/compact_eeg/workflows/design_robustness.py)). Protocol `standard/1` is that of 64-electrode layouts, with standard64 under the same draws: each electrode removed in turn, 32 random sets each of 2, 4 and 8 removed electrodes, unequal electrode noise (`s` = 0.5 and 1.0, 32 draws each) and 16 cap re-placements per level (a rotation about the head centre that moves standard64 by 5 or 10 mm RMS, plus 2 mm independent jitter per axis), scored with the original estimator and on the re-measured positions.

A layout of K = 8 to 63 electrodes takes protocol `standard/2` (plan 0005, decision K5) under the same conditions (an evaluation on the nominal Ernie head without a conductivity scenario), SNR, seeded streams, draw counts and statistics; a 64-electrode layout keeps `standard/1`, and each protocol is refused for the other electrode counts. The layout is scored with the evaluation's K-row engine (the radius search's definitions, `count=K`), the reference as in `standard/1`:

- dropout: each of the K electrodes removed in turn; random removal of r1 = ceil(K/8) and r2 = ceil(K/4) electrodes, 32 draws each, while the reference loses the same fraction of its 64, m = floor(64 r / K + 1/2) (rounded half up). For each level the dropout stream draws the 32 layout subsets, then the 32 reference subsets. The reference's single-removal block is the summary of its 64 single removals;
- unequal noise: each draw is the 64-factor vector of `standard/1`; the reference uses all 64 factors, the layout the first K;
- re-placement: each trial draws its axis, angle and 64 jitter rows as in `standard/1`; the reference moves with all 64 rows, the layout with the first K, its original estimator has K rows (K−1 contrasts against the reference's 63) and its re-measured score is the K-row engine on the new positions.

The reference's impedance and re-placement results, and its single-removal summary, therefore equal those of `standard/1` for the same seed. The `standard/2` block keeps the field names of `standard/1`, with `protocol: "standard/2"`, K single-removal values and a `reference_removed` count in each random level; K is the design's point count. For K = 8, 12, 16 and 63 the random levels (r, m) are (1, 8) and (2, 16); (2, 11) and (3, 16); (2, 8) and (4, 16); (8, 8) and (16, 16).

### Compute limits

Local layout search, signal simulation and coordinate evaluation share one computation slot. The radius search and the original multi-source reception use at most 2 threads. Single-source reception, reception at new coordinates and coordinate evaluation use 1 thread. Jobs that involve new coordinates stop after 10 minutes, can be cancelled, and reuse cached results for identical inputs.

## Reception simulation

The record view shows the initialization, the curve of accepted position exchanges and the final layout. The search objective keeps its original definition; the curve omits rejected proposals, which are not saved. The experiment package contains the original record, configuration, trajectory and SHA-256 identities. Re-running it requires the matching code version, head model and forward matrices.

Reception holds one completed layout fixed. The user chooses a single source, six local sources or 1–6 cross-region sources, sets the waveform and interference, and runs it ([waveforms](#waveforms)). Each layout reconstructs the standard64 target from its own observation:

```text
ẑ_X(t) = A_X y_X(t)
e_X(t) = ẑ_X(t) - z(t)
```

Since plan 0005 slice 8 the evaluated layout can have K = 8 to 64 electrodes: a radius-search layout of 8 to 63 electrodes (`electrode_count`) searched under independent noise without a data prior, or a coordinate evaluation of 8 to 63 points under the default protocol. A K-electrode layout receives the same sources through its own K × 4,352 forward rows and is re-referenced with its own common average, so it observes K − 1 contrasts; its decoder is the estimator of the 63-dimensional standard64 target from these contrasts under the same prior and noise standard deviation `sigma`. Its noise samples are the first K of the 64 rows of its noise stream. Its ECG and EOG maps are the same coordinate functions at its K points, with the standard64 calibration. The standard64 side is unchanged, and a 64-electrode layout keeps its operations bit for bit. Results keep their format: the layout's received traces have K channels, its reconstructions and every standard64 trace 64; the protocol states K and K − 1. Requests without a mode (the original protocol) remain 64-electrode.

Reception uses the record's original coordinates. It runs no layout optimization and no new surface-admission check. Historical layouts keep their original coordinate protocol and are not compared with layouts under the current exposure screen; original records and multi-source analyses remain readable.

Display rules:

- Received potentials use each layout's own average reference (64 channels, or K for a K-electrode layout). Electrode colours show the potential at the actual coordinates in µV: blue negative, red positive. Both layouts and all preview frames share one colour scale.
- Reception maps use each layout's own coordinates. Reconstruction and residual maps use the average-referenced standard64 target field. Nothing is interpolated between electrodes.
- A K-electrode layout's channels carry the names its layout page shows: its saved electrode names when the page's address names them (`annotation_id`, which the layout page, the layout list and a project pass on), else the nearest unused 10-05 labels of its coordinates. A 64-electrode layout's channels keep their numbers. The scene's JSON export of a K result adds these names as `electrode_names`.
- Markers S1, S2, … are the actual generation sources, coloured by their source region; the selected source's trace has the same colour.
- Dragging the time control or playing updates all potentials at the same time point. Clicking an electrode selects its channel; clicking a source selects its waveform.
- The animation reads the anti-aliased preview: the full 20 s is filtered, resampled to 50 Hz and cut to the first 8 s. Scores always come from the full 200 Hz, 20 s simulation. The display shows quasi-static potentials, not a signal travelling over the scalp.

After a coordinate evaluation, reception can use the saved evaluated coordinates. The first run computes and archives the K × 4,352 forward matrix of those K coordinates (K = 8 to 64); later scenarios reuse it, and changing the sources or interference recomputes only the signals. Original multi-source results, new source scenarios and new-coordinate forward matrices are cached separately.

The workflow organization follows [SEPIO](https://github.com/TBBL-UTHealth/SEPIO) and the source–field interaction follows the [MNE Dipole Simulator](https://github.com/mne-tools/dipole-simulator). Neither project's optimization objectives nor code were ported; this project keeps its fixed 64-electrode layouts and metric definitions.

## Display geometry

The scalp, with face and ears, and the left and right central cortical surfaces come from the same SimNIBS Ernie example head. The display keeps the original geometry. Surface components were extracted, converted to metres and packed for the browser; skin colour and electrode appearance are styling.

When the current configuration has no result yet, the layout page shows a radial projection as a geometric schematic. When the job completes, the schematic is replaced by the MRI coordinates of the computed layout (64 by default, or the selected `electrode_count`) and the matching standard64 reference. After a parameter change the page shows the state of the new configuration.

Computed layouts and result pages use the saved FEM electrode coordinates, converted at 100 mm per display unit without radial re-projection. Contact markers are raised 1.2 mm along the surface normal so that the surface does not hide them. This is a display offset; the computation uses the original coordinates. Each figure states whether its positions are a schematic or a computed record.

The display assets come from the [SimNIBS example dataset v4.1](https://github.com/simnibs/example-dataset/releases/tag/v4.1), © SimNIBS developers 2024, under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The original head is truncated at the lower face and neck. The assets serve visualization only; see the [third-party notices](../THIRD_PARTY_NOTICES.md#ernie-head-model-and-derived-data).
