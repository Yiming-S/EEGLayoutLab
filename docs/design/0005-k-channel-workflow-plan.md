# 0005 — Every step for 8–64-channel layouts, in slices

- **Status:** accepted on 2026-11-28 with every recommended default (decisions K1–K12); slices 0–3 done
- **Date:** 2026-11-28
- **Design:** [0001 — Local-first application](0001-local-first-architecture.md), decision 8 (identity changes); [0003 — The identity change at 1.0](0003-identity-at-1.0.md); [phase 3 plan](0001-phase-3-plan.md), rules for every slice

## Context

The product goal: a developer takes their experimental scenario, finds the best layout for it, and checks that it still works on other heads, after small position errors and with real hardware. A product test of 6f20f15 (fixes in 965be06) found four problems.

1. **Only 64-electrode layouts go past the search.** A layout with K < 64 electrodes, such as an 8-channel behind-the-ear headset, can be searched, viewed in 3D and compared side by side. Nothing after that accepts it:
   - design evaluation;
   - position offsets;
   - re-evaluation under other noise, conductivity or head models;
   - robustness studies;
   - the electrode editor;
   - signal simulation;
   - BIDS/MNE/EEGLAB export from the interface;
   - K-name annotations.
2. **Finding the best layout is manual.** Each search runs one parameter set. Pareto ranking has no channel-count objective and ranks only within one condition. The top of its default group is a test fixture (`results/v2/design_evaluation_jobs/6a28cc…`: standard64 with one point moved 0.2 mm).
3. **Personalization overstates itself.** It is a geometric morph by circumference and cephalic index (CI), presented as "3D anatomical registration". No score is recomputed on the person's head.
4. **The hardware numbers are not buildable or not sourced.** The 4 mm minimum spacing cannot be built with 8–10 mm electrodes. The mount thresholds (3.5/2.5 and 9/6.5 mm) have no source.

Item 1 is caused by protocol constants, not by the mathematics. The number 64 is fixed in the evaluation, editor, reception, robustness and study code and in their validators. The radius search already scores K selected electrodes against the standard64 reference (`src/compact_eeg/local_radius_compute.py:1467-1603`):
- `LayoutSearchMetrics.make_state/evaluate/sensitivity_tail(count=K)`;
- `evaluate_grid_localization(expected_electrodes=K)`.

The standard64 cap stays the denominator of every ratio.

## Decided on 2026-11-28

- **Order:** E data hygiene → A every step for K channels → D electrode diameter and spacing → B sweeps and Pareto → C personalization.
- **Personalization:** both layers.
  - Photo and circumference: rename to "geometric fit" and re-evaluate on the nearest existing heads.
  - MRI: build the person's head package with charm, evaluate on it and search on it.
- **Spacing:** a parameter. The default stays 4 mm, so old requests do not change. Presets are 8, 10 and 12 mm.
- **Fixture:** move `results/v2/design_evaluation_jobs/6a28cc…` to the Trash. Stop `check-app-live.mjs --native` from writing into a shared root.

## What exists (facts behind the slices)

- **Service.** The local app runs only the Python service: `eeglayoutlab serve`, i.e. `src/eeglayoutlab/{schemas,jobs,server}` and the compact_eeg workers. The Node host is frozen at `node-host-freeze`, but it is still the parity reference: `tests/schema_parity/` and `tests/service/parity/` import its normalizers.
- **Identity.**
  - A key is `sha256(JSON.stringify({request, identity}))`.
  - The design identity hashes `design_evaluation.py`, `layout_search_metrics.py`, `metrics.py`, `noise_models.py`, `prototype_localization.py` and more (`src/eeglayoutlab/jobs/identity.py:338-466`). Editor and reception v2 identities embed it.
  - The radius identity hashes every top-level `src/compact_eeg/*.py` (`jobs/radius.py:136-145`).
  - So **any edit of the science code changes these keys**. Old records stay readable and comparable; the same request is computed again under a new key.
- **Heads.**
  - 11 heads (`ernie_xh` and 10 IXI) exist only in the scratch root `artifacts/qa-portable-heads-2026-11-23` (45 GB). Their T1/T2 sources are in `artifacts/heads-sources`.
  - This checkout is the author's installation, which the phase 3 rule keeps read-only. The 2026-11-28 product test ran the service on it and saved two 8-channel layouts into its `results/v2`; slice 1 lists them.
  - Cross-head evaluation maps Ernie points through MNI and screens them: 10 mm projection, admissibility, 3 mm spacing (`head_package.py:60-61, 198-237`).
  - Manifests record no circumference or CI.
- **Search inputs are Ernie only.**
  - The candidate bank has 5,387 points; the median nearest-neighbour distance is 3.93 mm.
  - Region masks are boxes in Ernie native mm.
  - Data priors use the Ernie atlas.
  - A head package has its own scalp, admissibility, sources, a scalp-node table over every admissible vertex, and the Ernie→head vertex map (`mapping.npz`).
- **Search cost.**
  - 3–12 s per job at R=2, K=8. About 3.2 s of that is reloading the 174 MB bank in a fresh worker.
  - Budget 135 s, timeout 180 s.
  - Localization uses 256 sources × 16 noise repetitions.
- **Mask order** is kept on purpose. It changes the seed, the remainder allocation and the localization stream. At 35 mm, PL+PR gave 0.302/0.318 and PR+PL gave 0.328/0.284.
- **Capacity at 10 mm** (greedy lower bound on the real bank, per region): 5–6 at 20 mm, 9–11 at 30 mm, 14–17 at 40 mm. K=64 does not fit in six regions of 20–30 mm.
- **charm** takes 1–2 h and peaks at 34–38 GB per head. Its tools are x86_64 and run under Rosetta, so Mac only. A table build takes about 22 min with 4 workers at about 10 GiB each. This Mac has 96 GiB.

## Rules for every slice

- **Identity changes are deliberate.**
  - A slice that edits science code updates `tests/service/identity_inputs.json` in the same commit.
  - It adds a `CHANGELOG.md` line naming the kinds whose keys change (K1).
  - K=64 requests keep their normalized form byte for byte. Their scores are checked against the slice 0 baseline: bit for bit where the code path is unchanged, within 1e-12 otherwise.
- **Node stays the reference for K=64; Python alone for what is new** (K2). The parity suites keep running live Node on their 64-electrode inputs, which do not change. Where Python deliberately accepts or computes something Node refuses (a K < 64 design, for example), the variant is listed in `tests/schema_parity/divergences.json` with the slice that made the change, and the Python outcome is tested on its own. The Node code is not extended.
- **The author's installation stays read-only.**
  - Live and data runs use scratch roots of APFS clones (`cp -c`) made with `scripts/prepare_verification_workspace.py`.
  - Heads are cloned from `artifacts/qa-portable-heads-2026-11-23`.
  - The user is asked before the first such run.
  - No downloads are needed. If one becomes necessary, ask first with source and size.
- **No new top-level `src/compact_eeg/*.py`.** New science code goes under `src/compact_eeg/workflows/`, which only the identities that list it hash.
- **Nothing public without the user:** no push, tag or release.
- **Done for a slice:**
  - typecheck, lint, `test:fast`, `test:i18n` and build;
  - pytest outside `data_bundle` and `native_runtime`;
  - the slice's native and live checks once on a scratch root;
  - the changed pages checked in the browser, in Chinese and English;
  - a commit without an attribution trailer, when the user asks.
- **Process:** the lightweight workflow per slice (about 7 agents, one review round).

## Slices

| # | Area | Slice | Usable afterwards | Size |
| --- | --- | --- | --- | --- |
| 0 | — | Divergence list and the K=64 baseline | Every later slice can prove K=64 is unchanged and records where it departs from Node | medium |
| 1 | E | Test records out of shared roots | No test record in rankings or dropdowns; live checks refuse a shared root | small |
| 2 | E | Record names and mask order | Records show their scenario and a user-given name; PL+PR and PR+PL are one layout | medium |
| 3 | A | Design evaluation for K electrodes | Evaluate any 8–64 layout under iid, spatial and brain-background noise, conductivity scenarios and other heads | large |
| 4 | A | K layouts in the interface: import, names, export | Import an 8-channel BIDS/ELC/SFP/CSV file, name its electrodes, export BIDS/MNE/EEGLAB/MNI | medium |
| 5 | A | Position offsets for K | The 3/6/10 mm offset test on K layouts | medium |
| 6 | A | Robustness and studies for K | Session robustness, noise-seed and cross-head studies on K layouts | medium |
| 7 | A | Electrode editor for K | Move, remove and add electrodes of a K-electrode parent | medium |
| 8 | A | Signal simulation for K | Source reception with K candidate channels against standard64 | large |
| 9 | D | Electrode diameter and minimum spacing | Search, evaluation and editor honour 4–12 mm; capacity shown before a run | large |
| 10 | D | Hardware parameters | Mount thresholds and size percentiles set by the manufacturer, labelled as assumptions | small |
| 11 | B | Sweeps | One request runs K × radius × regions × prior × seeds, resumable and grouped | large |
| 12 | B | Seed spread and Pareto | Mean and range over seeds; Pareto with channel count and area across K | medium |
| 13 | C | Geometric fit and nearest heads | Honest wording; scores on the 3 heads nearest to the person's circumference and CI | medium |
| 14 | C | Personal head from MRI | A T1 (and optional T2) becomes a head package in the workspace | large |
| 15 | C | Search on a personal head | The radius search and evaluation on that head | large |
| 16 | — | Documentation, examples, release notes | Manuals, validation notes, an 8-channel example in `examples/expected.json` | medium |

Slices 0–2 come first: every later slice needs the divergence list, the baseline and clean rankings. Slice 3 is the foundation of areas A, B and C. Slice 9 comes before the sweeps, because spacing changes what a search can find.

### Slice 0 — divergence list and the K=64 baseline

- **Divergence list.** `tests/schema_parity/divergences.json` names the schema-corpus variants where Python departs from Node on purpose, with the slice and the expected Python outcome. `tests/test_schema_parity.py` and `tests/test_schema_service.py` check those variants against the list instead of against Node. It starts empty.
- **Baseline.** On a scratch root (an APFS clone of `artifacts/qa-portable-heads-2026-11-23` with the current source), the command line runs a fixed set of cases before any science change, and their scores go to `tests/regression/k64-baseline.json`:
  - searches: two regions at 35 mm, balanced and adaptive, iid and spatial noise, K=8 and K=16;
  - evaluations of standard64 and of the balanced search result: iid, spatial and brain-background noise, `skull_x2`, one IXI head, the 6 mm offset, `standard/1` robustness;
  - `eeglayoutlab examples run` (examples 1–3).
- `tests/regression/test_k64_baseline.py` (native tier, opt-in with `EEG_REGRESSION_ROOT`) reruns the cases on a scratch root and compares the scores.
- Editor and reception baselines are taken by slices 7 and 8, before they change those kinds.
- **Done on 2026-11-28.** Baseline captured on `artifacts/qa-k-channel-2026-11-28`: 6 searches (balanced, adaptive, `spatial_20`, composite, K=8, K=16) and 8 evaluations, 82 s. The 6 mm offset is the `perturb` action. A second run matched bit for bit. The comparison allows a relative 1e-12 for floats and nothing for integers (bank indices, region indices, seeds). Workers run the root's own `scripts/` and `src/`, so the runner refuses a root whose `src`, `scripts`, `configs` or `contracts` differ from the checkout and prints the `rsync` command that updates it.

### Slice 1 — test records out of shared roots

- Move `results/v2/design_evaluation_jobs/6a28cc…` to the Trash (approved).
- List every record in the installation written by live scripts, such as those named "标准全头64恒等检查" and the two 8-channel layouts of 2026-11-28. Show the list to the user before moving anything else.
- `webapp/scripts/check-*-live.mjs` and `check-app-live.mjs` refuse a server whose root is the checkout or the installed root, unless `--shared-root` is given. Document how to run them against `prepare_verification_workspace.py` output.
- **Done on 2026-11-28.** With the user's approval, 13 records went to the Trash (`~/.Trash/EEGLayoutLab-test-records-2026-11-28`, whose `MOVED-FROM.json` lists the original paths):
  - the 2026-09-10 `check-app-live.mjs --native` run: the fixture, its forward fields, a coordinate evaluation, two electrode edits, its search and a later signal simulation of that search;
  - two 8-channel searches of the 2026-11-28 product test;
  - four searches of 2026-09-10 17:03–17:05 (`PR`+`PR` at 25, 35 and 40 mm, `PR`+`PL` at 35 mm) of unknown origin.
  No workspace referred to them, and no kept record refers to them. The seven live scripts that compute pass `computes: true` to `scriptServer`, which refuses a shared root before signing in (`webapp/scripts/check-service-session.mjs`). `check-key-parity-live.mjs` and `check-compression-live.mjs` only look up and are not refused. CONTRIBUTING.md shows the run on a verification copy.

### Slice 2 — record names and mask order

- **Record names.** A workspace annotation `W/annotations/record-labels/<record_id>.json`, outside every key, holds the scenario preset id and an optional user-given name.
  - The design page writes the preset id when a search is submitted with a preset.
  - Titles show the preset name, so SSVEP and motor imagery (both ρ=0.25, L=20 mm) can be told apart.
  - Electrode-name annotations (`jobs/annotations.py`) show the pattern to follow.
- **Mask order (K6).** The service normalizer sorts `mask_codes` into catalog order before the key is formed.
  - Requests already in that order keep their keys.
  - The library groups old records of the same masks in another order under one layout and lists both computations.
- **Done on 2026-11-28.**
  - **Mask order.** `schemas.radius_search.submitted_request` sorts the masks; the service's lookup and submit, the queue's adapter and `eeglayoutlab search` key and compute it. `normalize_request` keeps Node's behaviour, order included, and reads stored records, whose region indices follow their own order: they stay current under their own keys. The departure is in which request the service computes, not in the format, so the schema corpus and `divergences.json` are unchanged. The interface builds its requests in catalog order (`inCatalogOrder` in `lib/local-compute.ts`) and restores a record onto the preset choice of the same masks. The library folds a mask set's records in another order under its catalog-order record, with the superseded records, which list both computations.
  - **Record labels.** `jobs.record_labels` and `GET`/`PATCH /api/record-labels` keep `{preset_id?, name?}` per record id, replaced atomically and outside every key; the library listing stays Node's text and the interface joins the labels (`client/record-labels.ts`). The design page writes the preset id once the job has a key, only when the submitted prior equals the preset's. Titles put the name first and the preset's scenario in place of the prior's noise label; a prior equal to a preset is named by it without a label, so older records are named too. The layout page names and renames a layout.
  - No science code changed, so no identity manifest changed; the K=64 regression reran unchanged on the scratch root.

### Slice 3 — design evaluation for K electrodes

- `design_evaluation.py` accepts 8–64 distinct points, with region labels for 1/2/3/4/6 regions and at least 2 electrodes per region (K4).
- K layouts are scored with the search's definitions for field and sensitivity, so evaluating a search result reproduces those two scores (K3):
  - field and sensitivity: `LayoutSearchMetrics` on the K candidate rows stacked onto the 64 standard64 reference rows, scored as rows 0…K−1 with `count=K`. The engine needs at least 64 rows. The reference rows exist for every layout, including new coordinates off the bank and other heads (whose mapped reference takes their place), and need no copy of the 5,387-row bank. The engine centres its rows by their mean, which neither score sees (the field uses reference-free contrasts, the sensitivity bipolar differences), so both equal those of the same rows inside the bank;
  - localization: `evaluate_grid_localization(expected_electrodes=K)` with design evaluation's own seeded stream, as for 64 today. Search and evaluation localization therefore differ by Monte Carlo noise, as they already do at 64 (example 2: 0.3111 against 0.3101);
  - `brain_background` noise and `mismatch_field_retention`: generalized from `helmert_contrast(64)` and `np.eye(64)` to K.
- Head mapping (`head_space`) handles K points with the same screens.
- The Python schemas (`schemas/design_evaluation.py`, `submission.py`) and result validators (`jobs/design_result.py`) accept K. Refusals keep their messages for K=64.
- Electrode-name annotations (`jobs/annotations.py`) take one name per point: the submission envelope, new annotation files and stored ones (moved here from slice 4).
- **Checks:**
  - every K-electrode search of the baseline evaluates to its own field and sensitivity within 1e-9, and to a localization within the seed spread;
  - the K=64 baseline is unchanged.
- **Done on 2026-11-28.**
  - **Worker.** `design_evaluation.py` takes 8–63 distinct points under K4's region rule; 64 points keep every check and message, the balanced allocation included. `layout_engine` stacks the K rows onto the reference rows (above). `localization_covariance` gives `brain_background` a K×K sensor term; its background scale stays calibrated at the 64-row reference, so every layout sees the same physical background. `mismatch_field_retention` contrasts K candidate rows (K−1 dimensions) against the 64-row reference target. Direct FEM for K points holds the native lock and publishes no reception fields, since signal simulation takes 64 channels until slice 8. A 64-point request runs the same operations as before. Position offsets and robustness refuse K < 64 with a message.
  - **Service.** `schemas.design_evaluation` and `submission`, `jobs.design_result` (`design_refusal`; `node_refusal` stays Node's check), `core.design_file.validate_design`, the annotations, `eeglayoutlab evaluate` and `eeglayoutlab design` (from a K search run or a K design JSON) accept K designs with one name per point. Studies, the importers and signal simulation stay 64-point; K design records are left out of the reception layouts. A K design record is refused as a project entry, with or without its names, by 400 "Only 64-electrode design evaluations can be saved in a project for now." (`workspace_projects.resolve_snapshot`), so no K design record reaches a snapshot or delivery before slice 4; K-electrode searches are saved in projects as before. The result format stays `design-evaluation/1`, with no new keys.
  - **Divergences.** `formats/design-evaluation.mjs` gained 61 K variants. The 30 that Python accepts (24 requests, 6 envelopes) are listed in `divergences.json`. The 31 that both refuse need no entry; their K messages are tested in Python. Two existing corpus variants (`xyz-63`, `xyz-65`) and the existing hand-made 63-point request of `test_library_messages.py` stay refused, now with the K message (`K_MESSAGES` and `_departures` there).
  - **Identity (K1).** `design_evaluation.py` is a key input, so the keys of `D`, and of `E`, `V2` and `St` built on it, change, K=64 included; `Rad` and `V1` do not, and no top-level `src/compact_eeg/*.py` changed. `identity_inputs.json` is updated.
  - **Baseline.** On `artifacts/qa-k-channel-2026-11-28` the 14 slice 0 cases matched bit for bit. `k64_baseline.py --add`, which records only missing cases and leaves recorded ones byte for byte, added 16: the K=8 layout under iid, `spatial_20`, `brain_background`, `skull_x2` and `ixi002`, K=16 under iid, and both under iid with seeds 1–5. Re-evaluated, the K=8 and K=16 searches give their own field (relative differences 1.8e-16 and 1.3e-14) and sensitivity (equal). Their localization, 0.2068 and 0.2355, lies within the evaluation's seed spread: seeds 1–5 give 0.186–0.216 (sd 0.013) and 0.225–0.269 (sd 0.019).
  - **Interface.** It keeps refusing K designs until slice 4. The worker's progress message now names the electrode count (`核对{k}点坐标与前向模型`), and `test:i18n` translates every worker message, so `webapp/lib/i18n/catalog.json` has its template entry; the generated TypeScript types changed only in a comment.
  - **Checks.** pytest outside `data_bundle` and `native_runtime`: 55,057 tests, none failed. `test_k64_baseline.py` on the scratch root: 40 passed (30 cases, the 2 consistency checks, the examples and the file checks). The interface's typecheck, lint, `test:fast` (739 passed, none failed) and `test:i18n` pass; its build and browser check were not run.

### Slice 4 — K layouts in the interface: import, names, export

- **Validation and import.** `webapp/lib/design-decision.ts` `validateDesign`, the importers (`bids-electrodes.ts`, `head-frame-import.ts`, `core/bids.py`, `core/montage.py`, the CSV parser of `core/design_file.py`) and `head-registration.ts` accept 8–64 points. The service's `validate_design` takes K designs since slice 3.
- **Names.** The default is the nearest unused 10-05 label of the Ernie cap, editable. The service's annotations take K names since slice 3; the frozen Node module (`annotations/electrode-names.mjs`) is not extended (K2).
- **Export and sharing.**
  - The saved-layout export menu (`lib/layout-exports.ts`) offers design JSON, BIDS, MNI, MNE and EEGLAB for K.
  - Projects and deliveries (`research-delivery-format.mjs`, `project-snapshot-view.ts`, and the snapshot annotation check `validate_electrode_annotation`) accept K, and the service's project entry refusal of K design records (slice 3, `workspace_projects.resolve_snapshot`) is lifted.
  - The "only 64" note in `saved-layout-details.tsx:96` is removed.

### Slice 5 — position offsets for K

- `displaced_indices` and `fixed_estimator_retention` handle K: K-row fields, K-1 reference dimensions, K×K noise. In-bank K layouts index the bank directly.
- The layout page's "evaluations under each condition" offers offsets and re-evaluation under other noise, conductivity and heads for K layouts.

### Slice 6 — robustness and studies for K

- **Session robustness `standard/2`** for K < 64 (K5):
  - each single electrode removed in turn (K cases);
  - random removal of ⌈K/8⌉ and of ⌈K/4⌉ electrodes, 32 draws each, with the reference losing the same fraction of its 64;
  - impedance and 2 mm jitter per electrode, as in `standard/1`.
  - 64-electrode layouts keep `standard/1`.
- **Studies** accept K designs and K names: `jobs/studies.py`, `schemas/robustness_study.py`, `record-design-picker.tsx:34`, `study-draft-section.tsx:109`, and the study link in `layout-workspace.tsx:173`. The `heads` protocol inherits slice 3.

### Slice 7 — electrode editor for K

- The parent may have K points, with K stable slots and at least 2 active. This touches `electrode_editor.py:37-65`, `schemas/electrode_editor.py:29`, `jobs/editor.py:152`, `editor_records.py:105, 213-221`, `lib/electrode-editor.ts:81` and the slot sidebar.
- The parent is localized with `np.arange(K)`.

### Slice 8 — signal simulation for K

- In `source_reception_v2.py` and `source_reception.py`, the candidate has K rows and its own common average (K-1 dimensions). The reconstruction target stays the clean standard64 field.
- `reception_forward_provider.py` takes K candidate rows.
- `jobs/reception.py:491-497` and the record and waveform contracts (`contracts/source-reception.mjs:83-91`) accept K candidate channels.
- The reception views (topography, receiver comparison) draw K channels.
- `canSimulateRecord` accepts K layouts under independent noise.

### Slice 9 — electrode diameter and minimum spacing

- **Request.** The radius request gets an optional `min_spacing_mm` ∈ {4, 6, 8, 10, 12} (K8). It is left out at 4, so requests at the default stay as they are.
- **Search.** Every hard-coded `.004` in `local_radius_compute.py` (about 20 sites, including the 2-swap window `.004 ≤ d ≤ .0085`) uses the request's value. Records carry it in `spacing_mm`.
- **Evaluation, editor and validators** use the layout's own spacing: `schemas/design_evaluation.py:20`, `jobs/design_result.py`, `electrode_editor.py:68`, `editor_records.py:120`, `lib/electrode-editor.ts:102`, `jobs/library.py`. The cross-head screen uses 0.75 × spacing.
- **Capacity.** A deterministic packing bound per mask and radius, computed as in the inventory, is stored with the bank and shown on the design page. A request above it is refused before it runs.
- **Interface.** The user enters electrode diameter plus edge gap, which gives the spacing. Presets cover 8, 10 and 12 mm dry electrodes.

### Slice 10 — hardware parameters

- In `lib/hardware-sizing.ts`, the mount thresholds, the S/M/L percentiles and the 0.34 size factor become parameters. The current values are the defaults, shown as "example values, no published source" (K9).
- Exports record the parameters used.
- A test asserts the classification at the boundaries.

### Slice 11 — sweeps

- **The sweep object.** A sweep is a workspace object like a study (`server/workspace_studies.py` shows the pattern):
  - a list of radius requests: the Cartesian product of K, radius, masks, prior and seed index, at most 500 runs;
  - submitted one run at a time through the queue;
  - resumed after a restart;
  - with a manifest of runs and their keys.
- **Worker reuse.** One search worker serves several runs of a sweep, so the 174 MB bank loads once, saving about 3.2 s per run. This edits `scripts/run_local_radius_compute.py`, which is a radius identity file.
- **Interface.** A sweep form on the design page, with the slice 9 capacity check for each combination, progress, and a results table.

### Slice 12 — seed spread and Pareto

- An optional `seed_index` (left out at 0) varies the search seed and the localization stream. A sweep can then run 3 seeds per combination (K7). The sweep table and Pareto show the mean and the range.
- Pareto (`lib/pareto.ts`, `core/pareto.py`) gets:
  - a new objective, `electrode_count` (minimize);
  - area, for records with geometry;
  - a comparison group that spans K.
- The standard64 reference is drawn as the 100 % baseline and never ranked.

### Slice 13 — geometric fit and nearest heads

- **Wording.** Say "geometric fit" wherever the interface, the catalog and the manuals say 3D anatomical registration:
  - `head-photo-personalizer.tsx:238-244`;
  - `catalog.json` entries;
  - `term-hints.ts:5`;
  - the guide and home pages;
  - `docs/user-manual*.md` and `README.md`.
  The manual's landmark list and range are also corrected.
- **Head measurements.** Circumference and CI of each head come from its mapped standard64 (`mapping.npz` `reference_xyz_mm`, the Fpz–T8–Oz–T7 plane). The head loader computes and caches them; no package changes.
- **Nearest heads.** The personalization panel finds the 3 heads nearest to the person's circumference and CI by normalized distance (K10). It runs design evaluations of the layout on them (slice 3) and shows each score and the range.

### Slice 14 — personal head from MRI

- **Input.** A long job in the service. The user picks a T1 (NIfTI; T2 optional) on this Mac. The files stay in the workspace, under `W/heads/<id>/`.
- **Build.** The job runs the `scripts/build_head_package.py` stages and the scalp-node table build. It is resumable, runs one at a time and reports progress (K11).
- **Refusals.** It refuses, with a reason, when Rosetta, the SimNIBS runtime or memory (≥ 48 GiB free) is missing, and on Linux.
- The personal head appears in the head lists of evaluation and studies.

### Slice 15 — search on a personal head

- **Search bank.** A head package gains a search bank:
  - the Ernie candidate bank mapped through `ernie_scalp_to_head_mm`;
  - screened by that head's admissibility;
  - with lead fields from the head's scalp-node table.
  Region masks follow their Ernie candidates.
- `LocalRadiusComputer` takes `head_id`, left out for Ernie.
- Data priors stay Ernie-only. On other heads they are refused with a message (K12).

### Slice 16 — documentation, examples, release notes

- Manuals: `docs/user-manual*.md`.
- `docs/validation.md`: what K evaluations, sweeps and personal heads establish, and what they do not.
- `docs/robustness-studies.md`: `standard/2`.
- `CHANGELOG.md`.
- An 8-channel example in `examples/` and `examples/expected.json`.
- Version 0.3.0.

## Decisions

| # | Question | Recommended default |
| --- | --- | --- |
| K1 | How science changes land | Slice by slice on main. Each slice deliberately changes the keys of the kinds it touches, with the manifest updated and a changelog line; old records stay readable. The alternative, one merge from a branch, holds back every slice that could already be used |
| K2 | Parity reference | Node for K=64 inputs; Python alone for new behaviour, each departure listed in `divergences.json`. Node code is not extended |
| K3 | K evaluation metrics | The search's definitions for field and sensitivity (re-evaluation reproduces them); localization from evaluation's own seeded stream, as at 64 |
| K4 | Region labels for K | 1/2/3/4/6 regions, at least 2 electrodes per region, balanced or free |
| K5 | Robustness for K < 64 | `standard/2`: every single removal, plus random removal of ⌈K/8⌉ and ⌈K/4⌉; 64 keeps `standard/1` |
| K6 | Mask order | Sorted into catalog order before the key; old duplicates grouped |
| K7 | Seeds in sweeps | 3 seeds per combination; mean and range reported |
| K8 | Spacing values | 4 (default), 6, 8, 10, 12 mm |
| K9 | Hardware thresholds | Current numbers as editable defaults, labelled as having no source |
| K10 | Nearest heads | 3 heads, by normalized circumference and CI distance |
| K11 | Personal head build | This Mac only; T1 required, T2 optional; one build at a time |
| K12 | Priors on other heads | Refused in this plan; only the area prior |

## Cost

- **Size:** 17 slices: 5 large, 9 medium, 3 small.
- **Machine time on a scratch root:**
  - baseline: about 2 min per regression run (slice 0, measured);
  - a 3-seed sweep of about 7 K × 4 radii × 5 region sets ≈ 420 runs, at about 8 s each with worker reuse ≈ 1 h (slice 11);
  - one MRI head from `artifacts/heads-sources`, with its table: 1.5–2.5 h (slice 14);
  - the first personal-head search bank: about 30 min (slice 15).
- **Disk:** a scratch root of APFS clones costs little until it is written to. A personal head adds 1–2 GB.

## Not in this plan

- Data priors (EEG/fMRI) on heads other than Ernie.
- Heads built on Linux or on the server (SimNIBS is not available there).
- The 1.0 identity change of 0003 and the per-user cache directory.
- Publishing heads or the repository (the user's actions U18, U20 and U28).

## Risks

- **Imported coordinates are off the bank.** Their rows come from the scalp-node table or a native solve, as for 64 today. The check that search results re-evaluate to their own scores covers only in-bank layouts.
- **Seed spread may reorder rankings.** If the localization range across seeds is wider than the differences between layouts, the sweep must say so instead of ranking them.
- **Mapping the bank to another head** may lose candidates near the ears and eyes. The share kept per region is reported, and a region below its quota refuses the search.
- **charm fails on some scans** (IXI014 and IXI016 failed before). The job reports the failing stage and keeps the files for a retry.
- **Identity churn.** Each science slice makes earlier computations miss the cache once, so sweeps and studies recompute.
