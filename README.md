# EEGLayoutLab

**Design, test, and compare 8–64 channel EEG electrode layouts on realistic 3D head models.**

[Try Live Demo](https://eeglayout.org) · [Documentation](https://eeglayout.org/docs/) · [User Manual](docs/user-manual.md) · [简体中文指南](docs/getting-started.zh-CN.md) · [中文使用手册](docs/user-manual.zh-CN.md) · [SoftwareX reproduction](docs/reproduce-softwarex.md) · `GPL-3.0-only`

![EEGLayoutLab workspace home screen](docs/images/workspace-first-launch.svg)

## Why EEGLayoutLab?

A 64-channel lab cap covers the whole scalp, but wearable headsets only have room for 8 to 32 electrodes around the forehead, ears, or low-hair areas. Guessing where to place them wastes months of hardware prototyping.

EEGLayoutLab lets you design and test compact EEG layouts on 3D finite-element head models *before* you build anything. Every layout is scored against a standard 64-channel whole-head cap (`standard64 = 100%`) using three numbers:

| Metric | What it answers |
| --- | --- |
| **`R_field`** | How much of the whole-head brain signal your compact layout still captures |
| **`R_sens`** | Whether weak or hard-to-reach brain regions stay detectable |
| **`R_loc`** | How accurately you can locate where a signal originated in the brain |

![Comparison of two 8-channel around-ear EEG layouts](docs/images/bilateral-ear-8-comparison.en.png)

*Earlier example (v1.0.0). The [SoftwareX guide](docs/reproduce-softwarex.md) uses the corrected search, which changes two positions in layout B.*

## What you can do

- **Search compact layouts (8–64 channels)** — Optimize electrode placement in forehead, around-ear, or low-hair zones, sweep channel counts and `4–12 mm` spacing, or drag electrodes manually on a 3D head.
- **Target specific brain activity** — Guide the search with recorded EEG (EDF, BDF, BrainVision, EEGLAB), cognitive task presets, MNI coordinates, or fMRI NIfTI maps.
- **Compare designs side by side** — Rank layouts on a Pareto frontier, check them against a target threshold (`35%` light wearable, `60%` targeted ROI, `85%` dense array), and compare physics-based scores against simple geometric distance.
- **Fit real heads & wearable hardware** — Adapt any layout to an individual head from tape measurements or front/side photos, and generate adult S/M/L plunger-stroke and tolerance tables for mechanical design.
- **Stress-test before building** — Test how a layout holds up across 11 validation heads, skull conductivity shifts, cap movement, electrode dropout, or your own MRI head model.
- **Simulate, export & reproduce** — Generate realistic EEG traces with ECG/EOG artifacts, import/export BIDS, `.elc`, and `.sfp` coordinates, and download self-contained delivery packages that open directly in any browser.

## Quick start

### Option 1: Try online (no install)

Open **[eeglayout.org](https://eeglayout.org)** for a read-only preview with saved layouts, 3D head views, and comparisons.

### Option 2: Install with one command (Apple Silicon macOS, Linux x86_64)

Without Conda, and without administrator rights:

```sh
curl -fsSL https://eeglayout.org/install.sh | sh
```

If you already use Conda:

```sh
conda env create -f https://eeglayout.org/environment.yml
conda activate eeglayoutlab
eeglayoutlab quickstart
```

Both install the same packages. The first start downloads the model data (`1.80 GB`, or `0.41 GB` for layout search only) and opens the app in your browser (supports English and 简体中文). A computer with `8 GB` of memory is enough for everyday use ([hardware](docs/installation.md#hardware-memory-disk-and-processors) · [中文](docs/installation.zh-CN.md#硬件配置内存磁盘与处理器)). Fixed versions, remote servers, updating and removal: [Installation manual](docs/installation.md#3-install-the-application) · [中文安装手册](docs/installation.zh-CN.md#3-安装应用).

### Option 3: Run from source

For development, and on a Mac for direct FEM, new single-dipole simulations and personal MRI heads. Install the [prerequisites](docs/source-installation.md#requirements), then run:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

This downloads and verifies the `282.5 MiB` base dataset, runs the starter examples, and opens the app. On Linux, follow the [Linux setup guide](docs/source-installation.md#linux-x86_64).

## How to use

The app is organized into four main workflows in the top bar:

1. **Browse or design** — Open **Layout → Layout List** to inspect saved designs, or **Layout → Region Design** to search a new 8–64 channel layout.
2. **Import, personalize, or edit** — Use **Coordinate Import** to score your own BIDS / `.elc` / `.sfp` montage or fit a layout to an individual head, and **Electrode Editor** to adjust individual electrodes.
3. **Compare & stress-test** — Open **Analysis → Compare Layouts** to compare two designs side by side, or **Robustness Studies** for multi-head, session-dropout, and S/M/L hardware sizing tests.
4. **Simulate & export** — Run **Signal Simulation** to inspect channel traces, or save snapshots and download offline delivery packages in **Research Projects**.

### Command line

Every evaluation, search, and robustness study also runs headlessly from the terminal:

```sh
# Launch the local web app for a workspace folder
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace

# Run the built-in reproducible examples
.venv/bin/eeglayoutlab examples run --skip-cross-head

# List all scientific and workspace commands
.venv/bin/eeglayoutlab --help
```

See the [command-line reference](docs/command-line.md) and [`examples/`](examples/README.md) for scripted workflows. To call the same calculations from Python, in your own process, see the [Python API](docs/python-api.md). To add a noise model, a layout metric or a coordinate format of your own, see [Plugins](docs/plugins.md).

## Model data & SoftwareX reproduction

A local install downloads the public base data bundle automatically (`282.5 MiB`): [eeglayoutlab-data-v1.tar.gz](https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0/eeglayoutlab-data-v1.tar.gz) ([SHA-256](https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0/eeglayoutlab-data-v1.tar.gz.sha256)). The data packages `base`, `scalp-node-table` and `head-ernie_xh` are published on the GitHub Release [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0), and `eeglayoutlab data install` downloads them by name ([data packages](docs/data-packages.md)).

For Figure 2 and Table 1, follow the [reproduction guide](docs/reproduce-softwarex.md) and use [commit `72eb035`](https://github.com/Yiming-S/EEGLayoutLab/tree/72eb035717cc4881adf722dc62a53d9c8d599f84). This build includes a search correction made after the v1.1.0 release. Both searches run on Apple Silicon macOS 14 or later with the public Ernie base. The [optional cross-head example](docs/reproduce-softwarex.md#optional-cross-head-example) requires ten additional IXI head packages.

Download the [layouts, group results and scripts from Zenodo](https://doi.org/10.5281/zenodo.25859526) and open `REPRODUCE.md` at the top of the extracted archive. The group results let you check all six rows of Tables 2 and S1 and the four paired comparisons in Table S2 without installing EEGLayoutLab or downloading EEG recordings.

## Documentation

| Topic | Link |
| --- | --- |
| Getting started (简体中文) | [docs/getting-started.zh-CN.md](docs/getting-started.zh-CN.md) |
| User manual (step-by-step) | [English](docs/user-manual.md) · [简体中文](docs/user-manual.zh-CN.md) |
| Installation manual | [English](docs/installation.md) · [简体中文](docs/installation.zh-CN.md) · [Source setup](docs/source-installation.md) |
| Model, metrics & literature | [Model and metrics](docs/model-and-metrics.md) · [Method details](docs/method-details.md) · [References](docs/references.md) |
| Command-line interface | [docs/command-line.md](docs/command-line.md) · [Examples](examples/README.md) |
| Python API | [docs/python-api.md](docs/python-api.md) |
| Plugins | [docs/plugins.md](docs/plugins.md) · [Example plugins](examples/plugins/README.md) |
| Coordinate & BIDS formats | [docs/coordinate-file-interface.md](docs/coordinate-file-interface.md) |
| SoftwareX reproduction | [docs/reproduce-softwarex.md](docs/reproduce-softwarex.md) · [Data packages](docs/data-packages.md) |
| Architecture & contributing | [Architecture](docs/architecture.md) · [Architecture map](https://eeglayout.org/docs/architecture-map/) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) |

## Citation & license

If you use EEGLayoutLab in academic work, please cite [`CITATION.cff`](CITATION.cff) (or use GitHub's **Cite this repository** button).

- **Code & documentation:** © 2026 Yiming Shen, licensed under [GPL-3.0-only](LICENSE).
- **Example plugins:** the templates in [`examples/plugins/`](examples/plugins/) are MIT-licensed, so they can be copied freely.
- **Ernie head model & derived data:** Files in `webapp/public/models/ernie/` and `webapp/public/data/` are derived from [SimNIBS example dataset v4.1](https://github.com/simnibs/example-dataset/releases/tag/v4.1) and licensed under **CC BY-NC 4.0** (non-commercial use with attribution). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full notices.

## Acknowledgments

David Degras-Valabregue, PhD · Yi Wang, PhD · Xi(Chase) Jiang, PhD
