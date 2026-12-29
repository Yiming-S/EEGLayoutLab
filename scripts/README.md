# Repository scripts (`scripts/`)

This directory holds **19 setup, build and release scripts** in five roles. Most end-user and scientific workflows run through the `eeglayoutlab` command line ([command-line reference](../docs/command-line.md)).

The worker entry points are no longer here. Since phase 4 they are modules of [`src/eeglayoutlab/workers/`](../src/eeglayoutlab/workers/__init__.py), and the service and the command line start them as `python -u -m eeglayoutlab.workers.<name>` with the code tree (the checkout's `src`, or the installed package) first on the import path ([`jobs/launch.py`](../src/eeglayoutlab/jobs/launch.py)):

| Worker module | Started by | Role |
| --- | --- | --- |
| `design_evaluation` | `evaluate`, `study`, `/api/design-evaluation` | Coordinate evaluation; the request on `stdin`, one thread. Implementation: `eeglayoutlab.workflows.design_evaluation` |
| `personal_head_evaluation` | `/api/design-evaluation` with a personal `head_id` | Evaluation on a personal head built from MRI: `--head-root P`. Implementation: `eeglayoutlab.workflows.personal_head` |
| `electrode_editor` | `/api/electrode-editor` | The electrode editor; `{request, parent}` on `stdin`, one thread. Implementation: `eeglayoutlab.workflows.electrode_editor` |
| `run_local_radius_compute` | `search`, `/api/local-compute`, sweeps | One radius-search request on `stdin`, NDJSON out, two threads; with `--serve` it loads the forward bank once and answers one request per line. An input object may carry the run's time limit as a top-level `time_limit_seconds` (30 to 900, 135 when absent) |
| `run_head_radius_compute` | `search --head`, `/api/local-compute` with `head_id` | Radius search on another head, one request per process; `--head-root P` reads a personal head's folder |
| `run_shared_radius_compute` | `/api/local-compute` and `search` with `design_head_ids` | One layout searched on several heads; `--head-root ID=PATH` for each personal head |
| `run_source_reception`, `run_source_reception_v2` | `/api/source-reception` (v1, v2) | The signal-reception workers; v2 also reads the frozen source catalog (`--catalog`) |
| `inspect_reception_runtime_snapshot`, `inspect_reception_runtime` | `jobs.runtime_digest` under the tests' frozen Node rules; `scripts/release_manifest.py` | Tools in no key since phase 4, slice 14: the numerical-runtime digest the Node host's v2 identity held, with what the inspector observed (`runtime_identity_watch`); and the inspector it replaced, which `scripts/release_manifest.py` runs |
| `export_history_coordinates` | Experiment bundles | Exact frozen-bank coordinates of a search's first and last snapshot |
| `eeg_data` | `eeg-summary`, `prior` | Covariance summaries of recordings and data-prior fits |
| `build_head_package` | `/api/personal-heads` (a personal head's build: the preview of the scans, then `--execute`); maintainers on a qualified SimNIBS host | Builds a portable cross-head evaluation package (`results/v2/heads/<id>/`) from a SimNIBS `charm` segmentation; preview by default, `--execute` to write. With `--package-root P` the package and charm's folder go to a personal head's folder P |
| `build_scalp_node_table` | `/api/personal-heads` (the table of a personal head: `--repository-root P --head <id>`); maintainers on a qualified SimNIBS host; the data workflow (`--verify`) | Solves or `--verify`-checks precomputed scalp-node FEM superposition tables (nominal, conductivity scenarios, or `--head <id>`), by node loads (`--method node-loads`, the default for the nominal and scenario tables) or, since optimization batch 3, by source reciprocity (`--method source-reciprocity`, the default for `--head`: one solve per cortical source, with a seeded sample of rows checked against node loads). Its shards are the same file started by its path in isolated mode (`python -I`), which ignores `PYTHONPATH`, so they are not module starts |

The workers of the first seven rows enter scientific cache keys (`D`, `Rad`, `E`, `V1`, `V2`, `St`) with everything of this project they import: the `code` member of an identity is `{module name: sha256}` over the worker's import closure, then the resources its modules declare, recorded in [`src/eeglayoutlab/workers/closures.json`](../src/eeglayoutlab/workers/closures.json) (after a change of imports: `PYTHONPATH=src python -m eeglayoutlab.workers.closure --write`). The two inspectors, `export_history_coordinates` and `eeg_data` enter no key. Nor do the two head builders, `build_head_package` and `build_scalp_node_table`, which were scripts here until phase 4, slice 7: their closures are recorded like the others, and a head package and a table are identified by their content.

A maintainer starts a builder as the service does, as a module, from the checkout with its `src` on the import path and the native interpreter (`.runtime/simnibs-4.6.0/bin/python` on the Mac, `.runtime/compute-linux-64/bin/python` on Linux, which has no SimNIBS and can only `--verify`):

```sh
PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_scalp_node_table --verify
PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_scalp_node_table --jobs 4
PYTHONPATH=src .runtime/simnibs-4.6.0/bin/python -m eeglayoutlab.workers.build_head_package --head-id <id> \
  --t1 <T1.nii.gz> --t2 <T2.nii.gz> --dataset IXI --subject <subject>
```

Both preview by default and write only with `--execute`; `--help` lists the options, which are the scripts'. Add `PYTHONDONTWRITEBYTECODE=1` to keep `src/` free of bytecode (the service's start sets it).

## 1. Cortical forward inspector (1 file)

| Script | Role |
| --- | --- |
| [`inspect_ernie_cortical_forward.py`](inspect_ernie_cortical_forward.py) | Read-only cortical source interpolation and template scalp-projection QA inspector. Until 0.4.0 its digest and exact path were in the design identity (`D`); since phase 4, slice 5 an identity holds only what its worker imports, and no worker imports this script, so it is in no key |

## 2. Source-checkout setup & local data management (4 files)

Used when setting up or verifying a development source checkout ([source installation](../docs/source-installation.md)):

| Script | Role |
| --- | --- |
| [`setup_local.py`](setup_local.py) | Stdlib-only (`python3 >= 3.9`) one-command source setup for Apple Silicon macOS and Linux `x86_64` (base data download + SHA-256 check, `.runtime/`, `.venv`, the web interface as a release built it or a `webapp/` build, optional `--smoke`) |
| [`bootstrap_runtime.py`](bootstrap_runtime.py) | Installs the locked scientific Conda + pip runtime (`.runtime/simnibs-4.6.0` on macOS or `.runtime/compute-linux-64` on Linux); defaults to a read-only plan unless `--execute` is passed |
| [`check_environment.py`](check_environment.py) | Verifies Python, numerical package versions, and surface projection (`--native`) without mutating data or cache manifests |
| [`data_bundle.py`](data_bundle.py) | Stdlib-only installer, exporter, and SHA-256 verifier for the 21-file base data archive (`data/manifest.json`) |

## 3. Author-side model builders, study runners & release QA (10 files)

Used by maintainers on a qualified SimNIBS host or during release qualification:

| Script | Role |
| --- | --- |
| [`build_radius_capacity.py`](build_radius_capacity.py) | Builds or `--check`s `configs/radius_capacity.json`, the radius search's region capacity bounds at 6 to 12 mm spacing (plan 0005 slice 9) |
| [`build_ernie_mni_mapping.py`](build_ernie_mni_mapping.py) | Builds and verifies `ernie-scalp-mni.bin` and `ernie-mni-mapping.json` from the SimNIBS Ernie dataset. The mapping records this script's digest, so the script is not edited without rebuilding the mapping, or without checking that a rebuild gives the committed files but for that digest and listing the new version in `tests/test_ernie_mni_mapping.py` (`SAME_MAPPING_BUILDERS`; done twice in phase 4, slice 7, for the import lines and for the module named in front of the bank's functions, so the mapping's identifier stays). Until phase 4 it got one thread and no bytecode from importing the evaluation module, after numpy, nibabel and SimNIBS were loaded; it sets neither now. Its output does not depend on that: rebuilt on 2026-12-11 with no thread variable set and with all four at 1, the mapping and its buffer are the committed files byte for byte. Pass `PYTHONDONTWRITEBYTECODE=1` to keep the source tree free of bytecode |
| [`export_source_roi.py`](export_source_roi.py) | Exports DK40-merged cortical ROI display buffers (`source-roi-cortex.bin`, `source-roi.json`) |
| [`run_area_budget_study.py`](run_area_budget_study.py) | Executes and verifies the 30-condition fixed-union-area (`strict_area`) campaign |
| [`prepare_verification_workspace.py`](prepare_verification_workspace.py) | Builds an isolated QA checkout under `artifacts/` (preview by default; `--execute` to write) |
| [`verify_native_release.py`](verify_native_release.py) | Runs the fresh native FEM release gate against an immutable reference bundle ([native release gate](../docs/native-release-gate.md)) |
| [`release_manifest.py`](release_manifest.py) | Records current Git commit, data manifest digest, and selected runtime identity |
| [`plugin_examples.py`](plugin_examples.py) | Stdlib-only: the CI tiers' work with the example plugins (plan 0006, slice 12). `wheels` builds their three wheels, `install` installs them into an interpreter with `--no-index --no-deps`, `bundle` checks the web bundle is the same bytes with and without them, `installed` runs the three groups through an installed package's command line, Python API and service, and `run` does so on a scientific root and compares with each example's `tests/expected-real-data.json` (`--record` writes them; an install that is not the examples' source is refused). Every command but `wheels` and `install` needs `EEGLAYOUTLAB_DATA_DIR`, and `install --enable` needs it or `--default-data-dir` ([example plugins](../examples/plugins/README.md#in-ci)) |
| [`prepare_release.py`](prepare_release.py) | Read-only pre-release readiness checker for the version in `pyproject.toml`: seven version fields, data packages and the CHANGELOG heading (`--check`, `--verify-archives DIR`, with `--archive-dir DIR` when the archives are kept apart from the manifests; never pushes or tags) |
| [`architecture_map.py`](architecture_map.py) | Stdlib-only: builds the [architecture map](../docs/architecture-map/index.html) of the documentation from the checkout, that is from the code, from the software's own data files (`closures.json`, `public-surface.json`, the OpenAPI document, the package index, the interface's navigation) and from the written content in `docs/architecture-map/source/`, with a file under `docs/architecture-map/code/` for each file of `core`, `forward` and `workflows` (its source, outline, notes and suggestions). `--write` writes them (the documentation workflows do so from each commit they publish); `--check` exits 1 when one differs or the written content names something that is not there, a step of a release, not of every push; `--check --sources` judges the files of `source/` alone; `--check --strict` also fails on a function without a note and on a note or suggestion out of date; `--committed` reads the software from the last commit, not the working tree; `--stamp <path>::<name>` records in `notes.json` and `suggestions.json` the digest of the present code for one function or class, after its note and suggestions were read again |

## 4. Legacy Node-host operations (1 file)

The legacy Node host left the repository in phase 4, and the tools that load it or drive its queue went with it: `reconcile_service.py` with its Node inspector, and the atlas cache-warming scripts. They are at the tag `node-host-freeze`, where [web operations](../docs/web-operations.md), [task reconciliation](../docs/task-reconciliation.md) and the [atlas source cache](../docs/CACHE_PRECOMPUTE.md) campaign apply. One tool, which needs nothing of the host, stays:

| Script | Role |
| --- | --- |
| [`backup_service.py`](backup_service.py) | Previews, creates, and restores offline snapshots of a legacy Node host's queue and records |

## 5. What the website serves besides the showcase (3 files)

What [`pages.yml`](../.github/workflows/pages.yml) adds to the built site: what installs the application, checked by [`application.yml`](../.github/workflows/application.yml) ([installation manual](../docs/installation.md#3-install-the-application)), and the addresses of the documentation:

| Script | Role |
| --- | --- |
| [`install.sh`](install.sh) | The one-line installer (`curl -fsSL https://eeglayout.org/install.sh \| sh`): micromamba by pinned SHA-256 and the application in a folder of its own; run again to update, `--uninstall` to remove |
| [`conda_channel.py`](conda_channel.py) | Adds the Conda channel of the published releases, `install.sh` and the `environment*.yml` files to a built site; needs `rattler-index` and `zstd` |
| [`docs_links.py`](docs_links.py) | Stdlib-only: once the documentation has a copy for each release, makes `/docs/<page>/` forward to the newest release (to `main` for a page no release has yet), then fails when a link of the showcase to `/docs/` leads nowhere |
