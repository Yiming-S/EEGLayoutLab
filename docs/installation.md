# Installation Manual

Open the [online showcase](https://eeglayout.org/) to view and download saved layouts. To calculate a new layout on your computer, follow the [source installation guide](source-installation.md).

[User Manual](user-manual.md) · [Source Installation (for Contributors & SimNIBS FEM)](source-installation.md)

## Start locally on Apple Silicon macOS

Install the prerequisites listed in the [source installation guide](source-installation.md), then run:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

The last command opens the browser. The public `v0.2.0` base archive supports regional layout search on this route. The modular coordinate-table and head packages are not all publicly uploaded; those need a maintainer-supplied model mirror. For Linux x86_64, follow the [Linux instructions](source-installation.md#linux-x86_64). For all four examples and eleven head models, use [complete SoftwareX replay](reproduce-softwarex.md).

## 1. Choose your installation route

EEGLayoutLab provides three ways to explore or run calculations depending on whether you want a zero-install preview, a regular research setup, or a full source development checkout:

| Route | Who it is for | Prerequisites | Time & disk |
| --- | --- | --- | --- |
| **1. Online Read-Only Showcase** (`eeglayout.org`) | Collaborators, reviewers, or anyone previewing existing 30-condition Pareto results, 3D head views, layout comparisons, or saved delivery packages | Any modern web browser (WebGL enabled) | Instant · `0 GB` |
| **2. Source installation** ([guide](source-installation.md)) | Local layout calculations and source development. On macOS, includes direct SimNIBS solves and custom head builds. | `python3 >= 3.9`, Conda, `Node.js >= 22.18.0`, Git | ~5–15 min · `0.41 GB` base / `1.80 GB` + table / `15.1 GB` 11-head mirror (+ ~3–5 GB runtime) |
| **3. Conda build from a local channel** | Labs and maintainers testing the packaged application | Conda or micromamba and a [locally built channel](../packaging/conda-forge/eeglayoutlab/README.md) | ~3–10 min · `0.41 GB` base / `1.80 GB` + table / `15.1 GB` 11-head mirror (+ Conda env) |

![Three installation routes side by side: Online Read-Only Showcase, Source Installation, and Packaged Conda Application from a local channel](images/install-routes.svg)

## 2. System and directory requirements

| Platform | Supported architecture | Minimum OS / libc | Notes |
| --- | --- | --- | --- |
| **macOS** | Apple Silicon (`osx-arm64`, M1 / M2 / M3 / M4) | macOS 14 Sonoma or newer | Use native arm64 Miniforge or micromamba (not Intel x86_64 under Rosetta) |
| **Linux** | 64-bit x86 (`linux-64`) | `glibc >= 2.28` (e.g., Ubuntu 22.04 / 24.04, Debian 12, RHEL 9) | Headless servers supported via `--no-browser` + SSH port forwarding |
| **Windows** | WSL2 (`linux-64`), untested | Windows 11 + WSL2 Ubuntu 24.04 | Follow the Linux instructions in WSL2 |

**User-writable environment rule (`exit 2` guard):** Always create the Conda environment under your own user account (for example `~/miniforge3/envs/eeglayoutlab`). Because EEGLayoutLab writes shared calculation caches under `$CONDA_PREFIX/share/eeglayoutlab/root/results/v2`, installing into a read-only system `/opt` or shared multi-user prefix causes `eeglayoutlab serve` and `eeglayoutlab data compose` to exit immediately with status `2` and a clear prompt to create a user environment.

## 3. Install from a local Conda channel

The public conda-forge channel does not yet carry `eeglayoutlab` and `cortech`. Use these commands with a [locally built channel](../packaging/conda-forge/eeglayoutlab/README.md) and a model data mirror when testing the Conda build:

```sh
conda create -y -n eeglayoutlab --override-channels -c /path/to/local-channel -c conda-forge eeglayoutlab
conda activate eeglayoutlab
eeglayoutlab quickstart --from /path/to/model-mirror
```

### What happens on first launch vs. daily launches

The following Conda launch steps assume the local channel and model mirror above are available. Without that mirror, use the source route above for the public base data.

1. **First run (`eeglayoutlab quickstart --from /path/to/model-mirror`):**
   - Verifies that the scientific root is writable and checks which model packages are already present.
   - Installs the default model files (about `1.80 GB`) if needed. The installer reuses matching packages from your data store and checks new files against the pinned manifests. It hard-links files into the scientific root on the same filesystem and copies them across filesystems.
   - Initializes your personal workspace directory at `~/eeglayoutlab-workspace` (`0700` permissions) and starts `eeglayoutlab serve` on a free loopback port (`127.0.0.1:<port>`).
   - Opens your default browser with the private launch token for this service run.
2. **Subsequent runs:**
   - Run `conda activate eeglayoutlab` followed by `eeglayoutlab quickstart`. The launcher reuses model files already in place.
   - Keep the terminal window open while working; press **Control + C** to stop the service cleanly.

![Annotated Workspace home screen on first launch showing the five top-bar areas, connected task queue badge, language and theme switcher, and starting options](images/workspace-first-launch.svg)

The **Tasks / Queue** badge shows the number of waiting tasks after the app connects. It shows `0` when the queue is empty. See the [User Manual](user-manual.md) for layout design, import, comparison and simulation.

### Useful launch flags

```sh
# Minimal 0.41 GB download (enables regional radius search & v1 signal simulation; skips 1.40 GB coordinate table)
eeglayoutlab quickstart --base-only --from /path/to/model-mirror

# Open a specific project workspace folder instead of ~/eeglayoutlab-workspace
eeglayoutlab quickstart ~/projects/ear-eeg-paper --from /path/to/model-mirror

# Run a real calculation smoke test before opening the browser
eeglayoutlab quickstart --verify --from /path/to/model-mirror

# Headless / remote SSH server: print the 127.0.0.1:<port>/open?token=... URL without launching a local browser
eeglayoutlab serve ~/eeglayoutlab-workspace --no-browser

# Browse saved results with new calculations disabled
eeglayoutlab serve ~/eeglayoutlab-workspace --cache-only
```

## 4. Verifying your installation (`doctor --smoke`) and managing model data

Checking that the web UI loads only confirms that the HTTP service is running. To verify that your **Python numerical environment, `cortech` surface projection, and model data** reproduce reference scores end to end, run:

```sh
# Conda installation:
eeglayoutlab doctor --smoke

# Source checkout (run from the repository root):
.venv/bin/eeglayoutlab doctor --smoke
```

![Expected terminal output checkpoints for data verification, Python runtime bootstrap, and starting the local service](images/install-terminal-checkpoints.svg)

With the coordinate table installed (or the Mac source runtime with SimNIBS), `doctor --smoke` runs Examples 1, 2 and 4 in an isolated temporary directory and compares their metrics with [`examples/expected.json`](../examples/expected.json) within `1e-6`. These include exports, two searches, coordinate evaluation and eight-electrode session robustness. The reference Mac took 26 seconds with its prepared data; first direct FEM evaluations can take longer. Run `eeglayoutlab doctor` without `--smoke` for a non-computing health check. This smoke check omits the cross-head example; use [complete SoftwareX replay](reproduce-softwarex.md) for all four.

### In-browser missing-data guidance & hot reload

When model data are missing, the app shows the command for the package you need. Install `base` first to run regional searches. For imported-coordinate evaluation without SimNIBS, also install `scalp-node-table`. If the command includes `--from "/path/to/model-mirror"`, replace that path with the mirror directory supplied by the maintainer. In a source checkout, run the command from the repository root using `.venv/bin/eeglayoutlab`. After installation, click **Check data again** in the app.

### Model data package catalog (`eeglayoutlab data`)

All model packages are indexed with pinned SHA-256 digests in [`data/packages.json`](../data/packages.json) (see [data packages](data-packages.md) for build provenance). This catalog does not yet supply public download URLs. Replace `/path/to/model-mirror` below with a directory containing the matching package manifests and archives:

| Package name | Download size | Required for | Install command |
| --- | --- | --- | --- |
| `base` | `0.41 GB` (21 files) | Regional radius search (`search`), electrode editor on bank vertices, v1 signal simulation, viewing saved records | `eeglayoutlab data install base --from /path/to/model-mirror --compose` |
| `scalp-node-table` | `1.40 GB` | Evaluating arbitrary / imported coordinates (`evaluate`), electrode edits off bank, robustness studies (`noise_seeds`, `grid_displacements`) without SimNIBS | `eeglayoutlab data install scalp-node-table --from /path/to/model-mirror --compose` |
| `scalp-node-table-skull_x0.5` | `1.40 GB` | Evaluating layouts under halved skull conductivity (`--conductivity skull_x0.5`) | `eeglayoutlab data install scalp-node-table-skull_x0.5 --from /path/to/model-mirror --compose` |
| `scalp-node-table-skull_x2` | `1.40 GB` | Evaluating layouts under doubled skull conductivity (`--conductivity skull_x2`) | `eeglayoutlab data install scalp-node-table-skull_x2 --from /path/to/model-mirror --compose` |
| `head-ernie_xh` + 10 `head-ixi*` | `13.34 GB` total (~1.1–1.3 GB each) | Cross-subject anatomical transfer studies (`heads` protocol & Example 3 across 11 heads) | `eeglayoutlab data install --examples --from /path/to/model-mirror --compose` |

Useful data management subcommands:

```sh
eeglayoutlab data list                         # show installed vs available packages and disk paths
eeglayoutlab data verify                       # re-verify SHA-256 of every installed package file
eeglayoutlab data install --from /path/to/model-mirror --compose # install and link base + coordinate table
eeglayoutlab data remove head-ixi002           # remove an optional package from the user data store
```

The commands above explicitly use `--compose` to link the verified files into the scientific root in both installations. In a source checkout, use `.venv/bin/eeglayoutlab` in place of `eeglayoutlab`; installation without `--compose` only populates the user data store.

## 5. Conda package vs. source checkout capabilities

| Capability | Conda package (`osx-arm64` & `linux-64`) | Source checkout + SimNIBS (`osx-arm64`) |
| --- | --- | --- |
| Regional radius search (`8, 12, 16, 24, 32, 48, or 64` electrodes), Pareto ranking & 3D head viewer | Supported (with `base`) | Supported |
| Browser cognitive/fMRI cortical priors (`eeg-data-prior/1`), individual head geometric fit & photo calibration (`eeg-personalized-montage/1`), wearable S/M/L sizing CAD (`eeg-hardware-sizing-reference/1`) | Supported (runs in browser) | Supported (runs in browser) |
| Custom coordinate import (10-05, BIDS, MNI, landmarks, `.elc`, `.sfp`) & evaluation | Supported (via `scalp-node-table`) | Supported (via table or direct FEM) |
| Electrode editor, cross-session dropout / impedance / re-placement checks | Supported | Supported |
| Skull-conductivity mismatch (`skull_x0.5`, `skull_x2`) & multi-head studies (`study`) | Supported when corresponding packages are installed | Supported |
| Recorded EEG covariance summaries (`eeg-summary`), priors (`prior`) & channel subsets (`channels`) | Supported | Supported |
| Multi-source regional signal simulation (`source-reception/1`) & viewing saved `v2` / delivery files | Supported | Supported |
| **Computing new single-dipole cortical simulations (`source-reception/2`)** | **Not available** (requires SimNIBS + MUMPS) | Supported |
| Direct per-request FEM without a precomputed table, or building personal MRI heads (`charm`, requires Rosetta 2 & ≥ 48 GiB free RAM) | **Not available** | Supported on macOS arm64 ([source installation](source-installation.md)) |

## 6. Where files live, upgrading, and safe uninstallation

EEGLayoutLab separates your personal work, downloaded model archives, and environment caches into three independent locations ([design 0002](design/0002-installed-scientific-root.md)):

![Three-tier local storage architecture separating Workspace, User Data Store, and Conda Scientific Root](images/storage-architecture.svg)

1. **Tier 1 — Personal Workspace (`~/eeglayoutlab-workspace`)**: Holds your research projects (`projects/`), robustness studies (`studies/`), imported electrode names (`annotations/`), and local queue history (`.eeglayoutlab/`). **Preserved across upgrades and environment deletion.** Keep it on a local POSIX filesystem (`APFS`, `ext4`, `xfs`); network/FAT/exFAT mounts that ignore `chmod 0700` are refused for session security.
2. **Tier 2 — User Data Store** (`~/Library/Application Support/EEGLayoutLab` on macOS, `~/.local/share/eeglayoutlab` on Linux, or `$EEGLAYOUTLAB_DATA_DIR`): Holds verified read-only data packages. **Preserved when you remove or recreate Conda environments**, so a fresh environment re-links `1.80 GB` instantaneously without re-downloading.
3. **Tier 3 — Environment Scientific Root (`$CONDA_PREFIX/share/eeglayoutlab/root`)**: Holds the fingerprinted scientific core, pre-built web client, hard-linked model inputs, and shared job caches (`results/v2/*_jobs`). **Running `conda env remove -n eeglayoutlab` deletes all job caches inside that environment.** Before removing an environment, save key layouts, edits, and simulations to **Research Projects** and click **Download project delivery package** to keep a permanent, self-contained archive.

## 7. Troubleshooting installation and startup

| Symptom or message | Cause | Fix |
| --- | --- | --- |
| `error: scientific root ... is not writable` (`exit 2`) | Installed into a system-wide or root-owned Conda prefix | Create a user-owned environment (`conda create -y -n eeglayoutlab ...`) under your home directory |
| Browser shows `401 Unauthorized` or "Session expired — run `eeglayoutlab serve` again" | Opened `localhost:<port>` instead of `127.0.0.1:<port>`, typed a bare port without `/open?token=...`, or reused a tab from a stopped server | Run `eeglayoutlab quickstart` (or `eeglayoutlab serve ~/eeglayoutlab-workspace`) to open a fresh authenticated session tab |
| Coordinate Import says `scalp-node-table` is required | Started with base data on an environment without SimNIBS | Run `eeglayoutlab data install scalp-node-table --from /path/to/model-mirror --compose`, then click **Check data again** |
| Queue reports waiting on an interrupted worker after a system crash or power loss | Stale worker lock from an unclean OS shutdown | Confirm no Python worker is still running, then launch once with `eeglayoutlab serve ~/eeglayoutlab-workspace --clear-interrupted` |
| Workspace refused on external USB / network drive | Drive ignores POSIX `0700` permissions on `.eeglayoutlab/` | Place the workspace folder on your internal disk (e.g., `~/eeglayoutlab-workspace`) |
| Large package download interrupted on unstable Wi-Fi | Network timeout during archive transfer | The installer can resume during the same run if the HTTPS mirror supports `Range`. If the run exits, repeat the command with the same `--from` argument. Completed packages are reused. |

Next step: continue to the [Complete User Manual](user-manual.md) to learn every workflow in the web interface and command line.
