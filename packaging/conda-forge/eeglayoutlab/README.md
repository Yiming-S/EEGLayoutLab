# conda-forge recipe for eeglayoutlab (draft)

A rattler-build recipe (format v1) for building EEGLayoutLab in a local Conda channel (phase 3 of [design 0001](../../../docs/design/0001-local-first-architecture.md)). It installs the layout decided in [design 0002](../../../docs/design/0002-installed-scientific-root.md):

```text
$PREFIX/lib/python3.11/site-packages/eeglayoutlab/   the service, all 9 scientific CLI commands, examples & data CLI
$PREFIX/bin/eeglayoutlab                             the entry point
$PREFIX/share/eeglayoutlab/root/                     the scientific root R
  src/eeglayoutlab/{__init__.py,workers/,core/,forward/,adapters/,workflows/}  scripts/  configs/  examples/
  data/{manifest.json,packages.json,SOURCES.md,README.md}
  webapp/public/  webapp/dist/client/                the interface, exported as static pages at build time
```

R holds a copy of the worker modules and of the science they import (`eeglayoutlab/__init__.py`, `eeglayoutlab/workers/` and the modules of `core/`, `forward/`, `adapters/` and `workflows/` that the manifest of the workers' import closures names, nothing of the task system; until 1.0 the science was the package `compact_eeg`, installed under R only; `python -m eeglayoutlab.workers.closure --copy-to` copies them): the service starts a worker as `python -m eeglayoutlab.workers.<name>` with `R/src` first on its import path, so the worker that runs is the file under R that its cache key hashes. The build uses Node to export the static interface and generate `THIRD_PARTY_WEB_LICENSES.txt`. Install model files from a separate mirror with `eeglayoutlab data install --from`. It verifies the packages against `data/packages.json` and places them in R using hard links where possible and verified copies otherwise.

The recipe is not submitted yet. It builds the checkout it sits in (`source: path`); a submitted recipe takes the public release tarball and its SHA-256 after `cortech` is on conda-forge.

| File | Purpose |
| --- | --- |
| `recipe.yaml` | Requirements, entry point, bundled web license file and package tests |
| `build.sh` | Builds the interface, generates `THIRD_PARTY_WEB_LICENSES.txt`, installs `eeglayoutlab` only, copies R |
| `run_test.py` | Package test: R tree (the workers and the science they import, byte for byte the installed package's files), `default_repository_root()`, worker interpreter, numerical-closure `environment:` rows, fixture `data build`/`install`/`verify`, and `design`/`export` without Node |

## Building and installing locally

```bash
rattler-build build -r packaging/conda-forge/eeglayoutlab --output-dir OUT -c file://CORTECH_CHANNEL -c conda-forge
```

```bash
conda create -p ENV --override-channels -c file://OUT -c file://CORTECH_CHANNEL -c conda-forge eeglayoutlab
```

Once installed in `ENV`, no `--root` or `EEG_COMPUTE_PYTHON` is needed:

```bash
ENV/bin/eeglayoutlab data install --from /path/to/mirror        # installs base + scalp-node-table into the data directory
ENV/bin/eeglayoutlab examples run --skip-cross-head             # runs examples 1, 2 & 4 into ./eeglayoutlab-examples
ENV/bin/eeglayoutlab serve                                      # starts local web workspace on 127.0.0.1
```

`EEGLAYOUTLAB_NPM_CACHE` points the build at an existing npm cache; empty, npm uses a cache in the work directory. `cortech 0.1` is not on conda-forge yet, so it comes from a local channel built from [`packaging/conda-forge/cortech`](../cortech/README.md).

## Design 0002 & Phase 3 implementation status

All code items required by [design 0002](../../../docs/design/0002-installed-scientific-root.md) and Phase 3 Slices 2–9 & 11–13 are implemented and verified:

1. **Default scientific root (`Slice 2`).** `default_repository_root()` selects the checkout holding the package, else `<realpath(sys.prefix)>/share/eeglayoutlab/root` when it holds `src/eeglayoutlab/workers`. `serve`, `data install`, `data compose`, `examples run` and all scientific CLI commands need no `--root` in the installed form.
2. **Default worker interpreter (`Slice 2`, `U8`).** In the installed form when R is the installed root, workers run with `<realpath(sys.prefix)>/bin/python` without `EEG_COMPUTE_PYTHON`.
3. **Read-only root (`Slice 2`; phase 4, slice 11).** The service keeps its records and caches in the data directory, so a read-only R is served; `serve` (including `--cache-only`) exits 2 when the data directory is not writable. `data compose` and `data install --compose`, which place files in R, still exit 2 when R or `results/v2` is not writable.
4. **Deliveries (`Slice 2`).** Delivery exports read version metadata from `compact-eeg` and reference `configs/runtime/manifest-linux-64.json` when no managed SimNIBS runtime is present.
5. **Environment identity rows (`Slice 3`, `U16`, `U17`).** Installed-form D, E, V2 and St identities include `environment:bin/python`, `environment:conda-meta/<name>.json` for the numerical closure only, and `METADATA` / `PKG-INFO` for `cortech`, `nibabel`, `numba`, `numpy`, `scipy` and `llvmlite`, verified against `<realpath(sys.prefix)>`.
6. **Pure-Python scientific CLI & examples runner (`Slices 4–7 & 11–13`).** `design`, `export`, `evaluate`, `search`, `eeg-summary`, `prior`, `channels`, `pareto`, `study` and `examples run` all run in Python without Node.js; `examples run` writes to `./eeglayoutlab-examples` by default in an installed environment and refuses paths inside R (`U14`).
7. **Data package index (`Slice 8`; phase 4, slice 9).** `R/data/packages.json` lists 15 packages. `eeglayoutlab data install` resolves their dependencies, verifies manifests and `base` bundle digests, and installs them in the data directory, where the service and its workers read them; nothing is placed in the installed root unless `--compose` is passed.
8. **Bundled web license inventory (`Slice 9`).** `webapp/scripts/third-party-licenses.mjs` generates `THIRD_PARTY_WEB_LICENSES.txt` during `build.sh` for inclusion via `recipe.yaml`'s `license_file`, excluding build-only dependencies.

## Verification history (macOS arm64)

- **2026-11-23 (initial recipe build):** Built `eeglayoutlab-0.2.0` (`62 MB`) with `rattler-build 0.81.0`, resolved 90 packages (`2.3 GB`, Python 3.11.18, `libopenblas 0.3.34`), composed `base`, `scalp-node-table` and all 11 rebuilt heads (zero home-directory paths), and matched all 24 scores of `expected.json`.
- **2026-11-26 (post-0002 & Phase 3 Slices 2–18 preparation):** Verified `third-party-licenses.mjs` (55 bundled client npm packages, zero copyleft/CC-BY packages), `recipe.yaml` YAML schema, `run_test.py` on an installed-layout prefix without `--root` or `EEG_COMPUTE_PYTHON` (verifying `default_repository_root()`, `<realpath(P)>/bin/python`, numerical-closure `environment:` rows, non-macOS `runtime_identity` co-presence assertion for Linux `Slice 18`, fixture `data install`/`verify`, and `design`/`export`), and end-to-end `data install --from` + `eeglayoutlab examples run` across all 3 examples (all 24 scores matching `expected.json` within `1e-6`, and run/study/SVG/montage outputs matching the Node runner byte-for-byte with worker timings masked).

**Remaining before conda-forge submission:**
- `cortech` submitted and merged on `conda-forge/staged-recipes` first (`U22`).
- Public repository switch (`U28`), release tarball URL + SHA-256 in `source`, and Zenodo data release (`U18`, `U20`).
- First GitHub Actions Linux run of `checks.yml`, `data.yml`, `package.yml`, `browser.yml` and `release.yml` after pushing (`Slice 10` & `Slice 18`).
