# Source installation

Use this guide to run EEGLayoutLab from source or set up a development checkout. The web app runs in your browser while the local Python service (`eeglayoutlab serve`) and its Python/SimNIBS workers run on the same machine.

[Installation manual](installation.md) · [User manual](user-manual.md)

This page starts with **Apple Silicon macOS**. [Linux x86_64](#linux-x86_64) uses a lighter runtime without SimNIBS that evaluates coordinates from installed scalp-node tables. An [Intel Mac](#intel-mac) runs the Linux version in Docker. [Windows](#windows) has no native build yet (use WSL2, untested). For hosted deployments on the frozen legacy Node host (`node-host-freeze`), see [Server deployment preparation](server-deployment.md).

## Requirements

- Apple Silicon Mac on macOS **14 or newer**.
- Memory: `8 GB` for everyday use; `16 GB` recommended for a direct FEM solve (peak `3.9–4.3 GiB`), and a Mac with `64 GB` or more to build a personal head ([hardware](installation.md#hardware-memory-disk-and-processors)).
- Node.js **22.18.0 or newer** (with npm) to build the frontend. Not needed on an unmodified checkout of a release after 1.0.0 (`git clone --branch vX.Y.Z`): setup downloads the interface which that release built and checks its SHA-256.
- Any **Python 3.9 or newer** (`python3`) to run `scripts/setup_local.py`. You do **not** need a separate Python 3.11 or `gh`: setup installs the pinned **Python 3.11** scientific runtime ([runtime manifest](../configs/runtime/manifest.json)) and creates `.venv` from it.
- Native Apple Silicon Miniforge or Conda (no need to activate it beforehand).
- Git, Apple Command Line Tools, and an internet connection.

Keep these tools native arm64 (no Rosetta). Rosetta 2 is only needed if you build custom MRI head packages with `charm`, which calls SimNIBS's bundled x86_64 binaries ([server deployment](server-deployment.md#building-head-packages)).

### Install and check Miniforge and Node.js

1. Download **`Miniforge3-MacOSX-arm64.sh`** from [Miniforge releases](https://github.com/conda-forge/miniforge/releases/latest) and run `bash "$HOME/Downloads/Miniforge3-MacOSX-arm64.sh"`. Use the default `~/miniforge3` path (or pass `--conda /path/to/bin/conda` to setup later).
2. Install an LTS **Node.js 22.18.0+** macOS installer from [nodejs.org](https://nodejs.org/en/download), then reopen Terminal.
3. Verify the tools before cloning:

```sh
uname -m
python3 --version
python3 -c 'import platform; print(platform.machine())'
git --version
"$HOME/miniforge3/bin/conda" --version
node --version
npm --version
node -p 'process.arch'
```

Both architecture checks should print `arm64`, Python should be ≥ 3.9, and Node ≥ 22.18.0.

## Quick setup (recommended, 3 commands)

`scripts/setup_local.py` runs every stage automatically: it downloads and SHA-256-verifies the `v0.2.0` base data bundle over HTTPS, prepares `.runtime/`, creates `.venv` with `eeglayoutlab`, builds `webapp/`, and runs a smoke calculation:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

Re-running `scripts/setup_local.py` skips finished stages. Use `--plan` to preview the steps without changing files. The coordinate table that the [Linux route](#linux-x86_64) needs (`scalp-node-table`) and the Ernie head (`head-ernie_xh`) are published on the GitHub Release [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0) and install by name. The [SoftwareX walkthrough for Figure 2 and Table 1](reproduce-softwarex.md) uses only the Ernie base on Apple Silicon macOS. The [optional cross-head example](reproduce-softwarex.md#optional-cross-head-example) requires ten IXI head packages from a local mirror.

## Step-by-step manual setup (reference)

![4-step local installation map showing which commands run in the repository root versus webapp/](images/install-flow.svg)

### 1. Clone the repository

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
```

Stay in the repository root (the folder containing `scripts/` and `webapp/`) for the steps below. Create a branch before editing code.

### 2. Install the model data

Download `eeglayoutlab-data-v1.tar.gz` (282.5 MiB compressed; 387.41 MiB unpacked) and `eeglayoutlab-data-v1.tar.gz.sha256` from [Release v0.2.0](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0) into `releases/` (no GitHub sign-in needed):

```sh
mkdir -p releases
eeglayoutlab_release=https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz" -o releases/eeglayoutlab-data-v1.tar.gz
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz.sha256" -o releases/eeglayoutlab-data-v1.tar.gz.sha256
(cd releases && shasum -a 256 -c eeglayoutlab-data-v1.tar.gz.sha256)
```

Once the checksum passes, install the bundle **from the repository root (not `webapp/`)**:

```sh
python3 scripts/data_bundle.py install releases/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py verify
```

The bundle contains 21 files totaling 406,226,293 bytes (387.41 MiB).

### 3. Install the Python computation environment

From the repository root:

```sh
python3 scripts/bootstrap_runtime.py --execute
```

The service picks up this environment automatically—no manual Conda activation needed.

### 4. Install the `eeglayoutlab` command, build the interface and start the application

From the repository root, create `.venv` using the verified runtime from step 3, build the frontend, and start the service for a **workspace** folder (where your tasks, electrode names, studies, and projects live):

```sh
.runtime/simnibs-4.6.0/bin/python -m venv .venv
.venv/bin/python -m pip install -e '.[service]'
(cd webapp && npm ci && npm run build)
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace
```

![Expected terminal output checkpoints for data verification, Python runtime bootstrap, and starting the local service](images/install-terminal-checkpoints.svg)

The service prints `http://127.0.0.1:<port>/open?token=…` on a free port and opens your browser. Keep Terminal open while working and press **Control + C** to stop.

To verify the runtime and data end to end (~25–45 s on Apple Silicon; 26 s on the reference Mac), run Examples 1, 2, and 4 in another Terminal window:

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head
```

Once connected, **Tasks / Queue** shows the number of waiting tasks (`0` when idle).

![Annotated Workspace home screen on first launch showing the five top-bar areas, connected task queue badge, language and theme switcher, and starting options](images/workspace-first-launch.svg)

## Open after installation

From the parent folder of your checkout:

```sh
cd EEGLayoutLab
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace
```

Rebuild the frontend (`cd webapp && npm run build`) whenever you pull frontend changes. Each restart uses a new port and token, so open the fresh tab instead of reusing an old one; running `serve` while the service is already active focuses the running instance. See [CONTRIBUTING](../CONTRIBUTING.md#the-local-service) for CLI flags and `npm run dev` ([interface development](../CONTRIBUTING.md#interface-development)).

The legacy Node host left the repository in phase 4; hosted deployments run it from a checkout of the tag `node-host-freeze`. For app workflows, see [How to use](../README.md#how-to-use).

## Linux x86_64

Linux uses a smaller Python 3.11.14 environment without SimNIBS: the same `numpy 2.3.0`, `scipy 1.17.1`, and `threadpoolctl 3.6.0` as macOS, plus `cortech 0.1`, `numba 0.64.0`, `llvmlite 0.46.0`, and `nibabel 5.3.3` for scalp projection. Everything is pinned by SHA-256 in [`manifest-linux-64.json`](../configs/runtime/manifest-linux-64.json), [`conda-linux-64.explicit.txt`](../configs/runtime/conda-linux-64.explicit.txt) (77 conda-forge packages), and [`pip-linux-64.txt`](../configs/runtime/pip-linux-64.txt) (5 wheels), with no compilation from source.

With `base` alone, Linux runs regional search (`search`) and v1 signal simulation. Evaluating new coordinates (`evaluate`) needs the nominal scalp-node table (`scalp-node-table`, ~1.40 GB), and cross-head studies need head packages (`head-<id>`). `scalp-node-table` and `head-ernie_xh` install by name from the GitHub Release `data-1.0.0`; the conductivity scenarios and the IXI heads are not published yet and install from a maintainer-supplied model mirror (`--from`). You can also copy them from the Mac that built them ([server deployment](server-deployment.md#memory-and-the-scalp-node-table)):

- `results/v2/current_scalp_node_table.json` and `results/v2/scalp_node_table/<table_id>/`: nominal coordinate table (`scalp-node-table`).
- `results/v2/heads/<id>/` (~1 GB each): cross-head studies (`head-<id>`).
- `results/v2/scalp_node_table_scenarios/<name>/`: conductivity scenarios (`scalp-node-table-<scenario>`).

| Works with the table | Needs the Mac runtime with SimNIBS |
| --- | --- |
| Layout evaluation and perturbation, noise models, conductivity scenarios and other heads (with tables installed), radius search, electrode editor, v1 signal simulation, and CLI examples | Direct FEM without a table, new v2 signal simulations, building tables, head packages or the MNI mapping, and `charm` |

### Requirements

- Linux x86_64 with `glibc >= 2.28`: Ubuntu 22.04 / 24.04, Debian 12 and RHEL 8 / 9 ([checked in CI](#checked-in-ci)).
- Memory: `8 GB`; `4 GB` should do, by estimate ([hardware](installation.md#hardware-memory-disk-and-processors)).
- Node.js `>= 22.18.0` to build `webapp/` and run parity tests (the `eeglayoutlab` CLI itself is pure Python).
- Python `>= 3.9` for setup scripts.
- [Miniforge](https://github.com/conda-forge/miniforge) (`conda`) or [micromamba](https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html).

### Install

Run from the repository root (`--install-table` downloads `scalp-node-table` from the GitHub Release `data-1.0.0`; add `--from /path/to/model-mirror` to install it from an offline mirror instead):

```sh
python3 scripts/setup_local.py --install-table --smoke
.venv/bin/eeglayoutlab quickstart
```

Setup installs and links the table before running the coordinate-evaluation smoke check. For all four examples and eleven heads, see the [optional cross-head instructions](reproduce-softwarex.md#optional-cross-head-example).

To install only the numerical runtime into `.runtime/compute-linux-64/` (without `.venv`, the frontend, or the table):

```sh
python3 scripts/bootstrap_runtime.py
python3 scripts/bootstrap_runtime.py --execute
```

Pass `--conda /path/to/micromamba` if needed. The service and CLI pick up `.runtime/compute-linux-64/` automatically when `.runtime/simnibs-4.6.0/` is absent. The check below reads the table from the checkout, so it needs the table installed and placed there (`setup_local.py --install-table` does both; after a plain `data install`, run `.venv/bin/eeglayoutlab data compose`). Verify it with:

```sh
PYTHONPATH=src .runtime/compute-linux-64/bin/python -m eeglayoutlab.workers.build_scalp_node_table --verify
```

### Checked in CI

Every week, the Install routes workflow ([`install.yml`](../.github/workflows/install.yml)) installs EEGLayoutLab from scratch as root in fresh Ubuntu 22.04 and 24.04, Debian 12 and Rocky Linux 8 and 9 containers: the distribution's `python3` (`python39` on Rocky Linux 8, whose `python3` is 3.6), the latest Miniforge, Node.js 24.22.3, a clone of the commit and `setup_local.py --smoke` with the public base data. It then starts the service behind the [Intel Mac](#intel-mac) relay and opens the interface from outside the container. Rocky Linux 8, a RHEL 8 rebuild, has glibc 2.28.

### What was verified (2026-11-21)

Tested in Docker `linux/amd64` (Ubuntu 24.04 under Rosetta on an Apple M3 Ultra, micromamba 2.10.0, Node.js 24.22.3) with read-only model data, table, and 11 head packages, then repeated on a physical machine on 2026-11-23 ([below](#on-a-physical-machine-2026-11-23)):

- `bootstrap_runtime.py --execute` and `check_environment.py --native` passed.
- Fast Python suite: 564 passed, 4 skipped (60 git-dependent backup tests skipped in the minimal container). With real-bank tests enabled: 569 passed (3 SimNIBS-only tests skipped).
- `build_scalp_node_table.py --verify` passed for the nominal table and `ernie_xh`.
- Examples 1–3 matched [`expected.json`](../examples/expected.json) within `1e-6`, with a maximum difference of `4.1e-14` across all 22,581 numbers versus the Mac run. Peak memory: 442 MiB (evaluation), 737 MiB (radius search); runtime 1 min 46 s under emulation (35 s natively on Mac).

### On a physical machine (2026-11-23)

Ubuntu 26.04.1 LTS on an Intel Core i9-14900K (32 threads, 123 GiB RAM):

- `bootstrap_runtime.py --execute` finished in 36 s; `eeglayoutlab data install` installed the 15.1 GB packages in 23 s, verified in 7 s, and hard-linked cleanly into a fresh checkout.
- `build_scalp_node_table.py --verify` passed for the nominal table and all 11 head tables.
- Fast Python suite: after fixing a Linux browser-lookup race in commit `5637548`, a full run passed (778 passed, 2,543 skipped for optional service/Node extras). (Note: the test host had pre-existing hardware MCEs causing intermittent segfaults in unrelated Python versions.)
- Examples 1–3 matched [`expected.json`](../examples/expected.json) within `1e-6`; across 22,622 numbers vs. the Mac run, 22,568 were bit-identical and the largest difference was `3.5e-14`. Runtime: 30 s (vs. 47 s on the reference Mac).
- Peak memory (50 ms sampling):

  | Process | Peak |
  | --- | ---: |
  | Evaluation worker | 375 MiB |
  | Radius search | 699 MiB |
  | Whole tree | 831 MiB |

Linux cache keys include the platform, interpreter, and conda/projection package metadata, so Mac caches are never reused on Linux.

## Intel Mac

There is no native build for Intel Macs (`osx-64`): the runtime locks, the Conda packages and `setup_local.py` cover Apple Silicon and Linux x86_64 only. On an Intel Mac, run the [Linux version](#linux-x86_64) in a Docker container. An Intel Mac runs `linux/amd64` containers without emulation, and the Linux limits apply: coordinates are evaluated from installed scalp-node tables, and direct FEM, `charm` and building tables need an Apple Silicon Mac.

Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) and start an Ubuntu 24.04 container. `-p 127.0.0.1:8765:8765` lets the Mac's browser reach the app and nothing else on the network. With a model mirror, also add `-v /path/to/model-mirror:/mirror:ro`.

```sh
docker run -it --name eeglayoutlab -p 127.0.0.1:8765:8765 ubuntu:24.04 bash
```

Inside the container, install the prerequisites, Miniforge and Node.js, then run the Linux setup. It downloads the public base data; add `--install-table` as in [Install](#install) for the coordinate table (with a mirror mounted, also `--from /mirror`).

```sh
apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git python3 xz-utils socat
curl -fsSLo /tmp/miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash /tmp/miniforge.sh -b -p /opt/miniforge3
curl -fsSL https://nodejs.org/dist/v24.22.3/node-v24.22.3-linux-x64.tar.xz | tar -xJ -C /opt
export PATH=/opt/miniforge3/bin:/opt/node-v24.22.3-linux-x64/bin:$PATH
git clone https://github.com/Yiming-S/EEGLayoutLab.git /work/EEGLayoutLab && cd /work/EEGLayoutLab
python3 scripts/setup_local.py --smoke
```

The service accepts only connections from the loopback interface, but Docker delivers the published port to the container's network interface. `socat` relays it to `127.0.0.1` inside the container; start the service on the same port:

```sh
socat TCP-LISTEN:8765,bind="$(hostname -i)",fork,reuseaddr TCP:127.0.0.1:8765 &
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace --no-browser --port 8765
```

Open the printed `http://127.0.0.1:8765/open?token=…` address in the Mac's browser. To come back later, run `docker start -ai eeglayoutlab`, then the `export PATH=…` line, `cd /work/EEGLayoutLab` and the two commands above.

The Linux steps were checked in a `linux/amd64` Ubuntu 24.04 container ([above](#what-was-verified-2026-11-21)). The relay was checked the same way on 2026-12-08: through it, the token link, the interface and `/api/data-status` answered. These commands have not been run on an Intel Mac itself.

## Windows

Native Windows is not supported yet; use WSL2 (Ubuntu 24.04) with the [Linux](#linux-x86_64) steps. Native support still needs:

- **A `win-64` lock:** `cortech 0.1`, `numba 0.64.0`, and `llvmlite 0.46.0` publish cp311 Windows wheels, but the conda-forge lock and Windows prefix paths (`python.exe`, `Lib/site-packages`) are not wired up yet.
- **Runtime lookup (legacy Node host, at the tag `node-host-freeze`):** its `webapp/server/project-paths.mjs` and `webapp/server/runtime/scientific-context.mjs` assume POSIX paths (workaround: `EEG_COMPUTE_PYTHON=C:\path\to\python.exe`).
- **File locking:** `src/eeglayoutlab/forward/reception_forward_provider.py` imports `fcntl` at top level, which breaks signal reception on Windows (moving it would change design-evaluation cache keys across all platforms).
- **Line endings:** `.gitattributes` disables CRLF conversion so `data/manifest.json` stays byte-identical on Windows checkouts.
- **Worker stop (legacy Node host, at the tag):** its `webapp/server/jobs/python-worker.mjs` terminates only the Python process on Windows (sufficient for table-path workers, which spawn no children).
