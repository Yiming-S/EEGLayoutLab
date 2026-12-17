# 0007 — Version 1.0, in slices

- **Status:** accepted on 2026-12-16 (decisions Q1–Q13, each as recommended); slices 0 to 7 done on 2026-12-16 (1.0.0 = 3b93969, pushed to main); the tags v0.4.0, v0.5.0 and v1.0.0 and the release are the maintainer's ([the maintainer's steps](#the-maintainers-steps))
- **Date:** 2026-12-15
- **Design:** [0001](0001-local-first-architecture.md) section 8 (versions: "0.x until the Python service and plugin API are stable", every released version stays readable); [0006](0006-plugin-api.md) section 6 (P10, `API_VERSION` 1.0.0 at 1.0) and its open questions; [phase 4 plan](0001-phase-4-plan.md) slices 15 and 16 (the Python API, "provisional until 1.0"); [0004](0004-interface-structure.md) section 9 (redirects); [phase 3 plan](0001-phase-3-plan.md) U18, U20, U22 and U28, and "Not in phase 3" (Python 3.12 and 3.13)

## Context

0.4.0 holds phase 4: the identity change of [0003](0003-identity-at-1.0.md), the Node host's removal and the Python API `eeglayoutlab.api`. 0.5.0 adds the plugin API, which is provisional (`API_VERSION` 0.1.0). 0001 section 8 keeps the code at 0.x until the Python service and the plugin API are stable, and then calls it 1.0.

So 1.0 brings no new feature. It does four things:
1. It says what is public.
2. It changes what should not be frozen as it stands.
3. It freezes the public surface, so that from 1.0 a minor version only adds and a major version breaks.
4. It is released once others can install it from public sources.

This plan holds eight slices, of which slice 0 is done. Each leaves `main` passing and usable, and together they land in one release, 1.0.0.

**The tree on 2026-12-15.**
- The repository is public. GitHub's `main` is `03a3994` (0.5.0, untagged).
- Two local commits are unpushed: `b6a3e18` (the adversarial round on 0.5.0) and `7f50817` (slice 0).
- Neither `v0.4.0` (for `907fb55`) nor `v0.5.0` is tagged.
- The CI data cache is not seeded, so the data and browser tiers skip.
- Fast checks failed on `03a3994`, on Linux only (slice 0).

## What exists (facts behind the slices)

- **The Python API.** `eeglayoutlab.api.__all__` holds 11 functions and 2 exceptions (`api.py:64–70`), called provisional (`api.py:1–2`, `docs/python-api.md:265–271`). `tests/test_api.py:224–239` records the names, and checks that importing the module loads no numpy and no other part of `eeglayoutlab`.

  Points to settle before the freeze:
  - `search_layout` returns `layout{xyzMm, regionIndices}` in camelCase; the other results are in snake_case.
  - The results of `place_on_ernie`, `export_coordinates` and `project_fmri_*` are dicts without a schema name.
  - The functions raise seven refusal classes, all `ValueError`s:
    - `MappedLayoutRefusal` and `HeadSearchRefusal` (`workflows/`);
    - `CapacityRefusal` and `SelectionError` (`jobs/`);
    - `PluginRunError` and `FormatRunError` (`adapters/extensions/`);
    - `FormatError` (`jobs/formats.py`).

    The docs name them by those internal modules, with the attributes `reason`, `geometry` and `event` (`docs/python-api.md:64, 203`). Four of them live in closure modules that import numpy.
  - Progress and some messages are in Chinese (for example `api.py:757`).
  - There is no `__version__`; the version comes from `eeglayoutlab --version` (`data/store.py:58`). The package's `__init__.py` is in all 16 worker closures, so a version written there would enter every key. `api.py` is in none.
- **The plugin API.**
  - `eeglayoutlab.plugins.__all__` has 12 names, with `API_VERSION` `'0.1.0'` (`plugins/__init__.py:92–99`). `plugins.testing.__all__` has 10. The host also uses the private `_accepts` and `_ELECTRODES`.
  - The range `>=0.1.0,<0.2.0` is declared by the three examples, about 25 test and support files, the options corpus (253 times) and the record fixtures (`tests/service/plugin_records_support.py:49, 62, 75`). The web app holds its own `PLUGIN_API_VERSION = '0.1.0'` (`webapp/lib/plugin-options.ts:28`). When the service reports another version, the pages offer no plugin (`coordinate-plugins.ts:76`, `plugin-conditions.ts:122`).
  - **Stored records re-check the plugin's range.** A `/3` record stores each plugin's declaration, with its `api` range. Its readers check that declaration again with `options.check_declaration` (`jobs/design_result.py:596–621`), and that check refuses a range that excludes the running `API_VERSION` (`adapters/extensions/options.py:506–517`). At 1.0.0, every record 0.5.0 wrote with a plugin would therefore be refused. The readers are reception, bundles, studies and the design jobs: `jobs/reception_records.py:308`, `jobs/bundle.py:340`, `server/workspace_studies.py:479`, `jobs/design.py:308`. Neither module is in a closure.
  - `plugins/__init__.py` is in the closures of `design_evaluation` and `coordinate_format`. The native forward field's code is the `design_evaluation` closure (`forward/reception_forward_provider.py:273–278`). So editing the module moves the design, v2 and native keys. The adversarial round's rule expects all three; it measured design (8) and v2 (2), while the suite holds no native identity.
- **The command line.**
  - One entry point, `eeglayoutlab`. Its 9 science commands take 69 options, parsed by the Node-style grammar; the option table is at `cli/science.py:52–65`. argparse only feeds `--help` (`:186–300`).
  - `eeglayoutlab help` prints a text (`:67–183`) other than `--help`'s. It omits `plugins`, `workspace import-legacy`, `data build` and several flags.
  - Exit codes are 0, 1 and 2, by command. No table in `cli/` holds them, and `docs/command-line.md` makes no stability statement.
  - `cli/` is in no closure.
- **Other surfaces users meet.**
  - Documented environment variables: `EEGLAYOUTLAB_DATA_DIR`, `EEG_COMPUTE_PYTHON` and `EEG_REPOSITORY_ROOT`.
  - `python -m eeglayoutlab.plugins.testing` and its answer `eeglayoutlab-plugin-kit/1`.
  - `doctor --json` (`eeglayoutlab-doctor/2`) and `--version`.
  - `python -m eeglayoutlab.workers.*` (`docs/command-line.md:75–84`).
  - The data directory's and the workspace's layouts (`docs/architecture.md:63`; 0001 section 7).
  - The page addresses (0004 section 9).
- **The HTTP service.** About 86 routes, versioned by `X-EEG-API-Version: 1` (`eeglayoutlab/__init__.py:9`). The OpenAPI file covers 16 operations. Every route needs the launch's session cookie and CSRF token. The page asks for a reload when the version header changes (`webapp/client/task-client.ts:101–103`). `/api/normalize/*` is used by tests only. No document says whether the HTTP API is public.
- **Formats.**
  - Over a hundred versioned schema names appear in `src`; slice 1 lists them.
  - About a dozen families keep a reader of `/1` beside the version written now. 0001 section 8 promises that every released version stays readable (`0001-local-first-architecture.md:142`).
  - The data-package manifest is `/1`. All 15 packages accept `>=0.2.0,<2.0.0`, so 1.x needs no new package.
  - The packages' `urls` are empty. `data build --url-base` sets a URL for every indexed package (`data/index.py:194–205`), and `prepare_release.py:196–198` requires all 15.
- **Leftovers.**
  - The ten old homes in `core` left in phase 4, slice 7 (F9).
  - `core/pareto.py` lists 11 names of `core.decision` in its `__all__`. It uses most of them itself, and `tests/cli/test_pareto_layers.py:42–53` checks them. It is in no closure.
  - There are no deprecation warnings and no TODO comments.
  - `workspace import-legacy` and the Node-era readers serve 0.3 workspaces and records.
  - 0004's page redirects "stay for the 0.x series" (`0004-interface-structure.md:172, 209`).
- **Wording.**
  - "1.0" in 24 source files means the identity change that shipped as 0.4.0. Six of them are closure modules, so rewording them moves keys:
    - `adapters/data_files.py`;
    - `core/simulation/source_reception.py` and `source_reception_v2.py`;
    - `forward/reception_forward_provider.py`;
    - `workflows/design_evaluation.py` and `workflows/electrode_editor.py`.
  - In the documents:
    - "1.0" in `0001-local-first-architecture.md:85, 87, 146, 194, 197, 259`, `0001-phase-2-plan.md:20` and 0003's nav title. 0003:5 already explains what its "1.0" means.
    - "Reserved for 1.0" in `0001-own-projection.md:3` and `forward/projection.py:7` (in no closure).
    - `CONTRIBUTING.md:74` (keys depending on the path) and `:121` (`EEG_NODE_API`, gone).
    - The base data offered as the v0.2.0 asset `eeglayoutlab-data-v1.tar.gz`: `README.md:85`, `data/README.md:7`, `docs/source-installation.md:65`, `docs/installation.md:17`.
- **Release.**
  - `scripts/prepare_release.py` checks seven version fields.
  - The recipe pins Python `<3.12`; `pyproject.toml` allows `<3.14`. The phase 3 plan keeps `<3.12` for the conda form until the suite passes on 3.12 and 3.13 on both platforms and the Linux lock moves, since widening changes the interpreter digests, and so the keys, of new installations.
  - CI pins rattler-build 0.35.5, while the local verifications used 0.81.0.
  - Actions are pinned by tag.
  - `pyproject.toml` has no `readme`, `authors`, `urls` or `classifiers`, and `CITATION.cff` and `.zenodo.json` carry no DOI.
- **Platforms.**
  - Every check of 0.4 and 0.5 ran on macOS arm64. On GitHub, Linux runs Fast checks; green there but for slice 0's two tests.
  - The same-numbers suite is macOS only. Phase 4 (F6) asked for the full suite on Linux before the release, and 0006 (G6) for a comparison of two trees on one Linux runtime. Neither was run.
  - Windows is unsupported.
- **Baselines.** The captures `s14` (on `b6a3e18`), `s13` and `s4b`/`s4a` (standing for slice 0 of 0006) are in the session scratch directory on the maintainer's machine (not in the repository). If it is lost, `s14` is captured again on `b6a3e18`, and `s4b` on `f4d6af0`.
- **Left open, with an effect users see.** Each item is from an earlier plan:
  - a dying worker's message does not name its plugin (0006, T56-D);
  - the kit's two noise calls on `standard64` share the label `scene standard64` (0006);
  - a request cancelled at shutdown ends in a traceback (0006, T6);
  - the service and the API compare file names by the host Python's Unicode, so a pair that only a newer Unicode folds together reaches the file system (0006);
  - a worker refusal without `message` shows `undefined` (0005, slice 15);
  - `PersonalHeadService.cancel` loses a race about once in 14 runs (phase 4, slice 7);
  - a rebuild of a published head reuses no stage, since `SAME_STAGE_CODE` lacks their `head_package.py` digest (phase 4, slice 7);
  - some refusals of the command line print Chinese under an English interface (0005, slice 12).

  The other items left open are internal, QA scripts, or recorded limits.

## Rules for every slice

0006's rules 1 to 8 hold (`0006-plugin-api-plan.md`, "Rules for every slice"), with these changes:

1. **Same numbers.**
   - The baseline is `s14`.
   - A slice that edits a closure module, or the code that starts and reads workers (`jobs/launch.py`, `jobs/worker.py`), captures in three forms. If it edits a closure module, it compares with a `--rule` that names exactly its modules.
   - Agents never delete the baselines.
2. **Keys.** Between 0.5.0 and 1.0.0 only the keys Q4 names may move. A fix that would need another closure module becomes a stated limit, unless the maintainer amends Q4.
3. **Pushes.** Pushes are the maintainer's. A push to `main` deploys the website (`pages.yml`), so `main` stays usable after every slice.
4. **The surface lock.** From slice 1, the public surface is a checked file. A slice changes it only together with the code that changes the surface, and records the change in the CHANGELOG.

## Slices

| # | Slice | Usable afterwards | Size |
| --- | --- | --- | --- |
| 0 | The base: the Linux test fix (`7f50817`) | GitHub's Fast checks pass once pushed | S (done) |
| 1 | The public surface, written and locked | `docs/stability.md` in both languages; `contracts/public-surface.json` and its test | M |
| 2 | The surface audit | A list of changes, each decided by the maintainer | S |
| 3 | The surface changes that move no key | The API, the command line and their docs as slice 2 decided | M |
| 4 | Known defects | The fixes of the list above; the rest as stated limits | M |
| 5 | Plugin API 1.0.0, the key change | `API_VERSION` 1.0.0 everywhere, 0.5.0's records still read, `--rule one-zero` | M |
| 6 | Release metadata and wording | `pyproject.toml`, CI's build tool and actions, the documents | S |
| 7 | 1.0.0 | The version, the CHANGELOG, the checklist, Astra's test, the captures | M |

## The slices

### Slice 0 — the base (done)

- **Builds.** `tests/test_api.py`'s audit skips `os.devnull`. On Linux, `subprocess.DEVNULL` opens it read-write, and GitHub's Fast checks failed on `03a3994` because two tests counted it as a write of the call. A real file written is still recorded.
- **Checked.** The two tests pass on macOS. The harness ignores `/dev/null` and still records a file written. The gate passed (473 s).
- **Keys.** None: test only. Committed as `7f50817`.

### Slice 1 — the public surface, written and locked

- **Builds.**
  - **`docs/stability.md` and `docs/stability.zh-CN.md`,** in the nav and named from both user manuals. They say, as Q1 to Q6 decide:
    - what is public and what is not;
    - what a minor version and a major version may change;
    - deprecation: a name to be removed is deprecated first, with a `DeprecationWarning` and a CHANGELOG entry, in a minor version, and removed only in the next major;
    - what keys, numbers and messages promise;
    - which records stay readable;
    - the platforms;
    - the known limits from slice 4.
  - **`contracts/public-surface.json` and `scripts/public_surface.py --write` / `--check`.** Built from the code, without annotations or `dir()` (Python 3.13 adds class attributes), it holds:
    - `eeglayoutlab.api`: names, parameters with their kinds and defaults, and the exception classes with their bases;
    - `eeglayoutlab.plugins` and `.testing`: names, the protocols' methods, the value classes' fields, `API_VERSION`, the entry-point groups, the declaration's members and its reason codes;
    - the `reason` codes of `SelectionError`, `PluginRunError` and `FormatRunError`;
    - the command line's commands and options, from its option table and parsers;
    - the public environment variables;
    - the schema names written and read, from a registry the slice adds beside them. The formats table of `docs/stability.md` is generated from that registry.
  - **`tests/test_public_surface.py`.**
    - The file must equal what the code gives; its failure message points to rule 4.
    - The exit codes are checked by running each command into each documented outcome, since no table holds them.
    - It runs in the Python 3.11 to 3.13 matrix of Fast checks, on Linux and macOS.
- **Settles.** The generator lives in `scripts/`, outside every closure. The registry of schema names is not a closure module either; it lists names, and does not import their writers.
- **Tests.** The lock test. A mutation fails it: a renamed keyword, an added option, a changed exit code or a dropped reason code.
- **Checked.** The gate; `mkdocs build --strict` for both sites.
- **Keys.** None. No closure module is touched.

**Result: done on 2026-12-16.**
- **Built.**
  - `docs/stability.md` and `docs/stability.zh-CN.md` (paired in the language switch, in both navs and named from both manuals).
  - `scripts/public_surface.py` and `contracts/public-surface.json`. The lock holds the three modules' names, parameters, classes and constants; the plugin groups; the declaration's grammar (members, option types and keywords, calibrations, directions, languages, limits, bounds); the reason codes of eight refusal kinds and of `eeglayoutlab plugins` (with those that exit 1); every command's options and number of arguments; the kit's command; each command's exit codes; the environment variables; and 28 format families with the versions the code names.
  - The script writes the formats and environment tables of both stability pages and a new exit-codes table in `docs/command-line.md`. That table replaces the page's partial statements: `serve`, `quickstart`, `data`, `examples run` and `workspace import-legacy` had none.
  - `tests/test_public_surface.py`: the lock check; eight mutations that must fail it (a renamed keyword, an added option, an exit code, a dropped reason code, a narrower declaration, a failure moved from exit 1 to 2, a class constant, a new format version); an order or a help name that must not; every command that runs has exit codes; each (command, code) either run in the process (32 cases) or named by an existing test (42).
  - `cli/main.py` names `VERSION_FORMS`; `plugins/testing.py` gives its parser a function; `cli/plugins.py` lists `REASONS`; `tests/cli/test_coordinate_plugins.py` gains a test of `design`'s exit 1 that runs in every tier.
- **Departures.**
  - The formats' "registry" is the list of public families in the script; their versions are those the code names (the package and the web app's own code), not a hand-kept list of versions written and read. The tables say "the versions the code names".
  - `docs/command-line.md` said that a refused request exits 2; the code exits 1 and writes its error (the review). The table states the code's behaviour.
- **Checked.** The lock is the same on Python 3.11, 3.12 and 3.13 (the review). The surface tests (50) pass; `mkdocs build --strict` passes for both sites. One independent review: two high findings (the declaration's grammar unlocked; three rows of the exit-codes table wrong), five medium and five low, all fixed. The gate (see the commit).
- **Keys.** None.

### Slice 2 — the surface audit

- **Builds.** A list of proposed changes, written into this plan under "Surface changes", each with a recommendation. The maintainer decides each before slice 3.

  It comes from three readings of `docs/stability.md`, the public docs and the lock file:
  - Astra (GPT-6.3-Astra), given public repository content only;
  - one independent agent;
  - this plan's own candidates:
    - **A1.** `search_layout`'s camelCase `layout`: keep it, since it is the record's wire form, shared with the command line and the service, and document it.
    - **A2.** Shapes without a schema name: document their members. Give them no name, since they are values, not files.
    - **A3.** The seven refusal classes: give them public names in `eeglayoutlab.api` through a module `__getattr__`, which imports a class only when it is asked for. Importing the module still loads no numpy (`tests/test_api.py:224–239` is adjusted to let the names resolve lazily), and no class moves, so no key moves.
    - **A4.** A version for callers: `eeglayoutlab.api.__version__`, read from the installed distribution's metadata, or from `pyproject.toml` in a checkout. Never in `eeglayoutlab/__init__.py` (Q4).
    - **A5.** Help: `help` and `--help` give one text, made from the option table. A test checks that every allowed option appears in it.
    - **A6.** Messages: their language and wording are not API (Q6). No change.
- **Checked.** Astra receives only public repository files, after a check that none holds a local path or a name.
- **Keys.** None.

**Result: done on 2026-12-16.** Astra read `docs/stability.md`, the lock, the three user documents, `api.py` and `plugins/__init__.py`; the agent read the code behind them. Their proposals and A1–A6 make fourteen items, S1–S14, under "Surface changes", each with a recommendation; the maintainer accepted every recommendation the same day.

### Slice 3 — the surface changes that move no key

- **Builds.**
  - The changes slice 2's decisions accept, in `api.py`, `cli/` and the documentation, none of which a closure holds.
  - The lock file, written again, and the CHANGELOG.
- **Tests.** One per change, each seen to fail before it. The lock test passes on the new file only.
- **Checked.** The gate. For any page change, 0006's rule 7: typecheck, lint, `test:fast`, `test:i18n`, build, and a browser check in Chinese and English.
- **Keys.** None. A change that would need a closure module is dropped, or kept for 2.0, with the maintainer's word.

**Result: done on 2026-12-16.** S1–S12 as decided; three agents worked on disjoint files (the Python API, the command line, the kit), and this session wrote S1, S2 and S8, the lock and the CHANGELOG.
- **Built.**
  - **S1, S2, S8** in `docs/stability.md` (both languages) and `docs/plugins.md`. `scripts/public_surface.py` leaves the maintainer's tools out of the lock (`MAINTAINER`).
  - **S3.** `api.py` names the seven refusal classes through a module `__getattr__`; `SelectionError` and `FormatError` are renamed `PluginSelectionError` and `FormatPluginError`, with the old names kept as internal aliases. `CapacityRefusal` gains `reason` and `REASONS`. `MissingDataPackage`, `NeedsFEM`, `CapacityRefusal` and the two renamed classes survive a pickle. The lock names each refusal class by its public bases and attributes (`REFUSAL_ATTRIBUTES`), not its module or constructor.
  - **S4.** The rule holds for every command. Besides the cases listed under S4, `serve` and `workspace import-legacy` refuse with 2 a workspace that cannot be opened, is held by another process or was not chosen; `data verify` of a package that is not installed stays 1, a finding of the verification. In `evaluate`, `search` and `eeg-summary`, a request the checks refuse, by a plugin that cannot be used too, is that request's failure (exit 1, its error file) wherever it stands in the batch: 0.5 refused the whole command with 2 for a plugin, which made the code depend on the request's place (the review). `prior` refuses with 2, before the fit, a file that is no covariance summary, and `pareto` a run of another shape than a result's.
  - **S5.** `allow_abbrev=False` in the command line's parsers (every subparser inherits it), the data commands' and the kit's.
  - **S7.** The API refuses a boolean wherever it asks for a number; files are still read as the command line reads them.
  - **S9.** `plugins.testing` gains `Finding` (a public value of `code` and `message`; `resolver.py`, a closure module, is untouched), `FINDING_CODES` and `CHECKS`, which the lock records by value; `check_declaration` takes `name` by keyword only.
  - **S10, S11.** `<name>.error.json` gains `reason`; `docs/command-line.md` and `docs/python-api.md` document what S10 and S11 list.
  - **S12.** `api.__version__`, locked by hand (`HAND`).
- **Departures.**
  - `PluginRunError`, `FormatRunError`, `MappedLayoutRefusal` and `HeadSearchRefusal` live in closure modules, so they do not survive a pickle yet; `docs/python-api.md` says so. Slice 5 may fix any of them whose module is in no closure beyond those its key change moves.
  - Node gave 2 where the rule now gives 1; no recorded Node call reaches such a case, so no parity test changed.
  - `channels`, `pareto` and `design` check and compute in one step, so a numerical `ValueError` there exits 2; `docs/stability.md` states it.
- **Found.** Two defects, for slice 6: `project_fmri_peaks` with `fwhm_mm=0` divides by zero (`core/models/cortical_prior.py`); `search --objective min_field_sensitivity20` becomes `default`, which the request check refuses (`cli/run.py`).
- **Checked.** Each change's test, seen to fail first; the lock test with two new mutations (a refusal's attribute, a kit check); `tests/cli/` whole; `mkdocs build --strict` for both sites. No page change, so no rule 7. No closure module is edited. The first gate refused the snapshot on two tests (the command line imported a worker module for the plugin reasons; a test read a capacity table the gate's tree has no base package for), both fixed. One independent review: one question (the exit code of a request refused in a batch, settled as above), two high (the gate; `prior` gave 1 to a file that is no summary), one medium (`pareto`'s malformed runs gave 1) and five low findings, all fixed or stated. The gate (see the commit).

### Slice 4 — known defects

- **Builds.** The eight items of "Left open, with an effect users see" that need no closure module, each with a test that fails first, where it can be shown on macOS.
  - The race in `PersonalHeadService.cancel` gets a test that loops until it shows the race, or the slice states why it cannot.
  - `SAME_STAGE_CODE` lives in the head builder's closure (`workers/build_head_package.py:95`), so under rule 2 it becomes a stated limit.
- **Settles.** The items not fixed enter `docs/stability.md`'s known limits, each with its reason.
- **Checked.**
  - The gate.
  - Rule 7 for the page items.
  - A capture in three forms, compared with `--rule formats` (nothing moves), if the slice edits `jobs/launch.py` or `jobs/worker.py` (rule 1).
- **Keys.** None.

**Result: done on 2026-12-16.**
- **Fixed, each with a test seen to fail on the old code:**
  - A worker that dies with no error line while plugins are selected names them and its signal or exit status, in the service (`jobs/design.py`, through `extensions.worker_death`) and on the command line (`cli/run.py`). The app reads the service's text with its catalog's existing template.
  - The kit labels the reference's own scene `scene standard64 (reference)`.
  - A conversion request, or a request for the plugin list, that the service's shutdown cancels is answered 503 (`STOPPING`) instead of ending in a traceback, whether it waits for the selection or for the run.
  - A writer's file name with a character the host's Unicode does not assign is refused (`unassigned`), on the host and the page alike; the rest of the gap is closed by Unicode's stability policies (`layout_files._writer_name_problem`).
  - A refusal line without a message is printed with its code, not `undefined`.
  - `PersonalHeadService.cancel` reads a build that has just ended from memory (`_record`), so the final record's rename cannot answer S4. The test makes the race certain (the disk read fails while the build is finishing) instead of looping until it shows.
  - The command line prints the service's refusals in English (`cli/english.py`): the app's `translateText` in Python, on the app's nine catalogs. The package carries copies of them in its resources directory, held equal by `python -m eeglayoutlab.cli.english --check`; they are not in `adapters.resources.NAMES`, whose module is in every worker's closure. With Node the two give the same English on the 4,700 texts of the catalogs, their templates filled and the edges. Only entries and templates translate: a text neither matches is printed whole (a path, a file name, a plugin's text are data), where the app would replace the phrases it knows. A system error's message is not translated. `ONE_FILE`, the command line's own text, is English. The error files keep the service's text. The command-line tests that read Chinese, and those that compare the standard error with the frozen Node command line's, now read English (`cli_support.node_in_english`).
- **Stated limits** (`docs/stability.md`): `SAME_STAGE_CODE` (the builder's closure); a dying worker with several plugins names them all; a name with an unassigned character is refused even where it would be its own file; a joint search's refusal names no head; a text the catalogs do not know stays Chinese.
- **Checked.** The tests of the changed modules; `check-coordinate-plugins` and `check-i18n` on the page side; typecheck and lint; the gate. One independent review: one high finding, an edit to `adapters/resources.py`, which is in every worker's closure and would have moved every key, reverted before any commit; the command-line tests still reading Chinese; a medium finding, text that is data being translated; six low ones (a spawn error blamed on the plugins, a cancel during the selection, the summary's failure line, two comments, the wording of several plugins). All fixed. No closure module and neither `jobs/launch.py` nor `jobs/worker.py` is edited, so no capture.

### Slice 5 — plugin API 1.0.0, the key change

- **Builds.**
  - **The version.** `API_VERSION` is `'1.0.0'`, and so is the web app's `PLUGIN_API_VERSION`, held equal by `check-plugin-options.mjs`.
  - **The range `>=1.0.0,<2.0.0` everywhere the plugins declare one:**
    - the three examples, whose own versions become 1.0.0;
    - the test plugins and their support files;
    - the options corpus, written again with its `--write`;
    - the docs and the docstrings.
  - **Refusal of an old range.** A plugin whose range excludes 1.0.0 is refused `api_incompatible`, with a message telling its author to declare `>=1.0.0,<2.0.0` (Q7).
  - **0.5.0's records stay readable (Q13).** A reader of a stored record checks the stored declaration's grammar, form and digests as before, but not its `api` range against the running version. Probes and selections still check the range. The 0.5.0 record fixtures (`contracts/fixtures/plugin-records/`) stay byte for byte; new fixtures are added for 1.0.0.
  - **The capture rule.** `tests/regression/whole_outputs.py --rule one-zero` lets only `eeglayoutlab.plugins` move, in exactly the identities whose closures hold it.
- **Tests.**
  - The refusal of a 0.1 range, and its message.
  - At 1.0.0, a 0.5.0 record that used a plugin is listed, opened, bundled, delivered and simulated.
  - The kit's `check_api_range`; the examples in three forms, with their real-data records.
- **Checked.**
  - Rule 1 against `s14`, in three forms:
    - `--rule one-zero`: design and v2 move; editor, head, joint, radius and v1 are equal throughout;
    - `--rule transition` from `s4b` still holds;
    - the texts without identities equal `s14`'s.
  - Rule 7 for the pages, with a browser check that a ready plugin is offered.
- **Keys.** This is the whole key change from 0.5.0 to 1.0.0 (Q4), and the CHANGELOG states it:
  - design and v2;
  - native forward fields, which are solved again where a layout needs a direct solve;
  - the entries of plugins, whose declared ranges change.

**Result: done on 2026-12-16.**
- **Built.**
  - `API_VERSION` and `PLUGIN_API_VERSION` are `1.0.0`. The range `>=1.0.0,<2.0.0` is in the three examples, which are themselves 1.0.0, in the test plugins and their support files, in the options corpus (written again with `--write`), in the docs and in the docstrings. `adapters.extensions.options.API_RANGE` derives the range from the running version.
  - **Refusal of an old range (Q7).** The refusal tells the plugin's author the range to declare in three places. A declaration's message reads `api >=0.1.0,<0.2.0 does not accept this interface, 1.0.0: a plugin for it declares api = ">=1.0.0,<2.0.0"`. The kit's `check_api_range` ends `declare '>=1.0.0,<2.0.0'`. A selection refused for its range has the detail `declaration api_incompatible >=1.0.0,<2.0.0`, from the service, the command line and the Python API (`jobs.extensions._declaration_detail`, in `checked_selection` and `refuse_unready`). Another refused declaration keeps the detail `declaration`.
  - **Records of 0.5 (Q13).** `check_declaration(..., stored=True)` checks a stored declaration's grammar, form and digests but not its range against the running interface; `validate_design_result` is its one caller with `stored=True`. Probes, kept answers and selections still check the range. The 0.5.0 fixtures are unchanged byte for byte; `contracts/fixtures/plugin-records/1.0/` holds the 1.0.0 ones, which differ only in the range, the declarations' digests and the keys.
  - **Capture rule.** `--rule one-zero` (`ONE_ZERO_MODULES = ('eeglayoutlab.plugins',)`, `must_move=True`).
- **Departures.**
  - The plan named only the declaration's message for Q7. The review found that a refused selection said only `refused, declaration`, so a user running `evaluate` with a 0.5 plugin was not told the range. Its detail now names the range. This changes the text of the public `PluginSelectionError`, though no key moves, since `jobs/extensions.py` is in no closure.
  - The worker's own check at load (`adapters/extensions/running.py`, in every closure) is left as it was. A selection refuses an old range before any worker starts.
- **Checked.**
  - **Tests.** 1,408 passed and 1 skipped in the plugin, record, key-matrix, freshness, metric, noise, option-value, command-line, surface and provenance tests. The 0.5 records are listed, opened, compared, bundled, delivered and simulated at 1.0.0. With `stored=True` removed from `design_result`, 19 of those 31 record tests fail. New tests cover a 0.1 range through every live path: selection, catalog status, probe and kept answer.
  - **Pages.** Typecheck, lint, `test:i18n`, `test:fast` (726 passed, 1 skipped) and the build pass. `check-plugin-conditions.mjs` reads the 1.0.0 records and holds that a 0.5 range is not offered.
  - **Browser check.** On a scratch root with four test distributions, a plugin declaring 1.0's range is offered on the coordinate page: `s9.blend` as a noise model, and `s9.balance`, `s9.count` and `s9.dense` as metrics. Those still declaring 0.5's range are listed `refused`, `declaration`, `api_incompatible` at `api`, and are not offered. The two records computed under 0.5 are listed and opened. The console shows no error.
  - **Capture, in three forms against `s14`.** Each form gives 118 of 118 cases, 4 of 4 examples and the prior fit, bit for bit, and its texts without identities equal `s14`'s.
    - `--rule one-zero`: 17 of 17 formed identities follow the rule (design 8 and v2 2 move; editor 1, head 2, joint 1, radius 2 and v1 1 are equal), and 69 of 69 captured ones (design 49 move; head 1, joint 1 and radius 18 are equal).
    - `--rule transition` from `s4b` (formed) and `s4a` (captured) still holds.
    - `s14` against itself under `--rule one-zero` fails, 10 of 17, so the rule does require the move.
  - Both documentation sites build with `--strict`. The lock and the corpus pass `--check`.
  - **Review.** One independent review raised one question: should a refused selection name the range? Q7 says yes, so it is done. It also found one medium issue (the docs said every refusal names the range) and five low ones. The low ones were: no test of the live paths; the key change filed under "Changed", without `St`; the API version in `python-api.md`; records under a noise plugin are not simulated; a stale comment. All are fixed.

### Slice 6 — release metadata and wording

- **Builds.**
  - **`pyproject.toml`:** `readme`, `authors`, `[project.urls]`, and classifiers (Development Status 5, licence, Python 3.11 to 3.13, operating systems).
  - **The conda form keeps Python `<3.12` (Q11).** CI's rattler-build moves to the version verified locally.
  - **Actions:** third-party actions are pinned by commit. The release checklist gains a step to refresh the pins; there is no dependabot (Q11).
  - **Wording:**
    - "1.0" that meant 0.4.0, in the documents and in the 18 non-closure source files. 0003's nav title becomes "Identity change (0.4.0)", and its note at line 5 covers the older comments.
    - "Reserved for 1.0" in `0001-own-projection.md` and `forward/projection.py`.
    - `CONTRIBUTING.md:74, 121`.
    - The v0.2.0 data asset in the four install pages, which now point to the published packages (or to `quickstart`).
    - The nav's "Legacy Node host (until phase 4)".
  - **Departures** recorded in the documents they depart from:
    - 0004's redirects stay through 1.x (Q3), as a dated note in 0004;
    - the 1.0 needs that Q9 and Q10 do not keep, as a dated note in 0006's "Phasing".
  - **`core/pareto.py`'s `__all__`** lists its own names only, and its forwarding test goes. `core` is not public, so this needs no decision.
  - **The two defects slice 3 found:** `project_fmri_peaks` with `fwhm_mm=0` (a division by zero), and `search --objective min_field_sensitivity20` (an alias the request check refuses).
- **Tests.** The lock test, and the tests of `core/pareto.py`'s users.
- **Checked.** The gate; `mkdocs build --strict` for both sites; `prepare_release.py --check`; a local rattler-build of both recipes with CI's new version, and `run_test.py` in the built package.
- **Keys.** None. The six closure modules keep their comments (Q4).

**Result: done on 2026-12-16.**
- **Built.**
  - **`pyproject.toml`:** `readme`, `authors` (the name, as `CITATION.cff` gives it), five `[project.urls]` and nine classifiers. There is no licence classifier: setuptools 84 refuses one next to the `GPL-3.0-only` expression, which already declares the licence.
  - **Actions:** the 54 `uses:` lines of the eight workflows are pinned to the commit of the newest tag of their major version (11 actions), with the tag in a comment. Each pin is today's commit of its major tag, so CI runs what it ran. The release checklist refreshes the pins before the push (Q11).
  - **Wording:**
    - "1.0" that meant 0.4.0 in 21 modules of `src/eeglayoutlab` outside the closures, and in 0001 and its phase 2 plan;
    - 0003's nav title and its note;
    - "Reserved for 1.0" in 0001-own-projection and `forward/projection.py`;
    - `CONTRIBUTING.md:74` and `:121`;
    - the nav's Node host entry;
    - the departure notes in 0004 (Q3) and in 0006's Phasing (Q9, Q10).
  - **`core.pareto.__all__`** lists its six names; the tests that took the comparison's names from it take them from `core.decision`.
  - **The two defects.**
    - `api.project_fmri_peaks` holds mappings to a table's limits and names the peak and value it refuses. A kernel of 0 divided by zero; kernels of 1 mm, −12 mm or 120.5 mm gave a prior.
    - `search --objective min_field_sensitivity20` is `min`.
- **Departures.**
  - **rattler-build.** CI keeps 0.35.5 for now (moved to 0.81.0 on 2026-12-16, after slice 7: see its Result). Moving it needs a local build of both recipes with the new version, and that build needs about 4 GB of conda-forge packages, which waits on the maintainer's word; the last local build (0.81.0, 2026-11-23) predates the recipes' changes since.
  - **The v0.2.0 data asset pages move to slice 7.** The packages are not published yet: every `urls` is empty, and `scripts/setup_local.py` still fetches the v0.2.0 asset. Pointing the pages at published packages now would make them wrong.
  - **`jobs/launch.py` keeps its "1.0".** An edit to it needs a capture (rule 1), and 0003's note names it with the six closure modules.
  - **The tests and the web app keep "1.0"** in their comments; 0003's note says so.
- **Checked.**
  - The tests of the changed modules: the API surface (with the seven peak refusals and the 120 mm kernel), pareto's layers, the fMRI layers, the objective names, the lock, CI tiers, the recipe and resources, the examples and delivery (144 and 127 passed).
  - A wheel built with the pinned setuptools 84.0.0 carries the new metadata. `prepare_release.py --check` reports nothing new.
  - The YAML of the eight workflows parses, and every pin was checked against its tag with `gh api`.
  - Both documentation sites build with `--strict`.
  - No changed module is in a closure, and `jobs/launch.py` and `jobs/worker.py` are unchanged, so no capture.
  - **Review.** One independent review found no blocking question, two medium findings and eight low ones, all fixed:
    - medium: 0003's note claimed the web app's and the tests' comments too, and this plan did not record the slice's departures;
    - low: "0.3" where `/1` was older; the peak refusal quoting the kernel whatever failed; a weakened test of the pareto layers; the pin step's `actions/cache` and tag order; the Node API's tag; a key statement in 0001 without 0.3.0's exception; the API page's wording; the CHANGELOG's order.

### Slice 7 — 1.0.0

- **Builds.**
  - **Version:** 1.0.0 in the seven fields, `run_test.py`, `release.yml` (dry-run tag and mike `1.0`), `SECURITY.md` (1.0.x) and `README.md`.
  - **Documents:** "provisional" leaves `docs/python-api.md`, `docs/plugins.md`, both manuals and `api.py`'s docstring, and `docs/stability.md` says the surface is frozen.
  - **`CHANGELOG.md` `## 1.0.0`:**
    - what is public;
    - what changed in slices 3 to 6;
    - the key change of slice 5, under "Scientific and identity changes".
  - **`docs/release-checklist.md` for `v1.0.0`,** with the maintainer's gates (Q9).
  - **`prepare_release.py`** accepts a package without URLs when the index marks it unpublished, as the IXI heads are until U20 (Q9).
  - **The data asset pages (from slice 6).** Once the Ernie packages are published, the pages that offer the v0.2.0 asset `eeglayoutlab-data-v1.tar.gz` point to them: `README.md`, `data/README.md`, `docs/installation.md` and `docs/source-installation.md` with their `.zh-CN` twins, `docs/data-and-reproducibility.md`, `docs/reproduce-softwarex.md`, `docs/getting-started.zh-CN.md`, and `scripts/setup_local.py`, which fetches it.
- **Order:**
  1. Astra tests the whole frozen surface, as it tested 0.5.0.
  2. Its defects are fixed, each with a test.
  3. The captures and rules are run on the final tree.
  4. The gate, then the commit.
- **Checked.**
  - Rule 1 in three forms; `--rule one-zero` against `s14`; `--rule transition` from `s4b`; the examples in three forms.
  - `mkdocs build --strict`; `prepare_release.py --check` `[READY]`.
- **Keys.** As slice 5; nothing more.

**Result: done on 2026-12-16.**

- **Built.**
  - **Version 1.0.0** in the seven fields, `run_test.py`, `release.yml` (dry-run tag `v1.0.0-dryrun`, mike `1.0` `latest`), `SECURITY.md` (1.0.x) and `README.md`. `CITATION.cff` is dated 2026-12-16; the maintainer checks the date on the day.
  - **The frozen surface in the documents.** "Provisional" leaves the API and plugin pages, both manuals and `api.py`'s docstring; the stability page says the surface is frozen from 1.0.0.
  - **`CHANGELOG.md` `## 1.0.0`** opens with what is public and what is not (Q2, Q3).
  - **`docs/release-checklist.md` for `v1.0.0`:** the tags `v0.4.0` and `v0.5.0` first, every CI tier green on the release commit, and the Ernie packages published with their URLs in the index (Q9). conda-forge, the IXI heads, Safari and PyPI are not gates.
  - **`prepare_release.py --check`** reports `[READY]` only once `base`, `scalp-node-table` and `head-ernie_xh` have an https URL in `data/packages.json`; until then, one `[NEXT]` names them. `eeglayoutlab data build --unpublished NAME` leaves a package that is not published yet, an IXI head, without a URL.
  - **Astra tested the whole frozen surface** (60 cases) in four groups, each in a scratch clone of the QA root: the command line, the Python interface, the plugins and their kit, and the formats, the environment and identity. 40 cases found a defect: 14, 13, 4 and 9.
    - Four fixers fixed them, each in files of its own, each defect with a test that failed before its fix. The CHANGELOG lists them under "The whole surface tested before the freeze".
    - The worst three were these. A batch of two request files of one name kept one outcome. `evaluate` with request files ignored the options of `--design`, so a run could compute another condition than the one asked for. Ctrl+C left the worker running and printed a traceback.
    - One more fix came from a fixer's note: `data install MANIFEST` ignored an `EEG_REPOSITORY_ROOT` that cannot be used.
  - **The decisions the defects needed**, made by the exit-code rule:
    - a study refuses a head that is not installed before any case runs (2);
    - a recording that cannot be read is refused before any runs (2);
    - `--data-prior` takes independent noise, and a request it conflicts with fails alone (1);
    - an argument after `--version` or `help` is refused (2);
    - `-h` in a value position is help;
    - `root=''` is the default root;
    - `baseline_floor` is a finite number from 0 to 1 (0 gives regions the gains' lower limit, which the prior check takes);
    - the API's plugin-bounds refusal is the command line's, its role included.
  - **The lock** records exit 2 for `version` and `help`, and `extension/1` as a value of a `format` member (`format_values`), not a schema. `tests/test_public_results.py` holds the documented members of the results, which the lock does not hold. `contracts/fixtures/history` keeps a 1.0 data index.
- **Departures.**
  - **The index marks no package unpublished.** Its format, `eeglayoutlab-data-index/1`, is locked. A package without a URL is unpublished, and `prepare_release.py` names the three that must have one (`PUBLISHED_FOR_RELEASE`).
  - **`[READY]` waits on the maintainer.** `prepare_release.py --check` reports every check OK and one `[NEXT]`: publish the three Ernie packages and write their URLs. It reports `[READY]` once they are published.
  - **The data asset pages (from slice 6) still wait on that publication.** They offer the v0.2.0 asset until the packages have URLs.
  - **rattler-build** stayed at 0.35.5 in CI (slice 6) until the maintainer's word; after the commit of this slice, both recipes were built locally with 0.81.0 and their tests passed, and CI moved to it (2026-12-16, a commit of its own).
  - **`plugins/__init__.py` changed again** (T12: a boolean in a `UserList`). It is the module `--rule one-zero` names, so the keys of design, v2 and the native cache differ from slice 5's capture and follow the same rule against 0.5.0. No other module of a closure changed.
  - **The 64 KiB limit applies to coordinate files only.** A design, a design table and a search run, which have no limit, are read whole; one real search run is 368 KB.
  - **Not run here:** the search case of `tests/test_public_results.py` (the data tier runs it) and the kit's matrix on installed plugins beyond the examples.
  - **Left as they are.**
    - Ctrl+C has two narrow windows: a worker spawned in the instant before its start returns is not stopped, and a second Ctrl+C while the first one's worker is awaited skips the final kill.
    - `baseline_floor` takes no `Decimal`, as no number of the API does.
- **Checked.**
  - **Rule 1 in three forms (capture `z7b`, on the tree after the review's fixes; `z7` before them gave the same).**
    - 118 of 118 cases, 4 of 4 examples and the prior fit are the recorded numbers bit for bit.
    - The texts without identities equal those of 0.5.0 (`s14`) and of slice 5, so the version 1.0.0 enters no record.
    - Texts and formed identities are equal across the forms.
  - **The key rules, in each form.**
    - `--rule one-zero` against `s14` holds. 17 formed identities: design 8 and v2 2 move; editor, head, joint, radius and v1 are equal. 69 captured: design 49 move; head, joint and radius are equal.
    - `--rule transition` holds from `s4b` (formed) and `s4a` (captured).
  - **Rule 7.** The page's typecheck, lint, `test:i18n`, `test:fast` (726 passed, 1 skipped) and build pass. No page changed beyond its version, so no browser check.
  - **Both documentation sites** build with `--strict`. `public_surface.py --check` passes.
  - **Review.** One independent review found no blocking question, two medium findings and six low ones, all fixed with tests but the two left above:
    - medium: `search --head ''` failed the request (exit 1) where the reference refuses a blank option (2); the check of booleans in the plugin value classes (T12) read an h5py dataset member by member and failed it, so an array-like of its own dtype is read as numpy reads it, as before;
    - low: `--answer-fd` with a number no descriptor can be still gave a traceback; `doctor --smoke` interrupted reported a calculation that did not match; `select_channels` took a prior file holding `null` as no prior; `--noise` with `--data-prior` without request files failed the request instead of refusing the options; a 0-d array as a landmark was a `TypeError`; the 1.0 data index fixture's description.

## Surface changes

Written by slice 2 on 2026-12-16 from Astra's reading (public files only, checked for local paths and names first), one independent agent's reading of the code, and A1–A6. Ordered by what a change would cost after 1.0. None needs a closure module, so none moves a key; S13 could only ride with slice 5.

**Decided on 2026-12-16: every item as recommended** (the maintainer: "全部按建议"). Slice 3 does S1–S12 (A5 after 1.0); S13 is left; S14 waits for 1.x.

- **S1. What a 1.x version may add to what exists** (both readers). `docs/stability.md` lets a minor version add a format or a version of one, but not whether it may add a member to a format version, a field to a plugin value or an entry to a frozen constant. `EvaluatedLayout` refuses any score set but exactly `SCORES` (`plugins/__init__.py`), so a new score would break plugin tests that build one.
  - *Recommendation: write the rule now.* Results, reports and values may gain members, and readers ignore members they do not know; inputs keep refusing unknown members. A plugin protocol never gains a required member (a new capability is a new protocol); a value class gains only optional fields with defaults; `SCORES` stays as it is through 1.x, and new scores go in a separate optional member. Documentation only.
- **S2. What a plugin's `capabilities: {}` means** (agent). Q7 expects plugin noise in search and studies as 1.x minors. If `{}` follows the host, a 1.0 noise plugin would start to be used there and change its numbers.
  - *Recommendation: `{}` means the 1.0 bounds* (`actions: ["evaluate"]`, `heads: ["ernie"]`); wider use needs the plugin to say so. Say too that `"ernie"` is the API's `head_id=None`, not `ernie_xh`. Documentation only.
- **S3. The refusal classes (A3)** (both). Export them, as the classes themselves, keeping their `ValueError` ancestry and `FormatRunError` under `PluginRunError`.
  - *Recommendation:* rename two misleading names before they freeze: `SelectionError` (plugin selection, beside `select_channels`) to `PluginSelectionError`, and `FormatError` (a plugin that is not a reader or writer; a bad coordinate file raises `ValueError`) to `FormatPluginError`, keeping the old names as internal aliases. Neither module is in a closure. Document and lock each class's public attributes (`reason`, `key`, `detail`, `package`, `geometry`, `event`), not its module or constructor. Give `CapacityRefusal` a `reason` (it has only a Chinese message for three refusals). Fix `MissingDataPackage`, which cannot be unpickled (its `args` hold the message only), as the separate processes `docs/python-api.md` recommends need.
- **S4. One rule for exit codes** (both). Today a crash, a failed `prior` fit and a write failure after computing all exit 2 ("refused") in the science commands (`cli/science.py`: every exception goes to `_error_exit`); a package that does not exist exits 1 for `data install` and `data remove`, a distribution that does not exist exits 2 for `plugins enable`; `examples run` gives 1 to "an example did not run" and 2 to "a step failed".
  - *Recommendation: one rule for every command: 0 done, 1 failed while working, 2 refused before starting.* So: an unexpected exception exits 1, `prior`'s failed fit exits 1, `data install` and `data remove` of an unknown package exit 2, `examples run`'s two cases are told apart by that rule. Scripts that test these codes must follow; after 1.0 they could not change.
- **S5. Abbreviated options** (agent). argparse takes any unambiguous prefix (`doctor --js`, `quickstart --ver`), so a new option in 1.x could break someone's abbreviation, and the lock cannot see that.
  - *Recommendation: refuse abbreviations* (`allow_abbrev=False` in the command line's, the data commands' and the kit's parsers).
- **S6. `project_fmri_peaks` reads a `str` as the table's text** (agent); every other function reads a `str` as a path.
  - *Recommendation: keep it and document it.* It is documented, a `Path` already works, and changing it would make 0.4 and 0.5 callers who pass text fail.
- **S7. Booleans taken as numbers** (Astra). `summarize_recording(epoch_s=True)` runs one-second epochs; region indices and `seed_index=False` are taken as 1 and 0. Plugin options already refuse booleans.
  - *Recommendation: refuse a boolean wherever a number is asked for.* Only calls that relied on the coercion change.
- **S8. Maintainer tools in the public surface** (agent). `data build` (its `--version` and `--out` differ in meaning from the other commands', and it writes `eeglayoutlab-data-catalog/1`, which is not in the formats table) and `examples run --update-expected`.
  - *Recommendation: declare them not public* in `docs/stability.md` and leave them out of the lock.
- **S9. The conformance kit's surface** (both). `audit` yields a private class (`resolver.Finding`); the finding codes and the check names of the kit's answer (`eeglayoutlab-plugin-kit/1`) are not locked; `check_declaration` takes `name` by position where the other checks take it by keyword.
  - *Recommendation:* make `Finding` public with `code` and `message`; lock the finding codes and the check names; make `name` keyword-only (the examples never pass it by position); document the kit's answer, `--answer-fd` and `--seconds`. Consumers accept checks they do not know.
- **S10. The command line's own files** (both). The request files of `evaluate` and `search` are documented through the private HTTP contract; `<name>.error.json` carries only the message; `doctor --json` names its schema but not its members.
  - *Recommendation:* document the request files and `doctor --json`'s members on their own; add `reason` to the error file where the refusal has one.
- **S11. Documentation only** (both, A1, A2, A6). Search's camelCase `layout` and its ten members (A1, keep), and that search says `metrics` where an evaluation says `nominal`; placement, export and the fMRI summaries' members (A2), marking descriptive ones as open; which version a function writes (`design-evaluation/2` without plugins, `/3` with); the caches' formats as Q5's; each refusal's reasons by operation; the defaults that `None` stands for (64 electrodes, 4 mm, 200 draws, `rho` 0.25); `radius_mm`'s two meanings; a table from command-line options to request members; the phrase "public message" in `docs/python-api.md` (A6).
  - *Recommendation: write them all.*
- **S12. `__version__` and help (A4, A5).**
  - *Recommendation:* A4 yes, read lazily through the code version so that it equals `--version`, and locked by hand. A5 after 1.0, since help text is not public.
- **S13. Plugin value names** (agent). `regions` against `region_indices` elsewhere; `HeadPoints.frame` `'ernie_native'` against the design's `'ernie_native_mm'`. Only slice 5 could change them, since every 0.5 plugin edits its `api` range then anyway.
  - *Recommendation: leave them.* Low value, and every plugin would have to change code, not just its range.
- **S14. Later, as 1.x additions** (agent). `data install X --data-dir D` is refused where `plugins enable X --data-dir D` works; `serve` has no `--data-dir`; the two prefixes of the environment variables; whether the data directory's default place is public (it is not, as written).
  - *Recommendation: leave them for 1.x;* each is an addition.

## The maintainer's steps

- **Now, or before slice 1 (recommended, not required).**
  1. Push `b6a3e18` and `7f50817`.
  2. Seed the CI data cache (`data.yml`, `seed_cache`), and let every tier run on that push.
  3. Tag `v0.4.0` on `907fb55`.
  4. Tag `v0.5.0` on the pushed `7f50817`, so that the adversarial round's fixes, and their key change, are in 0.5.0.
- **Before the 1.0.0 tag (Q9).**
  - Every CI tier green on the release commit, none skipped.
  - The packages built from Ernie published: `base`, `scalp-node-table` and `head-ernie_xh`, and the two skull tables once their archives are written (`docs/release-checklist.md`, section 2). Their URLs enter `data/packages.json` and its resource copy (`python -m eeglayoutlab.adapters.resources --write`) in a commit of their own. On 2026-12-16 the maintainer chose a GitHub Release over Zenodo (no DOI): the three are the assets of `data-1.0.0`.
  - Before pushing `v0.4.0` and `v0.5.0`, disable `release.yml` and `package.yml`: a tag runs the workflows of its own commit, and those of `907fb55` and `7f50817` would deploy the old documentation as `latest` and draft a release (`docs/release-checklist.md`, section 5, step 2).
- **Not gates:** conda-forge (U22, which waits on cortech upstream), the IXI heads (U20), Safari, PyPI.

## Decisions

| # | Question | Decision (the recommended default) | Reason |
| --- | --- | --- | --- |
| Q1 | What 1.0 freezes | The Python API (`eeglayoutlab.api`). The plugin API (`eeglayoutlab.plugins` and `.testing`, `python -m eeglayoutlab.plugins.testing` and its answer, the entry-point groups, the declaration's grammar and reason codes). The command line (commands, options, exit codes, result files, `doctor --json`, `--version`). The documented environment variables. The formats a user keeps or exchanges (designs, results and records, bundles, priors, data-package manifests). Not public: the data directory's and workspace's layouts (use the commands), `python -m eeglayoutlab.workers.*`, the human lines of `plugins check`, and page addresses. | What users script against or keep. |
| Q2 | The HTTP API | It stays the web app's own: documented and versioned by `X-EEG-API-Version`, but outside semantic versioning, so a minor version may change it. | Session cookie and CSRF tie it to the page, which reloads on a new version; the schema covers 16 of about 86 operations. Alternative: freeze it too, at the cost of every web change being an API change. |
| Q3 | What 1.0 removes | Nothing users can see. The readers of every released format, `workspace import-legacy`, `data install MANIFEST`, `--no-compose` and 0004's redirects stay through 1.x. | 0001 section 8 keeps every released version readable; removals buy users nothing. |
| Q4 | Keys from 0.5.0 to 1.0.0 | Only what the plugin version forces: design, v2 and native forward fields, and plugin entries. No other closure module is edited, and the stale "1.0" in six closure modules' comments stays. | Editor, radius, head, joint, v1 and personal keep their 0.5.0 keys. Native fields are solved again only where a layout needs a direct solve. |
| Q5 | What keys and numbers promise after 1.0 | They are not API. A minor version may change them, always with a CHANGELOG entry under "Scientific and identity changes". A stored result is never reused across such a change, and released records stay readable. | As 0.4 and 0.5 did it. |
| Q6 | Messages | The text and language of messages and progress are not API. Types, `reason` codes, exit codes and schema names are. | The product speaks Chinese by default and may change wording. |
| Q7 | Plugin API 1.0.0 | `API_VERSION` 1.0.0. A plugin whose range excludes it is refused, with a message naming the range to declare. None of 0006's open questions enter 1.0.0; they may come as 1.x minor versions. | A range means what it says; the provisional API promised nothing. |
| Q8 | When 1.0 is cut | No waiting period after 0.5.0. The slices start once this plan is accepted, and 1.0.0 is tagged when slice 7 is done and Q9's gates pass. | There are no outside plugin authors yet, so waiting brings no feedback. Alternative: a fixed period of 0.5.0 in use. |
| Q9 | The maintainer's gates for the 1.0.0 tag | `v0.4.0` and `v0.5.0` tagged first. Every CI tier green on the release commit, none skipped. The packages built from Ernie (`base`, `scalp-node-table`, `head-ernie_xh`, and both skull tables once their archives are written) published and their URLs in the index (a GitHub Release, `data-1.0.0`, as the maintainer chose on 2026-12-16 instead of a Zenodo DOI); the IXI heads follow in a later GitHub data release once U20 is settled. Not gates: conda-forge, the IXI heads, Safari, PyPI. | A 1.0 others can install from public sources. What depends on third parties stays out. This departs from U18's single record of all 15 packages, and from 0006's "Phasing", which lists conda-forge among 1.0's needs. |
| Q10 | Linux at 1.0 | Supported: macOS arm64 and Linux x86_64. Linux is checked by the CI tiers on the release commit: Fast checks, and the data tier's real-data tests within their recorded tolerances. Bit-for-bit same numbers stay a macOS rule. | This reverses F6 (the full suite on Linux before the release) and G6 (two trees compared on one Linux runtime), since no Linux machine is free. Alternative: run G6's comparison as a one-off workflow on a GitHub Ubuntu runner. |
| Q11 | Python and build tools | Source installs: Python 3.11 to 3.13, as CI tests. The conda form keeps 3.11 (`<3.12`) until the phase 3 precondition holds. rattler-build in CI is set to the version verified locally. Actions are pinned by commit and refreshed at each release, without dependabot. | Widening the conda form changes the keys of new installations. Dependabot would open branches on the repository. |
| Q12 | Review | 0006's rules: one independent review per slice. Astra reads the surface in slice 2 and tests the whole in slice 7. | The freeze is where an outside reading helps most. |
| Q13 | 0.5.0's plugin records at 1.0.0 | They stay readable. A reader of a stored record checks the stored declaration but not its `api` range; probes and selections check the range. | 0001 section 8; without it, every record 0.5.0 wrote with a plugin would be refused. |

## Cost

Seven slices remain, each with the gate, one review and a local commit: about 2 to 3 hours each, 1 to 1.5 days in all. Captures in three forms (about 25 minutes each) are needed in slices 5 and 7, and in slice 4 if it edits the worker code. Astra's two readings take about an hour each, with their fixes.

## Not in this plan

- The own projection ([0001](0001-own-projection.md)), which drops cortech. It changes numbers and keys, so it needs a plan of its own after 1.0.
- 0006's open questions: plugin noise in field scores, studies and the search; metrics elsewhere and in Pareto ranking.
- The server edition, PyPI and Windows.
- The maintainer's steps above, among them conda-forge (U22), the IXI licence (U20) and data publication (U18).
- A bit-for-bit Linux baseline, and the conda form on Python 3.12 and 3.13 (Q10, Q11).

## Risks

- **The audit may ask for many breaking changes.** Each is the maintainer's decision, and slice 3 takes only those accepted.
- **A frozen name may later be regretted.** Slice 2 is the last cheap moment; after 1.0, a rename waits for 2.0.
- **The CI tiers have never run in full** (G11). Their first run may show more Linux differences, like slice 0's.
- **Data publication is outside this plan's control,** and it gates the tag.
- **The baselines live in a scratch directory.** A wipe costs a capture again (about 25 minutes per tree).
- **Codex and Gemini edit `main` too.** Each slice diffs against its own base.
