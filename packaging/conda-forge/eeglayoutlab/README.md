# conda-forge recipe for eeglayoutlab (draft)

A rattler-build recipe (format v1) for building EEGLayoutLab in a local Conda channel (phase 3 of [design 0001](../../../docs/design/0001-local-first-architecture.md)). Since slice 13 of the [phase 4 plan](../../../docs/design/0001-phase-4-plan.md) it installs no scientific root (the `share/eeglayoutlab/root` of [design 0002](../../../docs/design/0002-installed-scientific-root.md)):

```text
$PREFIX/lib/python3.11/site-packages/eeglayoutlab/   the service, the workers and the science, all 9 scientific CLI commands,
                                                     examples & data CLI
  resources/                                         copies of the checkout's files the service and the workers read:
    configs/  data/{manifest.json,packages.json}  examples/  webapp/public/{data,models/ernie}/…
$PREFIX/bin/eeglayoutlab                             the entry point
$PREFIX/share/eeglayoutlab/web/                      the interface, exported as static pages at build time
$PREFIX/share/eeglayoutlab/docs/                     the documentation site (when mkdocs is available at build time)
```

The service runs on the package, the data directory and the data packages installed there. It starts a worker under the environment's interpreter, or the one `EEG_COMPUTE_PYTHON` names, through a small loader (`jobs.launch.LOADER`) that imports the installed package alone and runs `eeglayoutlab.workers.<name>` as `python -m` would, so `site-packages` is never put on another interpreter's path; a key hashes the worker's modules and the resources they declare where the worker reads them, in `site-packages`. `serve` finds the interface and the documentation in `share/eeglayoutlab/web` and `docs` itself. The build uses Node to export the static interface and generate `THIRD_PARTY_WEB_LICENSES.txt`. Install model files from a separate mirror with `eeglayoutlab data install --from`: it verifies the packages against the package's copy of `data/packages.json` and installs them in the data directory, where they are read; nothing is placed in the environment, and `data compose` refuses it (exit 2). Records that an installation of 0.3 or earlier left in `share/eeglayoutlab/root/results/v2` are listed read-only while that folder exists.

The packages of each release are installed from the website's channel, `https://eeglayout.org/conda` ([installation manual](../../../docs/installation.md#3-install-the-application)); `scripts/conda_channel.py` builds it from the release assets.

The recipe is not submitted to conda-forge yet. It builds the checkout it sits in (`source: path`); a submitted recipe takes the public release tarball and its SHA-256 after `cortech` is on conda-forge.

| File | Purpose |
| --- | --- |
| `recipe.yaml` | Requirements, entry point, bundled web license file and package tests |
| `build.sh` | Builds the interface, generates `THIRD_PARTY_WEB_LICENSES.txt`, installs `eeglayoutlab` with its resources, copies the interface (without the `.br`/`.gz` sidecars) to `share/eeglayoutlab/web` and, when `mkdocs` is available, builds the documentation into `share/eeglayoutlab/docs` |
| `run_test.py` | Package test: no `share/eeglayoutlab/root` and no checkout, the interface and documentation in `share/eeglayoutlab`, every resource installed, `default_repository_root()` (the package's resources), worker interpreter, `interface_dir`/`docs_dir`/`legacy_root`, numerical-closure `environment:` rows, the closure manifest of the installed package, a worker's start, fixture `data build`/`install`/`verify`, and `design`/`export` without Node |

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

All code items required by [design 0002](../../../docs/design/0002-installed-scientific-root.md) and Phase 3 Slices 2–9 & 11–13 are implemented and verified. Phase 4, slice 13 replaced design 0002's installed root; the items below describe the installed form since then:

1. **Default root (`Slice 2`; phase 4, slice 13).** `default_repository_root()` selects the checkout holding the package, else the installed package's resources (`package_root()`), which hold no data. `serve`, `data install`, `examples run` and all scientific CLI commands need no `--root` in the installed form. `data compose` and `data install --compose` are checkout tools and refuse it (exit 2).
2. **Default worker interpreter (`Slice 2`, `U8`).** In the installed form, workers run with `<realpath(sys.prefix)>/bin/python` without `EEG_COMPUTE_PYTHON`.
3. **Nothing written in the environment (`Slice 2`; phase 4, slices 11 and 13).** The service keeps its records and caches in the data directory, so a read-only environment is served; `serve` (including `--cache-only`) exits 2 when the data directory is not writable.
4. **Deliveries (`Slice 2`).** Delivery exports read version metadata from the distribution `eeglayoutlab` (named `compact-eeg` until 0.4.0) and reference the package's copy of `configs/runtime/manifest-linux-64.json` when no managed SimNIBS runtime is present.
5. **Environment identity (`Slice 3`, `U16`, `U17`; phase 4, slice 10).** An identity names the runtime in its member `runtime`: the platform and the version and build of each numerical distribution (from its conda record, else its metadata), with no path and no `environment:` rows. The same code, data and runtime therefore give the same keys in the installed form as in a checkout.
6. **Pure-Python scientific CLI & examples runner (`Slices 4–7 & 11–13`).** `design`, `export`, `evaluate`, `search`, `eeg-summary`, `prior`, `channels`, `pareto`, `study` and `examples run` all run in Python without Node.js; `examples run` writes to `./eeglayoutlab-examples` by default in an installed environment, reads its inputs from the package's resources, and refuses an output directory inside the environment (`U14`; phase 4, slice 13).
7. **Data package index (`Slice 8`; phase 4, slices 9 and 13).** The package's copy of `data/packages.json` lists 15 packages. `eeglayoutlab data install` resolves their dependencies, verifies manifests and `base` bundle digests, and installs them in the data directory, where the service and its workers read them; nothing is placed in the environment.
8. **Bundled web license inventory (`Slice 9`).** `webapp/scripts/third-party-licenses.mjs` generates `THIRD_PARTY_WEB_LICENSES.txt` during `build.sh` for inclusion via `recipe.yaml`'s `license_file`, excluding build-only dependencies.

## Verification history (macOS arm64)

- **2026-11-23 (initial recipe build):** Built `eeglayoutlab-0.2.0` (`62 MB`) with `rattler-build 0.81.0`, resolved 90 packages (`2.3 GB`, Python 3.11.18, `libopenblas 0.3.34`), composed `base`, `scalp-node-table` and all 11 rebuilt heads (zero home-directory paths), and matched all 24 scores of `expected.json`.
- **2026-11-26 (post-0002 & Phase 3 Slices 2–18 preparation):** Verified `third-party-licenses.mjs` (55 bundled client npm packages, zero copyleft/CC-BY packages), `recipe.yaml` YAML schema, `run_test.py` on an installed-layout prefix without `--root` or `EEG_COMPUTE_PYTHON` (verifying `default_repository_root()`, `<realpath(P)>/bin/python`, numerical-closure `environment:` rows, non-macOS `runtime_identity` co-presence assertion for Linux `Slice 18`, fixture `data install`/`verify`, and `design`/`export`), and end-to-end `data install --from` + `eeglayoutlab examples run` across all 3 examples (all 24 scores matching `expected.json` within `1e-6`, and run/study/SVG/montage outputs matching the Node runner byte-for-byte with worker timings masked).
- **2026-12-16 (1.0.0, plan 0007):** Built `eeglayoutlab-1.0.0` (`19.8 MB`, `noarch: python`) with `rattler-build 0.81.0` as `package.yml` builds it, against a local `cortech` channel built the same way (Python 3.11, deployment target 14.0). `build.sh` built the interface and its licence list (55 bundled npm packages); with no `mkdocs` in the build environment it built no documentation, as in CI. The recipe's tests passed: the imports, `pip check`, `run_test.py`, the commands' help and `tests/test_iid_pin.py` (19 passed). CI moved from 0.35.5 to 0.81.0.

**Remaining before conda-forge submission:**
- A real `rattler-build` package of the layout without a root (phase 4, slice 13) on Linux, and with its documentation (`mkdocs build --strict` in `build.sh`): macOS without documentation is done (2026-12-16).
- `cortech` submitted and merged on `conda-forge/staged-recipes` first (`U22`).
- Public repository switch (`U28`), release tarball URL + SHA-256 in `source`, and Zenodo data release (`U18`, `U20`).
- First GitHub Actions Linux run of `checks.yml`, `data.yml`, `package.yml`, `browser.yml` and `release.yml` after pushing (`Slice 10` & `Slice 18`).
