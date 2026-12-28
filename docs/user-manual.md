# User Manual

Where you place EEG sensors on the head dramatically changes which brain signals you pick up. **EEGLayoutLab** lets you test 8–64 channel layouts on a 3D simulated head before building any hardware—showing how much brain signal you keep, where blind spots appear, how accurately sources localize, what the simulated waves look like, and how a layout fits different head sizes.

Whether you are a student exploring EEG for the first time or a hardware engineer designing a headband, follow the steps below to start experimenting right away.

[Installation Manual](installation.md) · [Command-Line Reference](command-line.md) · [Python API](python-api.md) · [Model & Metrics](model-and-metrics.md) · [Stability and versions](stability.md)

**Want a quick hands-on tour?** Jump straight to the [8-channel around-ear walkthrough](#8-channel-around-ear-walkthrough) to finish a full "design → compare → save" loop in 10 minutes.

## 1. Overview and end-to-end research workflow

A hospital 64-channel EEG cap covers the whole head, but it is too bulky for everyday wear. Headbands, forehead patches, and around-ear (ear-EEG) devices use far fewer sensors and focus on capturing the best possible signal from a target brain area.

EEGLayoutLab simulates layouts on 3D finite-element head models (SimNIBS **Ernie** by default, plus 11 other adult heads) and scales every score against a standard whole-head 64-channel cap (`standard64` = `100%`) under the same conditions—so you can immediately see what percentage of a full cap your compact layout retains.

![End-to-end six-stage research workflow map from layout creation and coordinate import to stress-testing, signal simulation, and offline project deliveries](images/research-workflow-map.svg)

The browser and command line run the exact same calculation engine: the web app saves results into your local library, while CLI commands write directly to the files you choose. A typical exploration follows six steps:

1. **Design, Personalize, or Import (`/design`, `/coordinates`)**: Pick where sensors can sit and how many you want (`8–64`), then let the app search for the best positions—or import your own coordinates and scale them to an individual head from tape measurements or photos.
2. **Refine or Select Subsets (`/electrodes`, `/channels`)**: Turn off individual sensors to see how much the score drops, move sensors to nearby spots, or pick the best `K` channels from recorded EEG summaries.
3. **Compare & Rank (`/library`, `/decision`)**: Use Pareto ranking to filter out obvious losers, then place two favorite layouts side by side to compare scores and plots.
4. **Stress-Test & Size Hardware (`/coordinates`, `/robustness`)**: Test what happens when a cap shifts, sensors drop out, or you move the layout onto 11 different heads—and compute adult `S / M / L` spring-plunger strokes for physical enclosures.
5. **Simulate Signals (`/reception`)**: Activate a brain region, hit play, and watch simulated scalp voltages animate across two 3D heads side by side.
6. **Archive & Share (`/projects`, `/deliveries`)**: Bundle your results into a single `.json` delivery file that anyone can open offline in their browser.

## 2. Interface tour, top-bar navigation, and workspace sessions

Start the app with `eeglayoutlab quickstart` (or `.venv/bin/eeglayoutlab quickstart --base-only` in a source checkout; see the [Installation Manual](installation.md)). Your browser opens automatically.

![Annotated Workspace home screen showing the five top-bar areas, connected task queue badge, language and theme switcher, and starting workflow cards](images/workspace-first-launch.svg)

**Your first 3 minutes in the app:**
1. Check the upper-right corner: a **green dot + `0`** confirms the browser is connected to your local compute service. Next to it, you can switch between **English / 简体中文** and light/dark themes anytime.
2. Click **Findings → Total-Area Study**, then click **View layout & metrics** on any row. Drag the 3D head to spin it and scroll to zoom in—this shows what a finished layout and its scores look like.
3. Return to **Workspace** and pick any starting card to run your own experiment.

### Top-bar areas and routes

| Top-bar area | Sub-pages & routes | What you do here |
| --- | --- | --- |
| **Workspace** | Home (`/`) · Research Projects (`/projects`) · Delivery Reader (`/deliveries`) | Check data readiness and running tasks, manage saved projects, and open delivery files |
| **Layout** | Layout List (`/library`) · Layout Detail (`/layout`) · Region Design (`/design`) · Coordinate Import (`/coordinates`) · Electrode Editor (`/electrodes`) | Search saved layouts, inspect 3D geometry, generate new layouts, import coordinates/photos, or tweak single channels |
| **Analysis** | Compare Layouts (`/decision`) · Robustness Studies (`/robustness`) · Signal Simulation (`/reception`) · Channel Subsets (`/channels`) | Compare two schemes, run multi-head/jitter batches and S/M/L sizing, watch brain-wave animations, or pick channel subsets |
| **Findings** | Total-Area Study (`/findings`) · Historical Batches (`/results`, `/pilot-results`) | Explore the built-in 30-condition area-budget study (`strict_area`) and earlier batches |
| **Documentation** | User Guide (`/guide`) · Models & Methods (`/method`) · Full Site (`/docs/`) | Look up terms, formulas, and full guides |

### Global controls that never trigger recomputation

- **Scenario Reference Line (`τ`) slider**: A target ruler with three presets—**Light Wearable (`35%`)**, **Targeted ROI (`60%`)**, and **Whole-Brain Dense (`85%`)**. Dragging it only updates which scores sit above or below the line—it **never starts a new calculation**.
- **Language (`English` / `简体中文`) & theme toggle**: Translates labels and exported Markdown reports without altering numerical scores or cache keys.
- **Tasks / Queue badge**: To prevent memory overload, at most two calculations run at a time per installation: one search, and one evaluation, edit or signal simulation, the second only when there is memory for both ([hardware](installation.md#hardware-memory-disk-and-processors)). A personal-head build (source installation) runs beside them. Extra submissions queue automatically in `<workspace>/.eeglayoutlab/queue.json`, where you can track progress or cancel anytime.

## 3. Scalp placement regions, scenario simulation profile, and reference line `τ`

To read any chart in the app, you only need two things: **where sensors can go (9 region codes)** and **what the 3 main scores mean** (full math in [Model and metrics](model-and-metrics.md) and [Method details](method-details.md)).

![Visual guide to the nine top-down scalp placement region codes and the three retention metrics relative to whole-head standard64](images/metrics-and-regions-guide.svg)

### Placement domains and anatomical region codes

Regional searches place sensors on `4,847` usable spots on the Ernie scalp (default minimum center-to-center spacing `4 mm`, adjustable from `0.01` to `12 mm` in `0.01 mm` steps):

- **Whole Scalp (`whole_surface`)**: Sensors can sit anywhere on the head—useful as an upper bound.
- **Low-Hair Scalp (`low_hair`)**: Restricts sensors to forehead and around-ear low-hair zones for headbands and patches.
- **Preset Anatomical Regions (`preset`)**: Pick exact zones for each patch (`L` = left, `R` = right, `M` = middle):
  - `FL`, `FM`, `FR`: **Forehead** (left / middle / right)
  - `OL`, `OR`: **Above/beside the eyes** (superolateral periorbital, left / right)
  - `AL`, `AR`: **Around the ear** (expanded peri-auricular, left / right)
  - `PL`, `PR`: **Right behind the ear** (near-postauricular, left / right)

### Core evaluation metrics

All three retention scores use whole-head `standard64` under the same conditions as `100%`:

| Metric label in UI | JSON field | Plain-English meaning |
| --- | --- | --- |
| **Model-based field reconstruction retention (`R_field`)** | `field_relative` | **How well does the layout reconstruct the scalp voltage pattern?** The energy explained by the layout divided by the energy explained by `standard64` under the same simulation conditions (higher is better) |
| **Sensitivity Lower-Tail Retention (`R_sens`)** | `sensitivity_tail` | **Are there blind spots?** Focuses on the weakest **10% of the cortex** (usually farthest or deepest from your patches) to show how much signal amplitude remains (higher is better) |
| **Source Localization Retention (`R_loc`)** | `localization_relative` | **How well can you pinpoint brain sources?** Out-of-sample localization score across `256` test sources relative to `standard64` (higher is better) |
| **Median / P90 Localization Error (`mm`)** | `median_mm`, `p90_mm` | Localization error in millimetres: typical (median) and worst-10% (P90) (**lower is better**; compare with `reference_median_mm` / `reference_p90_mm`) |
| **Union Patch Area (`cm²`)** | `union_area_cm2` | Total scalp surface area covered by your patches |

Suppose an 8-channel around-ear layout scores `R_field = 63%`, `R_sens = 19%`, `R_loc = 20%`. Its explained field energy, amplitude metric for the weakest 10% of sources and localization utility are 63%, 19% and 20% of their respective `standard64` values under the same simulation conditions. Measure task decoding accuracy separately on labeled EEG recordings.

**How `R_field` is calculated:** Both layouts apply their own LMMSE estimator to reconstruct the clean `standard64` field (default noise calibrated to 20 dB SNR at `standard64`). If your layout explains 72% of target energy and `standard64` explains 80%, `R_field = 72% / 80% = 90%`. Always inspect the two absolute explained-energy values alongside the ratio.

**Using reference line `τ`:** Under **Joint (`τ`)** mode, the app highlights the bottleneck `G = min(R_field, R_sens, R_loc)` against `τ`. If you only care about certain metrics (say `R_field >= 65%` and `P90 <= 25 mm`), switch to **Custom** mode in **Compare Layouts (`/decision`)**.

## 4. Exploring Findings, the Layout List, and the 3D Head Viewer

### Findings (`/findings`)

Open **Findings → Total-Area Study** to inspect the built-in 30-condition area-budget study (`40–240 cm²`, `1–6` patches, whole-scalp vs. low-hair). Click **View layout & metrics** on any row to slide open a 3D head and score breakdown without leaving the table.

### Layout List (`/library`) and Layout Page (`/layout`)

1. **Filter and shortlist (`/library`)**:
   - Filter by **Protocol**, **Region count**, **Electrode count**, or keywords (`AL`, `ear`, `forehead`, or custom names).
   - Turn on **Pareto dominance** to highlight **Rank 1** layouts—the "no obvious losers" frontier where you cannot improve one objective without trading off another. Because **Electrodes** (fewer is better) is an objective, one chart can compare 8-, 16-, 32-, and 64-channel designs together.
   - **Multi-seed merging:** Searches differing only by seed collapse into one point (mean + min–max whiskers) with links to each seed (**Search seed 0**, **Search seed 1**, …).
   - **Standard 64 reference:** With **Show the standard 64 reference** checked (default), dashed lines mark `100%` and `64` electrodes with a hollow diamond at their intersection.
   - **Session-robustness note:** **1/8 dropped (rounded up)** works for every `K`, while **4 electrodes dropped** applies only to `64`, `25–32`, and `13–16` channel records.
2. **Inspect one layout in 3D (click `View layout` to open `/layout`)**:
   - **3D Head Stage**: Drag to orbit, scroll to zoom, toggle candidate electrodes vs. `standard64`, and turn cortical ROI overlays on or off.
   - **Give it a memorable name**: Rename any layout locally (saved in `<workspace>/annotations/record-labels/` without changing cache keys); cognitive preset runs automatically carry their preset badge.
   - **All evaluations in one place**: Every evaluation of those exact coordinates (nominal Ernie first, then correlated noise, skull conductivity, and other heads) is grouped on one page with quick buttons for **Compare**, **Edit Electrodes**, **Simulate Signals**, and **Create Robustness Study**.

## 5. Designing regional layouts (`Layout → Region Design`)

Open **Layout → Region Design (`/design`)** and work down the form in four steps:

1. **Pick patch count, location, and channel split**:
   - **Regions (`1, 2, 3, 4, or 6`)**: Start with `2` if you are experimenting.
   - **Placement domain**: Pick **Whole Scalp**, **Low-Hair**, or **Preset Masks** (e.g., `AL` + `AR` for one patch around each ear).
   - **Quota**: **Equal split per region** (default; e.g., 4 + 4 for 8 channels) or **Adaptive cross-region quota** (`R >= 2`, keeping ≥ 4 anchors per patch while letting the solver allocate the rest).
2. **Set patch radius, channel count, spacing, and seed**:
   - **Max radius per region (`15–80 mm`, step `5 mm`)**: Controls patch size; `30–35 mm` is a good starting point.
   - **Objective**: **Lower-tail minimax** (default, balances overall field and blind spots) or **Subspace-info composite**.
   - **Electrode count `K`**: Pick from **`8, 12, 16, 24, 32, 48, or 64`** (a new design starts at `48`; try `8` or `16` for wearables). Under tight radii, 24/32 channels can rival 64 on localization, though localization varies across seeds (`40.0–44.1%` for `24` channels at `45 mm` over seeds `0–2`), so check multiple seeds ([Validation scope](validation.md#layouts-of-8-to-64-electrodes-plan-0005)).
   - **Electrode diameter & edge gap**: Enter your physical sensor diameter and desired gap; the search keeps every pair of electrode centres at least their sum apart, to `0.01 mm` (up to `12 mm`, or click **Spacing 8 / 10 / 12 mm** presets; blank defaults to `4 mm`). Where a capacity estimate has been precomputed for the spacing, the page displays each region's capacity before running—if you ask for more electrodes than fit, **Start search** disables with the reason (increase radius, lower `K`, or reduce spacing). Chosen spacing sticks to the record (`… · Minimum spacing 10 mm`) and carries into edits, evaluations, and studies.
   - **Search seed (`0–9`, default `0`)**: Sets the random start and localization noise stream (`&seed=2`); use a sweep below to run several seeds automatically.
3. **(Optional) Add a noise model or brain-function prior**:
   - Keep independent noise (`iid`) for a first run, or switch to `spatial_10/20/40` to model crosstalk between nearby sensors.
   - To prioritize specific brain networks (vision, motor imagery, frontal focus, sleep), expand the cognitive/fMRI prior panel below.
4. **Run and inspect**:
   - If the exact setup is already cached, click **Load saved result** to open it instantly; otherwise click **Start search** and wait a few seconds for the 3D head to update and save to your library.
   - **Time limit (s)** (under **Compute automatically after changes**, `30–900 s`, default `135 s`, browser-local) is only a safety net—searches stop at a fixed work budget so results are machine-independent. If a slow run hits the limit first, it displays as unsaved (no library/comparison links); raise the limit and re-run. Empty or out-of-range drafts disable submit/sweep buttons.
   - Copy the `?draft=1&...` URL anytime to share parameter drafts without triggering jobs.

### Cognitive scenario presets and fMRI cortical priors

![Seven-ROI gain profiles for the four cognitive scenario presets and the closed-form MNI152 / 3D NIfTI projection pipeline into eeg-data-prior/1](images/fmri-scenario-prior-pipeline.svg)

By default, every brain region is weighted equally. In **Region Design (`/design`)** and **Coordinate Import (`/coordinates`)**, you can focus the layout on specific cortical networks ([math details](model-and-metrics.md#cognitive-scenario-presets-and-fmri-priors)) in three ways:

- **Easiest — one-click cognitive presets**: Click **Steady-state visual SSVEP (occipital)**, **Motor imagery & SMR (sensorimotor)**, **Prefrontal working memory & attention**, or **Bilateral auditory & ear-EEG sleep** to update the 7-region bar chart immediately, then run your search.
- **From a paper — MNI152 peak table**: Paste CSV/TSV/JSON or space-separated `([label,] x, y, z[, stat, fwhm_mm])` lines (defaults `|stat| = 5.0`, `FWHM = 20 mm`, range `1 < FWHM <= 120 mm`) and click **Project peaks to cortical prior**.
- **From a 3D brain map — NIfTI-1 (`.nii` / `.nii.gz`)**: Drop a 3D `t` or `Z` volume (≤ `64 MiB` compressed, ≤ `128 MiB` decompressed; 4D rejected)—or click **Load synthetic fMRI demo** to try it without a file—then drag the **`|t|` threshold** slider to see region gains update live after `300 ms`.
- **Reuse on the CLI**: Click **Export prior JSON** to save `eeg-data-prior/1` (`origin: "scenario_or_fmri"`) for `eeglayoutlab search/evaluate --data-prior`.

### Recommend a layout (`/design`)

In **Region Design**, set the placement area, radius cap per region, and minimum electrode spacing, then open **Recommend a layout**. For example, choose two patches on `AL` and `AR` for bilateral ear placement and set the electrode limit for the device. If you leave the patch positions open, choose **Whole Scalp** or **Low-Hair** for the search to place them. A run uses the quota, noise, and geometry settings on the form.

- **One head.** The run tries the available counts up to your limit, using two field-retention search seeds per count by default or three with the extended budget. With amplitude or localization requirements, it also makes one search per count under the selected composite or default lower-tail minimax objective. It then scores every fixed layout with localization noise seed `42`. With performance requirements, the result names the tested layout with the fewest electrodes that meets all of them. It also names the layout with the highest field retention. The table shows the counts tested and the status of each search.
- **Shared layout.** Choose at least two ready head models for selection. A joint search places one common layout and checks the full minimum spacing on the template and every selection head. It re-evaluates the fixed coordinates using each head’s standard 64 reference and ranks by lowest field retention across the selection heads. When you set performance requirements, a recommendation must meet them on every selection head. The chosen layout is then evaluated on any held-out heads. With fewer than two heads installed, the page says how many are and shows the command that installs each missing head package; without the base model data, **Start recommendation** stays disabled until it is installed.
- **Explore spacing and electrode counts together.** Minimum spacing defaults to `4 mm` and accepts decimals. In the advanced settings, select several spacings and electrode counts. The table shows the status of each combination, its actual minimum spacing, and the lowest field retention across the selection heads. For example, compare `32`, `48`, and `64` electrodes at `4`, `4.5`, and `5 mm`. Fixed-coordinate evaluation at 64 electrodes requires balanced quotas. The table distinguishes a search that finds no layout within budget, missing results, and scores below a requested threshold.

Keep the page open during a run. Stopping or leaving the page ends further submissions. An already submitted task can finish, and a repeat run can reuse eligible results.

**Comparing electrode counts on one head**

With performance requirements, the table compares the highest model-based field reconstruction retention among layouts that meet every requirement at each count. It also shows the highest score across all candidates and whether that layout meets the requirements. Without performance requirements, it compares the highest scores among layouts that pass the geometry checks.

The table reports differences in percentage points using unrounded scores. It identifies the nearest lower count with a comparable result from the same run, skipping incomplete counts and counts with no eligible layout. Each difference compares two complete layouts.

**Synthetic example.** A 32-electrode layout retains 72% with a median localization error of 15 mm. Two 48-electrode layouts score 80% at 25 mm (A) and 75% at 15 mm (B). With a median error limit of 20 mm, A exceeds the limit and B qualifies. B improves on the 32-electrode layout by **3.00 percentage points**. With the same candidates and no performance requirements, the table compares A with the 32-electrode layout, a difference of **+8.00 percentage points**.

### Layout sweeps (bottom of `/design`)

To compare multiple settings at once (e.g., `8` vs. `16` channels × `25` vs. `35 mm` radius × 3 seeds) without clicking repeatedly, scroll to the bottom of `/design`:

1. Click **New sweep from the current settings** to inherit your current noise model, quota, objective, and spacing.
2. Add values along `K`, radius, region set, and data prior, and choose **Search seeds** (**3 (seeds 0–2)** default, or **1 (seed 0)**; max `500` combinations; `AR + AL` deduplicates with `AL + AR`).
3. Check the preview table (cached hits, invalid items, and over-capacity items are flagged before starting), then click **Start sweep**.
4. Sweeps run one combination at a time, auto-resume after service restarts, and can be cancelled anytime (deleting a sweep keeps its saved layouts).
5. **Reading results:** Multi-seed rows show mean + min–max range with links to each seed; toggle **List each seed** for one row per run, and click numeric headers to sort by mean. No row is crowned "best" because seed-to-seed localization variation often rivals adjacent radii. Reload or share `&sweep=<id>` anytime.

### Search on another head (`/design`)

Switch **Head model** from **Ernie template head** to an installed head package (`ernie_xh` or IXI) or a ready personal MRI head (*Python service only*) to optimize directly on that anatomy:

- **How it works:** Ernie's candidates map onto the target head and are scored with its own lead fields and mapped `standard64` (~8–15 s; saved in Ernie coordinates so all views and exports work normally).
- **Candidate screen:** Points > `10 mm` from the target scalp, on inadmissible vertices, or closer than `0.75×` spacing in ear regions are dropped; if any region keeps fewer candidates than needed or < `80%` of its Ernie pool, the search refuses cleanly.
- **Fair comparison:** Compare against a search on `ernie_xh` (same cross-head protocol). Data priors, sweeps, electrode editing, and signal simulation apply to Ernie only. Saved with head in the title (`&head=ixi002`) and anonymous ID for personal heads.

## 6. Importing custom coordinates and editing electrodes

![Coordinate import, landmark ICP registration, scalp-node-table evaluation, export formats, and recorded EEG prior/subset pipelines](images/coordinate-and-eeg-pipeline.svg)

### Coordinate Import (`Layout → Coordinate Import`, `/coordinates`)

![Camera-invariant front and side head-photo landmark calibration, dome-preserving three-axis geometric fit, and three nearest validation heads](images/head-fit-and-photo-calibration.svg)

Score any existing cap, CAD layout, or digitized coordinates on Ernie (needs `scalp-node-table` or SimNIBS; see [Coordinate file interface](coordinate-file-interface.md)):

1. **Upload coordinates** (five formats supported in browser and `eeglayoutlab design`):
   - **10-05 label list (`.tsv` / `.csv` / `.txt`)** — *easiest for beginners*: just list 8–64 standard names (`Fp1`, `Fp2`, `C3`, `C4`, `O1`, `O2`, etc.; `T3/T4/T5/T6` map to `T7/T8/P7/P8`), optional region column.
   - **BIDS pair (`*_electrodes.tsv` + `*_coordsystem.json`)**: Ernie native (`ernie_native_mm`), MNI templates, or digitized head frames with `NAS`/`LPA`/`RPA` landmarks (500-step similarity ICP).
   - **MNE (`.elc`)** or **EEGLAB (`.sfp`)** with units (`mm`, `cm`, `m`).
   - **Design JSON (`eeg-electrode-design/1`)**, layout CSV, or reproducibility bundle.
   - **A format plugin** ([plugins](plugins.md)): when an enabled coordinate-format plugin can read, a card of its own offers it by explicit choice (a file's suffix only suggests one). The design records the plugin, its options and each file's SHA-256.
2. **Pick options and evaluate**: Choose **Evaluate** or **Position-offset perturbation** (default `6 mm`, seed `42`), optional noise model, skull conductivity (`skull_x0.5` / `skull_x2`), or cross-session robustness (`standard/1` for 64, `standard/2` for 8–63). Check per-electrode projection distances afterward (Ernie ≤ `2 mm`; cross-head ≤ `10 mm` and ≥ `75%` spacing). Custom names stay in `<workspace>/annotations/electrode-names/`. Enabled noise-model and metric [plugins](plugins.md) are listed after the built-in noise models (marked *localization only*) and as plugin metrics, each with its own options; they apply to **Evaluate** on Ernie only and exclude a conductivity scenario, robustness and a data prior.
3. **Export**: Download Ernie BIDS, MNI BIDS, MNE `.elc`, EEGLAB `.sfp`, CSV, 2D SVG/PNG figures, or full JSON bundles, or the files of an enabled writer plugin.
4. **Fit a layout to an individual head (bottom panel)**:
   - **Option A (sliders):** Pick any `8–64` channel layout and drag **Circumference** (`50.0–63.5 cm`), **Cephalic Index** (`70–89`), and **Crown Height** (`114–150 mm`) to watch coordinates morph in real time.
   - **Option B (front & side photos):** Upload upright front and side photos, click **7 landmarks** in order (front: left tragus, right tragus, top of head; side: nasion, inion, tragus, top of head), and enter tape circumference (`480–650 mm`). Inverted clicks or solutions outside CI `67–92` / crown `104–152 mm` are rejected; editing sliders clears photo mode.
   - Once spacing checks pass, export `eeg-personalized-montage/1` CSV/JSON for cap or patch prototyping ([math details](model-and-metrics.md#three-axis-geometric-fit)).
   - Click **Scores on the nearest heads** to score the layout on the 3 validation heads closest in size and shape plus `ernie_xh` ([details](model-and-metrics.md#head-measurements-and-nearest-heads)).

### Electrode Editor (`Layout → Electrode Editor`, `/electrodes`)

Try a quick "what if sensor #1 falls off?" experiment on any saved `8–64` channel layout (independent noise, no data prior):

1. Click **Edit Electrodes** on `/layout` (or pick a parent on `/electrodes`).
2. **Uncheck** any electrode to disable it, or click an electrode and reassign it to another spot in the same region (64-channel parents use `E01`–`E64`; smaller parents keep saved or 10-05 names).
3. Click **Evaluate and save copy**. The parent stays untouched while the edited copy gets its own scores and history entry (keeping the parent's minimum spacing and ≤ `K` channels).

## 7. Comparing layouts, robustness studies, and wearable S/M/L hardware sizing

### Side-by-side comparison (`Analysis → Compare Layouts`, `/decision`)

1. Pick **Layout A** and **Layout B** (`8–64` channels) and choose each side's evaluation condition if more than one exists.
2. Pick **Joint (`τ`)** or **Custom** bounds (`R_field`, `R_sens`, `R_loc`, `P90 mm`).
3. Read the deltas and paired 2D plots. Gaps under 1 percentage point in `R_field` or 3 points in `R_loc` are flagged as too small to separate the two layouts ([why](model-and-metrics.md#reading-a-score-difference)). Click **Export comparison report** for a Markdown file.

#### Compare simulation and geometric coverage

Does "looks more evenly spread out" always beat physics-based simulation? Check for yourself:

1. Set a saved Ernie layout as **Layout A**, then click **Rank candidates** in **Simulation and geometry rankings** to pull matching layouts.
2. Compare the two lists: **Simulation** ranks by highest `R_field`; **Geometry** ranks by shortest average 3D distance from each `standard64` spot to its nearest candidate electrode.
3. If the winners differ, click **Compare the two top-ranked layouts** to inspect both winners side by side.

![The simulation and geometry rankings list the same five candidates and choose different winners](images/compare-geometry.en.png)

*Simulation picks the 6-region layout (`R_field = 94.39%`); geometry picks the 4-region layout (`26.32 mm` mean distance).*

### 8-channel around-ear walkthrough

A 10-minute hands-on walkthrough: place 4 electrodes around each ear, test two search objectives, compare them fairly, and save a project package. [Start the local app](installation.md)

#### 1. Search for two layouts with the same limits

1. In **Workspace**, click **View the 8-channel around-ear example** → **Create a layout with these settings** (Ernie, `AL + AR`, 8 channels, 35 mm radius).
2. Open **Advanced settings** and keep 4 electrodes per side, seed `0`, and blank diameter/gap (`4 mm` spacing).
3. Keep **Lower-tail minimax (default)** and click **Compute Layout** for **A**.
4. Change only the objective to **Subspace-info composite** and compute **B** (or load the saved record). With [the search used for Figure 2](reproduce-softwarex.md), the two layouts share five positions.

#### 2. Evaluate the saved positions under the same conditions

1. Open **Analysis → Compare Layouts** and load **A** and **B** into **Design A** and **Design B**.
2. In **Position Displacement Test**, pick A, seed `42`, shift `6 mm`, default noise/conductivity, and click **Evaluate current coordinates**. Repeat for B.
3. Switch both sides to **Evaluated-coordinate layout**.

#### 3. Read the side-by-side plots and scores

The table shows the corrected search at `72eb035`. Compared with the [earlier plots (v1.0.0)](images/bilateral-ear-8-comparison.en.png), A keeps all eight positions and B replaces two near the right ear.

| Evaluation metric | A Default objective | B Composite objective |
| --- | ---: | ---: |
| Region area | 41.78 cm² | 41.78 cm² |
| Minimum center-to-center spacing | 17.44 mm | 27.97 mm |
| Model-based field reconstruction retention | 62.86% | 63.94% |
| Amplitude retention (weakest 10%) | 19.11% | 18.95% |
| Localization utility retention | 20.10% | 19.49% |
| Median localization error | 29.28 mm | 29.36 mm |
| 90th-percentile localization error | 73.67 mm | 68.04 mm |

B gains 1.08 percentage points on `R_field` and has 10.52 mm more clearance between its closest electrodes, calculated before rounding. A gains 0.16 percentage points on lower-tail sensitivity.

#### 4. Save the project and reopen the comparison

1. Open **Workspace → Research Projects → Create or open a project**, enter a name and owner, and click **Create project**.
2. Under **Save a completed result to this project**, save all four records (A/B searches and evaluations).
3. Return to the comparison of the two evaluations, click **Save comparison settings to project**, then reopen the project and click **Open saved comparison** to restore everything.

#### 5. Export files and open them again

- **Coordinates:** Export one CSV per layout and reopen them in **Coordinate Import** to check all 8 names and positions.
- **Report and plots:** Click **Export comparison report** (Markdown), **Export complete JSON**, or **Download SVG**.
- **Project package:** Click **Download project delivery package**, then **Open a local delivery package** to inspect both evaluations offline ([Research projects and deliveries](#10-research-projects-and-reproducible-deliveries-projects--deliveries)).

Plots and scores use the SimNIBS Ernie head ([model source and license](../THIRD_PARTY_NOTICES.md#ernie-head-model-and-derived-data)).

### Multi-case batch studies & wearable S/M/L sizing (`Analysis → Robustness Studies`, `/robustness`)

![Five adult head archetypes, outward normal radial plunger stroke versus tangential drift decomposition, one-size versus three-size S/M/L shell modes, and three-way mount classification bounds](images/hardware-sizing-tolerance-geometry.svg)

This page gives you two tools:

**Tool 1 — Wearable S/M/L Sizing & Plunger Tolerance (instant, runs in browser)**
1. Select any `8–64` channel layout and toggle between **One-size universal** and **Three-size S/M/L** shells.
2. Read the per-channel outward **plunger stroke**, **tangential drift**, and mount type (`rigid_pod`, `spring_plunger`, or `slotted_rail`) across five adult head archetypes.
3. Default bounds (rigid ≤ `3.5/2.5 mm`, plunger ≤ `9/6.5 mm`), S/M/L circumferences (`54.0/57.2/60.5 cm`), and tier factor (`0.34`) are **editable example values**. Open **Hardware parameters** to enter your own specs; `eeg-hardware-sizing-reference/1` exports tag which groups are user values vs. defaults (**Restore example values** resets them).

**Tool 2 — Batch Robustness Studies**
1. Start from **Coordinate Import → Create a robustness study with these coordinates**, a saved layout, or directly on `/robustness`.
2. Choose a protocol:
   - **`noise_seeds`**: Repeat across multiple noise seeds to measure localization spread.
   - **`grid_displacements`**: Shift electrodes tangentially to simulate putting a cap on slightly crooked.
   - **`heads`**: Evaluate across up to 11 packaged heads (`ernie_xh` + 10 `ixi*`; install with `eeglayoutlab data install --examples --from /path/to/model-mirror`, since the ten IXI heads are not published yet and come from a maintainer-supplied mirror) plus ready personal MRI heads.
3. Click **Save draft** → **Start study**. Finished cases archive snapshots under `<workspace>/studies/<id>/snapshots/`; if you stop the service mid-run, click **Resume study** next time.
4. Inspect per-case status and Type-7 quantiles (**Median**, **P10**, **P90**).

### Personal head from MRI (`/robustness`)

Build a head model locally from a subject's T1-weighted MRI (optional T2) for single evaluations or **`heads`** studies.

**Requirements** (checked on the card; click **Check again** to refresh):
- **macOS** + **Rosetta 2** on Apple silicon (`softwareupdate --install-rosetta --agree-to-license`) + **SimNIBS 4.6.0 runtime** (`python3 scripts/setup_local.py` in a [source installation](source-installation.md); the application installed with one command or Conda has none).
- **Ernie's MNI transforms**: full `m2m_ernie` from SimNIBS example dataset v4.1 (~1.1 GB) at `data/external/simnibs4_examples/m2m_ernie` (`toMNI/Conform2MNI_nonl.nii.gz`).
- **≥ 48 GiB available memory** (Activity Monitor definition; `charm` peaks at 34–38 GB) and **≥ 6 GiB free disk** (~2 GiB final size).
- **No spaces** in workspace or runtime paths, and not in `--cache-only` mode.

**3 steps to build:**
1. Enter a workspace name (1–80 chars) and click **New personal head**.
2. Upload **T1** (required) and optional **T2** as single `.nii` or `.nii.gz` files (≤ 1 GiB; 3D, 64–1024 voxels/axis, `0.3–2.0 mm` voxels, ≥ `100 mm` span, units in mm; convert `.hdr/.img` pairs first).
3. Click **Start the build** (~40–50 min: **Checking scans** → **charm segmentation & mesh** ~35 min → **Head package** 3–4 min → **Scalp-node table** 3–5 min, `4352` source solves → **Verification**). Rounding header mismatches auto-enable `--forceqform`; larger errors return to draft. One build runs per computer while searches continue; **Cancel** stops within ~20 s and failed/cancelled builds can **Resume**.

Once ready, click **Evaluate the current layout on this head** to score beside `ernie_xh`.

**Privacy & deletion:** Scans, `charm` outputs, and scalp meshes stay in `<workspace>/heads/<id>/` on your computer. Library records store only scores and the anonymous ID (`personal-<12 hex>`). Deleting removes all workspace files for that head (your external scans and existing library scores stay intact). Limit: 20 per workspace.

## 8. Simulating cortical signals (`Analysis → Signal Simulation`, `/reception`)

Watch how simulated brain activity looks on your layout versus `standard64`:

1. **Pick a compatible layout**: Supports `8–64` channel layouts searched under default independent noise without a data prior, or default-protocol coordinate evaluations (`K < 64` layouts receive on their own `K` average-referenced channels and reconstruct onto the same 64 target spots; edited layouts are not simulated).
2. **Pick a brain-source mode** (`v2`; regions from `dk40-six-roi-v1`: frontal, central, parietal, occipital, left temporal, right temporal):
   - **Six local sources**: Six sources inside one region. Runs new simulations in every installation (needs only `base`).
   - **Cross-region sources (1–6)**: One source in each region you tick.
   - **Single-source exploration with a fixed normal**: One frozen test source (`0..255`).
   - **Waveform and artifacts**: **Burst oscillations** (`burst`) or **Continuous oscillations** (`rhythm`), and a simulated ECG/EOG artifact multiplier (`0, 0.5, 1, 2, 4`); the artifacts are hypothetical fields, not a validated ECG/EOG model. A *new* cross-region or single-source run needs the SimNIBS cortical-normal solver (an Apple Silicon macOS source install); saved runs and deliveries play back anywhere.
3. **Hit play**: Click **Play time marker** (or drag the time slider) to watch both 3D heads light up in sync on one shared color scale, switch channels with **Inspect electrode** to compare traces, and click **Export this scenario as JSON** to save the result. Its waveforms are the 8 s, 50 Hz display preview; the scores use the full 20 s at 200 Hz.

## 9. Using recorded EEG: priors and channel subsets

### Try Channel Subsets right now with zero EEG files

1. Open **Analysis → Channel Subsets (`/channels`)** in your browser.
2. Click **Load example summaries** to run the built-in 32-channel 10-05 dataset directly in browser memory.
3. Compare reconstruction errors for **Greedy selection**, **10-20 subsets**, and **200 random subsets** across channel counts `K`, and export the SVG/PNG curve. On the same recordings, a lower error means the selected channels reconstruct the original signals more closely.

### Using your own recordings (`EDF`/`EDF+C`, `BDF`, BrainVision `.vhdr`, EEGLAB `.set`)

Raw recordings stay on your disk without uploading anywhere:

### Step 1 — Summarize recordings locally (`eeg-summary`)

```sh
eeglayoutlab eeg-summary /path/to/recordings/*.edf \
  --band 1,40 --epoch 2 \
  --out-dir ./summaries
```

Writes a compact `<stem>.summary.json` (`eeg-covariance-summary/1`) per recording, with channel covariance and input file SHA-256 hashes. `--label TEXT` names the summary of a single recording and is refused with several:

```sh
eeglayoutlab eeg-summary /path/to/recordings/sub-01.edf \
  --band 1,40 --epoch 2 --label "resting-alpha" \
  --out-dir ./summaries
```

### Step 2A — Fit a regional cortical prior (`prior`) for layout design

```sh
eeglayoutlab prior ./summaries --out ./empirical-prior.json
```

Fits 7-region cortical gains and sensor noise with leave-one-out cross-validation. Load `empirical-prior.json` on **Region Design**, **Coordinate Import**, or via `--data-prior`.

### Step 2B — Select optimal `K`-channel subsets (`Analysis → Channel Subsets` or `channels`)

Drop `.summary.json` files into `/channels`, or run on the CLI with held-out test summaries and an SVG plot. Keep the test recordings out of the prior: fit it on the training summaries only. `channels` refuses a prior whose fit used a test recording (matched by SHA-256, not by file name), as it refuses a recording in both sets:

```sh
eeglayoutlab prior ./train-summaries --out ./train-prior.json
eeglayoutlab channels ./train-summaries \
  --test ./test-summaries \
  --prior ./train-prior.json \
  --counts 8,16,24,32 \
  --draws 200 --seed 1 \
  --out ./subset-report.json \
  --figure ./subset-curve.svg
```

## 10. Research projects and reproducible deliveries (`/projects` & `/deliveries`)

Group layouts, edits, signal runs, and notes into one portable folder under **Workspace → Research Projects (`/projects`)**:

1. **Create a project**: Enter a title and owner (saved in `<workspace>/projects/<uuid>/`; no passwords or keys).
2. **Attach snapshots**: Save layouts, edits, signal runs, notes, and comparison settings; snapshots copy and checksum the JSON so they survive cache cleanup.
3. **Export a Project Delivery Package**: Click **Download project delivery package** to save one `.json` bundle (`eeg-research-delivery/2`; the reader also opens the `/1` packages of 0.3 and earlier) with all snapshots, SHA-256 checksums, report, and provenance.
4. **Open offline anywhere (`/deliveries`)**: Send the `.json` file to a teacher, teammate, or reviewer—they can open it at `eeglayout.org/deliveries` (or their local `/deliveries`) to inspect 3D heads, scores, and waveforms with zero setup.

*(Migrating from a legacy Node server? Stop it and run `eeglayoutlab workspace import-legacy ~/eeglayoutlab-workspace --dry-run`, then repeat without `--dry-run`. Outside a checkout, name the Node host's queue directory with `--queue-directory DIR` unless an older installation left it in the environment.)*

## 11. Command-line automation quick reference

The nine scientific commands (`design`, `export`, `search`, `evaluate`, `study`, `pareto`, `eeg-summary`, `prior`, `channels`) run headlessly without Node.js or a browser (see [Command line](command-line.md); in a source checkout, prefix with `.venv/bin/`). Signal simulation, the electrode editor, personal head builds and hardware sizing stay in the web app (`eeglayoutlab serve`). Rejected requests write `<name>.error.json` and exit `1`.

| Subcommand | Purpose | Typical example |
| --- | --- | --- |
| `quickstart` | Install/link missing data & open browser workspace | `eeglayoutlab quickstart --base-only` |
| `doctor` | Check installation, cache & workspace health (`--workspace`, `--json`, `--smoke`) | `eeglayoutlab doctor --smoke` |
| `serve` | Launch local web service (`--no-browser`, `--cache-only`, `--no-plugins`) | `eeglayoutlab serve ~/my-workspace --no-browser` |
| `workspace` | Copy legacy Node-host projects, studies & signal receipts into a workspace | `eeglayoutlab workspace import-legacy ~/my-workspace --dry-run` |
| `data` | Manage model data packages (`list`, `install`, `verify`, `compose`, `remove`, `build`) | `eeglayoutlab data install scalp-node-table` |
| `design` | Convert 10-05, BIDS, `.elc`, `.sfp`, CSV, or a search run (8–63, or 64 balanced) into `DESIGN.json`, or read files with a format plugin (`--reader`) | `eeglayoutlab design cap64.elc --regions 4 --out cap64.json` |
| `export` | Export `DESIGN.json` or any `8–64` search `.result.json` to `bids`, `mni`, `mne`, `eeglab`, or `svg`, or with a format plugin (`--writer`) | `eeglayoutlab export search.result.json --format svg --out-dir figs/` |
| `search` | Run regional radius search from JSON request(s) or inline flags | `eeglayoutlab search --regions 2 --radius 30 --mode preset --masks AL,AR --electrodes 24 --out-dir runs/` |
| `evaluate` | Evaluate or perturb `DESIGN.json` / request JSONs (plugins: `--noise-plugin`, `--metric`) | `eeglayoutlab evaluate --design cap64.json --radius 6 --seed 42 --out-dir runs/` |
| `study` | Execute multi-case `noise_seeds`, `grid_displacements`, or `heads` batch | `eeglayoutlab study cross_head_study.json --out-dir study_out/` |
| `pareto` | Compute multi-objective Pareto ranks across `.result.json` files | `eeglayoutlab pareto runs/*.result.json --out pareto.json` |
| `eeg-summary` | Compute band covariance summaries from raw EEG | `eeglayoutlab eeg-summary sub-*.vhdr --band 8,13 --out-dir cov/` |
| `prior` | Fit regional cortical source & noise prior from summaries | `eeglayoutlab prior cov/ --out alpha-prior.json` |
| `channels` | Compare greedy vs 10-20 vs random `K`-channel subsets (+ SVG plot) | `eeglayoutlab channels cov/ --counts 8,16,32 --out sub.json --figure sub.svg` |
| `examples run` | Reproduce the four examples against `examples/expected.json`; `--skip-cross-head` runs 1, 2, 4 | `eeglayoutlab examples run --skip-cross-head` |
| `plugins` | List, enable, disable and check plugins in the interpreters that compute (`enable`, `disable`, `check`, `--refresh`) | `eeglayoutlab plugins enable eeglayoutlab-example-distance-noise` |

To run Example 3 (11 heads, seed 42, 6 mm shift), follow the [full replay instructions](reproduce-softwarex.md) and run `eeglayoutlab examples run`, then check `03-cross-head/study.json`.

### End-to-end CLI recipe (from 10-05 labels to evaluation and MNE/SVG export)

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

### From Python (`eeglayoutlab.api`)

The same calculations run from a Python script or notebook: `eeglayoutlab.api` has the evaluation, the search, the coordinate imports and exports, the EEG summary, the data and fMRI priors, the Pareto report and the channel subsets as functions. A call computes in your own process and returns the dictionary the command line would write as its result; it records nothing and looks up no stored result. A request that would need FEM (new coordinates without `scalp-node-table`) is refused with a pointer to `eeglayoutlab evaluate`, and a study is a loop over `api.evaluate_design` that you write; signal simulation, the electrode editor and personal heads stay in the app and the command line. See the [Python API](python-api.md).

```python
from eeglayoutlab import api

design = api.read_coordinates('examples/01-standard64/standard64-labels.tsv', name='standard64')
print(api.evaluate_design(design, robustness=True)['nominal']['field_relative'])
```

### Plugins (`eeglayoutlab plugins`)

A plugin adds a noise model, a layout metric or a coordinate format. It is a Python distribution installed into the interpreter that computes and enabled by you; a plugin that is installed but not enabled is never loaded. Plugins need macOS or Linux (native Windows is not supported), and their interface is `API_VERSION` 1.0.0, which 1.x versions keep: a plugin written for 0.5 declares `>=1.0.0,<2.0.0` before it is used again, and the records it computed stay readable. See [Plugins](plugins.md) and the MIT-licensed [example plugins](../examples/plugins/README.md).

```sh
eeglayoutlab plugins                      # the interpreters that compute, and their plugins
"$PYTHON" -m pip install --no-deps examples/plugins/distance-noise   # $PYTHON: the interpreter it names
eeglayoutlab plugins enable eeglayoutlab-example-distance-noise
eeglayoutlab plugins check eeglayoutlab-example-distance-noise
eeglayoutlab evaluate --design cap64.json --radius 6 --seed 42 --noise-plugin example.distance_noise --out-dir runs/
```

A plugin runs with your rights: a process isolates its failures but is no sandbox, so enable only plugins you trust. A result computed with a plugin is `design-evaluation/3`, which EEGLayoutLab 0.4 cannot read.

## 12. Frequently asked questions (FAQ)

- **Why do request keys (`job.key`) differ between Mac and Linux when scores match?**
  Cache keys name the platform (`osx-arm64`, `linux-64`) and the version and build of each numerical library (Python, NumPy, SciPy, `numba`, `cortech`, the BLAS and others) so caches from different runtimes never mix. Compare numerical scores across machines (macOS arm64 and Linux x86_64 agree to ~`4e-14`), not raw cache keys.
- **Why does moving the reference line `τ` not start a calculation?**
  `τ` (`?ar=...`) is just a visual threshold applied to already-computed retention scores, so switching between `35%`, `60%`, and `85%` is instant.
- **Why is "Simulate Signals" hidden on a layout searched under spatially correlated noise?**
  Signal simulation assumes independent channel noise; layouts searched under `spatial_*` noise or custom data priors hide the button so mismatched noise models are not mixed.
- **Can I use EEGLayoutLab in academic papers or commercial R&D?**
  Original code and docs are [GPL-3.0-only](../LICENSE). The **Ernie meshes, MNI mappings, and Ernie-derived files** come from SimNIBS v4.1 and carry **CC BY-NC 4.0** (non-commercial use with attribution; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) and [`CITATION.cff`](../CITATION.cff)).
