# Data and reproducibility

Code and model data ship separately. [`data/manifest.json`](../data/manifest.json) (`eeglayoutlab-data-bundle/1`) lists every file in the base bundle with its root-relative path, byte size, and SHA-256.

## What is included

The base bundle holds the 21 files (`406,226,293` bytes / `387.41 MiB`) required by the app: forward bank, candidate geometry, source arrays and manifest, surface-admission mask, Ernie volume mesh, scalp mappings, supplied result records, and `data/SOURCES.md`. Compact display meshes and browser result files live separately under [`webapp/public/`](../webapp/public/).

## Install and verify

Download `eeglayoutlab-data-v1.tar.gz` and `eeglayoutlab-data-v1.tar.gz.sha256` from [Release v0.2.0](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0) into `releases/` (no GitHub login needed):

```sh
mkdir -p releases
eeglayoutlab_release=https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz" -o releases/eeglayoutlab-data-v1.tar.gz
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz.sha256" -o releases/eeglayoutlab-data-v1.tar.gz.sha256
(cd releases && shasum -a 256 -c eeglayoutlab-data-v1.tar.gz.sha256)
python3 scripts/data_bundle.py install releases/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py verify
```

On Linux, use `sha256sum -c`. The installer uses only the Python standard library, enforces a byte-identical manifest match against your checkout, and rejects unexpected files, symlinks, or path traversal. Pass `--root` to target another checkout.

## Export a matching bundle

From a verified checkout:

```sh
mkdir -p releases
python3 scripts/data_bundle.py export --output releases/eeglayoutlab-data-v1-export.tar.gz
```

Exports only the files listed in `data/manifest.json`, excluding local job caches and runtimes.

## Why the relative paths matter

Pointers under `results/v2/` and [`configs/ernie_fem_point_pilot.json`](../configs/ernie_fem_point_pilot.json) locate meshes, source arrays, and banks relative to the scientific root. Keep these paths intact; installing via `data_bundle.py` or `eeglayoutlab data compose` recreates them cleanly.

## New records and cache behavior

New jobs write requests, results and diagnostics in the data directory's `results/` and their caches in its `cache/` (0.4.0; under `results/v2/` of the root before). Changing threshold `AR` (`τ`) reuses saved scores; changing layout, model inputs, code, or runtime produces a new cache key. Since 0.4.0, keys name the data packages by their content and the runtime by platform and numerical distributions, and hold no path ([design 0003](design/0003-identity-at-1.0.md)): moving a checkout or installing elsewhere keeps the keys, while upgrading NumPy, SciPy or another named library changes them; records of earlier keys stay on disk. Records that 0.3 and earlier saved under `results/v2/*_jobs` are listed read-only in the library ("Records of 0.3 and earlier · Read only"): opened, compared, exported and cited as saved, never reused by a new key.

## Reproducible comparisons

Record layout coordinates, source/dictionary protocol, head and bank identities, noise/seed settings, search budget, code commit, and numerical environment. Since 0.3.0, searches stop at a fixed work budget (`provenance.search_budget`) and reproduce across machines for identical inputs and runtime; runs cut early by `time_limit_seconds` (`deadline_reached`) are not cached. Keep the 30-condition production fixed-area protocol (4,096 / 256 sources) separate from the 512-source re-evaluation. Source terms are in [`data/SOURCES.md`](../data/SOURCES.md) and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Optional scenario tables and head packages

Conductivity-scenario tables (`results/v2/scalp_node_table_scenarios/`) and head packages (`results/v2/heads/`) are built by the workers `eeglayoutlab.workers.build_scalp_node_table` and `eeglayoutlab.workers.build_head_package` (`PYTHONPATH=src python -m <module>` from a checkout; scripts until 0.4.0) and installed via [data packages](data-packages.md). Since 0.3.0, `--head` builds tables by source reciprocity (`3.2e-13` relative difference vs. node-loads on `ixi230`, ~6× faster; [build details](server-deployment.md#building-head-packages)). All 11 published head packages record root-relative input paths only (no build-machine home paths).

- **`ernie_xh`:** Built from SimNIBS example dataset v4.1 (CC BY-NC 4.0).
- **`ixi*` packages:** Built with SimNIBS `charm` from the [IXI dataset](https://brain-development.org/ixi-dataset/) (CC BY-SA 3.0; archives `IXI-T1.tar` MD5 `34901a0593b41dd19c1a1f746eac2d58`, `IXI-T2.tar` MD5 `e3140d78730ecdd32ba92da48c0a9aaa`).
  - Selected lowest-numbered T1+T2 subjects per site without demographic filtering: Guys (`IXI002`, `017`, `019`, `020`), HH (`IXI012`, `013`, `015`), IOP (`IXI035`, `230`, `231`).
  - `IXI014` skipped (coarse 5 mm T2 slices); `IXI016` excluded after failing source QA (15 right-parietal sources in skull, up to 4.2 mm from grey matter; replaced by `IXI020`).
  - `IXI002` and `IXI012` resumed after installing Rosetta 2 (`charm_action: "adopt"`); `IXI015`, `017`, `019`, `020`, `035`, `231` used `--charm-forceqform` for header rounding differences (≤ `2.3e-5`).

## Personal heads from MRI

Personal MRI heads (`personal-<12 hex>`) live strictly inside the workspace `W/heads/<id>` (mode `0700`) and never under the shared root `R` ([API formats](../contracts/api-formats.md#personal-heads-python-service-only)):

- **Layout:** `head.json`, uploaded scans in `inputs/`, `charm/` output, `results/v2/heads/<id>/` (package + table), and `logs/`. Deleting the head removes `W/heads/<id>` without touching original scans elsewhere or the evaluation records in the data directory.
- **Build:** `eeglayoutlab.workers.build_head_package --package-root P` builds the package; `eeglayoutlab.workers.build_scalp_node_table --repository-root P --jobs 3 --block-size 16 --method source-reciprocity` builds the table. Header rounding mismatches (≤ `1e-3`) automatically pass `--charm-forceqform`.
- **Privacy & keys:** Scans, `charm` outputs, and scalp meshes stay in `W` and never enter `R`, study exports, or deliveries; worker logs in `R` rewrite workspace paths to `workspace:`. Evaluation keys hash `workspace:heads/<id>/…` plus `personal_head.py`, so personal-head records cannot be recomputed in another workspace.

## Searches on another head

A radius search with `head_id` derives the target head's candidate bank, spacing cover, and lead-field rows in ~3 s on startup (the worker module `eeglayoutlab.workers.run_head_radius_compute`) and saves the layout in Ernie coordinates under `<data dir>/results/radius-search/<key>/`.

- **Keys:** Combines radius code + head-search worker imports + the head package's six files, table manifest/index/rows, and native interpreter fingerprint (`eeglayoutlab search --head <id>` produces the same key as the web service).
- **Personal heads:** Uses `workspace:heads/<id>/…` and `personal_head.py`, stripping paths to `workspace:` in logs; CLI refuses personal heads.
- **Provenance:** `provenance.head_search` records package SHA-256, QA metrics, table ID, candidate counts, and site shares—never paths, labels, or head coordinates.

## Recorded EEG

Raw recordings stay in place on disk. `eeg-summary` writes channel covariance plus each input file's byte size and SHA-256 (including `.vhdr`/`.eeg` or `.set`/`.fdt` pairs; BrainVision marker files are unused), plus `source.recording_sha256` identifying the recording independently of its directory. **Analysis → Channel Subsets (`/channels`)** runs entirely in the browser on uploaded summaries. Public datasets cited in [Model and metrics](model-and-metrics.md#data-derived-source-prior) are not redistributed with this repository.
