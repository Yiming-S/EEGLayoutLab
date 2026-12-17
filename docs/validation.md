# Validation scope

This page separates what the current release has verified from what remains open.

## Production results

The app ships 30 fixed-area conditions on Ernie (`strict_area`: 1/2/3/4/6 regions × whole-scalp/low-hair × 60/120/180 cm²), scored with the 4,096-source dictionary and 256 generation sources. A separate 512-source re-evaluation exists outside the default scoring path. Historical radius batches, current searches, coordinate evaluations, electrode edits, and signal simulations each keep their own protocol.

## Retained protocol file

[`webapp/public/data/experiment_protocol_v2.json`](../webapp/public/data/experiment_protocol_v2.json) is kept in its original form so the app can read its `anatomical_preset_matrix`. Its old `TBD` and `status` planning fields are historical and do not reflect current release status.

## Established limits

| Question | Current release status |
| --- | --- |
| Do files match the data manifest? | Yes. `data_bundle.py verify` and `eeglayoutlab data verify` check byte sizes and SHA-256 digests. |
| Do numerical routines and services behave as specified? | Verified by unit, parity, and integration tests for the tested checkout and runtime. |
| Are production scores from independent heads? | No—default scores use Ernie. Optional `heads` studies evaluate fixed layouts across 10 automatic IXI `charm` segmentations + `ernie_xh` via MNI mapping, measuring cross-head spread rather than a population bound. |
| Are generation sources separate from the inverse dictionary? | Yes (256 off-dictionary generation sources vs. 4,096 dictionary sources), sharing the same head model unless a conductivity scenario is selected. |
| Is skull-conductivity sensitivity tested? | Partly: `skull_x0.5` and `skull_x2` perturb bone conductivity while inverting with the nominal model. Other tissues and anisotropy are not varied. |
| Do correlated-noise scores replace independent-noise scores? | No—they are optional protocols alongside the default independent-noise baseline. |
| Is volume-mesh convergence verified? | No. |
| Is continuous global optimality proven? | No. Searches run on a finite candidate grid under a fixed work budget. |
| Is search deterministic across machines? | Yes (since 0.3.0) whenever a search finishes naturally or at its 12,000,000-unit work budget for the same code, data, and runtime. For example, `{6 regions, 80 mm, whole surface, adaptive, composite}` stopped at `12,077,480` units with identical layout and objective (`0.9034253`) under light load (73 s) and heavy load (87–88 s). Runs cut early by `time_limit_seconds` are flagged (`deadline_reached`) and never cached. |
| Are ECG/EOG fields physiologically validated? | No—they are synthetic spatial interference templates. |
| Are human EEG, MI/P300 classification, or wearable outcomes validated? | No—these are outside the simulation scope. |
| Are default S/M/L hardware sizing values sourced? | No. Default mount limits (`3.5/2.5 mm`, `9/6.5 mm`), S/M/L circumferences (`54.0/57.2/60.5 cm`), and tier factor (`0.34`) are editable geometric examples; exports tag which groups are defaults vs. user-supplied. |

## Layouts of 8 to 64 electrodes (plan 0005)

Version 0.3.0 extends scoring to 8–63 electrodes alongside 64, keeping `standard64` as the denominator for every relative metric ([plan 0005](design/0005-k-channel-workflow-plan.md)):

| Question | Current release status |
| --- | --- |
| Do 8–63 electrode scores match 64-electrode definitions? | Yes for `R_field` (search vs. evaluation agree within `1.3e-14`) and `R_sens` (exact). `R_loc` uses a request-derived noise seed in search vs. a fixed evaluation seed (seeds 1–5 on the 8-electrode layout span `0.186–0.216`, SD `0.013`, vs. search `0.2068`). |
| How stable is a search across seeds? | `R_field` is nearly invariant (`1.4e-15` range at K = 8, `0.00034` at K = 16, 35 mm). `R_loc` varies by `0.014–0.045` across seeds 0–2 (e.g., `0.400–0.441` at K = 24, 45 mm). Compare layouts by mean and range across seeds rather than a single draw. |
| Does a sweep crown a best layout? | No. It runs every listed combination and reports mean + range without ranking. Above 4 mm spacing, combinations above a region's upper bound are refused up front. |
| What does `standard/2` session robustness cover? | Single removals, random `ceil(K/8)` and `ceil(K/4)` dropouts (matched fraction on `standard64`), unequal noise, and cap re-placement on Ernie at 20 dB. Example 4 (8 electrodes): `0.629` nominal, `0.589` worst single removal, `0.557` median with 2/8 dropped. |
| What do nearest-head scores show? | Spread across the three closest IXI heads (by circumference and CI) under the cross-head protocol. Compare against `ernie_xh`, not production Ernie (e.g., 16-electrode 4 mm localization is `0.408` in production vs. `0.361` on `ernie_xh`). |
| How reproducible is a personal MRI head build? | Automatic `charm` segmentation is not bit-reproducible: rebuilding `IXI002` shifted node count by `−0.7%`, circumference `559.04 → 559.15 mm`, and 8-electrode scores `0.6042 / 0.1908 / 0.1725 → 0.6042 / 0.1903 / 0.1902` (~1.8-point localization shift). Since 0.3.0, source-reciprocity table builds run in ~146 s (3 workers on `ixi230`, vs. 919 s node-load, `3.2e-13` relative difference). |
| What does searching on another head establish? | It optimizes directly on that head's mapped Ernie bank under the cross-head protocol (data priors disabled). On `ixi002` (8 electrodes, `AL + AR`, 35 mm): `R_field = 0.6259`, `R_loc = 0.2170` (95.2% AL / 91.5% AR candidates kept). Run a `heads` study to test transfer to other subjects. |

## Open items

Three items from the [early validation plan](historical-studies.md#early-validation-plan) remain open:

- **Population confidence bounds:** lower 95% bootstrap bounds across ≥ 100 independent test heads (current `heads` studies measure spread across 11 heads).
- **Certified radius–performance curves:** exact packing/upper-bound certificates for every radius cap.
- **Anatomical review of low-hair masks:** verifying coordinate masks against real hair-distribution and attachment anatomy.

## Single-layout readings

The tables below show one compact layout (`AL + AR`, radius ≤ 35 mm). Because `ernie_xh` uses cross-head source sampling, its scores (`0.708 / 0.202 / 0.458–0.496`) differ from production Ernie (`0.704 / 0.198 / 0.325`); always use `ernie_xh` as the cross-head baseline.

Across the 11 heads of the cross-head study (`ernie_xh` + 10 IXI heads; [data and reproducibility](data-and-reproducibility.md#optional-scenario-tables-and-head-packages)), Type-7 quantiles:

| Metric | Median | P10 | P90 | `ernie_xh` |
| --- | --- | --- | --- | --- |
| Field | 0.697 | 0.680 | 0.714 | 0.708 |
| Sensitivity | 0.200 | 0.181 | 0.215 | 0.202 |
| Localization, seed 42 | 0.371 | 0.305 | 0.459 | 0.459 |
| Localization, seed 1234 | 0.382 | 0.324 | 0.454 | 0.458 |
| Localization, seed 2026 | 0.368 | 0.349 | 0.451 | 0.496 |
| Median error, compact | 19.0 mm | 17.8 mm | 19.5 mm | 19.2 mm |
| Median error, standard64 | 11.7 mm | 11.2 mm | 12.4 mm | 12.4 mm |

Per head, `R_field` spans `0.658` (IXI017) to `0.758` (IXI019) and `R_loc` spans `0.293` (IXI002, seed 42) to `0.496` (`ernie_xh`, seed 2026). On localization, `ernie_xh` sits at or above the cross-head P90 for all three seeds, so Ernie alone overstates localization relative to the other heads, whereas field and sensitivity fall near the middle.

Under skull-conductivity mismatch (data from perturbed head, inversion with nominal Ernie):

| Data-generating head | Field | Sensitivity | Localization | Median error |
| --- | --- | --- | --- | --- |
| Matched (nominal) | 0.704 | 0.198 | 0.325 | 18.4 mm |
| `skull_x0.5` | 0.755 | 0.237 | 0.271 | 22.5 mm |
| `skull_x2` | 0.607 | 0.159 | 0.429 | 17.8 mm |

## Installation and portability

The local app (`eeglayoutlab serve` and CLI) supports **Apple Silicon macOS** (macOS 14+) and **Linux x86_64** (`glibc >= 2.28`). Conda installs bundle the built frontend and numerical runtime without Node.js; source checkouts need Node.js 22.18+ for `webapp/` and use `.runtime/simnibs-4.6.0` (macOS) or `.runtime/compute-linux-64` (Linux).

Linux checks on Docker Ubuntu 24.04 (`linux/amd64`) and physical Ubuntu 26.04 x86_64 matched all 24 scores of Examples 1–3 within `1e-6`, with max differences vs. Apple Silicon macOS of `4.1e-14` (container) and `3.5e-14` (physical). Direct SimNIBS FEM runs on Apple Silicon macOS only; native Windows and Intel macOS are unsupported.

## Recording verification

Use the test tiers in [CONTRIBUTING.md](../CONTRIBUTING.md). When reporting a verification run, record commit hash, data-manifest SHA-256, OS/arch, Python/Node versions, command, pass/skip counts, and native runtime identity for FEM-dependent checks. Changes to source sampling, conductivity, admissibility, noise models, scoring, or search budgets require updated scientific identities.
