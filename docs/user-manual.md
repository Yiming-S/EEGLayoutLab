# User Manual

This manual covers every feature of **EEGLayoutLab** across both the interactive browser workspace and the `eeglayoutlab` command line: navigating the five top-bar areas, interpreting retention metrics, designing compact regional layouts, importing and editing electrode coordinates, comparing candidates, stress-testing model assumptions across noise/conductivity/heads, simulating cortical signals, fitting priors from recorded EEG, archiving reproducible project deliveries, and scripting batch workflows.

[Installation Manual](installation.md) · [Command-Line Reference](command-line.md) · [Model & Metrics](model-and-metrics.md)

For a first run, follow the [8-channel around-ear walkthrough](#8-channel-around-ear-walkthrough).

## 1. Overview and end-to-end research workflow

Many BCI, sleep, ambulatory, forehead, and peri-auricular (ear-EEG) applications do not aim to replicate a whole-head 64-channel cap; instead, developers optimize electrode placement for a specific experimental paradigm, target cortical network, and wearable form factor. EEGLayoutLab provides scenario-driven digital simulation on realistic finite-element head models (SimNIBS subject **Ernie**, plus 11 cross-subject validation heads), treating whole-head `standard64` strictly as a **100% physical normalization ruler** rather than a universal pass/fail threshold while supporting EEG/fMRI functional priors, geometric fit of layouts to individual heads, and S/M/L wearable hardware tolerance CAD analysis.

![End-to-end six-stage research workflow map from layout creation and coordinate import to stress-testing, signal simulation, and offline project deliveries](images/research-workflow-map.svg)

The browser and command line use the same scientific workers and request validation. The local service keeps its result library. Command-line tools write the results to the chosen output files.

1. **Design, Personalize, or Import (`/design`, `/coordinates`)**: Search for `8, 12, 16, 24, 32, 48, or 64` channel layouts under EEG/fMRI task priors, import 10-05 / BIDS / MNI / `.elc` / `.sfp` coordinates, or geometrically fit any `8–64` channel layout to an individual head from circumference, cephalic index or front/side photo landmarks and score the layout on the three nearest head models.
2. **Refine or Select Subsets (`/electrodes`, `/channels`)**: Relocate or disable individual electrodes on a saved layout of 8 to 64 electrodes and re-score, or select `K`-channel subsets directly from empirical EEG recording covariances.
3. **Compare & Rank (`/library`, `/decision`)**: Rank candidate layouts by multi-objective Pareto dominance, adjust the **Scenario Reference Line (`τ`)** (`35%` light wearable, `60%` targeted ROI, `85%` dense array) without recomputing, and run side-by-side Scheme A vs. Scheme B comparisons.
4. **Stress-Test & Size Hardware (`/coordinates`, `/robustness`)**: Evaluate layouts under spatially correlated noise, skull-conductivity mismatch (`skull_x0.5`, `skull_x2`), cross-session dropout/impedance/cap re-placement, multi-case batch studies (`noise_seeds`, `grid_displacements`, 11 `heads`), and adult `S / M / L` head-tier spring-plunger tolerance CAD analysis.
5. **Simulate Signals (`/reception`)**: Inspect multi-source regional (`v1`) or single-dipole cortical (`v2`) EEG waveforms and dual 3D scalp potential topographies side by side with `standard64`.
6. **Archive & Share (`/projects`, `/deliveries`)**: Save immutable snapshots, comparison thresholds, and study notes into a **Research Project**, then export a self-contained, SHA-256-verified **Project Delivery Package** that any colleague can inspect offline in their browser.

## 2. Interface tour, top-bar navigation, and workspace sessions

Start the local application with `eeglayoutlab quickstart` (or `eeglayoutlab serve ~/eeglayoutlab-workspace`; see the [Installation Manual](installation.md)).

![Annotated Workspace home screen showing the five top-bar areas, connected task queue badge, language and theme switcher, and starting workflow cards](images/workspace-first-launch.svg)

### Top-bar areas and routes

| Top-bar area | Sub-pages & routes | Primary purpose |
| --- | --- | --- |
| **Workspace** | Home (`/`) · Research Projects (`/projects`) · Delivery Reader (`/deliveries`) | Monitor readiness & active tasks, resume recent work, organize project snapshots, and open offline delivery packages |
| **Layout** | Layout List (`/library`) · Layout Detail (`/layout`) · Region Design (`/design`) · Coordinate Import (`/coordinates`) · Electrode Editor (`/electrodes`) | Browse and filter all saved layouts, inspect 3D scalp geometry, search new regional layouts, import external montages, or edit individual channels |
| **Analysis** | Compare Layouts (`/decision`) · Robustness Studies (`/robustness`) · Signal Simulation (`/reception`) · Channel Subsets (`/channels`) | Perform Scheme A vs. B qualification checks, run multi-case sensitivity batches, simulate time-domain scalp potentials, and select empirical subsets |
| **Findings** | Total-Area Study (`/findings`) · Historical Batches (`/results`, `/pilot-results`) | Explore the curated 30-condition area-budget Pareto study (`strict_area`) and earlier benchmark batches |
| **Documentation** | User Guide (`/guide`) · Models & Methods (`/method`) · Full Site (`/docs/`) | Read quick interactive explanations, mathematical definitions, and full reference chapters |

### Global controls that never trigger recomputation

- **Scenario Reference Line (`τ`) slider**: Retained across page navigation (`?ar=...` for URL compatibility), with one-click presets for **Light Wearable (`35%`)**, **Targeted ROI (`60%`)**, and **Whole-Brain Dense (`85%`)**. Moving `τ` immediately updates reference-line comparisons on already-saved scores—**it never starts a background job**.
- **Language (`English` / `简体中文`) & theme toggle**: Switching language translates all system labels, anatomical region names, worker diagnostics, and exported Markdown reports while keeping raw JSON blocks, numerical scores, and scientific cache keys byte-identical.
- **Tasks / Queue badge**: Shows `0` with a green dot when idle and connected. One computation runs at a time per installation so multi-threaded numerical workers never contend for CPU or memory; additional submissions wait cleanly in your workspace queue (`<workspace>/.eeglayoutlab/queue.json`) and can be cancelled at any moment.

## 3. Scalp placement regions, scenario simulation profile, and reference line `τ`

Understanding the nine anatomical scalp masks and the three core retention metrics makes every chart and table in EEGLayoutLab straightforward to read (full mathematical derivations live in [Model and metrics](model-and-metrics.md) and [Method details](method-details.md)).

![Visual guide to the nine top-down scalp placement region codes and the three retention metrics relative to whole-head standard64](images/metrics-and-regions-guide.svg)

### Placement domains and anatomical region codes

When designing a regional layout, you constrain where patch centers and electrodes may sit on the admissible Ernie scalp mesh (`4,847` candidate vertices; the minimum electrode spacing is `4 mm` by default and can be set to `6–12 mm`, see below):

- **Whole Scalp (`whole_surface` / `whole_scalp_free`)**: Patches may be placed anywhere on the admissible scalp surface.
- **Low-Hair Scalp (`low_hair` / `low_hair_free`)**: Restricts placement to forehead and peri-auricular / low-hair regions suitable for wearable headbands or ear-EEG patches.
- **Preset Anatomical Regions (`preset`)**: Assigns each patch explicitly to one of nine coordinate-defined low-hair masks:
  - `FL`, `FM`, `FR`: Left, middle, and right forehead regions
  - `OL`, `OR`: Left and right superolateral periorbital regions
  - `AL`, `AR`: Left and right expanded peri-auricular (around-ear) regions
  - `PL`, `PR`: Left and right near-postauricular (behind-ear) regions

### Core evaluation metrics

| Metric label in UI | JSON field | Interpretation |
| --- | --- | --- |
| **Model-based field reconstruction retention (`R_field`)** | `field_relative` | The candidate layout's explained energy divided by that of `standard64` when reconstructing the same simulated scalp-potential field. Higher is better. |
| **Sensitivity Lower-Tail Retention (`R_sens`)** | `sensitivity_tail` | Worst-`10%` (CVaR) cortical source sensitivity relative to `standard64`; detects blind spots in deep or distant brain regions |
| **Source Localization Retention (`R_loc`)** | `localization_relative` | Out-of-sample localization utility retained across `256` held-out test sources (separate from the search dictionary) relative to `standard64` |
| **Median / P90 Localization Error (`mm`)** | `median_mm`, `p90_mm` | Point-localization error quantiles in millimeters (lower is better; compare directly against `reference_median_mm` and `reference_p90_mm`) |
| **Union Patch Area (`cm²`)** | `union_area_cm2` | Total scalp surface area covered by the active regional patches |

Under the saved head, source-prior and noise models, the candidate layout and `standard64` each use their own linear minimum mean-square error (LMMSE) estimator to reconstruct the same clean `standard64` scalp-potential field. For each layout, the explained-energy score `E` is one minus the expected squared reconstruction error divided by the expected total energy of the target field. `R_field = E_X / E_64`. The default protocol calibrates noise at 20 dB SNR on `standard64`. Mismatch and fixed-estimator results retain the nominal estimator specified by the saved protocol. See [Model and metrics](model-and-metrics.md) for the full specification.

**Reading a score.** If the candidate explains 72% of the target field's energy and `standard64` explains 80%, the candidate's `R_field` is `72% / 80% = 90%`. Read the two absolute explained-energy scores alongside their ratio. A ratio of `100%` means the two scores are equal. The metric describes simulated field reconstruction.

**Scenario reference comparison:** Whole-head `standard64` (`100%`) is a matched-protocol physical normalization ruler rather than a mandatory pass/fail standard. Under **Joint (`τ`)** mode, the interface highlights `G = min(R_field, R_sens, R_loc)` alongside median localization error (`mm`) and indicates whether metrics lie above or below reference line `τ`. In **Compare Layouts (`/decision`)**, switch to **Custom** mode whenever you want independent per-metric reference bounds or an explicit millimeter bound on `P90` localization error (for example `R_field >= 65%`, `R_sens >= 20%`, `P90 <= 25 mm`).

## 4. Exploring Findings, the Layout List, and the 3D Head Viewer

### Findings (`/findings`)

Open **Findings → Total-Area Study** to inspect the 30-condition fixed-area campaign (`strict_area`: whole-scalp vs. low-hair across total area budgets from `40 cm²` to `240 cm²` and `1` to `6` patches). Click **View layout & metrics** on any row to open an interactive side sheet with its 3D head rendering and retention breakdown without leaving the table.

### Layout List (`/library`) and Layout Page (`/layout`)

1. Open **Layout → Layout List** to browse all records across built-in studies and your local computations:
   - Filter by **Protocol** (`All`, `Local radius cache`, `Total-area study`, `Coordinate evaluations`, `Electrode edits`), **Region count**, **Electrode count**, or search keywords (such as `AL`, `ear`, `forehead`, or a custom design name).
   - Rank records within a matched evaluation condition by **Pareto dominance** (Rank 1 = non-dominated frontier across your selected objectives). **Electrodes** (lower is better) is an objective, so one comparison spans layouts of different `K`. Of the session-robustness objectives, **Reconstruction retention with 1/8 of the electrodes (rounded up) randomly dropped** has a value for every `K`; **Reconstruction retention with 4 random electrodes dropped** counts a fixed number of electrodes and has values only for records of `64`, `25–32` and `13–16` electrodes, which the panel notes when you choose it.
   - Searches that differ only in their search seed are merged into one point: the mean of their scores, with the minimum–maximum as whiskers on the plot and below each score in the table, which also links each seed's record (**Search seed 0**, **Search seed 1**, …).
   - `standard64` itself is the reference, not a candidate. With **Show the standard 64 reference** (on by default), the plot draws a dashed line on each axis whose `standard64` value is fixed (`100%` for the three relative scores, `64` electrodes), a hollow diamond where two such lines meet, and the table a **Standard 64 reference (not ranked)** row. P90, area and the robustness objectives get no reference, because their `standard64` values differ by record. Records of `standard64` itself are counted in a note and never ranked.
2. Click **View layout** on any row to open its dedicated **Layout Page (`/layout`)**:
   - **3D Head Stage**: Drag to orbit, scroll to zoom, toggle between candidate electrodes (colored by region) and the faint `standard64` reference positions, and inspect cortical ROI surfaces.
   - **Custom Workspace Naming**: Rename any saved layout on its `/layout` page (stored privately in `<workspace>/annotations/record-labels/` without changing numerical cache keys); searches run under a cognitive scenario preset automatically carry that preset's badge.
   - **All Evaluations of One Geometry**: If the same coordinates (8–64 electrodes) have been evaluated under nominal Ernie, correlated noise, skull conductivity scenarios, or other heads, all evaluations are grouped cleanly on one page—nominal Ernie first—with measured minimum center-to-center spacing (and the unambiguous matched search area when available) plus actions such as **Compare**, **Edit Electrodes**, **Simulate Signals**, and **Create Robustness Study** shown when the selected record supports them.

## 5. Designing regional layouts (`Layout → Region Design`)

Use **Layout → Region Design (`/design`)** to search for electrode placements within the limits of each patch.

1. **Choose region count (`1, 2, 3, 4, or 6`), placement mode, and channel quota**: Pick **Whole Scalp**, **Low-Hair**, or **Preset Masks** (for example `2` regions on `AL` + `AR`, or `3` regions on `PL` + `PR` + `FM`), and choose **Equal split per region** (default) or **Adaptive cross-region quota** (`R >= 2`, keeping at least 4 anchor electrodes per region).
2. **Set per-region geodesic radius cap (`15–80 mm`, step `5 mm`), channel count (`K`), and search objective**:
   - Adjust the maximum geodesic radius per patch (e.g., `20–45 mm`) and choose **Lower-tail minimax** (default) or **Subspace-info composite**.
   - Choose total electrodes `K` from **`8, 12, 16, 24, 32, 48, or 64`** (default `64`). In the reported Ernie search at seed 0, some 24- and 32-electrode layouts under tight radius caps matched or exceeded their 64-electrode counterparts on simulated localization. Localization varies between search seeds (for example `40.0–44.1%` for `24` electrodes at `45 mm` over seeds `0–2`), so compare layouts over several seeds (see [Validation scope](validation.md#layouts-of-8-to-64-electrodes-plan-0005)).
   - Under **Electrode diameter and minimum spacing**, enter your electrode's **diameter** and the **edge gap** to keep between neighbours (`0–12 mm`, step `0.5 mm`). The search then keeps every pair of electrode centres at least the smallest available spacing (`4, 6, 8, 10 or 12 mm`) not below their sum apart. Leave both fields empty for the default `4 mm`; the presets **Spacing 8 mm**, **Spacing 10 mm** and **Spacing 12 mm** fill in example dry-electrode values (a diameter of `6`, `8` or `10 mm` plus a `2 mm` gap) to adjust to your hardware. At a spacing other than `4 mm`, the page lists each region's capacity before a run (the electrodes a construction placed and an upper bound no region can exceed): a request above an upper bound is refused and **Start search** is disabled, and a request between the two bounds may run without finding a complete layout. When every region alone has room for its share, the request may still end without a layout, because the regions also keep the spacing between them and their common radius shrinks when they come close. Increase the radius, lower `K` or reduce the spacing. The record and its title keep the spacing (for example `… · 16 channels · Minimum spacing 10 mm`), and the electrode editor, coordinate evaluations of that layout and its robustness studies use it.
   - Next to the minimum spacing, **Search seed** takes `0 (default)` to `9`. The seed controls the search and the localization-noise draw. Seed 0 is the default. A different seed is a separate search. The service can reuse records from supported earlier search versions when the request and scientific inputs still match. Its title names the seed (for example `… · 16 channels · Search seed 2`), the page address keeps it (`&seed=2`), and reopening the record restores it. Running the same settings at a few seeds shows how much one search varies; a sweep (below) does this for you.
3. **Optional noise model, cognitive paradigm preset, or EEG / fMRI prior**: Keep default independent sensor noise (`iid`), choose spatially correlated noise (`spatial_10`, `spatial_20`, `spatial_40`), or generate an `eeg-data-prior/1` cortical prior directly in the browser from cognitive scenario presets (SSVEP occipital, SMR motor imagery, frontal working memory, bilateral auditory/sleep ear-EEG), MNI152 activation peak coordinates, binary NIfTI-1 (`.nii` / `.nii.gz`) statistical volumes, or recorded-EEG fits.
4. **Check cache or submit search**:
   - If the exact normalized request has already been computed on your installation, the button reads **Load saved result** and replays the verified cache immediately.
   - Otherwise click **Start search**; the convergent Fedorov exchange + confusion-margin reranking worker runs in the background and saves the resulting record to your library automatically.
   - **Time limit (s)**, under **Compute automatically after changes (off by default)**, takes `30–900` seconds in steps of `5` (default `135`) and is kept in this browser only. Since version 0.3.0 a search stops at a fixed amount of work, so its layout does not depend on the computer's speed or load, and the time limit is only a safety net (the largest whole-surface searches, which used to stop at the former 135 s deadline, now stop at that amount of work and can end with a different layout). A search that reaches the limit first shows **Time limit reached: this is the best layout found so far. It was not saved to the result library; raise the time limit and compute again.** Its result is not saved, the panel offers no links to the layout page, comparison, signal simulation or the electrode editor, and the task list shows it without **Open result**. Raise the limit and click **Start search** again to compute it in full. A search cut before it constructed a complete layout says so in the same way, and nothing of it is reused.
   - While the **Time limit (s)** field holds an empty or out-of-range draft (outside `30–900 s`), **Start search**, automatic calculation, and **Start sweep** stay disabled until a valid integer is entered or restored on blur.
   - Copy the page URL with `?draft=1&...` anytime to share or bookmark parameter settings without triggering implicit jobs.

### Cognitive scenario presets and fMRI cortical priors

![Seven-ROI gain profiles for the four cognitive scenario presets and the closed-form MNI152 / 3D NIfTI projection pipeline into eeg-data-prior/1](images/fmri-scenario-prior-pipeline.svg)

Both **Region Design (`/design`)** and **Coordinate Import (`/coordinates`)** include an interactive functional-prior builder ([mathematical specification](model-and-metrics.md#cognitive-scenario-presets-and-fmri-priors)) that weights the seven `dk40-six-roi-v1` cortical regions (`frontal`, `central`, `parietal`, `occipital`, `temporal_left`, `temporal_right`, `other`) on the Ernie template head:

- **One-click cognitive paradigm presets**: Choose **Steady-state visual SSVEP (occipital)**, **Motor imagery & SMR (sensorimotor)**, **Prefrontal working memory & attention**, or **Bilateral auditory & ear-EEG sleep** to apply precomputed regional gains and spatially correlated sensor noise.
- **MNI152 activation peak table**: Paste or import CSV, TSV, JSON, or whitespace-delimited lines of MNI millimetre coordinates `([label,] x, y, z[, stat, fwhm_mm])` (default `|stat| = 5.0`, `FWHM = 20 mm`, accepted `1 < FWHM <= 120 mm`), then click **Project peaks to cortical prior**.
- **3D NIfTI-1 statistical map (`.nii` / `.nii.gz`)**: Load a single-frame 3D `t` or `Z` volume in MNI space (up to `64 MiB` compressed and `128 MiB` decompressed; 4D multi-frame time series are rejected), or click **Load synthetic fMRI demo**. Adjusting the **`|t|` threshold** re-projects the cached volume onto the cortical anchors automatically after `300 ms`.
- **JSON export & CLI reuse**: Click **Export prior JSON** to download a valid `eeg-data-prior/1` file (`origin: "scenario_or_fmri"`, without fabricated EEG covariance residuals) that re-imports cleanly in the browser and works directly with `eeglayoutlab search --data-prior` and `eeglayoutlab evaluate --data-prior`.

### Layout sweeps (bottom of `/design`)

A **sweep** runs the same radius search for every combination of the values you choose: total electrodes `K` × radius per region × region set × data prior × search seed. The combinations are numbered by data prior, then region set, then `K`, then radius, with the seed changing fastest. **Search seeds** offers **3 (seeds 0–2)** (the default) or **1 (seed 0)**; the search seed on the form above is not used, and the shared settings do not list it. Click **New sweep from the current settings**: the draft starts from the search on the page, takes its noise model, quota, objective and minimum spacing as shared settings, and lets you add values on each axis. Region codes are kept in catalog order, so `AR + AL` and `AL + AR` are one region set. A shared noise model allows only the area prior.

- **At most 500 combinations.** The draft shows the count (three seeds triple it); above `500`, with an empty axis, or when no combination can be computed (all invalid or over capacity), **Start sweep** is disabled with the reason.
- **Capacity before running.** The draft lists every combination with its capacity verdict (at a spacing other than `4 mm`), whether a stored result will be read directly, and why a combination is invalid or over capacity. Combinations over a region's upper bound are not run.
- **One combination at a time.** A sweep submits one combination to the compute queue and waits for it to end before the next, so another computation waits for at most one combination. Only one sweep runs at a time, and it starts as soon as you create it.
- **Resume after a restart.** If the compute service restarts, a running sweep continues by itself; an interrupted combination is submitted again. A sweep pauses when the queue refuses work (for example during maintenance) or its record cannot be written, and shows why; **Resume sweep** continues it. Until the record of a sweep paused by a failed write has been written again, no other sweep can start.
- **Time limit per combination.** The draft takes the same **Time limit (s)** as the search panel (kept in this browser, `135` by default), and the sweep keeps it, shown as **Time limit per combination (s)**. It is only a safety net, since every search stops at a fixed amount of work: a combination whose search reaches it is marked **Time limit reached: result not saved to the result library** and has no links. The sweep does not compute it again; a later search of the same settings, best with a higher limit, does.
- **Cancel.** **Cancel sweep** cancels the pending combinations at once and the one in the queue as it stops. A finished, cancelled or damaged sweep can be deleted; deleting removes the sweep record, not the computed layouts.
- **The results table does not rank.** **Results per combination** lists each combination's capacity, status, the three relative scores and `G`, localization error, area, closest electrode pair, computation time, and the result source (**Stored result**, **Reused worker** or **Fresh worker**), with links to the layout page and to the design page. With several seeds, a row is one combination: each score is the mean over its completed seeds with the minimum–maximum below, the status reads, for example, `2 of 3 seeds` and lists the seeds that did not complete, and the row links each completed seed's layout page (**Search seed 0**, **Search seed 1**, …) and the design page of seed `0`. **List each seed** shows one row per run instead, with a **Seed** column after the data prior. A one-seed sweep lists its combinations as before. Numeric columns sort on click (by the mean), missing values last. No combination is marked best: combinations whose ranges overlap cannot be told apart, and in the prototype the localization score varied between seeds about as much as between neighbouring radii or electrode counts.

The selected sweep is kept in the page address (`&sweep=<id>`), so a reload or a shared link reopens it.

### Search on another head (`/design`)

Next to the noise model and the data prior, **Head model** chooses the head a search scores its layouts on: **Ernie template head (default)**, a head package of your installation (`ernie_xh` and the IXI heads, as **Robustness Studies** lists them), or a personal head built from MRI that is ready in this workspace, listed by its name with the tag **personal head** (*Python service only*).

- **What it does.** The search keeps Ernie's candidate positions, regions, radius and spacing rule, maps the candidates onto the chosen head and scores every layout there with the head's own lead fields, package sources and mapped standard64 reference: the cross-head protocol of **Scores on the nearest heads**. The saved layout stays in Ernie coordinates, so the 3D view, the layout page, exports, re-evaluation and studies take it like any other layout. A head search takes about 8–15 s; it never reuses the warm search process.
- **Candidates kept per region.** Candidates that land more than 10 mm from the head's scalp, or on vertices the head does not admit, are dropped, and so are a few ear-region candidates whose mapping would bring two of them closer than three quarters of the minimum spacing. The result lists **Candidate positions kept per region** (kept, on Ernie, share). A region that keeps fewer candidates than the electrodes it must hold, or less than 80% of its Ernie candidates, refuses the search with a message naming the head and the region; nothing is saved.
- **Comparing with Ernie.** Scores on another head follow the cross-head protocol and are not comparable with a search on the Ernie template head. For the fair comparison, search on `ernie_xh`. As on Ernie, the localization score of the search and that of a later evaluation of its layout on the same head differ, since each draws its own noise.
- **Limits.** Data priors apply to the Ernie template head only: with another head chosen, a data prior runs nothing and the page says so. Layout sweeps run on Ernie only. A layout searched on another head is not offered to the electrode editor or to signal simulation, which evaluate on Ernie, on the layout page or in a project. **Calculation settings and limits** names the chosen head in place of the Ernie head.
- **Records.** A head search is its own record, titled with its head (for example `… · 8 channels · Head model: ixi002`). The layout list keeps it apart from the Ernie search of the same settings, and the Pareto comparison (and `eeglayoutlab pareto`) groups it with the evaluations on that head. Records name a personal head by its id, never by its name. The page address keeps the head (`&head=ixi002`), and reopening the record restores it. A record on a personal head of another workspace stays listed but cannot be reused there.

## 6. Importing custom coordinates and editing electrodes

![Coordinate import, landmark ICP registration, scalp-node-table evaluation, export formats, and recorded EEG prior/subset pipelines](images/coordinate-and-eeg-pipeline.svg)

### Coordinate Import (`Layout → Coordinate Import`, `/coordinates`)

![Camera-invariant front and side head-photo landmark calibration, dome-preserving three-axis geometric fit, and three nearest validation heads](images/head-fit-and-photo-calibration.svg)

Evaluate any existing cap, CAD layout, or digitized montage registered to the Ernie head model (requires `scalp-node-table` or SimNIBS; see [Coordinate file interface](coordinate-file-interface.md) for exact file schemas):

1. **Select input file(s)** — five formats are accepted directly in the browser and via `eeglayoutlab design`:
   - **10-05 label list (`.tsv` / `.csv` / `.txt`)**: 8 to 64 standard 10-05 names (legacy aliases `T3/T4/T5/T6` automatically map to `T7/T8/P7/P8`), with an optional region column.
   - **BIDS pair (`*_electrodes.tsv` + `*_coordsystem.json`)**: Supports Ernie native millimeters (`ernie_native_mm`), supported MNI template declarations such as `MNI152NLin6Asym` (using the Ernie-to-MNI warp), or **digitized subject head frames** containing fiducial landmarks (`NAS` / `LPA` / `RPA`, aligned via 500-iteration similarity ICP).
   - **MNE-Python montage (`.elc`)** or **EEGLAB montage (`.sfp`)** with explicit unit declaration (`mm`, `cm`, or `m`).
   - **Design JSON (`eeg-electrode-design/1`)** or **Importable layout CSV / Reproducibility bundle**.
2. **Review per-electrode projection before & after scoring**:
   - After you evaluate coordinates, inspect each electrode’s input position, evaluated position and projection distance. Ernie evaluation requires points within 2 mm of the usable scalp. For a cross-head evaluation, the mapped points must be within 10 mm of the other scalp and at least 75% of the requested minimum spacing apart (3 mm at the default setting).
   - Electrode names and coordinate-source metadata are saved privately in `<workspace>/annotations/electrode-names/` so your custom labels persist across sessions without changing numerical cache keys.
3. **Choose evaluation condition**: Run **Evaluate** (or **Position-offset perturbation**) with configurable jitter radius (`mm`, default `6 mm`), random seed (`42`), optional noise model, skull conductivity (`skull_x0.5` / `skull_x2`), or cross-session robustness (dropout, contact-impedance spread, and cap re-placement; `standard/1` for 64 electrodes, `standard/2` for 8–63). Imported coordinates take an electrode diameter and edge gap as on Region Design (default `4 mm`); a saved layout keeps the spacing it was searched or evaluated at. Points closer than that spacing are refused, offset trials closer than it are rejected without scores, and a cross-head evaluation requires `0.75` of it on the other head.
4. **Export in standard neuroinformatics formats**: Download your design as Ernie native BIDS, MNI BIDS, MNE `.elc`, EEGLAB `.sfp`, CSV, 2D publication SVG/PNG layout figure, or full reproducibility JSON bundle.
5. **Geometric fit to an individual head**: In the head geometric fit panel on `/coordinates`, select any `8–64` channel layout and set the subject's head circumference (slider `50.0–63.5 cm`), cephalic index (`CI`, slider `70–89`) and crown height (`114–150 mm`). Alternatively, upload upright front and side photos, click seven points (left tragus, right tragus and top of the head above the inter-tragus line on the front photo; nasion, inion, tragus and top of the head above the tragus on the side photo) and type a tape circumference (`480–650 mm`); an inverted crown click or a photo solution outside CI `67–92` or crown height `104–152 mm` is refused, and later slider or preset edits clear the photo-solved state. The layout is scaled along three axes ([three-axis geometric fit](model-and-metrics.md#three-axis-geometric-fit)). This is a geometric fit, not an MRI-based anatomical registration. The fitted coordinates check spacing against the source layout's own minimum spacing (exports are disabled while an imported coordinate draft has an invalid spacing setting) and can be exported (`eeg-personalized-montage/1` CSV/JSON) once valid, without being scored by FEM. **Scores on the nearest heads** evaluates the layout itself on the three head models whose circumference and CI are closest to the subject's and, for reference, on `ernie_xh`, Ernie under the same cross-head protocol; the production Ernie score of the coordinate evaluation samples other sources and is not directly comparable with these rows (see [Model and metrics](model-and-metrics.md#head-measurements-and-nearest-heads)).

### Electrode Editor (`Layout → Electrode Editor`, `/electrodes`)

To prune channels or test hardware knockouts starting from a saved layout of 8 to 64 electrodes (a searched layout with saved region boundaries, searched under independent noise without a data prior):

1. Open a layout on `/layout` and click **Edit Electrodes** (or visit `/electrodes` and pick a parent layout).
2. Uncheck individual electrodes (e.g., disable `E1` to test a 63-channel failure, or prune down to a custom subset) or move an electrode to another admissible vertex within its patch. The slots of a 64-electrode parent are numbered `E01`–`E64`; those of a smaller parent carry the names its layout page shows (its saved names when the editor is opened from a layout page that shows them, otherwise the default 10-05 labels) and keep them when moved.
3. Click **Evaluate and save copy**. The parent record remains untouched while the edited copy is scored and linked under the parent's history. A parent of K electrodes keeps K slots: electrodes can be disabled, enabled again or moved within their region, but none is added beyond K. Active electrodes stay at least the parent's minimum spacing apart (`4 mm`, or the spacing a layout was searched at).

## 7. Comparing layouts, robustness studies, and wearable S/M/L hardware sizing

### Side-by-side comparison (`Analysis → Compare Layouts`, `/decision`)

1. Choose **Layout A** and **Layout B** (`8–64` channels, equal or adaptive quota). When a layout has multiple evaluations (nominal, correlated noise, skull `x2`), a second dropdown lets you pick the exact condition on each side.
2. Choose **Joint (`τ`)** or **Custom** scenario reference bounds (`R_field`, `R_sens`, `R_loc`, `P90 mm`).
3. Read the reference comparison, metric deltas, and paired 2D projection. The conclusion reports a field-retention gap below 1 percentage point, or a localization gap below 3, as too small to separate the two layouts ([Reading a score difference](model-and-metrics.md#reading-a-score-difference)). Click **Export comparison report** to download a Markdown report in the current language with the saved record identities and provenance.

#### Compare simulation and geometric coverage

1. Choose a saved Ernie layout as **Layout A**, then click **Rank candidates** in **Simulation and geometry rankings**. The page uses A to find saved candidates of the same type with the same channel count, evaluation conditions and recorded constraints. In an area study, the area limit and placement mode stay fixed while the number of regions can vary.
2. Read both lists. The simulation ranks by highest `R_field`. The geometry baseline finds the nearest candidate electrode to each of the 64 `standard64` positions, averages the 64 straight-line distances in 3D, and ranks by shortest average distance. Both lists draw from the same pool and show up to ten positions with both scores.
3. Open a layout by clicking its name. If the winners differ, click **Compare the two top-ranked layouts** to send the simulation winner to **Layout A** and the geometry winner to **Layout B**.

![The simulation and geometry rankings list the same five candidates and choose different winners](images/compare-geometry.en.png)

*The simulation ranks the six-region design first at `R_field = 94.39%`. The geometry ranking chooses the four-region design at `26.32 mm`. The left column ranks recovery of simulated scalp potentials, and the right column ranks coverage of the reference electrode positions.*

### 8-channel around-ear walkthrough

This example compares two layouts for an EEG prototype with four electrodes around each ear. [Start the local app](installation.md)

#### 1. Search for two layouts with the same limits

1. In **Workspace**, click **View the 8-channel around-ear example**, then **Create a layout with these settings**. Check that it uses Ernie, eight electrodes in `AL + AR`, and a 35 mm radius limit per region.
2. In **Advanced settings**, keep four electrodes per side and search seed 0. Leave the diameter and edge gap blank to use the 4 mm minimum center-to-center spacing.
3. Select **Lower-tail minimax (default)** and click **Compute Layout** to get A.
4. Change only the search objective to **Subspace-info composite** and compute B. If that result already exists, load the saved record. The two layouts in this example share four positions.

#### 2. Evaluate the saved positions under the same conditions

1. Go to **Analysis → Compare Layouts**. Put the search results in **Design A** and **Design B**.
2. In **Position Displacement Test**, select A, set **Random seed** to 42, and leave **Maximum grid shift** at 6 mm. Keep the default independent noise and head conductivity. Click **Evaluate current coordinates** to score the layout at its saved positions.
3. Switch the target to B and repeat with the same settings. Use **Open the layout’s page** if you need a record ID. On the comparison page, select **Evaluated-coordinate layout** on both sides.

#### 3. Read the side-by-side plots and scores

[![Evaluated layouts A and B, with electrode labels, region area, and minimum spacing.](images/bilateral-ear-8-comparison.en.png)](images/bilateral-ear-8-comparison.en.png)

Both plots use the same scale, with the nose at the top. Blue dots and orange squares mark the two regions. Area comes from the search record. Minimum spacing is the straight-line distance between the centers of the closest two electrodes.

| Evaluation metric | A Default objective | B Composite objective |
| --- | ---: | ---: |
| Region area | 41.78 cm² | 41.78 cm² |
| Minimum center-to-center spacing | 17.44 mm | 16.25 mm |
| Model-based field reconstruction retention | 62.86% | 63.51% |
| Amplitude retention (weakest 10%) | 19.11% | 19.02% |
| Localization utility retention | 20.10% | 19.49% |
| Median localization error | 29.28 mm | 30.14 mm |
| 90th-percentile localization error | 73.67 mm | 72.58 mm |

The three percentages use the standard 64-electrode layout under the same conditions as the `100%` reference. B scores 0.65 percentage points higher on field reconstruction. A leaves 1.19 mm more space between its closest two electrodes.

#### 4. Save the project and reopen the comparison

1. In **Workspace → Research Projects → Create or open a project**, enter a name and owner, then click **Create project**.
2. Open **Save a completed result to this project**. Under **Select a completed record**, choose each search or evaluation, name it, and click **Save to project**. Add all four records.
3. In the same tab, return to the comparison with the two evaluated layouts. Check the active project and click **Save comparison settings to project**. Reopen the project in **Research Projects** in the same local workspace. Click **Open saved comparison** to restore the plots, scores, and reference settings.

#### 5. Export files and open them again

- **Coordinates.** Export one CSV per layout. Open each under **Layout → Coordinate Import** and check all eight electrode names, coordinates, and regions.
- **Report and plots.** Use **Export comparison report** for Markdown, **Export complete JSON** for full-precision values, or **Download SVG** for either plot.
- **Project package.** On the project page, click **Download project delivery package**, then **Open a local delivery package**. Choose the downloaded JSON and use **Select a delivered record** to check both evaluations. [Research projects and deliveries](#10-research-projects-and-reproducible-deliveries-projects--deliveries)

The plots and scores use the SimNIBS Ernie example head model. [Model source and license](../THIRD_PARTY_NOTICES.md#ernie-head-model-and-derived-data)

### Multi-case batch studies & wearable S/M/L sizing (`Analysis → Robustness Studies`, `/robustness`)

![Five adult head archetypes, outward normal radial plunger stroke versus tangential drift decomposition, one-size versus three-size S/M/L shell modes, and three-way mount classification bounds](images/hardware-sizing-tolerance-geometry.svg)

Alongside multi-case **Robustness Studies** ([protocol details](robustness-studies.md)) on designs of 8 to 64 electrodes, `/robustness` includes the **Wearable Hardware S/M/L Sizing & Plunger Tolerance** panel for any `8–64` channel layout—comparing 3-tier (`S / M / L`) shells vs. universal one-size shells across adult P10/P50/P90 and dolichocephalic/brachycephalic archetypes, computing outward spring-plunger strokes, tangential drift, and pod mount recommendations (`rigid_pod`, `spring_plunger`, `slotted_rail`) with CAD CSV/JSON export (`eeg-hardware-sizing-reference/1`).

The panel's mount limits (a rigid pod takes a radial stroke of at most 3.5 mm and a tangential drift of at most 2.5 mm, a spring plunger at most 9 and 6.5 mm, anything above is a slotted rail), its S/M/L sizes (tagged P10/P50/P90, head circumference 54.0/57.2/60.5 cm, plus the two shape extremes at the M circumference) and the three-size coverage factor 0.34 are **example values with no published source**, and the panel says so beside the mount recommendations, on the per-channel table and on its **Hardware parameters** section. Open that section to enter your own hardware limits and target population's sizes; the panel checks them (for example S < M < L, and rigid limits not above the spring limits), and the analysis, the labels and both exports then use them. The mount limits, the sizes and the coverage factor are marked one by one: **User values** once all values of a group are edited, **Partly example values, no published source** while some are still the examples, so entering only your sizes leaves the mount limits marked as example values. The exports record the values used, the source marker of the set and of each group (`example_values_no_published_source`, `partly_example_values_no_published_source` or `user_values`) and which values were changed (`changed_values`): the JSON in its `parameters` member, the CSV on its first comment line. The values are kept only while the page is open and are the example values again on the next visit; **Restore example values** returns to them at any time.

To run a multi-case forward study:

1. Start from **Coordinate Import → Create a robustness study with these coordinates**, from a saved layout of 8 to 64 electrodes, or directly on `/robustness`.
2. Pick one of the three batch protocols:
   - **`noise_seeds`**: Repeats evaluation across distinct localization-noise random seeds.
   - **`grid_displacements`**: Applies rigid tangential scalp-grid offsets to test cap placement shift sensitivity.
   - **`heads`**: Projects and evaluates the layout across up to 11 anatomical head packages (`ernie_xh` + 10 `ixi*` subjects; install via `eeglayoutlab data install --examples --from /path/to/model-mirror --compose`) plus any ready personal MRI heads in the workspace.
3. Click **Save draft**, then **Start study**. Each case runs through the shared workspace queue and archives an immutable snapshot under `<workspace>/studies/<id>/snapshots/`. If you stop `eeglayoutlab serve` mid-batch, reopen `/robustness` next time and click **Resume study**—completed cases are reused immediately.
4. Once finished, inspect case-by-case status (including any geometry-rejected trials on extreme shifts) and empirical Type-7 quantiles (**Median**, **P10**, **P90**) across all three retention metrics.

### Personal head from MRI (`/robustness`)

The **Personal heads (MRI)** card on `/robustness` builds a head model of your own subject from a T1-weighted MRI (a T2-weighted scan is optional) on this computer. Once ready, the head can be evaluated on its own and joins **`heads`** studies beside the packaged heads.

**Build requirements.** The card lists them with a mark each; **Check again** reads them anew. A build or a resume starts only when all of them hold:

- **macOS**, and on Apple silicon **Rosetta 2** (SimNIBS's bundled tools are x86_64): `softwareupdate --install-rosetta --agree-to-license`.
- The **SimNIBS 4.6.0 runtime** with charm: `python3 scripts/setup_local.py`.
- **Ernie's MNI transforms**: the complete `m2m_ernie` folder of the SimNIBS example dataset v4.1 (a download of about 1.1 GB that the installation does not include) at `data/external/simnibs4_examples/m2m_ernie`, with `toMNI/Conform2MNI_nonl.nii.gz`. It maps the reference layout onto the new head.
- **At least 48 GiB of available memory**, counted as Activity Monitor counts it (total memory less app, wired and compressed memory). charm peaks at 34–38 GB; close other programs if the row fails.
- **At least 6 GiB free** on the workspace's disk (a finished head takes about 2 GiB).
- **No spaces** in the paths of the workspace or the runtime: charm cannot handle them.

A service started in cache-only mode cannot build personal heads.

**Building a head.**

1. Enter a name and click **New personal head**. The name (1–80 characters) is only shown in this workspace; you can rename the head at any time.
2. Choose the **T1** file (required) and, if you have one, the **T2** file. Each is a single `.nii` or `.nii.gz` file of at most 1 GiB: a 3-D image, 64–1024 voxels along each axis, voxel sizes 0.3–2.0 mm, at least 100 mm along each axis (the whole head), spatial units in millimetres. Convert `.hdr/.img` pairs to one `.nii.gz` file first. The card shows each stored scan's name, dimensions, voxel size and data type; scans can be replaced, and the T2 removed, until the build starts.
3. Click **Start the build**. The stages are **Checking the scans**, **charm segmentation and mesh** (about 35 min), **Head package** (3–4 min), **Scalp-node table** (about 3–5 min) and **Verification**: about 40–50 min in all (since version 0.3.0 the table is computed once per cortical source; it took 15–25 min before). The card shows the stage, the step (during the table, **solving sources n/4352**), the percentage and the elapsed time, and refreshes every 2 seconds while a build runs.

- **The scan check** applies charm's own header rule. A qform and sform that differ only by rounding are accepted and the build uses `--forceqform` (the ready head says so); a `qform_code` of 0 or a larger difference returns the head to its draft with a message, so that you can fix the header in imaging software and upload the scan again.
- **One build at a time**: one per workspace and one per computer, across workspaces. Evaluations and searches keep running beside it.
- **Cancel the build** stops it within about 20 seconds. A failed or cancelled build keeps its files and shows **Resume the build**. A failure shows its stage, its message and, on request, the end of the English log. charm's finished work is reused where it can be (an interrupted segmentation reruns charm, about 35 min); the table starts again. If the service stops during a build, the head is marked failed (cancelled, if you had cancelled it) and is not restarted on its own; resume it when you are ready.

**A ready head** shows its placeable scalp vertices, the largest source fallback, the reference layout's minimum spacing, its head circumference and cephalic index, and the disk it takes. It cannot be changed: to rebuild it, delete it and create a new one.

- **Evaluate the current layout on this head** scores the study layout prepared above (8 to 64 electrodes, at its minimum spacing) on the personal head and, beside it, on Ernie's cross-head package `ernie_xh`, under the conditions the nearest-heads panel uses (independent noise, default conductivities, seed 42, displacement radius 6 mm).
- In a **`heads`** study the ready personal heads follow the packaged heads in each case's head list, named by their label and tagged *personal head*. A personal head can only be used in the workspace that built it.
- Names are for display only. Requests, study exports and result records name a personal head by its id (`personal-` and 12 hexadecimal digits), never by its name.

**Privacy.** The scans, charm's output and the scalp mesh identify a face. They stay in `<workspace>/heads/<id>/` and never leave this computer. The result library keeps only an evaluation's scores and the head's id: no name, file name, path or image.

**Deleting** a head removes it and all its files: the scan copies, charm's output, the head package and the scalp-node table. This cannot be undone. Your original scan files elsewhere are untouched, and evaluation records already in the result library are kept. A running build must be cancelled first. A workspace keeps at most 20 personal heads.

## 8. Simulating cortical signals (`Analysis → Signal Simulation`, `/reception`)

Signal Simulation lets you see how a candidate layout actually records time-domain brain activity and spatial scalp potentials compared to `standard64`:

1. **Select a compatible layout**: Signal simulation takes a layout of 8 to 64 electrodes searched under the default independent-noise protocol without a data prior, or a coordinate evaluation under the default protocol (no noise model, conductivity scenario or other head). *(Layouts optimized specifically under spatially correlated noise or custom data priors display an explicit protocol explanation instead of a simulation link so noise assumptions are never mixed silently.)* A layout of K < 64 electrodes is received on its own K channels with its own average reference and reconstructed onto the same 64 standard positions as a 64-electrode layout; its channels carry the names its layout page shows (its saved names when you open it from the layout page or the layout list with them, otherwise the nearest 10-05 labels). Edited layouts are not simulated.
2. **Choose source mode**:
   - **Multi-source regional activity (`v1`)**: Available in **all** installations (both Conda package and source checkout, needing only `base`). Simulates distributed cortical activity in a chosen region (`frontal`, `temporal`, `parietal`, `occipital`, etc.) with selectable waveforms (`burst`, `oscillation`, `erp`) and artifact scaling.
   - **Single-source cortical dipole (`v2`, `dk40-six-roi-v1`)**: Selects a specific cortical source index (`0..255` frozen test sources) for high-resolution single-dipole forward comparison. Computing a *new* `v2` job requires a source checkout with SimNIBS; stored `v2` records and project deliveries open and play back in every installation.
3. **Interactive waveform & 3D potential playback**:
   - Press **Play time marker** (or drag the **Waveform observation time** slider) to animate scalp potentials simultaneously across both 3D heads (**Reference 64** on the left, **Candidate layout** on the right).
   - Switch **Inspect electrode** channel selectors to compare single-channel traces and SNR, and click **Export scenario JSON** to save the complete time-series and metadata payload (for a layout of fewer than 64 electrodes, with its channels' `electrode_names`).

## 9. Using recorded EEG: priors and channel subsets

If you have real experimental recordings (`EDF` / `EDF+C`, `BDF`, BrainVision `.vhdr`, or EEGLAB `.set`), EEGLayoutLab can tailor layout search and channel pruning to your paradigm without uploading raw data anywhere:

### Step 1 — Summarize recordings locally (`eeg-summary`)

```sh
eeglayoutlab eeg-summary /path/to/recordings/*.edf \
  --band 1,40 --epoch 2 --label "resting-alpha" \
  --out-dir ./summaries
```

Each recording stays untouched on disk; `eeg-summary` writes a compact `<stem>.summary.json` (`eeg-covariance-summary/1`) recording channel labels, bandpass covariance, and the input files' byte counts and SHA-256 hashes.

### Step 2A — Fit a regional cortical prior (`prior`) for layout design

```sh
eeglayoutlab prior ./summaries --out ./empirical-prior.json
```

This fits 7-region cortical gain weights and sensor noise parameters with leave-one-out cross-validation printed to Terminal. Load `empirical-prior.json` on **Region Design (`/design`)** or **Coordinate Import (`/coordinates`)** (or pass `--data-prior ./empirical-prior.json` on the CLI) to optimize layouts specifically for your empirical signal distribution.

### Step 2B — Select optimal `K`-channel subsets (`Analysis → Channel Subsets` or `channels`)

Open **Analysis → Channel Subsets (`/channels`)** in the browser and drop your `.summary.json` files—or click **Load example summaries** to explore a built-in synthetic 32-channel 10-05 dataset right away (computation runs 100% client-side in the browser)—or run on the command line with held-out test recordings and an SVG error plot:

```sh
eeglayoutlab channels ./train-summaries \
  --test ./test-summaries \
  --prior ./empirical-prior.json \
  --counts 8,16,24,32 \
  --draws 200 --seed 1 \
  --out ./subset-report.json \
  --figure ./subset-curve.svg
```

Both interfaces compare **Greedy Schur/ridge subset selection** against standard **10-20 subsets** and **200 Monte Carlo random subsets**, reporting training and held-out reconstruction error at each channel count `K`.

## 10. Research projects and reproducible deliveries (`/projects` & `/deliveries`)

Use **Workspace → Research Projects (`/projects`)** to curate paper figures, supplementary tables, and collaborator handoffs:

1. **Create a workspace project**: Give the project a title and descriptive author/owner label (stored as plain files under `<workspace>/projects/<uuid>/`; no passwords or access keys are needed).
2. **Attach immutable snapshots**: Save key layouts, 63/32-channel edited copies, and completed signal simulations into the project, write structured Markdown notes, and lock your comparison reference/candidate pair and scenario reference line `τ` (or custom reference bounds). Snapshots copy and checksum the underlying scientific JSON so they remain intact even if the computation queue ages out or environments change.
3. **Export a Project Delivery Package**: Click **Download project delivery package**. The resulting `.json` bundle (`eeg-research-delivery/1`) embeds every archived scientific payload, SHA-256 checksums, readable summary, comparison thresholds, and model/runtime provenance (referencing multi-GB head meshes cleanly by manifest digest).
4. **Inspect offline anywhere (`/deliveries`)**: Send the delivery `.json` file to any advisor, reviewer, or co-author. They can open it on `/deliveries` in their local installation—or even on the zero-install online showcase at `eeglayout.org/deliveries`—to inspect 3D layouts, metrics, and signal waveforms in the browser without needing your workspace or database.

*(Migrating from an older pre-Phase-2 Node server? Stop the Node server and run `eeglayoutlab workspace import-legacy ~/eeglayoutlab-workspace --dry-run`, then repeat without `--dry-run` to copy projects, studies, and signal receipts byte for byte.)*

## 11. Command-line automation quick reference

Every scientific operation can be scripted headlessly without Node.js or a browser (full option details in [Command line](command-line.md); in a source checkout prefix `eeglayoutlab` with `.venv/bin/`). When a scientific run rejects a request, the command reports the validation message, writes `<name>.error.json` and exits with status 1.

| Subcommand | Purpose | Typical example |
| --- | --- | --- |
| `quickstart` | Install/link model data (if missing) & open browser workspace | `eeglayoutlab quickstart --base-only` |
| `doctor` | Inspect installation health (`--smoke` runs real calc check) | `eeglayoutlab doctor --smoke` |
| `serve` | Launch local web service (`--no-browser`, `--cache-only`) | `eeglayoutlab serve ~/my-workspace --no-browser` |
| `workspace` | Copy legacy Node-host projects, studies & signal receipts into a workspace | `eeglayoutlab workspace import-legacy ~/my-workspace --dry-run` |
| `data` | Manage model data packages (`list`, `install`, `verify`, `compose`, `remove`, `build`) | `eeglayoutlab data install scalp-node-table --from /path/to/model-mirror --compose` |
| `design` | Convert 10-05, BIDS (native/MNI/landmarks), `.elc`, `.sfp`, CSV, or a search run (8–63 channels, or 64 balanced) into `DESIGN.json` | `eeglayoutlab design cap64.elc --regions 4 --out cap64.json` |
| `export` | Export `DESIGN.json` or any `8–64` channel search `.result.json` to `bids`, `mni`, `mne` (`.elc`), `eeglab` (`.sfp`), or 2D `svg` | `eeglayoutlab export search.result.json --format svg --out-dir figs/` |
| `search` | Run regional radius search from JSON request(s) or inline `--regions`/`--radius`/`--mode` flags | `eeglayoutlab search --regions 2 --radius 30 --mode preset --masks AL,AR --electrodes 24 --out-dir runs/` |
| `evaluate` | Evaluate or perturb `DESIGN.json` / request JSONs | `eeglayoutlab evaluate --design cap64.json --radius 6 --seed 42 --out-dir runs/` |
| `study` | Execute multi-case `noise_seeds`, `grid_displacements`, or `heads` batch | `eeglayoutlab study cross_head_study.json --out-dir study_out/` |
| `pareto` | Compute multi-objective Pareto ranks across `.result.json` files | `eeglayoutlab pareto runs/*.result.json --out pareto.json` |
| `eeg-summary` | Compute privacy-preserving band covariance summaries from raw EEG | `eeglayoutlab eeg-summary sub-*.vhdr --band 8,13 --out-dir cov/` |
| `prior` | Fit regional cortical source & noise prior from covariance summaries | `eeglayoutlab prior cov/ --out alpha-prior.json` |
| `channels` | Compare greedy vs 10-20 vs random `K`-channel subsets (+ SVG plot) | `eeglayoutlab channels cov/ --counts 8,16,32 --out sub.json --figure sub.svg` |
| `examples run` | Reproduce the four examples against `examples/expected.json`; `--skip-cross-head` runs 1, 2 and 4 | `eeglayoutlab examples run --skip-cross-head` |

To run Example 3, follow the [full replay instructions](reproduce-softwarex.md) and run `eeglayoutlab examples run` without the skip flag. It scores the same layout from Example 2 on eleven heads (Ernie and ten IXI heads), using seed 42 and a 6 mm displacement radius for each case. Check for eleven completed cases in `03-cross-head/study.json` in the output directory.

### End-to-end CLI recipe (from 10-05 labels to evaluation, Pareto table, and MNE/SVG export)

```sh
# 1. Build a validated 64-channel design from standard 10-05 electrode names
eeglayoutlab design examples/01-standard64/standard64-labels.tsv \
  --name "standard64" --out /tmp/standard64.json

# 2. Evaluate nominal Ernie metrics and cross-session robustness (dropout, impedance, re-placement)
eeglayoutlab evaluate --design /tmp/standard64.json \
  --radius 6 --seed 42 --robustness standard/1 --out-dir /tmp/eval-out

# 3. Export MNE (.elc), MNI BIDS, and a publication-ready 2D scalp layout SVG
eeglayoutlab export /tmp/standard64.json --format mne --out-dir /tmp/exports
eeglayoutlab export /tmp/standard64.json --format mni --out-dir /tmp/exports/mni
eeglayoutlab export /tmp/standard64.json --format svg --labels yes --out-dir /tmp/exports
```

### 8-electrode CLI recipe (example 4)

```sh
# 1. Search an 8-electrode layout in the two ear regions (AL + AR) at 35 mm
eeglayoutlab search examples/04-eight-channel/search.json --out-dir /tmp/k8

# 2. Turn the search run into a design and write its BIDS files
eeglayoutlab design /tmp/k8/search.result.json --name "compact 8 electrodes 35 mm" --out /tmp/k8/design.json
eeglayoutlab export /tmp/k8/design.json --format bids --out-dir /tmp/k8/files

# 3. Evaluate it with session robustness for 8–63 electrodes
eeglayoutlab evaluate --design /tmp/k8/design.json --radius 6 --seed 42 --robustness standard/2 --out-dir /tmp/k8
```

`standard/2` removes 1 and 2 of the 8 electrodes at random (8 and 16 of the reference's 64) and lists every single removal in `/tmp/k8/request.result.json`.

## 12. Frequently asked questions (FAQ)

- **Why do request keys (`job.key`) differ between my Mac and my Linux workstation when scores match?**
  Scientific cache keys intentionally hash the exact worker Python path and numerical package metadata (`numpy`, `scipy`, `cortech`, `numba`) so caches from one runtime never silently contaminate another. Since version 0.3.0 the keys also carry the interpreter's fingerprint (machine, operating system, Python, NumPy and SciPy versions) on macOS, as they already did on Linux and Windows, so updating Python, NumPy or SciPy computes a stored request once more. Across machines and platforms, compare **numerical scores** (which agree to roughly `1e-14` between macOS arm64 and Linux x86_64 and are tested within `1e-6` in `examples/expected.json`), not raw cache keys.
- **Why does moving the scenario reference line `τ` slider not start a computation?**
  `τ` (carried in URLs as `?ar=...` for backward compatibility) is a scenario reference ruler compared against already-computed retention ratios (`R_field`, `R_sens`, `R_loc`), letting you switch between light-wearable (`35%`), targeted-ROI (`60%`), or whole-brain (`85%`) reference scales instantaneously.
- **Why is the "Simulate Signals" button hidden on a layout searched under spatially correlated noise?**
  The signal simulation workspace models independent channel noise; EEGLayoutLab blocks silent cross-protocol handoffs when a layout was optimized under spatially correlated noise (`spatial_*`) or a non-default empirical prior, displaying a clear explanation on the layout card.
- **Can I use EEGLayoutLab results and figures in academic papers or commercial R&D?**
  Original EEGLayoutLab source code and documentation are licensed under [GPL-3.0-only](../LICENSE). Note that the **Ernie anatomical meshes, MNI mappings, and Ernie-derived display/model files** derive from the SimNIBS v4.1 example dataset and remain under **CC BY-NC 4.0** (non-commercial use with attribution; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) and [`CITATION.cff`](../CITATION.cff)).
