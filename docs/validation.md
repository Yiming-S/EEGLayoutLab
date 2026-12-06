# Validation scope

Software checks, within-model numerical checks, and validation on independent data answer different questions. Passing an installation check establishes that required components can be found and inspected; it does not establish scientific convergence or participant-level validity.

## Production results

The application retains 30 fixed-area conditions from the current Ernie model: 1/2/3/4/6 regions, whole-scalp/low-hair proxy domains, and 60/120/180 cm² total-area caps. Their production scores use the recorded 4,096-source dictionary and 256 generation sources. The selected fixed branch and the original coordinate ordering are retained with the records.

A separate evaluation using 512 new sources exists outside the production scoring path. Those results do not replace the application's default scores. The compact application data bundle is not the complete archive of that validation campaign.

Historical radius studies, current local radius jobs, fixed-area results, imported-coordinate evaluations, edited layouts, and reception scenarios retain distinct protocols. A score copied from one of these contexts does not qualify a different layout or source condition.

## Retained protocol file

[`webapp/public/data/experiment_protocol_v2.json`](../webapp/public/data/experiment_protocol_v2.json) is retained in its original form and contains historical research-planning fields, including `TBD` values, status labels, and planned validation stages. The current application uses only its `anatomical_preset_matrix` to construct placement presets. Those historical fields are not a current validation-status report. Read the production scope above and each result's recorded protocol when interpreting the application; do not infer current readiness or completed validation from the old file's `TBD` or `status` values.

## Established limits

| Question | Scope supported by this release |
| --- | --- |
| Do the files match the data manifest? | The bundle verifier checks bytes and SHA-256 against the checked-in inventory. |
| Do the numerical routines and services behave as specified? | The supplied tests exercise mathematical identities, input checks, queue behavior, result integrity, and compatibility. The outcome must be recorded for the tested checkout and environment. |
| Are the production scores from independent heads? | No. They use the single Ernie template. The optional `heads` study evaluates fixed coordinates on other segmented heads; it describes spread across those heads under one mapping and default conductivities, not a population bound. |
| Are generation sources separate from the inverse dictionary? | Yes for the recorded localization protocols. Generation and inversion share head-model assumptions unless an evaluation names a conductivity scenario. |
| Is sensitivity to skull conductivity established? | Partly. Two named scenarios (skull ×0.5 and ×2) generate data from a mismatched head and invert with the nominal one. Other tissues, anisotropy and geometry errors are not covered. |
| Do correlated-noise scores replace the independent-noise scores? | No. They are optional protocols under declared covariance models; the production scores keep independent noise. |
| Has volume-mesh convergence been established? | No. The available checks do not establish convergence across qualified volume-mesh levels. |
| Has continuous/global layout optimality been established? | No. Search is bounded (since 0.3.0 by a fixed work budget) and uses a finite candidate surface representation. |
| Does a search give the same layout on every machine? | Since 0.3.0, yes for a search that ends by itself or at its work budget, for the same request, code, data and numerical runtime: the budget counts work, not time. The heaviest request checked, {6 regions, 80 mm, whole surface, adaptive, composite}, stopped at 12,077,480 units with the same layout and objective (0.9034253) at a load of about 2.5 (73 s of search) and of about 13 (87–88 s), and two runs at once gave byte-identical results apart from elapsed times. Before 0.3.0 a search that reached the 135 s deadline depended on the machine's speed and load. A search the run's time limit cuts first still does; it is flagged (`diagnostics.search_stop.deadline_reached`) and never saved to the result library. |
| Are ECG/EOG fields physiologically validated? | No. Reception interference fields are declared scenario assumptions. |
| Are human EEG, MI/P300 classification, or wearable performance validated? | No. Those outcomes are outside the supplied evidence. |
| Are the hardware sizing values sourced? | No. The S/M/L panel's mount limits (3.5/2.5 mm and 9/6.5 mm), its sizes and P10/P50/P90 tags (54.0/57.2/60.5 cm) and its three-size tier factor (0.34) are example values with no published source. A manufacturer replaces them with its own; the panel marks the mount limits, the sizes and the tier factor separately as example, partly example or user values, and its exports record the values, those markers and which values were changed. Its strokes and drifts come from a geometric morph of the layout to each size, not from measured heads or devices. |

Independent-head validation remains incomplete. Neither additional noise repetitions nor new source locations within Ernie increase the number of independent heads. The IXI-derived head packages come from automatic charm segmentations of healthy adults. Their segmentation quality is not reviewed manually, and their scalp positions come from an MNI mapping of Ernie coordinates, not from measured electrode positions.

## Layouts of 8 to 64 electrodes (plan 0005)

Release 0.3.0 scores layouts of 8 to 63 electrodes as well as 64, with search seeds, sweeps, session robustness, nearest heads and personal heads ([plan 0005](design/0005-k-channel-workflow-plan.md); the numbers below come from its recorded checks). Every ratio keeps the 64-electrode `standard64` as its denominator.

| Question | Scope supported by this release |
| --- | --- |
| Do scores of 8–63 electrodes use the same definitions as the 64-electrode scores? | Yes for field and sensitivity: a search and an evaluation of the same 8 or 16 coordinates agree to a relative 1.8e-16 and 1.3e-14 in field, and exactly in sensitivity. Localization differs by design (decision K3): the search draws its noise from a seed derived from the request, the evaluation from its own seeded stream. Seeds 1–5 of the 8-electrode evaluation give 0.186–0.216 (SD 0.013), against the search's 0.2068. |
| Is a search result stable across search seeds? | Field nearly is: over seeds 0–2 it ranges over 1.4e-15 for 8 electrodes at 35 mm and 0.00034 for 16 electrodes at 35 mm. Localization is not: over the same seeds it ranges over 0.014 (8 electrodes, 35 mm), 0.031 (8, 30 mm), 0.045 (16, 30 mm) and 0.041 (16, 35 mm), and the 24-electrode layout at 45 mm gives 0.400–0.441. A single seed's localization is one draw. Compare layouts by the mean and range over seeds, as sweeps and the Pareto view report them, and do not rank layouts whose ranges overlap. |
| Does a sweep find the best layout? | No. A sweep runs the radius search for each listed combination and reports each one; it neither ranks them nor searches between the listed values. At spacings above 4 mm, the capacity check refuses a combination above a region's upper bound before it runs; a combination below the bound may still end without a layout, which does not prove that none exists. |
| What does session robustness `standard/2` establish? | The retention of one layout on the Ernie template at 20 dB under single and random electrode dropout, unequal electrode noise and, with the scalp-node table, cap re-placement, each from seeded draws. The random levels remove `ceil(K/8)` and `ceil(K/4)` of the K electrodes, against the same fraction of the reference's 64 (8 and 16 for K = 8). For the 8-electrode layout of example 4: 0.629 nominal, 0.589 after losing its worst single electrode, a median of 0.557 with 2 of 8 removed. These are modelled perturbations, not measured session outcomes, and they are computed on Ernie only. The protocol is defined in [Model and metrics](model-and-metrics.md#layouts-of-8-to-63-electrodes-standard2). |
| What do the nearest heads establish? | The spread of one layout's scores over the three packaged heads whose circumference and cephalic index are closest to a subject's, under the cross-head protocol. They are not the subject's own scores and not a population bound: the candidates are automatic segmentations of ten IXI adults, chosen by two measurements. Compare them with the Ernie row on `ernie_xh`, not with the production Ernie score: for the 16-electrode example at 4 mm, the protocol alone accounts for about 4.7 localization points (0.408 in production, 0.361 on `ernie_xh`). |
| What does a personal head from MRI establish? | Scores of a layout on one automatic charm segmentation of one person's T1 (and optional T2) scan, under the same cross-head protocol as the IXI heads. The segmentation is not reviewed, and charm is not bit-reproducible. Rebuilding IXI002 from its own scans as a personal head changed the mesh by −0.7 % of its nodes, the circumference from 559.04 to 559.15 mm and the cephalic index from 82.163 to 82.161; the 8-electrode layout scored 0.6042 / 0.1903 / 0.1902 (field / sensitivity / localization) on the rebuild against 0.6042 / 0.1908 / 0.1725 on the published `ixi002`. In this single rebuild, localization changed by about 1.8 percentage points. This shows that some variation can come from the automatic head build. One rebuild does not establish a general threshold for differences between heads. That build took about 55 min under load (charm 1,935 s, package 147 s, scalp-node table 1,053 s), peaked at 14.9 GiB resident memory in charm and 24.8 GiB in the table, and takes 1.79 GiB on disk. Since 0.3.0 a new head's table is built by source reciprocity: `ixi230`'s took 146 s with three workers against 919 s for its node-load build and differs from it by 3.2e-13 relative. |
| What does a search on another head or a personal head establish? | That the layout was searched and scored on that head: the search derives the head's bank when it loads (about 3 s) from Ernie's candidates mapped onto the head, searches it and scores the layout there under the cross-head protocol. Data priors are refused on other heads (decision K12). For 8 electrodes in AL + AR at 35 mm on `ixi002`: field 0.6259, localization 0.2170, with 95.2 % of AL's and 91.5 % of AR's Ernie candidates kept. Re-evaluating the layout on the same head reproduces field within 1e-15 and sensitivity exactly; localization differs (K3), as on Ernie. It does not establish that the layout transfers to other heads: a `heads` study of the layout is the test for that, and on a personal head the build variation of the row above applies. Adding these searches changed no existing request key; version 0.3.0's identity changes later changed every search key ([changelog](../CHANGELOG.md)). |

## Open items

This page replaces the validation plan written for the early protocol, which is kept as a record in [historical studies](historical-studies.md#early-validation-plan). Three items of that plan remain open:

- **Population confidence bounds.** The plan required the lower 95% confidence bound of each relative metric to reach AR, with heads as the bootstrap unit and at least 100 independent locked test heads. Acceptance is still a point estimate on one head. The `heads` study describes the spread over 11 heads and is not such a bound. Nearest heads and personal heads add segmented heads, not independent validated ones, so the independent-head limit above still holds.
- **Certified radius–performance curves.** The plan asked for the smallest radius cap with a verified passing layout, with geometric infeasibility shown by packing bounds or a complete proof and performance infeasibility by an upper bound. Searches report the best layout found within their budget and certify neither.
- **Anatomical review of placement regions.** Ear-adjacent, forehead, periorbital and low-hair regions are coordinate masks. Hair distribution and electrode attachment have not been reviewed.

## Single-layout readings

The readings below are for one compact two-region layout (AL + AR, radius ≤ 35 mm). They are not population results.

`ernie_xh` packages Ernie under the cross-head protocol, whose source sampling differs from the production sources. Its scores for this layout therefore differ from production: field 0.708 against 0.704, sensitivity 0.202 against 0.198, and localization 0.458–0.496 across noise seeds 42, 1234 and 2026 against 0.325. Cross-head comparisons must use `ernie_xh` as the Ernie baseline, not the production score.

Across the 11 published heads (`ernie_xh` and ten IXI heads; IXI014 and IXI016 are not published, see [data and reproducibility](data-and-reproducibility.md#optional-scenario-tables-and-head-packages)), one `heads` study was run per noise seed, with independent noise and default conductivities. Each score is relative to standard64 mapped to the same head, so standard64 reads 1 on every head. Quantiles are across heads (type 7):

| Metric | Median | P10 | P90 | `ernie_xh` |
| --- | --- | --- | --- | --- |
| Field | 0.697 | 0.680 | 0.714 | 0.708 |
| Sensitivity | 0.200 | 0.181 | 0.215 | 0.202 |
| Localization, seed 42 | 0.371 | 0.305 | 0.459 | 0.459 |
| Localization, seed 1234 | 0.382 | 0.324 | 0.454 | 0.458 |
| Localization, seed 2026 | 0.368 | 0.349 | 0.451 | 0.496 |
| Median error, compact | 19.0 mm | 17.8 mm | 19.5 mm | 19.2 mm |
| Median error, standard64 | 11.7 mm | 11.2 mm | 12.4 mm | 12.4 mm |

Field and sensitivity do not depend on the noise seed. Median errors are for seed 42; the other seeds change them by at most 0.3 mm. Per head, field ranges from 0.658 (IXI017) to 0.758 (IXI019), and localization from 0.293 (IXI002, seed 42) to 0.496 (`ernie_xh`, seed 2026). For localization, `ernie_xh` is at or above the cross-head P90 for all three seeds. A localization score read on Ernie alone therefore overstates this layout's localization on the other heads; field and sensitivity on Ernie lie inside the cross-head range.

Under skull-conductivity mismatch the data come from the scenario head and the inversion keeps the nominal model (see [Model and metrics](model-and-metrics.md#model-mismatch-and-other-heads)):

| Data-generating head | Field | Sensitivity | Localization | Median error |
| --- | --- | --- | --- | --- |
| Matched (nominal) | 0.704 | 0.198 | 0.325 | 18.4 mm |
| `skull_x0.5` | 0.755 | 0.237 | 0.271 | 22.5 mm |
| `skull_x2` | 0.607 | 0.159 | 0.429 | 17.8 mm |

## Installation and portability

The maintained local application (`eeglayoutlab serve` and the `eeglayoutlab` command line) targets **Apple Silicon macOS** (macOS 14 or newer) and **Linux x86_64** (glibc 2.28 or newer). Conda installations bundle the pre-built web interface and numerical runtime without requiring Node.js; source checkouts require Node.js 22.18.0 or newer to build `webapp/` and use either the macOS SimNIBS runtime (`.runtime/simnibs-4.6.0`) or the table-backed Linux runtime (`.runtime/compute-linux-64`). It is a browser application served over loopback, not a signed desktop `.app` or DMG.

The historical Linux checks covered examples 1–3 on containerized `linux/amd64` Ubuntu 24.04 and physical Ubuntu 26.04 x86_64 hardware. Both runs matched the 24 expected scores within `1e-6`. The maximum differences against Apple Silicon macOS were `4.1e-14` in the container and `3.5e-14` on the physical machine. See [source installation](source-installation.md#linux-x86_64) for the environment and commands. Direct SimNIBS finite-element solves in the maintained application use the Apple Silicon macOS native runtime. Native Windows and Intel macOS remain unsupported and untested.

## Recording verification

Use the commands in [CONTRIBUTING.md](../CONTRIBUTING.md). For a reported test result, record the commit or source identity, data-manifest SHA-256, operating system and architecture, Node/Python versions, command, completion status, and skipped tests. Record native runtime identity for FEM-dependent checks.

The ordinary test suite is separate from opt-in existing-bank integrations and interactive jobs. Jobs can create new results. Do not report skipped real-data checks as passed, or interpret a small numerical unit test as a new FEM validation.

Changes to source sampling, conductivity, geometry admission, the noise model, scoring, or search budgets require new scientific identities and a description of the changed scope. UI translation, formatting, and acceptance-threshold changes do not on their own create new scientific evidence.
