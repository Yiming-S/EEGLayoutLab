# 0006 — The plugin API, in slices

- **Status:** accepted on 2026-12-14 (decisions G1–G11, each as recommended); slices 0 to 13 done, and the fixes of the adversarial round on 0.5.0; pushed to main on 2026-12-16 with plan 0007 (0.5.0 = 7f50817); the maintainer's steps left: Safari (G4; the browser check passed in Chromium), Linux (G6) and the run on GitHub (G11), which the CI tiers cover, and the tag v0.5.0
- **Date:** 2026-12-14
- **Design:** [0006 — The plugin API](0006-plugin-api.md) (accepted on 2026-12-14, P1–P16), its sections "To settle in the slices" and "Phasing"; [0003](0003-identity-at-1.0.md) sections 1 and 3; [phase 4 plan](0001-phase-4-plan.md), rules for every slice, slices 0, 14 and 16, decisions F5, F6 and F11; [plan 0005](0005-k-channel-workflow-plan.md), rules for every slice

## Context

0006 settles what the plugin API is. This plan says in which order it is built and how each step is checked. It holds fourteen slices. Each leaves `main` passing and usable, and together they land in one release, 0.5.0, whose key change is announced.

0006's eight phasing steps are reordered for two reasons. First, no slice may produce a record that a reader refuses or mislabels, so the readers of `/3` come first (slice 6), on synthetic records, before anything computes one. Second, the selection machinery is built once, with noise (slice 7), and reused by metrics (slice 8). Formats (10) come after the web app's form (9), whose option component the import page uses. Examples and the kit (11), CI (12), and the release candidate (13) close the plan.

The tree: HEAD is `cc8e0ba` (0006 accepted), and its `src` equals that of `907fb55`, the release candidate 0.4.0 (`git diff --quiet 907fb55 cc8e0ba -- src`). `origin/main` is `72a9aeb`, and 0.4.0 is not tagged.

## What exists (facts behind the slices)

- **No plugin code.**
  - There is no `eeglayoutlab/plugins`, no `docs/plugins.md` and no `examples/plugins`.
  - `pyproject.toml` declares no entry-point group (`[project.scripts]` only, :29–31). Its dependencies are four pinned packages (:12–17), and `dev` is `httpx`, `pytest` and `pyyaml` (:27).
  - `packaging` is not declared, though `matplotlib` (`packaging>=20.0`) and `nibabel` require it. The managed runtime has `packaging` 26.3, `setuptools` 84.0.0, `pip` 26.0.1 and `wheel` 0.48.0.
- **Workers and closures.** `workers/closures.json` (`eeglayoutlab-worker-closures/2`) records 14 workers (`tests/test_worker_closure.py:51–54`). A module's closure count is the number of worker codes its bytes enter:

  | Closures | Modules |
  | --- | --- |
  | 14 | `eeglayoutlab/__init__.py`, `adapters/__init__.py`, `workers/__init__.py` (the guard, :27–31) |
  | 13 | `adapters/resources.py` |
  | 11 | `adapters/code_identity.py` |
  | 9 | `forward/reception_forward_provider.py` |
  | 7 | `adapters/formats/__init__.py` |
  | 6 | `core/metrics/noise_models.py`, `core/metrics/prototype_localization.py`, `core/types.py` |
  | 5 | `workflows/design_evaluation.py`: design evaluation, editor, personal head, head and shared radius computes |
  | 0 | `schemas`, `jobs`, `server`, `cli`, `layout_files.py`, `core/decision` |

- **Keys and schemas.**
  - A key is `sha256(stringify({request, identity}))` (`jobs/identity.py:504–506`). The evaluation's identity is `design-evaluation-cache/2` (`:329`, `design_context` `:641`), formed again before publication (`jobs/design.py:503–505`).
  - Nested identities carry the evaluation's code into other kinds:
    - v2's identity holds `forward`, the evaluation's identity of `{}` (`jobs/reception.py:408–410`);
    - the native field's `code_sha256` is the design worker's closure (`forward/reception_forward_provider.py:271–276`).
  - `design-evaluation/2` is written at `workflows/design_evaluation.py:56`. It is read at `jobs/design_result.py:50` (refusal :396–397, noise kinds :117, relative against absolute :417) and at `forward/reception_forward_provider.py:52`.
  - The runtime identity leaves out the application's own record (`jobs/identity.py:348–351`), and no closure module holds the version.
- **Where a noise model is accepted.**
  - The `NoiseModel` union (`schemas/options.py:58`) serves design evaluations (`schemas/design_evaluation.py:126`) and robustness studies (`schemas/robustness_study.py:137`).
  - Searches normalize their own (`schemas/radius_search.py:145`); sweeps take `SpatialNoise` only (`schemas/radius_sweep.py:254`).
  - The editor refuses a parent with any noise model (`jobs/editor.py:212`), and the library labels models by kind (`jobs/library.py:323`).
  - In the web app, twenty-three files outside `scripts/` read `noise_model`. `scientific-options.mjs:28` throws on an unknown kind, `:93` maps it to `brain_background`, and `use-decision-controller.ts:346` restores it as `iid`.
- **The request suite.**
  - `tests/regression/phase4_baseline.py` checks 118 cases, the four examples and the prior fit at tolerance 0, on macOS arm64. Its docstring gives about four minutes for `k64_baseline.py`'s cases, as long again for the rest, and under a minute for the examples.
  - `tests/regression/whole_outputs.py` writes whole results as text. It offers `capture`, `text` (optionally `--without-identities`), `identities` (17 formed identities) and `compare-identities`, whose `--rule` names what a slice may change; `--ignore-code` drops `code`.
  - Phase 4 ran the suite in three forms: the QA root, a code-only root with the 15-package store, and no root (`EEG_REGRESSION_PACKAGE`).
  - Nothing in the tools starts from empty caches by itself.
- **The key matrix.** `tests/service/test_key_matrix.py` crosses every kind with every row (`_cells`, :773–779):
  - `KINDS`: design, editor, personal, radius, head, joint, v1, v2, native (:116);
  - `EQUAL`: path, installed, unrelated, label, interpreter (:117);
  - `CHANGE`: module, resource, data, version, build, threads, platform (:118).

  An equal cell needs equal identities. A changing cell needs a nonempty identity difference inside `changed()` (:544–566: `code`, v2's `forward.code`, native's `code_sha256`). Its interpreters are read, never run, and `installed` uses `installed_support.fake_prefix`.
- **Interpreters and launching.**
  - `runtime_config` sets `native_python` to the managed interpreter if there is one (`jobs/runtime.py:228–243`).
  - Design, editor and reception jobs run under `native_python`, searches under `python` (`server/routes/compute.py:265–270`).
  - `.venv/bin/python` is a link to `.runtime/simnibs-4.6.0/bin/python`. The two resolve to one executable, but their site directories differ.
  - `jobs/launch.py` starts workers through `LOADER` when installed (:59–65) and keeps an inherited `PYTHONPATH` (:117–118).
  - The evaluation lane holds evaluations, edits and signal simulation (`jobs/slot.py:62–64`).
- **Surfaces.**
  - Command line: `cli/main.py` (`serve` :114, dispatch :471–485, `doctor` at `cli/quickstart.py:368`) and `cli/science.py` (`design`/`export` :166–180, `evaluate --noise` :187).
  - API: `api.py` (`evaluate_design` :457, `read_coordinates` :609, `export_coordinates` :682, `rank_results` :871).
  - Routes: ten modules, registered at `server/app.py:243–285`. Each is a JSON body; the service extra has no multipart parser.
- **Tests without data.**
  - Fast checks require that `results`, `data/external` and `.runtime` are absent (`checks.yml`), and run `not data_bundle and not native_runtime`.
  - The design run path is tested with a stand-in worker, `FAKE_WORKER` (`tests/service/design_support.py:168`).
  - `webapp/scripts/run-unit-tests.mjs` collects every `check-*.mjs` that imports `node:test` into `test:fast`.
- **CI with data.**
  - `data.yml` runs `data_bundle` tests and the examples on real data.
  - `browser.yml` precomputes fixtures on a writable service (`build-browser-fixtures.mjs`), then runs Chrome against `serve --cache-only`.

  Both need the Actions data cache, seeded by `data.yml` from a release tag, which may be a private prerelease (`data.yml:11–13`). Without it, scheduled runs skip and manual runs fail (`browser.yml:79–82`).
- **The installed form in CI.** `package.yml`'s `verify-installed` deletes its checkout (:130), and `micromamba create` requests `eeglayoutlab` alone (:153–155). The example files under `examples/` are listed one by one as package data (`adapters/resources.py:37`), so new ones are not included.

## Rules for every slice

1. **Same numbers.** A slice that touches code a worker runs (a file in `closures.json`, a worker, or `jobs/launch.py`) repeats the request suite in the three forms on a scratch root, with these acceptance criteria:
   - **Empty caches.** Each tree and form starts with empty result caches in its root and data directory.
   - **Proof that it ran.** The run's own records show that every case computed, with no cache hit.
   - **A complete inventory.** 118 cases, the four examples, the prior fit and the 17 formed identities, none missing.
   - **Equal texts.** The texts without identities equal slice 0's by `cmp`.
   - **Named identity changes.** The slice adds a `compare-identities --rule` to `whole_outputs.py` that names the kinds and paths allowed to differ: `code.<module>`, v2's `forward.code.<module>`, and native's `code_sha256`. Any other difference fails; `--ignore-code` is not used.
   - **Expected set from the manifest.** The expected set is every kind whose closure, or nested identity, holds a changed file. The result records the measured set.

   The rule holds on macOS arm64; Linux is G6.
2. **Keys.** A request that selects no plugin keeps its key, except for the one transition of 0006 P15.
   - Slice 4 first changes built-in keys, measured.
   - No `/2` identity schema changes, and no release is made between slices (G1).
   - The files in many closures stay byte for byte unless a slice names the kinds it changes: the three package `__init__` files, `resources.py`, `code_identity.py`, `noise_models.py`, `prototype_localization.py`, `core/types.py` and `adapters/formats/__init__.py`.
3. **No scientific change to built-ins.** A slice that would need one stops and tells the maintainer.
4. **`main` stays usable.** No slice produces a record that a reader refuses or mislabels: Python, the web app, or job restoration. Each slice that changes a schema or a route regenerates OpenAPI (`python -m eeglayoutlab.server.openapi contracts/generated/openapi.json`) and the TypeScript types (`npm run generate:api-types`), and runs `test_schema_service.py` and `check-api-types.mjs`.
5. **One review, then a local commit.** The steps, in order:
   1. the push gate (`--commit HEAD`);
   2. one independent review (G7), whose findings are reproduced before they are fixed;
   3. the gate again;
   4. a local commit, authored by the maintainer's identity alone.

   Nothing is pushed without the maintainer, and there is no branch or worktree (G5).
6. **The author's installation is read only.**
   - Checks run on a scratch root from `scripts/prepare_verification_workspace.py`, with its runtime copy.
   - Plugins go only into scratch interpreters, never into the checkout's `.runtime` or `.venv`.
   - The data directory is always temporary.
7. **Pages.** For a web app change: typecheck, lint, `test:fast`, `test:i18n` and the build. New checks are `webapp/scripts/check-*.mjs` importing `node:test`, so `test:fast` runs them. Changed pages get a browser check (G4) in Chinese and English.
8. **The plan is the record.** Each slice diffs against its own base commit and ends here with "Result: done on …", what was checked and what was left open. A large slice whose steps this plan does not fix writes them here first ("How slice N is done").

## Slices

| # | Slice | Usable afterwards | Size |
| --- | --- | --- | --- |
| 0 | Baseline before any worker changes | Later slices can prove built-in numbers and identities | small |
| 1 | The public module `eeglayoutlab.plugins` | Authors can type-check against the protocols and values | medium |
| 2 | Declarations and the canonical form | Declarations checked per group; options canonical in Python and TypeScript alike | medium |
| 3 | The resolver and a plugin's identity entry | An installed distribution (wheel, editable, odd layouts) yields its entry or a refusal by line | large |
| 4 | Built-in descriptors and the explicit dispatch | `kind: "plugin"` cannot reach built-in paths; first built-in key change, measured | medium |
| 5 | Discovery, enablement, and identity formed by probes | Users install, enable and list plugins per environment; nothing computes with them | large |
| 6 | Readers of `/3`, on synthetic records | Every reader opens, labels and restores `/3` records, with or without the plugin | large |
| 7 | Noise plugins computed, with the shared selection machinery | `evaluate` with a noise plugin via the command line, API and service | large |
| 8 | Metric plugins computed | `extension_metrics`, alone or with a noise plugin; not in Pareto ranking | large |
| 9 | The web app's form | Plugins chosen in `EvaluationConditions`; options rendered from declarations | medium |
| 10 | Coordinate format plugins | `design`/`export`, the API and the import page read and write plugin formats | large |
| 11 | Examples and the conformance kit | Three example distributions; `plugins check` | medium |
| 12 | CI end to end | The three groups exercised in the fast, data, installed and browser tiers | large |
| 13 | Documentation, release notes, 0.5.0 | A release candidate with the key change announced | medium |

## How a plugin's identity stays fresh

Slices 5, 7, 8 and 10 build and test this.

- **The probe forms it.** The probe of an entry forms the `extensions` entry with slice 3's resolver, and lists every file it hashed and every metadata file it read. The catalog keeps both.
- **The service re-reads it at every lookup, and again in `_confirm`.** It hashes every listed file again from its bytes, as `adapters/code_identity.py:65–67` does for the project's code. There is no size or time shortcut, so a same-size edit with its time restored is seen. It re-reads the metadata. Any difference starts a fresh probe of that entry before the key is formed, since a changed module may import new ones. A stale catalog can only mislist.
- **The worker checks it,** for noise, metric and format alike.
  - It checks enablement again.
  - It hashes the listed files before the load and after the last call; both must give the entry it was passed.
  - It imports with `sys.pycache_prefix` set to a fresh empty directory, so bytecode older than the hashed source never runs.
  - It records the module origins.

  Any failure leaves no record.
- **The Python API** hashes the files before its first import, under the same bytecode rule, then keeps that identity for the process and names it in every result (0006 section 3). An edit on disk after that is neither reloaded nor hashed. A plugin module already imported before the loader's first import is refused, since its bytes are unknown.

## The slices

### Slice 0 — baseline before any worker changes

- **Builds.** Nothing in the repository but its result. On a scratch root of `cc8e0ba`, it runs the request suite and `whole_outputs.py capture` in the three forms, under rule 1's acceptance criteria. It writes the texts with and without identities, and `identities`. The captures stay beside the scratch root, outside the repository.
- **Checked.**
  - `phase4-baseline.json` bit for bit in each form.
  - Identities equal across the forms.
  - `cc8e0ba`'s `src` equals `907fb55`'s, so the 0.4.0 tag and this baseline name the same inputs (G1).
- **Result: done on 2026-12-14,** on `4c8655b`, whose `src` equals that of `907fb55` and `cc8e0ba` (`git diff --quiet`).
  - **Three forms:**
    - the QA root with a new, empty data directory;
    - a code-only root over a scratch store of the 15 packages, installed from the QA root;
    - no root, with a copy of the package (`EEG_REGRESSION_PACKAGE`).
  - **Empty caches.** Each form started from an empty data directory, or with the store's `results` and `cache` removed. No record existed before a run, so no case could be a hit.
  - **Numbers.** In each form, 118 of 118 cases, 4 of 4 examples and the prior fit equal `phase4-baseline.json` bit for bit, with no failure.
  - **Whole outputs:** 198 JSON files and 7 others. The texts with identities and without them are equal across the three forms (`cmp`), and so are the 17 formed identities.
  - **Where the captures are.** They stay in the session's scratch directory, outside the repository, with the script that makes them (`capture.sh <tag>`). Later slices compare with its `*-s0-noid.txt` and `id-*-s0.json`.
  - **Gate.** This commit changes this text only; slice 1's gate covers it.
  - **Not checked:** Linux (G6).

### Slice 1 — the public module `eeglayoutlab.plugins`

- **Builds.**
  - `src/eeglayoutlab/plugins/__init__.py` (standard library and numpy only) holds:
    - `API_VERSION = "0.1.0"`;
    - one `typing.Protocol` per group;
    - the frozen values `NoiseScene`, `EvaluatedLayout`, `HeadPoints` and the file value;
    - `PluginOptionError` and a base error;
    - an explicit `__all__`;
    - a copy of the `accepts` range grammar (`data/manifest.py:88–100`).
  - `plugins/testing.py` starts the kit. It imports host code only inside its functions, which 0006 section 2 allows.
- **Settles** (0006, "Values"): float64, C-contiguous, read-only copies, shapes, coordinate frames, and source-weight normalization as the evaluation passes it.
- **Tests.**
  - `tests/plugins/test_public_module.py`: `__all__`, frozen values, read-only arrays, and the range grammar equal to `data.manifest.accepts` on shared cases.
  - `tests/test_science_import.py` gains the module.
  - `tests/cli/test_package_layers.py` makes `plugins` the lowest layer, with `plugins.testing` as its named exception.
- **Holds.** No worker imports the module, so no key changes.
- **Result: done on 2026-12-14.**
  - **Built:**
    - `src/eeglayoutlab/plugins/__init__.py` (standard library and numpy only) and the kit's start, `plugins/testing.py`;
    - `src/eeglayoutlab/py.typed`, so an installed package is type-checked;
    - `tests/plugins/test_public_module.py`, 117 tests.
  - **The public names:** `API_VERSION` (`0.1.0`), `NoiseModel`, `LayoutMetric`, `CoordinateFormat`, `CoordinateReader`, `CoordinateWriter`, `NoiseScene`, `EvaluatedLayout`, `HeadPoints`, `TextFile`, `PluginError` and `PluginOptionError`.
  - **The range grammar** is the private `_accepts`, equal to `data.manifest.accepts` on 45 cases. The kit uses it, and it is not public, so its quirks are not frozen.
  - **Values, as settled:**
    - **Arrays:** float64 (indices int64) read-only copies, C-contiguous, over immutable buffers. They cannot be made writable, and they rebuild through their constructor when pickled or copied.
    - **Coordinates:** millimetres in Ernie's native frame.
    - **Fields:** raw potentials in V/(A·m), not re-referenced. σ² is passed as the evaluation computes it.
    - **Source weights:** passed as the evaluation passes them, not normalized, because each built-in kernel normalizes them its own way.
    - **Wrong values:** a wrong type raises `TypeError`, and a wrong value raises `ValueError` naming the member.
  - **Declarations** are read-only properties. A plugin written with plain class attributes and dictionaries passes mypy for each group, and a broken one fails. The options schema is named `option_schema`; a plugin keeps its options as it likes.
  - **Review:** one independent review, with no high finding. Its three medium and seven low findings were reproduced and fixed: declarations, `py.typed`, `describe()` on metrics, pickling, coverage of every array, the kit's imports limited to `plugins` and `adapters`, the private range, and error types.
  - **Checked:**
    - Gate on the first tree: 428 s.
    - The six targeted files: 178 passed.
    - The packaging tests touched (`test_resources.py`, the recipe's run test, `test_runtime_config.py`): 15 passed.
    - `closure --check` exits 0.
    - No closure changed, so no key changed.
  - **Note:** `pyproject.toml` is hashed into delivery packages (`server/delivery.py:90`), so a delivery's digest changes. No tracked file pins it.

### Slice 2 — declarations and the canonical form

- **Builds.**
  - `src/eeglayoutlab/adapters/extensions/` (private), with `options.py`. 0006 names one module; the package lets slices add files.
  - **The declaration check:**
    - the JSON Schema subset, at most 16 properties, `additionalProperties: false`;
    - defaults and enum values that satisfy their property;
    - labels in both languages, English required;
    - names by 0006's pattern, at most 64 characters;
    - the group's own members: noise `calibration`; metric `outputs` (label, unit, direction); format `suffixes` and `read`/`write`;
    - `capabilities` that only narrow section 1's bounds.
  - **The canonicalizer,** without pydantic:
    - every declared option written out, defaults filled in, ASCII order;
    - `schemas.jsjson` numbers; `-0` becomes `0`; the `x-decimals` rule of `schemas/options.py:97`;
    - refused: strings given as numbers, unsafe integers and non-finite values;
    - the result is an immutable typed mapping (`int`, `float`, `str`, `bool`).
  - `webapp/lib/plugin-options.ts`: the same checks, with no UI. The corpus `contracts/fixtures/plugin-options.json` (G8).
- **Settles:** the limits (declaration size, `x-decimals` range, enum length, label length in UTF-16 units) and the reason codes of declarations and options.
- **Tests.**
  - `tests/plugins/test_declarations.py`: per group, including capabilities that widen a bound.
  - `tests/plugins/test_options.py`: the mapping is immutable.
  - `tests/plugins/test_options_corpus.py` and `webapp/scripts/check-plugin-options.mjs`, both on the corpus.
- **Holds.** No closure file changes. Built-in request forms are unchanged (`tests/test_schema_parity.py`).
- **Result: done on 2026-12-14.**
  - **Built:** `adapters/extensions/options.py` (declaration check, canonicalizer, `--write`/`--check`), `webapp/lib/plugin-options.ts`, and the corpus `contracts/fixtures/plugin-options.json` (234 declaration and 110 option cases). Tests: `tests/plugins/test_declarations.py`, `test_options.py`, `test_options_corpus.py`, and `webapp/scripts/check-plugin-options.mjs` (7 sites, mapped "N" in `tests/service/node_tests.toml`).
  - **Settled limits** (in UTF-16 units):
    - names: 64;
    - options: at most 16; outputs: 1 to 16;
    - enum values: 1 to 32;
    - `x-decimals`: 0 to 12, and an option with it declares `minimum` and `maximum` with `max(|min|, |max|)·10^d ≤ 2^51`, so the rule of `schemas/options.py:97` is exact for every accepted value;
    - labels: 80; descriptions: 500; enum strings: 64; units: 32; `api`: 128; suffixes: 1 to 16, each at most 32;
    - a declaration's canonical text: 32,768.
  - **Reason codes:** 33 for declarations (with `enum_labels`) and 10 for options. Each error has an `at` path, and when several apply, both languages report the first in one fixed order.
  - **Agreement:** Python and TypeScript agree on every corpus case. Over 140,000 random and edge probes between the review and the fixes, none differed.
  - **Review:** no high finding. One medium, the `x-decimals` rule at large magnitudes, and five low findings were reproduced and fixed: frozen TypeScript tables, a Python `2**53` for a number option, canonical equality by text, and two docstrings.
  - **Checked:**
    - `tests/plugins` with the map and closure tests: 545 passed.
    - `test_schema_parity.py`: 30,983 passed.
    - `closure --check` and the corpus `--check` both exit 0.
    - Typecheck, lint, and `test:fast` (685 passed, 1 skipped) all pass.
    - The first gate failed only on the unmapped Node sites, since fixed.
  - **Keys:** no closure file changed, so no key changed.

### Slice 3 — the resolver and a plugin's identity entry

- **Builds.**
  - **`adapters/extensions/resolver.py`,** as 0006 section 5 describes it:
    - origins from `find_spec`;
    - owners from file lists, or from `direct_url.json` for editable installs;
    - the plugin's own modules and resources followed;
    - other imports classified;
    - refusals naming the line;
    - `workers/closure.py`'s checks reused by import.
  - **Dependencies:**
    - `requires()` followed transitively;
    - markers evaluated with `packaging` (G3), which this slice declares in `pyproject.toml` and the recipe;
    - extras taken only where a requirement names them;
    - the runtime's own distributions left out;
    - each entered by 0003 section 3.
  - **`adapters/extensions/identity.py`.** The entry `{distribution, version, entry_point, code, distributions}`, with `code_sha256` and `identity_sha256` computed as `adapters/code_identity.py:70–77` does, without changing that file.
  - **The kit** gains the resolver's report and the audit hook.
  - **The `dev` extra** gains a pinned `setuptools`, so editable installs build offline (G2).
- **Settles** (0006, "Dependencies"): marker evaluation and extras.
- **Tests.**
  - `tests/plugins/test_resolver.py` on real installs in scratch virtual environments (`pip install --no-index --no-deps` of a wheel, and `pip install -e --no-build-isolation`). It covers a `.pth` editable, a finder editable, a shared namespace package, two owners, an `eeglayoutlab` import, `exec` and an aliased `import_module`, markers true and false, extras named and not, a build string, and an `.egg-info` without a file list. Layouts pip cannot make are written by the test.
  - `tests/plugins/test_identity_entry.py`: bytes, order and digests; equal for a wheel and an editable install of the same bytes.
  - `tests/plugins/test_audit_hook.py`.
- **Holds.** No closure file changes.
- **Result: done on 2026-12-14.**
  - **Built:**
    - `adapters/extensions/resolver.py`, `adapters/extensions/installed.py` (a dependency's value; `adapters/runtime_identity.py` unchanged) and `adapters/extensions/identity.py`;
    - `adapters/import_reading.py`, where `workers/closure.py`'s import-reading helpers moved. `closure.py` is in no worker's closure, so `closures.json` is unchanged. Importing `eeglayoutlab.workers` runs its guard, which can end a process whose environment names another code tree;
    - the kit's `resolver_report`, `check_resolution` and `audit`.
  - **Pins:** `packaging==26.3` (G3) in the dependencies and the recipe, and `setuptools==84.0.0` in `dev`.
  - **The acceptance rule.** Both reviews asked for the same thing: a mutation of an actual installed input gives a changed entry or a named refusal. `tests/plugins/test_resolver.py` and `test_resolver_changes.py` hold it, each case resolved again in a fresh process, for:
    - the plugin's source, a resource and its entry-point target;
    - an editable dependency's `.py`, data and compiled files, its links and its finder mapping;
    - a local wheel reinstalled at the same version;
    - a runtime dependency's non-runtime child;
    - late extras in a cycle;
    - an own parent `__init__`, a `fromlist` parent and a resource anchor;
    - a module new on the path;
    - a conda record beside an editable install.
  - **Settled:**
    - **Classes:** `own`, `namespace`, `stdlib`, `host` (only `eeglayoutlab.plugins`), `runtime`, `distribution`, `missing` (optional imports inside `try`/`except ImportError` only).
    - **23 refusals,** each naming file and line. Among them:
      - `reserved_name`: a top-level name of the standard library, the runtime or the host that they do not own;
      - `path_change`: any write, or use not provably read-only, of `sys.path`, `meta_path`, `path_hooks`, `path_importer_cache` or `modules`, and `pkgutil.extend_path` or `__path__` changes;
      - `aliased_import`: an import or resource function used other than by a direct call;
      - `requirement`, `too_large`, `vanished`.
    - **Three findings:** `dynamic_code`, `loader_call` and `resource_anchor`.
    - **`RESOURCES`** of a plugin is a tuple of string literals or one literal. The workers' own rule is unchanged.
    - **Markers** are evaluated in the resolving interpreter, with each named extra (PEP 685 names). Extras count only where a requirement names them.
    - **Dependency values:**
      - a conda record only when `INSTALLER` is `conda` and the install is neither editable nor an egg (names normalized);
      - a `file://` archive by its sha256;
      - editable, directory and egg installs by `files:<digest>` over every file under their mapped roots, links inside the roots followed, path-independent, `__pycache__` excluded.
      - Only the runtime's and the host's own distributions are left out, not their subtrees.
    - **Ownership** is by device and inode, so a file listed twice, through a link or a hard link, has two owners.
    - **Canonical text and digests:**
      - The text is `JSON.stringify`'s UTF-8, checked against `jsjson`.
      - `code_sha256` is `adapters/code_identity.py`'s formula over the sorted names, not the digest of the stored `code` text.
      - `identity_sha256` is the digest of the text.
    - **The witness for slice 5:**
      - `files`: every hashed file, dependency digests included, and links;
      - `directories`: the import path and the editable roots;
      - `metadata`: every distribution reached, and the conda directory;
      - `missing`: absent optional names.
  - **Reviews** (G7): one independent agent and the outside model (GPT-6.3-Astra). The model checked the fixes once more. Fixed:
    - holes where a change left the entry equal (11 high in all);
    - misclassification;
    - crashes on broken metadata;
    - a false refusal of a namespace directory inside a package;
    - exponential classification of deep names;
    - an audit leak;
    - `json` imported in service code (`test_guards.py`);
    - a relative import in `workers/closure.py` (`test_workers.py`).
  - **Limits, for cooperative plugins (P7):**
    - Evasive code such as `globals()['__import__']` is not caught.
    - A wheel dependency edited in place keeps its archive's digest.
    - Optional from-imports list plain attribute names in `missing` too.
  - **Found, not changed:** `adapters/runtime_identity.py` also takes a conda record before an editable install for the runtime's own distributions, as before this slice. Changing it would change built-in keys, so it is left to the maintainer.
  - **Checked:**
    - `tests/plugins`: 556 passed in 38 s.
    - `test_guards.py`, `test_worker_closure.py`, `test_package_layers.py`, `test_science_import.py`, `test_resources.py` and `test_workers.py`: all passed.
    - The recipe and runtime-config tests: 32 passed.
    - `closure --check` exits 0.
    - No closure file changed, so no key changed.
  - **Note:** a slice agent emptied the session scratch directory, which held slice 0's captures. Slice 4 captures its "before" on its base instead. Slices 1 to 3 changed no closure file, so that capture stands for slice 0's.

### Slice 4 — built-in descriptors and the explicit dispatch

- **Builds.**
  - `src/eeglayoutlab/jobs/extensions.py` begins with the descriptors of the built-in noise presets, scores and formats: labels, options, and where each may be used. They are in no closure.
  - In `workflows/design_evaluation.py`, `kind: "plugin"` goes to one hook before `normalize` and `field_kernel` (:332–333), the description, and `localization_covariance` (:363). The hook refuses until slice 7.
  - A metrics hook adds nothing when no metric is selected.
  - `noise_models.py` stays byte for byte.
- **Tests.**
  - `tests/test_noise_dispatch.py`: built-in kinds make the same recorded calls into `noise_models` as before, and a plugin kind makes none.
  - `tests/plugins/test_builtin_descriptors.py`: the descriptors equal the preset tables (`api.py:76`, `cli/run.py:60`, `scientific-options.mjs:7–14`).
  - `tests/test_iid_pin.py` and `tests/test_noise_models.py` pass unchanged.
- **Keys.** The first built-in change, under `--rule dispatch`.
  - Expected from the manifest: `code` of design, editor, personal, head and joint; native's `code_sha256`; v2's `forward.code`.
  - Expected unchanged: radius and v1.
- **Result: done on 2026-12-14.**
  - **Built:**
    - `jobs/extensions.py`: 13 built-in descriptors, labelled in English and Chinese from the web app's tables and catalogs. They are:
      - five noise presets;
      - one `scores` metric, holding the nine result scores;
      - seven formats (`design`, `bids`, `mni`, `mne`, `eeglab`, `svg`, `names`).
    - In `workflows/design_evaluation.py`:
      - `request_noise_model` replaces `noise_models.normalize` at its two call sites, in `validate_request` and `evaluate`.
      - A model of kind `"plugin"` goes to `plugin_noise` alone. Until slice 7, that refuses it ("noise_model of kind "plugin" is refused").
      - `plugin_metrics` returns nothing when no metric is selected, so the result gains no member.
    - No new import; `core/` and `workers/` are unchanged, `noise_models.py` byte for byte; `closure --check` passes without regenerating `closures.json`.
  - **Tests:**
    - `tests/test_noise_dispatch.py` records the `noise_models` calls of 34 cases. The expected calls were recorded on the base `f4d6af0`, and the review reproduced them from a `git archive` of it. Removing the dispatch, adding a call or adding a member each fails many cases.
    - `tests/plugins/test_builtin_descriptors.py` (11): the descriptors equal:
      - the presets of `api.py`, `cli/run.py` and the web app (read with Node);
      - `NOMINAL_METRICS` and the Pareto objectives;
      - `EXPORT_FORMATS` and the import page's accepted types.
  - **Keys:** captured before (on `f4d6af0`) and after, in all three forms.
    - 118 of 118 cases, 4 of 4 examples and the prior fit are bit for bit in each form.
    - Texts without identities are equal before and after, and texts and formed identities are equal across forms.
    - `--rule dispatch` (`tests/regression/whole_outputs.py`) passed for 17 of 17 formed identities and 69 of 69 captured ones, in each form.
    - **Measured:** `eeglayoutlab.workflows.design_evaluation` moved to the digest of its file now in design 8, editor 1, head 2, joint 1 and v2 2 (formed) and design 49, head 1, joint 1 (captured). Radius and v1 were equal throughout.
    - **Expected but not measured:** personal and native hold the module by the manifest, but neither capture holds such an identity. The rule's native branch was checked on a synthetic key only.
  - **Review:** one independent agent; nothing high. Fixed: a Chinese and English score label the web app does not use, and docstring line breaks.
  - **For slice 7:**
    - The refusal sits at the request's entry. A plugin model that `plugin_noise` returns would flow unchanged into `field_kernel`, the `brain_background` check, `localization_covariance` and `describe` (`design_evaluation.py:361–460`). Slice 7 adds the dispatch at each of those sites.
    - Search (`local_radius_compute.py:84`) refuses a plugin kind only through `normalize`'s plain message. Slice 7 refuses it by name.
    - `plugin_metrics` takes only the request; slice 8 widens it to build `EvaluatedLayout`.
  - **Smaller:** the `scores` outputs are listed by name, not in `NOMINAL_METRICS` order, since outputs are a mapping. Slice 9 orders them by the scores' own order.

### Slice 5 — discovery, enablement, and identity formed by probes

- **Builds.**
  - **The probe worker.** `workers/extension_probe.py` is the 15th worker, started through `jobs/launch.py` with a time limit; `closures.json` is regenerated.
    - One isolated process per enabled entry.
    - Disabled entries are listed from metadata only and never imported.
    - Entries sharing a group and name are refused, enabled or not.
    - The only `EntryPoint.load()` is in `adapters/extensions/loader.py`.
    - The probe forms the identity (previous section).
  - **Enablement and catalog.** Enablement goes in the data directory, and the catalog in `jobs/extensions.py`. Both are keyed per environment (G10), with stamps of site directories, metadata and enablement.
  - **Command line.**
    - `cli/plugins.py`: `eeglayoutlab plugins [--refresh]`, `enable`, `disable`, and `check` (the kit so far).
    - `serve --no-plugins`.
    - `doctor` reports environments that disagree.
    - `jobs/launch.py` drops an inherited `EEGLAYOUTLAB_EXTENSIONS`.
  - **The route.** `server/routes/extensions.py`: `GET /api/extensions` (`eeglayoutlab-extensions/1`, no paths). OpenAPI and TypeScript types are regenerated.
- **Settles** (0006, "Catalog"): invalidation triggers and `--refresh`. Also settled: the reason codes of discovery.
- **Tests.**
  - `tests/plugins/test_probe.py`:
    - broken, hanging, and outside-tree `eeglayoutlab` imports are refused alone;
    - one process per entry;
    - disabled code never imported (a marker file the module would write);
    - duplicates refused while disabled.
  - `tests/plugins/test_enablement.py`: upgrade, move, reinstall elsewhere, an editable that stays enabled, and two virtual environments over one base interpreter (G10).
  - `tests/plugins/test_catalog.py`.
  - `tests/plugins/test_loading_boundary.py`.
  - `tests/service/test_extensions_route.py`:
    - no path in any byte;
    - serving and computing environments distinct and real (a wheel in one, an editable in the other);
    - `--no-plugins` hides everything;
    - an inherited `EEGLAYOUTLAB_EXTENSIONS` never reaches a worker.
  - `tests/cli/test_plugins_command.py`: exit 2 and reason codes.
  - `tests/test_worker_closure.py`: 15 workers.
- **Holds.** No existing closure changes; rule 1 (launch) shows no change in identities.
- **Result: done on 2026-12-14.**
  - **Built:**
    - `adapters/extensions/loader.py`, the only `EntryPoint.load()`, under a fresh empty `sys.pycache_prefix`.
    - `adapters/extensions/stamps.py`: length-prefixed SHA-256 stamps of the witness and of site directories, held only by the probe's closure.
    - `workers/extension_probe.py`, the 15th worker. Its modes are `identify`, `list`, `resolve`, `load` and `stamp`.
    - The probe runner, enablement and catalog in `jobs/extensions.py`.
    - `cli/plugins.py`: `plugins [--refresh]`, `enable`, `disable` and `check`. Also `serve --no-plugins`, and a plugin section in `doctor`.
    - `server/routes/extensions.py`: `GET /api/extensions` (`eeglayoutlab-extensions/1`), with pydantic response models, in OpenAPI and the TypeScript types.
    - `jobs/launch.py` drops an inherited `EEGLAYOUTLAB_EXTENSIONS`, in three lines.
  - **Settled:**
    - **The environment (G10)** is the real path of `sys.prefix` and the configured executable. The executable is taken as the real path of its directory plus its file name, with links followed only while they stay inside the same prefix. So `bin/python` and `bin/python3` of one venv are one environment, while `.venv` and `.runtime/.../bin/python` stay two. `doctor` warns about enablement under another executable of the same prefix.
    - **Enablement** is `extensions/enabled.json` in the data directory, keyed by version, real metadata path and the source URL of `dir_info` installs. Any of them changing shows `disabled/changed`. Reads and writes are under `fcntl.flock`; probes run outside the lock, and a queued load reads enablement again before it starts. A corrupt file is `enablement_unreadable`, never overwritten.
    - **Reason codes, in order:**
      - refused `duplicate` (enabled or not), `name`, `metadata`;
      - disabled `not_enabled`, `changed`;
      - refused `resolution` (`detail` is slice 3's code), `load`, `origin`, `changed_during_probe`, `declaration` (`detail`, `at`), `timeout`, `probe_failed`.

      An environment that cannot be listed has `error: timeout`, `probe_failed` or `changed_during_probe`.
    - **Invalidation:**
      - A listing is reused while the probe's code, the import path and the site stamp are unchanged. The site stamp covers directory names, the bytes of `.pth`, `.egg-link` and `__editable__*` files, metadata and the real paths of metadata directories.
      - Every `list` and `load` probe returns its own import path and site stamp, taken at its start and at its end. An answer is stored only under those, and only when start, end and the current `identify` agree. Otherwise it is retried once, within at most two loads per entry per reading, then `changed_during_probe`.
      - A load answer is reused only while its own import path, site stamp, listing and witness stamp are unchanged, and while no `missing` name is found.
      - The site stamp also holds the bytes of `sitecustomize` and `usercustomize` on the path, and of every module already imported when the probe starts other than the standard library's and the code tree's.
      - Enablement is read again before every load attempt.
      - A failure is kept only when the probe had already written its preliminary line, after resolving and before importing. That line holds the witness and stamps of what it resolved, and the failure is then kept under them. So a hanging plugin costs one time limit, not one per reading, and fixing its source reloads it. A failure before that line is never kept.
      - The catalog stamp holds the bytes of the host's `eeglayoutlab/plugins`, `options.py` and `jsjson.py`, so a host upgrade reloads.
      - `--refresh` reads everything again.
    - **A stamp certifies only what the probe read.** The probe stamps its witness right after resolving and again at its end. The service keeps an answer only when the two agree and one more `stamp` probe agrees; otherwise it reloads once, then refuses with `changed_during_probe`. Slice 7's key formation follows this pattern.
    - **Bounds:**
      - The answer comes on its own pipe, which a plugin's subprocesses do not inherit.
      - Output is read as it comes, and only its tail is kept.
      - Each probe runs in its own session; its group is killed with a 1 s grace, and nothing waits for a pipe to close.
      - A detached resident child no longer extends the limit: 3.8 s for 3 s.
      - Only regular files are stamped or read (`lstat`, non-blocking open, `fstat`). So a FIFO cannot block the service, at a stamped path or at `enabled.json`, `catalog.json` or the lock.
      - `.pth` files are scanned whole, split at every line boundary that Python 3.11 to 3.13 use.
    - **The route** shows no filesystem path. Every `name`, `distribution`, `version`, `detail` and `at`, refused entries included, becomes `"<withheld>"` when it holds:
      - a path separator;
      - an absolute, `~` or `.` prefix;
      - the home directory;
      - control, format or other non-space whitespace characters;
      - more than 128 characters.
    - **The catalog** (`eeglayoutlab-extensions-catalog/2`) is a cache: every part is validated on read, and anything invalid is recomputed. A kept record needs a witness and a stamp. Duplicate environments in `enabled.json` make it `enablement_unreadable`.
    - **Exit codes:**
      - 2 for `not_installed`, `no_entry_points`, `not_an_entry`, `metadata`, `not_enabled`, `changed`, `enablement_unreadable` and usage errors;
      - 1 when an environment cannot be probed, a check fails, or the data directory is `unwritable`;
      - 0 otherwise.

      `check` loads enabled entries only. For any other entry it prints `NOT CHECKED` and exits 2.
  - **The guarantee, narrowed.** Disabled code is never loaded through entry points. Python's own startup files run in every interpreter of the environment, workers included, and are outside the plugin system. Accordingly:
    - the probe refuses with `origin` an entry whose modules, or a non-runtime dependency's, were already imported when it started;
    - `plugins` and `doctor` warn (`startup_hook`) about any `.pth` import line other than setuptools' editable finders and its exact `distutils-precedence.pth`.
  - **Keys:** captured after the slice in all three forms, against slice 4's capture.
    - 118 of 118 cases, 4 of 4 examples and the prior fit are bit for bit.
    - Texts and formed identities are equal across forms and to slice 4's.
    - `--rule probe` passed for 17 of 17 formed and 69 of 69 captured identities, all equal throughout.
    - `closures.json` gains only `extension_probe`'s entry, and no file an existing closure holds changed after the capture.
  - **Reviews (G7):**
    - **Independent agent:** two high, two medium and five low findings, all reproduced. The highs were a stale load answer after an import-path change, and a detached child that blocked the listing.
    - **Outside model** (GPT-6.3-Astra): five high, five medium and one low. Among the highs were a stamp taken after the probe, startup hooks, lost updates in enablement and unbounded output.
    - All 16 merged items are fixed, each with a test that failed first.
    - **The outside model read the fixes again:** three high, four medium and four low. The highs were a retry that could load after a disable, answers stored under another probe's environment, and startup files edited in place. All 11 are fixed, with 21 tests that failed first.
    - **A failing test in the first gate:** a probe test counted other test processes' temporary directories. Its probes now use a private directory, and four test processes at once pass.
  - **Checked:**
    - `tests/plugins/`, the command and route tests: 672 passed in 189 s.
    - The structure tests and `test_schema_service.py` passed.
    - `check-api-types.mjs` passes.
    - `closure --check` exits 0.
  - **For slice 7:**
    - The worker that runs plugins imports `eeglayoutlab.plugins` at top level, so it enters `code`.
    - The origin check exempts runtime distributions, which identities record only when `fem=True`, so plugins stay on evaluate paths.
  - **Smaller:**
    - Any install into a site directory reloads every entry there.
    - Records under the old executable spellings no longer match. Slice 5 is unreleased, so no user's file is affected.

### Slice 6 — readers of `/3`, on synthetic records

- **Builds** readers for the `/3` format, defined here before anything computes it.
  - **The format and fixtures.** `contracts/api-formats.md` defines `design-evaluation/3` and `design-evaluation-cache/3`: request, `provenance.extensions`, and `extension_metrics` (values, and labels, units and directions in provenance). `contracts/fixtures/plugin-records/` holds synthetic records: a noise plugin, two metrics, and both together.
  - **Python readers.**
    - `jobs/design_result.py` accepts `/3`, checks the stored entries' `code_sha256` and `identity_sha256` again, and keeps its relative-against-absolute check (:417).
    - The library labels plugin noise as localization-only, from the record, and discloses a `changes_power` calibration. Details, comparisons and exports show metric outputs.
    - A record whose plugin is absent or at another version is never a cache hit.
    - Snapshots (`server/workspace_projects.py`), deliveries (`server/delivery.py`) and bundles (`jobs/bundle.py:525`) carry the records.
    - `comparison_group` (`core/decision/eligibility.py:61`) and `webapp/lib/pareto.ts` add the plugin noise's `identity_sha256`.
    - Signal simulation reads `/3` (G9, `reception_forward_provider.py:52`).
  - **Web app readers.**
    - `noiseModelId` and `noiseModelLabel`, and the other readers of `noise_model`, learn `kind: "plugin"` (`scientific-options.mjs:28, :93`).
    - Metric outputs render.
    - The showcase renders with no discovery.
    - `use-decision-controller.ts:346` restores a plugin job as that plugin, or as unavailable, never as `iid`.
  - **No producer yet.** The schemas still refuse plugin requests.
- **Tests.**
  - `tests/service/test_plugin_records.py`:
    - on the fixtures with no plugin installed: listed, opened, compared, exported, cited, carried in a snapshot, a delivery and a bundle, never recomputed;
    - a tampered `identity_sha256` is refused;
    - the editor refuses such parents (`jobs/editor.py:212`).
  - `webapp/scripts/check-extension-records.mjs`: labels, restoration, showcase, comparison groups.
- **Checked.**
  - Slice 0's scratch root (0.4.0's code) refuses each fixture by its schema, never as a broken `/2`.
  - Rule 1 under `--rule readers`, since the provider changes.
  - The browser check (G4).
- **Result: done on 2026-12-14.**
  - **The format,** in `contracts/api-formats.md` ("Plugin records"):
    - **The request** may hold `noise_model: {kind: "plugin", id, options}`, with every declared option present and sorted. `extension_metrics: [{id, options}]` is nonempty, sorted by id, without duplicates, and the last member. Only `action: evaluate` is allowed, with no conductivity scenario, `head_id`, robustness or data prior.
    - **`design-evaluation-cache/3`** has the `/2` members, then `extensions: {"<group>:<name>": entry}` (slice 3's entry).
    - **`design-evaluation/3`:**
      - `provenance.noise_model` is `{kind: "plugin", id, calibration, applies_to: ["localization"]}`.
      - `provenance.extensions` is the last provenance member, `{key: {entry, code_sha256, identity_sha256, declaration, describe}}`. The declaration carries labels, units and directions.
      - `extension_metrics` is `{id: {output: number | null}}`, before `native_qa`.
    - **The library record** gains `extensions` (`{key: {label, identity_sha256, calibration | outputs, options}}`) and `extension_metrics`. **The bundle** gains `reproduction.plugins`. **The comparison group** gains `noise_identity_sha256` after `noise`, in Python and TypeScript.
    - **Fixtures:** `contracts/fixtures/plugin-records/{noise,metrics,both}.json`, written by `tests/service/plugin_records_support.py` (`--write`, `--check`) with the real identity code. They are byte-equal to `JSON.stringify`, and their digests were recomputed independently in Node.
  - **Readers:**
    - **Python:** `jobs/design_result.py` (stored entries' digests checked again; the relative-against-absolute check kept), `jobs/library.py`, `jobs/bundle.py`, `jobs/reception_records.py`, `server/workspace_projects.py` (a noise-plugin record is not simulatable), `core/decision/eligibility.py` and `forward/reception_forward_provider.py`, which accepts `/3` (G9).
    - **The web app:** `lib/extension-records.ts`, `components/extension-record-panel.tsx`, and the readers of `noise_model`, comparisons, Pareto, exports and restoration. A plugin record restores as unavailable, never as `iid`.
  - **Labels.** A plugin noise model is labelled from the stored declaration, in the page's language, with its options in declared order and their units, e.g. 指数相关噪声（插件；相关长度 30 mm，相关比例 0.5；仅定位）. Its id carries the canonical options, `plugin:example.exponential{"length_mm":30,"rho":0.5}`, and so does the Pareto CSV header. Two noise models are the same only when id, canonical options and `identity_sha256` agree. A metrics-only record shows "+ 2 plugin metrics".
  - **Tests:**
    - `tests/service/test_plugin_records.py` covers the fixtures with no plugin installed: listed, opened, compared, exported, carried in a snapshot, a delivery and a bundle, never recomputed. It also checks that a tampered digest is refused, and that the editor refuses such parents.
    - `webapp/scripts/check-extension-records.mjs` has 7 tests.
    - The Python and TypeScript comparison groups agree on 11 malformed shapes too.
  - **Checked:**
    - **0.4.0 refuses every fixture,** never reading one as a broken `/2`. Its code (`git archive 907fb55`) refuses the result by schema (`设计评价结果身份错误`), and its provider reads `/1` and `/2` only. Its library, bundle and lookup refuse earlier, by request format (`不支持的噪声模型`, or the unknown field `extension_metrics`).
    - **Keys:** captured in all three forms against slice 5's capture.
      - 118 of 118 cases, 4 of 4 examples and the prior fit are bit for bit.
      - Texts without identities are equal to slice 4's before.
      - `--rule readers` passed for 17 of 17 formed and 69 of 69 captured identities.
      - **Measured:** `eeglayoutlab.forward.reception_forward_provider` moved in design 8, editor 1, head 2, joint 1 and v2 2 (formed) and design 49, head 1, joint 1 (captured). Radius and v1 were equal. Personal and native are expected by the manifest but not measured, as in slice 4.
      - The provider's change is `DESIGN_RESULT_SCHEMAS` with `/3`, and nothing new is imported. No closure file changed after the capture.
    - **The browser check (G4), in Chrome, in Chinese and English,** on a scratch data directory holding the three fixtures (`serve --no-plugins`). It covered:
      - the library's grouped row and its three conditions;
      - the layout page's plugin panel (labelled by its heading; a null value read as 无值 / "no value");
      - the comparison of the two noise records ("Noise models differ", with no score deltas);
      - the comparison of metrics against both records (plugin metric rows);
      - the coordinate page's alert that a plugin evaluation cannot be restored.
    - Typecheck, lint, `test:i18n` (46), `test:fast` (692 passed, 1 skipped) and the build pass.
    - The push gate passed on the slice before the review's fixes (433 s).
  - **Review:** one independent agent. It found one high: two plugin noise models with different options compared as one noise, so the comparison page showed score deltas between them. It also found seven lows: Python and TypeScript groups differing on malformed rows, a snapshot calling a noise-plugin record simulatable, declared labels unused, `changes_power` missing from Pareto labels, listings merging records, accessibility, and code quality. All are fixed.
  - **Departures:**
    - **The service keeps its own copy of the entry check** (`design_result.py`, `_entry_digests`). The task system may not import a module a worker runs, and the probe runs `adapters/extensions/identity.py`. A seeded random test of 2,006 entries holds the two equal.
    - **The library entry's `extensions` gains `options`** (`{label, unit?, enum_labels?, value}`), so labels can show them.
  - **Left open:**
    - `describe()` and the number of `extension_metrics` are bounded in slices 7 and 8, and the readers check those bounds then.
    - **Found, not changed:** a 64-point coordinate evaluation under a built-in spatial noise model is called simulatable in a project snapshot (`workspace_projects.py`), as before this slice.
    - A `changes_power` label and the showcase are covered by unit tests only, since editing a fixture breaks its digests.

### Slice 7 — noise plugins computed, with the shared selection machinery

- **Builds** group-agnostic machinery, so that metrics and formats reuse it.
  - **Selection** in `jobs/extensions.py`:
    - eligibility (P1: `evaluate` on Ernie; no head, scenario, robustness or prior);
    - enabled, ready, and options checked against the current declaration;
    - the identity re-read at lookup and in `_confirm`;
    - `EEGLAYOUTLAB_EXTENSIONS`;
    - public errors with reason codes, and private messages and tracebacks only in the job's diagnostics.
  - **In the worker** (`adapters/extensions/loader.py`): the checks of the freshness section, and the mapping of failures to 0006 section 7.
  - **Noise on that machinery.**
    - `PluginNoise` joins `NoiseModel`, with a static OpenAPI type. Studies refuse it explicitly, since they share the union.
    - `design-evaluation-cache/3` with `extensions`.
    - The worker constructs the plugin once, calls the reference then the candidate on read-only copies, checks the covariance (finite, symmetric, positive definite after reference removal) and its calibration (`marginal` on every call, `contrast_power` at the reference), and writes `/3` exactly as slice 6 defined it.
    - The command-line flags, and `evaluate_design(noise_model={"kind": "plugin", …})`, all through one canonicalizer.
- **Settles:** the covariance tolerances in V² (measured on `spatial` and `brain_background` at standard64 and K = 8), `describe()` and message limits, and the noise flags and API arguments.
- **Tests.**
  - `tests/plugins/test_selection.py`, parametrized by group (noise here, metric in slice 8):
    - refusals before queuing, for missing, disabled, refused, duplicated or out-of-bounds plugins;
    - enablement revoked after submission;
    - CLI exit 2 and API `ValueError`;
    - the corpus through HTTP, CLI and API gives identical bytes.
  - `tests/test_plugin_noise.py`:
    - field and sensitivity bit for bit those of iid (H1, P2);
    - each section 7 failure leaves no record;
    - `PluginOptionError` gives invalid options;
    - a plugin that draws from `random` and `numpy.random` leaves host results unchanged;
    - calibration checked separately for reference and candidate;
    - a path in `describe()` is refused.
  - `tests/service/test_extension_freshness.py`, against a warm service: between catalog read and lookup, lookup and load, load and publication, it makes a same-size edit with the time restored, plants a stale `.pyc`, adds an imported module, retargets the entry point, and changes a dependency. Each gives a new key or no record, never a hit under the old identity. The API keeps its loaded identity after an edit.
  - `tests/service/test_plugin_key_matrix.py`, a file apart, since `test_key_matrix.py` crosses every kind with every row. Kind `noise`, with these rows:
    - **Equal (key and identity):** path; wheel vs editable of the same bytes; the default omitted vs written.
    - **Request only (key differs, identity equal, request differs at exactly `noise_model.options.<name>`):** an option value.
    - **Identity (allowed path under `extensions["noise_models:<id>"]` only):** module and resource (`code.<…>`), `version`, `entry_point`, and a dependency's version, build or editable byte (`distributions.<dep>`).
    - **Host rows** as the design kind's.
    - **Negative controls** on every built-in kind of `test_key_matrix.py` and on `noise` selecting plugin A: an unselected plugin B absent, installed-disabled, enabled, disabled again, upgraded or removed, and B's dependency changed, each leaves key and identity equal.
    - **Selected and gone:** a selected plugin absent or disabled is refused even with a warm cached record.
  - `tests/test_api.py` and `tests/cli/test_evaluate_plugin.py`.
- **Checked.**
  - Produced records pass slice 6's reader tests, member for member against the fixtures.
  - Rule 1 under `--rule noise`.
  - The fixture plugin installed in the scratch runtime gives one key and equal numbers in all three forms.
- **Result: done on 2026-12-14.**
  - **Selection** (`jobs/extensions.py`, `select`), shared by the service, the command line and the API:
    - It refuses before queuing, with a public reason and its Chinese text. The reasons are `plugins_off`, `host_mismatch`, `unavailable`, `missing`, `duplicate`, `disabled`, `refused`, `bounds` and `options`.
    - Eligibility is P1 together with the declared capabilities: `evaluate` on Ernie, 8 to 64 electrodes, no head, scenario, robustness or prior.
    - The plugin must be enabled and ready, and its options must pass the current declaration.
    - The identity is re-read at lookup and in `_confirm`.
    - The worker receives the selection in `EEGLAYOUTLAB_EXTENSIONS` (`eeglayoutlab-worker-extensions/1`).
    - A queued or finished job whose plugin can no longer be selected shows as failed, with the selection's public error and a note that the record stays in the library. Its view reads the kept catalog and never probes.
  - **The runner** (`adapters/extensions/running.py`, new) is used by the design worker and the Python API alike.
    - Every piece of plugin code runs in one guarded block (`_Loaded.call`): import, declaration, construction, method lookup, call, and the reading and copying of what a call returns. Whatever that code raises is the plugin's failure.
    - Public messages hold host text only. The plugin's own message (at most 2000 characters) and the end of its traceback (the last 8000) go to standard error, which is the job's diagnostics.
    - Each source module of the entry is loaded through a verifying finder and loader (`loader.verified_sources`). The finder reads the witnessed file once, checks its digest and compiles those bytes. A missing, unreadable or edited file is `changed`, even when the plugin catches the `ImportError`.
    - Around plugin code, the process state is saved and restored: `random`, numpy's legacy stream (its bit generator object and state), `seterr` and its call, and the warnings filters.
    - In the worker, the events go to a private copy of descriptor 1, taken before any plugin import. Descriptor 1 and `sys.stdout` then point at standard error, so nothing a plugin prints becomes an event.
    - The failures of 0006 section 7 have the reasons `not_enabled`, `changed`, `origin`, `load`, `invalid_options` (a `PluginOptionError` from construction, `covariance()` or `describe()`), `plugin_failed`, `invalid_covariance`, `calibration` and `invalid_describe`. Each leaves no record.
  - **Noise.**
    - **Schemas and refusals.** `PluginNoise` (`{kind: "plugin", id, options}`) joins `NoiseModel`, with a static OpenAPI type. Studies refuse it explicitly. The local radius search refuses it by name. A plugin model reaches the field kernel, the background check, `localization_covariance` and the description only through the explicit dispatch.
    - **Calls.** The worker constructs the plugin once and calls it on read-only copies, the reference first and then the candidate. It checks each covariance, then writes `design-evaluation-cache/3` and `design-evaluation/3` exactly as slice 6 defined them.
  - **Settled:**
    - **Covariance checks.** `TOLERANCE = 1e-9`, relative to σ². They were measured on the built-ins at standard64 and K = 8:
      - On Ernie, σ² = 1.2034773600621317e-15 V².
      - The `spatial` covariances are exactly symmetric, with every variance exactly σ².
      - The `brain_background` covariance is exactly symmetric, with a reference-free trace of exactly 63σ² at the reference.
      - The smallest reference-free eigenvalues lie between 0.50σ² and 0.98σ².
    - **What the host checks:**
      - The covariance has a real numeric dtype, the declared shape and finite values.
      - **Symmetry:** `max|C − Cᵀ| ≤ 1e-9 σ²`; `(C + Cᵀ)/2` is then used.
      - **Positive definiteness:** a Cholesky factor of the reference-free projection, whose smallest eigenvalue is at least `1e-9 σ²`.
      - **Calibration:** `marginal` is checked on every call (each variance within `1e-9 σ²` of σ²). `contrast_power` is checked at the reference, with a trace within `1e-9 (K−1) σ²` of `(K−1) σ²`. `changes_power` is not checked, and the record says so.
      - K, σ² and `is_reference` are the host's own, taken before the scene is built.
    - **`describe()`**, copied once and then checked:
      - depth 4, counting the object itself, with at most 64 values;
      - keys of 1 to 64 UTF-16 units, and strings of at most 256;
      - no control characters and no path-like text;
      - finite numbers, and integers within 2^53 − 1.
    - **Reference, then candidate.** When the candidate is the standard64 reference itself (`exact_reference`), one call with `is_reference` true serves both. The contract states this as the protocol's meaning of `is_reference`.
    - **Command line and API.**
      - `evaluate --noise-plugin NAME [--noise-options JSON]`: the options are one JSON object, `{}` by default, and the flag excludes `--noise`. A selection refusal, bounds included, exits 2; a worker failure exits 1.
      - `evaluate_design(noise_model={"kind": "plugin", "id": …, "options": {…}})`. A refusal raises `SelectionError`, which is a `ValueError`.
      - The service, the command line and the API share one canonicalizer.
    - **Fixture keys.** The fixtures were rewritten with the identity's new member (below). Their keys are now: noise `c85f4822…`, metrics `8e286a2b…`, both `f565fac7…`. Slice 6's web app checks pass on them (7 of 7).
  - **Tests:**
    - `tests/plugins/test_selection.py`, `tests/test_plugin_noise.py` and `tests/plugins/noise_support.py`: two scratch distributions, `s7-noise` and `s7-extra`, with adversarial plugins.
    - `tests/service/test_extension_freshness.py`, `tests/service/test_plugin_key_matrix.py` and `tests/cli/test_evaluate_plugin.py`.
    - Additions to `tests/test_api.py`, `test_loading_boundary.py`, `test_identity_entry.py`, `test_noise_dispatch.py`, `test_design_evaluation_split.py` and `test_worker_closure.py`.
    - The options corpus gives identical bytes through HTTP, the command line and the API.
    - A declaration gives one digest across `PYTHONHASHSEED` values.
    - Every review fix had a failing test first, run against the code before the fix.
  - **Checked:**
    - **Produced records.** A record produced for a noise plugin has the fixture's members in the fixture's order, and slice 6's readers accept it (`test_a_produced_record_has_the_members_of_the_fixture`).
    - **Closures.** The design worker's closure gains eight modules, going from 40 to 48. They are the `adapters.extensions` package with its `identity`, `installed`, `loader`, `resolver` and `running` modules, `adapters.import_reading`, and `eeglayoutlab.plugins`. No other worker's closure changes, and `workers.closure --check` passes.
    - **Keys (rule 1, `--rule noise`),** captured in all three forms after the last fix, against slice 6's capture:
      - 118 of 118 cases, 4 of 4 examples and the prior fit are bit for bit.
      - The texts without identities equal slice 6's and slice 4's before.
      - 17 of 17 formed and 69 of 69 captured identities followed the rule.
      - **Measured.** The modules that moved, or were added, are the design worker and workflow, `local_radius_compute` (the search's refusal by name), the `adapters.extensions` package with its five modules, `adapters.import_reading` and `eeglayoutlab.plugins`.
        - Formed: design 8, editor 1, head 2, joint 1, radius 2 and v2 2 moved; v1 was equal.
        - Captured: design 49, head 1, joint 1 and radius 18 moved.
        - Personal and native are expected by the manifest but not measured, as in slices 4 and 6.
    - **The fixture plugin in the three forms.** `s7-noise` (`s7.exponential`, `{"rho": 0.4, "length_mm": 25}`) was installed in three APFS clones of the scratch runtime only, then enabled with `plugins enable` in each form's temporary data directory. The scratch root, the bare root over a store clone, and the package with no root each had their own plugin location and interpreter path. No-root used a virtual environment over the third clone, since `.venv` is not written. Two requests were run: a 16-electrode layout, and the standard64 reference, which takes the one-call `is_reference` path.
      - **Keys.** Through the command line and through `DesignJobs`, the three forms gave one key per request (`e52f9b24…` and `da375f80…`) and byte-equal identities. Neither identity holds a path.
      - **Results.** With `elapsed_seconds` masked, results are byte-equal across forms and between the command line and the cache. Each first run started a worker; each second run was a hit.
      - **The reference path.** It made one call (`calls = 1`), and its `localization_relative` is 1. The 16-electrode run made two calls.
    - **The push gate.** It refused the first version for five closure expectations and guard tests, fixed in the review round. After the last fix, it refused once for the layer test (`test_package_layers.py`), which now names the loader's `spec_from_file_location` and `ModuleSpec` and the runner's `importlib` reads. It then passed in 420 s.
  - **Review** (G7): one independent agent and three rounds by Astra.
    - **The agent** found 2 high, 3 medium and 5 low:
      - a second plugin of one distribution refused in one process;
      - the API selecting by other code than the service, with other reasons;
      - out-of-bounds requests exiting 1 from the command line;
      - an options corpus untested across the three entries;
      - and smaller points.
    - **Astra's first round** found 5 high, 4 medium and 2 low:
      - plugin return values converted outside the guard;
      - private text in public messages;
      - calibration read from the plugin's scene;
      - the dtypes and finiteness of covariances;
      - process state left changed;
      - stale bytecode and edited sources between hash and import;
      - a declaration not decided by the hashed code;
      - the API's identity going stale in a long process.
    - **Its second round** found 3 high, 5 medium and 2 low:
      - method lookup outside the guard;
      - stale `sys.modules` entries after a reload;
      - a verifying finder that failed open;
      - restoring a replaced bit generator;
      - serialization depending on the Decimal context and on key order;
      - two plugins of one distribution in disjoint modules;
      - the skew check reading files rather than the imported code;
      - buffered plugin output reaching the event stream;
      - views that probed;
      - stale API documentation.
    - **Its third round** found 3 high and 3 medium. Four are fixed:
      - a failed block left its modules trusted for the API's next call;
      - a missing namespace parent bypassed the verifying finder;
      - an exception that is both a `KeyboardInterrupt` and an `Exception` reached the public stream;
      - numpy's cached Gaussian was not restored.

      What the fix does after a block fails:
      - **An ordinary failure** (the plugin's error, refused options, an invalid covariance, calibration or `describe()`) removes the entry's new modules. It registers the dependencies the block imported, judged by version as after a success, so a corrected call in the same process computes.
      - **`changed`** removes the entry's new modules too. When entry modules were imported before the block, it marks the entry failed for the rest of the process instead, since their state cannot be cleaned.
      - **`origin`** always marks the entry failed for the rest of the process.

      Two are recorded as boundaries under "Left open": the interface digest is read when `jobs.extensions` is imported, and a plugin that calls the API back from another thread waits forever. Slice 7 has no fourth round; the Astra test after slice 13 covers the whole.
    - Each finding was reproduced before it was fixed. One was not: Astra's claim that prepared contexts bypass lookup does not hold, since `DesignJobs.submit` recomputes the context; a test now holds that.
  - **Departures:**
    - **The API re-hashes the witnessed files** (code and resources) at the start of every call and again after it. A change gives `changed` at every call while it lasts, and a new process loads the code as it is then. The plan said an edit after the first import is "neither reloaded nor hashed". Astra showed that a long process would otherwise compute under an identity its files no longer have.
    - **The identity entry gains a sixth member, `declaration_sha256`.** It is the digest of the raw declaration document, as the probe serializes it (`identity.declaration_text`: its own Decimal context, keys in UTF-16 order). The worker and the API compare the loaded class's declaration with it and fail with `changed`. A declaration that cannot be serialized is refused as `declaration`. This goes beyond 0006 section 5's entry. Without it, a declaration read from a file outside the witness could change while the key stays the same.
    - **Three exceptions to "the service imports no module a worker runs"** are named in `SHARED_PACKAGES` (`tests/test_worker_closure.py`), each with its reason, and a test fails once one is no longer needed:
      - `eeglayoutlab`, for its `API_VERSION`;
      - `eeglayoutlab.workers`, for the code-tree check;
      - `eeglayoutlab.plugins`, the public interface both import.
    - **The skew check** guards the last of these. The service reads the digest of its imported `eeglayoutlab.plugins` once, at import. A request that selects a plugin is refused with `host_mismatch` when the code tree's copy differs.
    - **The service, never the worker, holds the selection's public texts.** The worker's reasons (`REASONS`) are its own.
  - **Left open:**
    - **Boundaries,** stated in the runner's docstring:
      - writes to module globals or plugin objects in the same process;
      - extension modules and sourceless `.pyc` files, which bypass the verifying loader;
      - a resource or extension module edited and restored between the two hashings;
      - a caller's thread drawing from `random` or numpy while a plugin runs, which may be rewound;
      - `_NamespacePath._path`, which is CPython-private; if a later Python changes it, the check fails closed (`origin`);
      - the service's interface digest, which is read from the file when `jobs.extensions` is first imported, so an edit between the service's own import of `eeglayoutlab.plugins` and that moment is not seen;
      - a plugin that calls the Python API back from another thread, which waits forever on the API's lock.
    - **The resolver's static `path_change` check** knows the name `sys` only, so `os.sys.meta_path.insert(…)` passes it. At run time the finder order is checked and gives `changed`. The static check stays a name check.
    - **For slice 11,** the kit checks that a declaration's digest does not depend on `PYTHONHASHSEED`.
    - **For slice 8,** `plugin_metrics` widens `Plugins`, and two plugins of one distribution in one process are already covered.

### Slice 8 — metric plugins computed

- **Builds.**
  - `extension_metrics` on slice 7's machinery: sorted by id, no duplicates, absent when empty.
  - `EvaluatedLayout` and `compute()` once, with exactly the declared outputs, each finite or `None`.
  - The result is `/3` as slice 6 defined it.
  - Flags, and `evaluate_design(extension_metrics=[…])`.
  - Pareto is unchanged: `PARETO_OBJECTIVES` (`eligibility.py:30–41`) and `api.rank_results` (P13). (1.0.0 corrected `api.rank_results` and `eeglayoutlab pareto`, which ranked runs under different plugin code together: their condition now names the plugin's identity, as the comparison group does.)
- **Settles:** the metric's seed derivation and the metric flags.
- **Tests.**
  - `tests/plugins/test_selection.py` runs for group `metric`.
  - `tests/test_plugin_metrics.py`:
    - nominal scores unchanged;
    - several metrics, reordered selections and duplicates;
    - noise and metrics mixed;
    - a NaN fails the job;
    - the seed independent of call order and of other metrics.
  - `tests/service/test_plugin_key_matrix.py` gains kinds `metric` and `both`. The request path for options is `extension_metrics[i].options.<name>`. The identity paths are both groups' entries, plus negative controls while another plugin is selected.
- **Checked.** Slice 6's reader tests on produced records, and rule 1 under `--rule metrics`.
- **Result: done on 2026-12-15.**
  - **Selection.** `extension_metrics: [{id, options}]` is selected through slice 7's `jobs.extensions.select`, with the same eligibility, enablement, options and bounds as a noise plugin. The canonical request holds the metrics sorted by id, as its last member. `null` and `[]` select none, so the key is the `/2` one. The OpenAPI type is `PluginMetric` with `maxItems` 8, and the TypeScript types are regenerated.
  - **The runner.** `running.MetricPlugin` constructs each metric once and calls `compute(EvaluatedLayout)` once. The calls come after the nominal scores and after a noise plugin's last call, in id order. Each metric gets its own `EvaluatedLayout` of read-only copies: the candidate's and the reference's coordinates and fields, the sources and weights, the nominal scores, and the noise as `provenance.noise_model` records it. Noise and metric plugins, of one distribution or several, run in one worker process.
  - **Outputs.** `compute` must give exactly the declared outputs, each finite or `None`; anything else fails the job with the new reason `invalid_outputs` (`插件指标返回的输出无效`) and writes no record. Pareto is unchanged: `PARETO_OBJECTIVES` and `rank_results` are untouched, and a test holds that metrics never enter the ranking.
  - **Settled:**
    - **The bound.** At most 8 metrics per request (`PLUGIN_METRICS_LIMIT`, in `schemas/options.py`, `jobs/design_result.py` and the workflow; a test holds them equal). More than 8, or one metric twice, is refused before anything is queued: HTTP 400 (`一次评价最多选择8个插件指标`, `同一个插件指标只能选择一次`), exit status 2, `ValueError`. A stored record's reader holds the same bound.
    - **The seed.** `text = JSON.stringify({"id", "options", "seed"})` with keys sorted (`identity.declaration_text`); the seed is the first 8 bytes of `SHA-256("eeglayoutlab/metric-seed/1" || 0x00 || text)`, big-endian, masked to 2^53 − 1. It depends on the request's seed, the metric's id and its canonical options alone, so not on call order or on the other metrics; `30`, `30.0` and `3e1` give one seed. The formula is in `running.py`'s docstring and `contracts/api-formats.md`.
    - **The flags.** `evaluate --metric NAME` (repeatable) and `--metric-options NAME JSON` (`nargs=2`, at most once per metric named by `--metric`). Misuse exits 2 before anything is written: a name that is no plugin's name, a metric twice, more than 8, options for an unselected metric or given twice, options without `--metric`, options that are not one JSON object. The order of the flags does not matter. `evaluate_design(extension_metrics=[...])` is the API.
    - **Output values.** A Python `int` or `float`, every numpy integer type of C, or `float16`, `float32`, `float64`. Never `longdouble`, whose width is the platform's, nor a boolean. The same numpy rule now holds for a covariance (see Departures).
    - **When the noise is described.** `noise_models.describe(model)` moves before the metrics only when metrics are selected; without them the built-in models' calls keep their order (`tests/test_noise_dispatch.py`, 50 passed).
  - **Tests:**
    - New: `tests/test_plugin_metrics.py` and `tests/plugins/metric_support.py`, a scratch distribution `s8-metrics` with 14 adversarial metrics and a noise model in the same module.
    - Extended: `test_selection.py` (the metrics group, enablement withdrawn after submission, mixed selections, one request byte-equal through HTTP, the command line and the API); `test_plugin_key_matrix.py` (kinds `metric` and `both`, the path `extension_metrics[0].options.margin_mm`, negative controls while another plugin is selected, a plugin gone); `tests/cli/test_evaluate_plugin.py`; `tests/test_api.py`.
    - Rewritten for slice 8: `test_plugin_records.py` (a submission with metrics is now accepted; under `--no-plugins` its reason is `plugins_off`), the metrics hook in `test_noise_dispatch.py`, and the STAYS set of `test_design_evaluation_split.py`.
    - Failing first, on `e992a7b`'s export: `test_plugin_metrics.py` at collection, 15 command-line cases, and the dispatch, API, records and selection cases named above. `test_metrics_never_enter_the_ranking` and `test_design_evaluation_split.py` pass on the old code too; they guard, they are not evidence.
    - After the review fixes: `test_plugin_metrics.py`, `test_plugin_noise.py` and `tests/cli/test_evaluate_plugin.py`, 158 passed.
  - **Checked:**
    - **Produced records** pass slice 6's readers (`validate_design_result` in the metric tests).
    - **Closures.** No module is added to any closure; `workers.closure --check` passes. Two files' digests move: `workflows/design_evaluation.py` and `adapters/extensions/running.py`.
    - **Keys (rule 1, `--rule metrics`),** captured in all three forms after the last fix, against slice 7's capture:
      - 118 of 118 cases, 4 of 4 examples and the prior fit are bit for bit.
      - The texts without identities equal slice 7's and slice 4's before.
      - 17 of 17 formed and 69 of 69 captured identities followed the rule.
      - **Measured.** Formed: design 8, editor 1, head 2, joint 1, v2 2 moved; radius 2 and v1 1 were equal. Captured: design 49, head 1, joint 1 moved; radius 18 were equal. Personal and native are expected by the manifest but not measured, as before.
    - **The push gate** (see the commit).
  - **Review** (one independent agent; slice 8 is not one of G7's Astra slices): no high, 1 medium, 4 low and a nit, all fixed.
    - **M1.** A plugin's own output names reached the public message (`invalid_outputs: /Users/...: not a number or None`), unbounded in length; a name with a lone surrogate made the worker's event stream fail, losing the reason. Now the detail names declared outputs only (host text, checked by the declaration) and counts the others (`2 not declared`, `an output not declared: not finite`). Tests: unit cases with a path, a lone surrogate and a 1 MB name, and two failing plugins (`s8.names_path`, `s8.names_surrogate`) through the service.
    - **L1.** `np.longlong` (not `np.int64` on every platform) was refused while `np.int64` passed, and a `longdouble` array passed on Apple silicon (8 bytes) but not on x86-64 Linux (16). Now `_NUMPY_REALS` is every C integer type with half, single and double, by type code, and `longdouble` is refused everywhere.
    - **L2.** A malformed `--metric` or `--noise-plugin` name (`Spread`, `''`) exited 1 and wrote `request.error.json`. It now exits 2 before anything is written (`cli/run.py`, `_plugin_name`, by `adapters.extensions.options.check_name`).
    - **L3.** `contracts/api-formats.md` now separates the command line's flag message from a request file's `原因 bounds`.
    - **L4.** An always-true float-type assertion in `test_plugin_metrics.py` is removed, with a note on where the conversion is tested.
    - **L5.** With a plugin selected, the service refuses `head_id`, `data_prior`, `conductivity_scenario` or `robustness` given at all, even empty, while the schema's model (the OpenAPI type) accepted an empty one. The model now refuses alike (`model_fields_set`); a test runs both readers on five empty members, with a plain request as control.
  - **Departures:**
    - **The covariance's numpy rule changed with L1.** A slice 7 covariance of `longlong` rows is now read, and one of `longdouble` is now refused on every platform.
    - **The CLI checks a plugin's name** before the request is built (L2), for `--noise-plugin` as well, so slice 7's command line changed too.
  - **Left open:**
    - **For slice 9,** the form must leave out `head_id`, `data_prior`, `conductivity_scenario` and `robustness` when a plugin is selected; an empty one is refused (L5).
    - **For slice 13,** `docs/python-api.md` lacks `extension_metrics` in `evaluate_design`'s signature, and slice 7's plugin form of `noise_model`.

### Slice 9 — the web app's form

- **Builds.**
  - `EvaluationConditions` (`features/conditions/evaluation-conditions.tsx`, `lib/evaluation-conditions.ts:51`) appends ready plugins from `/api/extensions`, where they may be used.
  - `components/extension-options.tsx` runs on slice 2's checks: a number field with range, step and unit; a select; a checkbox; plain-text labels with an English fallback.
  - Metric choice.
  - The noise choice states "localization only".
  - i18n entries.
- **Tests.** `webapp/scripts/check-plugin-conditions.mjs` and `check-i18n.mjs`.
- **Holds.** Built-in presets as before; no TypeScript per plugin; no worker code.
- **Checked.** Rule 7, including the browser check (G4).
- **Result: done on 2026-12-15.**
  - **Built.** No Python and no route changed, so rules 1 and 4 do not apply.
    - `webapp/lib/plugin-conditions.ts` holds the logic as pure functions: which plugins are offered, the request members, the reasons a choice is blocked, the state transitions (`chooseNoise`, `chooseMetric`, `editPluginOption`, `dropStaleOptions`, `setOtherCondition`), restoration of drafts and running jobs, and reading plugins from a `/3` result.
    - `webapp/components/extension-options.tsx` renders a declaration's options: a number field with range, step and unit; a select for an `enum`; a checkbox for a boolean. Each plugin's options form a `fieldset` labelled by the plugin's name.
    - `EvaluationConditions` and the decision controller, run button and result section are wired to them.
    - 57 catalogue entries: the form's texts, and the service's and worker's plugin refusals and failures, so that the English page translates them.
  - **Settled:**
    - **What is offered.** The ready plugins of the interpreter whose role is `evaluation`, re-checked with slice 2's declaration checks, after the built-ins, for "evaluate the current coordinates" only (the coordinate page and `/decision`). Nothing is offered under `--no-plugins`, another interface version, an environment that reports an error, a duplicate name, or a failed or malformed response. Then the form is as before, which a test holds.
    - **"Localization only" is true.** With a plugin selected the workflow sets `kernel = None`. Field reconstruction and amplitude retention stay under independent noise; the covariance enters `localize()` alone.
    - **Exclusion.** A plugin, and a conductivity scenario, robustness or a data prior, exclude each other in both directions, each with its reason shown. What is set can always be cleared, and the grid-shift button is disabled while a plugin is chosen. The request leaves `head_id`, `data_prior`, `conductivity_scenario` and `robustness` out entirely, and `designSubmission` throws if both sides are given.
    - **Labels.** The noise option text names the plugin's id, e.g. "混合相关噪声（插件 s9.blend；仅定位）"; the metric list shows each id. A plugin's own text is plain text in the UI language, else English. On the page it is wrapped in Unicode isolates (`isolateText`, U+2068…U+2069), so no translation touches it and no bidi control in it reorders the host's words. Downloaded files carry it without the isolates (`plainText`).
  - **Tests.**
    - `webapp/scripts/check-plugin-conditions.mjs`: offers, the request, the limit, labels, exclusions, the transitions, restoration, the section-level run button, grid-shift button, result label and `ExtensionRecordPanel`.
    - `check-extension-records.mjs` gains plugin text kept verbatim in labels, and files without isolates (11 kinds of download, both languages).
    - Run against the code before each change: the new tests fail, 6 of 6 on `c12e917`'s web app and 16 of 24 on the rebuilt pre-fix copy.
    - Final: typecheck and lint pass; `test:fast` 711 tests, 710 passed and 1 skipped (as before); `test:i18n` 46 of 46; the build passes; `test_node_test_map.py` 26 passed.
  - **The browser check (G4).** It ran in the built-in browser in Chinese and English, on a scratch root (`scratchpad/s9`): an APFS clone of the QA root's runtime holding `s7-noise`, `s8-metrics` and a form distribution `s9-form` (enum, boolean, integer options, an English-only plugin, a 32–64-electrode plugin), enabled in a temporary data directory. It covered:
    - the plugin noise model and its four kinds of control;
    - metrics with options, the English fallback, and the 32–64 plugin disabled at 16 electrodes;
    - one evaluation with `s9.blend` and two metrics, whose result row and plugin panel are labelled from the result;
    - a reload restoring the choices and options, never `iid`;
    - exclusion in both directions, and the limit of 8;
    - a failing metric's message translated in English, naming no path;
    - the layout at 1024 px after the fix (below).

    "No matching layout evaluation" after a reload is the same with the built-in `iid`: earlier behavior, not this slice's.
  - **Review.** One independent agent found no high, 1 medium and 6 low, plus wording; the browser check found two more. All are fixed:
    - **M1.** `pluginNoiseLabel` (slice 6) passed a plugin's own name and option labels through `translateText`, so "指数 AR 噪声" showed as "指数 最低保留要求 噪声". Plugin text is now isolated.
    - **L1.** While a data prior loaded, a plugin could be chosen and the prior land too. `setOtherCondition` now refuses that write and shows why.
    - **L2.** An option dropped from a plugin's declaration blocked evaluation but was invisible. It is now listed, with "remove these options".
    - **L3.** Accessibility: a `fieldset` per plugin, `aria-describedby` on disabled controls and blocked buttons, and loading shown as `<output>`, not an alert.
    - **L4.** Long plugin text overflowed (now `min-w-0` and `overflow-wrap:anywhere`), and bidi controls could reorder the host's suffix (now isolates).
    - **L5.** "Could not list plugins" was shown as "plugin unavailable". It now has its own reason, `unlisted`, its own text, and a retry that re-reads `/api/extensions`.
    - **L6.** The form's interactions were untested; the transitions are now pure functions with tests.
    - **Wording.** "1 decimal place"; "Plugin metrics"; blocking messages name an option's declared label; `inputMode` numeric for integers, and a minus sign possible where a value may be negative.
    - **B1 (browser).** A plugin's options sat in the narrow cell beside the noise select ("0." at 1024 px, no text at 800 px). They and the metrics now span the card; at 1024 px the controls are 178–190 px wide.
    - **B2 (browser).** Plugins with one label could not be told apart in the dropdown. The option now names the id.
    - **Isolates in files (found while checking the fix).** Downloads now strip them: Pareto CSV, JSON labels and SVG; the decision Markdown; the layout figure SVG and its file name (which also drops U+202A–U+202E); the comparison JSON's notes; hardware sizing CSV, JSON, OpenSCAD and SVG; and the personalized plan's name.
  - **Departures:**
    - **Slice 6's refusal to adopt a running plugin job is lifted.** The health check's running plugin job is now adopted with its choices. If the plugin is unavailable, it is marked so and submission is blocked. A stored plugin record still refuses to restore.
    - **Slice 6's labels are isolated** as above.
    - **The Pareto panel's metric table heading is now "Plugin metrics"** (`exports-catalog.json`).
    - **The SVG figures drop the isolates,** so a U+202E in a plugin's name can reorder the rest of its line there, as before slice 9. The price of keeping a file's text as the plugin wrote it.
  - **Left open:**
    - **Untested:** the comparison JSON's and the figure file name's stripping are in component code, without a test.
    - **The scratch root `scratchpad/s9`** stays for slice 10's browser check and is removed at the end.

### Slice 10 — coordinate format plugins

- **Builds.**
  - **The format worker.** `workers/coordinate_format.py` is the 16th worker. It runs under slice 7's machinery: enablement, freshness, origins and failures.
  - **Transport, as bytes.**
    - The routes take each file as `{name, bytes_base64}` in JSON, within a byte limit. The service has no multipart parser.
    - The command line and the API read bytes from disk.
    - The host hashes the exact bytes, then decodes strict UTF-8, removes a BOM, keeps line endings, and passes `{name, text}`.
  - **Checks.** The host passes `HeadPoints` to the existing units, registration and projection (`layout_files.py`). Writer names (plain unique UTF-8 basenames, within count and byte limits) are checked before anything is written by the command line, returned by the API, or offered for download.
  - **Command line and API.** `design --reader`, `export --writer`, options and overwrite rules (`cli/science.py:166–180`). `read_coordinates` and `export_coordinates` take a plugin by id, in the caller's process.
  - **Routes.** `server/routes/coordinates.py`: `POST /api/coordinates/read` and `/export`, with the session cookie and same-origin, through the evaluation lane's slot, under a short time limit.
  - **Provenance.** The design's `source_metadata` holds the entry, the options, and each file's SHA-256, through design files, submissions, cache hits and bundles.
  - **Pages.** The import page (`features/decision/coordinate-import-fields.tsx`) and the exports (`coordinate-file-exports.tsx`) offer plugin formats by explicit choice.
- **Settles** (0006, "Formats"): time, name and byte limits, overwrite rules, downloads, and the reader and writer flags and API arguments.
- **Tests.**
  - `tests/plugins/test_format_worker.py`: the freshness and origin checks.
  - `tests/service/test_coordinate_routes.py`: cookie, origin, the shared slot, limits, names refused before any side effect.
  - `tests/test_conversion_provenance.py`:
    - CRLF, BOM and non-UTF-8 input;
    - several files;
    - equal canonical requests from a built-in and a plugin reader share one result (P12);
    - repeated hits and bundles keep each submission's `source_metadata`.
  - `tests/cli/test_coordinate_plugins.py`.
  - `webapp/scripts/check-coordinate-plugins.mjs`.
- **Holds.** Built-in readers and writers, `adapters/formats/__init__.py`, and `docs/python-api.md:187–188`.
- **Checked.** Rule 1 under `--rule formats`, with no kind changed; 16 workers; the browser check (G4).
- **Result: done on 2026-12-15.**
  - **Built.**
    - `workers/coordinate_format.py`, the 16th worker (`eeglayoutlab-format-request/1` in, `eeglayoutlab-format-answer/1` on `--answer-fd`), on slice 7's machinery: the payload's plugins re-hashed, the verifying loader, the guard and its failures. `adapters/extensions/formats.py` (`Formats`) checks what a plugin gives (`HeadPoints` of 1–4096 points; 1–16 `TextFile`s). `jobs/formats.py` selects (`select_format`), starts the worker through `jobs/launch.py` and turns its answer into a design (`read_design`) or checked files (`write_files`). `closures.json` has 16 workers; only `coordinate_format` was added, and no other closure changed.
    - `layout_files.py`: `decoded_files` (the bytes), `design_from_points` (the built-in imports' unit, registration and projection, regions and design checks) and `checked_writer_files` (the names). `electrode-coordinate-source/4` in `core/coordinate_source.py`, `schemas/coordinate_source.py` and `webapp/contracts/coordinate-source.mjs`.
    - Command line, API and routes as settled below; OpenAPI and the TypeScript types regenerated (rule 4).
    - The web app: `lib/coordinate-plugins.ts` (the offer, suggestions, checks and bodies, pure), `client/coordinate-formats.ts` (the two posts), `features/decision/coordinate-format-import.tsx` and `coordinate-format-export.tsx` in the import page and the exports; the offer is read from the same `GET /api/extensions` as slice 9's form. 52 catalogue entries.
  - **Settled:**
    - **Time.** One conversion has 30 s in its worker (`jobs.formats.SECONDS`: the worker's start, the plugin's load and its call); choosing the plugin (its probes, each under its own limit) and the host's checks are outside the 30 s. The page waits 45 s. A timeout ends the worker's whole process group.
    - **Input.** 1–16 files of at most 64 KiB; a name not blank, without a directory, at most 200 UTF-16 units, no control character, names distinct. The command line and the API read at most the limit and one byte of each file. The SHA-256 is of the exact bytes; the text is strict UTF-8 with one leading BOM removed and line endings kept. Bodies: 1.5 MiB for a read, 1 MiB for an export.
    - **Points.** The electrode names a reader gives meet the design's name rules before registration, so no plugin name reaches a message unchecked.
    - **Writer input.** Both paths (worker and caller's process) give the writer one form of the design: coordinates as floats with −0.0 as 0.0, regions as integers, names as strings (`Formats.writer_design`), so a writer writes the same bytes through the command line, the route and the API.
    - **Writer names.** 1–16 files of at most 64 KiB of UTF-8; each name a plain basename of at most 255 UTF-8 bytes: not blank, no outer white space, no leading dot, no `/`, `\` or `..`, no C0, DEL or C1 control and no direction mark, embedding, override or isolate (a name is shown as it is saved); distinct under NFC, then upper case, then lower case, so names one case-insensitive file system (APFS) folds together (`ß`/`ss`, `ς`/`σ`, `ﬀ`/`ff` …) are refused. The host (`layout_files.writer_name_key`) and the page (`writerNameKey`) give the same keys. Checked by the host before the command line writes, the API returns or the route answers, and again by the page before it offers a download. A download is the file as the plugin wrote it, under that name; since a name holds no isolate, it is its own `plainText`.
    - **Admission.** A route first chooses the plugin outside the slot, then holds the evaluation lane's execution slot for the worker; a slot not had is `409` at once, never queued, with its reason (computing, paused, another process's install lock, or short of memory), and may come after the choice; `503` before the lanes start. Cookie, compute token and same origin as every `POST` under `/api`. A conversion reserves the evaluation's memory, as the slot takes no figure.
    - **Command line.** `design FILE... --reader NAME [--reader-options JSON]` (not with `--unit`); `export DESIGN --writer NAME [--writer-options JSON] --out-dir DIR` (not with `--format` or `--labels`); `--python` with either, as `evaluate`. Exit 2 for misuse and refusals before the plugin runs, 1 for a failure once it runs, as `evaluate`. Overwrite as the built-in export: the directory is made, files of the same names replaced, others kept; nothing is written before every name is checked.
    - **API.** `read_coordinates(..., reader=None, reader_options=None)` and `export_coordinates(layout, format=None, ..., writer=None, writer_options=None)`, in the caller's process as slice 7's API runs a noise plugin; options without their plugin are a `ValueError`. `docs/python-api.md` gains the signatures (in place) and a paragraph after the example, which names what is raised (including `running.PluginRunError` when a plugin's files changed); lines 187–188 are unchanged.
    - **Diagnostics.** The worker's stderr, cut short, goes to local diagnostics whether or not the worker answered.
    - **`/4`.** The strings `/4` copies from a plugin's identity entry follow the entry's own rules, within 64 Mi UTF-16 units in all, so whatever an entry holds, `/4` accepts. Numbers beyond a double are a `ValueError` in all three checkers.
    - **Pages.** A plugin is chosen explicitly; a suffix only suggests readers (every file must match), with a button each. A choice shows the label (isolated) with the plugin's name, since plugins may share a label. Points read without regions take the region count chosen in the CSV/JSON card, and the plugin card says so. A failed plugin read keeps the current design (built-in imports are as before). A write disables its panel until it ends, and its files are offered only if the layout is unchanged; only the latest file choice is read. Panels appear only when the service lists a ready reader (writer), so the page is otherwise as before.
  - **Tests.** `tests/plugins/test_format_worker.py` 32; `tests/service/test_coordinate_routes.py` 40; `tests/test_conversion_provenance.py` 49 (the page's checks against the host's among them); `tests/cli/test_coordinate_plugins.py` 26; `webapp/scripts/check-coordinate-plugins.mjs` 12 (12 sites in `node_tests.toml`). On `4e16da0`'s code the new Python tests fail (two files cannot import, the other two 51 failed) and the node script cannot import its module. The writer-name hardening was shown failing first (6 cases); each review fix below was shown failing first, except the two coverage tests of L9.
  - **Checked.**
    - Rule 1: the three-form capture `s10` (118/118 cases, 4/4 examples and the prior fit bit for bit; texts with and without identities equal across forms; formed identities equal). `--rule formats` against `s8` passed in all six comparisons: 17/17 formed and 69/69 captured identities equal throughout, no module moved. The texts without identities equal `s8`'s and `s4a`'s. The review fixes changed no module of the fifteen measured workers' closures (only `adapters/extensions/formats.py`, in `coordinate_format`'s), so the capture stands.
    - 16 workers; `closure --check` passes.
    - G4, in the built-in browser, English and Chinese: suggestions by suffix without a choice; `s10.table` read (16 points, two regions, the source shown as `cap16.s10 · s10.table`) and evaluated, the source restored after a reload; the unit option sent and applied; two files; head coordinates in cm registered to Ernie (landmark residual 2.6e-7 mm); an unmatched suffix noted; non-UTF-8 refused when picked; too few electrodes, a raising plugin, bad points, refused options and the 30 s timeout (its worker gone) reported in the page's language without paths; `409` while an evaluation computes; readers-only and writers-only plugins in their lists only; exports (one and two files) and every writer-name refusal without a download; downloads dropped when options or the layout change. Two findings, B1 and B2 below, fixed and rechecked.
    - Rule 7 on the web app: typecheck, lint, `test:fast` (723 passed, 1 skipped), `test:i18n` 46, build. OpenAPI and the TypeScript types regenerated after the fixes (`check-api-types` passes).
  - **Review** (one agent): 0 high, 3 medium, 10 low, wording; with two findings from the browser check. All fixed:
    - M1: writer names compared in lower case missed the folds of a case-insensitive file system, so `export --writer` could overwrite one file with another and exit 0.
    - M2: a writer saw `70` through the worker and `70.0` (and −0.0) through the API.
    - M3: reader electrode names reached a registration message unchecked (direction overrides, newlines, 900 characters).
    - L1: the plugin's choice ran inside the slot, beyond the 30 s. L2: a plugin's traceback was dropped when the worker answered. L3: every `409` said "computing". L4: the API ignored options without their plugin. L5: whole files were read before their size was checked. L6: `10**400` raised `OverflowError` in one checker. L7: `/4` capped an identity entry's strings below the entry's own rules. L8: plugin failures exited 2. L9: tests for the above, the process group and the slot after a timeout. L10: a second write while one ran, and an older file choice winning.
    - B1: the plugin card did not say which region count applies. B2: a failed plugin read, a `409` included, dropped the current design, so an evaluation's result was not shown.
    - Wording in `contracts/api-formats.md` and `docs/python-api.md`.
  - **Departures.** None from the plan; the settled values above are this slice's to settle.
  - **Left open:**
    - The annotation store's 32 KiB file limit bounds a `/4` source with a large identity entry.
    - `/4` records the declaration's SHA-256, not the declaration.
    - `--python` is ignored when a managed runtime exists, as with `evaluate`.
    - A conversion reserves an evaluation's memory (`acquire` takes no figure; `jobs/slot.py` is not this slice's).
    - An identity entry formed in the caller's process is bounded only by the resolver's reading of files, not by the probes' 64 MiB.

### Slice 11 — examples and the conformance kit

- **Builds.**
  - **Examples.** `examples/plugins/` holds three pure-Python setuptools distributions, each with entry points, a README, fixtures, and expected results recorded bit for bit on macOS arm64:
    - the distance-dependent noise model (`marginal`);
    - the nearest-neighbour spacing metric (two outputs);
    - a multi-file landmark format with a writer (a minimal `.bvef`).
  - **The kit, complete.**
    - declaration, range, defaults and canonical form;
    - float64 bytes identical across two fresh processes;
    - reversed call order and repeated scenes on one instance give identical bytes;
    - section 2's checks on standard64 and random layouts;
    - round trips, name rules, malformed input;
    - the resolver's report and the audit hook.
  - `plugins check <distribution>` runs it.
- **Tests.** `tests/plugins/test_kit.py`: the kit fails each fixture that breaks one rule. `tests/plugins/test_examples.py`: each example passes the kit and its expected results, in a scratch environment.
- **Holds.** The examples are not package data, and the conda package is unchanged.
- **Result: done on 2026-12-15.**
  - **Built.**
    - `src/eeglayoutlab/plugins/testing.py`, the kit, complete. A plugin class: `check_declaration`, `check_noise_model`, `check_metric`, `check_format` (with `files` it must read and `malformed` it must refuse). An installed entry: `check_fresh_processes` and `check_distribution`, besides slice 3's `resolver_report`, `check_resolution` and `audit`. Each raises `AssertionError` naming the rule (`declaration`, `values`, `calls`, `names`, `round_trip`, `malformed`; installed: `resolver`, `load`, `audit`, `processes`, `hash_seed`), the option set and the scene. It calls the host's own checks (`running.checked_covariance`, `checked_outputs`, `describe_refusal`, `formats._copy_points`, `_copy_files`, `writer_design`, `layout_files.exportable_layout`, `checked_writer_files`, `decoded_files`, `design_from_points`, `options.check_declaration`, `canonical_options`), imported inside its functions; `eeglayoutlab.plugins` is unchanged. An installed entry is loaded through `running.in_process`, never `loader.load`.
    - `python -m eeglayoutlab.plugins.testing [--answer-fd N] [--seconds S] DISTRIBUTION [GROUP NAME]` runs the whole kit. `check_distribution` starts it in a fresh process of its interpreter, so a plugin's own tests, which import its classes, can call it.
    - `plugins check` runs the kit (`jobs/extensions.check(..., kit=True)`, `KIT_SCRIPT`, `KIT_SECONDS`, given to the kit as `--seconds`), started as the probe is, in the plugin's environment, for each entry that is `ready` and in which the resolver finds nothing. `_run`'s signature is unchanged; the probe and the kit share `_started`, whose errors name the kit when it was the kit that failed. `cli/plugins.py` prints with the kit's `_printable`.
    - `examples/plugins/`: a README, and three distributions with no dependency on `eeglayoutlab`. `distance-noise` (`eeglayoutlab-example-distance-noise`, `example.distance_noise`; options `rho` 0–0.95, `length_mm` 1–200; numpy) and `nearest-spacing` (`example.nearest_spacing`; outputs `nearest_median_mm` `none` and `nearest_min_mm` `max`; option `scope` `layout` or `region`; standard library only). `bvef-format` (`example.bvef`) is a reader and writer of BrainVision-shaped XML with `Electrode` elements (Cartesian X, Y, Z, `Unit`, optional `Region`, the name exactly as written) and `Fiducial` elements `Nasion`, `LPA`, `RPA`, in the electrode file or in a file of their own; it gives a head frame. The writer writes Ernie's native frame and Ernie's fiducials (options `unit`, `fiducials` `separate` or `inline`), and refuses a name XML 1.0 cannot hold. Each example has an MIT `LICENSE`, which its wheel carries. Each example has `tests/fixtures/`, `tests/expected.json`, and `tests/test_<name>.py`, which runs the kit (the class and `check_distribution`) and compares the expected results.
  - **Settled:**
    - **Scenes**, identical on every platform and numpy:
      - Integers from splitmix64; a double is `(x >> 11) · 2⁻⁵³`.
      - standard64 is `golden.standard64` of the package's `ernie-mni-mapping.json`.
      - Random layouts (K, seed, regions): (8, 1, 2), (16, 2, 2), (37, 3, 3), (64, 4, 4). Each is a Fisher–Yates draw from standard64, each coordinate moved by up to ±2 mm, with balanced regions.
      - 48 dictionary and 12 generation sources (seed 5), uniform in a 60 mm ball 20 mm below the centroid of standard64. Field 1/(4π·0.33·r) V/(A·m), weights in [0.5, 1.5), moment 1e-8 A·m, σ² = 0.01 · moment² · mean squared reference field (`math.fsum`).
      - A noise model gets the reference's own scene and each layout's; a metric gets standard64 and each random layout, with synthetic nominal scores (random-37 with the nullable scores `None`), `noise_model` alternating between `iid_equal_variance` and a plugin mapping, and the seed `running.metric_seed(42, name, options)`. Both get only the layouts within their declared `electrodes`.
      - A writer gets four designs: 64 named, 16 named, 8 unnamed, 37 named, each as the host's export gives it (`exportable_layout`, then `writer_design`).
    - **Option sets.** The defaults, then each option alone at its bounds (minimum and maximum, an enum's first and last, a boolean's two), each canonical once. A plugin may refuse a set at a bound with `PluginOptionError`. Refusing its defaults fails `declaration`; refusing the options a caller gives (`options`) fails `values`.
    - **Calls.** A second instance makes the calls in reverse order, then the first instance repeats them. Both must give the first bytes. Where the first call succeeded, a second instance that cannot be built, or a reversed or repeated call that raises or gives what the host refuses, fails `calls` too, naming the step; a format's writes and reads each get a second instance.
    - **Bytes compared.**
      - Covariances: float64 LE. Metric outputs: float64 LE in declared order (`None` marked).
      - Points: names, unit, frame, float64 coordinates and landmarks, int64 regions. Files: names and UTF-8 texts.
      - `describe()` is checked, not compared.
    - **Round trips.** Names in order, and each coordinate within 0.01 mm of the design (Ernie's frame), or each pairwise distance within 0.02 mm (head frame).
    - **What a reader reads** is taken as the host takes a plugin's read (slice 10), in the same order: the input files as `layout_files.decoded_files` decodes them, `formats._copy_points`, then `layout_files.design_from_points` (8 to 64 points, the names' rules before a head frame's registration, the regions, the design's checks). Points without regions get one region (`_REGION_COUNT`), a count the host takes for 8 to 64 points. Given files the host refuses as input are misuse (`ValueError`); a refusal of what is read from given files fails `values`, of what is read back of what was written `round_trip`. The fresh processes leave the import out, since it gives no value of the plugin's.
    - **Malformed input.** An empty file, a line of text, and control characters, named with the first suffix, plus any given. Refused when the host refuses the files as input, the reader raises an `Exception`, or the host refuses what it reads. A `SystemExit` or another `BaseException` is no refusal (`malformed`).
    - **Fresh processes.**
      - Three, one per `PYTHONHASHSEED` (0, 1, 2), one after another. Each imports the kit's own `eeglayoutlab` alone from its directory (`_IMPORT`, as `jobs.launch.LOADER` does), so a checkout, an installed package and a computing interpreter without `eeglayoutlab` work alike; each checks that it did. `check_distribution` starts the kit's process the same way.
      - Each process's values digest must equal the others' and the kit's own process's, and so must its declaration digest; a difference names the kit process's hash seed.
      - Each runs in a session of its own, its output in temporary files. However it ends, its process group is ended: `SIGTERM`, then `SIGKILL` after 2 s. The kit's process ends its fresh processes' groups on `SIGTERM`; when its starter is gone (`plugins check` ends it with `SIGKILL`), it and each fresh process notice within 0.5 s and end their own groups.
      - Time: a fresh process gets at most 300 s (`_PROCESS_SECONDS`) and no more than what is left of the run's `--seconds`, less a reserve of 30 s for the answer (`_RESERVE_SECONDS`). One not started for want of time fails `processes` and `hash_seed` with that reason, so the verdict comes before the starter's limit.
      - `plugins check` gives an entry 1200 s (`KIT_SECONDS`: the kit's own run, 3 × 300 s and the reserve); `check_distribution` gives a distribution 1800 s (`_DISTRIBUTION_SECONDS`). Both pass it as `--seconds` and wait that long.
    - **The audit** covers the plugin's calls (its declaration read, construction and methods), after the host's checks have been warmed; the host's verifying loader covers its import.
    - **Report and exit.**
      - `plugins check` prints, under each loaded entry, `  kit <check>: ok: …` or `  kit <check>: FAIL: …`, further lines indented, escaped as the rest. Then `PASS` or `FAIL`.
      - Exit 0 when all pass, 1 when a check fails or the kit gives no answer, 2 as before (misuse, not enabled).
      - The module's answer is `eeglayoutlab-plugin-kit/1`: `{entries: [{group, name, distribution, version, checks: [{check, passed, message}]}]}`, with `error` when there is none. It exits 0 only when it printed every check and all passed, 1 when one fails or the kit stopped, 2 for misuse (no such entry).
      - Whatever a plugin's call raises (`SystemExit`, `GeneratorExit` included) fails the rule checked; a genuine `KeyboardInterrupt` passes through (`running._interrupt`).
      - Text: a child's output is decoded with `backslashreplace`; the module's report, its errors and `check_distribution`'s message are escaped as `plugins check` escapes (`_printable`, one function); the module's streams write with `backslashreplace`.
    - **Expected results** are in each example's `tests/expected.json` (`eeglayoutlab-plugin-example-expected/1`, `recorded_on` darwin-arm64, Python 3.11.14, numpy 2.3.0). Regenerate with `python tests/test_<name>.py --record` from the example's directory.
      - Covariances store a SHA-256 plus sum, trace and first row. Metric outputs are stored as values. Formats store the points read and the SHA-256 of the files written.
      - Comparison: bit for bit where platform and numpy match the record. Elsewhere, the noise model's sum, trace and each first-row element within a relative 1e-12 of its own value, plus 1e-300 of the trace (`|got − want| ≤ 1e-12·|want| + 1e-300·|trace|`): `numpy.exp` may differ in the last bit, and an element too small to be a normal double has no relative precision. The metric's outputs each within a relative 1e-12 (its `math.sqrt` should not differ). The format is exact everywhere: floats are read from text and written with `repr`.
    - **Licence:** the examples are MIT (the user's decision, 2026-12-15); the package stays GPL-3.0-only. Each example has a `LICENSE` (`license = "MIT"`, `license-files`), and `examples/plugins/README.md` and the root README say so.
      - The Linux job (G6, slice 12) compares within the tolerance unless a Linux record is added.
  - **Tests.**
    - `tests/plugins/test_kit.py` 60: the well-behaved noise model, metric and two formats pass; each other fixture breaks exactly one rule and fails only that one (checked by `_fails_only`, in this process too). The rules covered are declaration (range, host check, defaults, changed after running, a `SystemExit` construction), values (7 noise, 4 metric, contrast power, `describe()` path, points, files, given files, refused options given, a `SystemExit`, an exception without text), calls (3 that differ, 5 that fail: reversed, second instance, repeated, for each group), names, round trip (3, one the host refuses), malformed (corpus, given, a `SystemExit`), what a reader reads (names alike up to case, blank names, coincident landmarks, and eight same-named points from malformed input counted as refused), a genuine `KeyboardInterrupt` passing through, and, installed in a scratch environment, resolver (`exec`), load (an import that raises), declaration refused at load, audit (`os.putenv`), processes (`hash()`; the kit's own process against the fresh ones), hash seed (a set's order; the kit's own process under `PYTHONHASHSEED` 7) and values through the command (`inf`; `sys.exit(0)`). Also the module form and its answer, `plugins check` exit 0 and 1, the time limits (a fresh process past its time, the kit past the whole time, `kit_error` for a kit that exits or runs past `KIT_SECONDS`, a fresh process whose kit is killed, nothing left running), escaped output under a strict UTF-8 stream and in UTF-8 mode, a fresh process that imported another `eeglayoutlab`, and a service whose `eeglayoutlab` is an installed package with a computing interpreter that has none.
    - `tests/plugins/test_examples.py` 6: layout and imports. Wheels built offline, each holding only its package (its `LICENSE` in its `.dist-info`). Each passes `check_distribution` and `plugins check`. Each example's own tests pass in the scratch environment (4, 4 and 10 tests). The examples are not package data: not in `resources.NAMES`, not in the package's resources, not a fifth example of the command or the regression baseline, and absent from the sdist and wheel built from a copy of the checkout.
    - Changed: `tests/plugins/test_public_module.py` (the kit's `__all__`), `tests/cli/test_plugins_command.py` (its plugin computes, and the kit's lines are shown), `tests/cli/test_package_layers.py` (the kit's functions may import `layout_files`), `tests/test_worker_closure.py` (the scripts-of-the-root test skips `examples/plugins/`, whose tests use the kit).
    - On `b2ad170`'s code the new and changed tests give 34 failed and 10 errors: the kit's functions are missing, the examples are absent, and `plugins check` prints no kit lines. The no-package-data test also failed there, from a bug of its own (setuptools' `build_meta` rewrites `sys.argv`), fixed since; it is a guard that holds before and after.
    - On the slice as first built (before the review's fixes), the review's new tests give 26 failures: 15 in this process and 8 in scratch environments in `test_kit.py`, 2 in `bvef-format`'s tests and 1 in `distance-noise`'s. The tests of the kit's values against the fresh processes', of a declaration refused at load and of the `plugins check` lines for `sys.exit(0)` pass there too: the first two held already, and `plugins check --root <checkout>` starts the kit from the checkout's sources.
  - **Checked.**
    - `tests/plugins` (all files but the resolver's two, run apart), `tests/cli/test_plugins_command.py`, `test_evaluate_plugin.py` and `test_coordinate_plugins.py`: 824 passed. `test_resolver.py`, `test_resolver_changes.py` and `tests/service/test_extensions_route.py`: 46 passed.
    - `test_worker_closure.py`, `test_package_layers.py`, `test_science_import.py`, `test_resources.py`, the four tests that walk `examples` for old names, `test_internal_types.py`, `tests/cli/test_examples.py`, `test_quickstart_and_setup.py` and `test_third_party_licenses_and_recipe.py`: 102 passed. `eeglayoutlab examples` and `quickstart` are unchanged, still four examples.
    - `closure --check` passes; no module of a worker's closure changed (16 workers).
    - After the review's fixes: `test_kit.py` 60 passed, `test_examples.py` 6, `test_plugins_command.py` 18, `test_public_module.py` 117, `test_package_layers.py` 14, `test_worker_closure.py` 33, `test_resolver.py` 27, `tests/service/test_extensions_route.py` 7, and the four tests that walk `examples` with `test_resources.py` 22. `closure --check` passes.
    - `plugins check eeglayoutlab-example-bvef` in a scratch environment lists the resolver's report, then 11 `kit` lines, all `ok`, and `PASS`, in about 10 s (the host's import of each point set read included).
    - No change to `webapp/`, `packaging/` or `eeglayoutlab.plugins`.
  - **Departures.** The kit compares three fresh processes, not two (two hash seeds besides 0). `check_distribution` runs in a fresh process rather than in the caller's.
    - From the review: the fresh processes and `check_distribution`'s kit process run `-c` code that imports `eeglayoutlab` from a directory, not `-m`. The module has `--seconds`. `cli/plugins.py` takes `_printable` from the kit. The kit takes a reader's points through `layout_files.design_from_points`, so the test fixture `HeadTable` now gives Ernie's landmarks turned with its points (its old landmarks put points more than 10 mm off the scalp, which the host refuses). The fresh processes leave that import out. `bvef-format`'s fiducials became `Fiducial` elements.
  - **Left open:**
    - The real-data run of the examples against expected results (`data.yml`, slice 12). Expected results here are synthetic fixtures only.
    - `bvef-format` reads only its own Cartesian subset. BrainVision's spherical `.bvef` is refused, and CapTrak `.bvct` is not read.
    - A plugin whose declaration the host refuses fails `check_distribution` at `declaration` without the code and place; `check_declaration` on its class gives them.
    - The kit's own run of the plugin in its process has no limit of its own. A plugin that hangs there is ended by the starter's limit (`KIT_SECONDS`, `_DISTRIBUTION_SECONDS`) with no verdict; `plugins check` then says the kit gave no answer, with the reason `timeout`.
    - Under `plugins check`, a format that reads but does not write is checked only on malformed input, since the kit has no valid files of that format; its own tests pass `files` to `check_format`.
  - **Review.** One independent review. Each finding was reproduced on the slice as built; where a test can show it, the test was written first and failed there (W1 and U1 are wording, and some of L6's tests cover what already held). Then:
    - M1: fresh processes and `check_distribution`'s kit process import the kit's own `eeglayoutlab` from its directory (`_IMPORT`), so a service installed as a package with a computing interpreter that has none passes `plugins check` and `check_distribution`.
    - M2: a reader's points go through the host's `decoded_files` and `design_from_points`, one region where none is given. Names alike up to case, blank names and coincident landmarks fail; a reader that reads anything as eight same-named points refuses the malformed inputs.
    - M3: where the call in order succeeded, a failure of a reversed or repeated call, or of a second instance, fails `calls`, naming the step, for each group.
    - M4: a plugin's `SystemExit` or another `BaseException` fails the rule checked; a genuine `KeyboardInterrupt` passes through. The module exits 0 only after it printed that every check passed.
    - L1: the fresh processes' declaration digest is compared with the kit process's too.
    - L2: each child runs in a session of its own and its group is ended on a timeout, on its exit, on `SIGTERM` and when its starter is gone. The budgets add up (`KIT_SECONDS` 1200 = the run, 3 × 300 and 30), so the verdict names `processes` before the starter's limit.
    - L3: refused options a caller gives fail `values`; only the kit's sets at the bounds may be refused.
    - L4: output is decoded with `backslashreplace`, and the module's report, its errors and `check_distribution`'s message are escaped with the command's `_printable` (one function). An exception whose text raises is named.
    - L5: `bvef-format` reads fiducials from `Fiducial` elements and names exactly, so `LPA`, `nasion` and ` F7 ` read back; the writer refuses a name XML 1.0 cannot hold. `expected.json` re-recorded with `python tests/test_bvef.py --record`: the SHA-256 of the three written files that hold fiducials changed, the reads did not.
    - L6: the in-process fixtures fail only their rule. Tests added for `kit_error` (an exit, a timeout), the kit's values against the fresh processes', `_child` finding another `eeglayoutlab`, a declaration refused at load, and the `BaseException` branch.
    - W1: the plugins README says an offline install needs setuptools 77 or later in that interpreter and `--no-build-isolation --no-index`.
    - W2: `distance-noise` compares each number within a relative 1e-12 of its own value plus 1e-300 of the trace; the old rule let the smallest first-row element move by 7%. The READMEs say so.
    - W3: `_started`'s errors name the kit; a format's `values` line names its 4 designs, and a format that does not write says it writes no file names.
    - U1 (the user's decision): the examples are MIT, each with a `LICENSE` (`license = "MIT"`, `license-files`); both READMEs say so.

### Slice 12 — CI end to end

- **Builds.**
  - **`checks.yml`.** The plugin tests that need no data run in the existing Python job, on written fixture distributions and real installs in scratch environments, with no data or runtime; those that compute on the real bank run in the data tier (corrected after the review: no plugin test uses the stand-in worker). The web bundle is built with and without the examples, and the two are compared byte for byte. An install failure fails the job; it never skips.
  - **`package.yml`.**
    - A job builds the three wheels (`pip wheel --no-deps`) and uploads them.
    - `verify-installed` downloads them after the checkout is removed and adds `pip` to its environment explicitly.
    - It installs them with `--no-index --no-deps` and runs `plugins enable`, `plugins check`, and one evaluation per group through the command line, the API and the service.
  - **`data.yml`.** The plugin tests that compute on the real bank run there, where a missing bank fails them (added after the review). The examples, installed in the data tier's environment, run on real data against their expected results (`data_bundle`).
  - **`browser.yml`.** The examples are installed and enabled in the computing environment before the writable precompute. `build-browser-fixtures.mjs` adds a noise evaluation, a metric evaluation and a conversion. Chrome then opens them under `--cache-only`.
- **Checked.** One manual run of every tier covering the three groups, recorded here (G11).
- **How slice 12 is done** (rule 8, written before the code):
  - **One script.** `scripts/plugin_examples.py` does each tier's work, so the YAML only calls it and the same commands run locally. It is standard library only and imports nothing of `eeglayoutlab`: it runs commands. So `verify-installed` runs a copy of it, kept before the checkout is removed, under the installed environment's interpreter. Subcommands:
    - `wheels OUT [--offline]`: the three wheels, `pip wheel --no-deps` from copies of the examples (`--offline` adds `--no-index --no-build-isolation`), each holding its package alone.
    - `install --python PYTHON --wheels DIR [--enable --root ROOT [--default-data-dir]]`: `pip --python PYTHON install --no-index --no-deps`, with the pip of the interpreter running the script, so a computing environment needs no pip of its own; each distribution is then read back there at 0.1.0 and, from a checkout, as its source in `examples/plugins` (`stale`). `--enable` then runs `plugins enable` for each with that interpreter (the browser tier), in the data directory `EEGLAYOUTLAB_DATA_DIR` names, or in the default one with `--default-data-dir`; with neither it refuses.
    - `bundle`: builds the web bundle (`npm run build`, `webapp/dist/client`) with none of the examples installed or enabled, installs and enables them in a scratch environment made from that interpreter (which sees its packages; the interpreter is left as it was), builds again with the scratch environment's interpreter first on `PATH` and its data directory, and compares the two trees, every file's name and bytes.
    - `installed`: in the installed environment, installs the wheels, `plugins enable` and `plugins check` each (exit 0, `PASS`), then the three groups through the command line, the Python API and a `serve` process.
    - `run`: the same three groups on a scientific root (`--root`, `--python`), for the data tier, with `--record` to write the expected results. It first refuses examples installed there that are not their source.
  - **The three groups on each surface.** A 16-electrode design by 10-20 name in two regions, built by `eeglayoutlab design` from a list of names, as example 1 builds standard64: real data (Ernie's cap positions), and no file of the checkout. Then a noise evaluation (`example.distance_noise`), a metric evaluation (`example.nearest_spacing`), and a conversion: the design written with `example.bvef` and read back. With a checkout, the bvef example's own fixture files (a head frame in cm) are read too, which registers them to Ernie's scalp. The three surfaces must give the same results, and the service's evaluations must be computed, not cache hits.
  - **Fast tier.** `checks.yml`'s Python job runs the plugin tests that need no data, as before; those on the real bank (`REAL_BANK`) skip there and run in the data tier. Scratch installs already fail rather than skip. With `EEG_REQUIRE_SCHEMA_PARITY=1`, already set there, the plugin tests that skipped for a missing tool now fail, as `test_builtin_descriptors.py` does: the service extra in `test_extensions_route.py`. Node in `test_conversion_provenance.py` already fails there (`schema_parity_support`); a test holds both. After the tests, `bundle` runs in the same job, and in the push gate after its checks.
  - **Installed form.** `package.yml` gains a job `example-wheels` (`wheels`, uploaded as `plugin-example-wheels`). `verify-installed` needs it, keeps the script before removing the checkout, creates its environment with `eeglayoutlab pip`, and after the examples runs `installed` with the data store as data directory.
  - **Data tier.** Every test on the real bank takes `tests/plugins/noise_support.REAL_BANK`: `data_bundle` and `real_bank`, skipped without the bank. The general `data_bundle` step leaves out `real_bank`; after the reproducible examples, and before the example plugins are installed (the tests' scratch environments see the table environment's packages), a virtual environment over the table environment with the dev and service extras runs `-m 'data_bundle and real_bank and not native_runtime'` with `EEG_REQUIRE_REAL_BANK=1`, where a missing bank fails them, and `EEG_REQUIRE_SCHEMA_PARITY=1`. After its existing steps, `data.yml` builds the wheels, installs them into the table environment, and runs `tests/plugins/test_examples_real_data.py` (`data_bundle`) with `EEG_PLUGIN_EXAMPLES_PYTHON` naming that interpreter. Without the variable the test skips: the general `data_bundle` step runs before the install. The test enables the examples in its own data directory, runs `run`, and compares with each example's `tests/expected-real-data.json` (`eeglayoutlab-plugin-example-real-data/1`, `recorded_on` darwin-arm64), beside its `tests/expected.json`.
    - Comparison: slice 11's rules for what a plugin gives: the metric's outputs bit for bit where platform and numpy match the record, elsewhere within a relative 1e-12; files written exact. The host's numbers computed with them (scores, points read) within 1e-6 everywhere, the rule of `examples/expected.json`. The ubuntu job compares within these unless a Linux record is added (G6).
  - **Browser tier.** `browser.yml` installs the examples into the computing interpreter and enables them before the writable precompute. `build-browser-fixtures.mjs --plugins` requires the three `ready` in `/api/extensions`, reads the bvef example's fixture files (`/api/coordinates/read`), writes the design back (`/export`), and evaluates the converted design with the noise model and with the metric; `fixtures.env` names them. Under `serve --cache-only`, `check-plugins-browser.mjs` opens the coordinate page in Chrome: the three plugins offered, the converted design imported with its source (`… · example.bvef`), and the two evaluations submitted from the form, answered from the cache, with their plugin panel. The request bodies come from `helpers/plugin-fixtures.mjs`, which `check-plugin-fixtures.mjs` (node:test) holds to the page's own `designSubmission`.
  - **Checked here:** each script locally, on scratch environments and a scratch root in the scratchpad. The CI runs need the push and the seeded cache, and are the maintainer's (G11).
- **Result: done on 2026-12-15,** locally; the run of every tier on GitHub waits for the maintainer's push and G11.
  - **Built.**
    - `scripts/plugin_examples.py`, standard library only: `wheels`, `install` (`--enable --root`, `--default-data-dir`), `bundle`, `installed`, `run` (`--record`). Each command it runs is printed; it ends with `PASS`, or `FAIL: …` and exit 1. Every subcommand but `wheels` and `install` refuses to run without `EEGLAYOUTLAB_DATA_DIR`; `install --enable` refuses without it unless `--default-data-dir` is given, and with both. `bundle` refuses an interpreter that already holds an example, and installs the examples into a scratch environment made from it (`scratch_environment`), never into it. `install` (from a checkout) and `run` refuse examples installed that are not their source (`stale`: version, each file of the package by SHA-256, entry points). `compare` names a recorded field the run did not give, and one it gave that is not recorded.
    - `checks.yml`: the step `bundle --python python` after the Python tests, with a data directory under `runner.temp`. `package.yml`: the job `example-wheels` (the dev extra's `setuptools==84.0.0`, then `wheels --offline`; artifact `plugin-example-wheels`, `if-no-files-found: error`); `verify-installed` needs it, copies the script before `rm -rf checkout-meta`, creates its environment with `eeglayoutlab pip`, and ends with `installed` on the data store. `data.yml`: the general step selects `data_bundle and not native_runtime and not real_bank`; a step after the reproducible examples makes `$RUNNER_TEMP/plugin-tests` (`venv --system-site-packages` over the table environment, `pip install -e '.[dev,service]'`) and runs `-m 'data_bundle and real_bank and not native_runtime'` there with `EEG_REQUIRE_REAL_BANK=1` and `EEG_REQUIRE_SCHEMA_PARITY=1`; the macOS table environment gains `pytest=9.0.2`; a last step, `wheels --offline`, `install` into the table environment, then `tests/plugins/test_examples_real_data.py -m data_bundle` under the host interpreter. `browser.yml`: `wheels --offline` and `install --enable --root --default-data-dir` before Chrome is resolved, the builder with `--plugins`, and `check-plugins-browser.mjs --cache-only` after `check-coordinate-review-browser.mjs`.
    - `tests/plugins/test_examples_real_data.py` (`data_bundle`; skipped without `EEG_PLUGIN_EXAMPLES_PYTHON`; the examples installed must be their source), and each example's `tests/expected-real-data.json`.
    - `tests/plugins/noise_support.REAL_BANK`, the one gate on the real bank: the marks `data_bundle` and `real_bank` (registered in `tests/conftest.py`) and the skip without the bank; under `EEG_REQUIRE_REAL_BANK=1` a missing bank raises at import. `test_api.py` takes it from there (its own copy, without the marks, removed), and `test_plugin_noise.py`'s inline skip on the bank became it. 259 tests in 11 files carry it.
    - `.githooks/push_gate.py`: after its checks pass, `compare_bundle` runs `bundle` with the gate's interpreter, a data directory and `TMPDIR` under `.push-gate/tmp`, removed after. Where uv makes the gate's environment (without pip), `ensurepip` adds the base interpreter's pip; the environment's stamp changed, so one made before is made again.
    - `webapp/scripts/helpers/plugin-fixtures.mjs` (the request bodies), `check-plugin-fixtures.mjs` (node:test, so in `test:fast`), `check-plugins-browser.mjs` (a browser script in `tests/service/node_tests.toml`), item 7 of `build-browser-fixtures.mjs`. `next.config.ts` takes the build ID from `EEG_WEB_BUILD_ID` (unset: vinext's random one, as before). The helper's refusal names the data directory: `EEGLAYOUTLAB_DATA_DIR=<its data directory> python scripts/plugin_examples.py install … --enable`.
    - `tests/service/test_extensions_route.py` raises at import under `EEG_REQUIRE_SCHEMA_PARITY=1` without the service extra or httpx.
    - `examples/plugins/README.md` (In CI), each example's README, `scripts/README.md` (15 scripts).
  - **Settled.**
    - **The design** is 16 electrodes by 10-20 name at Ernie's cap positions: Fp1 F7 F3 T7 C3 P7 P3 O1 in region 0, Fp2 F8 F4 T8 C4 P8 P4 O2 in region 1 (`xyz_mm_sha256` `732f8b09…`).
    - **Cases.** `distance-noise`: `defaults` (`rho` 0.5, `length_mm` 40), its nominal scores. `nearest-spacing`: `scope region` under independent noise, `nearest_median_mm` 56.53375204693074 and `nearest_min_mm` 55.469190191549615, with the scores. `bvef-format`: the files written with the defaults (two) and with `unit cm, fiducials inline` (one) by SHA-256, the points read back from each, and the points read from `cap16.bvef` with its fiducials, registered onto Ernie.
    - **Records:** `eeglayoutlab-plugin-example-real-data/1`, `recorded_on` darwin-arm64, Python 3.11.14, numpy 2.3.0, beside each `tests/expected.json`.
    - **Comparison:** the design, requests, names and files exact everywhere. The metric's outputs bit for bit where platform and numpy match the record, else within a relative 1e-12. The host's numbers (scores, points read) within 1e-6 everywhere.
    - **Surfaces:** the command line, the Python interface and the service must give the same `schema`, `status`, `request`, `forward_mode`, `nominal`, `evaluated_xyz_mm`, `extension_metrics` and `provenance.extensions`, the same files and the same points. The service's two evaluations must be computed (`cached` false), and `/api/extensions` must list the three `ready`.
    - **Bundle:** `EEG_WEB_BUILD_ID` = `NEXT_DEPLOYMENT_ID` = `plugin-examples-check`, the interpreter's directory first on `PATH` (for the second build, the scratch environment's); every file of `webapp/dist/client` by name and SHA-256 (457 files here); links refused.
  - **Tests.**
    - `tests/plugins/test_ci_tiers.py` 16: each workflow's steps and their order. The wheels each hold their package alone. An install into an interpreter without pip. The refusals (an example present, no data directory). The tree digest and its differences. The build IDs. The plain build after the comparison, also after a failure. The comparison rules. A plugin test missing its tool: skipped without `EEG_REQUIRE_SCHEMA_PARITY`, failed with it (the extensions route; two Node tests of `test_conversion_provenance.py`).
    - `test_examples_real_data.py` 1; `check-plugin-fixtures.mjs` 3. Changed: `test_third_party_licenses_and_recipe.py` (package jobs), `node_tests.toml`.
    - After the review, `test_ci_tiers.py` 29 (11 tests more, 13 with their parameters): one gate on the bank and no inline skip for it; every test on the bank (at least 250 in 11 files, collected) selected by exactly one `data.yml` command, the new step's, with its environment and order, and by no other; a missing bank skipped without `EEG_REQUIRE_REAL_BANK` and failed with it (a function, a class and a module `pytestmark`); the macOS table environment's pytest; `install --enable` and the data directory; `bundle` twice on one real interpreter, left as it was; a recorded field missing or extra; an install that is not the source refused by `run` (a module edited; a file added and an entry point renamed, three problems); the wheels' setuptools and `--offline`; the push gate's bundle step after passing checks and not after failing ones; its pip (uv and not). Before the fixes, 9 of the 9 then written failed, and 3 of the gate's 4: one line each in the review below. The existing package test now requires `--offline`.
    - On `cdbc496`: both new files fail at collection (no script), and `check-plugin-fixtures.mjs` fails (no helper). With the script added there (its bundle without the plain build), 8 of 16 fail: the four workflow tests, the build IDs, the plain build (2), and the extensions route under `EEG_REQUIRE_SCHEMA_PARITY`. The two Node no-skip tests pass there too: `schema_parity_support` already fails without Node. They are guards that hold before and after.
  - **Review.** One independent agent: 1 high, 1 medium, 6 low, 3 wording. Each was reproduced on the tree and fixed (failing output before, from the tests above, in brackets):
    - **H1** (high). The 258 tests on the real bank ran in no tier: `REAL_BANK` was a skip alone, and `-m 'data_bundle and not native_runtime'` selected none of the 477 tests of their 11 files [`258 tests on the real bank lack the data tier's marks`]. `REAL_BANK` now marks them `data_bundle` and `real_bank`; `data.yml` runs them in a virtual environment over the table environment with the dev and service extras, where `EEG_REQUIRE_REAL_BANK=1` fails a missing bank [the three tests of a written module were `3 deselected`]. The stand-in-worker sentences (Builds, Fast tier, the examples' README) were corrected rather than coverage added: no plugin test uses that worker. The data tier's selection, run here: 259 selected, 257 passed, 1 failed, 1 skipped (Checked).
    - **M1.** The macOS table environment had no pytest, so the data tier's pytest steps could not start there [`'pytest=9.0.2' in [...]` false]. `pytest=9.0.2` added, as ubuntu's lock pins it. Not built here (downloads): left for the CI run.
    - **L1.** `install --enable` enabled in the default data directory when `EEGLAYOUTLAB_DATA_DIR` was unset [`returned 0, expected 1`]. It now refuses without it unless `--default-data-dir` is given (refused with both, and without `--enable`); `browser.yml` passes it; the helper's message names the data directory.
    - **L2.** `bundle` left the examples installed and enabled in `PYTHON` [the second build's interpreter was `PYTHON`]. They now go into a scratch environment made from `PYTHON`, removed after; `PYTHON` is left as it was, so no interpreter needs refusing.
    - **L3.** The push gate did not compare the bundle as Fast checks does. Measured here: 42 s (`bundle --python .venv/bin/python`), and 43 s through the gate's own step. Under 2 minutes, so the gate runs it after passing checks; the uv-made gate environment, which had no pip [no `pip` in `.push-gate/tree/.venv-gate`], gains `ensurepip`'s.
    - **L4.** `example-wheels` built in pip's build isolation with whatever setuptools the index gave [the step's first line was the wheels command]. It now installs the dev extra's `setuptools==84.0.0` and builds `--offline`.
    - **L5.** `compare` checked only the fields the run gave [`0 == 1` problems for a missing field]. The key sets are compared both ways.
    - **L6.** Only the version of an installed example was checked [`the run enabled a stale install`]. `stale` compares each file of the package and the entry points with the source; `install` (from a checkout) and `run` refuse a difference, and `test_examples_real_data.py` asserts none.
    - **W1.** `data.yml`'s header lists its six parts, the new step among them. **W2.** The script's docstring: `install --enable` serves the browser tier. **W3.** `node_tests.toml`'s note says `slice = 10` is the field's phase 2 slice, the script plan 0006's slice 12.
  - **Checked** locally, macOS arm64, in the scratchpad:
    - `run --record` on a scratch root (the QA root's runtime and records cloned, the checkout's `src`, `scripts`, `configs`, `contracts` and `examples` copied), the examples installed in its SimNIBS interpreter. It wrote the three records. Then `test_examples_real_data.py -m data_bundle`: 1 passed, 42 s.
    - `installed`: a virtual environment over that interpreter, with `eeglayoutlab` installed from a copy (`--no-deps`; its dependencies visible through a `.pth`), and a data directory of `base` and `scalp-node-table`: PASS in 60 s. Its cases equal the root run's.
    - `bundle` with an interpreter without pip: PASS, 457 of 457 files the same; the tree is left with the plain build's addresses (`/fonts/geist/…`).
    - Browser: the builder `--plugins --skip-v2` on a writable `serve` of the scratch root, then `serve --cache-only` and `check-plugins-browser.mjs --cache-only` in Chrome: 5 of 5 passed. The converted design was imported with source `cap16.bvef + cap16_fiducials.bvef · example.bvef`, and the plugin panel and two metric rows came from the cache.
    - `webapp`: `typecheck`, `lint`, `test:fast` (727, 1 skipped), `test:i18n` (46), `build`. The four workflows parse; `test_third_party_licenses_and_recipe.py` 8, `test_extensions_route.py` 7, `test_node_test_map.py` 26, `test_examples.py` 6, `test_worker_closure.py`'s scripts test 1. `closure --check` passes (no worker's closure changed).
    - After the review, on a scratch root (the working tree's files cloned, `base` and `scalp-node-table` composed from a store, as `data.yml` does): a table environment from the QA root's SimNIBS interpreter with `simnibs` removed (CI's table environments have none), and over it the data tier's virtual environment (`eeglayoutlab` installed `-e --no-deps`, the service extra's packages copied from `.venv`: no downloads). `-m 'data_bundle and real_bank and not native_runtime'` with `EEG_REQUIRE_REAL_BANK=1` and `EEG_REQUIRE_SCHEMA_PARITY=1`: 259 selected, 257 passed, 1 failed, 1 skipped, 39 min 47 s. The failure was `test_api.py`'s refusal of packages not installed: where the table is composed, the prior's fit it called is not refused and reports progress. Fixed in the test; its four tests then 3 passed, 1 skipped. The skip is `test_new_coordinates_without_the_table_are_refused_before_anything_is_computed` (Left open).
    - Then, there: `wheels --offline`, `install` into the table environment, `test_examples_real_data.py -m data_bundle`: 1 passed, 40 s (the install its source; the records' fields both ways).
    - `bundle` from the checkout with `.venv`: PASS, 457 files, 42 s; `.venv` holds no example after. The gate's `compare_bundle` on the scratch root with a uv environment over the checkout's runtime after `ensurepip`: PASS, 43 s, its temporary directory removed.
    - `test_ci_tiers.py` 29, `test_third_party_licenses_and_recipe.py` 8, `test_node_test_map.py` 26, `test_extensions_route.py` 7 (70 passed; `test_examples_real_data.py` skipped without its variable). `test_api.py`, `test_plugin_noise.py`, `test_plugin_metrics.py` with Fast checks' selection: 72 passed, 86 deselected. `webapp`: `typecheck`, `lint`, `test:fast` (727, 1 skipped), `test:i18n` (46), `build`. The four workflows parse; `closure --check` passes.
  - **Departures.**
    - `next.config.ts` changed: without a fixed build ID and deployment ID, two builds of one tree differ (vinext draws both at random). With the deployment ID, vinext moves the fonts' addresses to `/_next/static/fonts/…?dpl=…`, which `serve` answers 404. So `bundle` ends with a plain `npm run build`, also after a failure.
    - The host's numbers are compared within 1e-6 everywhere, not bit for bit on the recorded platform as the comparison above first said (corrected there). The data tier's environment is not the recorded one (on macOS, a micromamba table environment), and its linear algebra may differ in the last bits; `examples/expected.json` uses 1e-6 everywhere too.
    - Three more statements of "How slice 12 is done" were corrected after the code: the script imports nothing of `eeglayoutlab`; `install`'s arguments; and Node in `test_conversion_provenance.py`, which already failed under `EEG_REQUIRE_SCHEMA_PARITY=1`.
    - `build-browser-fixtures.mjs` step 2 sends the editor's request in its present form (`bank_index` slots, `parent_digest`, `seed` 2026). The old form (`slot`, `vertex_index`) got 400 `Invalid editor protocol`, so the browser tier stopped there, before any Chrome check. Found here; a break that predates this slice.
    - After the review: the tests on the real bank run in a virtual environment over the table environment, not under the host interpreter that runs `test_examples_real_data.py`. Their workers need the table environment's packages (numba, cortech), and their scratch environments inherit the test interpreter's. It is made after the reproducible examples and before the example plugins are installed into the table environment, which those scratch environments would see.
    - `REAL_BANK` is a list of marks that is also a decorator (`_Marks`), since a `MarkDecorator` holds one mark; a module takes it as `pytestmark`.
    - `test_api.py` changed beyond its marks: the refusal test above calls the prior's fit only where the table is absent. A test bug found by running it, not a change of the code it tests.
    - `data.yml`'s job timeout went from 60 to 180 minutes for the new step.
    - The gate. Its first run on this slice, the first after its environment was made again (the `pip` stamp), failed once: `test_plugins_check_passes_each_example` was refused `changed_during_probe`. uv had installed without bytecode, so the parallel shards wrote the bytecode of the packages they share while a scratch environment that sees them was being probed. The rerun on the same snapshot passed (463 s, the bundle 40 s). The gate's uv install now compiles bytecode (`--compile-bytecode`), as pip does.
    - The push gate makes its environment again once (its stamp), and adds pip there with `ensurepip`; the bundle step adds about 45 s to a passing gate.
    - Statements of "How slice 12 is done" corrected after the review: `install`'s arguments and checks, `bundle`'s scratch environment, `run`'s refusal, the Fast and Data tiers.
  - **Left open:**
    - The maintainer's push and G11: no tier ran in CI. The data and browser tiers also need the seeded data cache.
    - The browser tier's other Chrome scripts were not run here with the repaired step 2, only the plugins' check.
    - The macOS table environment (data and browser tiers) was not built here, which would need downloads. The Python interface imports `eeglayoutlab` there: numpy, scipy, threadpoolctl, and `packaging` (through nibabel).
    - No Linux record (G6): the ubuntu jobs compare the metric's outputs within the tolerance.
    - `bundle` compares `dist/client`, the interface that ships, not `dist/server`.
    - After the review: `test_api.py`'s `test_new_coordinates_without_the_table_are_refused_before_anything_is_computed` runs in no tier. It needs the bank without the scalp-node table; the data tier composes both, so it skips there (the one skip of 259), and Fast checks has no bank. Running it needs a root with `base` alone, in the data tier or built by the test.
    - The new `data.yml` step, the macOS table environment with pytest, and the virtual environment's `pip install -e '.[dev,service]'` over it did not run in CI, nor did the gate's `ensurepip` on a fresh gate environment. The step's time on the runners is unknown (40 minutes here).
    - `CONTRIBUTING.md`'s push-gate paragraph does not mention the bundle step; not a file of this slice.

### Slice 13 — documentation, release notes, 0.5.0

- **Builds.**
  - **Documentation.**
    - `docs/plugins.md` (with its nav line).
    - Updates to `docs/python-api.md`, `docs/command-line.md`, `docs/coordinate-file-interface.md`, `docs/architecture.md` and the user manuals in both languages.
    - Windows stated as unsupported.
    - `contracts/api-formats.md` complete.
  - **Release notes.** `CHANGELOG.md` `## 0.5.0` announces:
    - the measured key change, by kind and workflow (0001 section 8);
    - that `/2` records are still read and `/3` records are refused by 0.4;
    - the plugin API as provisional (`API_VERSION` 0.1.0).
  - **The version.** 0.5.0 goes in the fields `scripts/prepare_release.py` checks, the recipe's run test, `release.yml`, `SECURITY.md`, the README and the release checklist. 0006's status becomes "implemented in 0.5.0".
- **Checked.**
  - Rule 1 on the final tree against slice 0, under one `--rule transition` that is the union of the slices' rules.
  - The examples' expected results in the three forms.
  - G6 and G11.
  - `mkdocs build --strict`.
- The tag, the release and the push are the maintainer's.
- **Result: done on 2026-12-15,** but for the maintainer's steps under Left open.
  - **Built.** No file of `src/` changed, so no identity changed after slice 12 (measured below).
    - **Documentation.**
      - `docs/plugins.md`, new, with its nav line in `mkdocs.yml`. It covers:
        - the three groups, what each changes and where noise and metric plugins may be used;
        - writing a plugin: the public module, a class, entry points, options, life in a job, the host's checks and the contract;
        - installing and enabling: `plugins`, `enable`, `disable`, `check`, interpreters, `--data-dir`, `serve --no-plugins`, `doctor` and the Python API in a checkout;
        - using a plugin in the web app, the command line, the API and HTTP;
        - records, identity and caching;
        - limits and refusals, including every selection and run reason of the code;
        - the conformance kit, the examples, safety and versions.
      - It states that plugins need macOS or Linux: native Windows is not supported (POSIX file locks, process groups and inherited descriptors), and WSL2 is untested.
      - `docs/python-api.md`: `extension_metrics`, the plugin form of `noise_model`, `SelectionError` and `PluginRunError`, `/3`, and `API_VERSION`.
      - `docs/command-line.md`: `serve --no-plugins`, `plugins`, `design --reader`, `export --writer`, and `evaluate --noise-plugin` and `--metric`.
      - `docs/coordinate-file-interface.md`: a section "Format plugins", and `electrode-coordinate-source/4`.
      - `docs/architecture.md`: `plugins/` and `adapters/extensions/`, the workers plugins run in, `plugins` as the lowest layer, `design-evaluation-cache/3`, and `extensions/` in the data directory.
      - Both user manuals, the same content in each language: plugin readers and writers in section 6, the section 11 table, and a subsection "Plugins".
      - `contracts/api-formats.md`: the `/api/design-evaluation` row's optional members, the plugin noise model with where it is refused, and the job route `POST /api/design-evaluation/jobs`. The coordinate page's restoration of plugin drafts and running jobs, and that it restores no stored plugin record into the form.
    - **`CHANGELOG.md` `## 0.5.0 — 2026-12`.** The opening paragraph; `Added` (the three groups, enabling and checking, use on each surface, the kit, the MIT examples, the CI tiers, not yet run on GitHub); `Changed` (`/3` records, `/2` unchanged, 0.4 refusing `/3`; `electrode-coordinate-source/4`; refusal by the search and the studies; `packaging` and `py.typed`); `Scientific and identity changes` (the measured key change by kind, and a plugin's identity). Not verified, as stated there: Linux (G6) and the GitHub run (G11).
    - **The version, 0.5.0**, in:
      - the seven fields of `prepare_release.py` (`pyproject.toml`, `webapp/package.json`, both in `package-lock.json`, the recipe, `CITATION.cff` with `date-released` 2026-12-15, and `.zenodo.json`);
      - `run_test.py`'s default and `release.yml`'s examples (`v0.5.0`, mike `0.5`);
      - `SECURITY.md`: 0.5.x supported, and a sentence that plugins run with the user's rights in workers that isolate failures but are no sandbox;
      - the README: the version, a sentence and a row for the plugins;
      - `docs/release-checklist.md`, rewritten for `v0.5.0`: `v0.4.0` on `907fb55` first (G1), the data packages of 0.4.0 unchanged, a section on G4, G6 and G11, and the maintainer's steps.
      - 0006's status: "implemented in 0.5.0".
    - **`tests/regression/whole_outputs.py --rule transition`** (`compare_transition`), the union of the slices' rules:
      - `TRANSITION_MODULES` are slice 6's and slice 7's modules: the forward provider, the evaluation's worker and workflow, and the radius request rules. Slice 4's and slice 8's edited modules are among them or among the added ones.
      - `TRANSITION_ADDED` is slice 7's eight, which include slice 5's probe module.
      - Each held module must move, and each added one must be added with its file's digest, in exactly the identities whose closures hold it. Every other member must be equal.
      - Slices 9 to 12 edit no closure module.
  - **Settled.**
    - **What the comparisons stand for:**
      - `s4b` (formed) and `s4a` (captured) were made on `f4d6af0`, slice 4's base. Its `closures.json` and the files the closures hold equal `cc8e0ba`'s, whose `src` equals `907fb55`'s (0.4.0). So they stand for slice 0, as the note of slice 3 says.
      - Formed identities are the keys a request of each kind gets now. Passing the rule on them shows that the request keys of 0.4.0 and 0.5.0 differ by exactly the planned modules.
      - Captured identities are those stored in the records the suite writes. Passing the rule on them shows the same for what is saved.
      - `--rule formats` against `s10` (every member equal) shows that slices 11 to 13 changed no identity.
    - **The version enters no identity.** A delivery hashes `pyproject.toml` (`server/delivery.py`, `HOST_FILES`), so a delivery made by 0.5.0 names other source digests and its version. That is not a key.
    - `CITATION.cff`'s `date-released` is this slice's date. The checklist asks for it to be checked on the release day.
    - `data/packages.json` keeps `code_version` 0.4.0: the packages are 0.4.0's, and their `accepts_code` (`>=0.2.0,<2.0.0`) covers 0.5.0.
  - **Tests.** No new test file. `whole_outputs.py --rule transition` was exercised by the six comparisons below.
  - **Checked** locally, macOS arm64:
    - **Rule 1 on the final tree, capture `s13`, in three forms.**
      - Each form: 118 of 118 cases, 4 of 4 examples and the prior fit bit for bit, `FAIL=0`.
      - Texts with and without identities equal across forms, and formed identities equal across forms.
    - **`--rule transition`, exit 0 in each form, the same report in all three:**
      - Formed, `id-*-s4b` against `id-*-s13`: 17 of 17 followed. Moved: design 8, editor 1, head 2, joint 1, radius 2 and v2 2. Equal throughout: v1 1.
      - Captured, `cap-*-s4a` against `cap-*-s13`: 69 of 69 followed. Moved: design 49, head 1, joint 1 and radius 18.
      - The closures that hold each module are as slices 6 and 7 list them. `coordinate_format` holds the added ones too, and is no calculation's worker.
    - **`--rule formats` against `s10`, exit 0 in each form:** formed 17 of 17 and captured 69 of 69 equal throughout. No module moved.
    - **Texts without identities** equal `s4a`'s, `s4b`'s and `s10`'s by `cmp`, in all three forms.
    - **Measured key change** (in the CHANGELOG): `D`, `E`, `Rad` with the head and joint searches, `V2`, `St` built on `D`, and the native forward cache; `V1` unchanged. Personal and native change by the manifest, but the suite holds no identity of theirs, so they were not measured.
    - **The examples in three forms.** Wheels were built `--offline` from copies, and installed only in scratch interpreters. Each form compared against each example's `tests/expected-real-data.json`:
      - **Root:** an APFS clone of the QA root, the examples in its cloned SimNIBS interpreter, `run`. PASS, and the 7 cases equal the records bit for bit.
      - **Store:** a clone of the bare root, its `.runtime` link pointed at that cloned runtime, and a data directory of `base` and `scalp-node-table` cloned from the store. `run` PASS in 40 s, and the cases equal the root's.
      - **Installed:** a virtual environment over a second clone of the runtime, with `eeglayoutlab` 0.5.0 installed from a wheel of a copy (`--no-deps`), the service extra added offline, and the same data directory. `installed` PASS in 66 s (`plugins enable` and `plugins check` for each). Its 6 cases (without the cap file, since there is no checkout) equal the root's and the records bit for bit.
    - `mkdocs build --strict` (broken anchors fail the build): exit 0, in a scratch environment on Python 3.11 from `docs/requirements.txt`, offline.
    - `prepare_release.py --check`: `[READY]`, the 7 version fields at 0.5.0.
    - **Tests:**
      - `test_third_party_licenses_and_recipe.py` 8, `test_node_test_map.py` 26, `test_delivery.py` 24 and `test_data_packages.py` 30;
      - `test_k_coordinates.py`'s test of `docs/command-line.md`, 1.
    - **Rule 7** (`webapp/package.json` and `package-lock.json`): `typecheck`, `lint`, `test:fast` (727, 1 skipped), `test:i18n` (46) and `build`, each exit 0.
  - **Departures.**
    - The plan's "Checked" names G6 and G11. They are the maintainer's and were not done here: the CHANGELOG and the checklist state both as not verified.
    - The examples' store form needed the scratch bare root's `.runtime` link pointed at the cloned runtime. The capture's bare root links to the QA root's runtime, in which no example is installed, and the evaluation interpreter is the root's managed one.
  - **Left open:**
    - The maintainer's: the browser check in Safari (G4), Linux (G6) and the run of every tier on GitHub (G11).
    - The maintainer's: the push, the tags (`v0.4.0` on `907fb55`, then `v0.5.0`) and the release.
    - `CITATION.cff`'s date on the release day.
  - **Review.** One independent agent: no high or medium finding; 2 low and 4 wording, all in the text, each checked against the code. It also ran `--rule transition` in the three forms and six synthetic negatives (an unnamed module, data, a new module, a named module that did not move, `eeglayoutlab.plugins` added to v1, `plugins` removed from the design evaluation), each refused, and `mkdocs build --strict` again. Then:
    - L1: `docs/plugins.md` said another environment shows an enabled distribution `disabled` (`changed`); an environment where it was never enabled shows `not_enabled`.
    - L2: `docs/coordinate-file-interface.md` said a plugin's points are checked for spacing on import; the minimum spacing is the evaluation's (`min_spacing_mm`).
    - W1: the CHANGELOG's attribution of v2's change names its own closure too, not only the forward it embeds.
    - W2: `contracts/api-formats.md` reads as if metric plugins needed a plugin noise model; either goes without the other.
    - W3: `GROUP` of `plugins check` is `noise_models`, `metrics` or `coordinate_formats` (`docs/plugins.md`, `docs/command-line.md`).
    - W4: `docs/plugins.md`'s failures while a plugin runs say what a format gives (HTTP 400, exit 1, the API's own exceptions).
    - Beyond slice 13's files: `docs/data-packages.md`'s data tier selection (slice 12's change) and `CONTRIBUTING.md`'s push-gate paragraph (the bundle step, about 8 minutes) were brought up to date.

### The adversarial round on 0.5.0 (2026-12-15)

- **Cases.** GPT-6.3-Astra was given the public repository's plugin code, its tests and its documentation, and wrote 56 cases (T1 to T56), each a claim of the documentation and a way it could fail. Three agents ran them, in three groups (T1 to T20, T21 to T39, T40 to T56), each with a script per case against `03a3994`, in scratch interpreters and data directories.
- **Verdicts.**
  - **12 defects, 5 medium and 7 low.** Each fix came with a test that fails on `03a3994`.
  - **2 diagnostics:** the wrong message for a file name (T50, fixed), and T56-D (left open).
  - **2 limits as designed,** now stated in `docs/plugins.md` (T2, T14). **1 wording** (T11, fixed).
  - The other cases held as the documentation says.
- **The defects and their fixes.**

  | Case | Level | What failed | Fix |
  | --- | --- | --- | --- |
  | T3 | medium | `s8.a_user`, whose module imports `s8base` of another selected distribution, then `s8.base`: the command line and the service computed both, the Python interface refused the second (`origin`). | A module of the plugin's distribution that another entry's block imported as its dependency's is adopted (`running._Adopted`): its distribution's value must be the one that entry recorded, its loader the one it had, and its file's digest at that import the entry's. |
  | T4 | medium | The kit passed a metric declaring 32 to 32 electrodes that it never computed: its layouts were all 64. | The kit's layouts lie within the declared range: `standard64` when the range reaches 64, and four random draws ((K, seed, regions) = (8, 1, 2), (16, 2, 2), (37, 3, 3), (64, 4, 4)) at `min(max(K, m), n)` electrodes. A check that ran on no layout fails `values`. |
  | T5 | medium | A noise model that changed σ² between calls passed the kit. | Each call gets its own scene, and σ² is kept before the call. |
  | T7 | medium | A path in a declaration's text (a label, a description, an option's label or unit, an enum value or its label) reached `/api/extensions`, records and keys. | The declaration's free texts are held to `describe()`'s rule (`path_like`), and where the host accepts a declaration, to its home directory too: `check_declaration` refuses them (`text`, `unit`, `enum`) at their place. The TypeScript check holds the same rule. |
  | T9 | medium | The Python interface rounded an option value of `2**53 + 1` and computed. | The interface reads option values as the service does: `unsafe_integer`, and `not_finite` for `10**400` and NaN. |
  | T6 | low | A coordinate format's evaluation slot was released when the loop's shutdown cancelled the request, while its thread still ran. | The thread's future is awaited through `asyncio.shield`, and the slot released by its done callback. |
  | T8 | low | The kit failed a valid integer default above 2^53 - 1 read as a float. | `_parsed` reads integers as floats (`parse_int=float`), equal to `jsjson.parse`. |
  | T10 | low | A loaded plugin's `ignored` prefixes grew by three at every call of a long process. | `_record` keeps what the first call left. |
  | T12 | low | `CoordinateWriter.write`'s annotation said `list` where the host takes a tuple too. | `Union[list[TextFile], tuple[TextFile, ...]]`; the example's annotation. |
  | D1 (T36) | low | An option value of `null`, a list or an object: the command line exited 1 and wrote an error file; the interface named the whole list. | `design_result._selection` keeps the values as given, so each surface refuses the option by name: exit 2 with nothing written, and the option in the interface's message. |
  | T45 | low | `True` among coordinates or regions given as lists was read as 1. | `_numbers` reads each member of nested lists as given. |
  | T51 | low | `ẞ.qa` and `ss.qa`: APFS holds them as one file, and the second overwrote the first. | The name key is `NFC(casefold(NFD(name)))`, in Python and TypeScript. The command line also creates a probe folder in `--out-dir` for each name, with exclusive creation: two names one file to the file system exit 1 with nothing written. |

- **Review.** One independent agent: 1 high, 1 medium, 1 low, 1 wording and 1 nit. All are fixed:
  - **H1.** T3's adoption held the module to its distribution's value. An index install's value is its version and wheel tags, so a module edited between two calls ran its old code under the new file's digest. Now the digest of its file when it was imported must be the entry's. Otherwise the load fails `changed`, which the interface gives as `changed_during_probe`. A test fails without the comparison.
  - **M1.** The path rule refused common wording: `~1 µV` and a DOI's address. A word beginning `http://` or `https://`, and `~` followed by a digit, are now text in all four copies (`running.path_like`, `options._path_like`, `design_result.describe_path_like`, `pathLike`). Two corpus cases were added. `10-10/10-20/10-05` stays refused, as two `/` in a word.
  - **L1.** `_numbers` refused a list of 0-d arrays, which `03a3994` took. A 0-d array is now read by its dtype.
  - **W1.** `docs/plugins.md` said a wheel dependency is known by its archive's digest. It is known by its version and wheel tags.
  - **N1.** The executor call moved inside the `try` that releases the slot.
- **Changed by this round.**
  - **Python:** `running.py`, `options.py`, `testing.py`, `plugins/__init__.py`, `jobs/extensions.py`, `jobs/design_result.py`, `api.py`, `layout_files.py`, `cli/science.py`, `cli/plugins.py` and `server/routes/coordinates.py`.
  - **Web app:** `webapp/lib/plugin-options.ts`, `webapp/lib/coordinate-plugins.ts` and nine catalog messages.
  - **Corpus:** 14 `path-*` declaration cases.
  - **Docs:** `docs/plugins.md`, `contracts/api-formats.md`, `docs/command-line.md` and the CHANGELOG.
  - **Tests:**
    - new: `tests/plugins/test_declaration_paths.py`, `tests/plugins/test_value_members.py` and `tests/test_plugin_option_values.py`;
    - added to: `test_plugin_metrics.py`, `test_kit.py`, `test_coordinate_routes.py`, `test_conversion_provenance.py`, `test_coordinate_plugins.py` and `check-coordinate-plugins.mjs`.
  - **Closures.** `running.py` and `plugins/__init__.py` are in the workers' closures.
- **Checked** locally, macOS arm64:
  - **G4's browser check, in the desktop app's built-in browser (Chromium), on `03a3994`.**
    - Import: a reader suggested by suffix, an unsuffixed file read anyway, a file that is not UTF-8 refused, two files read as one, and the import restored on reload.
    - Export: a real download whose bytes are the layout, a writer of two files, and a refused name.
    - Safari (WebKit) was not checked: its automation is the maintainer's to allow.
  - **Rule 1, capture `s14`, in three forms.**
    - Each form: 118 of 118 cases, 4 of 4 examples and the prior fit bit for bit, `FAIL=0`.
    - Texts with and without identities equal across forms, and equal `s13`'s by `cmp`; those without identities equal `s4a`'s.
  - **`--rule round`** (`compare_round`, added to `whole_outputs.py`), against `s13`, exit 0 in each form:
    - formed 17 of 17 followed: design 8 and v2 2 moved; editor 1, head 2, joint 1, radius 2 and v1 1 equal throughout;
    - captured 69 of 69 followed: design 49 moved; head 1, joint 1 and radius 18 equal throughout.
    - Only `design_evaluation`'s and `coordinate_format`'s closures hold the two modules. `s13` against itself is refused, since neither moved.
  - **`--rule transition`** against `s4b` and `s4a`, exit 0 in each form: formed 17 of 17, captured 69 of 69. The kinds moved are those the CHANGELOG states.
  - **The two sides of the declaration check.** On 40,000 random descriptions (white space of Python and JavaScript, addresses, `~` and paths), Python's and TypeScript's verdicts (refused, with code and place, or accepted) are equal. The corpus has 7 of 7 TypeScript checks.
  - **Tests.** The targeted suites:
    - kit 72 and examples 6; runtime 153 and 41; options 16, 23, 136, 430, 234 and 27; names 80 in Python, 12 on the page and i18n 46.
    - After the review: `test_declaration_paths.py` 19, `test_options_corpus.py` 362, `test_value_members.py` 23, `test_coordinate_routes.py` 41, and T3's tests.
    - The data-bundle plugin tests (which the gate leaves out), in 12 files: 224 passed and 2 skipped, 38 minutes.
    - Each new test fails on `03a3994`, or without its fix.
    - `closure --check` exit 0.
    - The web app's `typecheck` and `lint` exit 0.
  - **The push gate** (see the commit).
- **Departures.**
  - Slice 10's name key (`casefold` of NFC) is replaced by `NFC(casefold(NFD(name)))`.
  - Slice 11's kit layouts (always 64 electrodes) are replaced by the range rule above.
  - Slice 2's declaration check gains the path rule. `check_declaration` takes `home`.
- **Left open:**
  - **T56-D.** When a worker dies, its message does not name the plugin it was running.
  - **Unicode versions.** A pair of names that only a Unicode newer than the host Python's folds together is caught by the command line's probe folder, but not by the key the service and the interface compare.
  - **Shared label.** The kit's two noise calls on `standard64` share the label `scene standard64`.
  - **T6 at shutdown.** A request cancelled by the loop's shutdown still ends in a traceback. Its slot is released as the thread ends.

## Where 0006's details and tests land

| 0006 item | Slice |
| --- | --- |
| Values: dtypes, contiguity, shapes, frames, source weights · tolerances in V² · metric seed | 1 · 7 · 8 |
| Declarations: limits and reason codes · `describe()` and message limits | 2, 5 · 7 |
| Dependencies: markers, extras | 3 (G3) |
| Catalog: invalidation, `--refresh` | 5 |
| Formats: time, names, bytes, overwrite, downloads | 10 |
| Command line and API | 7 (noise), 8 (metrics), 10 (formats); reviewed together in 13 |
| Contracts: `/3` members | 6; completed in 13 |

| Requirement or hard point | Slice | Test |
| --- | --- | --- |
| H1, req. 2: no kernel, objective or pruning | 7 | `test_plugin_noise.py`, refusals in `test_selection.py` |
| H2: dispatch, labels, restoration | 4, 6, 9 | `test_noise_dispatch.py`, `check-extension-records.mjs` |
| H3: closure reader, one loading boundary | 3, 5 | `test_resolver.py`, `test_loading_boundary.py`, `test_probe.py` |
| H4: interpreters | 5 | `test_extensions_route.py`, `test_enablement.py` |
| H5: formats through the service | 10 | `test_coordinate_routes.py` |
| H6: static request types | 7 | `test_schema_service.py`, `check-api-types.mjs` |
| H7: contract diagnostics | 3, 7, 11 | `test_audit_hook.py`, `test_extension_freshness.py`, `test_kit.py` |
| Req. 1: identity | 3, 5, 7, 8 | `test_identity_entry.py`, `test_plugin_key_matrix.py`, `test_extension_freshness.py` |
| Req. 3: discovery | 5 | `test_probe.py`, `test_enablement.py`, `test_catalog.py` |
| Req. 4: interface, canonical form | 2, 7, 9 | the corpus (Python, TypeScript, HTTP/CLI/API), `check-plugin-conditions.mjs` |
| Req. 5: safety | 5, 10 | no paths; names, bytes, slot |
| Req. 6: versioning | 1, 5 | the range grammar; incompatible ranges refused |
| Req. 7: failure, absent plugins | 6, 7 | `test_plugin_records.py`, `test_selection.py` |
| Req. 8: packaging, kit, examples | 11, 12 | `test_kit.py`, `test_examples.py`, the four tiers |
| Req. 9: same numbers | every slice | rule 1, `test_iid_pin.py` |

## Departures from 0006's text

- **Format plugins need a worker.** 0006 section 3 runs plugin code only in processes started as workers, and names the probe alone. Formats get a worker of their own (slice 10), so the worker count goes from 14 to 16.
- **The key change reaches more than the five closures.** Section 10 names five. v2 changes with them through its nested `forward`, and the native field through `code_sha256` (slice 4). `noise_models.py` stays byte for byte, so the local radius search keeps its keys. Reading `/3` in signal simulation (section 5) changes the provider, which is in nine closures (G9).
- **Environments, not executables.** Section 3 binds enablement to "the interpreter's resolved path". A virtual environment's executable resolves to its base interpreter's, so environments are told apart by prefix instead (G10).
- **No install into the author's runtime.** Section 3's checkout install writes into the author's runtime. During the slices, plugins go only into scratch interpreters; the instruction stays in the user documentation.
- **CI needs work before "through the web app" holds.** The browser tier needs the seeded data cache and precomputed plugin fixtures (slice 12, G11). Bundle equality alone is not P16's coverage.
- **The kit imports host code.** It does so inside its functions, and the layer test names it.
- **Protocols, as built in slice 1:**
  - **`describe()`.** Section 2's table gives it to noise models only. Section 5's record gives every `provenance.extensions` entry a bounded `describe()`, so metrics have one too. Formats have none, since their conversion is recorded in `source_metadata`. Slices 6 and 8 record it for both groups.
  - **Formats** are three protocols: `CoordinateFormat` holds the declarations, `CoordinateReader` adds `read` and `CoordinateWriter` adds `write`. Slice 2 refuses a format that is neither a reader nor a writer.
  - **The options schema** is the declaration `option_schema`, not `options`, so a plugin may keep its own options under that name.
  - **"Reference, then candidate"** (section 2, P5) holds unless the candidate is the reference itself (`exact_reference`, `workflows/design_evaluation.py:373`): there one call may serve both. Slice 7 settles which.
  - **Declarations, as built in slice 2:**
  - **`x-enum-labels`.** It is an addition: on a string enum, it holds English and Chinese labels for each value, so slice 9's select does not show raw values.
  - **`x-unit`** is allowed on integers too, since a count may have a unit. 0006 gives it to numbers only.
  - **`capabilities`** are `actions` within `["evaluate"]`, `heads` within `["ernie"]` (a request without `head_id`), and `electrodes` `{minimum, maximum}` within 8 to 64. Slice 2 only checks them. The actions enforce them:
    - slice 5 lists them in `/api/extensions`;
    - slices 7 and 8 refuse a request outside them before it is queued;
    - slice 9 offers a plugin only where they allow it.
- **Built-in descriptors, as built in slice 4:**
  - **Formats have no options.** Section 10 gives built-ins "labels, options". A built-in format's flags (`--regions`, `--unit`, `--labels`) may be left out and have no default, so they do not fit slice 2's options, where every option has one. H5 keeps the built-in formats in the browser, so `/api/extensions` (slice 5) lists them with labels, suffixes and directions only.
  - **No `api` and wider capabilities.** Built-ins are not plugins: they carry no `api`, and their capabilities are not bounded by a plugin's (any head, the search, 8 to 64 electrodes and more). `check_declaration` passes for them only once `api` is added and capabilities are emptied, which the test does.
- **`PluginOptionError`** is a `ValueError`. The host of slice 7 catches it by name, so a plugin's own `ValueError` is a failure and not invalid options.
- **Smaller gaps.**
  - `packaging` is undeclared (G3).
  - The examples are not package data, so CI passes them as wheels (G2).
  - Studies share the `NoiseModel` union and must refuse the plugin member explicitly (slice 7).

## Decisions

Accepted on 2026-12-14: G1 to G11, each as its recommended default.

| # | Question | Decision (the recommended default) | Reason |
| --- | --- | --- | --- |
| G1 | Release boundary | During the slices, only the historical tag `v0.4.0` (on `907fb55`, whose `src` slice 0 verifies) may be made; no release of any intermediate plugin tree. 0.5.0 is released after 0.4.0 | Releasing between slices would ship a partial transition. A tag on the historical commit needs no frozen `main` |
| G2 | Examples and installs | `examples/plugins/<name>/`, setuptools distributions, not package data and not published. Tests use real wheel and editable installs (with `setuptools` pinned in `dev`) and written fixture layouts, offline. CI passes built wheels as artifacts to the installed form, which adds `pip` explicitly. Locally, only the scratch runtime | Offline, real installs; the installed form outside any checkout; the author's installation read only |
| G3 | `packaging` for markers | Declared and pinned in `pyproject.toml` and the recipe, in slice 3 | PEP 508 markers are a grammar of their own, and a vendored copy drifts. `packaging` is already installed wherever `matplotlib` is |
| G4 | Browser checks | Chrome, in Chinese and English, for slices 6, 9 and 10, on a service from a scratch root. Safari once, in slice 13, on the import page and downloads | The CI tier is Chrome. Safari, the Mac's default, handles file input and downloads differently |
| G5 | Other tools on `main` | No branch and no worktree. From slice 4 to slice 13, other tools leave alone every file the manifest names at the slice's base: the modules and resources of `closures.json`, the manifest itself, `jobs/identity.py`, `jobs/launch.py` and `tests/regression/`. If any of them changed outside a slice, the next slice first recaptures slice 0's baseline on the tree before its own change | A concurrent edit to a hashed file changes keys that rule 1 must explain. The rebaseline keeps the comparison honest without a branch |
| G6 | Linux; Windows | Before release, on one Linux runtime: the full suite of the pre-plugin tree (a `git archive` export of `cc8e0ba`, removed afterwards) and of the final tree, compared with each other; the data-tier subset of both on ubuntu CI as soon as it can run. Windows stated unsupported | A Linux baseline taken only after the change proves no equality (F6). The Linux machine is not free (phase 4, slice 16) |
| G7 | Review | One independent agent per slice, findings reproduced before they are fixed (F11). For slices 3, 5 and 7, an outside-model review of the diff as well | These decide what enters a plugin's key and what runs. A missed input is a stale hit that no number shows |
| G8 | The option corpus | `contracts/fixtures/plugin-options.json`: hand-written adversarial cases with declarations and expected canonical text or reason code. Expectations are written by the Python canonicalizer (`--write`) and reviewed in the diff; both languages read the file | It is a contract, like the request fixtures (`contracts/README.md`), and fixed cases make changes visible |
| G9 | Signal simulation of `/3` records | Accept, in slice 6. The provider's change is measured, and its kinds are named in the release notes | v2 changes in the transition anyway (slice 4), so this adds v2's own `code`, not a new kind. Alternative: refuse `/3` there |
| G10 | How environments are told apart | By the prefix the interpreter reports (`sys.prefix`, as a real path) together with the configured executable path; for enablement, catalog and probes alike. Never by the resolved executable | `.venv/bin/python` and `.runtime/simnibs-4.6.0/bin/python` resolve to one file but have different site directories. Alternative (0006's words): the resolved path, which merges them |
| G11 | Minimum CI evidence to release | On the release commit, all green and none skipped: Fast checks (ubuntu and macOS); the installed form with the wheels; the data tier with the examples; one manual browser run covering the three groups. Seeding the data cache (a private prerelease tag suffices, `data.yml:11–13`) is the maintainer's step | P16 asks for CI end to end. Alternative: local macOS evidence where a tier cannot run, stated in the release notes |

## Cost

- **Size.** Fourteen slices: seven large (3, 5, 6, 7, 8, 10, 12), six medium (1, 2, 4, 9, 11, 13) and one small (0).
- **Captures.** At least nine three-form captures: slices 0, 4, 5, 6, 7, 8, 10 and 13, and a rebaseline under G5 if needed. Each review fix to worker code repeats one. One form takes about ten minutes by the runner's docstring, plus scratch preparation and cache emptying.
- **Other runs.** The gate on every commit, browser checks in three slices, and the CI tiers of slice 12, which wait for the cache seeding. No total is given: reruns after review dominate and cannot be known in advance.
- **For users, once, at 0.5.0.** Caches of design, editor, personal, head, joint, native and v2 miss, as measured. Native fields are recomputed where a layout needs a direct solve.

## Not in this plan

- 0006's open questions: plugin noise in field scores, offsets, studies and the search; metrics on other heads, under scenarios, in studies, on search results, and in Pareto ranking; which coordinates a noise model sees on another head.
- The phase 3 exit:
  - cortech and eeglayoutlab on conda-forge (U22, U28);
  - fresh installs matching `expected.json`;
  - CI for phase 4's local commits.
  - Linux equality is in this plan only as G6.
- Data publication: archives, uploads, index URLs, DOIs and the IXI licence (U18, U20).
- The 0.4.0 release steps, which are the maintainer's: the tag `v0.4.0`, the GitHub release, the skull-table archives, publishing manifests and archives, refilling the CI cache, Zenodo, and the date in `CITATION.cff`.
- Publishing the example plugins; recording formats as a fourth group; Windows support.
- Freezing the Python API and plugin API 1.0.0, both at 1.0.

## Risks

- **The probe in the installed form.**
  - Workers start through `LOADER` in the environment's interpreter, so a plugin installed elsewhere is invisible, and only `doctor` says so.
  - `package.yml` covers one installed path, not every user's.
- **The resolver on editable and namespace installs.** Finders, `.pth` paths, `.egg-info` without file lists and shared namespaces vary by installer. A layout slice 3 does not know is refused by name, never mapped wrongly, and that may refuse harmless plugins.
- **Freshness has a window.** A change undone between the worker's two hashes is not seen. The guarantee is for cooperative plugins (P7).
- **Linux unverified until G6.** Bit for bit holds on macOS arm64 only.
- **CI tiers wait on data.** If the cache is not seeded, G11 blocks the release rather than letting a tier be skipped.
- **The freeze is long.** G5 holds hashed files from slice 4 to 13. Other tools' science work waits, or a rebaseline follows it.
