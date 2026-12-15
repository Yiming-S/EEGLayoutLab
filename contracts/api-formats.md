# Current application API formats

## Transport version and errors

JSON responses include `X-EEG-API-Version: 1`. Errors return `{error, code}` where `code` is one of `invalid_request`, `authentication_required`, `request_forbidden`, `not_found`, `method_not_allowed`, `compute_busy`, `request_too_large`, `unsupported_media_type`, `queue_limited`, `internal_error`, or `service_unavailable`.

Contract version: `eeglayoutlab-api-formats/1`.

## Requests

JSON endpoints expect JSON objects; personal-head MRI uploads use raw `application/octet-stream` with `Content-Length`. The local Python service (`eeglayoutlab serve`) requires its session cookie on all API requests (`401 authentication_required` when missing/expired) and same-origin + `X-EEG-Compute-Token` on writes.

| Service | Required fields | Rules |
| --- | --- | --- |
| `/api/data-status` | *(GET only)* | Python only. Returns `eeglayoutlab-data-status/1`: `{schema, installed_form, cache_only, base_ready, base_present, base_total, scalp_node_table_ready, direct_fem_available, coordinate_evaluation_ready, heads, scenarios, downloadable_packages}` for copyable `eeglayoutlab data install` commands. |
| `/api/extensions` | *(GET only)* | Python only. Returns `eeglayoutlab-extensions/1`: `{schema, api_version, plugins, builtins, environments}`. `api_version` is the plugins' interface (`eeglayoutlab.plugins.API_VERSION`); `plugins` is `false` under `serve --no-plugins`, when `environments` is `[]`. `builtins`: `{group, name, builtin: true, declaration}` of each noise preset (with `value`, the request's `noise_model`), the scores and each format (its `declaration` only `label`, `suffixes`, `read`, `write`). `environments`: one per interpreter that computes, `{roles, plugins}` (`roles` of `evaluation`, `search`; `error`: `timeout`, `probe_failed`, or `changed_during_probe` when it changed while it was listed, twice, when it cannot be listed), each plugin `{group, name, builtin: false, distribution, version, status}` with, when `status` is `ready`, its checked `declaration`, else `reason` (`not_enabled`, `changed`; `duplicate`, `name`, `metadata`, `resolution`, `load`, `origin`, `changed_during_probe`, `declaration`, `timeout`, `probe_failed`) and `detail` (the code) for `resolution` and `declaration`, and `at` (where) for `declaration`. No path in any byte: an entry's `name`, `distribution`, `version`, `detail` or `at` that could name a path (a path separator, an absolute, `~` or `.` start, the home directory, a control or format character, more than 128 characters) is `"<withheld>"`. Schema: `ExtensionsResponse` in `contracts/generated/openapi.json`. `eeglayoutlab plugins` enables, lists and checks; enabling governs what is loaded through entry points (disabled code is never loaded through them), while Python's own startup files (a path file's `import` lines) run in every interpreter of the environment and are outside the plugin system: `eeglayoutlab plugins` and `doctor` name them. |
| `/api/record-labels`, `/api/record-labels/<id>` | *(GET; PATCH `{preset_id?, name?}`)* | Python only. Workspace-local labels and preset tags (the list `eeglayoutlab-record-labels/1`; each label `<workspace>/annotations/record-labels/<64 hex>.json`, `eeglayoutlab-record-label/2`, with the `/1` of 0.3 and earlier read too); never enters cache keys. |
| `/api/local-compute` | `region_count`, `radius_mm`, `mode` | Counts: `1, 2, 3, 4, 6`. Radius: `15–80` mm (step `5`). Mode: `whole_surface`, `low_hair`, or `preset`. Optional: `electrode_count`, `allocation_mode`, `objective_mode`, `noise_model`, `data_prior`, `min_spacing_mm`, `seed_index`, `head_id`, `design_head_ids` (plus run option `time_limit_seconds` on submission). |
| `/api/source-reception`, legacy | `record_id`, `brain_region`, `waveform`, `artifact_scale`, `seed` | No `mode` field. `record_id` is 64 lowercase hex chars. |
| `/api/source-reception`, version 2 | `record_id`, `mode`, mode-specific source field, `waveform`, `artifact_scale`, `seed` | Mode selects one source field (below). Optional `region_definition` must be `dk40-six-roi-v1`. |
| `/api/local-compute/capacity` | `/api/local-compute` body | Read-only region capacity verdict at `min_spacing_mm`. |
| `/api/radius-sweeps`, create and preview | `electrode_counts`, `radii_mm`, `regions` | Python only. Counts: 1–7; radii: 1–14; regions: 1–36 sets. Optional: `title`, `notes`, `data_priors` (1–4), `seed_indices` (1–10 of 0–9, default `[0]`), `noise_model`, `allocation_mode`, `objective_mode`, `min_spacing_mm`, `time_limit_seconds`. Max 500 combinations. |
| `/api/design-evaluation` | `action`, `design`, `radius_mm`, `seed` | Action: `evaluate` or `perturb`. Radius: `3, 6, 10` mm. Seed: `0–9999`. Optional `min_spacing_mm`. |
| `/api/electrode-editor`, preparation | `action`, `parent_id` | Action: `prepare`. `parent_id` is 64 lowercase hex chars. |
| `/api/electrode-editor`, evaluation | `action`, `parent_id`, `parent_digest`, `seed`, `slots` | Action: `evaluate`. `parent_digest` is the parent layout's digest (below). Seed: `2026`. `slots`: one per parent electrode (`8–64`). |
| `/api/robustness-studies` | `protocol`, `design`, `cases` | Protocol: `noise_seeds`, `grid_displacements`, or `heads`. 1–12 cases (`seed`, `radius_mm`, plus `head_id` for `heads`). Optional: `title`, `notes`, `noise_model`, `conductivity_scenario`, `min_spacing_mm`. |
| `/api/projects`, create | `title`, `owner_name` | Optional `notes`. Trimmed, no control chars (except tab/newline); max `200 / 120 / 8000` UTF-16 units; `title` & `owner_name` non-blank. |
| `/api/projects/<id>`, change | `revision` + ≥ 1 of `title`, `owner_name`, `notes`, `workflow` | Positive safe integer `revision`. `workflow`: `{reference_entry_id, candidate_entry_id, comparison_href}` (`comparison_href` ≤ 4096 chars). |
| `/api/projects/<id>/entries`, attach | `revision`, `kind`, `record_id` or `receipt_id` | `kind`: `layout` / `editor` (`record_id`) or `source` (`receipt_id`). Optional `annotation_id`, `title`, `notes`. Layouts hold `8–64` electrodes. |
| `/api/projects/<id>/entries/<entry>`, change | `revision` + ≥ 1 of `title`, `notes` | Same text rules as project. |
| `/api/projects/<id>/entries/<entry>`, detach | `revision` | Body `revision` or `If-Match` header. |

For `local-compute`, `source-reception`, `design-evaluation`, and `electrode-editor`: submit via `POST /api/<name>/jobs`, check cache via `POST /api/<name>/lookup`, poll via `GET /api/<name>/jobs/<id>`, cancel via `POST /api/<name>/jobs/<id>/cancel` (empty body).

**Radius search options** (defaults omitted from canonical JSON to preserve keys):
- `mask_codes`: required in `preset` mode (`region_count` codes from `PL, PR, AL, AR, FL, FM, FR, OL, OR`, preserving order); omitted in free modes.
- `electrode_count`: `8, 12, 16, 24, 32, 48, 64` (default `64`; balanced needs `>= 2 * region_count`, adaptive needs `>= 4 * region_count`).
- `allocation_mode`: `"balanced"` (default) or `"adaptive"` (`region_count >= 2`).
- `objective_mode`: `"min"` (default), `"composite"`, or `"field"` (ranks search candidates by field retention, `R_field`).
- `min_spacing_mm`: a number from `0.01` to `12` in steps of `0.01` mm; `4` (default), absent and `null` are omitted from the canonical request (refused otherwise with `最小电极间距须为0.01–12 mm，最多保留两位小数`). Applies to radius, design-evaluation, and study requests; records keep the exact spacing used; cross-head screens at `0.75×` spacing.
- `design_head_ids`: at least two distinct head IDs for a joint radius search of one common layout. The service sorts the IDs, and the head cohort is part of the scientific identity. The joint request uses the area prior and the minimum field retention across the design heads as its objective, and applies the full `min_spacing_mm` on the template and on every design head while placing electrodes. `provenance.shared_search` reports the actual minimum spacing and the fixed-layout scores on each design head. Held-out heads are used only to evaluate the selected layout.
- `seed_index`: `0` (default, omitted) to `9` (refused otherwise with `搜索种子编号只支持0–9的整数`). Enters the search seed and localization noise stream (`2026090901 + index`); record title adds ` · 搜索种子{n}`.
- `head_id`: lowercase package ID (`[a-z0-9]` joined by `_`/`-`, ≤ 40 chars) for a published head or ready personal head (refused with `头模编号无效`; rejected with `data_prior` or inside sweeps). Layouts stay in Ernie coordinates while `provenance.head_search` records target-head candidate counts, shares, and spacing/projection stats. Fails cleanly (uncached) if any site keeps fewer candidates than needed or `< 80%` of its Ernie pool, or if mapped `standard64` fails screening. Not offered to electrode editing or signal simulation.
- `time_limit_seconds` (run option on `POST /api/local-compute/jobs`, schema `RadiusSearchSubmission`): integer `30–900` (default `135`, omitted; refused with `400 时间上限须为30–900秒的整数`). Never enters the canonical request or cache key; worker timeout scales as `180 s + max(0, L - 135)`.

**`POST /api/local-compute/capacity`** returns `{spacing_mm, radius_mm, available, verdict, message, regions, total}` from `configs/radius_capacity.json` (`verdict`: `regions_fit`, `uncertain`, or `refused`). Submissions with `refused` return `400` before queuing; lookups and `4 mm` requests are never refused.

**Optional `noise_model`** (radius & design evaluation; `"iid"` default omitted):
- `{"kind": "spatial", "rho": 0.5, "length_mm": 10 | 20 | 40}` (radius + evaluation).
- `{"kind": "brain_background", "fraction": 0.5}` (evaluation only; rejected by radius search).

**Optional `conductivity_scenario` & `head_id` on `evaluate`:**
- `conductivity_scenario`: `"skull_x0.5"` or `"skull_x2"` (nominal Ernie `evaluate` and `noise_seeds` studies only; rejected by `perturb` and `head_id`).
- `head_id`: published head under `results/v2/heads/` or ready workspace personal head (`evaluate` and `heads` studies only; `GET /api/design-evaluation/heads` lists published heads).

**`GET /api/design-evaluation/head-measurements`** (Python only): returns `{schema: "eeglayoutlab-head-measurements/1", definition: "standard64-equator/1", scales: {circumference_mm: 17, cephalic_index: 3.5}, ernie, heads}` with unrounded `{circumference_mm, cephalic_index, length_mm, breadth_mm}` cached by file digest.

**Optional `robustness` on `evaluate`:** `"standard/1"` (64 points) or `"standard/2"` (8–63 points; mismatched counts refused with `少于64点的布局使用稳健性协议standard/2` / `不支持的稳健性协议`). Rejected with `conductivity_scenario`, `head_id`, or `perturb`. Adds `robustness.{dropout, impedance, replacement}` to the result.

**Optional `data_prior`** (radius & evaluation on Ernie only; rejected with `noise_model` or `head_id`): `{"region_gain": [7 floats in [0.001, 1000] with <= 4 sig figs], "rho": 0..0.95 (<= 2 decimals), "length_mm": null | 5|10|15|20|30|40}` (`null` iff `rho == 0`).

**CLI recorded-EEG file formats (not HTTP):**
- `eeg-covariance-summary/1` (`eeg-summary`): channel labels, Ernie `xyz_mm`, skipped/bad channels, processing rules, epoch counts, `unit: "uV^2"`, `covariance`, and `source.{files, recording_sha256}`.
- `eeg-data-prior/1` (`prior` or browser export): `id`, `request`, `regions`, `atlas`, and `fit` (CLI fits carry covariance residuals and LOO stats; browser exports carry `origin: "scenario_or_fmri"`, `channels: []`, `fit: {kind: "scenario_or_fmri", fitted_region_gain}`).
- `eeg-channel-subset/1` (`channels` or `/channels`): `universe`, `counts`, `training`, `test`, `methods`, `standard_10_20`, `random`, and `definition`.

**Browser offline geometry & CAD formats (JSON + `# schema=...` CSV, not HTTP):**
- `eeg-personalized-montage/1` (`/coordinates`): `name`, `coordinate_system: "subject_anatomical_mm"`, `unit: "mm"`, `subject_profile`, `summary`, `electrode_names`, `region_indices`, `xyz_mm`, `template_ernie_xyz_mm` ([details](../docs/model-and-metrics.md#three-axis-geometric-fit)).
- `eeg-hardware-sizing-reference/1` (`/robustness`): `design_name`, `sizing_mode`, `electrode_count`, `region_count`, `parameters` (with per-group source tags and `changed_values`), `archetypes`, `summary`, and per-electrode `electrodes` ([details](../docs/model-and-metrics.md#wearable-sml-sizing-and-plunger-geometry)).

**Signal reception (`source-reception`):** Regions `frontal, central, parietal, occipital, temporal_left, temporal_right`; `waveform`: `burst | rhythm`; `artifact_scale`: `0 | 0.5 | 1 | 2 | 4`; `seed`: `0..9999`. v2 modes: `single_source` (`source_index: 0..255`), `multi_source` (`brain_region`), `cross_region` (`brain_regions`: 1–6 unique, canonically sorted).

**Design object (`eeg-electrode-design/1`):** `coordinate_system: "ernie_native_mm"`, `unit: "mm"`, `8–64` distinct finite `xyz_mm` (`|coord| <= 500`, spacing ≥ `4 mm`), `region_indices` (`0..R-1` for `R ∈ {1, 2, 3, 4, 6}`; balanced for 64, ≥ 2/region for 8–63). Optional `electrode_names` + `source_metadata` wrap in `design-submission/1`.

**Electrode editor (`electrode-editor`):** `8–64` slots matching the parent's `K`, each `{bank_index: 0..1000000, enabled: bool}` with ≥ 2 active. Python computes `parent_digest` via `jobs.editor_records.parent_layout_digest` (`electrode-editor-parent/1`: geometry, spacing, and provenance only, ignoring label/status changes).

## Results and task state

Result schemas: `source-reception-v1/2`, `source-reception-v2/2`, `design-evaluation/2` (and `design-evaluation/3` for a request that selects a plugin, read only: see "Plugin records" below), `electrode-editor/2`, plus radius `completed` / `no_layout`; the results of 0.3 and earlier (`source-reception/1`, `source-reception/2`, `design-evaluation/1`, `electrode-editor/1`) are read too. A coordinate evaluation's `provenance.code_sha256` is the SHA-256 of the `JSON.stringify` text of its identity's `code` (its worker's modules and declared resources). Lifecycle states: `queued`, `running`, `cancelling`, `completed`, `failed`, `cancelled`, `timeout` (and `no_layout`).

- **Warm worker:** Ernie searches add `worker: {mode: "serve", reused, served}` to `job.json`; results match one-shot workers apart from elapsed timings.
- **Work budget & time limit:** Radius `diagnostics.search_stop` records `{work_units, work_budget_units: 12000000, budget_reached, deadline_reached, time_limit_seconds}` (`provenance.algorithm_version: "strict-radius-local/10-final-deadline-check"`). Runs with `deadline_reached: true` keep `job.json` with message `已达到时间上限：结果为截至此时的最佳布局，未写入结果库；可提高时间上限后重新提交`, never publish `cache.json`, and miss future lookups.
- **Exact-construction fallback:** Adds `trial: "exact_fallback"` entries to `diagnostics.attempts` and summary `diagnostics.exact_fallback`. When every centre tuple is exhausted without hitting node/work/time limits, `diagnostics.infeasibility_certified` is `true` (on the candidate grid).
- **No reuse of earlier search versions:** A lookup reads the record of the request's key under the running code, or none. Until 0.4.0 it also read valid successes of search versions 8 to 11 under the keys those versions gave; that ended with the identity change ([design 0003](../docs/design/0003-identity-at-1.0.md), decision 4). `InputIntegrity.verify` still checks a hit's forward inputs, including the surface admissibility mask for version 3 and every version since 8.
- **Library records:** `GET /api/local-compute/library/<id>` attaches display-only `record.geometry` (`minimum_chord_distance_mm`, optional `union_area_cm2`) on coordinate evaluations; `GET /api/local-compute/library` includes `electrode_count` on 8–63 point evaluations.
- **K-channel signal reception (`source-reception-v2/2`, and `source-reception/2` of 0.3 and earlier):** Candidate received waveforms have `K` rows, reconstructions and baselines have 64 rows, `protocol.physical_electrode_count = K`, and `independent_reference_dimensions = K - 1`.

## Plugin records: `design-evaluation/3` and `design-evaluation-cache/3`

A coordinate evaluation whose request selects a plugin ([design 0006](../docs/design/0006-plugin-api.md), sections 4 and 5) is a format of its own. Its result is `design-evaluation/3` and its identity `design-evaluation-cache/3`; an evaluation that selects no plugin stays `/2`, unchanged. The service reads `/1` to `/3` (`jobs/design_result.py`); 0.4 refuses a `/3` record (its request reader before its result reader). A noise plugin is computed since plan 0006, slice 7: by the design worker the service starts (`POST /api/design/evaluate`), by `eeglayoutlab evaluate --noise-plugin NAME [--noise-options JSON]` and by `eeglayoutlab.api.evaluate_design(noise_model={"kind": "plugin", "id": NAME, "options": {...}})`, which give one canonical request and, on one interpreter, one key and the same numbers; the request schemas still refuse `extension_metrics` (slice 8). A request that selects a plugin that is missing, duplicated, not enabled (or changed since it was enabled), refused by discovery, outside its declared bounds or given invalid options is refused before it is queued (HTTP 400, exit status 2, `ValueError`), with `原因 <reason>` in its message; so is any plugin under `serve --no-plugins`, and any plugin when the service's `eeglayoutlab.plugins`, as it imported it (its digest read once, at the import), is not, byte for byte, the code tree's that the evaluation's worker runs (`原因 host_mismatch`: a `--root` whose `src` holds another version would make the request canonical by one interface and compute it by the other; `jobs.extensions.interface_skew`). A plugin that fails in the worker fails the job and writes no record, with its reason (`not_enabled`, `changed`, `origin`, `load`, `invalid_options`, `plugin_failed`, `invalid_covariance`, `calibration`, `invalid_describe`; `adapters/extensions/running.py`); its own message and traceback are in the job's diagnostics only. The robustness study and the layout search refuse a noise model of kind `plugin` by name. The synthetic records in [fixtures/plugin-records](fixtures/plugin-records) (`noise.json`, `metrics.json`, `both.json`) are written with the host's own identity and declaration code (`tests/service/plugin_records_support.py --write`; `--check` compares).

**Request** (canonical; members in this order: `action`, `design`, `radius_mm`, `seed`, `noise_model`, `min_spacing_mm`, `extension_metrics`):
- `noise_model` may be `{"kind": "plugin", "id": <name>, "options": {...}}`: `id` is the plugin's entry-point name (`[a-z][a-z0-9_]*` parts joined by dots, at least two, ≤ 64 characters); `options` holds every declared option, defaults filled in, by name in ASCII order (`adapters/extensions/options.py`, `canonical_options`).
- `extension_metrics`: `[{"id": <name>, "options": {...}}, ...]`, nonempty, sorted by `id`, no duplicates, each `options` canonical as above; absent when no metric is selected. It may go with any noise model a request may have, built-in or plugin.
- A request that selects a plugin has `action: "evaluate"` and none of `conductivity_scenario`, `head_id`, `robustness` and `data_prior` (refused otherwise with `插件只用于Ernie头模上的坐标评价，不与网格偏移、电导率情景、其他头模、稳健性评价或数据先验同时使用`; the command line refuses it as a selection, exit status 2 with `原因 bounds` and the member, before anything is written).

**Identity** `design-evaluation-cache/3`: the members of `/2` (`schema`, `code`, `data`, `threads`, `runtime`), then `extensions`: `{"<group>:<name>": entry}` for exactly the selected plugins, keys in UTF-16 order (`metrics:…` before `noise_models:…`). An entry is `{distribution, version, entry_point, code, distributions, declaration_sha256}` in its canonical form (`adapters/extensions/identity.py`): the first five what the installed files give (the resolver's), and `declaration_sha256` the SHA-256 of the UTF-8 `JSON.stringify` text of the raw declaration document the loaded class gave, as the probe reads it (`loader.declaration_document`, before any check or canonical form), every object's keys sorted in UTF-16 order (an array index first, as `JSON.stringify` puts it) and every list in its order, so that one declaration has one text in every process, whatever its hash seed (`identity.declaration_text`). The key is `sha256(JSON.stringify({request, identity}))`, as for `/2`, so a record whose plugin is absent, disabled or at another version, code or declaration is never a cache hit. The worker, and the Python interface at each call, read the declaration of the class they loaded again and fail with `changed` when its digest is not the entry's; until a probe reads a changed declaration (one that its code does not decide, read from another file), the key is the one of the declaration the probe read.

**Result** `design-evaluation/3`: the members of `/2` in their order (`schema`, `status`, `request`, `forward_mode`, `nominal`, `projection_max_mm`, `evaluated_xyz_mm`, `trials`, `provenance`, `extension_metrics` when metrics are selected, `native_qa`, `elapsed_seconds`), with:
- `provenance.noise_model`, for a noise plugin: `{"kind": "plugin", "id": <name>, "calibration": "marginal" | "contrast_power" | "changes_power", "applies_to": ["localization"]}`. A noise plugin changes the localization scores only (`localization_relative`, `median_mm`, `p90_mm` and their reference values); the field and sensitivity scores are those of independent noise, and the check of relative against absolute scores applies unchanged. The plugin's `covariance(scene)` is called for the standard64 reference (`scene.is_reference` true), then for the candidate; a candidate that is the reference itself is not called again, the reference's covariance serving it, as the built-in models' one localization does: `is_reference` means the scene is the reference's, whose covariance is the candidate's too. The host checks each covariance against its own K, σ² and `is_reference`, not the scene's members (`adapters/extensions/running.py`).
- `provenance.extensions`, its last member: `{"<group>:<name>": {"entry", "code_sha256", "identity_sha256", "declaration", "describe"}}` for exactly the selected plugins, in key order. `entry` is the identity's entry itself; `code_sha256` is the SHA-256 of the `JSON.stringify` text of `entry.code` with all its names sorted (the host's formula of `provenance.code_sha256`); `identity_sha256` the SHA-256 of the entry's canonical text. `declaration` is the plugin's checked declaration in its canonical form (every object's keys sorted, capabilities with their bounds filled in), which renders the record without the plugin: its label and description, the options' labels and units, a metric's outputs with their labels, units and directions. `describe` is the JSON object the plugin's `describe()` gave, within the bound the worker and the readers both hold it to: at most 4 levels of nesting (the object is the first), 64 values, keys of 1 to 64 UTF-16 units, strings of at most 256, well-formed, without control characters, numbers finite and integers within ±(2^53 − 1), and no text that names a path (a backslash; a word that starts with `/` and has more, `~`, `./`, `../`, `file:` or a drive letter and separator; two `/` or more); the worker also refuses the home directory's path.
- `extension_metrics`: `{"<id>": {"<output>": number | null}}`, the selected metrics in `id` order, each with exactly its declared outputs, in name order; a value is finite or `null`.

**Readers.** A `/3` record is read exactly when its request selects a plugin, and checked as `/2` is, then: each stored entry is canonical and its `code_sha256` and `identity_sha256` are computed again from it, by the formulas of `adapters/extensions/identity.py`, which a worker runs and the service therefore reads again rather than imports (`插件身份校验失败`), the identity's `extensions` equal the stored entries (`设计记录身份校验失败`), the declarations check and are canonical (`保存的插件声明无效`), the request's options are canonical under them (`插件选项与保存的声明不一致`), each `describe` is an object within the bound above (`插件的记录描述无效`), a noise plugin is described as above (`插件噪声模型的记录描述不一致`), and the metric values match the declared outputs (`插件指标结果与声明的输出不一致`). With no plugin installed and nothing recomputed, such a record is listed, opened, compared, exported, cited, carried in snapshots, deliveries and bundles, and its layout taken by signal simulation under the default noise (a project snapshot of a record under a noise plugin says `simulation: false`); it is never an edit parent.
- **Library record:** the noise plugin is an `evaluation_condition.noise_model`, as a built-in model is. After `metrics` the record (and its listing row) has `extensions`: `{"<group>:<name>": {"label", "identity_sha256", "options", "calibration" | "outputs"}}` from the stored declarations, where `options` holds each declared option in the declaration's order as `{"label", "unit"?, "enum_labels"?, "value"}` (its `x-label`, `x-unit`, `x-enum-labels`, and the request's value), then `extension_metrics` as the result has it.
- **Comparison group** (`core/decision/eligibility.py`, `webapp/lib/pareto.ts`): a plugin noise model (`kind` `plugin`) adds `noise_identity_sha256` after `noise`, from the record's `extensions` (`null` for an `id`, entry or identity of the wrong type), so records under different plugin code never share a group. Plugin metrics are not Pareto objectives.
- **Web app** (`webapp/lib/extension-records.ts`): labels, details, comparisons and the Markdown report read these members alone, with no plugin, discovery or service asked (the showcase too). A plugin's model is labelled from its declaration, in the page's language: the declared label, each option by its declared label with its value and unit, then `（插件；…；仅定位）` (`仅定位，改变噪声功率` under `changes_power`), never as independent noise; without the record, by its id and options (`<id>（插件；length_mm=30, rho=0.5；仅定位）`). Two records' plugin models are one model when their ids, canonical options and `identity_sha256` are equal, never by label; titles and condition rows add `+ N 个插件指标` for metric plugins, and the library keeps one record per plugin, option values and code. The coordinate page restores no plugin evaluation or job. A Pareto report of a plugin group writes `noise=plugin:<id><canonical options JSON>` and the comment field `noise_identity_sha256=`.
- **Bundle** (`eeg-reproducibility-bundle/2`): `reproduction.plugins`, after `entrypoint`: `{"<group>:<name>": {"distribution", "version", "entry_point", "identity_sha256"}}`, what to install to reproduce the record. Absent for every other record.

## Radius sweeps (Python service only)

Runs up to 500 combinations of `electrode_counts` × `radii_mm` × `regions` × `data_priors` × `seed_indices` sequentially through the workspace queue (schema `radius-sweep` in `registry.SERVICE_FORMATS`).

| Method and path | Body | Answer |
| --- | --- | --- |
| `GET /api/radius-sweeps` | | `200` `{schema: "eeglayoutlab-radius-sweeps/1", sweeps}` (newest first, plus `{id, status: "unreadable"}`) |
| `POST /api/radius-sweeps/preview` | sweep input | `200` `{preview: {input, counts, runs}}` (read-only) |
| `POST /api/radius-sweeps` | sweep input | `201` `{sweep}` (starts immediately) |
| `GET /api/radius-sweeps/<id>` | | `200` `{sweep}` |
| `POST /api/radius-sweeps/<id>/cancel` | `{}` | `200` `{sweep}` |
| `POST /api/radius-sweeps/<id>/resume` | `{}` | `200` `{sweep}` (from `paused`) |
| `DELETE /api/radius-sweeps/<id>` | | `200` `{deleted: id}` |

JSON bodies ≤ `64 KiB` (`413` / `415`). Axes deduplicate and sort; expansion order is priors → regions → counts → radii → seeds. Shared fields (`noise_model`, `allocation_mode`, `objective_mode`, `min_spacing_mm`) plus run option `time_limit_seconds` apply to all runs. Statuses: sweep `running | paused | cancelling | completed | cancelled`; run `invalid | refused | pending | submitted | completed | no_layout | failed | timeout | cancelled`. Limits: 1 active sweep at a time, max 100 sweeps per workspace, max `2 MiB` per sweep file.

## Personal heads (Python service only)

Builds a head package and scalp-node table from user T1 (optional T2) MRI inside `W/heads/<id>` (`id`: `personal-<12 hex>`).

| Method and path | Body | Answer |
| --- | --- | --- |
| `GET /api/personal-heads` | | `200` `{schema: "eeglayoutlab-personal-heads/1", requirements, active, heads}` |
| `POST /api/personal-heads` | `{label}` | `201` `{head}` (`draft`) |
| `GET /api/personal-heads/<id>` | | `200` `{head, log_tail}` (last 40 lines / ≤ 8 KiB) |
| `PATCH /api/personal-heads/<id>` | `{label}` | `200` `{head}` |
| `PUT /api/personal-heads/<id>/scans/t1` or `/t2` | raw NIfTI bytes | `200` `{head}` |
| `DELETE /api/personal-heads/<id>/scans/t2` | | `200` `{head}` |
| `POST /api/personal-heads/<id>/build` | `{}` | `200` `{head}` (`running`) |
| `POST /api/personal-heads/<id>/cancel` | `{}` | `200` `{head}` |
| `POST /api/personal-heads/<id>/resume` | `{}` | `200` `{head}` (reuses finished stages) |
| `DELETE /api/personal-heads/<id>` | | `200` `{deleted: id}` |

**Upload rules:** `application/octet-stream` with `Content-Length <= 1 GiB` (≤ 2 GiB decompressed), 3D NIfTI-1/2 (`.nii` / `.nii.gz`), 64–1024 voxels/axis, `0.3–2.0 mm` voxels, ≥ 100 mm span, mm units.
**Build:** One build at a time per computer (lock in user data dir). Stages: `check`, `charm`, `package`, `table` (`--jobs 3 --block-size 16 --method source-reciprocity`, `step: "source_solves"` over 4,352 sources), `verify` (weights `.01, .82, .07, .09, .01`). Max 20 heads per workspace.
**Evaluation:** Standard `evaluate` with `head_id: "personal-…"`, executed via the worker module `eeglayoutlab.workers.personal_head_evaluation --head-root P`; workspace paths in logs/stderr are rewritten to `workspace:`.

## Shared library visibility (legacy Node host)

The Python service omits `visibility` and `library_scope` (`/api/local-compute/library/<id>/visibility` returns `404`). On the legacy Node host, visitor records carry `visibility: {scope, review, owned, state, published_by_me, reason}` and `POST /api/local-compute/library/<id>/visibility` (`{"public": true|false}`) toggles publication.

## Compatibility verification

```sh
.runtime/simnibs-4.6.0/bin/python -B -m pytest -q -p no:cacheprovider tests/test_api_contracts.py
```
