# Data and reproducibility

The application code and the numerical data bundle are separate deliverables. [`data/manifest.json`](../data/manifest.json) is the checked-in inventory for the supported bundle. Each entry specifies a repository-relative path, byte count, and SHA-256. The manifest schema is `eeglayoutlab-data-bundle/1`.

## What is included

The bundle supplies the exact files needed by the current application: frozen forward-bank and candidate geometry arrays; source arrays and their manifest; surface-admission data; the Ernie volume mesh and exterior scalp mappings; selected current result reports and pointers; and declared seed records. Its 21 files total 406,226,293 bytes (387.41 MiB), including the source declaration. Consult the manifest for the exact members of this release.

The web application's compact result exports and anatomical display buffers are versioned separately under [`webapp/public/`](../webapp/public/). Display buffers do not substitute for the volume mesh used by native computation.

The bundle is limited to the application inputs and supplied records. Installed runtimes, `node_modules`, complete historical calculation directories, and newly generated user jobs are distributed or stored separately. Reproducing a wider research campaign requires that campaign's inputs, protocol, code, and environment.

## Install and verify

Download `eeglayoutlab-data-v1.tar.gz` and `eeglayoutlab-data-v1.tar.gz.sha256` from [Release v0.2.0](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0) into `releases/` (directly in a browser, or with [GitHub CLI](https://cli.github.com/) below; no GitHub sign-in is required), then run from the matching source checkout:

```sh
mkdir -p releases
gh release download v0.2.0 --repo Yiming-S/EEGLayoutLab \
  --pattern eeglayoutlab-data-v1.tar.gz \
  --pattern eeglayoutlab-data-v1.tar.gz.sha256 \
  --dir releases
(cd releases && shasum -a 256 -c eeglayoutlab-data-v1.tar.gz.sha256)
python3 scripts/data_bundle.py install releases/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py verify
```

Check the checksum before installing. Place both downloaded files in `releases/` before running the checksum and installer commands. The bundle tool operates on local files and uses only the Python standard library. An explicit `--root` can select another checkout. See the [source installation guide](source-installation.md) for the current Apple Silicon macOS and Linux setup.

Installation uses the destination checkout's manifest as the trust baseline. The archive manifest must match it byte for byte. The installer rejects members outside the inventory, path traversal, links, mismatched content, and conflicting files already present at the destination. A mismatch should be resolved by obtaining the matching archive or selecting the appropriate code/data version; do not edit the manifest to make an unknown file pass.

`verify` checks the installed payload against the inventory. It does not recompute FEM fields or prove the numerical assumptions that produced them. Keep the code version and data-manifest identity together when reporting a result.

## Export a matching bundle

From a checkout whose installed data verify successfully:

```sh
mkdir -p releases
python3 scripts/data_bundle.py export --output releases/eeglayoutlab-data-v1-export.tar.gz
```

The manifest determines the exported files. Export creates a local archive for the selected inputs and records; publishing it is a separate step. Complete historical calculation directories and new user jobs remain outside the bundle. Store published archives as release attachments and keep their inventory in Git.

## Why the relative paths matter

Current pointers under `results/v2/` identify exact files under frozen run and batch directories. The forward-bank loader also follows its report and run manifest to the source arrays. The native head loader reads the mesh location from [`ernie_fem_point_pilot.json`](../configs/ernie_fem_point_pilot.json), then finds the associated scalp mappings, vertices, and triangles.

Keep these paths intact. The application currently resolves inputs relative to the checkout, not an arbitrary external data directory. Installing through the bundle tool recreates the expected layout without changing the scientific files.

## New records and cache behavior

Application tasks save new requests, results, diagnostics, and cache metadata under `results/v2/`. Different workflows have separate directories, while the local host shares one computation slot. Changing an acceptance threshold reuses existing scores; changing a layout or scientific input requires matching computation identity.

The current identity checks include implementation bytes, input hashes, and, for native computations, installed runtime details and paths. Since 0.3.0 the interpreter's fingerprint (machine, operating system, Python, NumPy and SciPy versions) is part of the keys on macOS as well, as it already was elsewhere, and a radius search's code identity is the files its worker imports rather than every top-level module. Moving the checkout or rebuilding the environment can invalidate cache reuse. Historical records are still evidence of their recorded inputs; they are not automatically current results.

The data bundle preserves supplied records rather than rewriting their IDs, hashes, or protocols. Empty result folders can be created by subsequent jobs. User-generated records are not automatically deleted or added to the fixed data inventory.

## Reproducible comparisons

Record at least the layout coordinates and order, source/dictionary specification, head and bank identities, noise calibration and seed rules, metric definitions, search budget, code identity, and numerical environment. State whether scores are original frozen scores, a new fixed-layout evaluation, or a new search. Since 0.3.0 the search budget is a fixed amount of work (`provenance.search_budget`), so a new search that ends by itself or at that budget gives the same result on another machine with the same request, code, data and numerical runtime; one the run's time limit cut first (`diagnostics.search_stop.deadline_reached`) depends on the machine and is not saved to the result library.

The production 30-condition fixed-area collection uses the 4,096 dictionary and 256 generation-source protocol. Separate 512-new-source validation belongs to another protocol and is not the default production score. Preserve this distinction in exported reports and comparisons.

Source attribution and data-specific terms are provided in [`data/SOURCES.md`](../data/SOURCES.md) and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). The Ernie-derived data retain their third-party attribution and noncommercial terms.

## Optional scenario tables and head packages

Conductivity-scenario tables (`results/v2/scalp_node_table_scenarios/`) and head packages (`results/v2/heads/`) are generated outputs of `scripts/build_scalp_node_table.py` and `scripts/build_head_package.py`. They are not members of `data/manifest.json` or of the data bundle. They are shipped as separate [data packages](data-packages.md). Each records its own input hashes, code hashes and source terms in its manifest. A head package records the code hash of each build stage, so a package rebuilt after a code change has a new SHA256 and its table must be rebuilt. After the builder code last changed, the nominal table, both scenario tables and five head tables (`ernie_xh`, IXI002, IXI012, IXI013, IXI230) were rebuilt. Their `rows.npy` and `index.npz` matched the previous builds byte for byte. Only the recorded code hashes, build timings and, for heads, the package SHA256 and table ID changed. Each published table passes `build_scalp_node_table.py --verify`. Since 0.3.0 `--head` builds a head's table by source reciprocity (one solve per cortical source, checked per source and by 64 rows also solved as node loads) instead of a node load per table vertex; a table rebuilt that way has new row bytes (within 3.2e-13 relative of the node-load rows on `ixi230`) and so a new table ID, and none of the published tables was rebuilt. Builds run on the Mac; `charm` needs Rosetta 2 on Apple silicon and peaks at 34–38 GB (see [server deployment](server-deployment.md#building-head-packages)).

A head package names its input folders by their paths under the repository root, read without following links: `data/external/heads/<id>/m2m_<id>` for a `charm` build and `data/external/simnibs4_examples/m2m_ernie` for the Ernie head. A folder kept elsewhere is linked there and recorded by the link's path, so `package.json`, and with it the package SHA256 and table ID, names no directory of the build machine. The builder refuses an input outside the root. Packages built before 2026-11-23 recorded where the Ernie link pointed, an absolute path in the maintainer's home directory; `ernie_xh` recorded its m2m folder and mesh the same way. All eleven packages were rebuilt with the fix. A builder change that leaves the stage computations alone lists the previous builder SHA256 in `SAME_STAGE_CODE`, so `charm` and the four stage arrays were reused; a from-scratch rebuild of IXI002 reproduced all four arrays byte for byte. Every table's `rows.npy` and `index.npz` matched the previous build byte for byte. Only the recorded paths, the code hashes of `build_head_package.py` and `design_evaluation.py`, build timings, the package SHA256 and the table ID changed.

- **`ernie_xh`.** Built from the full SimNIBS example dataset v4.1: the same `ernie.msh` bytes as the bundle, plus that dataset's central and registered sphere surfaces. It carries the dataset's CC BY-NC 4.0 terms.
- **`ixi*` packages.** Derived by SimNIBS `charm` from the [IXI dataset](https://brain-development.org/ixi-dataset/) under CC BY-SA 3.0 (attribution: "IXI dataset, https://brain-development.org/ixi-dataset/"). Redistributing them is subject to those share-alike terms.
  - Archives: `IXI-T1.tar`, MD5 `34901a0593b41dd19c1a1f746eac2d58`; `IXI-T2.tar`, MD5 `e3140d78730ecdd32ba92da48c0a9aaa`.
  - Subjects: at each site, the lowest-numbered subjects that have both T1 and T2. Guys: IXI002, IXI017, IXI019, IXI020. HH: IXI012, IXI013, IXI015. IOP: IXI035, IXI230, IXI231.
    - IXI014 was skipped before any build: its T2 has 28 slices of 5 mm.
    - IXI016 is not published. Its `charm` run finished, but the package failed source QA: 15 cortical sources in the right parietal lobe lie in skull labels, up to 4.2 mm from grey matter, over the 3 mm limit. IXI020, the next Guys subject, replaces it.
  - Demographic data were not used to select them.
  - IXI002 and IXI012 first failed in `charm`'s spherical registration (`CAT_Surf2Sphere`, Rosetta 2 not installed), before the surface-based label update. Their m2m folders were continued with `charm <id> --surfaces --mesh`, and the builder adopts them with `--charm-resume` (`charm_action: "adopt"`).
  - IXI015, IXI017, IXI019, IXI020, IXI035 and IXI231 are built with `--charm-forceqform`. In their headers the qform and sform matrices differ by rounding, at most 2.3e-5 per entry. `charm` refused IXI017, IXI019, IXI035 and IXI231 without that option; IXI015 and IXI020 were built with it from the start. Their `package.json` records `charm_forceqform: true`.

## Personal heads from MRI

Plan 0005 slice 14. The application can build a head package and its scalp-node table from the user's own T1 (and optional T2) MRI, on the Mac that runs the service (see the user manual and [API formats](../contracts/api-formats.md#personal-heads-python-service-only)). Such a personal head, `personal-` and 12 hex digits, lives in the workspace W, never in the repository root R:

- **Where.** Its folder `P = W/heads/<id>` (mode 0700) holds `head.json`, the uploaded scans in `inputs/`, `charm`'s work folder `charm/` (`charm.log`, `m2m_<id>`), the package and table under `results/v2/heads/<id>/`, as R holds the published heads, and the step logs in `logs/`. Deleting the head removes P; the user's own scan files elsewhere and the evaluation records in R stay.
- **How it is built.** `scripts/build_head_package.py --package-root P` writes the package to `P/results/v2/heads/<id>/`, runs `charm` in `P/charm` and records the m2m folder and mesh by their paths under P, while the Ernie m2m folder, the forward bank and the configuration are read from R and recorded by their paths there. A `personal-*` id is refused without `--package-root`, so nothing in R is named so. The table is built by `scripts/build_scalp_node_table.py --repository-root P --jobs 3 --block-size 16 --method source-reciprocity` (since 0.3.0; every published head's table, and the personal heads built before, used node loads with 3 workers and `--block-size 8`). Without `--execute`, a build from scans first reports each scan's qform and sform as `charm` judges them; the service refuses a scan `charm` would refuse and passes `--charm-forceqform` only for rounding differences (at most 1e-3), as for the IXI heads above.
- **Privacy.** The scans, `charm`'s copies of them and the scalp mesh can identify a face. None of P is copied into R, a record, a study export or a delivery, and no log outside P names its files, label or paths: an evaluation's messages and its worker's stderr, stored in R's `job.json`, name the workspace only as `workspace:` (a file of a head deleted while its worker ran reads `workspace:heads/<id>/…`). An evaluation record in R names the head by its id, its package SHA256 and `dataset: {name: "personal MRI", subject: <id>}`, with the package's source QA, admission and mapping numbers; its identity has the relative `workspace:heads/<id>/…` rows. Records of evaluations on a personal head therefore cannot be recomputed in another workspace or on another computer, and a deleted head's records stay but cannot be refreshed.
- **Keys.** Personal-head evaluations have their own keys (the package files, table manifest, index and rows under `workspace:` and the wrapper `src/compact_eeg/workflows/personal_head.py` with `scripts/personal_head_evaluation.py`); adding them changed no existing key. The builder's previous SHA256 joins `SAME_STAGE_CODE`, so the finished stages of the published heads stay reusable.

## Searches on another head

Plan 0005 slice 15. A radius search with `head_id` writes no bank file: the head's candidate set, the spacing cover and the lead-field rows are derived from Ernie's bank, the head package and its scalp-node table each time the worker starts, in about 3 s (`scripts/run_head_radius_compute.py`, run by the native interpreter, one process per search). The record is a radius record in R like any other (`results/v2/local_app_jobs/<key>/`), with Ernie coordinates and the head in its request.

- **Keys.** A head search has its own key: the radius identity of the request's code, plus the head-search code (since 0.3.0 the files the head worker imports beyond the radius code: `src/compact_eeg/workflows/__init__.py`, `head_package.py`, `scalp_node_table.py`, `head_search.py`, `scripts/run_head_radius_compute.py` and `src/compact_eeg/forward_pilot.py`; before, `workflows/paths.py` as well and not `forward_pilot.py`) in `code`, plus `head: {schema: "head-radius-search/1", digests}` with the head package's six files, its table manifest, index and rows and the native interpreter's runtime rows, and the native interpreter's runtime fingerprint (on every platform since 0.3.0, off macOS only before). A request without `head_id` keeps its canonical JSON, so adding head searches changed no existing key; 0.3.0's identity changes later changed every search key, head searches included. A search on the same head, request, code and data gives the same key on the command line (`eeglayoutlab search --head <id>`) and in the service.
- **Personal heads.** The head rows of a personal head are `workspace:heads/<id>/…` and the wrapper `personal_head.py` joins `code` (with `scripts/personal_head_evaluation.py`, which the search worker does not run, before 0.3.0); the worker reads the head from `P` (`--head-root`) and its messages, stderr and `job.json` name the workspace only as `workspace:`. As for evaluations, such a record cannot be recomputed in another workspace; the library lists it there, and after its head is deleted, as not compatible. The command line refuses personal heads.
- **What is recorded.** `provenance.head_search` holds the head package's SHA256 and QA numbers, the table ID, the candidate counts, the SHA256 of the kept candidate indices and each site's share; never a path, a label or a head coordinate.

## Recorded EEG

Recordings stay where they are. `eeg-summary` writes the channel covariance and processing record, and lists each input file it read with its byte count and SHA-256. For BrainVision this covers the header and binary samples. For an EEGLAB `.set` with external samples it covers the `.set` and `.fdt` files. The current BrainVision reader does not use the marker file.

The entry file keeps its original `source.sha256` and `source.bytes` fields. `source.recording_sha256` identifies the whole recording, independent of its directory. It equals the file digest for a single-file recording. Prior fits carry the recording digest when a summary supplies it. Existing summaries that only contain the entry file's digest remain readable. Prior fits and channel subsets read summaries, and the coordinates page computes subsets in the browser without uploading anything.

The validation in [Model and metrics](model-and-metrics.md#data-derived-source-prior) used public datasets that are not distributed with this repository or the data bundle. Their summaries, priors and subsets were computed with the command line on the machine holding the recordings.
