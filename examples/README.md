# Reproducible examples

Four examples run from input files to result files through the [Python command line](../docs/command-line.md) without needing Node.js. They use the same request checks, Python workers and scientific identity as the web application. `expected.json` holds their scores, and the runner compares a new run with them.

```bash
# Quick first-calculation verification (examples 1, 2 and 4):
.venv/bin/eeglayoutlab examples run --skip-cross-head

# Full suite including the 11-head study (example 3):
.venv/bin/eeglayoutlab examples run
```

The base-only run is available on Apple Silicon macOS through the direct SimNIBS runtime. Linux x86_64 needs the nominal scalp-node table before coordinate evaluation and the smoke check.

In a source checkout, results default to `examples/outputs/` (ignored by Git). In an installed conda environment, results default to `./eeglayoutlab-examples` in the current working directory unless `--out-dir DIR` is passed, and writing inside the read-only package root is refused. Pass `--root DIR` when the scientific root is elsewhere, or `--python PATH` to override the worker interpreter. On the reference Mac (Apple Silicon, measured on 2026-11-30 while other work ran), example 4 takes about 11 seconds, examples 1, 2 and 4 about 26 seconds, and all four about 50 seconds.

| Example | Input | Data packages needed | What it does | Result files |
| --- | --- | --- | --- | --- |
| 1. Standard 64 | `01-standard64/standard64-labels.tsv` | `base` | Builds the standard 64-electrode reference from its 10-05 names, writes BIDS, MNE (`.elc`), EEGLAB (`.sfp`) and SVG files, and scores it. | `design.json`, `files/`, `request.result.json` |
| 2. Compact search | `02-compact-search/search.json` | `base` | Searches a two-region layout with a 30 mm radius on the whole scalp, turns the result into a design, draws it and scores it as fixed coordinates. | `search.result.json`, `design.json`, `files/layout.svg`, `request.result.json` |
| 3. Cross-head | `03-cross-head/heads.json` | `base`, `head-ernie_xh`, and the 10 IXI head packages (`--examples`) | Scores the layout from example 2 on eleven heads with one shared noise seed. | `study-input.json`, `study.json`, `cases/*.result.json` |
| 4. Eight electrodes | `04-eight-channel/search.json` | `base` | Searches an 8-electrode layout in the two ear regions (AL, AR) at 35 mm, writes BIDS and SVG files, and scores it with session robustness `standard/2`. | `search.result.json`, `design.json`, `files/`, `request.result.json` |

## What the scores show

Example 1 is the reference itself, so its relative scores are 1. Its absolute localization error (median 10.75 mm, 90th percentile 20.80 mm) is the baseline that the other layouts are divided by.

Example 2 keeps 73 % of the reference field reconstruction. It keeps 21 % of the amplitude for the worst 10 % of sources, and 31 % of localization in the search (31 % when evaluated). The search and the evaluation score the same coordinates. Field and amplitude agree to about 3e-14. Localization differs because the search draws its noise from a seed derived from the request, while the evaluation uses seed 42.

Example 3 gives the field retention of that layout across the eleven heads: median 0.730, with 10th to 90th percentile 0.705 to 0.769. The localization retention is median 0.369, with 10th to 90th percentile 0.320 to 0.429. These are empirical summaries of eleven cases, not confidence intervals.

Example 4 places 8 electrodes, four in each ear region. It keeps 62.86 % of the reference field reconstruction and 19.11 % of the amplitude for the worst 10 % of sources. Its localization retention is 20.68 % in the search and 20.10 % when evaluated with seed 42, for the same reason as in example 2. The evaluation adds [session robustness](../docs/model-and-metrics.md#cross-session-robustness) under protocol `standard/2`: losing the worst single electrode keeps 58.93 %, and random removal of 2 of the 8 electrodes (16 of the reference's 64) gives a median of 55.68 %. Unequal electrode noise gives medians of 62.25 % (`s` = 0.5) and 60.45 % (`s` = 1.0). These are the 8-electrode search layout and robustness scores of the regression baseline, reproduced by the command line. With the scalp-node table installed, the result file also holds the cap re-placement scores. The runner does not compare those scores. On the direct SimNIBS runtime, `base` suffices for example 4.

## Comparing runs

The runner compares the 39 scores within `1e-6`. Each result file also records the request key and the SHA-256 of every model input and worker file. The key includes the Python path, so it differs between installations even when every score matches.

Example 3 needs the eleven head packages (`head-ernie_xh` plus the ten IXI heads) placed under `results/v2/heads/`. Use the [SoftwareX reproduction guide](../docs/reproduce-softwarex.md) to verify the matching mirror and install the full data set. A complete replay reports 4 of 4 examples and 11 completed head cases. The runner lists any missing head packages. Use `--skip-cross-head` for the explicit three-example base check.

`.venv/bin/eeglayoutlab examples run --update-expected` rewrites `expected.json` (permitted only in a source checkout with all four examples enabled). Use it only after an intended change to the model or the methods, and record why in the commit. `node examples/run-examples.mjs` remains available as the legacy parity reference until phase 4; it covers examples 1–3. Example 4 has fewer than 64 electrodes, which the frozen Node host refuses, so the Node runner reports it as not compared (Python only) and keeps its scores when it rewrites `expected.json`.
