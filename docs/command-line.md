# Command line

`eeglayoutlab` runs all nine scientific commands, the reproducible examples and the data-package commands from Python without a browser or Node.js. Each computation request goes through the same steps as in the web application:

- the HTTP API's normalizer and result validator;
- the same Python worker, with the same thread limits;
- the same scientific identity: SHA-256 of the model inputs, worker code and runtime files.

The request key is therefore the one the web service would use for the same request on the same installation. Nothing is written to the web service's queue, library or projects.

In an installed Conda environment, run `eeglayoutlab` directly; in a source checkout, run `.venv/bin/eeglayoutlab`:

```bash
eeglayoutlab --help
```

`--root DIR` selects another scientific root holding `configs/`, `data/` and `results/v2/`. The default is `EEG_REPOSITORY_ROOT`, else the checkout holding the package, else the installed root of the conda environment (`$PREFIX/share/eeglayoutlab/root`). The managed interpreter is `.runtime/simnibs-4.6.0/bin/python` if present, otherwise `.runtime/compute-linux-64/bin/python` if present. Searches on the default Ernie head use the compute interpreter, chosen in this order: `--python PATH`, `EEG_COMPUTE_PYTHON`, the managed interpreter, the installed Conda environment’s `bin/python`, or `python3`. `evaluate`, `study`, `eeg-summary`, `prior` and `search --head` use the managed interpreter when present and the compute interpreter otherwise. `webapp/scripts/eeglayoutlab.mjs` remains unchanged only as the legacy parity reference until phase 4.

## Commands

| Command | Input | Output |
| --- | --- | --- |
| `eeglayoutlab quickstart [WORKSPACE] [--from URL\|DIR] [--base-only] [--examples] [--verify] [--no-browser]` | Optional workspace directory (defaults to current directory if already a workspace, else `~/eeglayoutlab-workspace`) | Installs/links missing model data, optionally runs `--verify` smoke calculations, and opens the local web application on `127.0.0.1` |
| `eeglayoutlab doctor [--root DIR] [--python PATH] [--smoke]` | Optional root or interpreter; `--smoke` runs Examples 1, 2 and 4 in a temporary directory | Readiness report for scientific root, compute Python, model data and static UI (plus `1e-6` score check with `--smoke` and copyable `data install` hints when packages are missing) |
| `eeglayoutlab serve [WORKSPACE] [--root DIR] [--port N] [--static DIR] [--docs DIR] [--no-browser] [--cache-only] [--clear-interrupted]` | Workspace directory (default: current directory) | Serves the built web interface and `/docs/` (when built) on `127.0.0.1` with session + CSRF protection and opens the browser |
| `eeglayoutlab workspace import-legacy [WORKSPACE] [--root DIR] [--queue-directory DIR] [--dry-run]` | Legacy Node host queue directory (default `R/results/web-service`) and target workspace | Verifies checksums and copies legacy research projects, robustness studies and completed signal tasks byte for byte into the workspace |
| `eeglayoutlab design FILE... --out DESIGN.json [--name NAME] [--regions N] [--unit U] [--root DIR]` | A BIDS pair (Ernie native, MNI or a digitized head frame with landmarks), an `.elc` or `.sfp` montage, a 10-05 name list, the layout CSV, a design JSON, or a completed search result (`eeglayoutlab-cli-run/1`) of 8–63 channels or of 64 balanced channels (a 64-channel `adaptive` run is refused, as a 64-point design must be balanced), with 8 to 64 electrodes (plan 0005 slice 4). `--regions 1\|2\|3\|4\|6` assigns balanced spatial regions, at least 2 electrodes each, to files without a region column; `--unit mm\|cm\|m` gives the unit of an `.sfp` file | A design: `eeg-electrode-design/1` with names and coordinate source |
| `eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --format F --out-dir DIR [--labels yes\|no] [--root DIR]` | A `DESIGN.json` or any completed `8–64` channel (balanced or `adaptive`) `radius-search` result JSON | `bids`, `mni`, `mne` (`.elc`), `eeglab` (`.sfp`) or `svg` (2D layout figure; `--labels yes\|no`) |
| `eeglayoutlab evaluate REQUEST.json... --out-dir DIR [--data-prior PRIOR.json] [--root DIR] [--python PATH]` | Requests in the `/api/design-evaluation` format, or `design-submission/1` with names | One `<name>.result.json` per request |
| `eeglayoutlab evaluate --design DESIGN.json --radius 6 --seed 42 --out-dir DIR [...]` | A design and options: `--action evaluate\|perturb`, `--noise iid\|spatial_10\|spatial_20\|spatial_40\|brain_background`, `--conductivity skull_x0.5\|skull_x2`, `--head ID`, `--robustness standard/1\|standard/2` (64 electrodes: `standard/1`; 8–63: `standard/2`), `--data-prior PRIOR.json`, `--min-spacing 4\|6\|8\|10\|12` (the layout's minimum electrode spacing in mm, default 4; the coordinates, their projections and offset trials keep it, and the cross-head screen requires 0.75 of it) | `request.result.json` |
| `eeglayoutlab search REQUEST.json... --out-dir DIR [--data-prior PRIOR.json] [--time-limit SECONDS] [--root DIR] [--python PATH]` | Requests in the `/api/local-compute` format, each optionally with a top-level `time_limit_seconds`; `--data-prior PRIOR.json` adds the prior to each; `--time-limit SECONDS` (below) overrides every request's own limit | One `<name>.result.json` per request |
| `eeglayoutlab search --regions N --radius MM --mode M --out-dir DIR [...]` | Inline regional search options: `--mode whole_surface\|low_hair\|preset`, `--masks CODE,...`, `--electrodes 8\|12\|16\|24\|32\|48\|64`, `--allocation balanced\|adaptive`, `--objective default\|composite`, `--noise iid\|spatial_10\|spatial_20\|spatial_40\|brain_background`, `--min-spacing 4\|6\|8\|10\|12` (minimum electrode spacing in mm, default 4; a request whose regions cannot hold its electrodes at that spacing, by `configs/radius_capacity.json`, is refused before the search starts), `--seed-index 0–9` (the search seed and localization noise stream, default 0, which gives the results of before; another index may find another layout and scores it against a reference of its own stream, see [method details](method-details.md#search-seed-index)), `--head HEAD_ID` (searches on a published head of the root under the cross-head protocol and keeps the layout in Ernie coordinates; a personal head is refused, and so is `--head` with `--data-prior`; see [searching on another head](model-and-metrics.md#searching-on-another-head)), `--data-prior PRIOR.json`, `--time-limit SECONDS` (below) | `search.result.json` |
| `eeglayoutlab eeg-summary RECORDING... --out-dir DIR [--band 1,40] [--epoch 2] [--label TEXT] [--root DIR] [--python PATH]` | EDF/EDF+C, BDF, BrainVision `.vhdr` or EEGLAB `.set` recordings. The recording is read in place; only its summary is written | One `<name>.summary.json` (`eeg-covariance-summary/1`) per recording |
| `eeglayoutlab prior SUMMARY.json\|DIR... --out PRIOR.json [--root DIR] [--python PATH]` | Covariance summaries of one band; a directory stands for the summaries in it | `eeg-data-prior/1`, with region gains, noise and the leave-one-out check printed |
| `eeglayoutlab channels SUMMARY.json\|DIR... --out SUBSET.json [--test FILE,...\|DIR] [--prior PRIOR.json] [--counts 8,16,24,32] [--draws 200] [--seed 1] [--figure FIGURE.svg]` | Training summaries, optional held-out summaries and an optional prior | `eeg-channel-subset/1`, with the training/held-out errors printed per method and size; `--figure` also writes the error against subset size as an SVG figure |
| `eeglayoutlab pareto RUN.result.json... --out PARETO.json [--objectives LIST]` | `evaluate` and `search` results of one evaluation condition; a search with `--head` belongs to that head's condition, with evaluations on that head and never with Ernie's results. LIST is comma-separated from `field`, `sensitivity`, `localization`, `p90`, `area`, `electrode_count` (minimized: the layout's point count, 64 for a search without `--electrodes`), `dropout`, `dropout_eighth` (the retention after dropping ceil(K/8) electrodes at random, defined for every K that was evaluated with robustness), `impedance`, `replacement` (default `field,sensitivity,localization`). Search runs that differ only in `--seed-index` are merged into one row (plan 0005 slice 12): its values are the means over the seeds, summed in seed order, and the row lists `seeds`, `files` and the `ranges` (min, max) of the chosen objectives; its name ends with `, seeds 0, 1, 2`, and a lone run at another index with `, seed index N` | `eeglayoutlab-cli-pareto/1`: rank, dominating count and values per file or merged row, and the files missing an objective |
| `eeglayoutlab study STUDY.json --out-dir DIR [--root DIR] [--python PATH]` | A study in the robustness-study format (`noise_seeds`, `grid_displacements` or `heads`) | `study.json` with case summaries and the aggregation, plus `cases/NN.result.json` |
| `eeglayoutlab examples run [--root DIR] [--out-dir DIR] [--python PATH] [--skip-cross-head] [--update-expected]` | Runs the reproducible examples in `examples/` and checks all 39 scores against `examples/expected.json` within `1e-6`; `--skip-cross-head` runs examples 1, 2 and 4. The direct SimNIBS runtime on Apple Silicon uses the `base` package for these examples. The table-backed Linux runtime also needs `scalp-node-table` | In a checkout `examples/outputs/` by default; in an installed environment `./eeglayoutlab-examples` unless `--out-dir` is given |
| `eeglayoutlab data list\|verify\|install\|compose\|remove\|build` | Data packages from `data/packages.json` (`--from URL\|DIR` supplies the mirror while public download URLs are unset; `--compose` links into a source checkout; see [data packages](data-packages.md)) | Verified read-only packages in the user data directory and composed links in the scientific root |

The request formats are defined in [API formats](../contracts/api-formats.md) and the coordinate files in the [coordinate file interface](coordinate-file-interface.md). A batch continues after a failed request, writes `<name>.error.json` for `evaluate` and `search`, and exits with status 1. Invalid command arguments or input files exit with status 2 and print `error: <message>` on stderr.

A refused request is reported with the service's own message, which is in Chinese, as `failed: <message>` on stderr and in `<name>.error.json`; for example `--seed-index 12` gives `failed: 搜索种子编号只支持0–9的整数`, and the run exits with status 1.

`--time-limit SECONDS` (since 0.3.0) sets the wall-clock safety net of each search: whole seconds from 30 to 900, 135 by default. The search itself stops at a fixed work budget ([method details](method-details.md#local-layout-search)), so the limit matters only for a search that has not reached the budget by then. The flag applies to every request of the run and overrides a request file's own `time_limit_seconds`; without the flag a request file's member applies. The limit is a run option: it enters neither the request, the key nor the result's `request`, and the worker's timeout grows by its excess over 135 s (180 s by default, 345 s at 300 s). A search the limit cuts (`diagnostics.search_stop.deadline_reached`) still writes its result file, prints `  warning: time limit of L s reached before the work budget; the result depends on this machine` on stderr and exits with status 0. A value that is not an integer from 30 to 900 exits with status 2 and `error: 时间上限须为30–900秒的整数` before any worker starts; `evaluate` refuses the flag.

## Result files

`evaluate` and `search` write `eeglayoutlab-cli-run/1`:

```json
{
  "schema": "eeglayoutlab-cli-run/1",
  "service": "design-evaluation",
  "request": { "action": "evaluate", "design": { "...": "..." }, "radius_mm": 6, "seed": 42 },
  "key": "<request key>",
  "identity": { "schema": "design-evaluation-cache/1", "digests": { "<path>": "<sha256>" }, "python": "<path>", "threads": 1, "runtime": { "machine": "arm64", "numpy": "2.3.0", "python": "3.11.14", "scipy": "1.17.1", "system": "Darwin" } },
  "annotation": { "electrode_names": ["..."] },
  "result": { "schema": "design-evaluation/1", "nominal": { "field_relative": 1.0 } }
}
```

`result` is exactly what the worker returned, after the service's validation. `identity.runtime` is the interpreter's fingerprint, on every platform since 0.3.0 (before, only off macOS). `annotation` is present when the input carried electrode names. As on the web, names are not part of the scientific request.

`study` writes `eeglayoutlab-cli-study/1`. It holds the normalized study, each case's request, key, status and summary, and the aggregation computed by the same code as the robustness study page (type 7 quantiles: median, P10, P90). For a `heads` study, each case records its own identity and the study identity is the SHA-256 of the ordered case identities. Otherwise all cases share one identity.

The key and the identity include the interpreter path and its fingerprint, so they differ between installations and after a Python, numpy or SciPy update. Compare scores, not keys, across machines; `eeglayoutlab examples run` checks scores within `1e-6`, and the legacy [`examples/run-examples.mjs`](../examples/run-examples.mjs) checks examples 1–3 the same way (example 4 is Python only).

## Example

```bash
.venv/bin/eeglayoutlab design labels.tsv --name "my layout" --out my-layout.json
.venv/bin/eeglayoutlab evaluate --design my-layout.json --radius 6 --seed 42 --out-dir runs/
.venv/bin/eeglayoutlab export my-layout.json --format mne --out-dir files/
.venv/bin/eeglayoutlab design sub-01_electrodes.tsv sub-01_coordsystem.json --regions 4 --out digitized.json
```

Four complete examples, with their expected scores, are in [`examples/`](../examples/README.md); example 4 searches, exports and evaluates an 8-electrode layout with session robustness `standard/2`.

## Python workers

The workers can also be called directly. Each reads one JSON request from standard input and writes progress, result or error events as JSON lines:

```bash
.runtime/simnibs-4.6.0/bin/python scripts/design_evaluation.py < request.json
.runtime/simnibs-4.6.0/bin/python scripts/run_local_radius_compute.py < search.json
```

This skips the HTTP normalizer, the result validation and the identity record, and the worker receives the request exactly as written. The two radius workers (`run_local_radius_compute.py`, also each line of `--serve`, and `run_head_radius_compute.py`) also take a top-level `time_limit_seconds`, which they remove before checking the request: absent or `null` is 135, and a value that is not an integer from 30 to 900 gives `{"type": "error", "code": "invalid_request", "message": "time_limit_seconds must be an integer from 30 to 900"}` and exit status 2. Use `eeglayoutlab` when results must match the web application's.
