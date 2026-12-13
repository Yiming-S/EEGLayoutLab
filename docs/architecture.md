# Architecture

EEGLayoutLab is a browser application served locally by `eeglayoutlab serve` (Python/FastAPI), which manages bounded Python/SimNIBS workers for one workspace. The legacy Node host left the repository in phase 4; the tag `node-host-freeze` keeps it for hosted deployments, and its recorded answers are what the service's tests compare with ([design 0001](design/0001-local-first-architecture.md), [phase 2 results](design/0001-phase-2-plan.md#phase-2-results), [phase 4 plan](design/0001-phase-4-plan.md)).

## Module boundaries

![Local-first system architecture across the browser workspaces, local Python service, durable FIFO queue and bounded scientific workers, and verified scientific root and workspace storage](images/system-architecture-overview.svg)

```text
app route -> feature workspace/controller -> client/task-client
          -> eeglayoutlab serve -> durable workspace FIFO + two execution lanes
          -> Python worker -> eeglayoutlab workflow -> verified record
```

| Location | Responsibility |
| --- | --- |
| [`contracts/`](../contracts/) | Shared layout types, wire formats, and Node/Python fixtures |
| [`webapp/app/`](../webapp/app/) | Route entry points |
| [`webapp/features/`](../webapp/features/) | Workspace UIs (design, coordinates, editor, compare, reception, library, findings) |
| [`webapp/client/`](../webapp/client/) | Task transport, polling, and reconnect handling |
| [`webapp/viewer/`](../webapp/viewer/) | Three.js head assets, resource lifetime, contact/source layers, and camera |
| [`webapp/components/`](../webapp/components/) | Shared UI and React viewer wrapper |
| [`webapp/lib/`](../webapp/lib/) | Client-side math (priors, head fit, sizing, Pareto), i18n, URL state, and exports |
| [`src/eeglayoutlab/`](../src/eeglayoutlab/) | Request schemas (`schemas/`), the science, which was the package `compact_eeg` until phase 4 (`core/`: numbers in and numbers out, with the scores, noise models and scoring rules in `core/metrics/`, the fixed-layout evaluation kernels in `core/evaluation/`, surfaces, packing and the radius domain in `core/geometry/`, the searches in `core/search/` and the calculation of the signal-reception simulation in `core/simulation/`; and the ranking and comparison rules of results in `core/decision/` and the cortical priors and the model of a data-derived prior in `core/models/`), the file formats they read and write (`adapters/formats/`: NIfTI, peak tables, prior files, BIDS electrode pairs, `.elc` and `.sfp` montages, design files, personalized montages, hardware CAD files) and the model data of a root (`adapters/model_data.py`), use cases on it (`workflows/`), the sort and the values that must behave as JavaScript's (`compat/`), SVG figures (`figures/`), data-package tools (`data/`), CLI (`cli/`), and local service (`server/`, `jobs/`) |
| [`src/eeglayoutlab/workers/`](../src/eeglayoutlab/workers/) | The worker processes: one module per worker, started as `python -u -m eeglayoutlab.workers.<name>` from the code tree: a checkout's `src`, first on its import path, or the installed package, which a small loader imports alone so that `site-packages` is never on another interpreter's path (`jobs/launch.py`). A worker holds its arguments, its stdin and stdout protocol and its thread settings; the calculation is in `eeglayoutlab.workflows`, `forward` and `core`. `closures.json` records what each worker imports of this project and the resources those modules declare (`RESOURCES`; `closure.py` computes it), and the digests of those modules and files are the code of every cache key |
| [`scripts/`](../scripts/) | Setup, offline builders and release checks (the head-package and scalp-node-table builders, which the service also starts for a personal head, are workers since phase 4) |

Browser modules never import server code, and all active request schemas live in `eeglayoutlab.schemas` (generating OpenAPI and TypeScript types; [contracts](../contracts/README.md#generated-request-types), [API formats](../contracts/api-formats.md)).

The 3D viewer shares asset downloads and SHA-256 checks through `viewer/asset-cache.ts` (≤ 32 MiB, 4 entries, checksummed URLs) while giving each scene independent buffers. Reception lazy-loads 3D modules within 200 px of the viewport and pauses playback when the tab is hidden.

## Execution and records

**Queue and workers.** `eeglayoutlab.jobs.queue` persists workspace task receipts in `<workspace>/.eeglayoutlab/queue.json`, while `jobs.worker` and `jobs.slot` run two lanes, one active worker each per installation: radius searches under `<data dir>/results/.eeglayoutlab-execution.lock`, and coordinate evaluation, the electrode editor and signal reception under `<data dir>/results/.eeglayoutlab-execution-evaluate.lock`. A lane starts while the other computes only when at least 8 GiB of memory is available; a queued task overtakes only older tasks whose lane is busy (cache lookups never block on a lane). The frozen Node host keeps one slot. `jobs.records` publishes `cache.json` atomically once without overwriting a valid cache. Radius searches stop at a fixed work budget; runs cut by `time_limit_seconds` keep `job.json` but never publish `cache.json`. `--cache-only` serves stored results and refuses new work.

**Annotations, identities, and workspaces.**
- **Electrode edits** pin `parent_layout_digest` (the parent's geometry, spacing, and provenance—not its display label/status).
- **Electrode names and source metadata** live in `<workspace>/annotations/electrode-names/<id>.json`, outside the scientific cache key.
- **v2 signal simulations** include a subprocess-inspected numerical runtime digest (`jobs.runtime_digest`, memoized by file stat/inode/mtime).
- **The library index** (`<workspace>/.eeglayoutlab/library-index.json`, `jobs.library_index`) keeps the rows the library built, each by its `cache.json`'s full stat stamp (and an evaluation's by the strict-area report's SHA-256), and counts only for the same code, runtime and root; it is a disposable cache, never a source of results, and the service answers the same bytes without it.
- **Robustness studies** (`<workspace>/studies/<id>/`) and **research projects** (`<workspace>/projects/<id>/`) copy immutable `cache.json` snapshots under `snapshots/` so they survive queue pruning or cache cleanup.

**Bank sidecar and scalp-node tables.** Design, editor, prior, and reception workers avoid loading the full candidate lead-field bank into RAM, reading only needed rows from a disposable, SHA-256-checked sidecar (`<data dir>/cache/bank-mmap/<bank sha256>/`, 179 MB; each bank keeps its own, since several roots can share the data directory). For non-bank coordinates, when `results/v2/current_scalp_node_table.json` is present, evaluation reads three barycentric rows per electrode instead of factorizing the full FEM mesh (`forward_mode: scalp_node_table`), verifying `standard64` within `1e-8` (mismatched tables error out rather than silently falling back to FEM). Head tables are built by source reciprocity (4,352 source solves + 64-row node-load cross-check within `1e-9`), while nominal/scenario Ernie tables default to `--method node-loads`.

**Shared native reception fields.** Direct FEM coordinate evaluations also atomically publish verified reception matrices under `<data dir>/cache/reception-forward/shared_fields/` keyed by exact coordinates, inputs, code, runtime, and thread count.

## Research projects

Workspace projects (`<workspace>/projects/`) store immutable checksummed snapshots, Markdown notes, and comparison settings for the local user with no access keys (`GET /api/projects`). Deliveries build directly from those snapshots ([project formats](../contracts/project-formats.md)). To migrate projects, studies, and signal records from a legacy Node host's `<queue>/projects/`, run `eeglayoutlab workspace import-legacy`.

## Local operations and admission

*(Legacy Node host only; the local Python service uses `--cache-only` instead.)* The Node host adds request IDs, bounded private request logs, a loopback-only `/api/operations/status` probe, free-disk checks, and an optional Node RSS admission gate while keeping cache reads and cancellation available.

## Code, resources, checkout and workspace

The **code tree** is where the code and its resources are: a checkout's `src/`, or the installed package in `site-packages`. The **resources** are the files the service and the workers read beside the code: the configurations, the Ernie atlas, mapping and surfaces, the offline radius dataset, the two runtime locks, the package index (`data/manifest.json`, `data/packages.json`) and the examples' inputs. They are package data, `eeglayoutlab/resources/<checkout path>`: copies of the checkout's files, which the web app, the documents and the maintainer's scripts keep naming. `python -m eeglayoutlab.adapters.resources --check` (and `tests/test_resources.py`) fails while a copy differs; after editing one of those files in a checkout, run `python -m eeglayoutlab.adapters.resources --write`. A resource a worker's modules declare enters every key of that worker, whether a request uses it or not: an edit of the conductivity scenarios or of the atlas computes every design evaluation again ([phase 4 plan](design/0001-phase-4-plan.md), slice 13).

A **checkout** (`--root`, `EEG_REPOSITORY_ROOT`, else the checkout that holds the package) also holds its `data/` packages, its records of 0.x under `results/v2/`, the managed interpreters `.runtime/`, the built interface (`webapp/dist/client`) and documentation (`site`), and the author's tools (`data build`, `data compose`, personal heads, the head and table builders). An installed environment has no such root: the service runs on the package, the data directory and the data packages installed there; the recipe installs the interface in `$PREFIX/share/eeglayoutlab/web` and the documentation in `$PREFIX/share/eeglayoutlab/docs`, where `serve` finds them. The service writes nothing in either (a checkout's Python may still write its own bytecode). The **workspace** holds your queue, annotations, studies, and projects.

The **data directory** (`$EEGLAYOUTLAB_DATA_DIR`, else `~/Library/Application Support/EEGLayoutLab` on macOS and `~/.local/share/eeglayoutlab` on Linux) holds the data packages and what the service computes, the same for every root that uses it ([design 0003](design/0003-identity-at-1.0.md), section 5):
- `results/{radius-search,design-evaluation,electrode-editor,source-reception,source-reception-v2}/<key>/`: the records, and beside them the execution locks, so two installations that share the directory share one slot. A record names another by kind and key: a coordinate evaluation as `{kind, key, sha256}` (the digest of its `cache.json`), a radius search, in a library row, as `{kind, key}` beside the row's `result_sha256`.
- `cache/reception-forward/` (the native fields and the fields a design shares with signal simulation) and `cache/bank-mmap/` (179 MB a bank version): disposable caches; a cache names its files relative to `cache/`. Nothing removes old entries; `cache/` may be deleted while nothing computes, and what is needed is written again. The lock of a native solve (`cache/reception-forward/native-worker.lock`) is shared too: one direct FEM solve at a time for all installations of one data directory, and a second one, such as `eeglayoutlab evaluate` on the command line while the service solves, stops at once with "Another native reception solve is active".

Each worker is told both places (`EEGLAYOUTLAB_RESULTS`, `EEGLAYOUTLAB_CACHE`); a worker started by hand without them keeps its caches under the root it was given, as before 1.0. The records of 0.x (`results/v2/*_jobs` under a checkout, or, without one, under `$PREFIX/share/eeglayoutlab/root` while an older installation left a `results/v2` there; `jobs.runtime.legacy_root`) are only read: the library lists their radius searches and coordinate evaluations as two datasets of their own (`legacy_radius`, `legacy_design_evaluation`), never compatible, named by their path as 0.x named them, and read only inside that `results/v2`; they can be opened, compared as saved on the comparison page (never re-evaluated or offset-tested there; Pareto plots current groups only), exported (a bundle whose source is that path and its SHA-256) and cited, but are no editor parent, simulation layout or study source, and nothing of them enters a key. A signal-simulation receipt of 0.x still downloads its result from its tree, and `doctor` counts them (`legacy_records`). `results/web-service/` is the legacy Node host's, untouched by Python.

**Model data** is in data packages (`base`, `scalp-node-table`, a table for each conductivity scenario, `head-<id>`; [data packages](data-packages.md)). Each package holds its files at root-relative paths, either under a checkout that holds the data or in its own directory under the data directory. The service finds each package (`jobs/data_packages.py`: the checkout when it holds the package, else the data directory; the installed environment reads the data directory only), names it in every request key by the SHA-256 of its content, and tells each worker where the packages are; a worker reads a file through `adapters/data_files.py`, which resolves a root-relative path to the package that holds it. Nothing is written into a package: records and caches are in the data directory, beside the packages.

`EEG_COMPUTE_PYTHON` overrides the compute interpreter; native services prefer `.runtime/simnibs-4.6.0/bin/python` when present.

## Compatibility and hosting

API JSON responses send `X-EEG-API-Version: 1` and return `{error, code}` on failures. The Python service binds to `127.0.0.1` and protects pages and APIs with a per-launch session cookie and CSRF token (an expired tab shows restart instructions). Hosted deployments stay on the frozen Node host (`node-host-freeze`) behind an HTTPS reverse proxy. [Access boundaries](security.md) · [Deployment](server-deployment.md) · [Queue behavior](anonymous-queue.md) · [Operations](web-operations.md)
