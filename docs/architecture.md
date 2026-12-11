# Architecture

EEGLayoutLab is a browser application served locally by `eeglayoutlab serve` (Python/FastAPI), which manages bounded Python/SimNIBS workers for one workspace. The legacy Node host left the repository in phase 4; the tag `node-host-freeze` keeps it for hosted deployments, and its recorded answers are what the service's tests compare with ([design 0001](design/0001-local-first-architecture.md), [phase 2 results](design/0001-phase-2-plan.md#phase-2-results), [phase 4 plan](design/0001-phase-4-plan.md)).

## Module boundaries

![Local-first system architecture across the browser workspaces, local Python service, durable FIFO queue and bounded scientific workers, and verified scientific root and workspace storage](images/system-architecture-overview.svg)

```text
app route -> feature workspace/controller -> client/task-client
          -> eeglayoutlab serve -> durable workspace FIFO + two execution lanes
          -> Python worker -> compact_eeg workflow -> verified record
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
| [`src/compact_eeg/`](../src/compact_eeg/) | What is left of the science package until the move is complete (phase 4, slice 7): FEM forward modeling, the files it reads and writes, the request rules of the radius search (`local_radius_compute.py`) and `workflows/` (a request's inputs, engines and result) |
| [`src/eeglayoutlab/`](../src/eeglayoutlab/) | Request schemas (`schemas/`), pure-Python algorithms (`core/`: since phase 4 the science core that came from `compact_eeg`, numbers in and numbers out, with the scores, noise models and scoring rules in `core/metrics/`, the fixed-layout evaluation kernels in `core/evaluation/`, surfaces, packing and the radius domain in `core/geometry/`, the searches in `core/search/` and the calculation of the signal-reception simulation in `core/simulation/`; and the ranking and comparison rules of results in `core/decision/` and the cortical priors in `core/models/`), the file formats they read and write (`adapters/formats/`: NIfTI, peak tables, prior files, BIDS electrode pairs, `.elc` and `.sfp` montages, design files, personalized montages, hardware CAD files) and the model data of a root (`adapters/model_data.py`), use cases on it (`workflows/`), the sort and the values that must behave as JavaScript's (`compat/`), SVG figures (`figures/`), data-package tools (`data/`), CLI (`cli/`), and local service (`server/`, `jobs/`) |
| [`src/eeglayoutlab/workers/`](../src/eeglayoutlab/workers/) | The worker processes: one module per worker, started as `python -u -m eeglayoutlab.workers.<name>` with the scientific root's `src` first on its import path (`jobs/launch.py`). A worker holds its arguments, its stdin and stdout protocol and its thread settings; the calculation is in `eeglayoutlab.core` and `compact_eeg`. `closures.json` records what each worker imports of this project (`closure.py` computes it), and the digests of those modules are the code of every cache key |
| [`scripts/`](../scripts/) | Setup, offline builders (two of which the service starts to build a personal head), and release checks |

Browser modules never import server code, and all active request schemas live in `eeglayoutlab.schemas` (generating OpenAPI and TypeScript types; [contracts](../contracts/README.md#generated-request-types), [API formats](../contracts/api-formats.md)).

The 3D viewer shares asset downloads and SHA-256 checks through `viewer/asset-cache.ts` (≤ 32 MiB, 4 entries, checksummed URLs) while giving each scene independent buffers. Reception lazy-loads 3D modules within 200 px of the viewport and pauses playback when the tab is hidden.

## Execution and records

**Queue and workers.** `eeglayoutlab.jobs.queue` persists workspace task receipts in `<workspace>/.eeglayoutlab/queue.json`, while `jobs.worker` and `jobs.slot` run two lanes, one active worker each per installation: radius searches under `results/v2/.eeglayoutlab-execution.lock`, and coordinate evaluation, the electrode editor and signal reception under `results/v2/.eeglayoutlab-execution-evaluate.lock`. A lane starts while the other computes only when at least 8 GiB of memory is available; a queued task overtakes only older tasks whose lane is busy (cache lookups never block on a lane). The frozen Node host keeps one slot. `jobs.records` publishes `cache.json` atomically once without overwriting a valid cache. Radius searches stop at a fixed work budget; runs cut by `time_limit_seconds` keep `job.json` but never publish `cache.json`. `--cache-only` serves stored results and refuses new work.

**Annotations, identities, and workspaces.**
- **Electrode edits** pin `parent_layout_digest` (the parent's geometry, spacing, and provenance—not its display label/status).
- **Electrode names and source metadata** live in `<workspace>/annotations/electrode-names/<id>.json`, outside the scientific cache key.
- **v2 signal simulations** include a subprocess-inspected numerical runtime digest (`jobs.runtime_digest`, memoized by file stat/inode/mtime).
- **The library index** (`<workspace>/.eeglayoutlab/library-index.json`, `jobs.library_index`) keeps the rows the library built, each by its `cache.json`'s full stat stamp (and an evaluation's by the strict-area report's SHA-256), and counts only for the same code, runtime and scientific root; it is a disposable cache, never a source of results, and the service answers the same bytes without it.
- **Robustness studies** (`<workspace>/studies/<id>/`) and **research projects** (`<workspace>/projects/<id>/`) copy immutable `cache.json` snapshots under `snapshots/` so they survive queue pruning or cache cleanup.

**Bank sidecar and scalp-node tables.** Design, editor, prior, and reception workers avoid loading the full candidate lead-field bank into RAM, reading only needed rows from a disposable, SHA-256-checked sidecar (`results/v2/bank_mmap/<bank sha256>/`, 179 MB). For non-bank coordinates, when `results/v2/current_scalp_node_table.json` is present, evaluation reads three barycentric rows per electrode instead of factorizing the full FEM mesh (`forward_mode: scalp_node_table`), verifying `standard64` within `1e-8` (mismatched tables error out rather than silently falling back to FEM). Head tables are built by source reciprocity (4,352 source solves + 64-row node-load cross-check within `1e-9`), while nominal/scenario Ernie tables default to `--method node-loads`.

**Shared native reception fields.** Direct FEM coordinate evaluations also atomically publish verified reception matrices under `results/v2/reception_forward/shared_fields/` keyed by exact coordinates, inputs, code, runtime, and thread count.

## Research projects

Workspace projects (`<workspace>/projects/`) store immutable checksummed snapshots, Markdown notes, and comparison settings for the local user with no access keys (`GET /api/projects`). Deliveries build directly from those snapshots ([project formats](../contracts/project-formats.md)). To migrate projects, studies, and signal records from a legacy Node host's `<queue>/projects/`, run `eeglayoutlab workspace import-legacy`.

## Local operations and admission

*(Legacy Node host only; the local Python service uses `--cache-only` instead.)* The Node host adds request IDs, bounded private request logs, a loopback-only `/api/operations/status` probe, free-disk checks, and an optional Node RSS admission gate while keeping cache reads and cancellation available.

## Host checkout and scientific root

The **scientific root** holds `src/`, `scripts/`, `configs/`, installed model inputs, and `results/v2/` (resolved from `--root`, `EEG_REPOSITORY_ROOT`, the package checkout, or `$PREFIX/share/eeglayoutlab/root`; [design 0002](design/0002-installed-scientific-root.md)). The **workspace** holds your queue, annotations, studies, and projects.

Generated records keep fixed root-relative paths:
- `results/v2/{local_app,design_evaluation,electrode_editor,source_reception,source_reception_v2}_jobs/`
- `results/v2/reception_forward/`
- `results/web-service/` (legacy Node host only; untouched by Python)

`EEG_COMPUTE_PYTHON` overrides the compute interpreter; native services prefer `.runtime/simnibs-4.6.0/bin/python` when present.

## Compatibility and hosting

API JSON responses send `X-EEG-API-Version: 1` and return `{error, code}` on failures. The Python service binds to `127.0.0.1` and protects pages and APIs with a per-launch session cookie and CSRF token (an expired tab shows restart instructions). Hosted deployments stay on the frozen Node host (`node-host-freeze`) behind an HTTPS reverse proxy. [Access boundaries](security.md) · [Deployment](server-deployment.md) · [Queue behavior](anonymous-queue.md) · [Operations](web-operations.md)
