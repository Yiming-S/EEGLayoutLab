# 0006 — The plugin API

- **Status:** accepted on 2026-12-14 (decisions P1–P16, each as recommended); implemented in 0.5.0 ([the plan](0006-plugin-api-plan.md), slices 0 to 13)
- **Date:** 2026-12-13
- **Design:** [0001](0001-local-first-architecture.md) section 9 ("Extension points"), section 8 (versions), decision 4, the phase 4 exit and the open question "Plugin options in the interface"; [0003](0003-identity-at-1.0.md) requirement 5 and sections 1 and 3; [0004](0004-interface-structure.md) sections 3 and 4; [phase 4 plan](0001-phase-4-plan.md), decision F10 and slice 16

## Question

On 2026-12-13 the maintainer decided that 1.0 waits for the plugin API, and that 0.4.0 is the release candidate of phase 4. 0001 needs the API in four places. Section 9 plans three entry-point groups, with options declared in a schema and rendered generically, and with an extension's code and data in the identity. The versioning row keeps 0.x "until the Python service and plugin API are stable". The phase 4 exit is "The plugin API has documented examples". The open question "Plugin options in the interface" is unanswered. 0003 section 1 adds one sentence on keys.

Nothing else exists: no `eeglayoutlab/plugins` package (0001 section 3 planned one), no code that reads an entry point, no group in `pyproject.toml`. This note settles, before 1.0:
- the extension points, their bounds and protocols;
- where plugins are found and run, and who enables them;
- how options reach the interface and the request;
- how a plugin enters a key and a record;
- versioning, failure, and the built-ins.

It changes no number. Details that a slice will settle are listed at the end.

## Today

| Group | Where it is | How a request chooses it, and where that is checked | Key and interface |
| --- | --- | --- | --- |
| Noise models | `core/metrics/noise_models.py:42–66`: `iid` (default, dropped from canonical requests); `spatial` (`rho` 0.5, `length_mm` 10, 20 or 40); `brain_background` (`fraction` 0.5, localization only) | `noise_model: {kind, …}` in design evaluations, radius searches, studies and sweeps; five presets on the command line and in the API (`cli/run.py:60`, `api.py:76`). The kinds are enumerated seven times: the workers (`workflows/design_evaluation.py:75`, `workflows/local_radius_compute.py:84`), the pydantic union (`schemas/options.py:32–59`), the radius normalizer (`schemas/radius_search.py:145`), stored results (`jobs/design_result.py:117`), the two preset tables, and the web app (`webapp/contracts/scientific-options.mjs:7–29`, held equal by `tests/test_schema_parity.py`) | The value is in the key, the code in the closure. The interface offers fixed presets (`scientific-options.mjs:7–14`, filtered at `webapp/lib/evaluation-conditions.ts:51`) |
| Layout metrics | No registry. The evaluation computes its scores (`workflows/design_evaluation.py:350–375`); the search engine computes its own | Not chosen: every result of a kind has the same members | In the closure. Pareto objectives are a fixed catalogue (`core/decision/eligibility.py:30–41`, mirrored at `webapp/lib/pareto.ts:20`) |
| Coordinate formats | `layout_files.py` picks a reader by suffix and content (`:51–100`) and a writer by name (`:158–203`, `EXPORT_FORMATS` `:32`), over `adapters/formats/` | Not in a request. Used by `design` and `export` (`cli/science.py:346, 360`) and the API (`api.py:609, 682`) | Not keyed: the request holds the coordinates, and names and source metadata stay outside the key (`docs/architecture.md:40`). The web app parses the formats itself, in TypeScript (`webapp/lib/montage-files.ts`, `bids-electrodes.ts`, `head-frame-import.ts`); no endpoint reads a coordinate file |

A noise model enters the numbers twice. Field and sensitivity use a correlation kernel, set only for `spatial` (`noise_models.py:83–85`, `design_evaluation.py:333`) and applied by the scoring engine (`:350`); the mismatch, offset and robustness evaluations use it too (`:379, 410`; `design_robustness.py:204–220`). Localization takes any physical covariance (`:363`): it whitens it after reference removal, with a Helmert contrast and a Cholesky factor (`core/metrics/prototype_localization.py:127–141`). The noise variance is calibrated at standard64 (`:352`), `brain_background` scales its background there (`:356`), and the reference is localized before the candidate (`:373`).

Other candidates are not groups:
- **Data priors** are already values (`schemas/options.py:142`) that any code can make (`api.fit_data_prior`, `api.project_fmri_peaks`).
- **Conductivity scenarios and heads** are data (0001 section 9).
- **Search strategies, objectives and robustness protocols** (`core/search/local_radius.py`; `schemas/options.py:76`) need the engine's internal state, pinned bit for bit (phase 4 plan, slice 8).
- **Recording formats** (`adapters/formats/eeg_recording.py`) could become a fourth group later.

What makes it hard:

| # | Property | Effect |
| --- | --- | --- |
| H1 | The scoring engine, shared by the evaluation, hard-codes the Gaussian kernel. It takes `(xyz, reference xyz, rho, length)` (`core/metrics/layout_search_metrics.py:267–282`), builds subset correlations from it (`:441–444`), adds `gaussian_cross` in each exchange (`:670–672`), and floors the Schur complement at `1 − rho` (`:637`). The search's pruning rests on bounds that assume properties of each objective (`core/metrics/scoring.py:82–102`) | A plugin correlation in field scores needs a second path through a pinned kernel. In the search it also needs a cross term, a lower bound and its own bounds; a plugin objective could let pruning discard the optimum. Localization alone already takes any valid covariance |
| H2 | The web app throws on an unknown kind (`scientific-options.mjs:28`), maps every kind but `spatial` to `brain_background` (`:93`), and restores a running job's unknown model as `iid` (`webapp/features/decision/use-decision-controller.ts:346`). `describe` and `localization_covariance` treat every model that is not `spatial` as `brain_background` (`noise_models.py:69–80, 115–126`) | A record or job with a plugin is mislabelled, fails, or is computed as the wrong model unless a plugin is dispatched before these |
| H3 | The closure reader follows `eeglayoutlab` only (`workers/closure.py:40, 67`), in one source tree with one resource directory (`:46–49`), and skips imports of other distributions (`:115`). It refuses `import_module` and `__import__` calls with a computed name (`:71–75, 112`), but not an aliased call, `exec`, or an entry point's `load()` | A plugin loaded the obvious way runs outside every key, unnoticed; and the reader cannot be reused for a plugin by changing `PACKAGES` |
| H4 | The computing interpreter is not the serving one (`jobs/runtime.py:240`); design jobs run under `native_python`, radius searches under `python` (`server/routes/compute.py:265–270`). This checkout's `.venv` sits on the managed runtime with `include-system-site-packages = true`: the service sees plugins in either, the workers only those in the runtime. Neither has `eeglayoutlab` installed as a distribution (probe of 2026-12-13). The launcher never adds a `site-packages` to another interpreter's path, though it keeps an inherited `PYTHONPATH` (`jobs/launch.py:12–15, 117–118`); in the installed form, workers start through `LOADER` (`:59–65`) | Entry points must be read where the worker runs, by a process started as a worker is. The project's own entry points would be invisible to a checkout's workers |
| H5 | The import page parses files in the browser; the static showcase has no service | A Python format reaches the page only through the service |
| H6 | Request types are generated at build time (`contracts/README.md`; the noise union at `contracts/generated/openapi.d.ts:452`) | Plugin options must be checked at run time against a declaration |
| H7 | Python can import by computed name, read undeclared files, call native code and read the environment | No static closure proves a plugin's identity complete; completeness rests on a contract, partly checked (section 5) |

## Requirements

1. **Identity** (0001 section 9; 0003 requirement 5). A request using a plugin changes key with one byte of its code or declared data, its version, its entry point, or a distribution it depends on. A request using none keeps its key whatever is installed. No stale plugin identity ever gives a cache hit. A record names the plugin.
2. **Bounded responsibility.** A selected plugin is an input to a calculation; no plugin replaces a scoring algorithm, a search objective or the search's pruning.
3. **Discovery.** Entry points, read in the computing interpreter (H4), or the caller's for the Python API; only plugins the user enabled are loaded.
4. **Interface.** One form renders declared options; no interface change per plugin. 0001 decision 4 holds: doubles as JavaScript writes them, UTF-16 lengths, an explicit canonical form.
5. **Safety.** Only installed, enabled code runs; nothing is loaded from elsewhere; no path is exposed.
6. **Versioning and stability.** An API version and a range each plugin accepts, like `accepts_code`. The author-facing protocols and values are public; `core/types.py` and the loading mechanics stay internal ([Python API](../python-api.md), "Stability").
7. **Failure.** A missing, broken or incompatible plugin is refused by name before computing. Records of an absent plugin stay readable (0003 requirement 4).
8. **Packaging, tests, examples.** A plugin is a distribution of its own, from pip or conda-forge; a conformance kit, key-matrix rows, one documented example per group.
9. **Same numbers.** Results without plugins are unchanged bit for bit (0003 requirement 1).

## Design

### 1. The extension points of 1.0, and their bounds

| Group | Adds | Used by in 1.0 |
| --- | --- | --- |
| `eeglayoutlab.noise_models` | A physical covariance of electrode noise, for localization | `evaluate` on Ernie |
| `eeglayoutlab.metrics` | Scalar outputs computed from an evaluated layout | `evaluate` on Ernie; details, comparisons, exports; not Pareto ranking (P13) |
| `eeglayoutlab.coordinate_formats` | Explicitly chosen readers and writers of text files | `design`, `export`, the API, and the import page through the service |

Noise and metric plugins are used only with `action: "evaluate"`, without `head_id`, `conductivity_scenario`, `robustness` or `data_prior`. Each plugin's record in `/api/extensions` says where it may be used, and the service refuses it elsewhere.

**What a selected plugin changes, and what it never does.**
- A selected noise plugin is an input, as choosing `brain_background` is. It changes the localization scores computed under it: `localization_relative`, `median_mm`, `p90_mm` and their reference values.
- The field and sensitivity scores (`field_relative`, `field_absolute`, `reference_field_absolute`, `sensitivity_tail`) are bit for bit those of the same request under independent noise, since no kernel is set (`noise_models.py:83–85`). A test holds this, and the interface and record say so.
- A metric plugin adds outputs of its own and changes nothing else.
- **No plugin replaces a scoring algorithm:** not a search objective, not the search's pruning (H1), not how a built-in score is computed. The result reader's check of relative against absolute scores (`jobs/design_result.py:417`) applies unchanged.

Options: (a) covariance only, `evaluate` on Ernie: no engine change, built-in numbers unchanged by construction; (b) correlation and covariance in `evaluate`, `perturb` and studies, through a second engine path (H1); (c) b plus the search, which also needs a cross term, a lower bound and pruning bounds. **Recommendation: a;** b and c can follow as minor API versions.

### 2. The protocols

**The public module.** `eeglayoutlab.plugins` holds what authors use: the API version, one `typing.Protocol` per group, the values a plugin receives, the errors, and the conformance kit (`eeglayoutlab.plugins.testing`), under an explicit `__all__`.
- It imports only the standard library and numpy and sets nothing on import (as `tests/test_science_import.py` checks).
- It sits below every other layer of `tests/cli/test_package_layers.py`, as `compat` does.
- Discovery, loading, the canonicalizer and the resolver of section 5 are private host code (`adapters/extensions.py`), so their mechanics can change without an API version. The kit may call them.

**The declaration.** Each entry point names a class declaring:
- `api`, the accepted range (section 6);
- `label` and `description` as `{"en": …, "zh-CN": …}`, English required;
- `options` (section 4);
- `capabilities`, which may only narrow section 1's bounds;
- `outputs` for a metric, `suffixes` for a format, `calibration` for a noise model.

The host reads the distribution, version and entry-point target from installed metadata; a plugin cannot state them. A module that reads its own files lists them in `RESOURCES`, as the project's modules do.

**Life of a plugin in a job.**
- **Construction.** The worker constructs the class once per job, as `Plugin(options)`. The options are a read-only mapping of the canonical values (section 4): `int` for an integer, `float` for a number.
- **Calls.** A noise model is called for the reference, then for the candidate. A metric is called once.
- **No state between calls.** An instance may keep what it derives from its options, but nothing from a scene: every result depends only on the options and that call's inputs, whatever the order.
- **End and errors.** The instance ends with the job. `PluginOptionError` refuses options; any other exception fails the job (section 7).

| Group | Method | Receives | Returns |
| --- | --- | --- | --- |
| Noise model | `covariance(scene)`, `describe()` | `NoiseScene`: `(K, 3)` coordinates in mm and dictionary field `(K, D)` in V/(A·m); source weights; calibrated variance σ²; source moment; `is_reference`; the standard64 reference's coordinates and field | A covariance in V², `(K, K)`; a bounded JSON mapping for provenance |
| Metric | `compute(layout)` | `EvaluatedLayout`: candidate and reference coordinates, regions and fields; sources and weights; nominal scores (nullable); the noise description; a seed of its own | `{output: float or None}` for exactly the declared outputs (label, unit, direction `max`, `min` or `none`) |
| Coordinate format | `read(files)` and/or `write(design)` | Text files `{name, text}`, one or several (BIDS already pairs files by prefix, `adapters/formats/bids_electrodes.py:80–101`); or a checked `eeg-electrode-design/1` | `HeadPoints`: named positions, optional regions, unit, frame (Ernie-native, or head frame with NAS, LPA, RPA); or files (section 8) |

**What the host checks.**
- **The covariance** must be finite, symmetric and positive definite after reference removal, as the Cholesky step needs.
- **The declared calibration:**
  - `marginal` keeps every variance at σ², as `spatial` does (`noise_models.py:3–4, 120`), and is checked on every call;
  - `contrast_power` keeps the reference-free trace at (K − 1)σ² at the reference, as `brain_background` does (`:17, 104–112`), and is checked there;
  - `changes_power` keeps neither, and the record says so.
- **Metric values** are finite or `None`.
- **For a format,** the host keeps units, registration, projection, spacing, regions and the design.
- **Inputs are host-owned.** A plugin receives read-only copies, never the host's arrays. The host's generators are its own objects (`prototype_localization.py:127`), so a plugin's random state cannot move them.

The values are frozen dataclasses built from the internal types. Making `core/types.py` public would freeze types that still change (slice 8); dictionaries give nothing to type-check.

### 3. Discovery, enablement and loading

**Recommendation: a plugin is a distribution installed in the computing interpreter and enabled by the user, and its code runs only in that interpreter's processes, started as workers are.** The service never imports one.

- **Listing.** A probe lists the three groups' entry points from metadata, importing nothing. Disabled and refused plugins appear from metadata only (group, name, distribution, version, status, a reason code); labels and options come only from loaded, ready plugins.
- **Enablement.**
  - `eeglayoutlab plugins enable <distribution>` records the interpreter's resolved path, the distribution, its version and its installed location, as configuration in the data directory, in no key.
  - A change of any of these (an upgrade, another environment, a reinstall elsewhere) shows the plugin as `disabled` until it is enabled again.
  - An editable plugin stays enabled while its code changes, and its identity follows the code.
  - Enablement is checked again at submission and by the worker. The interface shows the command and never enables code itself.
  - `eeglayoutlab serve --no-plugins` overrides the stored configuration, and the launcher drops any inherited `EEGLAYOUTLAB_EXTENSIONS`.
- **Probes start as workers.** Each enabled entry loads in its own time-limited probe, `python -m eeglayoutlab.workers.extension_probe`, started through `jobs/launch.py` (`target`, `environment`): the code tree first in a checkout, `LOADER` in the installed form. `eeglayoutlab.plugins` then resolves to the code tree, the workers' guard (`workers/__init__.py:27–31`) stops a probe that imports `eeglayoutlab` from elsewhere, and the probe reports each module's origin. A plugin that breaks or hangs is refused alone.
- **Interpreters.** `python` and `native_python` are probed separately; a plugin is offered where its kind of request runs. In a checkout both are the managed runtime (`.runtime/simnibs-4.6.0/bin/python -m pip install …`; `.venv` then sees it too). In the installed form, install into the environment.
- **The catalog lists; it never keys.** The probes' answers are kept per interpreter and code tree for listing and offering, while the site directories, the distributions' metadata and the enablement keep their stamps; `eeglayoutlab plugins --refresh` reads again. Before every cache lookup, and again before publication (`jobs/design.py:503–505`), the service re-reads the selected plugin's identity from its files and metadata, as it re-reads the project's own code at every key formation (`adapters/code_identity.py:65–67`). A stale catalog can only offer a plugin wrongly, which the submission check refuses; it never gives a cache hit.
- **One loading boundary.** The private loader holds the only call of `EntryPoint.load()`; a test refuses it elsewhere, and the ban on computed imports stays.
- **Workers.** The service passes the request's plugins and identity digests in `EEGLAYOUTLAB_EXTENSIONS`, as it passes `EEGLAYOUTLAB_DATA_PACKAGES`; the worker loads only those and checks them (section 5).
- **Python API.** Loads enabled entry points in the caller's process, with the same checks. Its model is unchanged: no process, no key, no cache (`docs/python-api.md:15–24`). A hanging plugin hangs the call, and a plugin changed on disk after its import is not reloaded; the result names the identity it loaded.
- **Command line.** `eeglayoutlab plugins` lists, enables, disables, refreshes and checks, per interpreter; `doctor` reports interpreters that disagree.
- **`GET /api/extensions`** (`eeglayoutlab-extensions/1`, no paths), per interpreter: for ready plugins, group, name, labels, options, outputs or suffixes, where each may be used, distribution and version; for others, the metadata and a status, `disabled` or `refused`, with a reason code.
- **Duplicates.** Two entries with one group and name are both refused, never chosen by installation order, enabled or not.

Options: (a) import plugins in the service, ruled out by H4; (b) the plugin's site directory on the worker's path, which `launch.py` does not add, so that the computing interpreter keeps its own numpy; (c) probes started as workers in the computing interpreter; (d) a directory loaded by path, a package manager of its own. **Recommendation: c.** Enablement could instead follow installation; it is recommended because loading imports code, which no distribution should run merely by being installed.

### 4. Options and the interface

**The declaration** is a JSON Schema subset: an object with `additionalProperties: false`, at most 16 scalar properties. Each property has a `default`, an `x-label`, optionally an `x-description` (both `{"en", "zh-CN"}`), and for a number an optional `x-unit`. Discovery refuses a declaration whose defaults or enum values do not satisfy their own property.

| Type | Keywords | Service check (`schemas.jsjson`) |
| --- | --- | --- |
| `number` | `minimum`, `maximum`, `x-decimals`, `enum` | A finite double with at most `x-decimals` decimals, by the spacing's rule (`schemas/options.py:97`); no `multipleOf`, which binary fractions break |
| `integer` | `minimum`, `maximum`, `enum` | A safe integer, `|n| ≤ 2^53 − 1` (`Number.isSafeInteger`, not `Number.isInteger`), so `3.0` is 3 |
| `string` | `enum` | A listed value; no free text in API 1, since a keyed option should be a parameter, not a path or code |
| `boolean` | — | `true` or `false` |

**Wire shape and canonical form.**
- A plugin's name is its entry-point name, matching `[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+`, at most 64 characters.
- A noise model is `{"kind": "plugin", "id": "example.exponential", "options": {"length_mm": 20}}`. Metrics go in a new design-evaluation member, `extension_metrics: [{"id": …, "options": {…}}]`, sorted by id, without duplicates, absent when empty.
- The canonical form keeps that member order and writes every declared option, defaults filled in, sorted by name (ASCII, so UTF-16 and byte order agree). Numbers are written by `jsjson`; strings given as numbers, unsafe integers and non-finite values are refused, and `-0` becomes `0`, as `JSON.stringify` writes it. Built-ins keep their forms.
- **A plugin runs only on canonical values.** It receives the typed values of the canonical request, never the submitted ones, so two submissions with one canonical form compute the same thing.
- The canonicalizer is one Python implementation, without pydantic; the HTTP schema, the command line and the API call it. A shared corpus of adversarial cases (large integers, `-0`, `1e21`, decimals at the limit, non-BMP labels) holds the TypeScript form checks equal to it.

The alternative is flat, `{"kind": "example.exponential", …options}`: like the built-ins, but option names share a namespace with `kind`, and `known_tag` loses its literal list. **Recommendation: nested.**

**Schemas.** `NoiseModel` (`schemas/options.py:58`) gains a member whose `kind` is the literal `plugin`. Its OpenAPI type is `{kind: "plugin"; id: string; options: {[name: string]: number | string | boolean}}`, so the generated types stay static (H6). The service checks options against the declaration of the plugin's current identity. A check the schema cannot express runs in the worker and fails as invalid options, distinct from a crash (section 7).

**Interface.**
- `EvaluationConditions` (0004 section 4) appends ready plugins after the built-ins, where they may be used. One component renders options: a number field with range, step and unit, a select for an `enum`, a checkbox. Labels are plain text, falling back to English.
- Records label themselves from `provenance.extensions`, so the library, comparison and showcase work without the plugin. `noiseModelId` and `noiseModelLabel` learn the plugin kind, and a restored job shows its plugin, or shows it unavailable, never `iid` (H2).
- The import page offers format plugins by explicit choice; a suffix only suggests one. It reaches them through `POST /api/coordinates/read` and `/export` (section 8). Built-in formats stay in the browser (H5).

This answers 0001's open question "Plugin options in the interface".

### 5. Identity

0003 section 1 decided: "An extension enters as its distribution name and version plus its own module closure and its declared data files, under its entry-point name." In detail:

**The `extensions` member:** `{"<group>:<name>": {distribution, version, entry_point, code, distributions}}`, only in requests that select the plugin.
- Entries are sorted by key in UTF-16 order, and distribution names are normalized.
- `entry_point` is the target. It lives in metadata outside every module, so retargeting an entry changes what runs without changing a byte of code.
- `code` is `{module: sha256}`, sorted, then the declared resources as `<distribution>/<path>`.
- `code_sha256` is the SHA-256 of the `JSON.stringify` text of `code`, as `provenance.code_sha256` is of the identity's own (`jobs/design_result.py:32`, `adapters/code_identity.py:70–77`). `identity_sha256` is the same over the whole entry. The record stores the entry itself, so both can be checked again.

**A resolver of its own.** `closure.py` cannot be reused by replacing `PACKAGES` (H3). The resolver works as follows:
- It runs in the probe and finds each module's origin with `importlib.util.find_spec`, which also serves editable installs.
- It assigns each module to its owning distribution, by the distribution's file list or, for an editable install, its source location (`direct_url.json`).
- It follows the plugin's own modules and reads resources under the plugin's own package.
- It reports every other import as one of: the standard library, `eeglayoutlab.plugins`, a named distribution, or refused.
- It refuses a module of `eeglayoutlab` other than `eeglayoutlab.plugins`; a module no distribution owns or two claim; a namespace package shared with another distribution; a layout it cannot map; and the constructs `closure.py` refuses, naming the line.

**Dependencies, per selection.** `distributions` lists the distributions the closure imports, and their requirements transitively. Requirement markers are evaluated for this interpreter, and extras are taken only where a requirement names them. Those `runtime` already names are left out. Each enters by 0003 section 3:
- `"version build"`, compiled libraries included;
- an editable or locally modified distribution (`direct_url.json`) by the digests of its files.

They enter only identities that select the plugin, so a dependency installed for one plugin changes no other key.

**The contract** answers H7.
- **Imports.** A plugin imports only the standard library, `eeglayoutlab.plugins`, its own distribution and other installed distributions.
- **Code.** Its modules are pure Python; compiled code comes in distributions of its own.
- **Files and the outside world.** It reads files only through its declared resources (`importlib.resources`), and no environment, network, process, clock or global random state.

The checks are **diagnostics for cooperative plugins, not enforcement**:
- the resolver at discovery;
- in the worker, the origin of every module imported from before the entry point loads to after the last call, which must be allowed;
- in the kit, an audit hook (`sys.addaudithook`) that reports file opens outside the resources, processes and sockets.

The identity is complete for a plugin that keeps the contract, and common breaches are caught. Nothing here contains a plugin that does not keep it; the guarantee is for trusted plugins.

**The record.**
- `provenance.extensions` holds each entry, with its label, a bounded `describe()`, and what renders the record without the plugin: option labels, and the outputs' labels, units and directions.
- Values go in `extension_metrics`.
- Bundles name plugins under `reproduction` (`jobs/bundle.py:525`).

**Formats.** A request that selects a plugin is a new format: the noise union gains a member, and a current reader refuses such a request (`jobs/design_result.py:117`). So:
- Results and identities of requests that select a plugin are `design-evaluation/3` and `design-evaluation-cache/3`. Those without plugins stay `/2`, unchanged.
- Readers of 0.5 accept `/1` to `/3`. A 0.4 reader refuses a `/3` result by its schema (`design_result.py:50, 397`), never as a broken `/2`.
- `contracts/api-formats.md` specifies the `/3` request, provenance and result members.
- Studies' and projects' snapshots, delivery packages and the showcase render `/3` from the stored declaration, with no discovery and no plugin installed, and tests hold this.

**Conversion and the evaluation key.** A format is not in the evaluation key.
- Equal canonical requests (coordinates, regions and conditions) share one result, however their coordinates were read; names and source metadata stay per submission outside the key (`docs/architecture.md:40`).
- A plugin conversion is recorded in its design's `source_metadata`: the format's `extensions` entry, its options, and the SHA-256 of each input file's exact bytes. It is kept through design files, repeated submissions, cache hits (each submission keeps its own) and bundles.
- An absent converter never affects the reuse of an evaluation.
- No operation converts and evaluates in one request (`eeglayoutlab design`, then `evaluate`). The alternative puts the conversion identity in the key, and then equal requests never share.

**Key matrix** (`tests/service/test_key_matrix.py`).
- Equal: a request without a plugin, with plugins installed, enabled or not; a plugin at another path or installed editable.
- Changed: one byte of a plugin module or resource; its version; its entry point's target; a dependency's version or build, or one byte of an editable dependency; an option value.
- Tests run against a warm service: an install, removal, upgrade or edit after the catalog was read never gives a hit under the old identity.

Options for the code identity: (a) `RECORD` digests, rejected by 0003 (section 1, option d); (b) every file of the distribution, so a README edit changes keys; (c) the module closure and declared resources; (d) name and version alone, though a label is not an identity; (e) a manifest shipped with the plugin, whose check costs the same reading as c and which goes stale in editable installs. **Recommendation: c,** as 0003 decided.

**The version label.** 0003's sentence puts the version in the key, unlike its rule for data labels (decision 6). Recommended: follow 0003, so the identity shows which version computed a record, at the cost of a recomputation when unchanged code is republished.

### 6. Versioning and compatibility

- **Provisional, then 1.0.** `eeglayoutlab.plugins.API_VERSION` is a fourth version line beside 0001 section 8's three. It is `0.1.0` while provisional (0.5.0), when a minor version may break; at 1.0 it becomes `1.0.0`, and from then on a minor version adds and a major version breaks.
- **The range.** A plugin declares a range in the grammar of `data.manifest.accepts` (`data/manifest.py:88–100`): comma-separated `>=`, `>`, `<=`, `<` and `==` clauses on `MAJOR.MINOR.PATCH`, without prerelease tags. Examples are `>=0.1.0,<0.2.0` while provisional and `>=1.0.0,<2.0.0` after.
- **Plugin versions.** A change of an option's default or an output's meaning needs a new plugin version.
- **Packaging.** No pip dependency on `eeglayoutlab` is required: a checkout's runtime has no `eeglayoutlab` distribution (H4), so pip would install a second copy. A conda recipe may constrain it.

### 7. Failures and absent plugins

| Situation | What happens |
| --- | --- |
| The plugin is missing, disabled, refused, duplicated, or used outside its bounds | 400 `invalid_request` before queuing, with a reason code, the plugin and the interpreter; exit 2 on the command line; `ValueError` in the API |
| The plugin refuses its options in the worker | The job fails as invalid options |
| The plugin's identity changed, or it imported outside the contract | The lookup forms another key, or the worker or the final key check stops it; no record |
| The plugin raises, runs past the worker's time limit, or returns a bad shape, an invalid matrix or wrong outputs | The job fails; no record |
| A record's plugin is absent, or at another version | Listed, labelled from the stored declaration, opened, compared as saved, exported and cited; no recomputation, as for 0.x rows (slice 12); never a cache hit |

Public errors are structured: a reason code and the plugin's name. A plugin's own message and traceback go only to the job's local diagnostics, since they may hold paths. `describe()` is validated and bounded before it enters a record.

### 8. Safety

- **Rights.** A plugin runs with the user's rights in worker and probe processes. A process isolates failures but is no sandbox, and the documents claim none.
- **What the service accepts.** It installs, downloads and accepts no code, import target or executable declaration.
- **Format routes.**
  - They need the session cookie and the same-origin checks of every computing route (`contracts/api-formats.md:11`).
  - They are admitted through the evaluation lane's execution slot (0001 section 6), with a short time limit.
  - Input and output sizes are bounded, as the BIDS reader bounds its files (`bids_electrodes.py:81`).
- **File names returned by a writer** must be plain, unique UTF-8 basenames: no separator, no `..`, no leading dot, within count and byte limits. The host checks them before anything is written or downloaded; the API's example that joins a returned name to a directory (`docs/python-api.md:187–188`) relies on this.
- **Paths.** No endpoint, record or key holds a path.

### 9. Documentation, examples and conformance

- **Documentation.** `docs/plugins.md`: groups, bounds and protocols, the option schema, enabling and installing in a checkout and an environment, the contract and what it does not guarantee, what enters a key, versioning.
- **Examples.** Three pure-Python distributions in `examples/plugins/`, each with entry points, README, fixtures and expected results:
  - a distance-dependent localization noise model, σ²((1 − ρ) I + ρ exp(−d / L)), calibrated `marginal`;
  - a nearest-neighbour spacing metric with two outputs;
  - a multi-file, landmark-based text format with a writer (BrainVision `.bvef` is a candidate).
- **CI.** It installs the examples in a fresh environment and runs each through the command line, the API, the service and the web app. The built web bundle stays byte-identical with and without them.
- **Conformance kit.** `eeglayoutlab.plugins.testing`, plain functions, also run by `eeglayoutlab plugins check <distribution>`. It checks:
  - the declaration, range, defaults and canonical form;
  - identical canonical bytes of the returned values (arrays as float64 bytes) across two fresh interpreters, times and diagnostics excluded;
  - the checks of section 2 on standard64 and random layouts;
  - round trips, file-name rules, and refusal of malformed input;
  - the resolver's report and the contract under the audit hook.
- **The project's tests.** Key-matrix rows against a warm service; service and worker on different interpreters; `/3` records with no plugin installed; the canonicalizer's cross-language corpus.

### 10. How the built-ins move

**Descriptors, not the protocol.** The built-in noise presets, scores and formats get descriptors in the same catalog (labels, options, where each may be used), so `/api/extensions` lists them with plugins and one form renders both. They keep their own execution paths:
- The `iid` path is kept apart so existing results reproduce bit for bit (`noise_models.py:22–23`).
- `spatial` also serves field scores and the search, outside the covariance protocol.

Forcing built-ins through the protocol would shrink them or enlarge the API early.

**An explicit dispatch.** `kind: "plugin"` is dispatched before `normalize`, `describe`, `field_kernel` and `localization_covariance` (`design_evaluation.py:332–333, 363`), which would otherwise refuse it or compute it as `brain_background` (H2). Tests hold the three built-in paths unchanged. Built-in requests, numbers and identities (no `extensions` member) are unchanged.

**Keys change once per release.** The hooks edit `workflows/design_evaluation.py`, which is in five worker closures: design evaluation, the editor, personal-head evaluation, and the shared and head radius computes (`workers/closures.json:92, 163, 266, 320, 426`).
- Keys may change between slices, but the slices land in one released transition, 0.5.0, as phase 4's did (phase 4 plan, "Keys").
- The release notes announce the change and the workflows it affects (0001 section 8, "Identity changes are planned").
- After that release, installing, removing, enabling or updating a plugin that a request does not select changes no key, and the key matrix holds this.

Options: (a) entry points, invisible in a checkout (H4); (b) a static registry under the plugin protocol, one path in every workflow, which `spatial` does not fit; (c) catalog descriptors with existing paths and an explicit dispatch. **Recommendation: c.**

## Decisions

Accepted on 2026-12-14: P1 to P16, each as its recommended default. The alternatives stay recorded and were not chosen.

| # | Question | Decision (the recommended default) | Alternative, where a real choice | Confidence |
| --- | --- | --- | --- | --- |
| P1 | Scope of 1.0 | Three groups; noise plugins give a localization covariance only; noise and metric plugins only in `evaluate` on Ernie, without head, scenario, robustness or prior | Correlation and covariance in `evaluate`, `perturb` and studies, via a second engine path (H1) | High |
| P2 | What may a plugin change? | A selected noise plugin is an input: it changes localization scores, while field and sensitivity stay bit for bit the iid ones. No plugin replaces a scoring algorithm, search objective or pruning | — | High |
| P3 | Where are plugins found and run? | In the computing interpreter, by probes started as workers, one per entry; the catalog lists but never keys; identity re-read before every lookup and publication | — | High |
| P4 | Who enables a plugin? | The user, per distribution, bound to interpreter, version and location; re-enable after an upgrade or move; `--no-plugins` overrides | Installed means enabled | Medium |
| P5 | What is public? | `eeglayoutlab.plugins`: protocols, values, errors, the kit, under `__all__`; one construction per job with canonical options, reference then candidate, no state between calls. Loading, canonicalizer and resolver private; plugins import no other `eeglayoutlab` module | — | High |
| P6 | How does a plugin enter a key? | `extensions`, only when selected: distribution, version (as 0003 says), entry-point target, closure by a distribution-aware resolver, resources, dependencies by 0003 section 3 (local files by digest), markers evaluated | Version out of the key, like data labels (0003 decision 6) | Medium |
| P7 | How is identity completeness achieved? | The contract of section 5; resolver, worker and kit checks are diagnostics for cooperative plugins, not enforcement; host inputs are read-only copies | — | Medium |
| P8 | Option schema | JSON Schema subset: scalars with validated defaults, safe integers, enum-only strings, `x-decimals`, `x-unit`, English and Chinese labels | — | High |
| P9 | Wire shape and canonical form | `{kind: "plugin", id, options}`; `extension_metrics: [{id, options}]`; defaults written; ASCII names; `jsjson` numbers; plugins run on canonical typed values; a cross-language corpus | Flat `{kind: "<id>", …options}` | Medium |
| P10 | Versioning and packaging | `API_VERSION` `0.1.0` while provisional (0.5.0), `1.0.0` at 1.0; ranges in the `accepts` grammar; no pip dependency required; pure Python | — | High |
| P11 | Formats in the web app | Chosen explicitly; two service endpoints, admitted through the evaluation slot; returned file names are checked basenames within limits; built-ins stay in the browser | — | High |
| P12 | Do equal requests from different formats share an evaluation result? | Yes, for equal canonical requests; the conversion is recorded per design in `source_metadata`, outside the key | Conversion identity in the key; no sharing | High |
| P13 | Plugin metrics in Pareto ranking | Not in 1.0: shown in details, comparisons and exports only. Built-in ranking groups plugin noise by `identity_sha256` | Pareto objectives among records with equal plugin identity and options, in a later minor version | High |
| P14 | Formats and records | Requests selecting a plugin give `/3` results and identities, others stay `/2`; records of an absent plugin are read only, rendered from the stored declaration, never a cache hit | — | High |
| P15 | The built-ins | Catalog descriptors, existing paths, an explicit dispatch; keys change once, in one released transition announced per 0001 section 8 | A static registry under the plugin protocol | High |
| P16 | Examples and conformance | Three example distributions; `eeglayoutlab.plugins.testing` and `plugins check`; CI end to end with an unchanged web bundle | — | High |

**P13.** Equal metric id, options and `code_sha256` do not make results comparable: resources, dependencies, entry points and noise conditions can differ, and missing values, direction `none`, several outputs and `api.rank_results` would need rules of their own. For the built-in objectives, `comparison_group` (`core/decision/eligibility.py:61–72`, and `webapp/lib/pareto.ts`) adds a plugin noise model's `identity_sha256`, so records under different plugin code never share a group.

## To settle in the slices

- **Values.** Array dtypes, contiguity and shapes; coordinate frames; source-weight normalization; a metric's seed derivation; covariance tolerances in V².
- **Declarations.** Limits (size, `x-decimals` range, enum length), reason codes, and `describe()` and message limits.
- **Dependencies.** Marker evaluation (`packaging` is in the managed runtime but not a declared dependency), and how extras are read.
- **Catalog.** Invalidation triggers and `--refresh`.
- **Formats.** Format time limits, file-name and byte limits, overwrite rules on the command line, download handling.
- **Command line and API.** Flags and API signatures for selecting metrics, choosing readers and writers, and passing options, settled before the Python API is frozen.
- **Contracts.** The `/3` members in `contracts/api-formats.md`.

## Phasing

A sketch; the detailed plan follows in a phase plan. The slices land in one release.

1. `eeglayoutlab.plugins` (version, protocols, values, errors, kit) and the private canonicalizer, loader and resolver.
2. Built-in descriptors, the dispatch and the evaluation's hooks; numbers equal bit for bit.
3. Discovery: listing, enablement, probes started as workers, identity re-reading before lookup, `eeglayoutlab plugins`, `doctor`, `/api/extensions`.
4. Noise models end to end: schemas, `extensions`, `/3`, worker checks, stored records, key matrix.
5. Metrics: `extension_metrics`, details, comparison and export.
6. Coordinate formats: command line, API, endpoints, import page, conversion provenance.
7. Web app: generic form, labels from records, restored jobs, records of absent plugins.
8. Examples, `docs/plugins.md`, CI; release 0.5.0, with the key change announced.

Beyond the plugin API, 1.0 needs (listed, not designed):
- the phase 3 exit: cortech and eeglayoutlab on conda-forge (U22, U28); on a fresh Mac and a fresh Linux machine, install, `data install`, and match `expected.json`; with it the Linux half of "same numbers" (F6) and CI for phase 4's local commits;
- the data packages published (U18): skull-table archives, uploads, index URLs, DOIs, the IXI licence (U20);
- the 0.4.0 tag and release (the date in `CITATION.cff`), and the Python API frozen together with plugin API 1.0.0.

**Departure (2026-12-16; [plan 0007](0007-one-zero-plan.md), Q9 and Q10).** 1.0 does without some of these needs:
- conda-forge (U22, U28) is not a gate, and so neither is the phase 3 exit's install from it on a fresh Mac and a fresh Linux machine (Q9);
- Linux is checked by the CI tiers on the release commit (Fast checks, and the data tier's real-data tests within their recorded tolerances); the Linux half of "same numbers" (F6) is dropped, since bit-for-bit same numbers stay a macOS rule (Q10);
- of the data packages, those built from Ernie (`base`, `scalp-node-table`, `head-ernie_xh`, and both skull tables once their archives are written) are published for 1.0, with a DOI and their URLs in the index; the IXI heads, and the IXI licence (U20) they wait on, follow in a later version of the same Zenodo record, where U18 had one record of all 15 packages (Q9).

What stays: the 0.4.0 tag (with 0.5.0's), every CI tier green on the release commit, and the Python API frozen with plugin API 1.0.0 (Q9, Q1).

## Alternatives considered

- **1.0 without a plugin API,** added in 1.x: sooner, but against 0001's versioning row and the decision of 2026-12-13.
- **Contributions in the tree only:** users could not keep their own models outside the project.
- **Request types built per installation:** OpenAPI and TypeScript types would differ between installations (H6).
- **Plugins in the service process:** contradicts H4; a broken plugin could stop the service.
- **Formats in JavaScript:** brings back the duplication 0001 decision 4 removed.

## Open questions

- **Scope after 1.0.** Plugin noise in field scores, offsets, studies and the search (H1); metrics on other heads, under scenarios, in studies or on search results, and in Pareto ranking; which coordinates a noise model sees on another head.
- **The contract.** How strict it can be before it excludes useful science, for example compiled kernels inside a plugin.
- **Data.** Plugins that declare data packages, which would then enter `data`.
- **Distribution.** A PyPI dependency on `eeglayoutlab` once published there; label languages beyond English and Chinese; which plugins the server edition offers, and to whom.
