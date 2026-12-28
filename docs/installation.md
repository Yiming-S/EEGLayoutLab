# Installation Manual

Open the [online showcase](https://eeglayout.org/) to browse and download saved layouts without installing anything. To run calculations on your own machine, [install the application](#3-install-the-application) with one command.

[User Manual](user-manual.md) · [Source Installation (for Contributors & SimNIBS FEM)](source-installation.md)

## Quick start

Without Conda (nothing else is needed, and no administrator rights):

```sh
curl -fsSL https://eeglayout.org/install.sh | sh
```

With Conda:

```sh
conda env create -f https://eeglayout.org/environment.yml
conda activate eeglayoutlab
eeglayoutlab quickstart
```

[Section 3](#3-install-the-application) describes both, for Apple Silicon macOS and Linux x86_64.

## Start from source on Apple Silicon macOS

For development, direct SimNIBS solves, new single-dipole simulations and personal MRI heads. Install the prerequisites in the [source installation guide](source-installation.md), then run:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

This sets up the base data, runs a quick check, and opens the app in your browser. The public `v0.2.0` base archive covers regional layout search on macOS. The coordinate table and the Ernie head are published as well and install by name (`.venv/bin/eeglayoutlab data install scalp-node-table`). The two skull-conductivity tables and the ten IXI heads are not published yet and need a maintainer-supplied model mirror (`--from`). For Linux x86_64, see the [Linux instructions](source-installation.md#linux-x86_64). To reproduce Figure 2 and Table 1, follow the [SoftwareX guide for commit `72eb035`](reproduce-softwarex.md).

## 1. Choose your installation route

| Route | Who it is for | Prerequisites | Time & disk |
| --- | --- | --- | --- |
| **1. Online Read-Only Showcase** (`eeglayout.org`) | Collaborators or reviewers inspecting the 30-condition Pareto results, 3D head, comparisons, or saved delivery packages | Modern browser with WebGL | Instant · `0 GB` |
| **2. The application** ([section 3](#3-install-the-application)) | Research on your own computer or a server: search, evaluation, robustness studies, v1 signal simulation | None with `install.sh`; or Conda, mamba or micromamba | ~1–5 min + model data · `0.41 GB` base / `1.80 GB` + table / `15.1 GB` 11-head mirror (+ `0.6 GB` application) |
| **3. Source installation** ([guide](source-installation.md)) | Development; on macOS, also direct SimNIBS solves, new single-dipole simulations and custom head builds | `python3 >= 3.9`, Conda, Git, and `Node.js >= 22.18.0` unless a [release provides the interface](source-installation.md#requirements) | ~5–15 min · `0.41 GB` base / `1.80 GB` + table / `15.1 GB` 11-head mirror (+ ~3–5 GB runtime) |

![Three installation routes side by side: Online Read-Only Showcase, the application installed with one command or Conda, and Source Installation](images/install-routes.svg)

## 2. System and directory requirements

| Platform | Supported architecture | Minimum OS / libc | Notes |
| --- | --- | --- | --- |
| **macOS** | Apple Silicon (`osx-arm64`, M1 / M2 / M3 / M4) | macOS 14 Sonoma or newer | Use native arm64 Miniforge or micromamba, not Intel x86_64 under Rosetta |
| **macOS (Intel)** | No native build | Docker Desktop | Run the Linux version in a Docker container ([steps](source-installation.md#intel-mac)) |
| **Linux** | 64-bit x86 (`linux-64`) | `glibc >= 2.28` (Ubuntu 22.04 / 24.04, Debian 12, RHEL 8 / 9) | Works headless with `--no-browser` and SSH port forwarding |
| **Windows** | WSL2 (`linux-64`), untested | Windows 11 + WSL2 Ubuntu 24.04 | Follow the Linux steps inside WSL2 |

### Hardware: memory, disk and processors

**Memory.** A computer with **8 GB** is enough for everyday use: layout search, scoring your own coordinates with `scalp-node-table`, the electrode editor, v1 signal simulation and browsing results.

| Use | Memory | What this rests on |
| --- | --- | --- |
| **Everyday use** | **`8 GB`** | In the sessions measured, all of the application's processes together peaked at about `1.5 GiB`. By the table below, the most that everyday use has running at once is `2.6 GiB` (the service, a search with a data prior and an evaluation). The release checks run three of the four examples and, through the service, a search, an evaluation, an edit, eight robustness cases and a signal simulation on GitHub's hosted machines, which have `7 GB` (Apple Silicon, 3 cores) and `16 GB` (Linux x86_64, 4 cores) as of 2026-12. Nothing was run on a smaller computer than these. |
| A smaller Linux computer | `4 GB` should do | An estimate from the figures below, not a test. Calculations then mostly run one after another. Under WSL2 or Docker, what counts is the memory given to the Linux environment. |
| One layout shared by several heads | `8 GB` for a few heads; `16 GB` recommended for all 11 | The search takes `0.8 GiB` and about `0.33 GiB` for each head: measured `1.4 GiB` for 2 heads, `4.3 GiB` for all 11 packaged heads. With the service and an evaluation beside it, 11 heads come to about `5.3 GiB` before the browser and the system. The computer sizes are estimates from these figures; no small computer was used. |
| Direct FEM solve (scoring coordinates on a [source installation](source-installation.md) on a Mac without `scalp-node-table`) | `16 GB` recommended | Measured peak `3.9–4.3 GiB`. A solve that runs alone should fit a Mac with `8 GB`; that was not run. |
| Personal head from MRI (source installation on a Mac) | a Mac with `64 GB` or more | The build starts only when `48 GiB` of memory is available, which a Mac with `48 GB` never has; `charm` peaked at `34–38 GB`. |

**Measured figures.** Calculations run in processes of their own, apart from the service, and a process gives its memory back when it exits (a search's process may stay for up to two minutes, see below). The figures in this section are peaks, measured on 2026-12-24 with version 1.1.0 on one Apple Silicon Mac with `96 GB` and macOS 27.2 (`charm`: 2026-11). They are what Activity Monitor shows for a process in its **Memory** column, with one exception: on that Mac the column showed less than a process was using once the process had released a large block of memory and taken it again. A search for a shared layout does this for each head it reads, and the column showed about `0.7 GiB` less than the search used; the figures given here for a shared layout are what it used, so Activity Monitor will show less. Linux was not measured again (2026-11: `0.7 GiB` for a search and `0.4 GiB` for an evaluation).

| Process | Peak memory |
| --- | --- |
| The service (`eeglayoutlab serve`) | `0.1–0.2 GiB`; up to `0.7 GiB` during a long series of signal simulations |
| Layout search, 8–64 electrodes in 1–6 regions | `0.7 GiB`; `0.9 GiB` after 60 searches in a row |
| Layout search with a data prior | `1.1 GiB`; `1.6 GiB` after 100 searches in a row |
| Layout search on another head | `0.9–1.1 GiB` |
| One layout shared by several heads | `0.8 GiB` and about `0.33 GiB` for each head |
| Coordinate evaluation with `scalp-node-table` (with or without robustness checks), electrode editor, v1 signal simulation | at most `0.3 GiB` |
| `eeglayoutlab data install` | `0.1 GiB` |

- A search took the same memory whatever the number of electrodes, the regions, the objective and the quota.
- After a search on the default head its process stays loaded for up to two minutes (about `0.7 GiB`; `1.1 GiB` or more after a search with a data prior), so that the next search need not load the model again. When less than `2 GiB` of memory is available it stays 20 s more at most, and it goes at once when an evaluation, edit or signal simulation starts with less than about `3 GiB` available.
- At most two calculations run together: one search, and one evaluation, edit or signal simulation. The second starts beside the first only when there is memory for both: about `3 GiB` available for a search beside a table-backed evaluation, more for a shared layout, a direct solve or an evaluation that uses a plugin (about `7–8 GiB`). Otherwise it waits in the queue until there is, or until the first has finished. A calculation that runs alone always starts. Available memory is counted as Activity Monitor counts it: total memory less app, wired and compressed memory (on Linux, the `available` column of `free`).
- Your browser and the system come on top. In Chrome on that Mac, one tab of the application added `0.1–0.4 GiB`, and about `1 GiB` more (up to `1.3 GiB`) for moments while the 3D head was drawn or turned.
- `eeglayoutlab eeg-summary` needs about `0.1 GiB` plus `0.22 GiB` for each hour of a 64-channel recording (four times that with 128 channels), at most about `4 GiB`; measured on synthetic recordings. An EEGLAB `.set` file that holds its samples is read whole, about `1.3 GiB` for each hour at 64 channels and 500 Hz: save it as `.set` with `.fdt`, or as EDF, BDF or BrainVision.

**Disk.** A first installation needs `2 GB` free for the application (`install.sh` checks this where it installs) and `1.80 GB` for the default model data, `15.1 GB` with all 11 heads (table of section 1). Records and calculation caches grow with use (see **Where calculations are kept** below).

**Processors.** Calculations use no graphics card; the 3D views need a browser with WebGL. A search uses two threads, an evaluation one and a v1 signal simulation two, so more than two cores do not make one calculation faster. A slower processor only takes longer: a search that reaches its time limit (135 s unless you set another, up to 900 s) is not saved, and can be run again with a longer limit.

**Where calculations are kept:** Records and calculation caches are written to your data directory (`~/Library/Application Support/EEGLayoutLab` on macOS, `~/.local/share/eeglayoutlab` on Linux, or `$EEGLAYOUTLAB_DATA_DIR`), never into the Conda environment, so the environment may be read-only (a system prefix like `/opt` works). `eeglayoutlab serve` exits with code `2` when the data directory is not writable. The environment holds no model data: packages are read where they are installed, and `eeglayoutlab data compose`, which places package files in a source checkout, refuses an installed environment (exit `2`).

## 3. Install the application

The website serves a Conda channel, `https://eeglayout.org/conda`, with the packages of every release from 1.0.0 on. Both ways below install the same packages from it; everything else comes from conda-forge, including pip, with which a [plugin](user-manual.md#plugins-eeglayoutlab-plugins) is installed.

### Without Conda: `install.sh`

```sh
curl -fsSL https://eeglayout.org/install.sh | sh
```

[`install.sh`](../scripts/install.sh) downloads micromamba, checks it against the SHA-256 written in the script, and installs the application in a folder of its own, `~/.local/opt/eeglayoutlab` (about 130 MB to download on macOS, 175 MB on Linux). The `eeglayoutlab` command goes to `~/.local/bin`; if that folder is not on your `PATH`, the installer prints the line that adds it.

- **Nothing else changes.** It needs no administrator rights, and neither reads nor changes a Conda you already have or your shell's files.
- **Model data.** In a terminal it asks what to download (all default data, the base data only, or nothing yet) and then starts the application. Without a terminal it installs the application only and prints the next command.
- **Servers.** Without a desktop session it opens no browser; it prints the SSH port-forwarding command for your own computer.

Options go after `sh -s --`:

```sh
# Install a fixed version, for example to repeat a study
curl -fsSL https://eeglayout.org/install.sh | sh -s -- --version 1.0.0

# Ask nothing, and download the base model data (use `full` for all default data)
curl -fsSL https://eeglayout.org/install.sh | sh -s -- --data base

# Show all options
curl -fsSL https://eeglayout.org/install.sh | sh -s -- --help
```

### With Conda, mamba or micromamba

```sh
conda env create -f https://eeglayout.org/environment.yml
conda activate eeglayoutlab
eeglayoutlab quickstart
```

`environment.yml` installs the newest version. Each version also has a file of its own, such as `https://eeglayout.org/environment-1.0.0.yml`, to keep with a study or attach to a paper. The same without a file:

```sh
conda create -n eeglayoutlab --override-channels -c https://eeglayout.org/conda -c conda-forge eeglayoutlab pip
```

`pip` is named because not every tool adds it by itself when only the application is asked for (micromamba does not).

### Update or remove

| | `install.sh` | Conda |
| --- | --- | --- |
| **Update** | Run the installer again | `conda env remove -n eeglayoutlab`, then create it again |
| **Remove** | `curl -fsSL https://eeglayout.org/install.sh \| sh -s -- --uninstall` | `conda env remove -n eeglayoutlab` |

Both keep your model data, calculation records and workspaces ([section 6](#6-where-files-live-upgrading-and-safe-uninstallation)), and both ways of installing share them, so the model data is downloaded once. A plugin is installed in the application's environment, which an update or a removal replaces: install and enable it again afterwards.

To build the packages yourself, see the [package recipe](../packaging/conda-forge/eeglayoutlab/README.md).

### What happens on first launch vs. daily launches

1. **First run (`eeglayoutlab quickstart`):**
   - Checks that the data directory is writable and sees which model packages are already installed.
   - Installs the default `1.80 GB` of model files if missing, downloaded from the GitHub Release [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0) with every SHA-256 checked (`--from /path/to/model-mirror` installs them from an offline mirror instead), reusing verified packages already in your data store (they are read there; nothing is copied into the environment).
   - Creates your workspace at `~/eeglayoutlab-workspace` (its `.eeglayoutlab/` state folder, which holds the session token, gets `0700` permissions), starts `eeglayoutlab serve` on a free `127.0.0.1` port, and opens your browser with a one-time session token.
2. **Daily runs:**
   - Run `eeglayoutlab quickstart` (after `conda activate eeglayoutlab` in a Conda installation). Existing model files are reused automatically.
   - Leave the terminal open while working and press **Control + C** to stop.

![Annotated Workspace home screen on first launch showing the five top-bar areas, connected task queue badge, language and theme switcher, and starting options](images/workspace-first-launch.svg)

Once connected, **Tasks / Queue** shows the number of waiting tasks (`0` when idle). See the [User Manual](user-manual.md) for workflows.

### Useful launch flags

```sh
# Minimal 0.41 GB download (regional radius search & v1 signal simulation; skips 1.40 GB coordinate table)
eeglayoutlab quickstart --base-only

# Open a specific workspace folder instead of ~/eeglayoutlab-workspace
eeglayoutlab quickstart ~/projects/ear-eeg-paper

# Run a calculation smoke test before opening the browser
eeglayoutlab quickstart --verify

# Install the model data from an offline mirror (a directory or URL) instead of the GitHub Release
eeglayoutlab quickstart --from /path/to/model-mirror

# Headless / remote SSH server: print the 127.0.0.1:<port>/open?token=... URL without opening a browser
eeglayoutlab serve ~/eeglayoutlab-workspace --no-browser

# Browse saved results without allowing new calculations
eeglayoutlab serve ~/eeglayoutlab-workspace --cache-only
```

## 4. Verifying your installation (`doctor --smoke`) and managing model data

To verify the Python runtime, `cortech` surface projection, and model data against reference scores end to end:

```sh
# Conda installation:
eeglayoutlab doctor --smoke

# Source checkout (from the repository root):
.venv/bin/eeglayoutlab doctor --smoke
```

![Expected terminal output checkpoints for data verification, Python runtime bootstrap, and starting the local service](images/install-terminal-checkpoints.svg)

With `scalp-node-table` installed (or the Mac source runtime with SimNIBS), `doctor --smoke` runs Examples 1, 2, and 4 in a temporary directory and checks every metric against [`examples/expected.json`](../examples/expected.json) within `1e-6` (~26 s on the reference Mac, longer on a first direct FEM solve). Run `eeglayoutlab doctor` without `--smoke` for a non-computing check. For example 3, see the [optional cross-head instructions](reproduce-softwarex.md#optional-cross-head-example).

### In-browser missing-data guidance & hot reload

If a workflow needs a package you have not installed yet, the app shows the exact install command (with `.venv/bin/eeglayoutlab` in a source checkout). Install `base` first for regional search, and `scalp-node-table` for coordinate evaluation without SimNIBS. For a package that is not published (a skull-conductivity table or an IXI head) the command ends in `--from "/path/to/model-mirror"`: replace that with your mirror folder. Then click **Check data again** in the app. A package that is installed but damaged (a file missing or of the wrong size) is shown as such, with the command that removes it and installs it again (`eeglayoutlab data remove NAME && eeglayoutlab data install NAME`).

### Model data package catalog (`eeglayoutlab data`)

All 15 packages have pinned SHA-256 digests in [`data/packages.json`](../data/packages.json) (see [data packages](data-packages.md)). `base`, `scalp-node-table` and `head-ernie_xh` are published on the GitHub Release [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0): `eeglayoutlab data install` downloads them by name and checks every SHA-256. The two skull-conductivity tables and the ten IXI heads are not published yet: install them with `--from`, pointed at a maintainer-supplied mirror (a directory or URL holding the package manifests and archives). `--from` also installs any package from such an offline mirror.

| Package name | Download size | Required for | Install command |
| --- | --- | --- | --- |
| `base` | `0.41 GB` (21 files) | Regional radius search (`search`), bank-vertex electrode editing, v1 signal simulation, viewing saved records | `eeglayoutlab data install base` |
| `scalp-node-table` | `1.40 GB` | Evaluating imported coordinates (`evaluate`), off-bank electrode edits, and `noise_seeds` / `grid_displacements` studies without SimNIBS | `eeglayoutlab data install scalp-node-table` |
| `scalp-node-table-skull_x0.5` | `1.40 GB` | Halved skull conductivity (`--conductivity skull_x0.5`); not published | `eeglayoutlab data install scalp-node-table-skull_x0.5 --from /path/to/model-mirror` |
| `scalp-node-table-skull_x2` | `1.40 GB` | Doubled skull conductivity (`--conductivity skull_x2`); not published | `eeglayoutlab data install scalp-node-table-skull_x2 --from /path/to/model-mirror` |
| `head-ernie_xh` + 10 `head-ixi*` | `13.34 GB` total (~1.1–1.3 GB each) | Cross-subject anatomical studies (`heads` protocol & Example 3); the IXI heads are not published | `eeglayoutlab data install head-ernie_xh`; all 11: `eeglayoutlab data install --examples --from /path/to/model-mirror` |

Useful data subcommands:

```sh
eeglayoutlab data list                         # the data directory and the installed packages
eeglayoutlab data verify                       # re-verify SHA-256 of installed files
eeglayoutlab data install                      # install base + coordinate table (published)
eeglayoutlab data install --from /path/to/model-mirror # the same from an offline mirror
eeglayoutlab data remove head-ixi002           # remove an optional package from the user data store
```

Installed packages stay in the user data store and are read there; nothing is copied or linked into the Conda environment. In a source checkout, use `.venv/bin/eeglayoutlab`.

## 5. Conda package vs. source checkout capabilities

| Capability | Conda package (`osx-arm64` & `linux-64`) | Source checkout + SimNIBS (`osx-arm64`) |
| --- | --- | --- |
| Regional radius search (`8, 12, 16, 24, 32, 48, or 64` electrodes), Pareto ranking & 3D head viewer | Supported (with `base`) | Supported |
| Browser cognitive/fMRI cortical priors (`eeg-data-prior/1`), individual head geometric fit & photo calibration (`eeg-personalized-montage/1`), wearable S/M/L sizing CAD (`eeg-hardware-sizing-reference/1`) | Supported (runs in browser) | Supported (runs in browser) |
| Custom coordinate import (10-05, BIDS, MNI, landmarks, `.elc`, `.sfp`) & evaluation | Supported (via `scalp-node-table`) | Supported (via table or direct FEM) |
| Electrode editor, cross-session dropout / impedance / re-placement checks | Supported | Supported |
| Skull-conductivity mismatch (`skull_x0.5`, `skull_x2`) & multi-head studies (`study`) | Supported when corresponding packages are installed | Supported |
| Recorded EEG covariance summaries (`eeg-summary`), priors (`prior`) & channel subsets (`channels`) | Supported | Supported |
| Multi-source regional signal simulation (v1, `source-reception-v1/2`) & viewing saved `v2` / delivery files | Supported | Supported |
| **Computing new single-dipole cortical simulations (v2, `source-reception-v2/2`)** | **Not available** (requires SimNIBS + MUMPS) | Supported |
| Direct per-request FEM without a precomputed table (peak `3.9–4.3 GiB` of memory; a Mac with `16 GB` recommended) | **Not available** | Supported on macOS arm64 ([source installation](source-installation.md)) |
| Building personal MRI heads (`charm`, requires Rosetta 2 and ≥ 48 GiB of available memory) | **Not available** | Supported on macOS arm64 ([source installation](source-installation.md)) |

## 6. Where files live, upgrading, and safe uninstallation

Personal work, model archives, and the installed application live in three separate places ([phase 4 plan](design/0001-phase-4-plan.md), slices 11 and 13):

![Three-tier local storage architecture separating Workspace, User Data Store, and Conda Environment](images/storage-architecture.svg)

1. **Tier 1 — Personal Workspace (`~/eeglayoutlab-workspace`)**: Stores projects (`projects/`), robustness studies (`studies/`), electrode names (`annotations/`), and queue history (`.eeglayoutlab/`). **Survives upgrades and environment removal.** Keep it on a local POSIX disk (`APFS`, `ext4`, `xfs`); mounts that ignore `chmod 0700` (FAT/exFAT/NTFS/SMB) are refused.
2. **Tier 2 — User Data Store** (`~/Library/Application Support/EEGLayoutLab` on macOS, `~/.local/share/eeglayoutlab` on Linux, or `$EEGLAYOUTLAB_DATA_DIR`): Stores verified read-only model packages (`packages/`), the calculation records (`results/`) and the disposable calculation caches (`cache/`). **Survives Conda environment removal**, so a new environment reads the `1.80 GB` data and every saved calculation without re-downloading or recomputing. The same code, data and runtime give the same key in any environment, so a record is reused wherever it was computed.
3. **Tier 3 — Conda Environment (`$CONDA_PREFIX`)**: Holds the `eeglayoutlab` package in `site-packages` with its resources (the configurations, the Ernie atlas, mapping and surfaces, the package index and the examples' inputs), the built web interface in `share/eeglayoutlab/web` and the documentation site in `share/eeglayoutlab/docs`. There is no scientific root, and the application writes nothing there. In a source checkout the same parts are the checkout's `src/`, `webapp/dist/client/` and `site/`. Records of 0.3 and earlier, kept under `results/v2/*_jobs` of a checkout or left by an older installation in `$CONDA_PREFIX/share/eeglayoutlab/root/results/v2` (read while that folder exists), are listed in the library as "Records of 0.3 and earlier · Read only": they can be opened, compared, exported and cited, never reused or edited.

## 7. Troubleshooting installation and startup

| Symptom or message | Cause | Fix |
| --- | --- | --- |
| `eeglayoutlab: ... is not writable. The service keeps its data packages, records and caches in the data directory (...); set EEGLAYOUTLAB_DATA_DIR to a directory you can write.` (`exit 2`) | The data directory (or `$EEGLAYOUTLAB_DATA_DIR`) is on a read-only or foreign-owned disk | Set `EEGLAYOUTLAB_DATA_DIR` to a directory you can write, or fix the directory's owner |
| Browser shows `401 Unauthorized` or "Session expired — run `eeglayoutlab serve` again" | Opened `localhost:<port>` instead of `127.0.0.1:<port>`, dropped `/open?token=...`, or reused an old tab | Run `eeglayoutlab quickstart` (or `eeglayoutlab serve ~/eeglayoutlab-workspace`) to open a fresh authenticated tab |
| Coordinate Import says `scalp-node-table` is required | Started with base data on an environment without SimNIBS | Run `eeglayoutlab data install scalp-node-table`, then click **Check data again** |
| Queue reports waiting on an interrupted worker after a crash or power loss | Stale worker lock from an unclean shutdown | Confirm no Python worker is still running, then launch once with `eeglayoutlab serve ~/eeglayoutlab-workspace --clear-interrupted` |
| Workspace refused on external USB / network drive | Drive ignores POSIX `0700` permissions on `.eeglayoutlab/` (FAT, exFAT, NTFS or SMB) | Move the workspace folder to your internal disk (e.g., `~/eeglayoutlab-workspace`) |
| `No module named pip` when you install a plugin | The environment was made before the installer and the environment files named pip: by `install.sh` before 1.1.0 was released, or by mamba or micromamba from an earlier `environment.yml` | Update (an update makes a new environment, with pip), or remove the application and install it again; with mamba or micromamba, remove the environment and create it again |
| Large package download interrupted on unstable Wi-Fi | Network timeout during transfer | Resumes automatically on HTTPS mirrors that support `Range`; if it exits, re-run the same command (completed packages are reused) |

Next: read the [Complete User Manual](user-manual.md) for the web interface and command-line workflows.
