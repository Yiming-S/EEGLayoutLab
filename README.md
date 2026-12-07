# EEGLayoutLab

EEGLayoutLab designs, personalizes, and compares 8–64 channel EEG electrode layouts on 3D finite-element head models. You can search compact regional layouts (forehead, peri-auricular, or low-hair areas), project EEG or fMRI functional priors onto the cortex, fit layouts to an individual head from tape measurements or photos, estimate adult S/M/L wearable hardware tolerances, simulate signals, and export reproducible results.

Every layout is normalized against a whole-head 64-channel BioSemi reference (`standard64` = 100%) under the same head, source, and noise models, and each saved record keeps the exact inputs behind its scores.

EEGLayoutLab is free, non-profit open-source software licensed under GPL-3.0-only.

**Try it online:** a read-only preview runs at [eeglayout.org](https://eeglayout.org), with documentation at [eeglayout.org/docs](https://eeglayout.org/docs/).

[简体中文指南](docs/getting-started.zh-CN.md) · [Installation manual](docs/installation.md) · [User manual](docs/user-manual.md) · [中文使用手册](docs/user-manual.zh-CN.md) · [Source setup](docs/source-installation.md) · [Model and metrics](docs/model-and-metrics.md) · [References](docs/references.md) · [Command line](docs/command-line.md) · [Architecture](docs/architecture.md) · [Changelog](CHANGELOG.md)

## Features

- **Find layouts:** browse one row per layout with its retention scores, rank layouts within an evaluation condition by Pareto dominance, and open a dedicated page per layout showing all evaluations, the 3D head, coordinates, edited copies, and signal runs.
- **Design, personalize, and edit:** search 8–64 channel regional layouts (on Ernie, a packaged head, or a personal MRI head; [search on another head](docs/user-manual.md#search-on-another-head-design)), fit any layout to an individual head from circumference, cephalic index, or front/side photos (`eeg-personalized-montage/1`) and score it on the three nearest head models, edit saved 8–64 channel layouts, or evaluate imported coordinates on Ernie.
- **Explore K, spacing and seeds:** sweep electrode count, radius, region set, data prior, and search seed with per-region capacity shown beforehand; enforce `4–12 mm` minimum spacing; and collapse multiple search seeds into a single point with its range in the Pareto view ([user manual](docs/user-manual.md#layout-sweeps-bottom-of-design)).
- **Compare layouts:** pair any two layouts and evaluations side by side against a shared reference line `τ` (`35%` light wearable, `60%` targeted ROI, `85%` dense array) or custom metric bounds.
- **Test model assumptions & wearable hardware sizing:** evaluate layouts under alternative noise models, halved or doubled skull conductivity, 11 validation heads ([model](docs/model-and-metrics.md#model-mismatch-and-other-heads)), or a personal head built from your own MRI (`charm` on macOS, ≥ 48 GiB free RAM, ~45 min; [user manual](docs/user-manual.md#personal-head-from-mri-robustness)); test cross-session dropout, impedance imbalance, and cap shift (`standard/1` for 64 channels, `standard/2` for 8–63; [model](docs/model-and-metrics.md#cross-session-robustness)); and compute adult S/M/L plunger strokes, tangential drift, and pod-mount CAD tables (`eeg-hardware-sizing-reference/1`).
- **Use recorded EEG & fMRI priors:** compute channel covariances from EDF, BDF, BrainVision, or EEGLAB files to fit empirical priors and select optimal `K`-channel subsets, or project cognitive paradigm presets, MNI152 peak tables, and NIfTI-1 (`.nii` / `.nii.gz`) statistical volumes onto the 7 DK40 cortical regions (`eeg-data-prior/1`) ([model](docs/model-and-metrics.md#data-derived-source-prior), [command line](docs/command-line.md)).
- **Simulate signals:** pick cortical sources, waveforms, and ECG/EOG interference; inspect channel traces and replay saved runs.
- **Keep research projects:** save layout, edit, and signal snapshots with notes and comparison settings in your workspace.
- **Repeat evaluations:** batch-run explicit noise seeds, grid offsets, or multi-head evaluations with case-level summaries ([study protocol](docs/robustness-studies.md)).
- **Export and review:** download coordinates, scientific JSON, reports, and checksummed delivery packages that open directly in the browser without the original workspace.
- **Read the method:** see the full equations, validation scope, and topic-grouped [reference list](docs/references.md).

The interface supports English and Simplified Chinese. `eeglayoutlab serve` runs everything locally for one workspace, managing the Python/SimNIBS workers, exact cache reuse, and a persistent task queue.

## Run locally

On **Apple Silicon macOS**, install [Miniforge for arm64 and Node.js with npm](docs/source-installation.md#requirements), then run:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

This downloads and verifies the base dataset, builds the interface, runs Examples 1, 2, and 4, and opens the app in your browser. To reproduce the SoftwareX paper, follow the [version-pinned guide](docs/reproduce-softwarex.md). For Linux x86_64, see the [Linux setup](docs/source-installation.md#linux-x86_64). For the packaged Conda build, see the [local channel instructions](docs/installation.md#3-install-from-a-local-conda-channel).

`eeglayoutlab serve` runs the app for one **workspace** folder (defaults to the current directory), where it stores your task list, electrode names, robustness studies, and projects. Shared calculation caches live in `results/v2` under the scientific root (`$CONDA_PREFIX/share/eeglayoutlab/root/results/v2` in Conda, or the checkout's `results/v2` in a source install). The service binds to a free port on `127.0.0.1`, opens your browser automatically, and stops on **Control + C**. Running it again while active focuses the running instance. Pass `--port` to fix the port, `--no-browser` to print the URL instead, or `--cache-only` to browse without computing (see [CONTRIBUTING](CONTRIBUTING.md#the-local-service)). To run an end-to-end calculation check, use `eeglayoutlab doctor --smoke` (or `.venv/bin/eeglayoutlab examples run --skip-cross-head`). Once connected, **Tasks / Queue** shows the number of waiting tasks.

![Annotated Workspace home screen on first launch showing the five top-bar areas, connected task queue badge, language and theme switcher, and starting options](docs/images/workspace-first-launch.svg)

If you build the MkDocs site locally ([building the documentation](CONTRIBUTING.md#building-the-documentation)), the service serves it under `/docs/`; otherwise documentation links open on GitHub. For frontend work, `npm run dev` in `webapp/` proxies API calls to a running service ([CONTRIBUTING](CONTRIBUTING.md#interface-development)).

The legacy Node host (`npm start` in `webapp/`) remains frozen at `node-host-freeze` for hosted deployments. You can copy its projects, studies, and signal records into a local workspace with `eeglayoutlab workspace import-legacy` ([CONTRIBUTING](CONTRIBUTING.md#data-from-the-node-host)).

## Model data

A fresh source install needs the code and the base data bundle (frozen inputs and example records):

| File | Size | Use |
| --- | --- | --- |
| [Base data bundle](https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0/eeglayoutlab-data-v1.tar.gz) | 282.5 MiB | Model inputs and supplied records for the web application |
| [Bundle SHA-256 checksum](https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0/eeglayoutlab-data-v1.tar.gz.sha256) | Text | Verify the data archive before installation |

Both files download directly without authentication. Follow the [source installation guide](docs/source-installation.md) to verify the bundle and prepare the runtime, then launch as [above](#run-locally).

### SoftwareX reproduction

The full replay at commit `bdabbff` uses a 15.1 GB model mirror containing the base package, the nominal Ernie scalp-node table, and eleven head packages (135 verified files across 13 packages). Follow the [version-pinned SoftwareX guide](docs/reproduce-softwarex.md) for the exact commands.

Both clean runs finished all four examples and all eleven cross-head cases within `1e-6` of [the bundled references](examples/expected.json) across all 39 checked values:

| Clean environment | Packages verified | Examples passed | Cross-head cases completed | Maximum absolute difference |
| --- | ---: | ---: | ---: | ---: |
| Apple Silicon macOS | 13/13 | 4/4 | 11/11 | `0` |
| Ubuntu 24.04.5 x86_64 container under Rosetta | 13/13 | 4/4 | 11/11 | `2.69e-14` |

## How to use

The top bar has five areas: **Workspace**, **Layout**, **Analysis**, **Findings**, and **Documentation**.

1. **Start:** **Workspace** lists layout entry points, recent layouts, tasks, robustness studies, and projects.
2. **Browse:** **Layout → Layout List** shows one row per layout. **View layout** opens all evaluations of those coordinates, edited copies, signal runs, and links to comparison, offset tests, and robustness studies.
3. **Design:** **Layout → Region Design** sets region count, placement domain, channel budget (`8–64`), electrode diameter and minimum spacing (`4–12 mm`, with region capacity shown before running), maximum radius, and optional EEG/fMRI priors.
4. **Import, personalize, or edit:** **Layout → Coordinate Import** evaluates `8–64` coordinates on Ernie or fits any layout to an individual head from measurements or photos and scores it on the three nearest heads; **Electrode Editor** moves or toggles electrodes on a saved `8–64` layout. The [coordinate-file interface](docs/coordinate-file-interface.md) accepts BIDS (`electrodes.tsv` + `coordsystem.json`) in Ernie, MNI, or landmark frames, `.elc`/`.sfp` montages, and 10-05 label lists, and exports 2D SVG/PNG figures.
5. **Compare:** **Analysis → Compare Layouts** compares any two evaluations against reference line `τ` or custom bounds and exports coordinates, Markdown reports, or reproducibility bundles.
6. **Repeat & size hardware:** **Analysis → Robustness studies** runs seed, grid-offset, or 11-head batches on `8–64` channel designs, or projects any layout across adult S/M/L heads for plunger-stroke and CAD tables.
7. **Simulate:** **Analysis → Signal Simulation** runs cortical source scenarios with selectable waveforms and ECG/EOG interference.
8. **Use recorded EEG & fMRI priors:** run `eeg-summary` and `prior` on the [command line](docs/command-line.md), or build priors in the browser from cognitive presets, MNI152 peaks, or NIfTI-1 volumes on **Region Design** and **Coordinate Import**. Load covariance summaries in **Analysis → Channel Subsets** to select optimal `K`-channel subsets.
9. **Read the results and method:** **Findings** shows the total-area study and two historical batches; **Documentation** links to the user guide, [model and metrics](docs/model-and-metrics.md), [method details](docs/method-details.md), [historical studies](docs/historical-studies.md), [validation](docs/validation.md), and [references](docs/references.md).

The [command line](docs/command-line.md) runs the same evaluations, searches, and studies headlessly. [`examples/`](examples/README.md) contains four reproducible examples with expected scores: standard 64, two-region search, eleven-head study, and 8-channel search with session robustness.

**Research Projects** stores self-contained snapshots of layouts, edits, signal runs, notes, and comparison settings under `<workspace>/projects/`. Downloaded delivery packages bundle the exact JSON records, checksums, report, and model/runtime identities; open any local package in **Research Projects → Open a local delivery package** or at `/deliveries`.

Switch between English and Simplified Chinese in the upper right. Moving the **Scenario Reference Line (`τ`)** updates pass/fail comparisons immediately on saved scores without recomputing.

Layouts are designed and scored on the SimNIBS Ernie head by default, and installed head packages extend evaluation to other heads. See [Model and metrics](docs/model-and-metrics.md) for definitions and the [reference list](docs/references.md) for the supporting literature.

## Verification

Automated tests cover coordinate-name round trips, per-electrode review, workspace projects, delivery viewing, scientific regression, robustness studies, task reconciliation, backup/restore, and full parity between the Python service and the legacy Node host on synthetic roots and live installations ([phase 2 results](docs/design/0001-phase-2-plan.md#phase-2-results)). GitHub Actions runs fast checks (`checks.yml`), data checks (`data.yml`), Conda packaging (`package.yml`), headless Chrome workflows (`browser.yml`), and release/docs staging (`release.yml`) on Linux x86_64 and macOS arm64 ([verification tiers](CONTRIBUTING.md#verification-tiers)).

A fresh native FEM solve matched the qualified `128 × 4352` forward field, projected coordinates, signal arrays, and numerical quality fields of the saved baseline without modifying any of the 95 tracked scientific source or input files. Eight batch cases were recomputed independently through the single-case entry point and matched verbatim, with case-level quantiles cross-checked in NumPy.

See [CONTRIBUTING.md](CONTRIBUTING.md) for test tiers, [native release gate](docs/native-release-gate.md) for new-solve checks, and [task reconciliation](docs/task-reconciliation.md) for interrupted-task recovery.

## Deployment and operations

The app is built to run locally for one user. Hosted deployments remain on the frozen legacy Node host (`node-host-freeze`), which provides HTTPS proxy rules, request logging, health probes, disk/memory admission checks, maintenance draining, and backup/restore tools ([server configuration](docs/server-deployment.md), [web operations](docs/web-operations.md)).

A static read-only [showcase](docs/showcase.md) runs at [eeglayout.org](https://eeglayout.org). Versioned model archives are managed with `eeglayoutlab data` ([data packages](docs/data-packages.md)). See [architecture](docs/architecture.md) for module structure.

## Repository structure

| Directory | Contents |
| --- | --- |
| [`contracts/`](contracts/) | Shared layout types, API format documentation and cross-language examples |
| [`webapp/`](webapp/) | Feature workspaces, shared task client, modular viewer, and the legacy Node host |
| [`src/compact_eeg/`](src/compact_eeg/) | Scientific methods and computation workflows |
| [`src/eeglayoutlab/`](src/eeglayoutlab/) | The `eeglayoutlab` command: the local service (`serve`), all nine scientific CLI commands (`design`, `export`, `evaluate`, `search`, `study`, `pareto`, `eeg-summary`, `prior`, `channels`), `quickstart`, `doctor`, `examples run`, request schemas, and data-package tools |
| [`configs/`](configs/) | Scientific configuration, runtime locks and deployment environment template |
| [`packaging/`](packaging/) | `rattler-build` Conda recipes and verification scripts for `cortech` and `eeglayoutlab` |
| [`scripts/`](scripts/) | Identity-locked worker entry points, source setup, offline table/head builders, and release checks ([index](scripts/README.md)) |
| [`tests/`](tests/) | Scientific, service, CLI, and cross-language parity regression tests |
| [`.github/workflows/`](.github/workflows/) | Automated CI tiers (`checks`, `data`, `package`, `browser`, `docs`, `pages`, `release`) |
| [`docs/`](docs/) | Architecture, manuals, methods, references, data, validation, design records and deployment documentation |
| [`examples/`](examples/) | Reproducible command-line examples with expected scores |
| [`data/`](data/) | Data inventory, package release index (`packages.json`), and source attribution |

Git tracks source code, display assets, configs, docs, and tests; installed environments, job caches, and local captures stay out of Git.

## Copyright and third-party material

© 2026 Yiming Shen. Original code and documentation are licensed under [GNU General Public License version 3 only (GPL-3.0-only)](LICENSE).

**Model data files are under a separate license.** The Ernie meshes, MNI mapping, and Ernie results in `webapp/public/models/ernie/` and `webapp/public/data/` are derived from SimNIBS example dataset v4.1 and carry CC BY-NC 4.0 (non-commercial use with attribution). Each directory has a `NOTICE.md` listing its files and terms; full attributions are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Acknowledgments

- David Degras-Valabregue, PhD
- Yi Wang, PhD
- Xi(Chase) Jiang, PhD
