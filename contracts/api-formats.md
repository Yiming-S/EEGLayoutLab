# Current application API formats

## Transport version and errors

JSON API responses include `X-EEG-API-Version: 1`. Existing endpoints remain
unchanged. A missing header is accepted for older servers; a different explicit
version requires a compatible client. Errors retain the existing `error` string
and add a stable `code`: `invalid_request`, `authentication_required`,
`request_forbidden`, `not_found`, `method_not_allowed`, `compute_busy`,
`request_too_large`, `unsupported_media_type`, `queue_limited`, `internal_error`,
or `service_unavailable`. HTTP status remains authoritative for transport retry
decisions. These transport codes do not replace scientific result validation.

Contract documentation version: `eeglayoutlab-api-formats/1`.
This documents the existing endpoints; it does not add a new `/api/v1` route or
change stored protocol identifiers.

## Requests

Requests with JSON bodies use JSON objects. The personal-head MRI upload uses
an `application/octet-stream` body with `Content-Length`. The Python service
(`eeglayoutlab serve`) requires its session cookie on API requests and, on
writes, a same-origin request and `X-EEG-Compute-Token`, the token from health. A request without the
cookie, such as one from a tab of an earlier run, gets `401` with code
`authentication_required`; the interface then asks to run the `eeglayoutlab`
command again. The legacy Node host validates origin, the token and anonymous
task ownership instead. These controls are separate from the request data
formats below.

| Service | Required fields | Rules |
| --- | --- | --- |
| `/api/data-status` | *(GET only)* | Python service only. Returns `eeglayoutlab-data-status/1`: `{schema, installed_form, cache_only, base_ready, base_present, base_total, scalp_node_table_ready, direct_fem_available, coordinate_evaluation_ready, heads, scenarios, downloadable_packages}` so the browser renders copyable `eeglayoutlab data install` commands (adding `--from "/path/to/model-mirror"` when required packages are not in `downloadable_packages`, and `--compose` for a source checkout). |
| `/api/record-labels`, `/api/record-labels/<id>` | *(GET; PATCH `{preset_id?, name?}`)* | Python service only (plan 0005 slice 2). Workspace-local record names and scenario-preset tags (`eeglayoutlab-record-labels/1`, `<workspace>/annotations/record-labels/<64 hex>.json`); never enters scientific requests or cache keys. |
| `/api/local-compute` | `region_count`, `radius_mm`, `mode` | Counts: 1, 2, 3, 4, 6. Radius: 15–80 mm in steps of 5. Mode: `whole_surface`, `low_hair`, or `preset`. Optional `electrode_count`, `allocation_mode`, `objective_mode`, `noise_model`, `data_prior`, `min_spacing_mm`, `seed_index`, `head_id`. A Python service submission may add the run option `time_limit_seconds`, which is not a request field (below). |
| `/api/source-reception`, legacy | `record_id`, `brain_region`, `waveform`, `artifact_scale`, `seed` | No `mode` field. Record is a lowercase 64-character hexadecimal identifier. |
| `/api/source-reception`, version 2 | `record_id`, `mode`, mode-specific source field, `waveform`, `artifact_scale`, `seed` | Mode selects exactly one source field, described below. Optional `region_definition` must equal `dk40-six-roi-v1`. |
| `/api/local-compute/capacity` | the `/api/local-compute` request | Answers how many electrodes each region holds at the request's `min_spacing_mm`; reads and writes nothing else (below). |
| `/api/radius-sweeps`, create and preview | `electrode_counts`, `radii_mm`, `regions` | Python service only (below). Counts: 1–7 of the radius counts; radii: 1–14 of the radius values; regions: 1–36 sets, each `{mode, region_count, mask_codes}` of the radius rules. Optional `title`, `notes`, `data_priors` (1–4, `null` the area prior), `seed_indices` (1–10 of 0–9, `[0]` when absent), `noise_model`, `allocation_mode`, `objective_mode`, `min_spacing_mm`, `time_limit_seconds` (a run option, below). At most 500 combinations. No other fields. |
| `/api/design-evaluation` | `action`, `design`, `radius_mm`, `seed` | Action: `evaluate` or `perturb`. Perturbation radius: 3, 6, 10 mm. Seed: integer 0–9999. Optional `min_spacing_mm`. |
| `/api/electrode-editor`, preparation | `action`, `parent_id` | Action: `prepare`. Parent is a lowercase 64-character hexadecimal identifier. |
| `/api/electrode-editor`, evaluation | `action`, `parent_id`, `parent_digest`, `seed`, `slots` | Action: `evaluate`. Parent identity and digest are lowercase 64-character hexadecimal identifiers; the digest is that of the parent's layout (below). Seed: 2026. Slots: one per parent electrode, 8 to 64. |
| `/api/robustness-studies` | `protocol`, `design`, `cases` | Protocol: `noise_seeds`, `grid_displacements` or `heads`. 1–12 cases of `seed` and `radius_mm`, plus `head_id` in a cross-head study. Optional `title`, `notes`, `noise_model`, `conductivity_scenario`, `min_spacing_mm`. |
| `/api/projects`, create | `title`, `owner_name` | Optional `notes`. Title at most 200, name at most 120, notes at most 8000 UTF-16 units, without control characters other than tab and line breaks; title and name not blank. Texts are trimmed. No other fields. |
| `/api/projects/<id>`, change | `revision` and at least one of `title`, `owner_name`, `notes`, `workflow` | `revision` is the project's current revision, a positive safe integer. `workflow`: `reference_entry_id`, `candidate_entry_id` (saved layouts of the project, or `null`) and `comparison_href` (`null` or a `/decision?` link of at most 4096 units naming both layouts' records with `a` and `b`, and optionally `ar`, `thresholdMode`, `sensitivity`, `localization`, `p90`). |
| `/api/projects/<id>/entries`, attach | `revision`, `kind`, `record_id` or `receipt_id` | Kind: `layout`, `editor` (with `record_id`, a lowercase 64-character hexadecimal identifier) or `source` (with `receipt_id`, a completed signal task). Optional `annotation_id` (a layout's electrode-name annotation), `title`, `notes`. A layout has 8 to 64 electrodes; a design evaluation of fewer than 64 is an entry since plan 0005 slice 4, and its annotation has one name per point. |
| `/api/projects/<id>/entries/<entry>`, change | `revision` and at least one of `title`, `notes` | Same text rules as the project. |
| `/api/projects/<id>/entries/<entry>`, detach | `revision` | Sent as the body, or as the `If-Match` header. |

For `local-compute`, `source-reception`, `design-evaluation` and
`electrode-editor`, the calculation name above is the route prefix. Submit to
`POST /api/<name>/jobs`, look up an existing result at `POST /api/<name>/lookup`,
and read a receipt at `GET /api/<name>/jobs/<id>`. Cancellation uses
`POST /api/<name>/jobs/<id>/cancel` with no body.

The radius request permits `mask_codes`. Preset mode requires exactly
`region_count` entries drawn from `PL`, `PR`, `AL`, `AR`, `FL`, `FM`, `FR`, `OL`,
`OR`, retaining their supplied order. Free modes permit omission or an empty
array, which the HTTP normalizer omits from canonical output. The Python worker
adds an empty array.

Radius requests also accept three optional layout-search controls, each omitted
from canonical JSON when equal to its default so existing 64-electrode minimax
requests keep their original cache keys:

- `electrode_count`: integer in `8, 12, 16, 24, 32, 48, 64` (default `64`,
  omitted when `64`). Balanced allocation requires `electrode_count >= 2 * region_count`;
  adaptive allocation requires `electrode_count >= 4 * region_count`.
- `allocation_mode`: `"balanced"` (default, omitted) or `"adaptive"` (requires
  `region_count >= 2`).
- `objective_mode`: `"min"` (default `min(R_field, R_sens)`, omitted) or
  `"composite"` (joint mutual-information and dictionary confusion-margin objective).

Other fields are rejected.

Since plan 0005 slice 9 radius, design-evaluation and robustness-study requests
also accept `min_spacing_mm`, the layout's minimum chord distance between
electrode centres: `4` (the default), `6`, `8`, `10` or `12`. Absent, `null` and
`4` are omitted from canonical output, so every earlier request keeps its
canonical JSON and key; another allowed value is the last key of a radius or
design-evaluation request and follows `conductivity_scenario` in a study, which
copies it into each case. Anything else is refused with
`最小电极间距只支持4、6、8、10、12 mm`. The frozen Node host refuses the field
(`tests/schema_parity/divergences.json`). The radius search places electrodes at
least that far apart (its seed excludes the field; provenance records
`minimum_chord_spacing_mm` and `search_seed_excludes_min_spacing_mm`). A design
evaluation checks the coordinates against it after the design's own 4 mm rule
(`最小直线点距需达到{s} mm`), keeps it after surface projection and in every
offset trial, and screens a layout mapped to another head at three quarters of
it (3 mm at 4 mm; the standard64 reference keeps 3 mm). Its library record has
`spacing_mm`, as a radius record has (`4` when the request has none); a radius
record's title adds ` · 最小间距{s} mm`. The electrode editor keeps the spacing
of its parent: a radius record's `min_spacing_mm`, else 4 mm.

Since plan 0005 slice 12 a radius request also accepts `seed_index`, the search
seed and localization noise stream: an integer `0` (the default) to `9`. Absent,
`null` and `0` are omitted from canonical output, so every earlier request keeps
its canonical JSON and key; `1`–`9` (`1.0` is `1`) is the last key, after
`min_spacing_mm`. Anything else (a string, a boolean, `1.5`, `-1`, `10`) is
refused with `搜索种子编号只支持0–9的整数`. The frozen Node host refuses the
field (`tests/schema_parity/divergences.json`). The index enters the search
seed (which the electrode count and the spacing do not), and the layout and the
standard64 reference are localized with noise stream `2026090901 + index`; the
provenance records `search_seed`, `localization_noise_seed` and, for a non-zero
index, `seed_index`, and the worker echoes the request with it. A radius record
keeps the index in its `request` alone (no member of its own) and its title adds
` · 搜索种子{n}`. Such a record is an electrode-editor parent and a
signal-simulation layout as a seed-0 one is.

Since plan 0005 slice 15 a radius request also accepts `head_id`, the head the
candidates are scored on: a head package of the root (`results/v2/heads/<id>`
with its scalp-node table) or a ready personal head of the workspace, at most
40 characters of lowercase letters and digits joined by single `_` or `-`.
Absent and `null` are omitted from canonical output, so every earlier request
keeps its canonical JSON and key; an id is the last key, after `seed_index`.
Anything else is refused with `头模编号无效`, and an id with a `data_prior` with
`数据先验只用于Ernie模板头；在其他头模上搜索只用面积先验`. The frozen Node host
refuses the field (`tests/schema_parity/divergences.json`), and a sweep refuses
it (`扫描配置含未支持字段`). The search maps Ernie's candidate bank onto the head,
keeps the candidates that pass the head's screens and its table, drops a spacing
cover, and scores them with the head's fields and sources; its seed and noise
stream are those of the same request on Ernie. The record keeps Ernie
coordinates: `layout.xyzMm`, `referenceXyzMm` and `candidateBankIndices` are
Ernie's bank positions and indices, and so are the `candidate_bank_indices` of
`diagnostics.initial` and `diagnostics.final` and the trace's `old_bank_row`,
`new_bank_row`, `old_bank_rows` and `new_bank_rows`. `provenance.head_model`
names the head (`head {id}, cross-head search protocol …`), `source_prior` the
head package's quadrature, and `limitations` ends with the cross-head protocol's
line; `candidate_count` stays the size of Ernie's bank.
`provenance.head_search` is `{schema: 'head-radius-search/1', head: {head_id,
package_sha256, dataset, source_protocol, gauge_node_one_based, source_qa,
admission, mapping, table_id, protocol}, spacing_mm, share_floor, candidates: {ernie_allowed, kept,
kept_sha256, dropped: {projection_over_10mm, head_inadmissible, outside_table,
spacing_cover}, spacing_conflict_pairs}, regions: [{site, ernie_candidates,
kept_candidates, share}], layout_on_head: {minimum_spacing_mm,
maximum_projection_mm} | null}`, without a path. Before it searches, the task
fails (nothing is cached) when a site keeps fewer candidates than the electrodes
it must hold (`头模 {id} 上 {site} 区只剩 {n} 个候选电极位置，少于该区需要的 {k}
个电极；此配置不在该头模上搜索`), when a site keeps less than 80% of its Ernie
candidates (`头模 {id} 上 {site} 区只保留了 {p}% 的候选电极位置（下限80%）；此配置不在该头模上搜索`,
`p` rounded down to one decimal) or when the head's mapped standard64 reference
fails the mapping screen (`头模 {id} 上映射后的标准64参照未通过映射筛选；该头模不用于搜索`).
A head without a published table is refused with `该头模或其头皮节点表尚未预计算`,
a personal head not ready in this workspace with
`该个人头模不在此工作区或尚未构建完成`. The capacity answer is Ernie's. The
library keeps the head in the record's `request` alone and ends its label with
` · 头模：{id}` (a personal head by its id). A head search is neither an
electrode-editor parent nor a signal-simulation layout (a project's layout
snapshot has `simulation: false`), and it compares with evaluations on its head,
in the service, the interface and `eeglayoutlab pareto`.

Since optimization batch 3 (0.3.0) the Python service also takes the run's time
limit, `time_limit_seconds`, beside the request members of a radius submission
(`POST /api/local-compute/jobs`): the search's wall-clock safety net in whole
seconds, `30` to `900`. The search itself stops at a fixed work budget (below),
so the limit matters only for a search that has not reached it by then. Absent,
`null`, `135` and `135.0` are the default and dropped; another integer (`300.0`
is `300`) is kept as the submission's last member. Anything else is refused with
`400` `时间上限须为30–900秒的整数`. It is a run option, not a request field: it
enters no request, key, stored request or result `request`, and
`normalize_request` (`/api/normalize/radius-search`) still refuses it with
`配置含未支持字段`, as the frozen Node host does. A lookup
(`/api/local-compute/lookup`) and `/api/local-compute/capacity` accept a valid
one and ignore it. The queue keeps a non-default limit in the receipt as
`run: {time_limit_seconds}`, also in `queue.json` across restarts, and gives it
to the worker at dispatch. The Python-only format `radius-submission`
(`registry.SERVICE_FORMATS`, OpenAPI schema `RadiusSearchSubmission`,
`POST /api/normalize/radius-submission`) describes this body.

`POST /api/local-compute/capacity` takes the body of a radius lookup and answers
`200` with `{spacing_mm, radius_mm, available, verdict, message, regions,
total}`: `regions` lists `{site, required, lower, upper}` per region in the
submitted (catalog) order, `site` a mask code or the free mode, `required` the
balanced count or `null` under adaptive allocation, `lower` a count one region
of that site can be built with and `upper` a count none can exceed (`null` at 64
or more), from `configs/radius_capacity.json`
(`scripts/build_radius_capacity.py`); `total` is `{required, lower, upper}` over
the regions. `verdict` is `regions_fit` (every region on its own has room for
its share), `uncertain` (the regions need more than the table's construction
placed) or `refused`, with the refusal's `message`. Only `refused` is certain:
the bounds are per site, so under `regions_fit` too the search may construct no
layout (the regions keep the spacing between them and their common radius
shrinks when they would touch; FL + FR at 60 mm, 10 mm and 64 electrodes is
`regions_fit` and finds none). A 4 mm request, or a root
whose bank and surface-admission pointers differ from those the table names, is
`available: false` with `verdict`, `message` and `total` `null` and no
`regions`. A request the normalizer refuses is `400`. A radius submission the
table refuses is `400` with the same message (`最小间距10 mm、半径20 mm时，AL区最多容纳10个电极（容量上界），本次需要11个。…`);
a lookup is never refused, and no 4 mm request is.

Radius and design-evaluation requests also accept an optional `noise_model`.
Absent means the production model, independent equal-variance electrode noise;
`{"kind": "iid"}` is accepted and omitted from canonical output, so default
requests keep their original canonical JSON and cache keys. Allowed presets:

- `{"kind": "spatial", "rho": 0.5, "length_mm": 10 | 20 | 40}`: spatially
  correlated electrode noise with Gaussian correlation over electrode distance
  and unchanged per-electrode variance. Radius search and design evaluation.
- `{"kind": "brain_background", "fraction": 0.5}`: half of the reference noise
  power is cortical background activity. Design evaluation only; it changes
  localization, not field reconstruction or amplitude, so radius search rejects it.
  Only the total noise power at the reference matches the 20 dB sensor noise:
  the background is 0.005 times the signal source prior and concentrated in a
  few directions, so most whitened directions carry less noise and absolute
  localization errors are smaller than under independent noise. Compare
  reference-normalized ratios across noise models, not absolute errors.

Fields must match a preset exactly (`rho` and `fraction` are numbers, `length_mm`
an integer). A robustness study may set one top-level `noise_model`, applied to
every case. Signal simulation and the electrode editor keep independent noise
and do not accept layouts searched or evaluated under another model.

Design evaluation with `action: "evaluate"` also accepts an optional
`conductivity_scenario`, the name of a scenario in
`configs/conductivity_scenarios.json` (`skull_x0.5` or `skull_x2`). Absent means
the matched model. With a scenario, the data come from that scenario's
scalp-node table while reconstruction and localization keep the nominal model;
the result's provenance records the matched scores under `model_mismatch`.
Perturbation requests reject it. A robustness study may set it for the
`noise_seeds` protocol. Such evaluations are not offered to signal simulation.

Design evaluation with `action: "evaluate"` also accepts an optional `head_id`,
a lowercase package identifier (`[a-z0-9]` words joined by `_` or `-`, at most
40 characters) naming a head package under `results/v2/heads/`. Absent or empty
means the production Ernie head and is omitted from canonical output. With a
head, the coordinates and the standard64 reference are mapped from Ernie through
MNI onto that head and scored with its own sources and scalp-node table at
default conductivities. It cannot be combined with `conductivity_scenario`, and
perturbation requests reject it. `GET /api/design-evaluation/heads` lists the
packages whose table is published. The robustness `heads` protocol takes cases
`{head_id, seed, radius_mm}` with one radius, one seed shared by every case and
each head at most once. Each `heads` case stores its own `identity_sha256`,
since different heads read different packages and tables, and the study
`identity_sha256` is the SHA-256 of the ordered case identities. `noise_seeds`
and `grid_displacements` studies keep one shared study identity. Such
evaluations are not offered to signal simulation or to the decision page.

`GET /api/design-evaluation/head-measurements` (plan 0005, slice 13; Python
service only) gives the circumference and cephalic index that the
personalizer's nearest-heads panel compares with a person's:
`{schema: "eeglayoutlab-head-measurements/1", definition:
"standard64-equator/1", scales: {circumference_mm: 17, cephalic_index: 3.5},
ernie, heads}`. A measurement is `{circumference_mm, cephalic_index, length_mm,
breadth_mm}`, unrounded, taken on a standard64 in BioSemi64 order (definition
and values in [Model and metrics](../docs/model-and-metrics.md#head-measurements-and-nearest-heads)).
`ernie` measures the `reference_xyz_mm` of the forward bank that
`results/v2/current_multiregion_bank.json` names, or is `null` when the bank no
longer has the pointer's `sha256` or cannot be read. `heads` lists the heads of
`GET /api/design-evaluation/heads` in the same order, each `{head_id, dataset,
subject, same_subject_as_ernie, measurements}`: the first three as `/heads`
gives them; `same_subject_as_ernie` is the package's
`mapping.same_subject_as_ernie` when it is a boolean, else `null`;
`measurements` is that of the head's mapped standard64 (`mapping.npz`
`reference_xyz_mm`) when the file still has the digest `package.json` records
under `files`, else `null`, and such a head stays listed. Measurements are
cached by file digest; nothing is written and no key changes. The frozen Node
host has no such route, so it has no Node parity and no `divergences.json`
entry (as the sweeps of slice 11), and like the other library routes it is not
in the OpenAPI document; `/heads` keeps Node's bytes. A path below it answers
404 `未知设计评价接口`, and a failure to list the heads 500 `计算记录无法读取`.

Design evaluation with `action: "evaluate"` also accepts an optional
`robustness`: `"standard/1"` for a 64-point design, `"standard/2"` for a design
of 8 to 63 points (plan 0005, slice 6); absent, `null`, `false` or empty
means no robustness block and is omitted from canonical output. It cannot be
combined with `conductivity_scenario` or `head_id`, and perturbation requests
reject it. The result then carries `robustness`: `dropout` (`single` with 64
values and the reference summary; `random` for 2, 4 and 8 removed electrodes),
`impedance` (log SD 0.5 and 1.0) and `replacement` (`status: "completed"` with
levels 5 and 10 mm, or `status: "unavailable"` with a `reason`). Each summary
holds `median`, `p10`, `minimum` and `count`. A `standard/2` block has the same
fields and `protocol: "standard/2"`, with K values in `dropout.single.candidate`
and two `random` levels, for `removed` = ceil(K/8) and ceil(K/4) of the layout's
electrodes, each with `reference_removed` = floor(64 removed / K + 1/2) of the
reference's; it names no electrode count, which is the design's. A design of
fewer than 64 points with `standard/1` is refused with
`少于64点的布局使用稳健性协议standard/2`, a 64-point design with `standard/2`
with Node's `不支持的稳健性协议`. Only such requests add
`src/compact_eeg/workflows/design_robustness.py` to the identity, so other
requests keep their keys. Library records of such evaluations carry a
`robustness` summary of the medians and remain default-protocol records. See
[Model and metrics](../docs/model-and-metrics.md#cross-session-robustness).

Radius and design-evaluation requests also accept an optional `data_prior`,
the `request` value of an `eeg-data-prior/1` file:
`{"region_gain": [7 numbers], "rho": number, "length_mm": integer | null}`.
`region_gain` follows `frontal`, `central`, `parietal`, `occipital`,
`temporal_left`, `temporal_right`, `other` (atlas `dk40-six-roi-v1`), each a
positive number with at most 4 significant digits in [0.001, 1000]. `rho` lies in
[0, 0.95] with at most 2 decimals; `length_mm` is `null` exactly when `rho` is 0,
otherwise one of 5, 10, 15, 20, 30, 40. Any other form is rejected, not rounded.
The prior multiplies each dictionary and generation source's area weight by its
region's gain and replaces the noise model by `(1 − rho) I + rho exp(−d²/2L²)`,
so `noise_model` and `head_id` are rejected with it. The radius search seed
excludes it. Only such requests add `src/compact_eeg/workflows/data_prior.py`,
`src/compact_eeg/workflows/eeg_recording.py` and
`webapp/public/models/ernie/source-roi.json` to the identity. Records under a
prior are compared only with records under the same prior and are not offered to
signal simulation or the electrode editor. The result's provenance records
`source_prior: "data_prior_region_gains_on_area_weights"` and `data_prior`
(the value and its 16-character `id`). See
[Model and metrics](../docs/model-and-metrics.md#data-derived-source-prior).

The command line writes three file formats for recorded EEG; none is an HTTP
request:

- `eeg-covariance-summary/1` (`eeg-summary`): `label`, `source` (`format`, `file`,
  `bytes`, `sha256`, `sampling_rate_hz`, `duration_s`, `segment_count`),
  `mapping_id` of the cap positions, `channels` (10-05 names), `input_labels`,
  `xyz_mm` (Ernie native), `skipped_channels` and `bad_channels` with reasons,
  `processing` (band, notches, epoch length and stride, filter, reference and
  rejection rules), `epochs` (`total`, `analysed`, `used`, `rejected`), `unit`
  `"uV^2"` and `covariance`, the average-referenced channel covariance.
  New summaries add `source.files` with `role`, `file`, `bytes`, and `sha256`
  for the entry file and any external sample file, in that order. The legacy
  `source.file`, `source.bytes`, and `source.sha256` still describe the entry.
  `source.recording_sha256` equals the entry digest for a single-file input.
  For multiple files it hashes the UTF-8 JSON object with `schema` set to
  `eeg-recording-inputs/1` and `files` listing the `role`, `bytes`, and `sha256`
  of each file, using sorted object keys and no whitespace.
- `eeg-data-prior/1` (`prior`, or browser functional-prior export): `id`,
  `request` (the `data_prior` value), `regions`, `atlas`, and `fit`. Files fitted
  from EEG covariance summaries by `eeglayoutlab prior` carry in-sample residuals
  of the prior and area prior, fitted gains before shrinkage, `shrinkage`,
  `cross_validated`, `held_out` leave-one-out residuals, `per_summary`, `channels`,
  `channels_outside_table`, `summaries_excluded`, `inputs`, `band_hz`,
  `channel_model` and `provenance`. Files exported in the browser from cognitive
  scenario presets, MNI152 peak tables or 3D NIfTI statistical volumes carry
  `origin: "scenario_or_fmri"`, `label`, `channels: []` and
  `fit: {kind: "scenario_or_fmri", fitted_region_gain}` without fabricated EEG
  covariance residuals; both forms are accepted by `--data-prior` and the browser.
- `eeg-channel-subset/1` (`channels`, or Analysis → Channel Subsets `/channels`): `universe`,
  `counts`, `training`, `test`, `test_skipped`, `prior`, `methods` (`data`,
  and with a prior `data_prior` and `area_prior`: the greedy `order` and, per
  count, `channels`, `train_error` and `test_error` with `mean`, `median`, `p10`,
  `p90`), `standard_10_20`, `random` (draws, seed and per-count error
  distributions) and `definition`.

The browser also exports two offline geometry and CAD reference formats (JSON and `# schema=...` CSV header comments); neither is an HTTP request or a scored layout record:

- `eeg-personalized-montage/1` (Layout → Coordinate Import `/coordinates`, geometric head fit): `name`, `coordinate_system` (`"subject_anatomical_mm"`), `unit` (`"mm"`), `subject_profile` (`id`, `label`, `cephalic_class`, `circumference_mm`, `cephalic_index`, `breadth_mm`, `length_mm`, `vertex_height_mm`, `scale_factors: {sx, sy, sz}`), `summary` (`electrode_count`, `mean_shift_mm`, `max_shift_mm`, `subject_min_spacing_mm`, `required_min_spacing_mm`, `spacing_safe`, `spacing_safe_4mm`), `electrode_names`, `region_indices`, `xyz_mm` and `template_ernie_xyz_mm`. Export is enabled only when the template layout satisfies `required_min_spacing_mm` (`spacing_safe` checks the fitted coordinates against that same threshold). See [Model and metrics](../docs/model-and-metrics.md#three-axis-geometric-fit).
- `eeg-hardware-sizing-reference/1` (Analysis → Robustness Studies `/robustness`, wearable S/M/L sizing panel): `design_name`, `sizing_mode` (`"three_size_sml"` or `"one_size_universal"`), `electrode_count`, `region_count`, `parameters` (`source`, per-group `sources`, `changed_values`, `mount_limits`, `three_size_tier_factor`, `sizes` for `S`, `M`, `L`, `dolichoM`, `brachyM`), `archetypes`, `summary` (`max_radial_stroke_mm`, `mean_radial_stroke_mm`, `max_tangential_drift_mm`, `max_cephalic_drift_mm`, `worst_min_spacing_mm`, optional `required_min_spacing_mm` and `spacing_safe` when `min_spacing_mm != 4`, `mount_counts`), and per-electrode `electrodes` (`electrode`, `region`, `normal_unit`, `coordinates_mm`, `radial_stroke_mm`, `tangential_drift_mm`, `s_to_l_span_mm`, `cephalic_drift_mm`, `recommended_mount`). See [Model and metrics](../docs/model-and-metrics.md#wearable-sml-sizing-and-plunger-geometry).

Source regions are `frontal`, `central`, `parietal`, `occipital`, `temporal_left`,
`temporal_right`, in that canonical order. Waveform is `burst` or `rhythm`;
artifact scale is 0, 0.5, 1, 2, or 4; seed is an integer from 0 through 9999.
Version 2 modes are:

- `single_source`: `source_index`, an integer from 0 through 255.
- `multi_source`: `brain_region`, one supported region.
- `cross_region`: `brain_regions`, one to six unique supported regions, sorted
  by the canonical region order during normalization.

Source requests reject unknown fields, mixed source selectors, arbitrary
coordinates and direction overrides. The optional atlas definition stays in the
request identity. Existing source normalization and result validation are shared
by the service through `webapp/server/contracts/source-reception.mjs`; old module
exports remain available. The HTTP rules of both versions are the
`source-reception` format of `eeglayoutlab.schemas`, which also gives Node's
rejection messages.

The design object uses `schema: eeg-electrode-design/1`,
`coordinate_system: ernie_native_mm`, and `unit: mm`. It contains 8 to 64
distinct finite `xyz_mm` triples, with absolute coordinate values at most 500 and
at least 4 mm spacing (existing numerical comparison tolerance: 1e-7 mm), plus
one `region_indices` label per point, numbered from zero, for 1, 2, 3, 4, or 6
regions. A 64-point design keeps the balanced allocation. A design of 8 to 63
points (plan 0005, slice 3) may use any allocation with at least 2 electrodes
per region. Since slice 5 it also takes `perturb`: each trial moves every one of
its electrodes to a distinct candidate-bank node within the radius and has one
point, bank index and region label per design point. Since slice 6 it takes
`robustness: "standard/2"` (above), and the frozen Node host refuses designs of
fewer than 64 points (`tests/schema_parity/divergences.json`). Since slice 4 the interface imports
such designs and submits them in a `design-submission/1` envelope with one name
per point; there, a design without names gets the nearest unused 10-05 labels
of the Ernie cap (`defaultElectrodeNames` in `webapp/lib/design-decision.ts`, mirrored
by `core.design_file.default_electrode_names`); a 64-point design keeps
`E1`–`E64`. The command lines do not: their exports write `E1`…`EK` for a
K-point design without names, and `eeglayoutlab evaluate --design` submits such
a design without names. The HTTP normalizer copies the listed
design fields and sets `name` to the first 100 characters of a string, or the
existing default `导入布局`. Additional design metadata is not forwarded.
Unknown fields in the top-level request are rejected. Coordinates must already
refer to the Ernie native model space.

A robustness study evaluates one design in explicit cases, each normalized as a
design-evaluation request (`evaluate`, or `perturb` for `grid_displacements`)
with the study's noise model and conductivity scenario. Noise-seed studies hold
the radius fixed and grid-displacement studies vary it, each with unique
seed/radius pairs; a cross-head study names each head package once, shares one
seed and one radius and takes no conductivity scenario. The title (default
`Robustness study`) is trimmed, not blank and at most 200 UTF-16 units; notes
are at most 2000. The design's `electrode_names` and `source_metadata` are kept
as the study's annotation, outside every request (a source without names gets
`E1`–`E64`). Since plan 0005 slice 6 a study takes a design of 8 to 63 points,
under the design-evaluation rules, in every protocol, with one electrode name
per point; a source without names then gets the nearest unused 10-05 labels of
the Ernie cap (`core.design_file.default_electrode_names`). The frozen Node host
refuses such studies (`tests/schema_parity/divergences.json`). The HTTP
rules are the `robustness-study` format of
`eeglayoutlab.schemas`, whose canonical value is the normalized study;
`eeglayoutlab.jobs.studies.normalize_study_input` also gives Node's rejection
messages.

Editor requests keep one stable slot per parent electrode, in the parent's
order: 64, or the 8 to 63 of a radius-search layout searched with
`electrode_count` (plan 0005 slice 7). The service accepts 8 to 64 slots and
refuses a count other than the parent's with `The draft must retain K stable
electrode slots`; the frozen Node host takes exactly 64
(`tests/schema_parity/divergences.json`). Each slot contains only `bank_index` and
boolean `enabled`; the HTTP index bound is integer 0–1,000,000. At least two
slots must be enabled. The Python workflow additionally validates membership in
the parent region, distinct active positions and minimum spacing against the
verified parent data. The HTTP rules are the `electrode-editor` format of
`eeglayoutlab.schemas`, which also gives Node's rejection messages; the
workflow's slot/domain regressions remain in `tests/test_electrode_editor.py`.

An evaluation's `parent_digest` is the one its preparation's view gave. Since
optimization batch 3 (0.3.0) the Python service computes it as
`sha256(JSON.stringify(parent_layout(parent)))`
(`jobs.editor_records.parent_layout_digest`), where `parent_layout(parent)` is
`{schema: "electrode-editor-parent/1", id, dataset_id, region_count,
spacing_mm, layout: {xyzMm, regionIndices, regionPatchVertexIndices,
referenceXyzMm}, provenance: {sha256, geometry_sha256,
surface_admissibility_sha256}}` of the parent's library record, in this order
and without the members the record lacks (`PARENT_LAYOUT_MEMBERS`,
`PARENT_PROVENANCE_MEMBERS`; `spacing_mm` is the parent's minimum spacing).
Status, display and finish-time members (`compatible`, `label`,
`finished_at`, …) do not enter it, so only a change of the layout refuses an
evaluation (`Parent changed; reload the layout before editing`). The frozen Node
host keeps `sha256(JSON.stringify(parent))` of the whole record; the member's
name, the request format and `electrode-editor-cache/1` are unchanged.

## Results and task state

Each service retains its existing result protocol and detailed scientific
validator. Source results use `schema_version: source-reception/1` or
`source-reception/2`; coordinate evaluations use `schema: design-evaluation/1`;
editor results use `schema: electrode-editor/1`. Radius results retain
`completed` or `no_layout` outcomes. A source result must retain the requested
layout coordinates and source identity; waveform dimensions, physical
conditions, and derived metrics are checked before caching or display.

Task records retain their service-specific response shape. Shared lifecycle
states include `queued`, `running`, `cancelling`, `completed`, `failed`,
`cancelled`, and `timeout`; radius tasks can finish as `no_layout`. Browser
connection state is tracked separately from these backend states. The extraction
does not merge the result formats or rewrite historical records.

A radius task run by the warm worker (Python only: since plan 0005 slice 11 a
sweep's runs, and since 0.3.0 every search on the Ernie head) has the same job
record with one member more, `worker: {mode: "serve", reused, served}`
(`reused` when its process had already computed a request, `served` the
request's ordinal in that process), and its first message is
`复用已加载的本地前向矩阵` when reused; a reused task has no loading events. A
search on another head, every task of `eeglayoutlab search` and every Node task
keep the record of before. The result is that of a worker started for the request alone except
`elapsed_seconds`, `total_elapsed_seconds` and
`diagnostics.dictionary_margin_proxy.elapsed_seconds`.

Since optimization batch 3 (0.3.0) a radius result's `diagnostics` ends with
`search_stop`, `{work_units, work_budget_units, budget_reached,
deadline_reached, time_limit_seconds}`, in `completed` and `no_layout` results
alike: the work the search did (exchange candidates + 30 × exact tail
evaluations + 800 × scored layouts), its budget (`12000000`), whether the budget
ended the search, whether the run's time limit did, and that limit in seconds.
`provenance.search_budget` has `work_budget_units: 12000000` and
`work_unit_weights: {exchange_candidate: 1, exact_tail_evaluation: 30,
scored_layout: 800}` in place of `soft_deadline_seconds: 135.0` (since the
exact-construction fallback, also `exact_construction_nodes: 5000000` and
`exact_construction_max_rows: 4000`),
`provenance.algorithm_version` is `strict-radius-local/10-final-deadline-check`
(`strict-radius-local/9-exact-construction-fallback` for the fallback's first
version, `strict-radius-local/8-work-budget` before the fallback), and
`provenance.code_sha256` lists the files of the radius code identity:
`jobs.radius.CODE_FILES` and the 16 modules of `jobs.identity.RADIUS_WORKER_CODE`
(which add `src/compact_eeg/__init__.py` and `protocol.py` and leave out
`cortical_fem.py`, `forward_pilot.py` and `prototype_metrics.py`), with a data
prior `RADIUS_PRIOR_CODE` (`workflows/__init__.py` and `DATA_PRIOR_FILES`), and
for a head search `HEAD_SEARCH_WORKFLOW` (`workflows/__init__.py`,
`head_package.py`, `scalp_node_table.py`, `head_search.py`,
`scripts/run_head_radius_compute.py` and `forward_pilot.py`; no longer
`workflows/paths.py`), plus `workflows/personal_head.py` on a personal head. The
worker (`run_local_radius_compute.py`, one-shot and each `--serve` line, and
`run_head_radius_compute.py`) reads the run's limit as a top-level
`time_limit_seconds` of its input and removes it before it checks the request:
absent or `null` is 135, an integral number becomes an integer, and anything
else ends with `{type: "error", code: "invalid_request", message:
"time_limit_seconds must be an integer from 30 to 900"}` and status 2. The
service sends it only when it is not the default, as the input's last member,
and a job's timeout is 180 s plus `max(0, L − 135)` for a limit L, for a
one-shot worker and the warm worker alike; health still reports 180 s.

When the bounded construction of a balanced radius search builds no layout for
any centre tuple, the exact-construction fallback tries the tuples in order, and
`diagnostics.attempts` gains one entry per tuple it reached: `{centers, trial:
"exact_fallback", nodes, common_graph_radius_mm, status, outcome}`, with `nodes`
the depth-first nodes it used and `outcome` one of `found` (`status` `complete`:
a layout the production geometry validator accepted, which then starts the
optimizer), `rejected` (`status` `rejected_by_production_validator`, with
`validator_error`), `exhausted` or `insufficient` (no layout in that tuple),
`too_large` (its regions hold more than `exact_construction_max_rows` candidates;
not searched), `node_budget` or `stopped` (the node budget, the work budget or the
time limit ended it; since 10 the stop is also read after the spacing table's
last block and when a search ends without a layout, so a tuple whose search ran
past the limit is `stopped`, never `exhausted`). Before its verdict the fallback
reads the stop once more: a run past the limit then has `stopped_by` `time_limit`
and `search_stop.deadline_reached` `true`, whatever layouts it found. `diagnostics.exact_fallback` sums it up: `{combinations,
searched, proven_empty, not_searched_too_large, layouts_found,
rejected_by_validator, nodes, node_budget, stopped_by, center_tuples_exhaustive,
orderings_covered, infeasibility_certified, result}`, where `stopped_by` is
`null`, `node_budget`, `work_budget` or `time_limit` and `result` is
`layouts_found`, `proven_infeasible` or `not_found`. A result whose attempts hold
no such entry did not reach the fallback, and has no `exact_fallback` member.

Every radius result's `diagnostics.infeasibility_certified` is `false` unless the
result is `no_layout` and the fallback proved it: every centre tuple of the
request (`center_selection.finite_center_tuples_exhausted`) was searched to the
end or is empty by counting, no stop came, and the tuples cover every order of
the regions. `center_selection` then also has `point_packings_exhausted: true`
and `infeasibility_certified: true`, the result's message is
`已穷举全部候选中心组合与点位：在当前候选网格和{s}mm间距下，不存在满足严格区域约束的{K}点布局；该证明仅限候选网格。`
and the job's message `已证明当前候选网格上不存在{K}点布局`; any other `no_layout`
keeps `在当前候选网格、{s}mm间距和有限搜索预算内，未构造出满足严格区域约束的{K}点布局；这不是数学不可行证明。`
and `本次搜索预算内未构造出{K}点布局`. The proof covers the candidate grid only.

A lookup of a radius request whose current record is missing or no valid result
reads the request's record of a previous search version
(`jobs.radius.PREVIOUS_SEARCH`: `strict-radius-local/9-exact-construction-fallback`,
then `strict-radius-local/8-work-budget`, read only while the search module is
this release's) when that record is a valid, uncut, `completed` result of that
version, under the identity that differs only in
`provenance.code_sha256["src/compact_eeg/local_radius_compute.py"]`. The hit is
the old record as it is (its key, layout id, bytes and provenance), the library
lists it with `compatible: true`, and nothing is written. A previous record
without a layout, cut by the time limit or failing the checks of `readCache`
never answers.

The input check of a radius hit (`InputIntegrity.verify`) hashes the bank
pointer, bank, candidates and report, and, for `strict-radius-local/3` results
and the versions in `jobs.integrity.MASK_CHECKED_VERSIONS` (8, 9 and 10), the
surface mask that `results/v2/current_surface_admissibility.json` names: a mask
whose bytes no longer have the recorded `surface_admissibility_sha256` refuses
the hit, though the pointer, and so the key, is unchanged.

A result whose `diagnostics.search_stop.deadline_reached` is `true` was cut by
the time limit and depends on the machine's speed. Its job ends `completed` or
`no_layout` with the message
`已达到时间上限：结果为截至此时的最佳布局，未写入结果库；可提高时间上限后重新提交`;
`job.json` and the job view keep the result, but no `cache.json` is written, so
a lookup misses and the same request is computed again. `read_cache` treats a
flagged `cache.json` (one the frozen Node host wrote, for example) as a miss,
and publishing the next full result replaces it. The receipt is never reused
as the cached receipt of its key. The task status list (`/api/community/status`)
keeps it `completed` with that message, before and after a restart; its
single-task view, once the job is gone, is `failed` with
`该结果因达到时间上限未保存，请提高时间上限后重新提交`.

Reading a single coordinate-evaluation record (`GET /api/local-compute/library/<id>`) attaches display-only `record.geometry` measurements (`minimum_chord_distance_mm` across the evaluated points, plus `union_area_cm2` when an unambiguous completed search on the same head and forward inputs shares the exact layout coordinates and regions) while leaving the stored `cache.json` and `original_record` unchanged. The library listing (`GET /api/local-compute/library`) lists each saved coordinate
evaluation without its layout and with `request: null`. Since plan 0005 slice 4,
the row of an evaluation of 8 to 63 points also carries `electrode_count`, its
number of points, before `layout_key`, so the interface's library, electrode
filter, searches and layout page count its electrodes (Python only: the frozen
Node host does not load such a record). The row of a 64-point evaluation is
unchanged and has no `electrode_count`; the interface reads that as 64.

Signal simulation (`source-reception/2`, plan 0005 slice 8) also takes a layout
of 8 to 63 electrodes on the Python service: a completed radius search whose
request has that `electrode_count` and that many points, or a saved coordinate
evaluation of 8 to 63 points, under the rules of a 64-point layout (independent
noise, no data prior or evaluation condition; `multi_source` without
`region_definition` for evaluations only). `GET /api/source-reception/layouts`
lists them among the 64-point rows, which keep their order; the row of such an
evaluation ends with its `electrode_count`, as in the library listing. Requests
are unchanged. The result keeps its format: the candidate's received traces
(`waveforms.candidate.brain_uv`, `ecg_uv`, `eog_uv`, `noise_uv`) have K rows,
its `reconstructed_*` traces and every `baseline` trace the 64 of the standard64
target, and `layout` keeps the record's K points and K region labels. The
protocol states `physical_electrode_count` K and
`independent_reference_dimensions` K-1, and its `decoder` and `noise` texts (and
the v1 engine's `reference`) name the candidate's rules. The frozen Node host and
v1 requests take 64-point layouts only: v1's context is Node's, so it takes a K
search and its worker then fails the job, and it refuses a K evaluation with
Node's message. The interface sends v2 requests only.

## Radius sweeps (Python service only)

Plan 0005 slice 11. A sweep runs the product of a few values of the radius
search's parameters as radius-search tasks of the local user, one after another,
through the workspace queue. The frozen Node host has no sweeps; the format
`radius-sweep` is in `registry.SERVICE_FORMATS` (as is `radius-submission`, the
radius submission with its time limit, above), outside the parity table
(`POST /api/normalize/radius-sweep` gives its canonical input, and the OpenAPI
document describes it as a Python-only diagnostic format).

| Method and path | Body | Answer |
| --- | --- | --- |
| `GET /api/radius-sweeps` | | `200` `{schema: "eeglayoutlab-radius-sweeps/1", sweeps}`: per sweep `{id, title, status, created_at, updated_at, finished_at, counts, last_error}`, newest first, then `{id, status: "unreadable"}` for a record that fails its checks |
| `POST /api/radius-sweeps/preview` | the sweep input | `200` `{preview: {input, counts, runs}}`; writes nothing |
| `POST /api/radius-sweeps` | the sweep input | `201` `{sweep}`; the sweep starts at once |
| `GET /api/radius-sweeps/<id>` | | `200` `{sweep}` |
| `POST /api/radius-sweeps/<id>/cancel` | `{}` | `200` `{sweep}` (`cancelling` while its submitted run ends, else `cancelled`) |
| `POST /api/radius-sweeps/<id>/resume` | `{}` | `200` `{sweep}` of a `paused` sweep, now `running` |
| `DELETE /api/radius-sweeps/<id>` | | `200` `{deleted: id}`; an unreadable record can be deleted |

`<id>` is a lowercase UUID 4. Bodies are JSON (`415` otherwise) of at most 64 KiB
(`413` `配置过大`); a query string, another method or another operation is
refused with `不支持的扫描操作` (`400` or `405`). The writes need the session
cookie, the same origin and `X-EEG-Compute-Token`, as every write does.

The input. `electrode_counts` (1–7 of 8, 12, 16, 24, 32, 48, 64) and `radii_mm`
(1–14 of 15–80 in steps of 5) are deduplicated and sorted. `regions` (1–36) are
radius-request region sets: a preset `{mode: "preset", region_count,
mask_codes}` (its codes put in catalog order, repeats kept) or a free mode
`{mode, region_count}` (`mask_codes` absent or `[]`). `data_priors` (1–4; `null`
the area prior, else a data-prior object of the radius request) and `regions`
are deduplicated by their canonical JSON text, the first kept in place.
`seed_indices` (plan 0005 slice 12) is 1–10 search seed indices of 0–9 (`1.0`
is `1`), deduplicated and sorted; absent or `null` it is `[0]`, the input of
slice 11, and the canonical input always has it. Anything else is refused with
`种子编号列表须为0–9中的1–10个值`; the seeds count towards the 500
combinations. `noise_model`, `allocation_mode`, `objective_mode`
and `min_spacing_mm` are shared by every run and canonical as in the radius
request (refused with its messages; a noise model with a data prior is refused
with `数据先验已包含噪声结构，不能同时选择噪声模型`). `time_limit_seconds`
(optimization batch 3) is the time limit of every run, a run option rather than
a shared request member: absent, `null` and `135` are dropped, another integer
from 30 to 900 is the canonical input's last member and is sent with each run's
submission, but it enters no run's `request` or `key`; anything else is refused
with `时间上限须为30–900秒的整数`. `title` is trimmed, at most
200 UTF-16 units, `布局扫描` when blank or absent; `notes`, kept as sent, at most
2000 (`扫描标题或备注无效` otherwise). More than 500 combinations after
deduplication, invalid ones included, is refused with
`组合数为{n}，超过500个上限；请减少取值`.

Runs. The runs are listed priors outermost, then region sets, electrode counts,
radii and seeds; each is `{index, axes: {electrode_count, radius_mm, region_set,
data_prior, seed_index}, request, key, capacity, status, message, ...}`.
`request` is the canonical radius request and `key` its request key; a run's
request carries its `seed_index` when it is not `0`, so a seed-0 run has the key
of the same search submitted on its own or by a sweep of slice 11; a
combination the radius normalizer refuses is `invalid` with its message and
`request` and `key` `null`. `capacity` is the `/api/local-compute/capacity`
answer for the request, and a `refused` verdict makes the run `refused` with its
message. In a preview each run also says whether its key's record is `stored`,
and `counts` gives `{total, invalid, refused, pending, stored}`. Creation
refuses an input whose runs are all invalid or refused with `400`
`所有组合都无法计算（配置无效或超出容量）；请调整取值`.

The sweep. `{sweep}` is the record of `contracts/project-formats.md` plus
`counts` (`total` and one count per run status) and `current`: `null`, or for
the run being computed `{index, receipt_id, status, stage, progress, message}`.
A sweep is `running`, `paused`, `cancelling`, `completed` or `cancelled`. A run
is `invalid`, `refused`, `pending`, `submitted`, `completed`, `no_layout`,
`failed`, `timeout` or `cancelled`; an ended run has `receipt_id`, `cached`
(its record existed), `worker_reused` (computed by an already loaded worker;
`null` when cached), `summary` (of a completed result: `layout_id`,
`electrode_count`, the four scores, `median_mm`, `p90_mm`, `union_area_cm2`,
`common_graph_radius_mm`, `minimum_chord_distance_mm`, `elapsed_seconds` and,
since optimization batch 3, `deadline_reached`; summaries written before have no
`deadline_reached` and stay valid),
`submitted_at`, `finished_at` and `wall_seconds`. A paused sweep has
`last_error` `{code, message}` with `code` `queue_unavailable` (the queue refused
work, its message), `unconfirmed` (`提交结果未确认；继续时会先核对队列记录`) or
`write_failed` (`扫描记录写入失败，扫描已暂停；请检查工作区后继续`); a sweep whose
code identity changed is `completed` with `identity_changed`
(`扫描建立后模型或代码已更新；请新建扫描`) and those runs `failed`. A run the
time limit cut is finished and stays marked: a cut `completed` run has
`summary.deadline_reached` `true`, a cut `no_layout` run `summary` `null`, and
both the message
`已达到时间上限：结果为截至此时的最佳布局，未写入结果库；可提高时间上限后重新提交`.
Its result is not saved, and the sweep does not compute it again, after a
restart or otherwise: only a later submission of its request (another sweep,
or the design page, best with a higher limit) looks it up, misses and computes
it.

Refusals: `404` `扫描不存在`; `409` `扫描记录未通过完整性检查` (an unreadable record),
`另一个扫描正在运行；请等待它完成或取消后再新建` (one sweep runs at a time; a sweep
whose record still says `running` or `cancelling` after a failed write counts as
running, and a create or resume first writes it again),
`工作区最多保存100个扫描；请先删除不需要的扫描`, `正在运行的扫描不能删除；请先取消`,
`只有已暂停的扫描可以继续` and `扫描已结束` (cancel of a finished sweep); `413`
`配置过大` (a record above 2 MiB); `503` the queue's maintenance message
(`--cache-only`) for a create or resume, and `计算服务正在重启` while the service
stops. Every error has `{error, code}` with the transport codes above.

Scheduling. A sweep submits its lowest pending run only when none of its runs is
`submitted`, so a task the user submits waits for at most one sweep run; the
radius task is the one `/api/local-compute` would run for that request (same key
and records), and a stored result ends the run at once. A full queue (`429`) is
asked again 5 s later. A restart resumes a `running` or `cancelling` sweep and
submits again a run the restart interrupted; a `submitted` run without a receipt
is looked up by key.

## Personal heads (Python service only)

Plan 0005 slice 14. A personal head is a head package and scalp-node table
built from the user's own T1 (and optional T2) MRI by charm, the package builder
(`scripts/build_head_package.py --package-root P`) and the table builder, in the
workspace folder `P = W/heads/<id>` and never in the scientific root (see
[Data and reproducibility](../docs/data-and-reproducibility.md#personal-heads-from-mri)).
`<id>` is `personal-` and 12 lowercase hex digits; any other id in a path is
`404`. The routes are a prefix the service claims after the sweeps, not FastAPI
routes, so they are in neither the OpenAPI document nor the parity table, and
the frozen Node host has none.

| Method and path | Body | Answer |
| --- | --- | --- |
| `GET /api/personal-heads` | | `200` `{schema: "eeglayoutlab-personal-heads/1", requirements, active, heads}`: `requirements` rows `{id, ok, value?, message?}` in the order `platform`, `rosetta`, `runtime`, `ernie`, `paths`, `memory`, `disk` (and `service` under `--cache-only`), the `memory` and `disk` values in GiB rounded down to one decimal (so a failing row never shows its bound); `active` the id being built or `null`; `heads` the views, newest first, then `{id, status: "unreadable"}` for a folder whose `head.json` fails its checks |
| `POST /api/personal-heads` | `{label}` | `201` `{head}`, a `draft` |
| `GET /api/personal-heads/<id>` | | `200` `{head, log_tail}`: the last 40 lines (at most 8 KiB) of the log of the failed or running step, or `null` |
| `PATCH /api/personal-heads/<id>` | `{label}` | `200` `{head}` in any readable status |
| `PUT /api/personal-heads/<id>/scans/t1` or `/t2` | the scan bytes | `200` `{head}` |
| `DELETE /api/personal-heads/<id>/scans/t2` | | `200` `{head}` of a draft without its T2 |
| `POST /api/personal-heads/<id>/build` | `{}` | `200` `{head}`, now `running` |
| `POST /api/personal-heads/<id>/cancel` | `{}` | `200` `{head}`, `cancelling` until the build's processes have ended, then `cancelled` |
| `POST /api/personal-heads/<id>/resume` | `{}` | `200` `{head}` of a `failed` or `cancelled` build, now `running` again, reusing its finished stages |
| `DELETE /api/personal-heads/<id>` | | `200` `{deleted: id}`; the folder is moved aside and removed in the background (an unreadable one too) |

The head. The view is `head.json` (`schema: "eeglayoutlab-personal-head/1"`)
without `revision` and `build.process`: `{schema, id, label, status, created_at,
updated_at, finished_at, scans: {t1, t2}, build, error, package, measurements,
disk_bytes}`. A status is `draft`, `running`, `cancelling`, `failed`,
`cancelled` or `ready`. A scan is `{file, name, bytes, sha256, format: "nifti1"
| "nifti2", gzip, shape, voxel_mm, datatype}`, `file` its name in `P/inputs`
and `name` the uploaded file's name from the optional `X-EEG-File-Name` header
(URL-decoded, base name, at most 255 characters). `build` is `null` or
`{attempt, stage, step, step_detail, stage_progress, progress, started_at,
stage_started_at, forceqform, check, stages}`: the stages are `check`, `charm`,
`package`, `table` and `verify` (`progress` weights them .01, .82, .07, .09 and
.01; .01, .60, .07, .31 and .01 before optimization batch 3), `check` the scan header verdicts of the builder's preview and `stages`
each finished stage's `{seconds, finished_at}`. During the table stage `step` is
`source_solves` and `step_detail` `{completed, total}` over the 4,352 sources
(`nodes`, over the table nodes, for a node-load build). `error` is `null` or `{stage,
code, message, detail, log}`, `log` a path under P (`logs/<step>.log`) and
`detail` free of absolute paths. A `ready` head has `package` (`package_sha256`,
`table_id`, `table_manifest_sha256`, the package's source QA, admission and
mapping numbers, `charm_forceqform`, `simnibs`) and `measurements`
(`{circumference_mm, cephalic_index, length_mm, breadth_mm}`, the
`standard64-equator/1` definition of slice 13). Every path in a record is
relative to P; the label and file names exist only in `head.json`.

Upload. A scan is the raw body of a `PUT` with `Content-Type:
application/octet-stream` (`415` `影像须以 application/octet-stream 上传`) and a
`Content-Length` (`400` `上传须带 Content-Length`) of at most 1 GiB (`413`
`影像文件不能超过 1 GiB`, nothing read); a body shorter or longer than declared is
`400` `上传未完成`. The scan must be a single NIfTI-1 or NIfTI-2 file, gzipped or
not, of at most 2 GiB decompressed, three-dimensional, 64 to 1024 voxels and 0.3
to 2.0 mm per voxel on each axis, at least 100 mm across on each axis, of a
common voxel type, in millimetres and complete; otherwise `400` with the first
failing check's message (`不是 NIfTI 影像（需要单个 .nii 或 .nii.gz 文件）`,
`不支持 .hdr/.img 成对文件；请转换为单个 .nii.gz 文件`, `影像须为三维（当前维度 {0}）`,
`体素尺寸须在0.3至2.0 mm之间（当前 {0} mm）`, `每个方向须有64至1024个体素（当前 {0}）`,
`视野过小（{0} mm）；需覆盖整个头部，每个方向至少100 mm`, `不支持的体素数据类型 {0}`,
`影像的空间单位须为毫米`, `影像文件不完整或已损坏`, `影像解压后超过 2 GiB`). A stored
scan replaces the earlier one of its role and clears `error`.

The build. One build runs at a time on the computer: within the service
(`409` `另一个个人头模正在构建；请等待它完成或取消后再开始`) and across services, by a
lock file in the user data folder (`409`
`本机另一个工作区正在构建个人头模；同一时间只能构建一个`). A build or resume then needs
every requirement row to pass and refuses with the first failing row's message
(`409`; `503` `服务以只读缓存模式运行，不能构建个人头模` under `--cache-only`). The
check step runs the builder's preview and refuses a scan charm would refuse
(`qform_code` 0, qform and sform apart by more than rounding, unreadable): the
head goes back to `draft` with that message in `error`; IXI-like rounding
differences run charm with `--forceqform`. The package step runs charm and the
package, the table step `scripts/build_scalp_node_table.py --repository-root P
--head <id> --jobs 3 --block-size 16 --method source-reciprocity --execute`
(one solve per source; it was `--block-size 8`, by node loads, before
optimization batch 3), and the verify step loads the
package and table from P. A failed step leaves its files: `error.code` is
`charm`, `rosetta`, `source_qa`, `reference_screen`, `package`, `table`,
`verify`, `killed` (a signal, likely memory), `interrupted` (a restart) or
`internal`, and resume reuses every finished stage. A restart makes a running
build `failed` (`服务重启时构建被中断；文件已保留，可以继续构建`) after ending its
processes, and a cancelling one `cancelled`; so does stopping the service during
a build or a cancel.

Refusals: `404` `个人头模不存在`; `409` `个人头模记录未通过完整性检查` (an unreadable
record), `工作区最多保存20个个人头模；请先删除不需要的头模`,
`只有草稿状态的个人头模可以开始构建`, `只有失败或已取消的构建可以继续`,
`构建开始后不能更换影像；请删除该头模后重新创建`, `正在构建的个人头模不能删除；请先取消`,
`请先上传 T1 影像`, `只有正在构建的个人头模可以取消` and
`该头模正在上传影像；请等待上传完成`; `400` `名称须为1至80个字符` (a label is trimmed,
1–80 characters, without control characters; duplicates are allowed) and
`不支持的个人头模操作` (a query string, a body other than `{}` for an action, or
another field), `405` the same message for another method; `503`
`计算服务正在重启` while the service stops. JSON bodies are `application/json`
(`415`) of at most 4 KiB (`413`), with the service's usual messages. Every
error has `{error, code}` with the transport codes above; the writes need the
session cookie, the same origin and `X-EEG-Compute-Token`, as every write does.

Evaluation. A design evaluation on a personal head is the ordinary request with
`head_id: "personal-…"`; it runs `scripts/personal_head_evaluation.py --head-root
P`, which is `design_evaluation` with the head package and table read from P.
Its keys are new: the identity adds `workspace:heads/<id>/results/v2/heads/<id>/…`
rows for the package files, the table manifest, index and rows, then the two
wrapper files, where a published head adds its rows; no existing key changes. A
head that is missing, not `ready` or damaged is refused with
`该个人头模不在此工作区或尚未构建完成`. Records of such evaluations stay in the
scientific root like any head evaluation; their head provenance names the
package digest and `dataset: {name: "personal MRI", subject: <id>}`, never the
label, the file names or a path. The job's messages and the worker's stderr
(stored in its `job.json`, and carried into the queue and a study case) name the
workspace only as `workspace:`, so a file of a head deleted while its worker ran
reads `workspace:heads/<id>/…`.

## Shared library visibility (legacy Node host)

The Python service lists every record of the library for its one local user and
returns no `visibility` or `library_scope`; its
`/api/local-compute/library/<id>/visibility` is `404`, and the interface has no
visibility control. On the legacy Node host,
`GET /api/local-compute/library`, `GET /api/electrode-editor/records`,
`GET /api/electrode-editor/parents` and `GET /api/source-reception/layouts`
list one browser's view. Each visitor-produced record (`cache`,
`design_evaluation`, electrode edits) carries `visibility`:

| Field | Values |
| --- | --- |
| `scope` | `shared` (default: everything not removed is listed) or `owner` (optional) |
| `review` | `true` when publications wait for the operator |
| `owned` | Whether this browser owns the record |
| `state` | `private`, `pending`, `public` or `removed` |
| `published_by_me` | Whether this browser's publication is active |
| `reason` | Removal reason, shown to owners only |

The library list also returns `library_scope: { scope, review }`. Official
records carry no `visibility` field. `GET /api/local-compute/library/<id>`
returns the same `visibility` on visitor records; it and `/bundle` return 404
to a non-owner when the operator removed the record.

`POST /api/local-compute/library/<id>/visibility` with body exactly
`{"public": true}` or `{"public": false}` publishes or withdraws this browser's
publication. It needs `X-EEG-Compute-Token` and counts toward the submission
rate limit. Responses: 200 `{ visibility }`; 400 invalid body; 403 not an
owner or missing token; 404 no completed visitor record with this identifier;
409 publishing a removed record; 413 body over 256 bytes; 429 rate limit.

## Compatibility verification

The shared corpus covers radius, legacy and version-2 source requests, and
fixed-coordinate evaluation. Node tests check rejection, non-mutation,
idempotence, and exact canonical serialization. Python tests validate the same
canonical wire requests and shared rejected cases without starting a worker or
reading scientific model files. The existing editor tests cover its distinct
parent-dependent validation boundary.

Run from `webapp/`:

```sh
node --test scripts/check-api-contracts.mjs
```

Run from the repository root:

```sh
.runtime/simnibs-4.6.0/bin/python -B -m pytest -q -p no:cacheprovider tests/test_api_contracts.py
```
