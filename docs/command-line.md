# Command line

`eeglayoutlab` runs all nine scientific commands, the reproducible examples, and data-package management in pure Python without a browser or Node.js. Every run uses the same normalizers, result validators, Python workers, thread limits, and SHA-256 scientific identities as the web service—so request keys match the web service on the same installation—without touching the web service's queue, library, or projects.

In an installed Conda environment, run `eeglayoutlab` directly; in a source checkout, run `.venv/bin/eeglayoutlab`:

```bash
eeglayoutlab --help
```

`--root DIR` names a source checkout (its `data/` packages, its records of 0.3 and earlier under `results/v2/`, its `.runtime/` interpreters, its built interface and documentation), defaulting to `EEG_REPOSITORY_ROOT`, else the checkout that holds the package. An installed Conda environment has no scientific root and needs no `--root`: the commands run on the package and its resources (the configurations, the Ernie atlas and mapping, the package index, the examples' inputs), read the data packages in the data directory and keep records there. The managed interpreter is `.runtime/simnibs-4.6.0/bin/python` if present, else `.runtime/compute-linux-64/bin/python`. Default Ernie searches resolve the compute interpreter in order: `--python`, `EEG_COMPUTE_PYTHON`, managed interpreter, Conda `bin/python`, or `python3`. `evaluate`, `study`, `eeg-summary`, `prior`, and `search --head` prefer the managed interpreter when present.

## Commands

| Command | Input | Output |
| --- | --- | --- |
| `eeglayoutlab quickstart [WORKSPACE] [--from URL\|DIR] [--base-only] [--examples] [--verify] [--no-browser]` | Optional workspace (defaults to current dir if already a workspace, else `~/eeglayoutlab-workspace`) | Installs/links missing model data, optionally runs `--verify` smoke checks, and opens the local web app on `127.0.0.1` |
| `eeglayoutlab doctor [--root DIR] [--static DIR] [--docs DIR] [--data-dir DIR] [--workspace DIR] [--python PATH] [--smoke] [--json]` | Optional root, static/docs/data dirs, workspace (auto-detects current dir or `~/eeglayoutlab-workspace` read-only without locking or creating files), or interpreter; `--smoke` runs Examples 1, 2, and 4 in a temp directory | Checks the root (a checkout, or the installed package), Python runtime, model data, static UI, package/record caches, and workspace assets/queue (`--json` emits `eeglayoutlab-doctor/2` with launch tokens redacted; `--smoke` verifies `1e-6` scores) |
| `eeglayoutlab serve [WORKSPACE] [--root DIR] [--port N] [--static DIR] [--docs DIR] [--no-browser] [--cache-only] [--clear-interrupted] [--no-plugins]` | Workspace directory (default: current directory) | Serves the web app and `/docs/` (if built) on `127.0.0.1` with session + CSRF protection; `--static` and `--docs` default to the checkout's `webapp/dist/client` and `site`, or in an installed environment to `$PREFIX/share/eeglayoutlab/web` and `docs`; `--no-plugins` lists and offers no [plugin](plugins.md), whatever is enabled |
| `eeglayoutlab plugins [--refresh] [--root DIR] [--python PATH] [--data-dir DIR]`, `plugins enable\|disable DISTRIBUTION`, `plugins check DISTRIBUTION [GROUP NAME]` (`GROUP`: `noise_models`, `metrics`, `coordinate_formats`) | A [plugin](plugins.md) distribution installed in the interpreter that computes (the evaluation and search interpreters of the root, or `--python`) | Lists each environment's plugins with their status (`ready`, `disabled`, `refused`) and reason; enables or disables a distribution in each environment that has it (`extensions/enabled.json` in the data directory); `check` runs the conformance kit (`kit <check>: ok\|FAIL` lines, then `PASS` or `FAIL`). Exit `1` when an environment cannot be probed or a check fails, `2` for a request that cannot be done (`not_installed`, `not_enabled`, …) |
| `eeglayoutlab workspace import-legacy [WORKSPACE] [--root DIR] [--queue-directory DIR] [--dry-run]` | Legacy Node queue directory (default `R/results/web-service`; without a checkout, `$PREFIX/share/eeglayoutlab/root/results/web-service` while an older installation's records of 0.3 and earlier are there, else `--queue-directory` is required) and target workspace | Verifies checksums and copies legacy projects, robustness studies, and completed signal records into the workspace |
| `eeglayoutlab design FILE... --out DESIGN.json [--name NAME] [--regions N] [--unit U] [--root DIR]` | BIDS pair (Ernie native, MNI, or digitized landmarks), `.elc`/`.sfp`, 10-05 label list, layout CSV, design JSON, or completed search run of 8–63 channels or of 64 balanced channels (a 64-channel `adaptive` run is refused). `--regions 1\|2\|3\|4\|6` assigns balanced regions (≥ 2/region) when absent; `--unit mm\|cm\|m` sets `.sfp` units | `eeg-electrode-design/1` with electrode names and source metadata |
| `eeglayoutlab design FILE... --reader NAME [--reader-options JSON] --out DESIGN.json [--name NAME] [--regions N] [--python PATH]` | 1–16 files of ≤ 64 KiB, read by an enabled coordinate-format [plugin](plugins.md) in the evaluation interpreter within 30 s (not with `--unit`) | The design, its `source_metadata` an `electrode-coordinate-source/4` (the plugin, its options, each file's SHA-256); exit `2` when refused before the plugin runs, `1` when it fails once it runs |
| `eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --format F --out-dir DIR [--labels yes\|no] [--root DIR]` | `DESIGN.json` or any completed `8–64` channel `radius-search` result JSON | `bids`, `mni`, `mne` (`.elc`), `eeglab` (`.sfp`), or 2D `svg` (`--labels yes\|no`) |
| `eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --writer NAME [--writer-options JSON] --out-dir DIR [--python PATH]` | As `--format`, written by an enabled coordinate-format [plugin](plugins.md) instead (not with `--format` or `--labels`) | 1–16 files, every name checked before any is written, and refused (exit `1`, nothing written) when the file system of `DIR` holds two of them as one file; files of those names in `DIR` are replaced |
| `eeglayoutlab evaluate REQUEST.json... --out-dir DIR [--data-prior PRIOR.json] [--root DIR] [--python PATH]` | `/api/design-evaluation` or `design-submission/1` request JSONs | One `<name>.result.json` per request |
| `eeglayoutlab evaluate --design DESIGN.json --radius 6 --seed 42 --out-dir DIR [...]` | Design + flags: `--action evaluate\|perturb`, `--noise iid\|spatial_10\|spatial_20\|spatial_40\|brain_background`, `--conductivity skull_x0.5\|skull_x2`, `--head ID`, `--robustness standard/1\|standard/2` (64: `standard/1`; 8–63: `standard/2`), `--data-prior PRIOR.json`, `--min-spacing MM` (0.01–12 mm in steps of 0.01, default 4) (mm, default 4; cross-head enforces 0.75×), `--noise-plugin NAME [--noise-options JSON]` (an enabled noise-model [plugin](plugins.md) instead of `--noise`), `--metric NAME [--metric-options NAME JSON]` (an enabled metric plugin; repeat for up to 8). Plugins: `evaluate` on Ernie only, not with `--conductivity`, `--head`, `--robustness` or `--data-prior` | `request.result.json` (`design-evaluation/3` when a plugin is selected) |
| `eeglayoutlab search REQUEST.json... --out-dir DIR [--data-prior PRIOR.json] [--time-limit SECONDS] [--root DIR] [--python PATH]` | `/api/local-compute` request JSONs (optional top-level `time_limit_seconds`; `--time-limit` overrides all) | One `<name>.result.json` per request |
| `eeglayoutlab search --regions N --radius MM --mode M --out-dir DIR [...]` | Inline search flags: `--mode whole_surface\|low_hair\|preset`, `--masks CODE,...`, `--electrodes 8\|12\|16\|24\|32\|48\|64`, `--allocation balanced\|adaptive`, `--objective min\|composite\|field`, `--noise ...`, `--min-spacing MM` (0.01–12 mm in steps of 0.01, default 4) (checked against `configs/radius_capacity.json`), `--seed-index 0–9` ([method details](method-details.md#search-seed-index)), `--head HEAD_ID` (published heads only; no `--data-prior`; [searching on another head](model-and-metrics.md#searching-on-another-head)), `--data-prior PRIOR.json`, `--time-limit SECONDS` | `search.result.json` |
| `eeglayoutlab eeg-summary RECORDING... --out-dir DIR [--band 1,40] [--epoch 2] [--label TEXT] [--root DIR] [--python PATH]` | EDF/EDF+C, BDF, BrainVision `.vhdr`, or EEGLAB `.set` recordings (read in place) | One `<name>.summary.json` (`eeg-covariance-summary/1`) per recording |
| `eeglayoutlab prior SUMMARY.json\|DIR... --out PRIOR.json [--root DIR] [--python PATH]` | Single-band covariance summaries or directories | `eeg-data-prior/1` with region gains, noise, and leave-one-out summary |
| `eeglayoutlab channels SUMMARY.json\|DIR... --out SUBSET.json [--test FILE,...\|DIR] [--prior PRIOR.json] [--counts 8,16,24,32] [--draws 200] [--seed 1] [--figure FIGURE.svg]` | Training summaries, optional held-out test summaries, and optional prior | `eeg-channel-subset/1` + optional SVG error curve |
| `eeglayoutlab pareto RUN.result.json... --out PARETO.json [--objectives LIST]` | `evaluate` and `search` results from one evaluation condition (`--head` searches group with that head). Objectives: `field`, `sensitivity`, `localization` (default), `p90`, `area`, `electrode_count`, `dropout`, `dropout_eighth`, `impedance`, `replacement`. Runs differing only in `--seed-index` merge into one row with mean, `seeds`, `files`, and `ranges` | `eeglayoutlab-cli-pareto/1`: Pareto rank, dominating count, values, and excluded files |
| `eeglayoutlab study STUDY.json --out-dir DIR [--root DIR] [--python PATH]` | Robustness study JSON (`noise_seeds`, `grid_displacements`, or `heads`) | `study.json` (case summaries + quantiles) and `cases/NN.result.json` |
| `eeglayoutlab examples run [--root DIR] [--out-dir DIR] [--python PATH] [--skip-cross-head] [--update-expected]` | Runs `examples/` and checks all 39 scores against `examples/expected.json` within `1e-6` (`--skip-cross-head` runs 1, 2, 4; Linux also needs `scalp-node-table`; `--update-expected`, in a checkout only, rewrites `examples/expected.json`, whose copy in the package `python -m eeglayoutlab.adapters.resources --write` then updates) | `examples/outputs/` in a checkout, or `./eeglayoutlab-examples` in Conda, where the inputs are the package's copies and an `--out-dir` inside the environment is refused |
| `eeglayoutlab data list\|verify\|install\|compose\|remove\|build` | Data packages from `data/packages.json` (`--from URL\|DIR` for mirror; installed packages are read in the data directory, `--compose` also links them into a checkout, and the installed environment refuses `compose`; [data packages](data-packages.md)) | Verified read-only packages in user data store |

Request schemas are in [API formats](../contracts/api-formats.md) and coordinate formats in [coordinate file interface](coordinate-file-interface.md). In a batch of `evaluate` or `search`, a failed request writes `<name>.error.json` (with the service's refusal message on stderr as `failed: <message>`); a failed recording of `eeg-summary` or case of `study` is reported on stderr, and in `study.json` for a case.

`eeglayoutlab doctor` performs strictly read-only storage and workspace inspection: it never acquires `.eeglayoutlab/lock` (so it runs safely alongside an active `serve` instance), never creates directories, and always omits `runtime.json` launch tokens from both terminal and `--json` (`eeglayoutlab-doctor/2`) outputs. It checks that the data directory (`--data-dir`, else `EEGLAYOUTLAB_DATA_DIR`, else the platform's default) can be written, since the service keeps its records and caches there; the root is only read, so a read-only root is not a failure. `--data-dir` also names the directory whose packages and records it counts. The records that 0.3 and earlier kept under a checkout's `results/v2/*_jobs`, or that an older installation left in `$PREFIX/share/eeglayoutlab/root/results/v2`, which the library lists read-only, are counted apart (`[INFO] Records of 0.3 and earlier: …` when there are any; `legacy_records` in the JSON). Passing `--workspace DIR` explicitly exits `1` if `DIR` is missing or holds an unreadable workspace marker or `queue.json`; omitting `--workspace` reports `[INFO]` with `0` failures when no workspace exists yet.

`--time-limit SECONDS` sets the wall-clock safety net for `search` (`30–900`, default `135`; rejected by `evaluate`). Because searches stop at a fixed work budget ([method details](method-details.md#local-layout-search)), the limit only triggers on slow runs and does not enter the request or cache key (worker timeout scales as `180 s + max(0, limit - 135 s)`). A cut search still writes its result file, prints a warning on stderr, and exits `0`.

## Exit codes

Each command's exit codes are part of its public surface ([stability](stability.md)). Help (`--help`, `-h`) exits `0`. Apart from these, a command interrupted (Ctrl+C) or stopped by an unexpected error (a traceback, exit `1`) is a failure of its own, not one of its outcomes.

<!-- exit-codes:start -->
| Command | `0` | `1` | `2` |
| --- | --- | --- | --- |
| `eeglayoutlab --version` | the version was printed | — | — |
| `eeglayoutlab help` | the help was printed | — | — |
| `eeglayoutlab serve` | the service stopped, or it was already running and was opened | the workspace could not be opened, none was chosen or another process holds it, or the service could not start or stop cleanly | refused before a workspace is opened: the service's packages are missing, the root or the data directory cannot be used, no workspace was named without a terminal, the workspace is the Node host's queue directory, or a usage error |
| `eeglayoutlab workspace import-legacy` | nothing was refused | a record was refused, or the workspace could not be opened, none was chosen or it is in use | refused before anything was copied: pydantic is missing, the root or the queue directory cannot be used, no workspace was named without a terminal, or a usage error |
| `eeglayoutlab quickstart` | the data were ready and the app ran | the data could not be installed or verified, or as `serve` | refused: the root or the data directory cannot be used, or as `data install`, `examples run` (`--verify`) and `serve`, or a usage error |
| `eeglayoutlab doctor` | no check failed | a check failed | the root cannot be found, or a usage error |
| `eeglayoutlab data list` | done | it failed: a package or path it names is wrong, or a file cannot be read or written | a usage error |
| `eeglayoutlab data verify` | done | it failed: a package or path it names is wrong, or a file cannot be read or written | a usage error |
| `eeglayoutlab data remove` | done | it failed: a package or path it names is wrong, or a file cannot be read or written | a usage error |
| `eeglayoutlab data build` | done | it failed: a package or path it names is wrong, or a file cannot be read or written | a usage error |
| `eeglayoutlab data install` | done | it failed: a package or path it names is wrong, or a file cannot be read or written | refused: the root cannot be used or written, or a usage error |
| `eeglayoutlab data compose` | done | it failed: a package or path it names is wrong, or a file cannot be read or written | refused: the root cannot be used or written, or a usage error |
| `eeglayoutlab plugins` | every environment was listed | an environment could not be probed | the root cannot be found, or a usage error |
| `eeglayoutlab plugins enable` | done | an environment could not be probed, or the enablement cannot be written | it cannot be done, with its reason (`not_installed`, ...), or a usage error |
| `eeglayoutlab plugins disable` | done | an environment could not be probed, or the enablement cannot be written | it cannot be done, with its reason (`not_enabled`, ...), or a usage error |
| `eeglayoutlab plugins check` | every rule holds | a check failed, or an environment could not be probed | it cannot be done, with its reason (`not_installed`, `not_enabled`, ...), or a usage error |
| `python -m eeglayoutlab.plugins.testing` | every rule holds | a rule failed, or the kit stopped | no such entry, or a usage error |
| `eeglayoutlab examples run` | every score is within its tolerance | a score differs, or an example did not run | refused, or a step failed |
| `eeglayoutlab design` | the design was written | a format plugin failed once it ran; nothing was written | refused before anything was written: a usage error, an input that cannot be read or is refused, or a format plugin that cannot be used |
| `eeglayoutlab export` | the files were written | a format plugin failed once it ran; nothing was written, or two of its files would be one file on the disk | refused before anything was written: a usage error, an input that cannot be read or is refused, or a format plugin that cannot be used |
| `eeglayoutlab evaluate` | every request, recording or case was computed and written | a request, recording or case failed (its error is written or reported); the others were computed | refused before any was computed: a usage error, an input that cannot be read, or a plugin that cannot be used |
| `eeglayoutlab search` | every request, recording or case was computed and written | a request, recording or case failed (its error is written or reported); the others were computed | refused before any was computed: a usage error, an input that cannot be read, or a plugin that cannot be used |
| `eeglayoutlab eeg-summary` | every request, recording or case was computed and written | a request, recording or case failed (its error is written or reported); the others were computed | refused before any was computed: a usage error, an input that cannot be read, or a plugin that cannot be used |
| `eeglayoutlab study` | every request, recording or case was computed and written | a request, recording or case failed (its error is written or reported); the others were computed | refused before any was computed: a usage error, an input that cannot be read, or a plugin that cannot be used |
| `eeglayoutlab prior` | the prior was written | — | refused, or the fit failed |
| `eeglayoutlab channels` | the report was written | — | refused: a usage error, or an input that cannot be read or is refused |
| `eeglayoutlab pareto` | the report was written | — | refused: a usage error, or an input that cannot be read or is refused |
<!-- exit-codes:end -->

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
