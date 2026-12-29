# EEGLayoutLab 1.0.0: developer handover for new search, optimization and evaluation methods

**Scope.** This guide describes EEGLayoutLab 1.0.0 with its review fixes, as committed together with this guide. It is for a developer who will add search algorithms, optimization algorithms or evaluation methods after 1.0. It covers the module layers, the two main entry points (`search_layout`, `evaluate_design`), multi-head search, spacing checks, the job queue, cache identity and history, the public/internal boundary, where new methods can be wired in today, and the tests and records such a change needs. It describes software interfaces and development rules only; it does not propose any algorithm. Paths are relative to the repository root, and each claim names a file and symbol so it can be checked. Where code and documentation disagree, the code wins; section 15 lists the disagreements still known.

## Contents

1. [Module structure and dependency directions](#1-module-structure-and-dependency-directions)
2. [`search_layout`](#2-search_layout)
3. [`evaluate_design`](#3-evaluate_design)
4. [Multi-head joint search and per-head re-evaluation](#4-multi-head-joint-search-and-per-head-re-evaluation)
5. [Electrode spacing checks and the mapped geometry](#5-electrode-spacing-checks-and-the-mapped-geometry)
6. [Job queue](#6-job-queue)
7. [Cache identity, model versions and historical results](#7-cache-identity-model-versions-and-historical-results)
8. [Boundaries: public API, workflows, science](#8-boundaries-public-api-workflows-science)
9. [Stable 1.0 surface versus internal interfaces](#9-stable-10-surface-versus-internal-interfaces)
10. [Where new methods plug in today](#10-where-new-methods-plug-in-today)
11. [What the plugin system can and cannot extend](#11-what-the-plugin-system-can-and-cannot-extend)
12. [Adding a method without breaking results and caches](#12-adding-a-method-without-breaking-results-and-caches)
13. [Tests a new method needs](#13-tests-a-new-method-needs)
14. [Reading list](#14-reading-list)
15. [Known stale statements in docs and docstrings](#15-known-stale-statements-in-docs-and-docstrings)

---

## 1. Module structure and dependency directions

### 1.1 Packages

All Python code is one package, `src/eeglayoutlab/`. The web app is TypeScript under `webapp/`. The Node host was removed in phase 4; the git tag `node-host-freeze` keeps it.

| Package | Role | In a worker closure? |
| --- | --- | --- |
| `plugins/` | Public plugin interface (`NoiseModel`, `LayoutMetric`, `CoordinateFormat`, values, errors, `API_VERSION`) and the conformance kit `plugins/testing.py`. Standard library and numpy only. | Yes: the `design_evaluation` and `coordinate_format` workers |
| `core/` | Numbers in, numbers out. Metrics (`core/metrics/`), geometry (`core/geometry/`), searches (`core/search/`), the LMMSE kernel (`core/evaluation/lmmse.py`), simulation (`core/simulation/`), models (`core/models/`), ranking (`core/decision/`, `core/pareto.py`), value types (`core/types.py`). | Yes, except `core/decision/` and `core/pareto.py` |
| `adapters/` | Files, formats, data packages (`adapters/data_files.py`), code identity (`adapters/code_identity.py`), runtime identity (`adapters/runtime_identity.py`), package resources (`adapters/resources.py`), plugin loading and plugin identity (`adapters/extensions/`). | Yes |
| `forward/` | Forward fields: bank (`forward/bank.py`), layout fields (`forward/layout_fields.py`), head packages (`forward/head_package.py`), scalp-node tables, FEM. | Yes |
| `workflows/` | Use cases: request rules plus orchestration of core and forward (`workflows/radius_search.py`, `workflows/design_evaluation.py`, `workflows/head_search.py`, `workflows/shared_radius_search.py`, ...). | Yes |
| `workers/` | Thin process entry points, one module per worker, plus `workers/closures.json` and `workers/closure.py`. | They are the workers |
| `resources/` | Package copies of `configs/`, `webapp/public/` files, `data/manifest.json`, `data/packages.json` and `examples/` (`adapters/resources.py`). | Declared files enter keys (section 7) |
| `compat/` | JavaScript-compatible helpers (for example `compat/jssort.py`). Standard library only. | No |
| `schemas/` | Request formats (pydantic), canonical JSON (`schemas/jsjson.py`), option lists (`schemas/options.py`), the request registry (`schemas/registry.py`). | No |
| `jobs/` | Task system: identities and keys, records, queue, adapters per kind, library. | No |
| `server/` | FastAPI service and routes (`server/routes/compute.py`, `server/routes/library.py`, `server/routes/community.py`, ...). | No |
| `cli/` | Command line (`cli/run.py` for `evaluate`, `search`, `study`; `cli/examples.py`; `cli/plugins.py`). | No |
| `data/` | Data-package store and the `eeglayoutlab data` commands (`data/store.py` resolves the data directory). | No |
| `figures/` | Figure helpers of the service. | No |
| `api.py`, `layout_files.py` | Public Python API and coordinate files. They sit above all layers, beside `cli/`. | No |

### 1.2 Import directions

`tests/cli/test_package_layers.py::test_the_direction_of_the_imports` enforces these directions. A package may import only the packages listed.

| Package | May import |
| --- | --- |
| `plugins` | `plugins` |
| `compat` | `compat` |
| `core` | `core`, `compat`, `schemas`, `plugins` |
| `adapters` | `adapters`, `core`, `compat`, `schemas`, `plugins` |
| `forward` | `forward`, `adapters`, `core`, `compat`, `schemas`, `plugins` |
| `workflows` | `workflows`, `forward`, `adapters`, `core`, `compat`, `schemas`, `plugins` |

Further rules:

- The one exception is `adapters/model_data.py`, which imports `jobs.nodepath` and `jobs.runtime`.
- `plugins/testing.py` may import `plugins`, `adapters` and `layout_files`, inside functions only.
- The modules that came from the old `compact_eeg` package import only `eeglayoutlab.core.*`: `core/metrics`, `core/evaluation`, `core/search`, the geometry modules `surface`, `packing_pilot`, `fixed64_geometry`, `multiregion_geometry` and `radius_domain`, `core/simulation` and `core/models/data_prior.py` (`test_the_science_that_came_from_compact_eeg_imports_the_core_alone`).
- The layer table lets `core` import `schemas` and `compat` (for example `core/pareto.py` uses `schemas.jsjson`), but the closure rule is stricter: **no module a worker runs may import the task system.** `tests/test_worker_closure.py` defines `SERVICE = (jobs, server, cli, schemas, data, compat, figures)` and checks that no closure holds them; a closure may hold only `SCIENCE = (workers, core, forward, adapters, workflows, plugins)`.
- The task system never imports a worker-run module to compute. It starts a worker process (`jobs/launch.py`).

### 1.3 Workers and their closures

A worker is a module `eeglayoutlab.workers.<name>`. `jobs/launch.py` starts it as `python -u -m eeglayoutlab.workers.<name>` with the code tree first on `PYTHONPATH`, and sets `PYTHONSAFEPATH=1` and `PYTHONDONTWRITEBYTECODE=1` (`MODULE_ENV`). In the installed form it starts through `LOADER` (`python -u -c LOADER eeglayoutlab.workers.<name>`) instead. The search and evaluation workers read one JSON request on stdin and write JSON lines (`progress`, `result`, `error`) on stdout. `run_local_radius_compute` also has a `--serve` mode that answers one request per stdin line and emits `ready` events (its module docstring).

`src/eeglayoutlab/workers/closures.json` (schema `eeglayoutlab-worker-closures/2`) records, for each of the 16 workers, every project module its entry reaches through any import statement, plus the resource files those modules declare in `RESOURCES`. The workers that matter for new methods:

| Worker | Entry calls | Used for |
| --- | --- | --- |
| `run_local_radius_compute` | `workflows.radius_search.LocalRadiusComputer` | Search on the Ernie template |
| `run_head_radius_compute` | `workflows.head_search.HeadRadiusComputer` | Search scored on another head |
| `run_shared_radius_compute` | `workflows.shared_radius_search.compute_shared_radius` | Joint search over several design heads |
| `design_evaluation` | `workflows.design_evaluation.main` | Fixed-coordinate evaluation, plugins included |
| `electrode_editor`, `personal_head_evaluation` | `workflows.electrode_editor`, `workflows.personal_head` | Editing and personal heads |
| `run_source_reception`, `run_source_reception_v2` | `workflows.source_reception`, `workflows.source_reception_v2` | Signal simulation |

Closure facts a method author needs:

- `core.search.local_radius`, `core.search.multiregion_search`, `core.search.area_budget_study`, `core.geometry.radius_domain` and `core.metrics.scoring` are in exactly the three radius closures.
- `core.metrics.layout_search_metrics` (the scoring engine) is in six closures: the three radius workers plus `design_evaluation`, `electrode_editor` and `personal_head_evaluation`. Editing it moves design, editor and personal-head keys as well as radius keys.
- `core.decision` and `core.pareto` are in no closure.

Regenerate the manifest with `PYTHONPATH=src python -m eeglayoutlab.workers.closure --write`; `--check` only compares. The reader refuses star imports of project modules, and imports by a computed or relative name it cannot resolve.

---

## 2. `search_layout`

Defined in `src/eeglayoutlab/api.py` (`search_layout`). Documented in `docs/python-api.md`.

### 2.1 Signature

```python
search_layout(*, region_count, radius_mm, mode, mask_codes=None, electrode_count=None,
              allocation_mode=None, objective_mode=None, noise_model=None, data_prior=None,
              min_spacing_mm=None, seed_index=None, head_id=None, design_head_ids=None,
              time_limit_seconds=None, root=None, progress=None) -> dict
```

### 2.2 Parameters and the canonical request

The request rules live in two places that must agree: `workflows/local_radius_compute.py::validate_request` (what the worker accepts) and `schemas/radius_search.py::normalize_request` / `submitted_request` (what the service keys). `api._search_request` builds the request: it omits defaults, sorts `mask_codes` into catalog order and sorts `design_head_ids`.

| Member | Values | Default (omitted from the request) |
| --- | --- | --- |
| `region_count` | 1, 2, 3, 4, 6 (`REGION_COUNTS`) | required |
| `radius_mm` | 15 to 80, step 5 (`RADII_MM`) | required |
| `mode` | `whole_surface`, `low_hair`, `preset` (`MODES`) | required |
| `mask_codes` | preset only: exactly `region_count` codes from `PL PR AL AR FL FM FR OL OR` (`MASK_CODES`), repeats allowed, sorted into this order by `submitted_request` | none |
| `noise_model` | a spatial preset `{kind: 'spatial', rho: 0.5, length_mm: 10, 20 or 40}`; the API also takes the names `spatial_10`, `spatial_20`, `spatial_40` (`api._NOISE_PRESETS`). `brain_background` and plugin noise are refused for search. | `iid` |
| `data_prior` | an `eeg-data-prior/1` prior in canonical form; Ernie only; not with `noise_model` | none |
| `allocation_mode` | `adaptive` (needs at least 2 regions) | balanced |
| `objective_mode` | `composite`, `field` (`SearchObjective` in `schemas/radius_search.py`) | `min` |
| `electrode_count` | 8, 12, 16, 24, 32, 48 | 64 |
| `min_spacing_mm` | 0.01 to 12 mm, at most two decimals (`schemas/options.py`: `MIN_SPACING_MM`, `MAX_SPACING_MM`, `SPACING_VALUE`) | 4 |
| `seed_index` | 1 to 9 | 0 |
| `head_id` | a head id (`HEAD_ID_PATTERN`, at most 40 characters) | none |
| `design_head_ids` | at least two distinct heads; sorted; stored after all other members | none |

Rules worth knowing:

- `electrode_count` must be at least 4 per region with `adaptive` (`MIN_ADAPTIVE_REGION_ELECTRODES`) and 2 per region otherwise.
- `time_limit_seconds` (30 to 900 whole seconds, default 135; `TIME_LIMIT_RANGE_SECONDS`) is a **run option**, not a request member. It never enters the request, the key or the identity. `schemas/radius_search.py::split_submission` (service) and `workflows/local_radius_compute.py::split_time_limit` (worker) take it off.
- The search seed is `search_seed` in `workflows/local_radius_compute.py`. It hashes `SEED_NAMESPACE = "strict-radius-local/3-external-exposure"` with the canonical request minus `noise_model`, `data_prior`, `allocation_mode`, `objective_mode`, `electrode_count` and `min_spacing_mm`. These options therefore do not change the seed; `seed_index` does.

### 2.3 Which computation runs

`api.search_layout` runs the worker's code in-process: no subprocess, no key, no record. In order it builds the request, checks head ids, checks the time limit, runs the worker's own validation (`split_request` and/or `validate_request`), applies the capacity check (`jobs/radius_capacity.check`, section 5), then `_data_files(root)` and `_refuse_missing_base`, then refuses a missing head package, then computes:

| Condition | Code | Call |
| --- | --- | --- |
| `design_head_ids` given | `workflows/shared_radius_search.py` | `compute_shared_radius(files, request, {}, stages, time_limit_seconds=)` |
| `head_id` given | `workflows/head_search.py` | `HeadRadiusComputer(files, head_id, spacing, None, stages)`, then `.refusal(validated)`, then `.compute(request, stages, time_limit_seconds=)` |
| neither | `workflows/radius_search.py` | `LocalRadiusComputer(files, stages).compute(validated, stages, time_limit_seconds=)` |

The API reads heads only from the root's installed `head-<id>` packages (`head_roots={}` for the joint search, `head_root=None` for the head search). `api._prepare(worker, threads)` first imports the worker's closure from `closures.json` and limits threads with `threadpoolctl` (`_THREADS['search'] = 2`). Calls are serialized by the module lock `_LOCK` (an `RLock`).

Inside `LocalRadiusComputer.compute`:

1. `check_time_limit` and `validate_request`.
2. Build a `core.geometry.radius_domain.RadiusDomain` for the regions.
3. `core.search.local_radius.select_radius_center_combinations(...)`.
4. `core.search.local_radius.bounded_radius_search(domain, engine, combinations, seed, progress, *, deadline_monotonic, work_budget, adaptive_allocation, objective_mode, total_electrodes, enable_localization_proxy, spacing_m, center_tuples_exhaustive)`. It returns a `core.types.SearchOutcome`.
5. `domain.validate(snapshot, spacing_m=, adaptive_allocation=, total_electrodes=)`, the final geometry check.
6. Score the winner, localize against the standard64 reference, and build the result.

The scoring engine is `core.metrics.layout_search_metrics.LayoutSearchMetrics`, built by `LocalRadiusComputer.engine_for(model, prior)`. `bounded_radius_search` calls `core.metrics.scoring.require_scoring` before it searches.

### 2.4 Output

A dict: the worker's result plus `total_elapsed_seconds`.

| Member | Content |
| --- | --- |
| `status` | `completed` or `no_layout` |
| `request` | the canonical request computed |
| `layout` | `id`, `xyzMm`, `regionIndices`, `referenceXyzMm`, `regionPatchVertexIndices`, `regionAreasCm2`, `candidateBankIndices`, `electrodeVertexIndices`, `centerVertexIndices`, `centerXyzMm`; `None` for `no_layout` |
| `metrics` | `field_relative`, `field_absolute`, `reference_field_absolute`, `sensitivity_tail`, `localization_relative`, `conditional_global`, `median_mm`, `p90_mm`, `p95_mm`, reference values, `localization_utility`, `reference_localization_utility`, `effective_rank` |
| `geometry` | from `RadiusDomain.validate`: `actual_region_counts`, `requested_radius_mm`, `common_graph_radius_mm`, `maximum_electrode_graph_distances_mm`, `union_area_cm2`, `region_areas_cm2`, `minimum_chord_distance_mm`, ... |
| `provenance` | `algorithm_version` (`ALGORITHM_VERSION = "strict-radius-local/13-own-stage-merit"`), `code_sha256` (`{module: sha256}`), `search_budget`, `physical_electrode_count`, `minimum_chord_spacing_mm`, data digests, limitations; plus `head_model` and `head_search` or `shared_search` in those modes |
| `diagnostics` | search trace; `search_stop` = `{work_units, work_budget_units, budget_reached, deadline_reached}` plus `time_limit_seconds` when a limit was given (`SearchStop.json`) |
| `elapsed_seconds` | the worker's own timing |
| `message` | for `no_layout` |

The work budget is fixed: `SEARCH_BUDGET["work_budget_units"] = 12_000_000` in `core/search/local_radius.py`. The members of public results are held by `tests/test_public_results.py`.

### 2.5 Refusals

| Raised | When | Defined in |
| --- | --- | --- |
| `ValueError` | invalid request (validation message), a root that holds another copy of the code, a bad head id | `workflows/local_radius_compute.py`, `workflows/head_search.py`, `workflows/shared_radius_search.py`, `api._root`, `api._check_head_id` |
| `api.CapacityRefusal` (`reason`: `region_capacity`, `each_region_capacity`, `total_capacity`) | the capacity table proves the request impossible (section 5.1) | `jobs/radius_capacity.py` |
| `api.MissingDataPackage` (`package`) | no `base` package, or a head's package or scalp-node table missing | `api.py` |
| `api.HeadSearchRefusal` (`event` with `code`) | `head_region_capacity` or `head_region_share` from `HeadRadiusComputer.refusal`; `head_reference_screen` when the mapped standard64 reference fails, raised while the head's candidates are mapped (`head_search.map_candidate_bank`, also in the joint search) | `workflows/head_search.py` |

A search that runs but finds nothing returns `status: "no_layout"`; it does not raise. `diagnostics.infeasibility_certified` is `true` only when the exact-construction fallback proved every admissible centre tuple empty: no start found a layout, the centre tuples were exhaustive, the orderings were covered and no node, work or time limit stopped it (`core/search/local_radius.py`, around line 833).

---

## 3. `evaluate_design`

Defined in `src/eeglayoutlab/api.py` (line 715). The use case is `workflows/design_evaluation.py`.

### 3.1 Signature

```python
evaluate_design(design=None, *, xyz_mm=None, region_indices=None, name=None, action='evaluate',
                radius_mm=6, seed=42, noise_model=None, data_prior=None, conductivity_scenario=None,
                head_id=None, robustness=None, min_spacing_mm=None, extension_metrics=None,
                root=None, progress=None) -> dict
```

### 3.2 Request

`workflows/design_evaluation.py` defines `REQUIRED_FIELDS = {action, design, radius_mm, seed}` and `OPTIONAL_FIELDS = {noise_model, conductivity_scenario, head_id, robustness, data_prior, min_spacing_mm, extension_metrics}`. `validate_request` checks, among others:

- 8 to 64 distinct finite points (`MINIMUM_ELECTRODES = 8`). 64 points use the 64-point rules; fewer use `_check_subset_design`, with at least 2 electrodes per region (`MINIMUM_REGION_ELECTRODES`).
- Every coordinate component is at most 500 mm in absolute value (`np.max(np.abs(xyz)) > 500` is refused).
- `action` is `evaluate` or `perturb`; `radius_mm` is 3, 6 or 10; `seed` is 0 to 9999.
- The design's minimum pairwise distance is at least the request's spacing minus 1e-7 mm.
- `conductivity_scenario` and `head_id` each apply to `action='evaluate'` only and cannot be combined. `data_prior` must be canonical and is not combined with `noise_model` or `head_id`.

### 3.3 Steps in `api.evaluate_design`

1. `_root`, `_prepare`, then `_design_request` builds the request.
2. If plugins are selected: `_plugin_options_aside`, `_refuse_outside_plugin_bounds`, `validate_request` on the shaped request, then `_plugin_selection`.
3. `_check_head_id`, then `design_evaluation.validate_request`.
4. `_data_files(root)`, then `_refuse_missing_base`.
5. Inside `computing()`: `_refuse_missing_fields`, then `design_evaluation.evaluate(request, files, progress=, worker=design_evaluation.WORKER, plugins=)`.

`_refuse_missing_fields` decides as `evaluate` will:

- A scenario needs `scalp-node-table-<scenario>` and `scalp-node-table`.
- A head needs `head-<id>` and its scalp-node table.
- For `action='evaluate'` only: bank candidates and the exact standard64 need no new field; other coordinates need `scalp-node-table`, without which the call raises `NeedsFEM` (the CLI `eeglayoutlab evaluate` can solve FEM instead).

### 3.4 Output

`schema` is `design-evaluation/2`, or `design-evaluation/3` when a plugin is selected (`PLUGIN_SCHEMA`). Members:

- `status`, `request`.
- `forward_mode`: `cached_fem`, `scalp_node_table`, `direct_fem` or `head_scalp_node_table`.
- `nominal`: `field_relative`, `field_absolute`, `reference_field_absolute`, `sensitivity_tail`, `localization_relative`, `median_mm`, `p90_mm`, `reference_median_mm`, `reference_p90_mm`.
- `projection_max_mm` and `evaluated_xyz_mm`.
- `trials`: 4 entries for `perturb`, else `[]`.
- `provenance`: its `code_sha256` is `code_identity.digest(data_files.plain(root), worker)`; the worker is `design_evaluation`, or `personal_head_evaluation` for a personal head in the service.
- `robustness`, when requested.
- `extension_metrics`, when metric plugins are selected.
- `native_qa`: with `head_id`, `native_qa.head` holds `minimum_spacing_mm`, `head_xyz_mm` and the head package's provenance.
- `elapsed_seconds`.

The service re-checks every stored result with `jobs/design_result.py::validate_design_result`: among other checks, projection at most 2 mm, evaluated points at least the request's spacing apart (`实际评价坐标点距不足`), consistent relative and absolute scores, and the right schema for plugin use.

### 3.5 Refusals

`ValueError` (validation), `MissingDataPackage`, `NeedsFEM`, `MappedLayoutRefusal` (section 5), `PluginSelectionError` and `PluginRunError` (with `reason`). Reason codes are listed in `contracts/public-surface.json` under `reasons`.

---

## 4. Multi-head joint search and per-head re-evaluation

Three head-related operations exist, in different places:

| Operation | Where | Python API |
| --- | --- | --- |
| Search scored on one other head | `workflows/head_search.py` (`HeadRadiusComputer`) | `search_layout(head_id=...)` |
| Joint search over design heads | `workflows/shared_radius_search.py` (`compute_shared_radius`) | `search_layout(design_head_ids=[...])` |
| Fixed re-evaluation per head and on held-out heads | `webapp/client/layout-recommendation.ts` (`runLayoutRecommendation`) | **No Python orchestration.** Call `evaluate_design(head_id=...)` per head yourself. |

### 4.1 Head search (`head_id`)

- `split_request` takes `head_id` out before `validate_request`, so the seed and localization stream are those of the same request on Ernie. A `data_prior` is refused (`HEAD_DATA_PRIOR`).
- Candidates are the Ernie bank candidates mapped to the head with `head_package.map_points`. A candidate is kept when it is admissible on Ernie, lies within `LAYOUT_PROJECTION_LIMIT_MM` (10 mm) of the head's scalp, passes the head's exposure screen, and its supporting vertices are rows of the head's scalp-node table.
- `spacing_cover` then drops candidates, by a greedy vertex cover (most conflicts first), so that no two candidates at least `s` apart on Ernie come closer than `LAYOUT_SPACING_FRACTION × s` (0.75 × s) on the head. The cover is greedy, not guaranteed minimal.
- `HeadRadiusComputer.refusal` refuses before searching when a site keeps fewer candidates than its electrodes (`head_region_capacity`) or less than `SHARE_FLOOR = 0.80` of its Ernie candidates (`head_region_share`). A mapped reference that fails the screen raises `head_reference_screen` earlier, while the computer is built.
- The result is in Ernie coordinates, with the head's scores, `provenance.head_model` and `provenance.head_search`.

### 4.2 Joint search (`design_head_ids`)

- `workflows/shared_radius_search.py::split_request` requires at least two distinct heads and refuses `head_id`, `data_prior` and `objective_mode='composite'`, with English `ValueError` messages. The service's Chinese messages (`DESIGN_HEAD_IDS_VALUE`, `DESIGN_HEAD_IDS_CONFLICT`, `DESIGN_HEAD_IDS_OBJECTIVE`) belong to `schemas/radius_search.py::normalize_request`. The IDs are sorted. The search always uses the field objective, whether or not the request names it.
- **Which heads.** The caller chooses them; there is no automatic choice. `api.search_layout` passes `head_roots={}`, so each head is read from the root's installed `head-<id>` package. The service also accepts personal heads of the workspace: `jobs/radius.py::RadiusJobs._head_arguments` passes `--head-root <id>=<folder>` for each personal design head, `workers/run_shared_radius_compute.parse_head_roots` builds `head_roots`, and `compute_shared_radius` reads `head_roots.get(head_id, template.root)`.
- **Minimum number of design heads: 2.** The web app checks this again (`RECOMMENDATION_HEADS_INVALID`), together with distinct, valid held-out heads disjoint from the design heads.
- **Candidates.** A candidate must be admissible on Ernie and kept (near, screened, in the table) on every design head.
- **Spacing.** `core.geometry.radius_domain.JointSpacing` enforces the full spacing `s` on Ernie and on every design head at once.
- **Scoring.** `MaximinFieldEngine` scores the worst head's field retention only. It declares `scoring_capabilities = ScoringCapabilities(objectives=("field",), incremental=True, pruned_objectives=(), nonlocal_margin=False)`. The objective is recorded as `"maximum_worst_head_field_relative"`.
- **Infeasibility.** With fewer joint candidates than electrodes, no search runs: the result is `no_layout` with `diagnostics.infeasibility_certified: true`.
- **Final check.** `DesignHead.report` runs `head_package.layout_screen` on each head at the full spacing. A failure raises `RuntimeError("shared layout failed the final spacing or scalp screen: <head>")`.
- **Result.** `provenance.shared_search` holds `{schema: "shared-radius-search/1", design_head_ids, spacing_mm, joint_candidate_count, joint_candidate_sha256, objective, template_minimum_spacing_mm, heads}`; after a search it gains per-head measurements in `heads`, `worst_field_head_id`, `median_field_relative` and `worst_field_relative`. Top-level `metrics` aggregate across heads: the worst head's field, the minimum of the other scores and the maximum of the millimetre errors.

### 4.3 Missing head data

| Situation | Behaviour |
| --- | --- |
| `head-<id>` package or its scalp-node table not installed | `api.search_layout` and `api.evaluate_design` raise `MissingDataPackage(package='head-<id>')` before computing; for a joint search its `packages` names every head package missing, `package` first, and the message gives each install command (`--from` for a head with no download URL) and, when fewer than two heads are installed, how many are (`jobs/missing_data.py::head_shortfall`). The service refuses a packaged head with `NOT_PRECOMPUTED = '该头模或其头皮节点表尚未预计算'` (`jobs/head_search.py`), from `jobs/identity.py::head_rows` (evaluations and searches) and from the head-search identity's package digests; for a joint search, `server/routes/compute.py::missing_data` replaces that refusal, and `共用布局至少需要两个不同的设计头模` when fewer than two heads are installed, with `jobs/missing_data.py::shared_refusal`'s message, which names the packages and commands (the command line's `search` does the same). A personal head that is missing or unfinished gets `NOT_READY` (`jobs/personal_heads.py`). These are `IdentityError`s, a `ValueError`, so the route answers 400. The messages recorded from the Node host are unchanged on every other path. |
| Table missing inside the worker | `design_evaluation.head_space` raises `ValueError('头模 … 的头皮节点表尚未预计算。')` |
| Head mapping built from another Ernie surface | `design_evaluation.head_space` raises `ValueError('头模 … 的映射基于另一版本的Ernie表面。')` |
| Head scalp-node table identity mismatch | service message `TABLE_MISMATCH` (`jobs/head_search.py`) |
| `base` not installed | the identity of every kind reads the bank first; the service answers a submission or lookup that fails then with 400 `BASE_MISSING` (`jobs/missing_data.py`), a library read keeps Node's 500 `计算记录无法读取` (logged once while `base` is missing, `server/routes/library.py::LibraryRoutes.answer`; the record pages show the data notice), in the command line a request of `evaluate` or `search` that passes its own checks fails with that message (exit 1, `cli/run.py::_missing_base`) and `study` refuses before it prepares a case (exit 2), `api` raises `MissingDataPackage('base')` |
| Head data changes after a key was formed | the key's `data` member changes, so the stored result is not reused (section 7) |

### 4.4 Per-head fixed re-evaluation and held-out heads (web app only)

`runLayoutRecommendation` in `webapp/client/layout-recommendation.ts`:

1. **Search.** It submits `local-compute` jobs, with `design_head_ids` in shared mode (a data prior is refused there), and collects unique layouts.
2. **Fixed re-evaluation.** It evaluates each layout on each design head through `design-evaluation` jobs. `fixedRequest` sets `action: 'evaluate'`, `radius_mm: NEAREST_RADIUS_MM` (6), `seed: NEAREST_SEED` (42), `head_id`, the request's `data_prior` or `noise_model`, and the candidate's spacing.
3. **Classification.** `fixedEvaluation` sorts each answer into three outcomes:
   - `geometry_refused`: a failed job whose message starts with `布局映射到头模 <id> 后` and ends with `该布局在此头模上不评价。` (the projection, exposure and spacing refusals of `head_space`); or a completed job whose `native_qa.head.minimum_spacing_mm` is below the full required spacing minus 1e-7 mm. The evaluation itself admits 0.75 × s; the recommendation requires 1.0 × s.
   - `unavailable`: any other failure (including a failed reference screen, non-finite head fields or a head that cannot load), or missing metrics.
   - `evaluated`: otherwise.
4. **Ranking.** `recommendMultiHead` (`webapp/lib/layout-recommendation.ts`, policy `joint`) ranks on design heads only. The winner and minimum are fixed before any held-out evaluation is requested.
5. **Held-out heads.** Only when every search completed, and only the recommended winner and minimum are evaluated on them.

A Python user who wants the same protocol must write it: one `search_layout(design_head_ids=...)` call, then `evaluate_design(xyz_mm=..., region_indices=..., head_id=h, min_spacing_mm=s)` for each head, reading `result['native_qa']['head']['minimum_spacing_mm']` to apply the full-spacing check.

---

## 5. Electrode spacing checks and the mapped geometry

### 5.1 Where spacing is checked

| Stage | Check | Code |
| --- | --- | --- |
| Request | `min_spacing_mm` 0.01 to 12 mm, at most two decimals; 4 is the default and is dropped | `schemas/options.py` (`MIN_SPACING_MM`, `SPACING_VALUE`), `workflows/local_radius_compute.py::validate_request` |
| Before a search (service, CLI and API) | the capacity table `configs/radius_capacity.json` (`eeglayoutlab-radius-capacity/1`) proves a site cannot hold its share → `CapacityRefusal`. It covers only 6, 8, 10 and 12 mm and is used only while it names the root's bank and admission pointer digests; otherwise nothing is judged. Never applied at 4 mm, never on a lookup, not a key input. | `jobs/radius_capacity.py` (`assess`, `check`); table built by `workflows/radius_capacity.py` and `scripts/build_radius_capacity.py` |
| During a search | candidate pairs closer than `s` are never chosen together | `core/search/local_radius.py` (`spacing_m`), `core/geometry/radius_domain.py` |
| Joint search | full `s` on Ernie and every design head | `radius_domain.JointSpacing` |
| End of a search | `RadiusDomain.validate`: unique points, allocation, `Minimum physical spacing violated…`, regions not touching, radius cap | `core/geometry/radius_domain.py` |
| Head search candidate bank | 0.75 × s on the head (`spacing_cover`) | `workflows/head_search.py` |
| Evaluation request | design points at least `s` apart (minus 1e-7) | `workflows/design_evaluation.py::validate_request` |
| Evaluation projection | coordinates that are not bank candidates are projected onto Ernie's scalp: exposure screen, within 2 mm, and still at least `s` apart | `forward/layout_fields.py` (`candidate_projector`, `DEFAULT_SPACING_MM = 4`) |
| Evaluation on another head | layout screen at `LAYOUT_SPACING_FRACTION × s` (0.75 × s, 3 mm at 4 mm); the mapped standard64 must pass at `LAYOUT_MINIMUM_SPACING_MM` (3 mm) | `workflows/design_evaluation.py::head_space`, `forward/head_package.py::layout_screen` |
| Stored result | radius: `jobs/radius.py::validate_worker_result`; design: `jobs/design_result.py::validate_design_result` | service only |

### 5.2 Mapping refusals on another head

`head_space` first raises a plain `ValueError` when the head's scalp-node table is missing or the head was mapped from another Ernie surface. It then raises `MappedLayoutRefusal(message, head_id, xyz_mm)` (a `ValueError`), testing in this order and reporting the first failure:

1. The mapped standard64 reference fails the screen. The head is not used at all.
2. A layout electrode lies more than 10 mm from the head's scalp (`LAYOUT_PROJECTION_LIMIT_MM`).
3. An electrode lies on a face that fails the exposure screen, or not on rows of the head's scalp-node table.
4. The minimum mapped spacing is below the floor (0.75 × s).
5. The head's fields hold non-finite values.

### 5.3 The geometry reported when mapping fails

- **Python API.** The exception has `.geometry = {'head_id': <id>, 'head_xyz_mm': [[x, y, z], ...]}`: the layout as mapped, in the head's millimetres, one point per design point in the original order. It does not survive a pickle (`docs/stability.md`, known limits).
- **Worker.** `design_evaluation.main` emits `{'type': 'error', 'message': ..., 'mapped_geometry': e.geometry}`.
- **Service.** `jobs/design.py::DesignJobs._start` keeps `mapped_geometry` only for personal heads (`personal_heads.is_personal`), only when the head id matches, and only with one valid point per design point. The job view shows it only when `status == 'failed'`; `WorkspaceQueue.view(..., result=False)` drops it. For packaged heads the service shows the message only.
- **Web app.** `webapp/lib/mapped-layout-spacing.ts::personalMappedSpacing` reads `mapped_geometry`, or `native_qa.head.head_xyz_mm` of a completed job for the same head, and lists the pairs closer than the required spacing.

---

## 6. Job queue

The queue is internal: not public API (the HTTP API is outside semantic versioning, plan 0007 Q2). New search or evaluation methods usually run through it.

### 6.1 Kinds, lanes and storage

- `jobs/kinds.py`: `KINDS = ('local-compute', 'source-reception', 'design-evaluation', 'electrode-editor')`. Each kind's `Adapter` has `prepare`, `lookup`, `start`, `get`, `busy`, `pid`, `cancel` and `on_finish`; `finished_at`, `check_capacity` and `saved_result` are optional. `RadiusAdapter` handles the time limit (`deadline_flagged`, `DEADLINE_MESSAGE`).
- `jobs/slot.py`: `KIND_LANES = {'local-compute': 'search', 'design-evaluation': 'evaluate', 'electrode-editor': 'evaluate', 'source-reception': 'evaluate'}`. Each lane runs one job at a time, with an installation-wide lock. While the partner lane computes, a compute job starts only when available memory is at least `max(CONCURRENT_MEMORY_BYTES (2 GiB), the job's budget)` plus the part of the partner job's budget that its worker does not hold yet (`max(0, budget - held)`, for as long as the partner holds its permit; `held` is the worker's physical footprint on macOS and, on Linux, its resident pages that no file backs). The budgets go by the job: `search_peak_bytes` gives `SEARCH_PEAK_BYTES` (1.5 GiB) for a search on Ernie or on another head, `SEARCH_PRIOR_PEAK_BYTES` (2 GiB) with a data prior, and `SHARED_SEARCH_BASE_BYTES` (1 GiB) plus `SHARED_SEARCH_HEAD_BYTES` (410 MiB) for each design head of a shared layout, at least `SEARCH_PEAK_BYTES`; `evaluate_peak_bytes` gives `EVALUATE_TABLE_PEAK_BYTES` (1 GiB) for table/editor/bank-backed runs and `EVALUATE_PEAK_BYTES` (6 GiB) when direct native FEM may run or the request selects a plugin. They are the peaks of memory in use measured on 2026-12-24 with version 1.1.0 (listed in the [installation manual](installation.md#hardware-memory-disk-and-processors)) with a margin of about a quarter or more. Measure a new peak with `MallocLargeCache=0` in the worker's environment: on the Mac measured (macOS 27.2) the physical footprint left out a large block that a process had freed and used again, which hid about 0.7 GiB of a shared-layout search. When the partner lane computes in another process (another workspace on the same data directory), nothing is known of its job, and `UNKNOWN_PARTNER_MEMORY_BYTES` (6 GiB, the largest budget of an ordinary job) is set aside for it in place of a reservation (a format conversion asks its 1.5 GiB floor alone there). A job that would run alone starts whatever the reading. Coordinate format conversions (`POST /api/coordinates/read` and `/export` in `server/routes/coordinates.py`) probe and acquire the `evaluate` slot as `coordinate-format` under a lightweight budget (`FORMAT_CONCURRENT_MEMORY_BYTES` 1.5 GiB floor, `FORMAT_PEAK_BYTES` 256 MiB reservation) so a small file conversion asks less than a calculation does while a search runs; concurrent cold plugin catalog probes for the same `(catalog.json, root, executable)` coalesce through a per-environment lock in `jobs/extensions.py::environment_catalog`. Unknown available memory counts as short.
- `jobs/queue.py::WorkspaceQueue` persists `W/.eeglayoutlab/queue.json` (schema `eeglayoutlab-queue/2`). It accepts new tasks while fewer than `MAX_QUEUED = 50` are pending (queued, running or cancelling).
- Statuses (`STATUSES`): `queued`, `running`, `cancelling`, `completed`, `no_layout`, `failed`, `cancelled`, `timeout`.

### 6.2 Submission

| Route (`server/routes/compute.py`) | Effect |
| --- | --- |
| `POST /api/{kind}/lookup` (200) | `{hit: false}`, or `{hit: true, job}` for a stored result or a queued or running task of the same kind and key |
| `POST /api/{kind}/jobs` (202) | a hit as above, or `{job}`, a new queued receipt |
| `GET /api/{kind}/jobs/{id}` | the task view |
| `POST /api/{kind}/jobs/{id}/cancel` (202) | cancel (section 6.3) |
| `POST /api/local-compute/capacity` | the capacity verdict for a radius request |

`WorkspaceQueue.submit(kind, raw, lookup_only=False, expected_key=None, can_accept=None)`:

1. The kind's `prepare` forms the canonical request, the identity and the key.
2. `expected_key` mismatch → 409 (`IDENTITY_CHANGED`); `can_accept()` not true → 409 (`STUDY_ADMISSION`).
3. `lookup` finds a stored result → cached receipt (`hit: true`).
4. Else a queued or running task of the same kind and key is joined (`hit: true`).
5. A lookup stops here with `{hit: false}`.
6. The kind's `check_capacity` runs (radius: `CapacityRefusal` → 400).
7. Cache-only or paused service → 503; 50 pending tasks → 429; too many annotation variants → 413.
8. The task is queued.

`QueueError` carries 503, 429, 413, 409 and 404 (unknown kind or receipt). The routes add 415 (not JSON), 413 (body too large), 400 (invalid JSON, a normalizer's or identity `ValueError`, a `RadiusJobError`) and 500 (other errors). A radius body may carry `time_limit_seconds` beside the request members (`split_submission`).

### 6.3 Cancellation

`WorkspaceQueue.cancel(id, kind)`: a queued task becomes `cancelled` at once; a running one is stopped and stays `cancelling` until its job has finished.

### 6.4 Restart and recovery

At start-up, `WorkspaceQueue._restart`:

- `running` and `cancelling` tasks become `failed` with `INTERRUPTED_MESSAGE = '服务重启中断了计算，可重新提交'`; `queued` tasks stay queued.
- The formerly `running` ones, and earlier failed receipts carrying `INTERRUPTED_MESSAGE`, are candidates for recovery.
- Dispatch is blocked while a recorded worker process group may still be alive, or a spawn was started without a recorded pid. The block clears after a reboot (boot id) or with `eeglayoutlab serve --clear-interrupted` (`clear_interrupted`).

`recover()`, run by `start()`, promotes such a receipt to `completed` (or `no_layout`, for `local-compute` only) with `cached: true`, progress 1 and the stored `finished_at`, when the kind finds a valid stored result for the same request text and key. It skips receipts still marked `starting` or with a live process group. Otherwise the task stays `failed`.

At dispatch (`_launch`) the kind's `prepare` runs again. A key that changed while the task was queued fails it with `DISPATCH_KEY_CHANGED = '排队后模型或代码已更新，请重新提交'`; a job key that differs after the start is cancelled and failed the same way.

### 6.5 Reading results

- The view (`task_view` plus `progress`, `message`, `queue_position`, `result`): `id`, `key`, `kind`, `request`, `status`, `stage`, `created_at`, `finished_at`, `cached`, `source`, `catalog`, and for failed design jobs `mapped_geometry` (section 5.3). `view(result=False)` drops `result` and `mapped_geometry`.
- The result library is `server/routes/library.py` (`/api/local-compute/library`, `/api/local-compute/library/{id}`, `.../bundle`, and the editor, reception and head listings). `server/routes/community.py` serves only the queue status (`/api/community/status`) and the signal-reception records (`/api/community/records`, `/api/community/records/{id}/result`).
- On disk (the layout is not public; use the commands): `<data dir>/results/<dir>/<key>/`, with `<dir>` from `jobs/records.py::RECORD_DIRECTORIES`: `radius-search`, `design-evaluation`, `electrode-editor`, `source-reception`, `source-reception-v2`.
  - `cache.json` differs by kind: a radius record holds `{key, request, result, result_sha256, finished_at}` (no identity); a design record holds `{key, identity, result, result_sha256, finished_at}`.
  - Each job writes `request.json` (`{request, identity, key}`) and `job.json` under `<key>/<job-id>/`.
  - `publish_cache` uses `os.link`, so a valid record is never replaced.
- A radius result cut by the time limit (`deadline_reached: true`) keeps its `job.json`, never publishes `cache.json` and is a miss for later lookups (`jobs/radius.py::RadiusCache`).
- The data directory is `$EEGLAYOUTLAB_DATA_DIR`, else `~/Library/Application Support/EEGLayoutLab` on macOS, `%LOCALAPPDATA%\EEGLayoutLab` on Windows and `$XDG_DATA_HOME/eeglayoutlab` (default `~/.local/share/eeglayoutlab`) elsewhere (`data/store.py`).
- The CLI (`cli/run.py`) writes run files (`eeglayoutlab-cli-run/2`) and study files (`eeglayoutlab-cli-study/2`) that hold keys and identities; it writes no service records. The Python API writes nothing.

---

## 7. Cache identity, model versions and historical results

### 7.1 Key

`jobs/identity.py::request_key` computes `key = sha256(JSON.stringify({request, identity}))` through `schemas/jsjson.sha256_hex`, which writes JSON exactly as JavaScript's `JSON.stringify` does. Service code does not use the standard `json` module for keyed text.

| Identity member | Content | Built by |
| --- | --- | --- |
| `schema` | identity schema (table below) | per kind |
| `code` | `{module name: sha256}` over the worker's closure, plus `eeglayoutlab/resources/<name>` digests of declared resources | `jobs/identity.py::code_digests`; workers read the same manifest through `adapters/code_identity.py` |
| `data` | `{package: content_sha256}` of the data packages read | `jobs/identity.py` (`radius_data`, `head_rows`, ...) |
| `threads` | thread count (2 for searches) | per kind |
| `runtime` | `{platform, distributions}` of the computing interpreter | `jobs/fingerprint.py::runtime_identity`, `adapters/runtime_identity.py` (`DISTRIBUTIONS`, `FEM_DISTRIBUTIONS`) |
| `extensions` | for a request that selects a plugin: `{entry key: {distribution, version, entry_point, code, distributions, declaration_sha256}}` in UTF-16 key order | entries by `adapters/extensions/identity.py::entry`, assembled by `jobs/extensions.py` (`Selected.extensions()`), passed by `jobs/design.py` to `jobs/identity.py::design_context`, which appends it last |
| `head`, `shared_heads` | `{schema: 'head-radius-search/1'}` or `{schema: 'shared-radius-search/1'}` | `jobs/head_search.py` |

| Kind | Identity schema | Builder |
| --- | --- | --- |
| Radius search, head search, joint search | `local-radius-queue/2` (`jobs/radius.py::RADIUS_IDENTITY_VERSION`) | `radius_identity`, `head_search_identity`, `shared_search_identity` |
| Design evaluation | `design-evaluation-cache/2`; `/3` with plugins (`PLUGIN_CACHE_SCHEMA`) | `jobs/identity.py::design_context` |
| Electrode editor | `electrode-editor-cache/2` | `jobs/editor.py` |
| Signal simulation | `source-reception-v1-cache/2`, `source-reception-v2-cache/2` | `jobs/reception.py` |

`tests/service/test_key_matrix.py` (design 0003, section 7) defines what moves a key, for the kinds design, editor, personal, radius, head, joint, v1, v2 and native:

- **Keys stay equal under:** `path` (same bytes elsewhere), `installed` (checkout versus installed form), `unrelated` (a non-numerical distribution in the environment), `label` (a data package's version label), `interpreter` (a numerical distribution of an interpreter whose runtime the key does not name).
- **Keys change under:** `module` (a byte of a closure module), `resource` (a byte of a declared resource), `data` (a byte of a data package the key names), `version` and `build` (of a numerical distribution of the interpreter whose runtime the key names), `threads` (the count the worker's code sets) and `platform`. v1 × resource is skipped.
- `tests/service/test_plugin_key_matrix.py` adds that a plugin the request does not select leaves keys equal whether it is installed, enabled, disabled, upgraded, has its declaration changed or is removed.

### 7.2 Provenance checks on read

- `jobs/radius.py::check_provenance` compares every `provenance.code_sha256` and `provenance.input_sha256` entry with the key's identity. A mismatch gives `任务排队后科学代码已变化`.
- `LocalRadiusComputer` and the joint search raise `Scientific source code changed during computation` if their code digests change mid-run.
- `jobs/integrity.py::InputIntegrity` checks a radius hit's forward inputs. It checks the surface admissibility mask only for versions listed in `MASK_CHECKED_VERSIONS` (versions 8 to 13) and for any version starting with `strict-radius-local/3`.

### 7.3 Model and algorithm versions

| Version string | Where | Enters the key? |
| --- | --- | --- |
| `ALGORITHM_VERSION = "strict-radius-local/13-own-stage-merit"` | `core/search/local_radius.py`, written to `provenance.algorithm_version` | Not as a value; but the file's bytes are in the closure, so any edit moves radius keys |
| `SEED_NAMESPACE = "strict-radius-local/3-external-exposure"` | `workflows/local_radius_compute.py` | Changes every seed, so changes results |
| `design-evaluation/2`, `/3` (results); `/1` still read (`jobs/design_result.py::RESULT_SCHEMAS`) | result `schema` | `/3` goes with identity `/3` |
| `head-radius-search/1`, `shared-radius-search/1` | `workflows/head_search.py::SCHEMA`, `workflows/shared_radius_search.py::SCHEMA` | Yes, in `head` / `shared_heads` |
| Data packages | `data` member | Yes |

### 7.4 Historical results

**Design 0003** (`docs/design/0003-identity-at-1.0.md`, shipped in 0.4.0) set five requirements (same numbers; keys change once; nothing is missed; old results stay readable; extensions follow the same rules) and six decisions:

1. The platform is in the key.
2. The runtime is identified by its distributions.
3. Records live in the data directory.
4. 0.x records are not reused.
5. The `compact_eeg` modules moved.
6. The version label is out of keys.

Six closure modules keep stale "1.0" comments on purpose: editing them would move keys (plan 0007 Q4).

**Legacy 0.x records.**

- Records of 0.3 and earlier lived under the scientific root, in `results/v2/local_app_jobs`, `design_evaluation_jobs`, `electrode_editor_jobs`, `source_reception_jobs` and `source_reception_v2_jobs` (`jobs/records.py::LEGACY_RECORD_DIRECTORIES`).
- They are read only, through `records.legacy_store` and `jobs/runtime.py::legacy_root`, and the library lists them as the datasets `legacy_radius` and `legacy_design_evaluation` (`jobs/library.py`).
- They are never a cache hit and never `compatible`, and nothing of them enters a key. The reuse of search versions 8 to 11 ended in 0.4.0 (`CHANGELOG.md`).

**After 1.0** (plan 0007 Q5): keys and numbers are not API. A minor version may change them, with a `CHANGELOG.md` entry under "Scientific and identity changes". A stored result is never reused across such a change, and released records stay readable.

---

## 8. Boundaries: public API, workflows, science

| Layer | Who calls it | Contract |
| --- | --- | --- |
| `eeglayoutlab.api` | users, notebooks | Frozen in 1.x. Keyword arguments, `None` defaults, typed refusals with `reason` codes. Runs the worker's code in-process, forms no key, writes no record. |
| CLI (`eeglayoutlab ...`) | users, scripts | Frozen: commands, arguments and options, exit codes 0/1/2, files written. Starts worker processes and keys runs as the service does (packaged heads only). |
| HTTP API (`server/`) | the web app | Documented and versioned by `X-EEG-API-Version`, outside semantic versioning (plan 0007 Q2). |
| `jobs/` | service and CLI | Internal. Identities, keys, records, queue. Never computes science itself. |
| `workflows/` | workers, `api.py`, CLI | Internal. Request rules (`validate_request`), file reading, orchestration, result assembly. |
| `core/`, `forward/`, `adapters/` | workflows | Internal. Arrays in, arrays out (`core`); fields and packages (`forward`); files (`adapters`). |
| `plugins/` | plugin authors | Frozen (plugin API 1.0.0). |

Practical rules:

- Request validation lives once, in `workflows/*`. The service schemas in `schemas/` must accept exactly the same set; `schemas/radius_search.py` says so, and the schema parity tests hold it.
- Message text and language are not API (plan 0007 Q6). Types, `reason` codes, exit codes and schema names are.
- `core` code must not read files or know about tasks. Pass arrays and the value types of `core/types.py` (`BankLayout`, `SearchStop`, `SearchOutcome`, `SourceSet`, `ElectrodeFields`, `ForwardInput`, `FieldRetention`).

---

## 9. Stable 1.0 surface versus internal interfaces

Sources: `docs/stability.md`, `contracts/public-surface.json` (`eeglayoutlab-public-surface/1`, made from the code by `scripts/public_surface.py`), plan 0007 Q1.

**Public (semantic versioning):**

- **Python API:** `eeglayoutlab.api`, the names of its `__all__`, their parameters and the exceptions they raise, and `eeglayoutlab.api.__version__`. Refusal classes are public by name, public bases and the attributes a caller reads (`reason`, `key`, `detail`, `package`, `geometry`, `event`), not by their modules or constructors. The `__all__` names:
  - Refusals: `MissingDataPackage`, `NeedsFEM`, `PluginSelectionError`, `PluginRunError`, `FormatPluginError`, `FormatRunError`, `MappedLayoutRefusal`, `HeadSearchRefusal`, `CapacityRefusal`.
  - Functions: `evaluate_design`, `search_layout`, `read_coordinates`, `place_on_ernie`, `export_coordinates`, `summarize_recording`, `fit_data_prior`, `project_fmri_peaks`, `project_fmri_volume`, `rank_results`, `select_channels`.
- **Plugin API:** `eeglayoutlab.plugins` and `eeglayoutlab.plugins.testing` (their `__all__`, the kit's `FINDING_CODES` and `CHECKS` among them); `python -m eeglayoutlab.plugins.testing` and its answer `eeglayoutlab-plugin-kit/1`; the entry-point groups `eeglayoutlab.noise_models`, `eeglayoutlab.metrics` and `eeglayoutlab.coordinate_formats`; the grammar of a plugin's declaration and its reason codes.
- **Command line:** the commands, their arguments and options (in full; abbreviations are refused), exit codes, the files they write, `eeglayoutlab doctor --json` and `eeglayoutlab --version`. Every command exits 0 when done, 1 when it failed after its work began, 2 when it refused before beginning.
- **Reason codes** (`public-surface.json` → `reasons`).
- **Environment variables:** `EEGLAYOUTLAB_DATA_DIR`, `EEG_REPOSITORY_ROOT`, `EEG_COMPUTE_PYTHON`.
- **Formats a user keeps or exchanges**, by `schema` and every version the code names: designs and coordinates, requests, results and records, studies and projects, bundles and deliveries, recordings and priors, command-line files, data packages, the plugin kit, and the `extension/1` `format` value. The full table is in `docs/stability.md`.

Result members are **not** in `public-surface.json`: the reference pages document them and `tests/test_public_results.py` holds them. Through 1.x a format the code writes may gain members without a new schema version.

**Not public (may change in a minor version):**

- The HTTP API.
- Every other module of `eeglayoutlab` (`workflows`, `core`, `forward`, `adapters`, `jobs`, `schemas`, `server`, `cli` internals, so also the `core.search` and `core.metrics.scoring` protocols), and every name of a public module that its `__all__` does not list.
- The layouts of the data directory and of a workspace.
- Other environment variables.
- `python -m eeglayoutlab.workers.*`.
- Maintainer tools: `eeglayoutlab data build` and its `eeglayoutlab-data-catalog/1` format, `eeglayoutlab examples run --update-expected`.
- Text meant for people (messages, progress, help, the lines of `plugins check`) and the addresses of the app's pages.
- Keys and numbers (section 7.4).

A minor version may **add** to the surface. A change to `contracts/public-surface.json` comes with the code that changes the surface and a CHANGELOG entry (plan 0007 rule 4). Check with `python scripts/public_surface.py --check` (regenerate with `--write`, which also rewrites the generated tables of `docs/stability.md` and `docs/command-line.md`); the test is `tests/test_public_surface.py`.

Known limits stated in `docs/stability.md` that touch this work:

- `PluginRunError`, `FormatRunError`, `MappedLayoutRefusal` and `HeadSearchRefusal` do not survive a pickle: their modules are in worker closures, which this version does not change.
- A joint search's refusal is printed with its code; it does not name the head it concerns.

---

## 10. Where new methods plug in today

There is **no plugin, registry or dispatcher for search algorithms, optimizers, search objectives or pruning**. New methods of these kinds are source changes to the package. The table lists the current seams. Every change to a file in a worker closure moves keys (section 12).

| Kind of change | Integration point today | Files to touch |
| --- | --- | --- |
| A new search procedure for the radius problem | Call it from `LocalRadiusComputer.compute` in place of, or beside, `bounded_radius_search`. Take a `RadiusDomain`, a scoring engine, centre combinations and a seed; return a `core.types.SearchOutcome` (`layout`, `winner`, `sensitivity_tail`, `stop`, `infeasibility_certified`, `diagnostics`). Respect `work_budget` and `deadline_monotonic` and fill `SearchStop`. The winner must pass `RadiusDomain.validate`, and the service's `jobs/radius.py::validate_worker_result` must accept the result. | `core/search/` (new module or `local_radius.py`), `workflows/radius_search.py` |
| A selectable search variant (a request option) | No dispatcher exists. A new request member is added in **all** of: `workflows/local_radius_compute.py` (`validate_request`'s allowed fields; decide whether `search_seed` includes it), `schemas/radius_search.py` (`FIELDS`, `normalize_request`, `RadiusSearchRequest`), `schemas/radius_sweep.py` if sweeps take it, `api._search_request` and the `search_layout` signature (public surface), the `cli/run.py` options, `webapp/contracts/scientific-options.mjs` and the web request types. Then regenerate `contracts/generated/openapi.json` and `openapi.d.ts`. | as listed |
| A new search objective | `core/metrics/scoring.py`: `OBJECTIVES`, and `PRUNING_BOUNDS` (plus `pruning_assumptions_hold`) only if a bound is proved. An engine must list it in its `ScoringCapabilities`; `require_scoring(engine, objective_mode, pruned=)` checks this. The objective value is computed in `core/metrics/layout_search_metrics.py` (`combine_search_objective`), which is also in the design, editor and personal-head closures. `bounded_radius_search` hard-codes the accepted modes `("min", "composite", "field")`. Request side: `SearchObjective` and `_objective_mode` in `schemas/radius_search.py`, `validate_request`, `OBJECTIVE_MODES` in `webapp/contracts/scientific-options.mjs`. | as listed |
| A new scoring engine | Implement `LayoutScorer` (`make_state`, `sensitivity_tail`, `diagonal_signal_power`), and for the radius search `IncrementalScorer` (`make_partial_state`, `score_exchanges`, `score_additions`, the last also called with `include_sensitivity=` and `include_information=`); `PrunedScorer` (`best_pruned_exchange`, `best_pruned_addition`) only for objectives with a proved bound. Any engine other than `LayoutSearchMetrics` declares `scoring_capabilities`. `bounded_radius_search` also reads `engine.has_nonlocal_margin`, and calls `nonlocal_confusion_margin` when it is true and `tail_dual_certificate` for objectives other than `field`. `MaximinFieldEngine` in `workflows/shared_radius_search.py` is the worked example (field only, `has_nonlocal_margin = False`). | `core/metrics/scoring.py`, new engine module |
| A new geometric constraint | `core/geometry/radius_domain.py` (`RadiusDomain.validate`, `JointSpacing`), and the capacity table if the constraint changes feasibility (`workflows/radius_capacity.py`, `scripts/build_radius_capacity.py`, `configs/radius_capacity.json`) | as listed |
| A new built-in evaluation metric | `workflows/design_evaluation.py::evaluate` and the `nominal` block; the stored-result checker `jobs/design_result.py::validate_design_result` must accept it; `tests/test_public_results.py` holds public members | as listed |
| A new Pareto/ranking objective | `core/decision/eligibility.py::PARETO_OBJECTIVES` (with `direction` and `unit`), value extraction in `core/pareto.py` (`summary_objectives`, `run_objectives`), and the web mirror `webapp/lib/pareto.ts`. These modules are in no worker closure, so no key moves. | as listed |
| A new evaluation metric for users, without a release | A metric plugin (section 11). Ernie, `action='evaluate'` only. | outside the repository |
| Joint/held-out protocol changes | TypeScript only: `webapp/client/layout-recommendation.ts`, `webapp/lib/layout-recommendation.ts`. There is no Python counterpart. | as listed |
| A new worker kind | New `workers/<name>.py`, `closures.json`, a `jobs/kinds.py` adapter, an identity schema, a `RECORD_DIRECTORIES` entry, routes. Large; `run_shared_radius_compute` is the most recent model. | many |

`core/search/multiregion_search.py` is the older bounded fixed-64 mesh search (`OBJECTIVES = ("field_20db", "min_field_sensitivity_20db")`). `local_radius.py` and `area_budget_study.py` import `_mixed_proposals` from it, and `local_radius.py` and `core/geometry/radius_domain.py` import from `area_budget_study.py`, so all three are in the three radius closures.

---

## 11. What the plugin system can and cannot extend

Sources: `docs/plugins.md`, `docs/design/0006-plugin-api.md`, `src/eeglayoutlab/plugins/__init__.py`.

**Can extend (three entry-point groups, nothing else):**

| Group | Protocol | Applies to |
| --- | --- | --- |
| `eeglayoutlab.noise_models` | `NoiseModel` | A coordinate evaluation on Ernie: `action='evaluate'`, 8 to 64 electrodes, without `conductivity_scenario`, `head_id`, `robustness` or `data_prior`. At most one per evaluation. It changes the localization scores only. |
| `eeglayoutlab.metrics` | `LayoutMetric` | Same bounds. At most 8 per evaluation (`PLUGIN_METRICS_LIMIT`). Outputs go to `extension_metrics`; they change no score and are not Pareto objectives. |
| `eeglayoutlab.coordinate_formats` | `CoordinateFormat` (`CoordinateReader`, `CoordinateWriter`) | Reading and writing coordinate files: `eeglayoutlab design --reader`, `eeglayoutlab export --writer`, the Python API, the coordinate import page |

A plugin may narrow these bounds in its `capabilities`, never widen them. A selected plugin's identity enters the key as `{distribution, version, entry_point, code, distributions, declaration_sha256}` (section 7.1), with identity `design-evaluation-cache/3` and result `design-evaluation/3`. The kit `eeglayoutlab.plugins.testing` (`eeglayoutlab-plugin-kit/1`) checks conformance. `examples/plugins/` holds three examples: `distance-noise`, `nearest-spacing` and `bvef-format`.

**Cannot extend:**

- Search algorithms, optimizers, objectives or pruning. `docs/plugins.md`: "No plugin replaces a scoring algorithm, a search objective or the search's pruning." `docs/design/0006-plugin-api.md` ("Other candidates are not groups") says search strategies, objectives and robustness protocols are not plugin groups because they need the engine's internal state; its finding H1 explains why a plugin objective could let pruning discard the optimum.
- Plugin noise in a search. `workflows/local_radius_compute.py::validate_request` refuses a `noise_model` of kind `plugin` ("applies to the design evaluation only"); the service refuses it with `PLUGIN_NOISE_SEARCH`. Design 0006 lists it under "Scope after 1.0".
- Field and sensitivity scores. A noise plugin gives a localization covariance only (design 0006, P1); `field_relative`, `field_absolute`, `reference_field_absolute` and `sensitivity_tail` stay those of the same request under independent noise.
- Plugins in `perturb`, robustness studies, the electrode editor, signal simulation, on other heads, under conductivity scenarios, with a data prior, or in Pareto ranking.
- Any change to the joint search, head search or held-out protocol.

---

## 12. Adding a method without breaking results and caches

### 12.1 Rules

1. **Keep existing numbers unless the change is intended.** A change that should not move numbers must reproduce the 118-case baseline (`tests/regression/phase4-baseline.json`, tolerance 0, macOS arm64) and `examples/expected.json` (4 examples, 39 scores, tolerance 1e-6). A new option whose default is the old behaviour must leave the default path bit-identical.
2. **Defaults are omitted from the canonical request.** This keeps the keys of existing requests. Follow it for every new request member (`schemas/radius_search.py`: "Absent and `null` are dropped, so every request of before keeps its canonical form and key").
3. **Expect keys to move with any closure edit.** Editing any module in a worker's closure (even a comment) changes the key of every kind whose closure holds it. This is by design: a stored result is never reused across code changes. Name the moved kinds and record them in `CHANGELOG.md` under "Scientific and identity changes", in the style of the 1.0.0 and 0.5.0 entries (key codes `D`, `E`, `Rad`, `V1`, `V2`, `St`, and the native forward cache).
4. **Keep edits outside the closure where possible.** Code that only the service, CLI or web app runs (`jobs/`, `schemas/`, `core/decision/`, `core/pareto.py`, `webapp/`) moves no key directly. Check with `closures.json`.
5. **Regenerate derived files in the same commit:**
   - `PYTHONPATH=src python -m eeglayoutlab.workers.closure --write` after any import change.
   - `PYTHONPATH=src python -m eeglayoutlab.adapters.resources --write` after editing a resource source (`configs/`, `webapp/public/`, `data/manifest.json`, `data/packages.json`, `examples/`).
   - `python -m eeglayoutlab.server.openapi contracts/generated/openapi.json` and `npm run generate:api-types` (in `webapp/`) after a schema or route change.
   - `python scripts/public_surface.py --write` after a public-surface change, with a CHANGELOG entry.
   - The architecture map (`docs/architecture-map/index.html`) is the exception: the committed page is written before a release only ([release checklist](release-checklist.md)), with `python scripts/architecture_map.py --write --committed`. The documentation workflows build it again from each commit they publish, so the page on the website does not trail the code; a new file gets its description in `docs/architecture-map/source/content.json` at the release, and until then the page shows the first sentence of its docstring. A file in a new top-level folder must be given a module there (`prefix`) or `--check` fails. The notes and suggestions shown beside the code of `core`, `forward` and `workflows` are `source/notes.json` (by file, then by function, class or `Class.method`: Chinese, English and the digest of the code the note was written for) and `source/suggestions.json`; how to add or correct one is in [CONTRIBUTING.md](../CONTRIBUTING.md#notes-and-suggestions-beside-the-code). A note whose code has changed is marked on the page until it has been read again and `python scripts/architecture_map.py --stamp <path>::<name>` has recorded the new digest for it; never stamp a note that was not read again. The same holds for a suggestion on a function that has changed. After a change to `source/` alone, `python scripts/architecture_map.py --check --sources` is the check.
6. **Change the version string when behaviour changes.** Update `ALGORITHM_VERSION` in `core/search/local_radius.py` so records say which search made them, and add the new string to `jobs/integrity.py::MASK_CHECKED_VERSIONS`; otherwise hits of the new version skip the surface-admissibility check. `tests/service/test_radius_fallback.py` fails on a missing entry. Do not change `SEED_NAMESPACE` unless you intend to change every seed.
7. **Never publish partial results.** Keep the rule that a deadline-limited result does not write `cache.json` (`jobs/radius.py::RadiusCache`, `jobs/kinds.py::deadline_flagged`). Respect the fixed work budget, so a result does not depend on machine speed.
8. **Keep provenance honest.** A result's `provenance.code_sha256` must name exactly the closure the key holds (`check_provenance`). Use `adapters.code_identity.digests(root, worker)`; do not hand-list files.
9. **Old records stay readable.** Readers of stored results (`jobs/radius.py::validate_worker_result`, `jobs/design_result.py::validate_design_result`) keep accepting every released schema. Add new result members as optional, or bump the result schema and keep reading the old one (as `RESULT_SCHEMAS` does for `design-evaluation/1`).
10. **Respect the layers** (section 1.2). Pure numerics go in `core/` with no file access, file reading in `forward/` or `adapters/`, request rules and orchestration in `workflows/`. Never import `jobs`, `server`, `cli`, `schemas`, `data`, `compat` or `figures` from a module a worker runs.
11. **Workflow for a change** (plan 0006 rule 5, which plan 0007 keeps):
    1. Run the push gate on the commit (`--commit HEAD`).
    2. Get one independent review, and reproduce its findings before fixing them.
    3. Run the gate again.
    4. Make a local commit, authored by the maintainer's identity alone. No extra branch or worktree.

    Checks run on a scratch root with a temporary data directory, never on the author's installation (plan 0006 rule 6). Pushes are the maintainer's, because a push to `main` deploys the website through `pages.yml` (plan 0007 rule 3).

### 12.2 Measuring identity changes

`tests/regression/whole_outputs.py` captures a request suite and compares identities. Its subcommands are `capture`, `text`, `identities` and `compare-identities`. A change that edits closure modules (or `jobs/launch.py` / `jobs/worker.py`, plan 0007 rule 1) should, per plan 0006 rule 1:

1. Capture before and after, on a scratch root with empty caches, in the three forms: the QA root, a code-only root with the package store, and no root (`EEG_REGRESSION_PACKAGE`). The baseline is `s14` (plan 0007 rule 1).
2. Show that every case computed (no cache hit) and that the inventory is complete: 118 cases, the four examples, the prior fit and the 17 formed identities.
3. Check that the texts without identities are byte-equal (`cmp`).
4. Add a `compare-identities --rule <name>` to `whole_outputs.py` that names exactly the modules allowed to differ, without `--ignore-code`. Existing rules include `dispatch`, `noise`, `metrics`, `formats`, `transition`, `round` and `one-zero`. Any other difference fails.

---

## 13. Tests a new method needs

| Layer | What to add or run | Where |
| --- | --- | --- |
| Unit (core) | Pure-array tests of the new search, objective or engine. For a pruned objective, compare pruned moves with full enumeration, and incremental scores with scores from scratch. | `tests/test_scoring_capabilities.py`, `tests/test_layout_search_metrics.py`, `tests/test_multiregion_search.py`, `tests/test_min_spacing.py` |
| Unit (request rules) | Accept and refuse every value; defaults dropped; seed independence where intended | `tests/test_local_radius_compute.py`, `tests/test_seed_index.py`, `tests/test_design_evaluation*.py` |
| Schema parity | Service schema accepts exactly what the workflow accepts; OpenAPI regenerated | `tests/test_schema_parity.py`, `tests/test_schema_service.py`, `tests/schema_parity/` |
| Integration | The worker end to end on synthetic data; head and joint modes if touched | `tests/test_workers.py`, `tests/test_head_search.py`, `tests/test_shared_radius_search.py`, `tests/cli/` |
| Python API | Each entry from a fresh process; import side effects | `tests/test_api.py`, `tests/test_api_surface.py`, `tests/test_science_import.py` |
| Public surface | Surface lock and result members | `tests/test_public_surface.py` (`scripts/public_surface.py --check`), `tests/test_public_results.py` |
| Closures and layers | Manifest current; no service module in a closure; import directions | `tests/test_worker_closure.py`, `tests/test_resources.py`, `tests/cli/test_package_layers.py`, `tests/test_workflow_structure.py` |
| Keys | Key matrix, plugin key matrix, head-search and design identities | `tests/service/test_key_matrix.py`, `tests/service/test_plugin_key_matrix.py`, `tests/service/test_head_search_identity.py`, `tests/service/test_design_identity.py` |
| Key parity on real records | Every stored record re-derives its key (data tier) | `tests/service/test_key_parity.py`, with `EEG_KEY_PARITY_ROOT` (0.x records under the root) and `EEG_KEY_PARITY_DATA_DIR` (1.0 records) |
| Regression | 118 cases at tolerance 0 (a fresh run needs `EEG_REGRESSION_ROOT` and macOS arm64, skipped otherwise); identity comparison | `tests/regression/test_phase4_baseline.py`, `tests/regression/phase4_baseline.py`, `tests/regression/whole_outputs.py` |
| Examples | Four examples, 39 scores, tolerance 1e-6. `--update-expected` only for an intended method change; it is a maintainer tool. | `eeglayoutlab examples run [--skip-cross-head]`, `examples/expected.json` |
| Plugin examples | Bundle comparison with and without the example plugins | `scripts/plugin_examples.py bundle` |
| Web app (if pages or TS change) | Type check, lint, fast tests, i18n, build; a browser check in Chinese and English (plan 0006 rule 7) | `cd webapp && npm run typecheck && npm run lint && npm run test:fast && npm run test:i18n && npm run build` |

**Push gate** (`.githooks/push_gate.py`):

- Install it once with `python3 .githooks/push_gate.py --install`. It then acts on every push that updates `main`: it checks the commit out in `.push-gate/tree` and runs the Fast tier there (the interface checks, pytest sharded with `-m 'not data_bundle and not native_runtime'`, and the plugin bundle comparison).
- Run `python3 .githooks/push_gate.py --commit HEAD` before pushing. A commit that passed is not checked again.
- `EEG_SKIP_PUSH_GATE=1` skips it. Logs go to `.push-gate/logs/`.

**CI tiers** (`.github/workflows/`):

| Workflow | Tier | Trigger | Runs |
| --- | --- | --- | --- |
| `checks.yml` | Fast | push, pull request, dispatch | Interface typecheck, lint, `test:fast` and build; `pip install -e '.[dev,service]'`; `pytest -m 'not data_bundle and not native_runtime'` with `EEG_REQUIRE_SCHEMA_PARITY=1`; plugin bundle |
| `data.yml` | Data | push to `main`, nightly 03:17, dispatch; ubuntu-24.04 and macos-15 | Reports NOT READY when the default data set is neither cached nor published. Otherwise: `data verify` and `data compose`; `build_scalp_node_table --verify`; `pytest -m 'data_bundle and not native_runtime and not real_bank' --ignore=tests/service`; **"Compute records through the service, then re-derive their keys"** (a writable `eeglayoutlab serve` with its data directory at `EEG_KEY_PARITY_DATA_DIR` computes the browser fixtures with `build-browser-fixtures.mjs --skip-v2`, then `tests/service/test_key_parity.py` runs with `EEG_KEY_PARITY_ROOT`); `examples run --skip-cross-head`; the `real_bank` plugin tests; a real-bank test on a root without the scalp-node table; the example plugins on real data |
| `browser.yml` | Browser | nightly 04:47, dispatch | Computes fixtures with a writable `serve`, then runs `serve --cache-only` with Playwright in Chrome |
| `package.yml` | Package | `v*` tags, dispatch | rattler-build of `cortech` and `eeglayoutlab`, a fresh micromamba environment, `data install`, `doctor --smoke` and `quickstart` (served, then stopped with Ctrl+C) without `--root`, `examples run --skip-cross-head`, the example plugins |
| `install.yml` | Install routes | weekly, dispatch | The documented Linux source route and the Intel Mac Docker route |
| `application.yml` | Application install | weekly, dispatch, pushes that touch the installer or the channel | `install.sh` on five Linux distributions and macOS, `conda env create` and `conda create`, from a channel of the published releases; weekly also from eeglayout.org |
| `release.yml` | Release | `v*` tags, dispatch (dry run) | Conda packages and the static client |
| `docs.yml` | Docs | every push and pull request | mkdocs strict build |
| `pages.yml` | Website | after Fast checks pass on `main` (`workflow_run`), dispatch | Builds and deploys the site, with the Conda channel, `install.sh` and `environment.yml` (`scripts/conda_channel.py`), and with pages that forward `/docs/<page>/` to the documentation's versions (`scripts/docs_links.py`) |

The Native tier (SimNIBS, direct FEM) is manual on Apple Silicon macOS (`CONTRIBUTING.md`, "Verification tiers"). Bit-identical numbers are a macOS arm64 rule; Linux is checked within recorded tolerances (plan 0007 Q10).

---

## 14. Reading list

| Topic | File |
| --- | --- |
| Architecture and records | `docs/architecture.md`, with the [architecture map](architecture-map/index.html) |
| Stability promises | `docs/stability.md` |
| Python API reference | `docs/python-api.md` |
| Result and request formats | `contracts/api-formats.md` |
| Method details | `docs/method-details.md` |
| Plugins | `docs/plugins.md`, `docs/design/0006-plugin-api.md`, `docs/design/0006-plugin-api-plan.md` (rules for every slice) |
| Identity design | `docs/design/0003-identity-at-1.0.md` |
| 1.0 plan, rules and decisions | `docs/design/0007-one-zero-plan.md` |
| Development rules and tiers | `CONTRIBUTING.md` |
| History of key changes | `CHANGELOG.md`, sections "Scientific and identity changes" |

---

## 15. Known stale statements in docs and docstrings

Statements found stale while this guide was checked were corrected with it (`contracts/api-formats.md`, `contracts/project-formats.md`, `docs/method-details.md`, the module docstrings of `jobs/radius.py` and `jobs/design_result.py`). One is left on purpose: it is in a worker closure, and editing it would move keys (section 12, rule 3). The code is right.

| Location | Says | Code says |
| --- | --- | --- |
| `src/eeglayoutlab/core/search/local_radius.py:7` (module docstring, in the radius closures) | "Search version 6 builds on…" | `ALGORITHM_VERSION` is version 13 (`strict-radius-local/13-own-stage-merit`). Corrected to "Search version 13" with that version. |
