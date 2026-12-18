# Command line

`eeglayoutlab` runs all nine scientific commands, the reproducible examples, and data-package management in pure Python without a browser or Node.js. Every run uses the same normalizers, result validators, Python workers, thread limits, and SHA-256 scientific identities as the web service—so request keys match the web service on the same installation—without touching the web service's queue, library, or projects.

In an installed Conda environment, run `eeglayoutlab` directly; in a source checkout, run `.venv/bin/eeglayoutlab`:

```bash
eeglayoutlab --help
```

Bare `eeglayoutlab`, `eeglayoutlab help`, `eeglayoutlab --help`, and `eeglayoutlab -h` all print the same complete public command-line summary and exit `0` (`eeglayoutlab version`, `--version`, and `-V` print the installed version; extra arguments after `help` or `version` are refused with exit `2`).

`--root DIR` names a source checkout (its `data/` packages, its records of 0.3 and earlier under `results/v2/`, its `.runtime/` interpreters, its built interface and documentation), defaulting to `EEG_REPOSITORY_ROOT`, else the checkout that holds the package. An installed Conda environment has no scientific root and needs no `--root`: the commands run on the package and its resources (the configurations, the Ernie atlas and mapping, the package index, the examples' inputs), read the data packages in the data directory and keep records there. The managed interpreter is `.runtime/simnibs-4.6.0/bin/python` if present, else `.runtime/compute-linux-64/bin/python`. Default Ernie searches resolve the compute interpreter in order: `--python`, `EEG_COMPUTE_PYTHON`, managed interpreter, Conda `bin/python`, or `python3`. `evaluate`, `study`, `eeg-summary`, `prior`, `search --head`, `design --reader` and `export --writer` prefer the managed interpreter when present: where the root has one, `--python` (like `EEG_COMPUTE_PYTHON`) sets only the interpreter of default Ernie searches, and these commands run in the managed interpreter whatever `--python` names.

## Commands

| Command | Input | Output |
| --- | --- | --- |
| `eeglayoutlab quickstart [WORKSPACE] [--root DIR] [--port N] [--static DIR] [--docs DIR] [--data-dir DIR] [--from URL\|DIR] [--from-root DIR] [--base-only] [--examples] [--verify] [--no-browser] [--cache-only] [--clear-interrupted]` | Optional workspace (defaults to current dir if already a workspace, else `~/eeglayoutlab-workspace`) | Installs/links missing model data, optionally runs `--verify` smoke checks, and opens the local web app on `127.0.0.1` |
| `eeglayoutlab doctor [--root DIR] [--static DIR] [--docs DIR] [--data-dir DIR] [--workspace DIR] [--python PATH] [--smoke] [--json]` | Optional root, static/docs/data dirs, workspace (auto-detects current dir or `~/eeglayoutlab-workspace` read-only without locking or creating files), or interpreter; `--smoke` runs Examples 1, 2, and 4 in a temp directory | Checks the root (a checkout, or the installed package), Python runtime, model data, static UI, package/record caches, and workspace assets/queue (`--json` emits `eeglayoutlab-doctor/2` with launch tokens redacted; `--smoke` verifies `1e-6` scores) |
| `eeglayoutlab serve [WORKSPACE] [--root DIR] [--port N] [--static DIR] [--docs DIR] [--no-browser] [--cache-only] [--clear-interrupted] [--no-plugins]` | Workspace directory (default: current directory) | Serves the web app and `/docs/` (if built) on `127.0.0.1` with session + CSRF protection; `--static` and `--docs` default to the checkout's `webapp/dist/client` and `site`, or in an installed environment to `$PREFIX/share/eeglayoutlab/web` and `docs`; `--no-plugins` lists and offers no [plugin](plugins.md), whatever is enabled |
| `eeglayoutlab plugins [--refresh] [--root DIR] [--python PATH] [--data-dir DIR]`, `plugins enable\|disable DISTRIBUTION`, `plugins check DISTRIBUTION [GROUP NAME]` (`GROUP`: `noise_models`, `metrics`, `coordinate_formats`) | A [plugin](plugins.md) distribution installed in the interpreter that computes (the evaluation and search interpreters of the root, or `--python`) | Lists each environment's plugins with their status (`ready`, `disabled`, `refused`) and reason; enables or disables a distribution in each environment that has it (`extensions/enabled.json` in the data directory); `check` runs the conformance kit (`kit <check>: ok\|FAIL` lines, then `PASS` or `FAIL`). Exit `1` when an environment cannot be probed or a check fails, `2` for a request that cannot be done (`not_installed`, `not_enabled`, …) |
| `eeglayoutlab workspace import-legacy [WORKSPACE] [--root DIR] [--queue-directory DIR] [--dry-run]` | Legacy Node queue directory (default `R/results/web-service`; without a checkout, `$PREFIX/share/eeglayoutlab/root/results/web-service` while an older installation's records of 0.3 and earlier are there, else `--queue-directory` is required) and target workspace | Verifies checksums and copies legacy projects, robustness studies, and completed signal records into the workspace |
| `eeglayoutlab design FILE... --out DESIGN.json [--name NAME] [--regions N] [--unit U] [--root DIR]` | BIDS pair (Ernie native, MNI, or digitized landmarks), `.elc`/`.sfp`, 10-05 label list, layout CSV, design JSON, or completed search run of 8–63 channels or of 64 balanced channels (a 64-channel `adaptive` run is refused). `--regions 1\|2\|3\|4\|6` assigns balanced regions (≥ 2/region) when absent; `--unit mm\|cm\|m` sets `.sfp` units | `eeg-electrode-design/1` with electrode names and source metadata |
| `eeglayoutlab design FILE... --reader NAME [--reader-options JSON] --out DESIGN.json [--name NAME] [--regions N] [--python PATH]` | 1–16 files of ≤ 64 KiB, read by an enabled coordinate-format [plugin](plugins.md) in the evaluation interpreter (the root's managed interpreter when it has one, else `--python`) within 30 s (not with `--unit`) | The design, its `source_metadata` an `electrode-coordinate-source/4` (the plugin, its options, each file's SHA-256); exit `2` when refused before the plugin runs, `1` when it fails once it runs |
| `eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --format F --out-dir DIR [--labels yes\|no] [--root DIR]` | `DESIGN.json` or any completed `8–64` channel `radius-search` result JSON | `bids`, `mni`, `mne` (`.elc`), `eeglab` (`.sfp`), or 2D `svg` (`--labels yes\|no`) |
| `eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --writer NAME [--writer-options JSON] --out-dir DIR [--python PATH]` | As `--format`, written by an enabled coordinate-format [plugin](plugins.md) instead, in the evaluation interpreter as for `design --reader` (not with `--format` or `--labels`) | 1–16 files, every name checked before any is written, and refused (exit `1`, nothing written) when the file system of `DIR` holds two of them as one file; files of those names in `DIR` are replaced |
| `eeglayoutlab evaluate REQUEST.json... --out-dir DIR [--data-prior PRIOR.json] [--root DIR] [--python PATH]` | Evaluation [request files](#request-files): a request, or a `design-submission/1` envelope that names its electrodes; computed in the evaluation interpreter (the root's managed interpreter when it has one, else `--python`) | One `<name>.result.json` per request |
| `eeglayoutlab evaluate --design DESIGN.json --radius 6 --seed 42 --out-dir DIR [...]` | Design + flags: `--action evaluate\|perturb`, `--noise iid\|spatial_10\|spatial_20\|spatial_40\|brain_background`, `--conductivity skull_x0.5\|skull_x2`, `--head ID`, `--robustness standard/1\|standard/2` (64: `standard/1`; 8–63: `standard/2`), `--data-prior PRIOR.json`, `--min-spacing MM` (0.01–12 mm in steps of 0.01, default 4; cross-head enforces 0.75×), `--noise-plugin NAME [--noise-options JSON]` (an enabled noise-model [plugin](plugins.md) instead of `--noise`), `--metric NAME [--metric-options NAME JSON]` (an enabled metric plugin; repeat for up to 8). Plugins: `evaluate` on Ernie only, not with `--conductivity`, `--head`, `--robustness` or `--data-prior` | `request.result.json` (`design-evaluation/3` when a plugin is selected) |
| `eeglayoutlab search REQUEST.json... --out-dir DIR [--data-prior PRIOR.json] [--time-limit SECONDS] [--root DIR] [--python PATH]` | Search [request files](#request-files) (optional top-level `time_limit_seconds`; `--time-limit` overrides all) | One `<name>.result.json` per request |
| `eeglayoutlab search --regions N --radius MM --mode M --out-dir DIR [...]` | Inline search flags: `--mode whole_surface\|low_hair\|preset`, `--masks CODE,...`, `--electrodes 8\|12\|16\|24\|32\|48\|64` (default 64), `--allocation balanced\|adaptive`, `--objective min\|composite\|field`, `--noise ...`, `--min-spacing MM` (0.01–12 mm in steps of 0.01, default 4) (checked against `configs/radius_capacity.json`), `--seed-index 0–9` ([method details](method-details.md#search-seed-index)), `--head HEAD_ID` (installed `head-<id>` packages only, not personal heads; no `--data-prior`; [searching on another head](model-and-metrics.md#searching-on-another-head)), `--data-prior PRIOR.json`, `--time-limit SECONDS` | `search.result.json` |
| `eeglayoutlab eeg-summary RECORDING... --out-dir DIR [--band 1,40] [--epoch 2] [--label TEXT] [--root DIR] [--python PATH]` | EDF/EDF+C, BDF, BrainVision `.vhdr`, or EEGLAB `.set` recordings (read in place) | One `<name>.summary.json` (`eeg-covariance-summary/1`) per recording; `--label` names the summary of a single recording and is refused with several |
| `eeglayoutlab prior SUMMARY.json\|DIR... --out PRIOR.json [--root DIR] [--python PATH]` | Single-band covariance summaries or directories | `eeg-data-prior/1` with region gains, noise, and leave-one-out summary |
| `eeglayoutlab channels SUMMARY.json\|DIR... --out SUBSET.json [--test FILE,...\|DIR] [--prior PRIOR.json] [--counts 8,16,24,32] [--draws 200] [--seed 1] [--figure FIGURE.svg]` | Training summaries, optional held-out test summaries, and optional prior (fitted without the test recordings: a prior fitted on one is refused, matched by SHA-256) | `eeg-channel-subset/1` + optional SVG error curve |
| `eeglayoutlab pareto RUN.result.json... --out PARETO.json [--objectives LIST]` | `evaluate` and `search` results from one evaluation condition (`--head` searches group with that head; under a plugin noise model, also one plugin code, its `identity_sha256`). Objectives (default `field,sensitivity,localization`): `field`, `sensitivity`, `localization`, `p90`, `area`, `electrode_count`, `dropout`, `dropout_eighth`, `impedance`, `replacement`. Runs differing only in `--seed-index` merge into one row with mean, `seeds`, `files`, and `ranges` | `eeglayoutlab-cli-pareto/1`: Pareto rank, dominating count, values, and excluded files |
| `eeglayoutlab study STUDY.json --out-dir DIR [--root DIR] [--python PATH]` | Robustness study JSON (`noise_seeds`, `grid_displacements`, or `heads`) | `study.json` (case summaries + quantiles) and `cases/NN.result.json` |
| `eeglayoutlab examples run [--root DIR] [--out-dir DIR] [--python PATH] [--skip-cross-head]` | Runs `examples/` and checks all 39 scores against `examples/expected.json` within `1e-6` (`--skip-cross-head` runs 1, 2, 4; Linux also needs `scalp-node-table`; `--update-expected` is a non-public checkout-only maintainer flag that rewrites `examples/expected.json`, whose copy in the package `python -m eeglayoutlab.adapters.resources --write` then updates) | `examples/outputs/` in a checkout, or `./eeglayoutlab-examples` in Conda, where the inputs are the package's copies and an `--out-dir` inside the environment is refused |
| `eeglayoutlab data [--data-dir DIR] list\|verify\|install\|compose\|remove` | Data packages from `data/packages.json` (`--from URL\|DIR` for mirror; installed packages are read in the data directory, `--compose` also links them into a checkout, and the installed environment refuses `compose`; `data build` is a non-public checkout-only maintainer tool; [data packages](data-packages.md)) | Verified read-only packages in user data store |
| `eeglayoutlab help \| --help \| -h`, `eeglayoutlab version \| --version \| -V` | None (extra arguments exit `2`) | Complete public command-line summary (`help`/`--help`/`-h`/bare `eeglayoutlab`) or installed version (`version`/`--version`/`-V`) |

The request files of `evaluate` and `search`, the request each command-line option sets, and the error file are described below; coordinate formats are in [coordinate file interface](coordinate-file-interface.md). In a batch of `evaluate` or `search`, `<name>` is the request file's name without `.json` (`request` for `evaluate --design`, `search` for an inline search); two request files of one name, ignoring case, would write one file and refuse the run (exit `2`). A failed request writes `<name>.error.json` ([error files](#error-files)), with its message on stderr as `failed: <message>`; a failed recording of `eeg-summary` or case of `study` is reported on stderr, and in `study.json` for a case.

`eeglayoutlab doctor` performs strictly read-only storage and workspace inspection: it never acquires `.eeglayoutlab/lock` (so it runs safely alongside an active `serve` instance), never creates directories, and always omits `runtime.json` launch tokens from both terminal and `--json` (`eeglayoutlab-doctor/2`) outputs. It checks that the data directory (`--data-dir`, else `EEGLAYOUTLAB_DATA_DIR`, else the platform's default) can be written, since the service keeps its records and caches there; the root is only read, so a read-only root is not a failure. `--data-dir` also names the directory whose packages and records it counts. The records that 0.3 and earlier kept under a checkout's `results/v2/*_jobs`, or that an older installation left in `$PREFIX/share/eeglayoutlab/root/results/v2`, which the library lists read-only, are counted apart (`[INFO] Records of 0.3 and earlier: …` when there are any; `legacy_records` in the JSON). Passing `--workspace DIR` explicitly exits `1` if `DIR` is missing or holds an unreadable workspace marker or `queue.json`; omitting `--workspace` reports `[INFO]` with `0` failures when no workspace exists yet.

`--time-limit SECONDS` sets the wall-clock safety net for `search` (`30–900`, default `135`; rejected by `evaluate`). Because searches stop at a fixed work budget ([method details](method-details.md#local-layout-search)), the limit only triggers on slow runs and does not enter the request or cache key (worker timeout scales as `180 s + max(0, limit - 135 s)`). A cut search still writes its result file, prints a warning on stderr, and exits `0`.

## Exit codes

Each command's exit codes are part of its public surface ([stability](stability.md)). One rule holds for every command: `0` when it is done, `1` when it failed once its work began, `2` when it was refused before it began (a usage error, an input that cannot be read or is refused). In `evaluate`, `search` and `eeg-summary` each request or recording is part of the work: one that the checks refuse, by a plugin that cannot be used too, is its own failure (`1`, its error file, or its line on stderr for a recording), wherever it is in the batch. What is checked before the first one runs refuses the whole command (`2`, nothing written): a request file or a recording that cannot be read (missing, a folder, not readable), two that would write one file, an option that is refused (`eeg-summary`'s `--band`, `--epoch` and `--label` among them); in `study` a root without the base model data (the message names the package `base` and the command that installs it), and a case that cannot be prepared (a head that is not installed, a condition or an input), wherever the case is. An unexpected error exits `1` too, with its message, or a traceback where the command has no message for it. Top-level help (bare `eeglayoutlab`, `help`, `--help`, `-h`) and version (`version`, `--version`, `-V`) exit `0` (or `2` when given extra arguments). A command interrupted (Ctrl+C) is a failure of its own, not one of its outcomes: `evaluate`, `search`, `study`, `eeg-summary` and `prior` stop the worker that runs (its whole process group) and wait for it, print `interrupted` on stderr and exit `130`, as a shell reports a command that SIGINT ended. The request, recording or case that was running writes nothing, and an interrupted `study` writes no file. `data install` stopped by Ctrl+C or SIGTERM deletes the package it had begun to write, keeps those it installed before, and exits `130` or `143`; on SIGTERM it names them. `data remove` stopped after it moved the package away has removed it; on SIGTERM (`143`) it says whether the package is still installed ([data packages](data-packages.md)).

In `evaluate` and `search`, a request that passes its own checks in a root without the base model data fails (`1`): its error file holds the service's message for it, `尚未安装基础模型数据（数据包 base）；未进行计算`, and the terminal prints it in English with the command that installs `base`.

A search for one layout shared by several heads (`design_head_ids`) needs at least two installed design heads. When fewer than two are installed, or a head it names is not, its request fails (`1`) with a message that names every head package missing and the command that installs each (`eeglayoutlab data install head-<id>`; with `--from` a mirror for a head that is not published).

Options are named in full: a shortened option (`--js` for `--json`) is a usage error, exit `2`, so that an option added later cannot change what a shortened one meant.

<!-- exit-codes:start -->
| Command | `0` | `1` | `2` |
| --- | --- | --- | --- |
| `eeglayoutlab --version` | the version was printed | — | an argument after it: a usage error |
| `eeglayoutlab help` | the help was printed | — | an argument after it: a usage error |
| `eeglayoutlab serve` | the service stopped, or it was already running and was opened | the service could not start or stop cleanly | refused before the service starts: the service's packages are missing, the root or the data directory cannot be used, no workspace was named without a terminal or none was chosen, the workspace is the Node host's queue directory, cannot be opened or another process holds it, or a usage error |
| `eeglayoutlab workspace import-legacy` | nothing was refused | a record was refused | refused before anything was copied: pydantic is missing, the root or the queue directory cannot be used, no workspace was named without a terminal or none was chosen, the workspace cannot be opened or it is in use, or a usage error |
| `eeglayoutlab quickstart` | the data were ready and the app ran | the data could not be installed or verified, or as `serve` | refused: the root or the data directory cannot be used, or as `data install`, `examples run` (`--verify`) and `serve`, or a usage error |
| `eeglayoutlab doctor` | no check failed | a check failed | the root cannot be found, or a usage error |
| `eeglayoutlab data list` | done | it failed: a file cannot be read or written | a usage error |
| `eeglayoutlab data verify` | done | a package differs from its manifest or is not installed, or a file cannot be read | a usage error |
| `eeglayoutlab data remove` | done | it failed: a file cannot be removed, or the package is a symbolic link | refused: the package is not installed, another install or removal is working in the data directory, or a usage error |
| `eeglayoutlab data install` | done | it failed once it began: a manifest or an archive cannot be read or does not match, a file cannot be written, or placing the packages (`--compose`) failed | refused before any package was installed: a package that does not exist, an index that cannot be read, a package that does not accept this version, a package without a download URL asked for without `--from`, a package that is installed but damaged (the message gives the command that repairs it), another install or removal working in the data directory, a root that cannot be used or written, or a usage error |
| `eeglayoutlab data compose` | done | it failed once it began: a path conflicts, or a file cannot be read or written | refused before anything was compared: a package that is not installed, a root that is no checkout or cannot be used or written, or a usage error |
| `eeglayoutlab plugins` | every environment was listed | an environment could not be probed | the root cannot be found, or a usage error |
| `eeglayoutlab plugins enable` | done | an environment could not be probed, or the enablement cannot be written | it cannot be done, with its reason (`not_installed`, ...), or a usage error |
| `eeglayoutlab plugins disable` | done | an environment could not be probed, or the enablement cannot be written | it cannot be done, with its reason (`not_enabled`, ...), or a usage error |
| `eeglayoutlab plugins check` | every rule holds | a check failed, or an environment could not be probed | it cannot be done, with its reason (`not_installed`, `not_enabled`, ...), or a usage error |
| `python -m eeglayoutlab.plugins.testing` | every rule holds | a rule failed, or the kit stopped | no such entry, or a usage error |
| `eeglayoutlab examples run` | every score is within its tolerance | a score differs, an example did not run, or a step failed | refused before any example ran: the root, its examples or the output directory cannot be used, or a usage error |
| `eeglayoutlab design` | the design was written | a format plugin failed once it ran (nothing was written), or the design cannot be written | refused before anything was written: a usage error, an input that cannot be read or is refused, or a format plugin that cannot be used |
| `eeglayoutlab export` | the files were written | a format plugin failed once it ran, or two of its files would be one file on the disk (nothing was written), or the files cannot be written | refused before anything was written: a usage error, an input that cannot be read or is refused, or a format plugin that cannot be used |
| `eeglayoutlab evaluate` | every request, recording or case was computed and written | a request, recording or case failed or was refused, a plugin that cannot be used among them (its error is written or reported; the others were computed), or what was computed cannot be written | refused before any was computed: a usage error, a file that cannot be read, or an option or a prior that is refused |
| `eeglayoutlab search` | every request, recording or case was computed and written | a request, recording or case failed or was refused, a plugin that cannot be used among them (its error is written or reported; the others were computed), or what was computed cannot be written | refused before any was computed: a usage error, a file that cannot be read, or an option or a prior that is refused |
| `eeglayoutlab eeg-summary` | every request, recording or case was computed and written | a request, recording or case failed or was refused, a plugin that cannot be used among them (its error is written or reported; the others were computed), or what was computed cannot be written | refused before any was computed: a usage error, a file that cannot be read, or an option or a prior that is refused |
| `eeglayoutlab study` | every request, recording or case was computed and written | a case failed (its error is in `study.json`; the others were computed), or the study failed once its cases began, or what was computed cannot be written | refused before any was computed: a usage error, a file that cannot be read, an option or a prior that is refused, or the base model data is not installed |
| `eeglayoutlab prior` | the prior was written | the fit failed, a summary it cannot use among its causes, or the prior cannot be written | refused before the fit: a usage error, no summary found, or a file that cannot be read or is no covariance summary |
| `eeglayoutlab channels` | the report was written | the report or the figure cannot be written | refused: a usage error, or an input that cannot be read or is refused |
| `eeglayoutlab pareto` | the report was written | the report cannot be written | refused: a usage error, or an input that cannot be read or is refused |
<!-- exit-codes:end -->

`eeglayoutlab data build` and `examples run --update-expected` are the maintainer's tools and not public ([Stability](stability.md)); `data build` exits as `data list` does.

## Result files

`evaluate` and `search` write `eeglayoutlab-cli-run/2` (`export`, `design` and `pareto` also read the `eeglayoutlab-cli-run/1` files of 0.3 and earlier):

```json
{
  "schema": "eeglayoutlab-cli-run/2",
  "service": "design-evaluation",
  "request": { "action": "evaluate", "design": { "...": "..." }, "radius_mm": 6, "seed": 42 },
  "key": "<request key>",
  "identity": { "schema": "design-evaluation-cache/2", "code": { "<module>": "<sha256>", "eeglayoutlab/resources/<path>": "<sha256>" }, "data": { "base": "<content sha256>" }, "threads": 1, "runtime": { "platform": "osx-arm64", "distributions": { "numpy": "<version build>", "...": "..." } } },
  "annotation": { "electrode_names": ["..."] },
  "result": { "schema": "design-evaluation/2", "nominal": { "field_relative": 1.0 } }
}
```

`identity.schema` names the kind of identity and its version; `identity.code` holds the digests of the modules the worker imports (its import closure, by module name), then those of the resources its modules declare (`eeglayoutlab/resources/<path>`: the configurations, the atlas, the mapping), so an edit of one of them changes every key of that worker; `identity.data` names each data package by the SHA-256 of its content; `identity.runtime` names the platform and the numerical distributions of the interpreter, with no path; `annotation` preserves electrode names outside the scientific request. A coordinate evaluation's `result.provenance.code_sha256` is the SHA-256 of the JSON text of `identity.code`. `study` writes `eeglayoutlab-cli-study/2` with case requests, keys, summaries, and Type-7 quantiles (per-case identities for `heads`, shared identity otherwise).

Because keys name the platform and the versions and builds of the numerical libraries, compare numerical scores—not keys—across machines (`eeglayoutlab examples run` checks within `1e-6`).

## Request files

`evaluate REQUEST.json...` reads one JSON object per file: an evaluation request, or a `design-submission/1` envelope that adds the electrodes' names to one.

| Member of an evaluation request | Value |
| --- | --- |
| `action` | Required. `evaluate` scores the design; `perturb` runs the displacement trials within the forward bank. |
| `design` | Required. An `eeg-electrode-design/1` object: `schema`, `coordinate_system` (`ernie_native_mm`), `unit` (`mm`), optional `name`, `xyz_mm` (8 to 64 distinct points, at least the minimum spacing apart) and `region_indices` (one region per point: `0` to `R-1` for `R` of 1, 2, 3, 4 or 6; balanced for 64 points, at least 2 per region for 8 to 63). Other members of the design are dropped. |
| `radius_mm` | Required. `3`, `6` or `10`. |
| `seed` | Required. An integer from `0` to `9999`. |
| `noise_model` | Optional. `{"kind": "iid"}` (the default, left out of the key), `{"kind": "spatial", "rho": 0.5, "length_mm": 10, 20 or 40}`, `{"kind": "brain_background", "fraction": 0.5}`, or a noise-model [plugin](plugins.md), `{"kind": "plugin", "id": NAME, "options": {...}}`. Not with `data_prior`, except `{"kind": "iid"}`. |
| `data_prior` | Optional. The `request` member of an `eeg-data-prior/1` file (`region_gain`, seven numbers; `rho`; `length_mm`). Not with a `noise_model` other than `{"kind": "iid"}`, nor with `head_id`. |
| `conductivity_scenario` | Optional. `skull_x0.5` or `skull_x2`; `evaluate` on Ernie only. |
| `head_id` | Optional. A head package that is installed; `evaluate` only, not with `conductivity_scenario`. |
| `robustness` | Optional. `standard/1` for 64 points, `standard/2` for 8 to 63; `evaluate` on Ernie only. |
| `min_spacing_mm` | Optional. `0.01` to `12` in steps of `0.01`; `4`, the default, is left out of the key. |
| `extension_metrics` | Optional. Up to 8 metric [plugins](plugins.md), `[{"id": NAME, "options": {...}}]`. |

A request that selects a plugin is `evaluate` on Ernie, without `conductivity_scenario`, `head_id`, `robustness` or `data_prior`. Any other member is refused.

| Member of a `design-submission/1` envelope | Value |
| --- | --- |
| `schema` | `design-submission/1`. |
| `request` | The evaluation request. |
| `electrode_names` | One name for each point of its design, kept in the result file's `annotation`, outside the request and its key. |
| `source_metadata` | Optional. Where the coordinates came from (`design` writes it), kept with the names. |

`search REQUEST.json...` reads one search request per file:

| Member of a search request | Value |
| --- | --- |
| `region_count` | Required. `1`, `2`, `3`, `4` or `6`. |
| `radius_mm` | Required. `15` to `80` in steps of `5`. |
| `mode` | Required. `whole_surface`, `low_hair`, or `preset` (with `mask_codes`). |
| `mask_codes` | With `preset`: one site for each region, from `PL`, `PR`, `AL`, `AR`, `FL`, `FM`, `FR`, `OL`, `OR` (repeats allowed), sorted into that catalog order: `["AR", "AL"]` is `["AL", "AR"]`, one request and one key. |
| `electrode_count` | Optional. `8`, `12`, `16`, `24`, `32`, `48` or `64` (the default). |
| `allocation_mode` | Optional. `balanced` (the default) or `adaptive`; not with one region. |
| `objective_mode` | Optional. `min` (the default), `composite` or `field`. |
| `noise_model` | Optional. `iid` or `spatial`, as above; not `brain_background` or a plugin. |
| `data_prior` | Optional. As above; not with `head_id` or `design_head_ids`. |
| `min_spacing_mm` | Optional. As above, checked against `configs/radius_capacity.json` before the search starts. |
| `seed_index` | Optional. `0` (the default, left out) to `9` ([method details](method-details.md#search-seed-index)). |
| `head_id` | Optional. The head the candidates are scored on ([searching on another head](model-and-metrics.md#searching-on-another-head)). |
| `design_head_ids` | Optional. At least two distinct heads that one common layout must serve; not with `head_id`, `data_prior` or the `composite` objective. |
| `time_limit_seconds` | Optional. The run's time limit, `30` to `900` (default `135`), which `--time-limit` overrides; not part of the request or its key. |

Any other member is refused. Each request is checked and made canonical as the web service does, so its key is the service's.

## Options and request members

`evaluate --design` and `search` without request files build the request from their options. An option given sets its member; a blank one (`--seed`, `--head`, `--conductivity` or `--robustness` of `evaluate`, `--head` or `--seed-index` of `search`) is refused (exit `2`), never read as `0` or left out, and so is `--data-prior` with a `--noise` other than `iid`. With request files, the options that set members are refused (exit `2`), and so is `--design`: a request file is computed as it is written. `--data-prior`, `--time-limit` (`search`) and the options without a member go with either form.

| Option | Request member |
| --- | --- |
| `evaluate --design DESIGN.json` | `design`, the design file without its `electrode_names` and `source_metadata`; with names, the request goes in a `design-submission/1` envelope with them |
| `evaluate --action A` | `action` (default `evaluate`) |
| `evaluate --radius MM` | `radius_mm` (default `6`) |
| `evaluate --seed N` | `seed` (default `42`) |
| `evaluate --noise NAME`, `search --noise NAME` | `noise_model`: `spatial_10`, `spatial_20` and `spatial_40` give `{"kind": "spatial", "rho": 0.5, "length_mm": 10, 20 or 40}`, `brain_background` gives `{"kind": "brain_background", "fraction": 0.5}`, and `iid` leaves it out |
| `evaluate --noise-plugin NAME [--noise-options JSON]` | `noise_model`: `{"kind": "plugin", "id": NAME, "options": JSON}` (options default `{}`) |
| `evaluate --metric NAME [--metric-options NAME JSON]` | `extension_metrics`: `[{"id": NAME, "options": JSON}]`, sorted by `id` |
| `evaluate --conductivity S` | `conductivity_scenario` |
| `evaluate --head ID`, `search --head ID` | `head_id` |
| `evaluate --robustness P` | `robustness` |
| `evaluate --min-spacing MM`, `search --min-spacing MM` | `min_spacing_mm` |
| `evaluate --data-prior PRIOR.json`, `search --data-prior PRIOR.json` | `data_prior`, the prior file's `request` member, added to every request of the run, request files included. A request file whose `noise_model` is other than `{"kind": "iid"}`, which the prior would replace, fails with its error file (exit `1`; given by `--noise`, it is refused, exit `2`); the other requests are computed |
| `search --regions N` | `region_count` |
| `search --radius MM` | `radius_mm` |
| `search --mode M` | `mode` |
| `search --masks CODE,...` | `mask_codes` |
| `search --electrodes N` | `electrode_count` |
| `search --allocation A` | `allocation_mode` |
| `search --objective O` | `objective_mode` (`min_field_sensitivity20` is another name of `min`, `subspace_info_composite` of `composite`) |
| `search --seed-index I` | `seed_index` (`0` is left out) |
| `search --time-limit SECONDS` | `time_limit_seconds`, the run's time limit, for every request of the run; not part of the request |
| `--out-dir DIR`, `--root DIR`, `--python PATH` | No member: where the results go, the root and the interpreter |

## Error files

`<name>.error.json` holds a request of `evaluate` or `search` that failed:

```json
{
  "schema": "eeglayoutlab-cli-run/2",
  "request": { "region_count": 1, "radius_mm": 15, "mode": "preset", "mask_codes": ["AL"], "electrode_count": 64, "min_spacing_mm": 12 },
  "error": "<the message>",
  "reason": "region_capacity"
}
```

| Member | Value |
| --- | --- |
| `schema` | `eeglayoutlab-cli-run/2`. |
| `request` | The request as it was given (the request file's content, or what the options built), with `--data-prior`'s prior put in where the request takes it, not made canonical. |
| `error` | The message, as the web service gives it (stderr gives it in English). |
| `reason` | When the refusal has one, its reason, a word that does not change with the language of the message: a plugin's (`missing`, `disabled`, `bounds`, `options`, … when it cannot be selected; `not_enabled`, `plugin_failed`, `invalid_outputs`, … once it ran: [plugins](plugins.md)), the bound of `configs/radius_capacity.json` that refuses a search (`region_capacity`, `each_region_capacity`, `total_capacity`), or a head search's refusal (`head_region_capacity`, `head_region_share`, `head_reference_screen`). Left out otherwise. |

A plugin that cannot be selected fails its request, wherever it is in the run: its error file, with the reason, and exit `1`; the other requests are computed. The options that name plugins are checked before the run: a `--noise-plugin` or `--metric` name that is no plugin's name, a `--metric` given twice or more than 8 of them exit `2`, with nothing written.

A request's result file and its error file are its two outcomes: once one is written, the other, left by an earlier run into the same folder, is removed.

## `doctor --json`

`doctor --json` prints one `eeglayoutlab-doctor/2` object:

| Member | Value |
| --- | --- |
| `schema` | `eeglayoutlab-doctor/2`. |
| `ok` | `true` when no check failed. |
| `exit_code` | The exit code: `0`, or `1` when a check failed. |
| `failures` | The number of checks that failed. |
| `scientific_root` | `path`, and `form`: `source` (a checkout) or `installed` (the installed package). |
| `data_directory` | `path`, `writable`, and the `error` that makes it not writable, else `null`. |
| `service_packages` | `ready`, and the Python packages of the service that are `missing`. |
| `compute_python` | The interpreter that computes: `executable`; `probed`, whether it could be started; its `version`, or the `error` that stopped it; `ready`; the `modules` it has and those `missing`; `direct_fem`, whether it can run SimNIBS; `table_runtime`, whether it can use the scalp-node table. |
| `model_data` | `base_ready`, `base_present` and `base_total` (the files of the `base` package), `table_ready` (the scalp-node table), the `heads` and `scenarios` (conductivity scenarios) installed, and `damaged_packages`: the installed packages whose files are missing or differ in size from their manifests, by name (`[]` when none; a damaged `base` is a failure). |
| `web_interface`, `docs_site` | `path` and `ready`. |
| `package_store` | The installed packages: `path`, `exists`, `error`, `package_count`, `total_bytes`, and `packages`, each with `name`, `version`, `stem`, `file_count` and `total_bytes`. |
| `record_cache` | The records in the data directory: `total_records`, `total_bytes`, and `kinds`, each with its `directory`, `records` and `bytes`. |
| `legacy_records` | The records of 0.3 and earlier, as `record_cache`. |
| `workspace` | `null` when no workspace was named or found; else `path`, `source`, `exists`, `valid`, `error`, `disk_free_bytes` and, for a workspace that can be read, `workspace_id`, `created_at`, `runtime` (`running`, `pid`, `port`, `started_at`; never the launch token), `assets` (`total_bytes`, and the `count` and `bytes` of `projects`, `studies`, `sweeps`, `personal_heads` with its `ready_count`, `electrode_annotations` and `record_labels`) and `queue` (`present`, `valid`, `task_count`, `status_counts`, `interrupted_count`, `unconfirmed_starting_count`, `blocked_pids`, `recovery_blocked`, `needs_attention`, `clear_hint`, `error`). |
| `smoke` | `requested`, and `status`: `not_requested`, `skipped`, `failed` or `passed`. |
| `plugins` | `probed`; the `environments`, each with its `executable`, `roles`, `prefix`, `error`, the plugins `ready` (`group:name`), the numbers `disabled` and `refused`, the `startup` files that run code and the executables `elsewhere` that have its plugins enabled; and the plugins the interpreters `disagree` on. |

When the root cannot be found, it prints `schema`, `ok` (`false`), `exit_code` (`2`), `failures` (`1`) and the `error` instead, and exits `2`.

## Example

```bash
.venv/bin/eeglayoutlab design labels.tsv --name "my layout" --out my-layout.json
.venv/bin/eeglayoutlab evaluate --design my-layout.json --radius 6 --seed 42 --out-dir runs/
.venv/bin/eeglayoutlab export my-layout.json --format mne --out-dir files/
.venv/bin/eeglayoutlab design sub-01_electrodes.tsv sub-01_coordsystem.json --regions 4 --out digitized.json
```

Four complete examples with expected scores live in [`examples/`](../examples/README.md).

## Python workers

Workers can also be invoked directly on stdin JSON (emitting JSON-line progress, result, or error events):

```bash
PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.design_evaluation < request.json
PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.run_local_radius_compute < search.json
```

The workers are modules of `eeglayoutlab.workers`; run them from a checkout with its `src` on the import path, as the service does. Direct invocation bypasses HTTP normalization, result validation, and identity recording. Both radius workers (`run_local_radius_compute` and `run_head_radius_compute`) strip an optional top-level `time_limit_seconds` (`30–900`, default `135`) before validating the request. Use `eeglayoutlab` whenever results must match the web service.

To compute in your own Python process instead, with no worker and no result files, use the [Python API](python-api.md) (`eeglayoutlab.api`): it gives the results of these commands as dictionaries, and refuses what needs FEM.
