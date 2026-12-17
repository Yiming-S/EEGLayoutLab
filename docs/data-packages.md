# Data packages

Model data is split into versioned packages, each with a SHA-256 manifest ([`src/eeglayoutlab/data`](../src/eeglayoutlab/data)). Manage them with `eeglayoutlab data`.

| Package | Kind | Contents |
| --- | --- | --- |
| `base` | base | All 21 files of [`data/manifest.json`](../data/manifest.json): Ernie FEM mesh, forward bank, candidate geometry, scalp mappings, source arrays, and supplied records |
| `scalp-node-table` | scalp-node-table | `results/v2/current_scalp_node_table.json` and the nominal table (`manifest.json`, `index.npz`, `rows.npy`) |
| `scalp-node-table-<scenario>` | conductivity-scenario-table | `results/v2/scalp_node_table_scenarios/<scenario>/current.json` and its table |
| `head-<id>` | head | `results/v2/heads/<id>/`: `package.json`, four arrays, `table.json`, `stages.json`, and the head's table |

Package files keep their exact scientific-root relative paths and bytes, so results computed from installed packages produce the same scientific identities as originals.

## Manifest

Schema `eeglayoutlab-data-package/1` (one JSON per package version):

| Field | Meaning |
| --- | --- |
| `name`, `version`, `kind` | Package name, semver, and kind |
| `accepts_code` | Compatible code range (e.g., `>=0.2.0,<2.0.0`; bypass with `--any-code-version`) |
| `requires` | Dependencies (tables require `base`; scenario tables also require `scalp-node-table`) |
| `files` | Root-relative POSIX `path`, `size`, and `sha256` under `data/external/`, `results/v2/`, or `data/SOURCES.md` |
| `total_size`, `content_sha256` | Sum of file sizes and SHA-256 over sorted `<sha256> <size> <path>` lines |
| `licenses`, `notes` | Per-file source, license, and URL |
| `archive` | Deterministic uncompressed pax `.tar` filename, size, and SHA-256 |

## Release index (`data/packages.json`)

Schema `eeglayoutlab-data-index/1`, pinning package versions, dependencies, sizes, `content_sha256`, `manifest_sha256`, and download `urls`:

- **Default set (`eeglayoutlab data install`):** `base` (`0.41 GB`) + `scalp-node-table` (`1.40 GB`) = `1.80 GB`.
- **Examples set (`--examples`):** adds `head-ernie_xh` + 10 IXI heads (`13.34 GB`; `15.14 GB` total) for Example 3.
- **Conductivity scenarios:** `scalp-node-table-skull_x0.5` and `scalp-node-table-skull_x2` (`1.40 GB` each).

**Which code a package accepts.** The range is in each package's manifest, which the index pins by its SHA-256, and `install` refuses a package whose range does not hold the running version. Since 0.4.0 the manifests of all 15 packages say `>=0.2.0,<2.0.0`, as `data build` now writes. Only that field changed: the packages keep their version `1.0.0`, their files, content digests and archives, so the archives of 0.3.0 install with the new manifests. A package installed with its 0.3.0 manifest (`>=0.2.0,<1.0.0`) is used as it is: `install` finds it installed by its name, version and content digest and does not install it again, and the service identifies it by its content digest; neither reads its range again.

> **Availability:** `base`, `scalp-node-table` and `head-ernie_xh` are published on the GitHub Release [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0) and install by name. The two skull tables and the ten IXI heads have no URL in `data/packages.json` yet: they, and therefore `--examples`, need a maintainer-supplied mirror passed via `--from` (verified against `data/packages.json`). `--from URL|DIR` installs any package from such an offline mirror. See the [SoftwareX guide](reproduce-softwarex.md) for the exact install and verify commands.

## Commands

```bash
eeglayoutlab data list
eeglayoutlab data verify [NAME ...]
eeglayoutlab data install [--from MIRROR]                 # base + scalp-node-table (1.80 GB)
eeglayoutlab data install --examples --from MIRROR        # default set + 11 heads of example 3 (IXI heads: mirror only)
eeglayoutlab data install head-ernie_xh [--from MIRROR]   # named package + its requirements
eeglayoutlab data install ./head-ixi002-1.0.0.json --from-root /path/to/scientific/root
eeglayoutlab data compose [NAME ...] [--root R] [--copy] [--dry-run]   # a source checkout only
eeglayoutlab data remove head-ixi002
```

- **Data directory:** `$EEGLAYOUTLAB_DATA_DIR` or `--data-dir` (`data` takes the option before its action, as in `eeglayoutlab data --data-dir D install …`, and `quickstart` and `doctor` take it too; `serve` and the calculation commands read the variable, so set it when the packages are not in the default directory); defaults to `~/Library/Application Support/EEGLayoutLab` (macOS) or `~/.local/share/eeglayoutlab` (Linux). Packages install read-only under `packages/<name>/<version>/`.
- **install:** Resolves dependencies from `data/packages.json`, verifies every manifest, archive, and member SHA-256 (supporting HTTP `Range` resume on HTTPS mirrors), and leaves the package in the data directory, where the application reads it (`--compose` also places its files in a source checkout, which is not needed to run). `--from-root` copies from an existing root that holds the files. Before it installs anything it refuses (exit `2`) a package without a download URL asked for without `--from` (the skull tables and the IXI heads), and a package that is installed but damaged, a file of its manifest missing or of another size; that refusal gives the command that repairs it, `eeglayoutlab data remove NAME && eeglayoutlab data install NAME`, with the `--data-dir`, `--root` and `--index` that were given (and `--from` for a package that is not published). An archive that cannot be read whole or does not match its manifest fails the install (exit `1`) with a message that names the package and the archive, says that package was not installed (and which ones this command installed before it), and gives the command to install it from another mirror, `eeglayoutlab data install NAME --from <URL|DIR>`. Ctrl+C (exit `130`) or SIGTERM (exit `143`) deletes the package the install had begun to write; the packages it installed before stay installed, and on SIGTERM it says which, and, while it was placing files in a root (`--compose`), the `compose` command that completes that.
- **One at a time:** `install` and `remove` hold an exclusive lock on the data directory's `packages/` folder (`flock`; no lock file is written), `install` from its first package to its last, so a second one started meanwhile is refused (exit `2`) before it does anything. An install writes into `.staging-<stem>-<host>-<pid>-<token>` and a removal moves the package to `.removing-…` (`<host>` is the first 8 hex digits of the SHA-256 of the host name). Holding the lock, they first delete such folders that an ended process of this host left, or that nothing changed for 24 hours; the others may belong to an install or removal still running elsewhere and are left alone. `list`, `verify` and `doctor` report both kinds with their size. Where the lock does not work (Windows, some network file systems), nothing is deleted, and the folders that could be are listed by path, to delete by hand once no install or removal is running. A removal stopped after it moved the package away has removed it, and says so on SIGTERM; the folder it left is deleted as above.
- **verify:** Re-hashes every installed file and exits `1` on any mismatch or unexpected file, with the `repair:` command for each damaged package (with `--data-dir` when given; `--from` as the default root's package index says; for a package that is not in the index, remove it and install it again as it was installed).
- **compose:** Hard-links (same filesystem) or copies verified files into a source checkout (`--root`, else `EEG_REPOSITORY_ROOT`, else the checkout that holds the package), for tools that read data at root-relative paths. An installed Conda environment has no root to place them in: `compose` and `install --compose` refuse it (exit `2`).
- **remove:** Deletes the package from the user data store and reports any remaining hard links in composed roots.

## Building packages (maintainers)

```bash
eeglayoutlab data build --root /path/to/scientific/root --out packages/ \
  --archive base --archive scalp-node-table --digest-archives
```

`build` validates `base`, table pointers, and complete 6-file head packages, then writes per-package manifests, requested `.tar` archives (or stream-hashed digests via `--digest-archives`), `packages.json`, `catalog.json`, and `report.md` (flagging any home-directory paths and checking sizes against Zenodo limits).

The package index the application reads is package data: `data/manifest.json` and `data/packages.json` have copies under `src/eeglayoutlab/resources/data/`, which an installed environment reads. After changing either file in a checkout, run `python -m eeglayoutlab.adapters.resources --write`; `--check` (and `tests/test_resources.py`) fails while a copy differs.

## Using installed packages

The service and its workers read each installed package in its own directory under the data directory. A scientific root that already holds a package (a checkout with the data in place) is read first; the installed environment reads the data directory only. A request's key names each package it uses by the SHA-256 of its content, so the same bytes give the same key wherever they are. Placing files in a source checkout is optional:

```bash
eeglayoutlab data compose                       # all installed packages into the checkout that holds the package
eeglayoutlab data compose head-ixi002 --root R  # one head + dependencies into the checkout R
```

- **A writable checkout required:** Without a checkout (an installed Conda environment), `compose` and `install --compose` exit `2` before anything is checked or installed. In a checkout, they exit `2` when the checkout or its `results/v2` is not writable. Nothing else needs it: the application reads the packages in the data directory and keeps its records and caches there (`results/`, `cache/`).
- **Hard links & read-only:** Files hard-link across the same filesystem with zero extra disk usage (`--copy` forces copies) and stay read-only.
- **Safe retries:** Conflicts (different bytes, symlinks, directories) abort before writing; identical existing files are skipped, so re-running completes interrupted runs. Use `--dry-run` to preview.

## Licences

| Package | Data licence |
| --- | --- |
| `base`, `scalp-node-table`, `scalp-node-table-<scenario>`, `head-ernie_xh` | Derived from SimNIBS example dataset v4.1 (Ernie): CC BY-NC 4.0, © SimNIBS developers 2024 (`data/SOURCES.md` is GPL-3.0-only) |
| `head-ixi…` | Subject anatomy/table: IXI CC BY-SA 3.0; `mapping.npz` (Ernie → head): CC BY-NC 4.0 |

Because IXI head packages combine CC BY-SA 3.0 and CC BY-NC 4.0 files, splitting `mapping.npz` or clarifying combined terms is planned before public upload.

## Sizes and publication

`base`, `scalp-node-table` and `head-ernie_xh` are published as assets of the GitHub Release [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0) (CC BY-NC 4.0), and `data/packages.json` holds their URLs, so `eeglayoutlab data install` fetches them by name. The two skull tables and the ten IXI heads are not published yet (the IXI heads wait for the licence decision above). `data build` also reports the archives against Zenodo's per-record limits (50 GB, 100 files), which all 15 packages meet:

| Packages | Archive size |
| --- | ---: |
| `base` (21 files) | 0.41 GB |
| `scalp-node-table` | 1.40 GB |
| `scalp-node-table-skull_x0.5`, `scalp-node-table-skull_x2` | 1.40 GB each |
| `head-ernie_xh` | 1.40 GB |
| `head-ixi002`, `012`, `013`, `015`, `017`, `019`, `020`, `035`, `230`, `231` | 1.11–1.27 GB each (`11.94 GB` total) |
| All 15 packages | `17.93 GB` (30 files incl. manifests) |

All 11 heads were rebuilt with root-relative input paths (zero home-directory paths; `ixi014` and `ixi016` failed QA and are excluded) and verified on macOS and physical Linux x86_64 (`compose` hard-linked 134 files in `0.07 s` with exact score match).

## Continuous integration

- **`.github/workflows/data.yml`:** Restores `base` + `scalp-node-table` (`1.80 GB`) from `actions/cache` keyed by `manifest_sha256`, runs `data verify`, `data compose`, `pytest -m 'data_bundle and not native_runtime and not real_bank'`, key parity, Examples 1, 2, 4, the plugin tests on the real bank (`-m 'data_bundle and real_bank and not native_runtime'`, in a virtual environment over the table environment) and the example plugins on real data. On a cache miss it installs the default set from its published URLs (the GitHub Release `data-1.0.0`) and saves the cache; only an index without those URLs leaves the tier unrun, and the job summary then says NOT READY, not a pass. The key changes with the manifests, so the 0.4.0 manifests need a tag that holds them beside the archives and one more seeding.
- **`.github/workflows/package.yml`:** Builds `cortech` and `eeglayoutlab` with `rattler-build`, installs them into a clean micromamba environment outside any checkout, installs and verifies the default set, and runs examples 1, 2 and 4 with no `--root` or `EEG_COMPUTE_PYTHON`. Example 3 needs the ten unpublished IXI heads and is checked on the maintainer's machine ([release checklist](release-checklist.md)); the job summary says which examples passed, failed or did not run.
