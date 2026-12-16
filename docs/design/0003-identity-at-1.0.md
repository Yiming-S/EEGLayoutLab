# 0003 — The identity change at 1.0

- **Status:** accepted on 2026-11-23 (the recommendations of sections 1–7 and the six decisions below); implemented in phase 4 (slices 3 to 14) and shipped as 0.4.0 (below). Version 0.3.0 changed identities ahead of it in four places ([addendum](#addendum-identity-changes-made-in-030))
- **Date:** 2026-11-23
- **Shipped as 0.4.0** (the maintainer's decision of 2026-12-13; [phase 4 plan](0001-phase-4-plan.md), slice 16, decision 1): 1.0 waits for the plugin API. Where this note says 1.0, the change it designs is that of 0.4.0, and 0.x means 0.3 and earlier; the text is left as it was decided. Source comments written in phase 4 use the same words. On 2026-12-16 ([plan 0007](0007-one-zero-plan.md), slice 6) those of `src/eeglayoutlab` outside the worker closures were changed to say 0.4.0, while the tests and the web app keep 1.0; six modules in a closure keep 1.0, since editing them would change cache keys (plan 0007, Q4): `adapters/data_files.py`, `core/simulation/source_reception.py` and `source_reception_v2.py`, `forward/reception_forward_provider.py`, `workflows/design_evaluation.py` and `workflows/electrode_editor.py`. So does `jobs/launch.py`, which starts the workers: an edit to it needs a capture of its own (plan 0007, rule 1). Where a comment still says 0.x, it means 0.3 and earlier.
- **Design:** [0001 — Local-first application with a Python service](0001-local-first-architecture.md), decisions 3, 7, 8 and 9, phase 4; [0002 — The scientific root of an installed application](0002-installed-scientific-root.md), option D

## Question

0001 keeps scientific cache keys unchanged until 1.0. It reserves the move of `compact_eeg` into `eeglayoutlab/core` for 1.0 as a deliberate identity change (decision 3), but leaves open whether to make the move (open question "Rename at 1.0"). It also stores results in a per-user cache directory (decision 7), which phase 2 postponed to 1.0 ([phase 2 plan](0001-phase-2-plan.md), U1). 0002 deferred one more part to 1.0: identities that do not depend on the layout of the files (its option D). This note designs that change as one change, so that 1.0 breaks cache reuse once and never again by accident.

## The identity today

A design-evaluation key is `sha256(JSON.stringify({request, identity}))`. The identity is:

```text
{ schema: "design-evaluation-cache/1",
  digests: { "<root-relative path>": "<sha256>", ... },   in a fixed order
  python:  "<interpreter string>",
  threads: 1,
  runtime: { ... } }                                       off macOS: python version, system, machine, numpy, scipy (every platform since 0.3.0)
```

The other identities (radius search, editor, reception v1 and v2, studies) follow the same pattern or contain this one. The [0002 inventory](0002-installed-scientific-root.md#what-r-holds-today) lists every input. Seven properties tie keys to one installation and one layout:

| # | Property | Effect |
| --- | --- | --- |
| P1 | Code enters by root-relative path (`src/compact_eeg/metrics.py`) in hand-kept lists (`project-paths.mjs`, `DATA_PRIOR_FILES`, the reception code map), or as every top-level file (radius) | Moving or renaming a file changes keys. A module missing from a list is not hashed. A new top-level file changes radius keys |
| P2 | Data enters by pointer file (`results/v2/current_*.json`), whose contents are paths used verbatim as digest keys | The same data at another path is a different identity |
| P3 | The runtime enters as rows only when the interpreter is exactly `R/.runtime/<name>/bin/python` (B5, B6). Otherwise it enters as the interpreter string and, off macOS, a five-field fingerprint (B9). 0002 adds environment rows for the installed form | Three rules for one question. The rows hash every `conda-meta` record, so an unrelated package update changes keys. On macOS outside a managed runtime nothing of the runtime enters, so a numpy or scipy update keeps the keys ([recipe draft](../../packaging/conda-forge/eeglayoutlab/README.md)) |
| P4 | Absolute paths enter as the interpreter path (`python`), V2's numerical-runtime digest and the workers' forward-cache keys | Two installations never share a key, even with identical code, data and runtime |
| P5 | Records live in `R/results/v2/*_jobs` (U1), and record paths are literal strings inside the E and V2 identities (B20) | Records cannot move without changing keys |
| P6 | Workers find R from their own file location | Code, data and records must be one tree (0002) |
| P7 | Hashes of JSON text, file bytes and plain strings are mixed under one map (B23) | Each kind needs its own helper to stay equal |

## Requirements

1. **Same numbers.** Every scientific number of 0.x and 1.0 is identical for the same request, code logic, data and runtime on the same platform.
2. **Keys change once, in planned ways only.** After 1.0 a key depends only on:
   - the normalized request;
   - the code that computes it;
   - the data it reads;
   - the numerical runtime;
   - the platform.

   It never depends on where these are installed.
3. **Nothing is missed.** A change to any file a calculation executes or reads changes its key, and a test enforces this.
4. **Old results stay readable** (decision 8). Nothing is rewritten.
5. **Extensions follow the same rules** (decision 9).

## Design

### 1. Code: by module, from the import closure

| Option | Rule | Assessment |
| --- | --- | --- |
| a | Hand-kept lists, as today, with module names instead of paths | Keeps P1's risk of a missing module |
| b | One digest over every file of `eeglayoutlab.core` and the worker modules | Never misses a module, but any change anywhere invalidates every cache, editor fixes included |
| c | Per workflow, the import closure within the project's packages, computed at build time and recorded in a generated manifest shipped with the package; a test fails when the recorded closure differs from the computed one | Fine-grained and complete; the guard of B11, made mechanical |
| d | Hashes from the installed distribution's `RECORD` or conda's `paths.json` instead of reading files | Absent or stale in checkouts and editable installs; can be edited. Not trusted for identity |

**Recommendation: c.**
- The code identity of a workflow is `{module name: sha256 of its bytes}`, sorted by module name. It covers every module of `eeglayoutlab` (including `eeglayoutlab.core`, the former `compact_eeg`) that the workflow's worker imports, directly or indirectly.
- Third-party modules belong to the runtime (section 3), not here.
- Reading the files at service start costs a few milliseconds; the digests are memoized per file size and modification time.
- **Extensions.** An extension enters as its distribution name and version plus its own module closure and its declared data files, under its entry-point name.

### 2. Data: by package content

| Option | Rule | Assessment |
| --- | --- | --- |
| a | File digests under package-relative paths | Exact, but repeats per request what the package manifest already states |
| b | `{package name: content_sha256}` for every package the calculation reads | The manifest's `content_sha256` already covers every file's path, size and SHA-256 |
| c | Package name and version | A version label can be reused for different bytes. Not an identity |

**Recommendation: b.**
- The data identity is `{"base": "<content_sha256>", "scalp-node-table": "…", "head-ixi002": "…"}`, listing only the packages the request uses.
- A scenario table is `scalp-node-table-<scenario>` and a head is `head-<id>`: the request field selects the package, and its content hash enters.
- The version label stays out, so republishing identical files under a new version keeps the keys.
- The service checks each installed package against its manifest once, keyed by device, inode, size and modification time of every file. It refuses a package that does not match, as `verify` does.
- Pointer files remain inside the packages. Their bytes are covered by the content hash, and they no longer supply digest keys (P2).

### 3. Runtime: by distribution, version and build

| Option | Rule | Assessment |
| --- | --- | --- |
| a | Every `conda-meta` record, as the managed-runtime rows hash today | Any unrelated update (`openssl`, `ca-certificates`) changes keys |
| b | The distributions the science code imports, with version and build string, plus the BLAS and OpenMP libraries and Python's version | Captures what can change numbers; independent of paths and unrelated packages |
| c | Digests of every compiled extension and shared library | Exact, but slow (hundreds of megabytes) and tied to how the files were installed |

**Recommendation: b.** It is one rule for a checkout, a managed runtime and a conda environment. It replaces B5, B6 and B9 and 0002's environment rows.
- The runtime identity is `{distribution: "version build"}` for numpy, scipy, numba, llvmlite, nibabel, cortech, matplotlib, threadpoolctl, `libblas` / `libopenblas` (or the MKL equivalents), `llvm-openmp` or `libgomp`, and Python.
- SimNIBS and MUMPS are added for the workflows that solve FEM.
- Builds come from `conda-meta` when the interpreter's prefix has it, else from the distribution metadata (`version` and the wheel tag).
- An editable or locally modified distribution (`direct_url.json` with `editable` or a local file URL) enters with the digests of its files instead.
- The thread count stays in the identity, because BLAS reductions depend on it.

### 4. Absolute paths leave the keys

After 1.0 no absolute path enters any key. The interpreter path is replaced by the runtime identity of section 3. V2's numerical-runtime digest and the forward-cache keys use the same runtime identity.

**Does the platform (`osx-arm64`, `linux-64`) enter the key?** Decided: yes (decision 1 below).
- Today the Mac and Linux give the same scores up to 3.5e-14 ([source installation](../source-installation.md#on-a-physical-machine-2026-11-23)).
- With the platform in the key, a cached result is reused only on the platform that computed it. The numbers then reproduce bit for bit, at the price of no reuse across platforms.
- Without it, a shared or published result is reused across platforms, and its numbers can differ in the last digits.
- In the key, because different numbers should never share a key.

With paths gone, a key computed on one installation is valid on another with the same code, data, runtime and platform. A result record can therefore be checked against a recomputation elsewhere, and shared result libraries become possible. Publishing such a library is a separate decision.

### 5. Records and caches

| Item | 0.x | 1.0 |
| --- | --- | --- |
| Records | `R/results/v2/<kind>_jobs/<key>/…` | `<data dir>/results/<kind>/<key>/…`, with the same files: `cache.json` (key, identity, result and its SHA-256), and `request.json` and `job.json` under each job id |
| Worker caches | `R/results/v2/reception_forward/…` | `<data dir>/cache/reception-forward/…`, keyed by the runtime identity |
| References between records (`provenance.file`, `design_result`) | Root-relative path and SHA-256 of the bytes | `{kind, key, sha256}` of the referenced record |
| Data | Composed into R | Read from the installed packages in `<data dir>/packages/…` directly; `compose` is no longer needed |

- **Location.** `<data dir>` is the user data directory of [data packages](../data-packages.md), not an operating-system cache directory. Users browse the library, and a radius search takes minutes to recompute. Removing the `results` directory still never removes workspace snapshots (decision 7).
- **Old records stay readable, without being rewritten.**
  - 1.0 reads 0.x records from a checkout's or environment's `results/v2/*_jobs` through a read-only legacy reader. The library lists them as 0.x results.
  - They can be opened, compared, exported and cited.
  - They are never cache hits for 1.0 requests, because their identity cannot be recomputed under the new rules without the old files.
- **Old results are found again by recomputation only.** An index from old keys to new keys would need the old code bytes, and the move changes every module's bytes (section 6), so no old result can be proven equal under the new identity.

### 6. Moving `compact_eeg` into `eeglayoutlab/core`

The move edits the imports of every module, so every code digest changes whatever the identity rules are. Doing the move separately from sections 1–5 would mean two identity changes. Under today's path rules it would also change every key a second time. **Recommendation: one change, in one release.** After it:
- the workers run as modules (`python -m eeglayoutlab.workers.<name>`);
- `scripts/` holds only maintainer tools;
- R stops existing as a concept for users: code is in `site-packages`, data in the store and records in the data directory;
- 0002's `share/eeglayoutlab/root` is no longer installed.

**Where the modules go (amendment of 2026-12-10 to decision 5).** As written on 2026-11-23, this document and decision 5 say "into `eeglayoutlab/core`". Amended: `compact_eeg` moves into the `eeglayoutlab` package in the same release as the identity change, the science into `eeglayoutlab/core` and the rest beside it; wherever this document says "into `eeglayoutlab/core`", that is what is meant. Since 0.3.0 the package keeps the science core apart from the use cases and from what reads and writes for it ([0001](0001-local-first-architecture.md), section 3, as amended on 2026-12-09 and 2026-12-10), and the modules of `compact_eeg` go by what they do:

| In `compact_eeg` | In `eeglayoutlab` at 1.0 |
| --- | --- |
| Metrics, scoring, noise models, `evaluation/`, `geometry/`, `search/`: numbers in, numbers out | `core/`, in its sub-packages by responsibility |
| `workflows/`: the use cases (design evaluation, radius and head searches, robustness, source reception, the electrode editor, data priors, EEG recordings) | `workflows/`, beside the use cases that are there now |
| What a use case reads from model data and from files | `forward/` for forward-field data and backends, `adapters/` for other formats |
| The worker scripts of `scripts/` | `workers/`, as above |

Which part of a module of `compact_eeg/workflows` is the use case and which is its reading is settled when that module moves, as it was for the fMRI prior and the electrode coordinates in 0.3.0; a module may first move whole into `workflows/`. Until 1.0 `compact_eeg.workflows` and `eeglayoutlab.workflows` are two packages: the first holds the use cases whose files are hashed into keys and stays where it is; the second holds use cases over code that is in no key.

The identity rules do not depend on the directory. A workflow's code identity is its worker's import closure by module name (section 1), whichever sub-package a module is in; "`eeglayoutlab.core`, the former `compact_eeg`" there reads as the modules of `eeglayoutlab` that were `compact_eeg`'s.

### 7. Migration, tests and release

- **Carried out** on 2026-12-13 by phase 4, slice 14 ([phase 4 plan](0001-phase-4-plan.md#slices-9-to-14--the-identity-of-10), "How slice 14 is done"): the schemas below (signal simulation's two kinds under names of their own, the native forward cache at `reception-exact-forward/3`), the formats at their next version, read in both versions, and the key-behaviour matrix (`tests/service/test_key_matrix.py`). The release is slice 16.
- **When.** In phase 4, after the Node host is removed: no Node parity is needed then, and the B1–B25 rules can be dropped. It comes before the plugin API is published, because extensions follow section 1. It is released as 1.0.
- **Schemas.** Every identity schema moves to `/2` (`design-evaluation-cache/2`, …). Result and record formats keep their own versions (decision 8); each one that embeds an identity or a record reference also moves to its next version.
- **Tests.**
  - *Same numbers.* The examples and a fixed request suite (evaluation, radius search, editor, reception v1, studies) run under the last 0.x and under 1.0 on both platforms. Every scientific number must be identical bit for bit on the same platform and runtime.
  - *Key behaviour.* A matrix test computes keys while varying one thing at a time. Keys must stay equal when only these vary:
    - the installation path;
    - checkout versus installed form;
    - an unrelated package in the environment;
    - a data package's version label.

    Keys must change for each of these:
    - one byte of any module in a workflow's closure;
    - one byte of a data file;
    - a numerical distribution's version or build;
    - the thread count;
    - the platform.
  - *Closure guard.* The generated module manifest equals the closure computed from the code.
- **What a user of 0.x sees.**
  - Workspaces open unchanged.
  - The library shows the earlier results as 0.x results.
  - The first request of each kind computes again.
  - Data packages stay installed, and their content hashes are their identities.
- **Release-note text (draft).**

  > 1.0 changes how calculations are identified. Keys no longer depend on where EEGLayoutLab is installed: they depend on the request, the code, the model data packages, the numerical libraries and the platform. Results computed with 0.x stay readable and are listed as 0.x results, but are not reused; each calculation runs again once. Scientific results are unchanged.

## Decisions

Confirmed on 2026-11-23:

1. **The platform enters keys** (section 4). Decided: yes.
2. **The runtime is identified by named distributions, versions and builds** (option 3b), not by every `conda-meta` record. Decided: yes.
3. **Records move to the user data directory** (`<data dir>/results`), not to an operating-system cache directory. Decided: yes.
4. **No reuse of 0.x results under 1.0;** they are readable only. Decided: yes.
5. **`compact_eeg` moves into `eeglayoutlab/core`** (0001's open question "Rename at 1.0"), **in the same release as the identity change**, in phase 4 (section 6). Decided: yes. Amended on 2026-12-10: into the `eeglayoutlab` package, the science into `eeglayoutlab/core` and the use cases, readers and workers beside it (section 6, "Where the modules go").
6. **A data package's version label stays out of keys** (section 2). Decided: yes.

## Addendum: identity changes made in 0.3.0

Optimization batch 3 (2026-12-01) changed identities in four places in 0.3.0, by the maintainer's decision, instead of waiting for 1.0. Each changed key values once; no identity schema or version string changed (every identity schema stays `/1`, and `/2` stays reserved for 1.0, section 7), and only a radius result's `provenance.algorithm_version` moved, to `strict-radius-local/8-work-budget`, with the work budget that replaced the 135 s deadline. The exact-construction fallback, later in 0.3.0, moved it to `strict-radius-local/9-exact-construction-fallback` and its final deadline check to `strict-radius-local/10-final-deadline-check`, each changing radius keys once more through the radius code identity, without changing any identity rule; a lookup still reads a request's successful, uncut record of `9-exact-construction-fallback`, else of `8-work-budget`, under the identity that differs only in the search module's digest (`jobs.radius.PREVIOUS_SEARCH`, read only, never written; a compatibility rule of 0.3.0 that 1.0 may drop). The input check of such a hit hashes the surface mask too, as for 3 and 10 (`jobs.integrity.MASK_CHECKED_VERSIONS`). The frozen Node host keeps the earlier rules; the Python tests compare with it under those rules and list the four departures in `tests/service/key_parity_support.NODE_DEPARTURES`:

1. **`runtime-on-macos`** (part of P3). The five-field fingerprint (`{machine, numpy, python, scipy, system}`, `fingerprint.runtime_identity`) enters on every platform, not only off macOS, so a numpy or SciPy update on macOS now changes keys. BLAS and OpenMP still enter only through a managed runtime's rows.
2. **`radius-code-closure`** (part of P1). A radius search's code identity is `jobs.radius.CODE_FILES` and the 16 modules its worker imports (`jobs.identity.RADIUS_WORKER_CODE`) instead of every top-level `src/compact_eeg/*.py`, so a new top-level module no longer changes radius keys; a data prior adds `RADIUS_PRIOR_CODE`, a head search `HEAD_SEARCH_WORKFLOW` (without `workflows/paths.py`, with `forward_pilot.py`) and a personal head `PERSONAL_HEAD_SEARCH_WORKFLOW`. Later in 0.3.0 (2026-12-09) the search's domain, scoring rules and request-to-result workflow left the search module, and the list gained `geometry/__init__.py`, `geometry/radius_domain.py`, `scoring.py`, `workflows/__init__.py` and `workflows/radius_search.py` (21 modules), and then the search itself moved to `search/__init__.py` and `search/local_radius.py` (23 modules; `local_radius_compute.py` keeps the request rules, and its digest names a search version only for 8 to 11, which had the whole search in it: a later version that is to stay readable is named by the digest of `search/local_radius.py`); `jobs.radius.PREVIOUS_SEARCH` leaves them out of a previous version's identity (`added_code`, each pinned to its digest in the tree), so its records are still read.
3. **`design-worker-code`** (part of P1). `DESIGN_WORKFLOW` adds the four modules the design worker imported without hashing them: `src/compact_eeg/__init__.py`, `protocol.py`, `artifacts.py` and `forward_pilot.py`. Later in 0.3.0 (2026-12-09) the fixed-estimator and mismatch evaluations moved, unchanged, from `workflows/design_evaluation.py` to `src/compact_eeg/evaluation/lmmse.py`, and the list gained `evaluation/__init__.py` and `evaluation/lmmse.py`; design-evaluation keys, and the `E`, `V2` and `St` keys built on them, changed once more.
4. **`editor-parent-digest`** (not one of P1–P7). An edit's `parent_digest` covers the parent's layout (`jobs.editor_records.parent_layout_digest`) instead of its whole library record, so a parent's status and display members no longer enter `E` keys.

`tests/test_code_closure.py` is a first form of section 1's closure guard: it checks the hand-kept path lists against what each worker imports (read statically and by importing it in a subprocess), not a generated module manifest, and it does not cover the reception workers yet.

These changes leave the plan of this note unchanged, and 1.0 still changes every key once more. What remains for 1.0:

- **Section 1 (c).** Code by module name, from a generated closure manifest, for every workflow including reception; code still enters by root-relative path in hand-kept lists (P1).
- **Section 2.** Data by package content instead of pointer files (P2).
- **Section 3.** The runtime by named distributions, versions and builds, BLAS and OpenMP included, replacing the managed-runtime rows and the five-field fingerprint (P3).
- **Section 4.** No absolute path in any key, and the platform in keys (P4).
- **Section 5.** Records and worker caches in the user data directory, and references between records by `{kind, key, sha256}` (P5).
- **Section 6.** The move of `compact_eeg` into `eeglayoutlab/core`, with workers run as modules (P6).
- **Section 7.** The `/2` identity schemas, the key-behaviour test matrix and the release; one hashing rule per kind of input (P7).
