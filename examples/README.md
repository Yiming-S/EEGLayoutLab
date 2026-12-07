# Reproducible examples

Four end-to-end examples run through the [Python CLI](../docs/command-line.md) without Node.js, using the same validators, workers, and scientific identities as the web app, and check all 39 scores against `expected.json` within `1e-6`.

```bash
# Quick check (examples 1, 2, and 4):
.venv/bin/eeglayoutlab examples run --skip-cross-head

# Full suite including the 11-head study (example 3):
.venv/bin/eeglayoutlab examples run
```

On Apple Silicon macOS, `base` alone suffices via SimNIBS; Linux x86_64 also needs `scalp-node-table`. Outputs default to `examples/outputs/` in a source checkout or `./eeglayoutlab-examples` in a Conda install (`--out-dir`, `--root`, and `--python` override defaults). Runtime on the reference Apple Silicon Mac: ~11 s for Example 4, ~26 s for Examples 1/2/4, and ~50 s for all four.

| Example | Input | Packages needed | What it does | Outputs |
| --- | --- | --- | --- | --- |
| 1. Standard 64 | `01-standard64/standard64-labels.tsv` | `base` | Builds `standard64` from 10-05 names, exports BIDS / MNE / EEGLAB / SVG, and scores it | `design.json`, `files/`, `request.result.json` |
| 2. Compact search | `02-compact-search/search.json` | `base` | Searches a 2-region 30 mm whole-scalp layout, converts to design, exports SVG, and re-evaluates | `search.result.json`, `design.json`, `files/layout.svg`, `request.result.json` |
| 3. Cross-head | `03-cross-head/heads.json` | `base`, `head-ernie_xh`, 10 IXI heads (`--examples`) | Evaluates Example 2's layout across 11 heads with a shared seed | `study-input.json`, `study.json`, `cases/*.result.json` |
| 4. Eight electrodes | `04-eight-channel/search.json` | `base` | Searches an 8-channel `AL + AR` (35 mm) layout, exports BIDS + SVG, and evaluates with `standard/2` robustness | `search.result.json`, `design.json`, `files/`, `request.result.json` |

## What the scores show

- **Example 1 (`standard64`):** Relative scores equal `1` by definition; absolute localization baseline is `10.75 mm` median, `20.80 mm` P90.
- **Example 2 (2-region 30 mm):** Keeps `73%` field retention, `21%` worst-10% sensitivity, and `31%` localization. Search and evaluation agree within `3e-14` on field and sensitivity (localization differs slightly because search derives its seed from the request while evaluation uses seed `42`).
- **Example 3 (11 heads):** Across the 11 heads, Example 2's layout has median `0.730` field retention (`P10–P90: 0.705–0.769`) and median `0.369` localization (`P10–P90: 0.320–0.429`).
- **Example 4 (8 channels, `AL + AR`, 35 mm):** Keeps `62.86%` field retention, `19.11%` sensitivity, and `20.68%` / `20.10%` localization (search / evaluation). Under `standard/2` [session robustness](../docs/model-and-metrics.md#cross-session-robustness): `58.93%` after losing the worst single electrode, `55.68%` median with 2/8 dropped, and `62.25%` / `60.45%` under unequal noise (`s = 0.5 / 1.0`). When `scalp-node-table` is installed, cap re-placement scores are also written.

## Comparing runs

Compare numerical scores across machines (all 39 checked within `1e-6`), not raw cache keys (which include the Python path). For Example 3, install all 11 head packages via the [SoftwareX reproduction guide](../docs/reproduce-softwarex.md).

Run `.venv/bin/eeglayoutlab examples run --update-expected` in a source checkout only after an intentional model/method change. Legacy `node examples/run-examples.mjs` covers Examples 1–3 only (Node refuses 8-channel Example 4).
