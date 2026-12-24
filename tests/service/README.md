# Service tests

Tests of the Python service (`src/eeglayoutlab/jobs`, `src/eeglayoutlab/server`) for phase 2 of
[design 0001](../../docs/design/0001-local-first-architecture.md). The directory is a package, so its module names
cannot collide with the top-level tests.

**The Node host is no longer in the repository** (slice 2 of [the phase 4 plan](../../docs/design/0001-phase-4-plan.md),
2026-12-10; the tag `node-host-freeze` keeps it). The sections below were written while it was here and describe
each comparison as it was made, by a driver of `tests/service/parity` run under `node`. Read them as the record of
what was compared:

- What the host answered is now read from recordings ([Recordings of the Node host](#recordings-of-the-node-host)).
  Where a section says that Node runs or that a driver is run, the recorded answer of that run is used. The drivers
  that loaded the host are gone; `parity/fs.mjs` and `parity/static_requests.mjs`, which load nothing of it, still run.
- The comparisons of keys, identity texts and admission texts with the host, and the comparisons on a real
  installation, could not be recorded (a key of 0.x holds the absolute paths of its session) and are removed. What
  their tests said about the Python service alone is kept: the tests of `test_key_parity.py` that reach every branch
  of the identity code, the step lists of the route tests, the read-back of a real installation. The plan lists
  each.
- The tests that compare with recorded answers still run under Node's identity rules (`NODE_COMPARISONS` of
  `tests/conftest.py`).

## Key parity

The first phase 2 exit criterion is that, on the same installation, Python request keys equal Node request keys.
`test_key_parity.py` checks it for the design-evaluation identity:

- `parity/identity.mjs` is the Node reference. For each case `{id, root, python?, env?, direct?, request}` it sets
  or deletes `EEG_COMPUTE_PYTHON`, builds Node's own `LocalComputeQueue` and `DesignEvaluationService` on that root
  (a fresh pair per case, with a scratch queue directory that is never created) and records the configured root
  and interpreters, the identity and admission texts and the key, or the error. `direct` calls
  `scientificContext` with a given interpreter string instead, to reach the exact-string rule of the
  managed-runtime rows. Usage: `node tests/service/parity/identity.mjs <spec.json> <out.json>`.
- `key_parity_support.py` builds the synthetic roots (`design_root`, a port of `designContextRoot` in
  `webapp/scripts/helpers/robustness-fixture.mjs`): the nominal scalp-node table, conductivity scenarios, head
  packages, fake SimNIBS and Linux table runtimes, raw pointer strings, a symlinked root, roots whose real path
  Node resolves in a particular way (a link target with `..` after a link, a root or link target spelled in
  another letter case or Unicode normalization, a file name that is not UTF-8), pointer bytes that are not UTF-8
  and a lone surrogate in a path, dist-info names with line terminators, and failure roots. It crosses
  them with interpreter configurations and requests (each option alone and combined, `{}`, requests the
  normalizer would refuse, and, on the base and full roots, every accepted design variant of the schema parity
  corpus), runs the driver once per session and computes the same cases with `eeglayoutlab.jobs`.
- Results must be equal. Failures compare by Node's code where the error has one (system errors, whose messages
  carry absolute paths, and `ERR_INVALID_ARG_TYPE` / `ERR_INVALID_ARG_VALUE`), by name for a `SyntaxError` (V8's
  messages are not reproduced), and otherwise by Node's message.
- Most failure roots break one thing: a missing, escaping or unreadable input, each identity check, an optional
  pointer that is a directory or cut short, a pointer with a BOM, pointer values Node's code trips over or skips
  (falsy ones). Node hashes the inputs concurrently, so which error wins between two breaks can depend on
  timing. The driver runs Node with one thread-pool worker (`UV_THREADPOOL_SIZE=1`), which runs the file requests
  strictly in order: argument errors before any I/O, then real paths, opens and reads, each stage over every
  input in list order, then the identity checks one after another. The two-break roots pin that order, and
  `InputIntegrity.digest_all` reproduces it. With the default pool of 4, failures in different stages can come
  out either way (about 1-3% of runs for an unreadable file against a directory).
- `test_nodefs.py` compares `nodefs.realpath_sync`, `nodefs.realpath`, `nodefs.readdir` and `nodefs.read_file`
  with Node's `fs.realpathSync`, `fs.promises.realpath`, `readdir` and `readFile` (`parity/fs.mjs`) on a tree of
  links, loops and misspelled paths, failures by code and by message (`records.node_message`: the syscall, and the
  path as the system received it, a lone surrogate as U+FFFD). On macOS the two real paths differ: the first keeps
  the spelling it is given, the second returns the on-disk case and normalization.

Node's identities have no `runtime` member on macOS and carry the interpreter fingerprint elsewhere, so a Linux
run (CI) covers that branch of the comparison. Since optimization batch 3 Python's identities carry the
fingerprint on every platform, and Python departs from the frozen Node host in ten identity rules
(`key_parity_support.NODE_DEPARTURES`): the four of batch 3 (`runtime-on-macos`, `radius-code-closure`,
`design-worker-code` and `editor-parent-digest`) and six of phase 4. They are:

- where a worker is (`workers-as-modules`: a module of `eeglayoutlab.workers` started with `python -m`, where Node
  starts and hashes `R/scripts/<name>.py`);
- how an identity names its code (`code-as-closure`: one member `code`, `{module name: sha256}` over the import
  closure of the worker that computes, where Node's identities hold code files from hand-kept lists among their rows);
- its data (`data-as-packages`: one member `data`, `{package name: content_sha256}`, where Node hashes each data file
  as a row);
- its runtime (`runtime-by-distribution`: one member `runtime`, `{platform, distributions}`, and no absolute path,
  where Node holds the interpreter string, a managed runtime's rows and a fingerprint);
- where records are (`records-in-the-data-directory`: `<data dir>/results/<kind>/<key>/`, one record naming another
  by `{kind, key, sha256}`, where Node keeps `R/results/v2/<kind>_jobs` and names records by path);
- the identities of 1.0 (`identities-at-1.0`, slice 14: the version in the member `schema`, at 1.0's version, and
  none of the members the rules above emptied, where Node's identities keep `NODE_IDENTITY_VERSIONS`, a member
  `version` for the radius search and signal simulation, `digests`, and the runtime inspector's digest in v2).

The service keeps none of Node's lists, versions or shapes: they are the `NODE_*` constants and functions of
`key_parity_support.py`, with the frozen lists of the fixtures recorded before batch 3 (`RECORDED_*`). Every test
that compares with Node runs under Node's rules: `tests/conftest.py` gives the tests named in `NODE_COMPARISONS` the
`node_identity_rules` fixture (`key_parity_support.frozen_node_rules`, which rebinds `runtime_identity`,
`code_identity`, `radius_identity` and `parent_layout_digest` to Node's, `node_runtime_identity`,
`node_code_identity` and `node_radius_identity` among them, puts `NodeCodeRules` in place of
`jobs.identity.CODE_RULES`, so that Node's files sit among the rows and no identity has a `code` member, puts Node's
rules of data, runtime and places in place of `DATA_RULES`, `RUNTIME_RULES` and the `LAYOUT` of `jobs.records` and
`adapters.resources`, puts back Node's identity versions and its shape of the reception identities
(`node_v1_identity`, `node_v2_identity`), and rebinds the workers' files and a bundle's entry points to the host's
scripts, `NODE_WORKERS`; `jobs.launch` then starts those files as scripts), except the Python-only tests of
`PYTHON_RULES`. The formats that 1.0 moved to their next version (slice 14) are no identity rule and so no departure:
inside `frozen_node_rules` the service writes and reads 0.x's version of each, as the host did (`versions_of_0x`,
over the list `NODE_FORMAT_VERSIONS`), and a test that keeps a file of 0.x enters `versions_of_0x` alone. Since
slice 14 the comparisons of a study's and an annotation's files with the host's are in `NODE_COMPARISONS` too.
`under_node_rules` wraps a single call, and `node_rules_in_force()` tells a support module which tree to build: under
the service's rules a synthetic root gets the manifest and a stand-in for every module of every closure
(`worker_files.code_tree`). Python's own rules are pinned by
`test_python_identities_depart_from_node_in_the_batch_3_rules` and
`test_code_identity_covers_the_radius_worker_modules_only` (`test_key_parity.py`),
`test_cache_keys_carry_the_interpreter_identity_on_every_platform` (`test_fingerprint.py`) and the editor tests
below; `test_the_node_comparison_lists_name_existing_tests` fails when a listed test is renamed.

The keys of 1.0 have a test of their own, `test_key_matrix.py` (design 0003, section 7; phase 4, slice 14). For nine
kinds (the design, the editor, the personal head, the radius, head and joint searches, signal simulation v1 and v2,
and the native forward cache) it forms two identities under the service's rules while one thing varies and compares
them whole: equal for the installation path, a checkout against the installed form, an unrelated distribution and a
data package's version label; different only in the member that names the change for one byte of a closure module,
of a declared resource or of a data package's file, a numerical distribution's version or build, the thread count
(another count in the worker's code) and the platform. Five cells of v1, which has no runtime member and declares no
resource, are skipped with their reason. `test_the_label_names_the_count` holds each identity's `threads` equal to the
count its worker's code sets.

Without Node or Pydantic the parity tests skip, so the native runtime suite runs unchanged; with
`EEG_REQUIRE_SCHEMA_PARITY=1`, as in CI, they must run. The other modules (`test_runtime_config.py`,
`test_fingerprint.py`, `test_design_identity.py`, `test_guards.py`, the rest of `test_nodefs.py`) need neither;
`test_fingerprint.py` also compares fake interpreters (a non-zero exit, more than 1 MiB of output, output on
stderr after the probe line, a file without a `#!` line) with Node's own `python-fingerprint.mjs` when Node is
available, and on Linux a bare name searched on PATH as glibc's `execvp` does (entries it cannot execute are
skipped, an empty entry is the working directory).

### On a real installation

With `EEG_KEY_PARITY_ROOT` set to a checkout that has `results/v2` and `.runtime`, the real-root tests (marked
`data_bundle`) also run:

```sh
EEG_KEY_PARITY_ROOT=/path/to/EEGLayoutLab python -m pytest tests/service -m data_bundle -q
```

In `test_key_parity.py` they are:

- the same comparison on that root with its real runtime, for several interpreter configurations, sharing one
  queue per configuration (hashing every input again for each case is slow), for the design and the radius
  identity;
- every stored cache under `results/v2/*_jobs` re-derives `result_sha256` and round-trips byte for byte through
  `jsjson`; every design and editor cache, and every batch `request.json` with an identity, re-derives its key;
- the electrode editor's context for every parent it offers and every stored editor request (see "Electrode
  editor" below);
- the context of every stored reception cache's request, its original download and its finish time; with the
  `native_runtime` marker also v2's context on the real runtime, whose inspector both hosts run (see "Signal
  reception" below).

The library modules add theirs (next section). All of them read the root only; Node runs with a scratch queue
directory that is never created. The stored-record check needs neither Node nor Pydantic.

The live comparison with a legacy Node host (tier C, `webapp/scripts/check-key-parity-live.mjs` and its offline
test `check-key-parity.mjs`) was retired in phase 4, slice 14: every key of 1.0 departs from the host's, so
there is nothing left to compare live. Its rule for the layouts Node does not take is kept here as
`library_support.spacing_row` and `k_row`.

## Service host

The HTTP service of slice 2 is tested in process with known tokens. `service_support.py` holds the helpers:

- `synthetic_root` (with or without the radius worker and its bank, which health reports as `available`) and
  `static_export` (a small export laid out as `npm run build` writes it, with sidecars, a dot directory and links
  out of it);
- `make_app`, and `loopback_client`, a `TestClient` at `http://127.0.0.1:<port>` that has already exchanged the
  launch token at `/open`, so its jar holds the session cookie (`csrf=True` also sends the CSRF token);
- `asgi_request`, one request passed to the application as uvicorn passes it, with the request target exactly as
  written (HTTP clients normalize `..` and percent-encoding) and a chosen peer, `Host` and cookie.

The modules:

- `test_access.py`: the loopback guard on every path, `/open` and the session cookie (also from the launcher's
  page, a cross-site navigation), the CSRF token on writes with each route family's Node message, Node's 404
  messages per prefix, the body limits per task kind and the generic 500; and, with Node, that
  `scripts/helpers/service-session.mjs` sends the launch token to 127.0.0.1 only. It holds the slice's ports in the
  Node test map.
- `test_health.py`: the four health routes. `parity/health.mjs` serves Node's real `createLocalComputeService` on
  the same synthetic root, with a scratch queue directory, and records each kind's status, five headers and body;
  Python must match byte for byte except for the token value, with the worker present and absent. Usage:
  `node tests/service/parity/health.mjs <root> <queueDirectory> <out.json>`.
- `test_static.py`: page routes, the 404 page, content types and cache headers, conditional and range requests,
  `HEAD`, 405, and the paths never served (traversal, encoded separators, dot files, links out of the export,
  `.br`/`.gz` sidecars, other spellings of a name). `parity/static_requests.mjs` sends the same conditional and
  range requests, as raw HTTP, to a `node:http` server that evaluates them with vinext's own functions (the Node
  host's static files), and parses the same HTTP dates; given Python's ETag, Python must answer each with the same
  status and range (the tag itself is strong here and weak in vinext: design 0001, slice 2, known differences).
  Usage: `node tests/service/parity/static_requests.mjs <cases.json> <out.json>`. The last test reads the real
  `webapp/dist/client` when `npm run build` has written it.
- `test_workspace.py`: the marker, the lock, `runtime.json`, the open page and instance reuse; a state directory
  that is a link, another user's, or holds links; and `eeglayoutlab serve` in a subprocess over a real socket: a
  second `serve` opens the running instance, SIGTERM or SIGINT removes the runtime file at once (so a second
  `serve` during the shutdown starts anew; a stop right after the file is written leaves none), a `BROWSER`
  command that does not return gets the open page while the service answers, and the flags of slice 4:
  `--cache-only` reports maintenance, `--clear-interrupted` releases an unconfirmed spawn, a corrupt
  `queue.json` makes `serve` exit 1 and is kept, Ctrl+C pressed twice during a radius job still stops its
  worker and writes its records, a stop before the compute services exist dispatches nothing, and a failed last
  write of the queue makes `serve` exit 1.

Without FastAPI, Uvicorn or httpx the tests that need them skip, unless `EEG_REQUIRE_SCHEMA_PARITY=1`; the health
and static parity also need Node, and the static parity `webapp/node_modules` (`npm ci`).

## Library and catalogs

The read-only library of slice 3 (`eeglayoutlab.jobs`: `records`, `radius`, `library`, `annotations`,
`design_result`, `reception_records`, `bundle`, `editor_records`, `design_heads`; the routes in
`server/routes/library.py`) must give Node's bytes on the same root. Every Node reference runs Node's own classes
with one thread-pool worker and a queue directory that is only resolved, never created.

- `test_radius_search.py`: `schemas.radius_search.normalize_request` gives Node's canonical text or Node's exact
  message for every variant of the `radius-search` corpus (`tests/schema_parity/formats/radius-search.mjs`), and
  the variants reach all 15 messages. Acceptance and canonical bytes through the registry and the
  `/api/normalize/radius-search` route are in the schema parity tests.
- `test_radius.py`: the worker-result validator (check-local-compute.mjs:61, and 33 cases against Node's
  `validateWorkerResult` message by message), `code_identity` (since phase 4, slice 5 the radius worker's import
  closure by module name, raw reads that follow links: B8; a root without a manifest is refused; Node's script,
  configuration, pointers and every top-level `src/compact_eeg/*.py` is `key_parity_support.node_code_identity`),
  `radius_identity` (`{schema: 'local-radius-queue/2', code, data, threads, runtime?}` since slice 14, with no
  `inputs`: the atlas of a data prior is a resource in `code`) and `RadiusCache.read_cache`; its run path is
  in the next section.
- `test_key_parity.py`: the radius identity. `parity/library.mjs` in its `identities` mode builds a fresh
  `LocalComputeQueue` per case and records `identityFor`. The `radius-*` roots of `key_parity_support.py` (managed
  runtimes, a linked root, and one break each: a code file linked out of the root, a directory, a dangling or
  unreadable code file, no `src/compact_eeg`, no worker, no data-prior module) are crossed with interpreter
  settings and requests, and the base root takes every canonical request of the `radius-search` corpus. Also the
  port of check-project-structure.mjs:30.
- `test_library.py`: `Library.list()` and `get(id)` against Node's `queue.library`. `library_support.py` builds
  the roots (every radius cache case, current and historical strict-area reports, saved coordinate evaluations
  under each evaluation condition, annotations; a linked root, a linked code file, a bare root, roots that break
  the offline datasets) and holds the inline Node driver `LIBRARY_DRIVER`. The list compares as a set of record
  texts plus the `finished_at` order, the rest as text; every record directory is read with `get`. It ports
  check-local-data-library.mjs; the lookup and submit halves of :83, :102 and :144 run on `RadiusJobs` with a
  spawn that fails the test, and the lookup endpoint of :121 is in `test_compute_routes.py`.
- `test_bundle.py`: `experiment_bundle` and `describe_search` against Node's `experimentBundle`.
  `bundle_support.py` builds the roots and stand-in interpreters for the frozen-bank export subprocess (arguments,
  environment, stream kinds, output at and over 1 MiB, invalid UTF-8, exits, signals) and holds `BUNDLE_DRIVER`;
  children whose exit status decides at the timeout or that pass the buffer (writing after SIGTERM, blocked
  writing, a process they started reading stdin after their exit) are compared with Node's promisified
  `execFile`, and saved evaluations that spell a zero as `-0` with Node's bundle. It ports check-coordinate-bundles.mjs and the bundle
  tests of check-source-upgrade.mjs.
- `test_library_messages.py`: Node's messages and orders the library reproduces, against Node (inline
  `MESSAGES_DRIVER`): `normalizeDesignRequest`'s refusals over the design-evaluation corpus and requests that
  reach each check, `util.inspect` and the NUL-path message, the `Received` part of `ERR_INVALID_ARG_TYPE`, every
  comparison of V8's `Array.prototype.sort` (`compat/jssort`), Object.prototype members as family names and `idFor`
  of lone surrogates; then end to end through `LIBRARY_DRIVER` on roots with refused stored requests, broken
  strict-area pointers, these identifiers, and `finished_at` values that are not strings at several positions of
  lists of 3 to 12 records. Where Node releases differ, `library_support.node_generation` measures the running
  Node (V8's short-array limit: 7 on Node 26, which the service follows, 2 on Node 24; the `Received` text before
  and after nodejs/node#65607): Python sorts with that Node's limit in the comparisons (`sorting_as_node`), a
  Node before the hardened text is compared with its own text, and the lists of 3 to 7 records check Node 26's
  order without Node. The comparisons assume a Node locale whose collation orders the compared labels as UTF-16
  code units do (no `LANG`, or `en_US`).
- `test_catalogs.py` and `test_heads.py`: the editor's records and parents, the reception layouts and the head
  packages, against Node's services (inline `CATALOG_DRIVER` and `HEADS_DRIVER`; the editor sort roots include
  rows that Node 26 sorts and Node 24 does not, compared with Python sorting at the running Node's limit);
  `test_heads.py` ports check-design-decision.mjs:516. The catalog driver also gives the library list, which the
  layouts begin with.
- `test_library_parity.py`: both levels through `parity/library.mjs` (its header documents the spec): the library,
  every bundle and the four catalogs in its `roots` mode, and the HTTP routes against Node's composed
  `createLocalComputeService` (the middleware the Node host runs, its session pinned to one owner) on an ephemeral
  port. Node's `visibility` and `library_scope` members are taken out of its bodies and its `redactPayload` is
  applied to Python's. The list, the parents and the layouts compare their records as a set plus the
  `finished_at` order (Node sorts with `localeCompare`, whose collation follows the locale), and the list's
  annotations as the pinned owner's among Python's; the differences that remain by design (the visibility route,
  other owners' annotations read by id) are asserted as such. The composed service writes its state under a
  scratch `serviceDirectory`. Usage:
  `node tests/service/parity/library.mjs <spec.json> <out.json>`.
- Plan 0005, decision K2, in both modules: layouts of 8 to 63 electrodes are Python's alone. Node lists the K
  searches in its library but leaves them out of the editor's parents and the reception layouts, and does not load
  the coordinate evaluations of 8 to 63 points: its library leaves out their rows (and its dataset count with
  them), answers their record and bundle 404, and its library and reception layouts warn about each such record
  (one of `library_support.K_DESIGN_REFUSALS`; once per record in the layouts after the library's warnings, at most
  once per message in the deduplicated library list). The comparisons check that Node lacks the K rows and that its
  extra warnings are these refusals, one per K design record that Python reads (`k_design_records`), then compare
  the rest as above (`k_rows_view`, `k_library_view`, `k_layouts_view`; `k_http_view` for the routes). The
  `k-layouts` root of each module (the base root with the K searches of `test_editor_k.py` and the K evaluations of
  `test_reception_k.py`) reaches each departure (`test_catalog_parity_covers_each_outcome`,
  `test_the_k_root_reaches_each_k2_departure`).
- `test_library_routes.py`: what the comparison cannot show: member order, annotation queries, Node's catch block,
  lazy construction, `EEG_COMPUTE_PYTHON`, concurrent requests, nothing written, and the HTTP half of
  check-coordinate-bundles.mjs:80.
- `test_library_memo.py`: the memos of a long-lived library give a fresh read's bytes: the strict-area report parsed
  once per digest (each caller gets its own reference points; a changed report is parsed again, a mismatch fails
  every record), a radius record and an evaluation without a row read again only when its file's full stamp
  changes, including a same-size rewrite under a restored mtime and a `chmod`.
- `test_library_targeted.py`: `get(id)` refreshes only what that id depends on (offline datasets, both listings,
  the identity, removals, then the steps of the id and of every listed key without a row; a cold library and an id
  in two datasets take the full refresh). On eleven roots its bytes, or its exception and message, equal those of
  `refresh()` then `get(refresh=False)` for every id, and the later `list()`, its order and its warnings are
  unchanged, tied records included; a root changed step by step (new files, same-size rewrites, `chmod 0`, input and
  code changes, removals, collisions) gives the same bytes in a targeted, a full-refresh and a get-only library. The
  reception layouts keep unchanged rows and repeat every warning; the editor's parents read no unchanged radius
  record.
- `test_library_warm_up.py`: `eeglayoutlab serve` lists the library once in a daemon thread at start
  (`ServiceConfig.warm_library`); startup and shutdown do not wait for it, a failure says nothing until a request
  reports it, an application built without the flag never warms up, and the `serve` subprocess starts the thread.

With `EEG_KEY_PARITY_ROOT` the `data_bundle` tests of these modules run the ports of the Node data tests and
compare that installation with Node: the list and every record (the 342 offline radius, 30 strict-area and 30
historical-area records, every cache row and every saved evaluation: the parent-digest inputs, B13), the bundle of
every record (the frozen-bank coordinates exported with the installation's own interpreter; about 3 minutes), the
catalogs, and the routes for every record and a sample of bundles (of Node's records). The K2 departures above apply
there too: on an installation holding layouts of 8 to 63 electrodes, their rows, records and warnings are checked as
Python's alone.

## Job engine, queue and radius jobs

Slice 4 writes: the worker transport and the execution slot, the record writes, the radius run path, the workspace
queue and the job routes. Everything that computes or writes runs on synthetic roots in `tmp_path` with stand-in
workers; the Node references write only under their case roots and scratch directories.

- `test_worker.py` (`jobs.worker`, `jobs.slot`): check-worker-lifecycle.mjs, whose fake children (`FakeChild`)
  drive the worker through its `spawn` hook, and the transport half of check-local-compute.mjs:97, :106 and :111 on
  `Runner`, a stand-in queue that holds the permit as `LocalComputeQueue` does. Then spawn errors, the stdin
  encoding, callbacks that raise, the hard bound on a run whose output or group outlives its leader, and the
  installation lock (its place beside the record trees, a holder in another process, the probe that takes nothing,
  the descriptor open for writing, the descriptor closed when the check after its `flock` fails, the lock during a
  run, links and directories out of the root, refused with `createBatch`'s message, and the root resolved with
  `realpath(3)` as `create_batch` resolves it: a link spelling the root in another case or normalization, and a
  dangling link).
  `parity/worker.mjs` runs Node's own `startPythonWorker` on 169 scripted fake children (89 written out, among
  them every cut of a 35-byte sample of valid and invalid UTF-8 through both decoders, and 80 seeded random UTF-8
  splits) and on 23 real processes (exit codes, signals, the output bound, the timeout's SIGKILL, a surviving
  descendant, stdin modes, spawn errors, a script without a `#!` line, PATH search, invalid UTF-8); every callback
  and close is compared as JSON text. Usage:
  `node tests/service/parity/worker.mjs <spec.json> <out.json>` (its header documents the spec).
- `test_storage.py` (`jobs.records`, the write side): check-runtime-storage.mjs:35 and :56, the record-store half
  of check-service-storage.mjs:12, and `publish_cache` (B16): a valid cache is never replaced, threads and
  processes racing for one key publish once, errors leave the cache as it was, a crash leaves only a `*.tmp` that
  readers ignore. `parity/records.mjs` runs Node's `RecordStore` and `atomicJson` with its `fs/promises` calls
  recorded (replaced through `syncBuiltinESMExports` before `records.mjs` is imported), on 18 cases built once per
  side; values, error messages, call traces and resulting trees (names, types, modes, link counts, link targets,
  bytes) must be equal. Usage: `node tests/service/parity/records.mjs <spec.json> <out.json>`; its ops are
  `createBatch`, `write`, `atomicJson`, `publish`, `read`, `keys`, `path` and `directory`, with `$number`
  stand-ins and `cycle` for circular values.
- `test_radius.py`, the run path (`RadiusJobs`): check-local-compute.mjs:72 (one child, the shell off, two BLAS
  threads), :86, :97, :106 and :111, driven through `radius_support.FakeChild` as Node drives its fake children;
  the permit and installation lock held until the records are written, another workspace computing, a paused slot
  and a broken lock, a cancel during the spawn, a cancelled caller, a cache published first by another workspace,
  `aclose`, the job map's bound, a real worker process, and the timeout case of the parity under a loop stalled for
  less than its timer.
  `parity/radius_run.mjs` runs Node's `LocalComputeQueue` with an injected `spawnProcess`, a pinned `Date` and
  pinned job ids on 13 cases (completed, no layout, worker failure, spawn throw, invalid result, timeout, cancel,
  stdin error, output limit, dispose and restart, store failure, normalized requests, code-root provenance); the
  `request.json`, `job.json` and `cache.json` bytes, the job states and the child's spawn arguments must be equal.
  Usage:
  `node tests/service/parity/radius_run.mjs <spec.json> <out.json>`. With `EEG_KEY_PARITY_ROOT`,
  check-lab-workflow.mjs:25 reads that installation's strict-area records (no lookup, no submit).
- `test_queue.py` (`jobs.queue`, `jobs.kinds`): with the stub adapters of check-community-queue.mjs:11-38
  (`queue_support.Stubs`), the scheduler tests of check-community-queue.mjs, the queue tests of
  check-abuse-limits.mjs and check-queue-maintenance.mjs (without the maintenance flag), check-reconciliation.mjs as
  startup recovery, check-cross-region-contract.mjs:124 and check-product-operations-integration.mjs:131. Then
  crash consistency of `queue.json`, its incremental writes (only a receipt whose pickle bytes are new is stringified
  again: random in-place changes compared byte for byte with a full stringify, V8's errors for circles and refused
  values, values that `marshal` or `json.dumps` would confuse), corrupt files kept byte for byte, a failed last write at `dispose` kept for
  the service, a launch the stop refuses before that write (still queued, no unconfirmed spawn), the boot id and
  `clear_interrupted` (for an unconfirmed spawn and for a recorded worker pid; a clock set forward is no reboot),
  process-group liveness, the installation lock held by another workspace before the task
  is prepared or taken while it is prepared (the task stays queued, nothing is written), a record tree out of the
  root (Node's message, after the key check; a restart is not blocked), a hit's stored `finished_at` that is not a
  string, finalization from the completion callback, retention, `cache_only`, the statuses of
  `task-client.ts`, and the local-compute adapter over `RadiusJobs`. `parity/queue_views.mjs` runs Node's
  `CommunityQueue` with the same stubs on 9 scenarios; views, statistics and the maintenance status must be equal
  once `owners`, `networks` and `online_visitors` are removed and identifiers numbered in order of appearance.
  Usage: `node tests/service/parity/queue_views.mjs <spec.json> <out.json>`.
- `test_compute_routes.py` (`server/routes/compute.py`, `community.py`, the lifespan): the application with its
  lifespan over HTTP on a root whose worker is `compute_support.FAKE_WORKER`, a stand-in for
  the radius worker (`jobs.radius.WORKER_SCRIPT`) that plays the plan step of each request (`compute_support.serving` starts
  it on a workspace). Submit and poll, the stored receipt, joins and cancels, failure messages, the lookup endpoint
  (check-local-data-library.mjs:121), the services sharing one store and one slot (check-service-storage.mjs:12),
  two workspaces of one root computing one at a time (the waiting one writes nothing), `ComputeHost.stop_soon`
  (serve's first signal) stopping the worker while the service still answers, and before the services exist
  stopping them once built (a queued task stays queued), `--cache-only`, the 429 bound, a
  restart through a second application, an unconfirmed spawn and its log hint, Node's body, JSON, CSRF and query
  rules, and a corrupt queue file. `parity/compute_routes.mjs` serves Node's composed
  `createLocalComputeService` (its scheduler's state in a scratch directory) on the same root with the same fake
  worker; the 37 steps of `compute_support.STEPS` must give the same statuses, content types and bodies (ids,
  times and the token masked, Node's `online_visitors` dropped) and the same record tree under
  `R/results/v2/local_app_jobs`; on a root whose `results` is a link out of it, 4 steps give Node's refusal, and on
  one whose `results` link spells the root in upper case, Node's result. Usage:
  `node tests/service/parity/compute_routes.mjs <spec.json> <out.json>`.

The Node references need Node; the run path, the queue's adapter tests and the routes also need Pydantic (and the
routes FastAPI and httpx). Without them those tests skip, unless `EEG_REQUIRE_SCHEMA_PARITY=1`. The process tests
(groups, signals, the lock) are written for macOS and Linux, and they wait on events with generous bounds so that
they hold under load.

## Coordinate evaluation and electrode names

Slice 5 adds the coordinate evaluation's run path (`jobs.design`), the write side of the electrode-name annotations
(`jobs.annotations`), the design adapter (`jobs.kinds.DesignAdapter`) and its routes. As in slice 4, everything that
computes or writes runs on synthetic roots in `tmp_path`, and the Node references write only under their case roots
and scratch directories.

- `test_design.py` (`DesignJobs`):
  - Ports: check-design-decision.mjs:201 and :330 and check-design-robustness.mjs:35 (all eight corruptions) on
    the result validator. :265, :288 and :303 are driven through `radius_support.FakeChild` with that file's context
    stub (`design_support.Fixture`).
  - Then what Python adds:
    - the permit and the installation lock held until the records are written;
    - another workspace computing, a paused slot, a broken lock and a failed context;
    - a pause or a failed write while the batch is created;
    - a cancel during the spawn, the wall-clock limit and a cancelled caller;
    - a valid cache published first by another workspace (B16), and `aclose`;
    - the finish time a restart takes from `cache.json` (`stored_finish`) only after the record checks of Node's
      reconciliation: the key and checksum, the result, and the identity and request the record names. The record
      is read as the lookup reads it, so a second link (B16) or a link inside the root does not stop it (R6);
    - the queue's prepared submit and the job map's bound;
    - a subclass that overrides every member slice 6's editor overrides;
    - a real worker process on a design root. `design_support.FAKE_WORKER` stands in for
      the design worker (`jobs.design.WORKER_SCRIPT`).
  - `parity/design_run.mjs` runs Node's `DesignEvaluationService` over a `LocalComputeQueue` of the design roots of
    `key_parity_support.design_root`, so the scientific context is real on both sides. Spawn is injected, and
    `Date` and the service's `randomUUID` are pinned. It runs the cases of `design_support.parity_cases`: 20 on
    macOS, 19 on Linux (CI). The `managed` case runs on macOS only, since on Linux the identity probes the
    interpreter's fingerprint and its fake interpreter cannot run; so CI does not compare the managed run path, and
    the `scandir` message is compared there by `test_nodefs.py`. The `odd-bytes` case moves away a source input that
    its manifest names with a lone surrogate. Unless the superuser runs them (it reads files of mode 000), the cases
    also reach `EACCES`, and only then does the coverage test ask for it.
  - For each case these must equal Node's: the steps' records, the clock and id counts, the spawn arguments,
    environment, stdin and kills, and the `request.json`, `job.json` and `cache.json` trees. The one exception is
    B16: Python keeps a valid `cache.json` published first, and the publish-once case asserts it.
  - Usage: `node tests/service/parity/design_run.mjs <spec.json> <out.json>` (its header documents the steps).
  - Plan 0005 slice 3, Python only: designs of 8 to 63 points in their canonical form and their refusals, Node's
    refusals and messages for every 64-point request (`design_refusal` against `node_refusal`), studies kept at 64
    points, a K-point result with one evaluated point per design point, and a K-point evaluation through the
    service.
  - Plan 0005 slice 5, Python only: a grid displacement (`perturb`) of 8 to 63 points keeps the canonical form of
    the K-point evaluation with its action, with any noise model or data prior, while Node refuses it with its
    64-point message; with a head, a conductivity scenario, a robustness block or radius 4 it is refused with the
    64-point messages. Each trial of a K-point displacement result has one point, requested point, bank index and
    region label per design point (`_check_trial`), with the geometry and rejected-trial rules of 64, and a 64-point
    displacement still takes 64 points per trial. Through the service, a 16-point displacement runs on the fake
    child with its canonical request, is cached and found again, while a robustness block is refused before a child
    starts.
  - Plan 0005 slice 6, Python only: a design of 8, 16 or 63 points takes `robustness: "standard/2"` under the
    conditions of `standard/1`, with any noise model or data prior, in Node's key order (Node refuses it with
    `不支持的稳健性协议`); `standard/1` for a K-point design is refused with `少于64点的布局使用稳健性协议standard/2`
    (after Node's action, radius and seed check), `standard/2` with a displacement, a head or a scenario with the
    64-point messages, and `standard/2` below 8 points or `standard/3` with Node's. A K-point result's block must be
    `standard/2`'s for its point count (`valid_robustness(block, count)`), with or without re-placement; a 64-point
    block or one of another count is refused. Studies normalize K-point designs in every protocol. Through the
    service, the 16-point `standard/2` request runs on the fake child with its canonical request and comes back from
    the cache with its block.
- `test_annotations.py` (`ElectrodeAnnotations`, `design_submission`):
  - Ports of check-electrode-annotations.mjs:82, :100, :117, :135, :147 (below HTTP) and :212 (at the routes' body
    reader). They run on that file's fixture: a stub design adapter with Node's prepare, the workspace queue and
    `ElectrodeAnnotations.local` (W first, then Node's directory, owner `LOCAL_OWNER`). Owners are dropped (R1) and
    so is the resource gate (R2). The per-owner part of :135 becomes the 32,768-byte file bound.
  - Then the write side: an existing file is never rewritten, new files go to W only, and a directory that cannot
    be written is 503. Also the identity's checks in Node's order and the envelope's checks.
  - A temporary that disappears between the listing and its `lstat` is skipped by `list` and `create` (a known
    difference: the library lists in a request thread); an `<id>.json` that disappears there is Node's 409 and 503.
  - `test_twenty_variants_do_not_bound_a_receipt`: the per-owner bound of 20 is dropped (R1), so one user's receipt
    takes Node's 100 per receipt; the :135 port asserts that the 101st is refused by the per-receipt bound.
  - `parity/annotations.mjs` runs Node's `designSubmission` (2,923 envelopes) and `ElectrodeAnnotations` (1,840
    identities, 179 of them passed to `create`, 132 created) on the same inputs and owners. Node reads back the 130
    with a string key, and both hosts list their 125 distinct files; `test_parity_cases_reach_their_branches` pins
    these counts.
  - Values, ids, refusal messages and statuses, and file bytes must be equal. Each host must read the other's files
    back: Node given the owner, Python with slice 3's reader.
  - Usage: `node tests/service/parity/annotations.mjs <spec.json> <out.json>`.
  - Plan 0005 slice 3, Python only: an envelope of a K-point design carries one name per point (else Node's 64,
    with Node's message), and K-point annotations are created, read back and listed. Since slice 5 the envelope of
    a 16-point `perturb` is accepted with its names, and since slice 6 one of a 16-point `standard/2` evaluation; a
    16-point `standard/1` request is refused after the names are checked, with `少于64点的布局使用稳健性协议standard/2`.
  - Plan 0005 slice 4, Python only: `snapshot_name_count` gives one name per point of a snapshot's layout of 8 to 63
    points and Node's 64 otherwise (a 64-, 7- or 65-point layout, none at all), and `validate_electrode_annotation`
    takes that `count`, with Node's message at 64 and when no count is given.
- `test_key_parity.py`, the envelope:
  - Ports of check-electrode-annotations.mjs:73 and check-coordinate-review.mjs:122.
  - `key_parity_support.EnvelopeCases` runs the production adapter (`kinds.design_evaluation_adapter` over a
    `DesignJobs` of each root) over bare, named, sourced and refused submissions on the base and full synthetic
    roots. The same driver runs Node's adapter (its `prepares` mode).
  - The prepared request, key, identity, names, source declaration and worker input, or the refusal, must equal
    Node's. Names and source declarations never change the request, the worker input or the key.
- `test_compute_routes.py`, the design routes:
  - The flow of check-design-evaluation-live.mjs on a design root whose worker is the stand-in
    (`compute_support.design_compute_root`). It covers:
    - an evaluation with names whose annotation lands in W and is referenced by its receipt;
    - `?annotation_id` on job views, library records and bundles (the HTTP half of check-electrode-annotations.mjs:147),
      and an R annotation Node wrote, which the library reads;
    - a lookup miss that writes nothing, and the stored evaluation as one cached receipt;
    - joins, cancels, a restart, `stop_soon` and `--cache-only`, and an identity that changed after the close;
    - CSRF, 65,536 against 65,537 bytes, and a body sent one byte per ASGI message (`compute_support.chunked`).
  - Node's 100 variants per receipt over HTTP; a restart that promotes an interrupted evaluation whose result was
    stored, with that record's finish time, and keeps failed one whose record names another identity (Node's
    reconciliation retains it); the health of a receipt whose annotation is gone or corrupted.
  - Plan 0005 slice 3: a 16-point evaluation with 16 names runs to its stored record, which the library lists and
    opens with its names and the reception layouts leave out. Slice 4, Python only: its listing row carries
    `electrode_count` 16 before `layout_key` (`jobs.library._design_listing`), which no other row, a 64-point
    evaluation's included, carries. Slice 5: its `perturb` runs to four trials of 16 points, a record that is no
    library row. Slice 6: a 16-point `standard/1` request is refused before anything is queued, and its
    `standard/2` evaluation runs to a block of 16 single removals and the levels (2, 8) and (4, 16); its library
    row carries the robustness medians with `protocol: "standard/2"` and `dropout.removed` [2, 4], and the record
    opens with its names.
  - `parity/compute_routes.mjs` runs the 63 steps of `compute_support.DESIGN_STEPS` on Node's composed service with
    its session pinned to the local owner. The answers, the design record tree and the six annotation files must be
    equal: Node writes them under R, the Python service under W. On a root whose configured mesh path has a NUL
    byte, a lookup and a submit answer Node's 500 with the generic message.

## Electrode editor

Slice 6 adds the electrode editor: its request format (`schemas.electrode_editor`), its run path
(`jobs.editor.EditorJobs`, a subclass of slice 5's `DesignJobs`, as Node's `ElectrodeEditorService` extends
`DesignEvaluationService`), its adapter (`jobs.kinds.electrode_editor_adapter`) and its routes. As in slices 4 and 5,
everything that computes or writes runs on synthetic roots in `tmp_path`, and the Node references write only under
their case roots and scratch directories.

- `test_editor_request.py`: `schemas.electrode_editor.normalize_editor_request` gives Node's canonical text or
  Node's exact message for every variant of the `electrode-editor` corpus
  (`tests/schema_parity/formats/electrode-editor.mjs`, 1,224 variants, among them the requests of
  check-electrode-editor.mjs's protocol test), and the variants reach all 5 messages. Python values follow
  JavaScript's (a bool is not a number, a tuple is an array), and the input is never changed. Acceptance and
  canonical bytes through the registry and the `/api/normalize/electrode-editor` route are in the schema parity
  tests.
  - Plan 0005 slice 7, Python only: an evaluation carries 8 to 64 slots, one per parent electrode. The 30 variants
    of 8 to 63 slots that Node refuses only for their count are accepted with the canonical text listed in
    `tests/schema_parity/divergences.json`; a valid list of 8 to 63 slots with fewer than two active gets
    `TOO_FEW_ACTIVE` where Node gives its slots message (`K_MESSAGES`).
- `editor_support.py` builds editor roots (`editor_root`): a design root of `key_parity_support.design_root`, so the
  design context the editor's builds on is the scientific one, with the radius code files, the editor's worker and
  workflow, and a parent of each kind the library offers. These are strict-area layouts of a current report whose
  identity names its region geometry, a historical strict-area layout, an early radius experiment, a saved
  coordinate evaluation, and radius caches with or without region patches (an empty list, no layout), under a noise
  model or a data prior, with another region geometry or surface admission, or under another code identity.
  `FAKE_WORKER` stands in for the editor's worker (`jobs.editor.WORKER_SCRIPT`); `R/editor-mode.txt` makes it fail, hold or answer for
  another request. It prepares one slot per parent point, and echoes a parent of 8 to 63 points whole (plan 0005
  slice 7; a 64-point parent's echo is unchanged).
- `test_editor.py` (`EditorJobs`):
  - Ports: check-electrode-editor.mjs:48 (the result validator, through `validate_editor_result` and the service's
    `validate`) and :68 (shared capacity, cached results and the permit kept while cancelling, driven through
    `radius_support.FakeChild` with that file's context stub; Python also checks the permit from the coordinate
    evaluation's side).
  - Then what Python adds:
    - each refusal of the context, in Node's order of checks;
    - the B17 identity (the design identity, `schema` overwritten in its first position, then `parent_digest`, since
      optimization batch 3 `jobs.editor_records.parent_layout_digest` of the parent's layout, spacing and
      provenance (`test_the_parent_digest_covers_the_layout_and_nothing_else`, which pins the projection's text
      and its digest `0d2f4138…83c2`; `test_editor_k.py`'s
      `test_a_k_parent_at_10_mm_carries_its_spacing_in_its_parent_digest`; and `test_compute_routes.py`'s
      `test_a_stored_edit_survives_its_parents_status_and_display_changes`), where Node's is the digest of the
      whole parent record; since phase 4, slice 5 `code` is the import closure of the editor's worker, where
      Node's identity appended `editor_sha256` and `editor_implementation_sha256`,
      `test_one_byte_of_the_editors_closure_is_another_key_and_a_missing_module_fails_like_a_missing_input`), the key and the worker input
      `{request, parent}`;
    - a library given as a factory, or whose `get` answers asynchronously;
    - a report rewritten with the same size and its times given back: the library keeps the layout it read, the
      report's digest is computed again, so the strict-area parent is refused;
    - `editor_jobs` for a runtime, the view's `parent_digest` (the context's, else the digest of the result's
      parent, else the result request's), and the catalogs of slice 3;
    - a real worker process: a preparation, an evaluation, a worker error, a stale result and a cancel.
  - `parity/editor_run.mjs`, mode `runs`, runs Node's `ElectrodeEditorService` over a `LocalComputeQueue` of editor
    roots, so the library, the design context and the digests are real on both sides. Spawn is injected, and `Date`
    and the job identifiers are pinned, as in `design_run.mjs`. Its 12 cases cover:
    - preparations and evaluations that complete, and every parent refusal;
    - a worker failure, a spawn throw, and every `validateEditorResult` message (V8's `TypeError` among them);
    - the editor's code, the parent or the report changed before the close. The `tamper` step rewrites a file with
      as many bytes and gives back its times; Node sets times in milliseconds, so the report's are whole seconds;
    - a timeout, a cancel, the output bound, publish once, and lookups that hit and miss.
  - The views, refusals, spawn arguments and stdin, and the record tree under `R/results/v2/electrode_editor_jobs`
    must equal Node's, except B16 in the publish-once case.
  - Usage: `node tests/service/parity/editor_run.mjs <spec.json> <out.json>` (its header documents both modes).
- `test_editor_k.py` (plan 0005 slice 7, Python only): K-electrode parents on an editor root with radius layouts of 8,
  16 and 24 electrodes (one with three regions), two with a data prior (rho 0.2 and rho 0), a spatial-noise one and
  one without region patches. `parents()` lists the completed radius layouts of 8 to 63 electrodes with region boundaries and independent
  noise and without a data prior, in the library's order, and the 64-electrode rows stay as they were (a 64-electrode
  data-prior parent is still Node's); the context refuses a K parent under spatial noise (`NOT_INDEPENDENT`) or with
  a data prior, its noise independent (rho 0) or not (`DATA_PRIOR_PARENT`: the editor scores under the area source
  prior), and checks the slot count against the parent (`SLOT_COUNT_DIFFERS`, after Node's checks); a
  preparation result has one original index per parent electrode; and over HTTP the listing, a preparation, an
  evaluation, the records, the refusals and a project entry of a K edit.
- `test_key_parity.py`, the editor context:
  - The same driver, mode `contexts`, against `key_parity_support.EditorCases` on 325 cases. There are 11 editor
    roots: the base root, a nominal table, a managed SimNIBS runtime, a linked root, a report without region
    geometry, another surface admission, no editor script, no editor code, a code path that is a directory, a broken
    bank and no library datasets. The base and SimNIBS roots take each interpreter configuration. Each case is a
    preparation or an evaluation of a parent (every parent on the base root, seven elsewhere), an evaluation with a
    stale digest, or, on the base root, a value the routes never pass.
  - The identity, admission, parent and worker-input texts, the parent digest, the key and the context's member
    order, or the refusal, must equal Node's. `test_editor_variants_reach_their_branches` pins what each variant
    reaches.
  - With `EEG_KEY_PARITY_ROOT`, the installation: a preparation of every parent the editor offers and of the
    reference parent of the same-day reference keys, and every stored editor request. Python and Node must agree
    on each, and an offered parent must be prepared or refused for its region geometry or surface admission, which
    `parents()` does not check (as in Node). The test prints which offered parents are refused and which stored
    keys and reference values still hold, since inputs move on. A parent of 8 to 63 electrodes and every stored
    request that names one (plan 0005 slice 7, K2) are Python's alone: Node must refuse each with its parent message,
    and Python must prepare an offered one or refuse it for its geometry, and prepare, evaluate or refuse a stored
    one for its geometry or a changed parent.
- `test_compute_routes.py`, the editor routes:
  - On an editor root whose three workers are stand-ins (`compute_support.editor_compute_root`; the editor's plays
    `editor-plan.json` per request: hold, fail, stale, change or reparent), it covers:
    - the flow of check-electrode-editor-live.mjs: a lookup miss that writes nothing, a preparation, an evaluation
      with the view's parent digest, the cached replay and `GET /api/electrode-editor/records`;
    - a stored edit as one cached receipt, and the catalogs;
    - the queue and the slot shared with the coordinate evaluation and the radius search;
    - each parent refusal as a 400 with Node's message, with nothing queued;
    - a restart that fails an interrupted edit and promotes one whose result was stored, with that record's
      finish time;
    - a stored edit whose code or parent changed after the close;
    - `stop_soon`, `--cache-only`, the CSRF token, 32,768 against 32,769 bytes, and the library routes' library,
      which the editor reads its parents through;
    - an edit whose parent changes while it waits, refused at dispatch with Node's message
      (`parent_change_steps`, also on Node's composed service).
  - `parity/compute_routes.mjs` runs the 79 steps of `compute_support.editor_steps` on Node's composed service. The
    answers and the record trees under `electrode_editor_jobs` and `design_evaluation_jobs` must be equal.

## Signal reception

Slice 7 adds the signal simulation, v1 and v2: its request format (`schemas.source_reception`), the runtime digest
of v2's identity (`jobs.runtime_digest`, B15; since phase 4, slice 14 only the Node host's identity holds it, and the
service's rules run no inspector), the run path (`jobs.reception.ReceptionJobs`), its adapter
(`jobs.kinds.source_reception_adapter`), its routes and the workspace's signal records (`/api/community/records`).
As in slices 4 to 6, everything that computes or writes runs on synthetic roots in `tmp_path`, and the Node
references write only under their case roots and scratch directories.

- `test_source_request.py`: `schemas.source_reception.normalize_reception_request` gives Node's canonical text or
  Node's exact message for every variant of the `source-reception` corpus
  (`tests/schema_parity/formats/source-reception.mjs`, 2,686 variants, among them the requests of the mirrored Node
  tests and the 30 source fixtures of `contracts/fixtures/requests.json`), and the variants reach all 6 messages and
  every mode of both versions. A value without `mode` takes the v1 path (`normalizeSourceRequest`), any value of
  `mode` the v2 one. Python values follow JavaScript's (a bool is not a number, `-0` is written `0`, a tuple is an
  array), and the input is never changed.
- `test_runtime_digest.py` (`RuntimeIdentityCache`, Node's `runtime/identity-cache.mjs`):
  - Ports: the 13 sites of check-runtime-identity-cache.mjs, with that file's injected inspector
    (`runtime_digest_support.Fixture`: a root with `package/numerical.py`, whose inspector hashes the file and
    observes the folder and the file).
  - Then what Python adds: Node's constants (read from `identity-cache.mjs`), `max_entries` as `Number.isInteger`
    reads it, the watch's bounds and patterns, asynchronous and synchronous reads sharing the memo and the
    inspection in flight, a caller that stops waiting, keys of other interpreters and roots that do not wait for
    each other, `close` (also of an inspector a call spawns after it), the service environment read as Node reads
    `process.env`, Node's five settings over the service's own values (the memo key is the merged environment's),
    an inspector that closes its outputs and runs on (the deadline still ends it), and the error classes the queue
    tells refusals from internal faults by.
  - `parity/runtime_digest.mjs` runs Node's `createRuntimeIdentityCache` with its own inspector runner (`execFile`
    of the root's script) on 48 case directories with a stub inspector (`runtime_digest_support.STUB`, driven by
    `R/stub/mode.json`, which counts its runs in `<case>/inspections.log`): fixed outputs, failures, the timeout,
    also of a stub that closes both outputs and runs on (the driver patches `require('timers').setTimeout` to
    shorten the 15 s timer when `inspectTimeoutMs` is given), output at and over the 8 MiB bound on either stream,
    missing and unreadable scripts, legacy output without `watch`, malformed results, stamps changed during the
    inspection, launcher chains and PATH search, environments (`PYTHONPATH` among them, and service values of the
    five settings), the entry budget and 12 simultaneous reads. Digests, inspector runs and errors must equal
    Node's. Usage: `node tests/service/parity/runtime_digest.mjs <spec.json> <out.json>`.
  - `native_runtime`: with `EEG_KEY_PARITY_ROOT`, the installation's real inspector (read only, with
    `PYTHONDONTWRITEBYTECODE=1`, as Node runs it) gives Node's digest through both hosts, and a `PYTHONPATH` that
    shadows one of the runtime's packages changes it on both in the same way. The digest is never computed in-process.
- `reception_support.py`: `fixture(request, layout)` is check-source-reception.mjs's `result()` for any canonical
  request (v1, or v2's three modes with or without the atlas definition), which the contract's validators accept;
  `FAKE_WORKER` stands in for both workers (it writes that result to `--output`, fails or holds as
  `R/stub/worker-mode.txt` says, and prints a catalog with `--catalog`). `Fixture` is the Node test's `fixture()`: a
  context stub whose `bump()` changes the key, the radius queue sharing the slot, and fake children. A fake child
  never exits by itself, so `Fixture.aclose` and the run-path driver close their services within 20 s
  (`bounded_aclose`): a step that fails while a fake worker runs is reported, chained to the cleanup's timeout,
  instead of hanging the run. `reception_root` adds the reception workflow files, scripts and two stub inspectors
  to an editor root (`editor_support.editor_root`, so the library, the design context and the digests are the
  scientific ones); `RECEPTION_VARIANTS` name what one root changes. For a layout of 8 to 63 points the fixture has
  that many received candidate channels and 64 reconstructed ones (plan 0005 slice 8).
- `test_reception_k.py` (plan 0005 slice 8, Python only): signal simulation of K-electrode layouts on a reception
  root with the K radius caches of `test_editor_k.py` and K-point coordinate evaluations. The layouts listing adds
  the K searches without a data prior or noise model in the library's order and the K evaluations (their rows end
  with `electrode_count`), and the 64-electrode rows stay as they were; the count rule
  (`reception_electrode_count`); a project summary's `simulation` for K layouts; v2's context takes a K layout under
  Node's other rules (`NOISE`, `LEGACY_MULTI` for a K search) and v1's stays 64-point; the result check wants K
  received candidate channels and 64 reconstructed and standard64 ones (`{K}通道波形无效`); a job on the stand-in
  worker, its saved result and a cache hit; and over HTTP the listing, jobs, refusals, the original download and
  project entries of a K layout and of its signal result. The workers' K rules are tested in
  `tests/test_source_reception_k.py` (a verbatim copy of the slice 7 workers pins the 64-point path bit for bit).
- `test_source.py` (`ReceptionJobs`):
  - Ports: check-source-reception.mjs:155 (the v1 result validator), :212, :242, :264, :277, :318 and :335 (driven
    through `radius_support.FakeChild` with that file's context stub) and :366 (the noise guard of both versions);
    check-cross-region-contract.mjs:94 (the v2 validator, all sixteen corruptions, and a source repeated in both
    index lists, which only the distinctness check refuses) and check-source-upgrade.mjs:183.
  - Then what Python adds: the validators' V8 `TypeError`s, the permit and the installation lock held until the
    records are written, publish once (B16), the finish time at restart read only from a record that passes the
    reconciliation's checks, `aclose` (also of a catalog run spawned after it), the queue's prepared submit, a
    cancel during the spawn, a cancelled submit caller, the v2 worker under the native interpreter with one thread
    and at least 600 s, the job map of 10, the memo of verified records (two, by file state), a real worker process,
    real workers given a variable that is not UTF-8 as Node passes it (U+FFFD), the bounded cleanup of the test
    drivers and the code identity files.
  - `parity/reception_run.mjs`, mode `runs`, runs Node's `SourceReceptionService` over a `LocalComputeQueue` of
    reception roots with an injected `spawnProcess`, a pinned `Date` and pinned job ids (as `design_run.mjs`). Its
    19 cases cover v1 and v2 runs that complete, the context's refusals, a worker failure, a spawn throw, invalid
    results (40 and 46 failing rounds with 16 distinct messages each, V8's `TypeError`s among them), result files too
    large, not JSON or a directory, an identity changed before the close, a timeout, a cancel, publish once, saved
    results, busy, the job map, dispose, a store failure, lookups and the catalog. The views, hits, saved results,
    refusals, spawn arguments and environment (both hosts run with `reception_support.NOT_UTF8`, a variable that
    is not UTF-8, which the workers must inherit as Node's `process.env` holds it), and both record trees must
    equal Node's, except B16 in the publish-once case; a `restart` only disposes the service, as Node's driver
    does; temporary names and V8's `JSON.parse` message are masked. Usage:
    `node tests/service/parity/reception_run.mjs <spec.json> <out.json>` (its header documents both modes).
- `test_key_parity.py`, the reception contexts:
  - The same driver, mode `contexts`, on 830 cases over 13 reception roots (`key_parity_support.RECEPTION_ROOTS`:
    the base root, a nominal table, a managed SimNIBS runtime, no library datasets, a broken bank or candidate
    file, no v1 worker, a v2 script or the atlas definition missing, no workflow file, the legacy inspector, an
    inspector that prints another schema and one that fails). Every parent on the base root, seven elsewhere, gets
    a v1 request and v2's three modes, each with and without the atlas definition (`single-atlas` is the
    interface's single-source request); the base root also takes the explicit interpreter configuration and values
    the routes never pass. The configuration, the record and identity texts,
    the key and the member order, or the refusal, must equal Node's; `test_reception_variants_reach_their_branches`
    pins what each case reaches. The driver deletes `EEG_COMPUTE_PYTHON` (the Python side configures with
    `env={}`), and `reception_support.run_node` exports a stray one to it, so a developer's export cannot change a
    case.
  - Ports: check-service-storage.mjs:50 (v2's injected native context and the legacy inspector) and the server
    half of check-atlas-roi-contract.mjs:26 (the ROI code, the atlas and its definition enter the code identity of
    exactly the requests with `region_definition`).
  - With `EEG_KEY_PARITY_ROOT`: every stored reception cache's request through both hosts, its original download
    and its finish time read back (`data_bundle`), and v2's context in each mode on the real runtime, where both
    hosts' `numerical_runtime_sha256` and keys agree (`native_runtime`). A v2 request on a layout of 8 to 63
    electrodes is Python's alone (plan 0005 slice 8, K2): Node must refuse it (`V2_LAYOUT` for a K search, the
    design check's message for a K-point evaluation, whose record Node does not load) and Python's context is
    checked on its own; the runtime test takes the first 64-point parent.
- `test_queue.py`: check-community-queue.mjs:189 (the bounded signal catalog of a receipt and `records()`, the
  newest completed signal receipt per key of the workspace) and :212 (`saved_result` hands the receipt's key and
  request to the adapter and never prepares the request again), without their owners (R1).
- `test_compute_routes.py`, the reception routes and the signal records:
  - On a reception root whose two workers are stand-ins (`compute_support.reception_compute_root`; the worker
    plays `reception-plan.json` by the request's seed: hold, fail, stale or change), with a stand-in design worker
    and one stored v1 result, it covers the flow of check-source-reception-live.mjs (submit, poll, lookup hit,
    records, saved download), a lookup miss that writes nothing, a stored result as one cached receipt, the queue
    and the slot shared with the coordinate evaluation, a cancel of a finished receipt (its view, written off the
    event loop), a code change during and after a run, saved results that
    are gone or fail a check (Node's 400s, the 500 of an unreadable record, the 404s), restart promotion, the
    catalog and its 500, `stop_soon`, `--cache-only`, CSRF, 4,096 against 4,097 bytes and a chunked body.
  - `parity/compute_routes.mjs` runs the 99 steps of `compute_support.reception_steps` on Node's composed service
    (its FILE steps write or remove a root file between requests). The answers (each result over 64 KiB compared by
    the SHA-256 of its text, Node's records scope `current_browser` read as `workspace`) and the record trees under
    `source_reception_jobs`, `source_reception_v2_jobs` and `design_evaluation_jobs` must be equal.

## Robustness studies

Slice 8 adds the robustness studies: their request format (`schemas.robustness_study`, with the option lists in
`schemas.study_options`), the protocol and the aggregation (`jobs.studies`), the hardened workspace files
(`server.workspace_files`), the study store and service (`server.workspace_studies`) and the routes
(`server.routes.studies`). A study's cases are coordinate evaluations of the slice 4 queue; the study is stored in
`W/studies/<id>/`, never under R or Q. Everything that computes or writes runs on synthetic roots and workspaces in
`tmp_path`; the Node references write only under their case roots and scratch directories.

- `test_study_request.py`: `jobs.studies.normalize_study_input` gives Node's normalized study or Node's exact message
  (its own, and those of `normalizeDesignRequest`, `electrodeNames` and `validateCoordinateSource` it passes on) for
  every variant of the `robustness-study` corpus (`tests/schema_parity/formats/robustness-study.mjs`, 1,200 variants,
  429 accepted by Node), and the variants reach every message, protocol and option. Python values follow JavaScript's, the
  input is never changed, the schema's canonical input normalizes to the same study, and a deeply nested value is a
  400, not a traceback. Acceptance and canonical bytes through the registry and `/api/normalize/robustness-study`
  are in the schema parity tests; the status lists come from `webapp/contracts/robustness-study.ts`, checked against
  the lists of `studies/store.mjs`.
  - Plan 0005 slice 6, Python only: the 20 K-point studies Python accepts and Node refuses (8, 16 and 63 points, in
    every protocol, without an annotation, with names, or with a source with or without names) are listed in
    `divergences.json` and give their own normalized study, with one name per point; 13 refused variants whose
    coordinates are not 64 points give the K rules' message
    (`K_MESSAGES`) where Node gives `需要64个互异的有限坐标`.
- `studies_support.py`: `run_driver(mode, cases, scratch, **spec)` runs `parity/studies.mjs`; `StudyFixture` is the
  `fixture()` of check-robustness-studies.mjs for the workspace: a stand-in design-evaluation adapter
  (`StubDesignAdapter`, identity `{protocol: 'unchanged-design-evaluation/1', version, head_id?}`, seeded
  `cache.json` files, optional `hold` and `before_new_work` gates), a `WorkspaceQueue` that is never started, so a
  submitted case stays `queued`, and the store under `W/studies` with its `before_write` hook. `restart()` builds the
  service again on the same files. `python_identity`, `python_store` and `python_export` run the driver's modes in
  Python.
- `test_studies.py`:
  - Ports: the 3 sites of check-robustness-aggregation.mjs and 31 sites of check-robustness-studies.mjs (the
    protocol, identity, store and service sites; the per-browser ownership and the per-network caps stay dropped,
    R1). Adapted to one local user: one study runs at a time per workspace, a cancel cancels the case's receipt
    itself (nobody else shares it), and the count caps are gone. The resource refusal of new work is raised by the
    stub adapter (the workspace queue has no resource gate, R2), and the maintenance refusal is the queue's
    `cache_only`.
  - Then what Python adds: the JavaScript numbers and members of the aggregation, the hardened files
    (`WorkspaceFiles`: links, hard links, a file that changes while it is read, writes one at a time in call
    order), a case cache that B16's publish still links (or left linked) as `cache.json.<uuid4>.tmp`, which is
    archived while any other link fails the case, a cancel waiting behind a case's admission write, a running case
    whose receipt was removed, error answers that show only safe messages, a `cancelling` record without
    `cancel_requested`, a failed recovery that refuses every request, and the study times `Date.parse` reads.
  - Plan 0005 slice 6, Python only: a study of a 16-point design in each protocol, with names or a coordinate source
    without names (which gets the nearest 10-05 labels), completes from stored 16-point results, is exported and
    read again after a restart; the store refuses a record whose annotation has another number of names, 64
    included.
  - `parity/studies.mjs` runs Node's own `studies/` code (its header documents each mode):
    - `aggregate`: `empiricalSummary`, `summarizeStudyCase` and `aggregateStudy` on 63 fixed and 1,500 random
      inputs. The JSON written, the input after the call and the failures by error name must equal Node's.
    - `store`: `StudyStore` on 12 cases of 322 steps (creates, updates, control updates, archives, reads, usage,
      presentation, refusals, and files changed between steps: links, hard links, stray entries, modes, renames).
      Values, refusals (status, message, code) and the resulting trees (names, types, modes, bytes) must be equal.
    - `identity`: `RobustnessStudyService.create` with the real design-evaluation adapter over Node's
      `DesignEvaluationService` on 126 cases (9 study inputs on each of 14 synthetic design roots of
      `key_parity_support`, broken ones included): the answer, the `study.json` bytes (B18) and the receipt count.
    - `export`: the check's fixture on 11 scenarios of 96 steps with a pinned clock and pinned identifiers. Every
      answer, the `study.json` text, the snapshot names and the `eeg-robustness-study-export/1` envelope must be
      byte-equal.
    - `dates`: `Number.isFinite(Date.parse(text))` on 4,000 texts; Python reads the ISO format only and never
      accepts a time Node rejects.
- `test_study_routes.py` (`server.routes.studies`, the lifespan): the application with its lifespan over HTTP on a
  design root whose design worker is the stand-in (`compute_support.design_compute_root`). A study is a draft until
  started, its cases run one at a time as coordinate evaluations, and its export holds each case's original
  `cache.json` text after the record is removed. Node's middleware order, statuses, messages, codes and headers
  (`Retry-After` on a resource refusal); every study path is 404 `Study not found.` until the lifespan has
  started. The token, a loopback origin and the session on every request; a restart that pauses a running study
  until an explicit resume; `--cache-only`, which completes studies from stored results and defers new cases; and
  shutdown in Node's dispose order (the studies stop first, their writes and pumps are awaited before the queue's
  last write, also after `stop_soon`; the held write or pump is released by the shutdown itself, not by a timer).
  - Plan 0005 slice 6, Python only: a 16-point study in each protocol is created, started and exported over HTTP;
    its cases are 16-point evaluations on the stand-in worker (four 16-point trials per grid displacement), read
    back with the study's names, the nearest 10-05 labels for a source without names.
  - `parity/compute_routes.mjs` runs the 77 steps of `compute_support.STUDY_STEPS` on Node's composed service (its
    session pinned to the local owner, a pinned SHA-256 network). The answers (ids, times, revisions, cache digests
    and the token masked; the members of start and cancel answers that race with the pump dropped), the design
    record tree and the study trees (Node's `Q/studies`, ours `W/studies`) must be equal.
  - `fixtures/robustness/` holds the inputs of check-robustness-browser.mjs (`noise_seeds-input.json`, two seeds,
    and `grid_displacements-input.json`, six seed/radius pairs, of one 2-region AL + AR layout) and
    `case-requests.json`, the canonical request of each case, which the script looks up instead of importing Node's
    `normalizeDesignRequest`. The file must be what `robustness_requests()` writes
    (`PYTHONPATH=src:tests python -m tests.service.test_study_routes` writes it again), the study protocol must give
    the same requests, and Node's `normalizeDesignRequest` the same text (`parity/robustness_requests.mjs`, usage:
    `node tests/service/parity/robustness_requests.mjs <out.json>`).

## Minimum electrode spacing

Plan 0005 slice 9 (decision K8) adds a request's minimum electrode spacing (`min_spacing_mm`: 6, 8, 10 or 12 mm; 4 mm
when absent), which Node refuses as an unknown field. The parity tests list its variants as departures
(`test_radius_search.py`, `test_study_request.py`, `test_library_messages.py`, `test_key_parity.py`, and the
`spacing-layouts` root of `test_catalogs.py` and `test_library_parity.py`); the Python outcome alone is tested here.

- `test_spacing.py` (Python only): the three normalizers drop 4 and `null` and keep the other values last (a study's
  in every case request), refusing anything else with `SPACING_VALUE` and closer points with `spacing_message`; the
  result checks of a radius layout, an evaluation and its offset trials, and an edit at its parent's spacing; the
  capacity verdicts and messages (`jobs.radius_capacity`) on synthetic tables, the table read only while it names the
  root's pointer digests, and on the stored table no 4 mm request refused and two requests every region holds alone
  (FL + FR at 60 mm, PL + PL at 80 mm, 10 mm) answered `regions_fit`, no promise of a layout (on a scratch root
  `tests/regression/test_k64_baseline.py` shows that the search finds none); the library's 10 mm records; over HTTP
  `POST /api/local-compute/capacity`, a submission the table refuses (400, nothing queued) and a 10 mm layout that
  fails its result check; the command line's `--min-spacing` and `search_one`'s refusal before the worker starts.
  The science side is `tests/test_min_spacing.py`.

## Radius sweeps and the warm worker

Plan 0005 slice 11 adds radius sweeps (`/api/radius-sweeps`, `server.radius_sweeps`) and the warm radius worker
(`run_local_radius_compute.py --serve`, `jobs.serve_worker`, `RadiusJobs.serve_keys`). Node has neither, so the
format is in `registry.SERVICE_FORMATS`, not in the parity table, and the tests are Python only.

- `test_radius_sweep_request.py` (`schemas.radius_sweep`): the canonical input (defaults, sorted and deduplicated
  counts and radii, preset codes in catalog order, region sets and priors deduplicated by their text), every
  refusal with its message, the 500-combination bound counted after deduplication (500 accepted, 501 refused with
  the template), the model and its schema, and the expansion order with each run's request or message.
- `test_serve_worker.py` (`jobs.serve_worker`, the serve path of `RadiusJobs`): `FakeServeChild` plays the serve
  protocol through the `spawn` hook. Consecutive serve jobs share one process and say so in `job.json`'s `worker`
  member; a changed fingerprint (code, runtime, priors or bank pointers) spawns a fresh process; the RSS and
  request-count limits and the idle times (60 s after a sweep's job, 120 s after any other search) retire it, and
  so do a search with another data prior, another kind of job holding the permit, a paused slot, `memory_wanted`
  and `retire_serve` (which waits for the exit; `idle_serve_bytes` counts what it frees); a failure, cancel, timeout
  or crash retires it (its group killed); `dispose` ends an idle process and `aclose` waits for it. Every Ernie
  search is served by default (`serve_searches`); a one-shot job (a head search, or any job with
  `serve_searches=False`, which the parity helpers `radius_support.make_jobs`, `compute_support.serving` and
  `test_head_search_jobs.jobs_for` default to) retires the warm process and writes `job.json`, its events and
  messages byte for byte as on a root that never had one (pinned clock and job ids). `compute_support`'s stand-in
  worker speaks `--serve` for the `eeglayoutlab serve` subprocess tests. The protocol tests run the real script on a temporary root with stub
  `eeglayoutlab.workflows.local_radius_compute`, `eeglayoutlab.workflows.radius_search` and `threadpoolctl` modules under
  `<tmp>/src`: one load and one `ready` line per
  request, status 2 for a bad line, 1 for a failed computation or load, 0 at end of input and 3 when its reader is
  gone; where Python has no `resource` module (Windows) both modes run and the `ready` lines carry no peak.
- `test_radius_sweeps.py` (`server.radius_sweeps`, `routes.sweeps`): the application with its lifespan over HTTP on
  roots whose worker is `sweep_support.SWEEP_WORKER`, a stand-in that speaks both modes and logs its pid and
  requests (`R/sweep-worker.log`), with a per-request plan (`no_layout`, `crash`, `hold`, `stale`) in
  `R/sweep-worker.json`. A sweep runs every combination through one warm worker; refused and invalid runs are not
  submitted and the preview writes nothing; a user's task waits for at most one sweep run; a changed code identity
  fails the remaining runs; a full queue waits and a queue that refuses work pauses the sweep until a resume; cancel;
  a failed write pauses and a resume writes again, and until its record is written the paused sweep counts as
  running (no other sweep starts; the next creation writes it first, so a restart leaves it paused); a restart
  resumes a running sweep, resubmits its interrupted run
  and leaves no worker behind; submitted runs without a receipt are looked up by key; unreadable, tampered and
  temporary records; the 100-sweep and size limits; the routes' query, method, path and body rules; and the
  normalize endpoint and OpenAPI document.

`tests/regression/test_k64_baseline.py` checks the 8 search requests of the baseline and, marked `native_runtime`
and with `EEG_REGRESSION_ROOT`, runs them once each one-shot and all through one `--serve` worker: the results must
be equal apart from `elapsed_seconds`, `total_elapsed_seconds` and
`diagnostics.dictionary_margin_proxy.elapsed_seconds`.

## Search seed index and Pareto aggregation

Plan 0005 slice 12 adds a radius request's search seed index (`seed_index` 1–9; 0 when absent), which Node refuses
as an unknown field, a sweep's `seed_indices`, and the Pareto objectives `electrode_count` and `dropout_eighth` with
the merging of seed runs. The parity tests list the request's seed variants as departures (`test_radius_search.py`
and the `seed-index-*` corpus variants, `test_key_parity.py`, and the `spacing-layouts` root of `test_catalogs.py`
and `test_library_parity.py`, which holds a K8 search at seed index 1); the Python outcome alone is tested here.

- `test_seed_index.py` (Python only): the result check compares the echoed index; the library's label
  (` · 搜索种子N`) and a seed record with the members of a seed-0 one; a seed search as an editor parent (K8 at
  index 1, 64 at index 2) and as a signal-simulation layout (v2, and v1 for 64 points); the sweep's `seed_indices`
  (deduplicated and sorted, `[0]` when absent, 1–10 values, counted in the 500), the expansion (a seed-0 run without
  the field); over HTTP on `sweep_support`'s root, a one-seed sweep whose record is the one of slice 11 and a sweep
  of 2 counts x 3 seeds whose seed-0 runs are its stored results while the other 4 run through the warm worker with
  `seed_index` last; the command line's `--seed-index` (0 is no option, 10 and a blank value refused before the worker
  starts).
  The worker side is `tests/test_seed_index.py` (on a stand-in computer, the reference cached per noise stream).
- `tests/cli/test_pareto_eeg_channels.py` compares `core/pareto.py` (with `core/decision/`, which holds its ranking and comparison rules; `tests/cli/test_pareto_layers.py`) with `webapp/lib/pareto.ts` byte for byte
  through `tests/cli/parity/channels_pareto.mjs`, the new exports included (`summaryObjectives` with an electrode
  count, `aggregateSeeds`, `isStandard64Reference`, `seedGroup`, `seedIndexOf`), and the `pareto` command with
  Node's: byte for byte without seed runs or the electrode count, the documented departures otherwise.

`tests/regression/test_k64_baseline.py` records the 8- and 16-electrode searches at seed indices 1 and 2
(`SEARCH_SEED_CASES`, with their localization noise seed and index) and, on a scratch root, runs a seed-0 search
after a seed-2 one through one `--serve` worker: both give their recorded scores.

## Head measurements

Plan 0005 slice 13 adds `GET /api/design-evaluation/head-measurements` (`jobs.head_measurements`), the
circumference and cephalic index of Ernie and of each listed head for the personalizer's nearest-heads panel. Node
has no such route, so the tests are Python only; `/heads` keeps its parity tests unchanged.

- `test_head_measurements.py`: the standard64 names against the interface's golden list and the equator rows;
  Ernie's golden standard64 against the slice's table (and the checkout's bank reference equal to it when the bank
  is restored, read only); a regular 20-gon and an ellipse with known answers, rotation, translation and scale; the
  refused arrays (shape, NaN or infinity anywhere, Fpz = Oz, T7 = T8, non-numeric values). On tmp roots built with
  `test_heads.py`'s package fixture: values in `heads()`'s order, a digest mismatch, a member missing, a file that is
  not a zip, a pickled array, a short array, the `same_subject_as_ernie` flag and the bank pointer's failures each
  give `null` and keep the head; the digest cache (no second `numpy.load`, new content under a new digest, a file
  that changes while it is read is not measured). The route: its body and headers, `/heads` unchanged, the
  paths below it and other methods as on `/heads`, and a 500 without details.

The interface's side, `webapp/scripts/check-nearest-heads.mjs` (14 tests: the measurement mirror, the nearest heads
and how the rounded scales agree with the unrounded SDs, the photo solve's crown on the fit reference, the panel's
requests with the Ernie row on `ernie_xh` and its rendering in both languages), is mapped in `node_tests.toml` as
interface-only (`N`).

## Personal heads

Plan 0005 slice 14 adds the personal-head build service (`server.personal_heads`, `routes.personal_heads`,
`jobs.personal_heads`) and the evaluation of a design on a personal head. Node has none of it, so the tests are Python
only; a personal-head evaluation is a K2 departure in the key-parity helper.

- `test_personal_heads.py`, with stubbed steps: a stub planted as the root's two builder workers
  (`worker_files.plant`), which the service starts as modules as it starts every worker since phase 4, stands in for
  the package builder and the table builder (its scenario chooses charm's log markers, emits, holds that ignore
  `SIGTERM`, a grandchild in the process group and the real builders' failure lines; one test gives a script through
  `commands`) and writes a synthetic package and table into P; its waits and holds end
  after 300 s, so a failed test leaves no stub running. The upload check accepts
  NIfTI-1 and NIfTI-2, gzipped or not, and refuses each rule with its message; records, modes, labels and limits;
  unreadable heads are listed, refused and deletable, and temporaries go at start; the upload transport (media type,
  length, size, short and long bodies, file names, replacing a scan); the Activity Monitor memory formula and each
  requirement row, with the memory and disk values rounded down (47.97 GiB reads 47.9); the full build (argv, with the table's `--jobs 3 --block-size 16 --method source-reciprocity`, stage
  order, monotone weighted progress, charm markers, the table's shard lines, read as the `source_solves` step over
  4,352 sources and, in `test_a_node_load_table_build_reports_its_nodes`, as the `nodes` step of a node-load build, the summary and measurements, no absolute path in the record); the check step's `--forceqform` verdict and
  its refusals back to draft; every failure message with its kept files and log tail; a step killed from outside
  (F11), cancel of the whole group after the grace, resume, shutdown (a shutdown during a cancel records the cancel)
  and restart recovery (only this boot's orphans whose commands name the head are killed); a rename while the
  build's last write is pending keeps the build's end; one build per workspace and per computer (the lock file); the service
  log withholding error text that stays in the head's `logs/service.log`; the routes through the application. A build
  or resume first ends the idle warm search workers (`release_memory`), and a listing does so only when their
  memory alone keeps the memory row below 48 GiB; without the hooks nothing is retired.
- `test_personal_head_identity.py`: `workspace:` rows stay inside the workspace (`..`, absolute, links, empty,
  without a workspace); a personal head's design identity has the rows of a published head's, from the workspace,
  then the two wrapper files, and every existing key is unchanged; the refusals of a missing, draft, failed,
  damaged or escaping head and of a manifest of another table; `DesignJobs` spawns the wrapper with `--head-root`
  for a personal head and re-resolves the head when the task starts; a personal job's worker error, progress message
  and stderr reach its view and R's `job.json` with the workspace path written `workspace:`, while an R head's job
  keeps them verbatim.
- `test_personal_head_requirements.py`: a missing SimNIBS runtime is refused with the setup script's command in a
  checkout and with the source installation in the installed application (`jobs.runtime.installed_form`), which has
  no such script; both refusals read in English.

The science side is `tests/test_personal_head.py` (the wrapper's binding and errors, and a native check that the k8
design scores on a clone of IXI002 in a private folder as the K=64 baseline's `evaluate-k8-head-ixi002`, bit for bit)
and `tests/test_head_package.py` (`--package-root`, the refusal of a personal id without it, the scan preview).
`test_guards.py` lists the wrapper files among the identity inputs, and `test_access.py` checks the prefix's session
and token guards.

## Search on another head

Plan 0005 slice 15 adds a radius request's `head_id` (`jobs.head_search`, the head branch of `jobs.radius`), which Node
refuses as an unknown field. The parity tests list the accepted `head-id-*` corpus variants as departures
(`test_radius_search.py`, `tests/schema_parity/divergences.json`); the Python outcome alone is tested here.

- `test_head_search_identity.py`: a snapshot (since optimization batch 3 a comparison under the frozen Node rules, on
  roots without the batch-3 worker code), taken before the slice changed `jobs/identity.py` and `jobs/radius.py`,
  of the `Rad` identities and keys of eight Ernie requests and the design identities and keys of an Ernie, an R-head,
  a personal-head and a scenario request (also under the managed runtime); an R head's identity (since slice 14
  `{schema, code, data, threads, head, runtime}`: `code` the radius code joined with the head worker's import closure
  by module name and their declared resources, `data` the base package and the head's package by content, its six
  package files and its table's manifest, index and rows, `head` only `{schema: 'head-radius-search/1'}`, and the
  interpreter's runtime on every platform), a personal head's package `head-personal-<id>` with the same `code`, no
  absolute path; one byte of a module or of an input is another key, a missing module fails as a missing input; the
  refusals (an unknown head, a personal head not ready or of no workspace, a
  manifest of another table, no native interpreter, a data prior, a removed table); the science names its worker
  and keeps no code list (read from `eeglayoutlab.workflows.head_search` without importing it); `jobs/head_search.py` imports no module of the
  science and no
  `json`; the three refusal messages and the events they refuse to format; `eeglayoutlab search --head` forms the
  service's key, runs the head worker under the native interpreter and refuses a personal head, a data prior and a
  blank id.
- `test_head_search_jobs.py`, with the stub worker of `radius_support`: the spawn (native interpreter, the head worker,
  `--head-root` resolved at the spawn for a personal head, a head no longer ready failing without a process), the warm
  worker neither used nor kept, each refusal line's message and the generic one for a malformed line or an Ernie job,
  a refusal not cached, a personal job's progress message, log, stderr, `job.json` and `request.json` naming the
  workspace only as `workspace:`, the provenance code check over the head-search code; the library's `compatible`
  for a head search (a deleted personal head, a cache without the native interpreter) with no new warning, its label
  ending ` · 头模：<id>` and its row Python-only for the installation checks (`library_support.spacing_row`); the editor
  parents, the signal-simulation listing and parent check, the editor's parent check and the comparison groups; a
  project's layout snapshot says `simulation: false` for a head search at 8 and 64 electrodes (review fix).
- `tests/cli/test_pareto_eeg_channels.py`: `eeglayoutlab pareto` puts a search run with `head_id` in its head's
  condition, refused beside an Ernie search and ranked with an evaluation on that head (review fix).
- `test_radius_search.py` and `test_radius_sweep_request.py`: the request's head id (last key, null dropped, the
  pattern, 40 characters, a data prior) and a sweep with one, refused.

The science side is `tests/test_head_search.py`: the cover, the site needs and the request split anywhere; on the QA
scratch root's IXI002 and IXI035 (read only, skipped without them; `native_runtime`), the K8 AL+AR 35 mm search with
the prototype's numbers bit for bit, its re-evaluation (reference field and sensitivity equal, field within 1e-13,
the rows of `head_space`), the diagnostics' snapshots and trace in Ernie bank indices with the initial layout in
its regions and the provenance naming the head (review fix), the cover at 4 to 12 mm and its guarantee, the quota
refusals, IXI035 at 10 mm, a head
read from a personal-style folder, and the worker process on a root of this checkout's code and the scratch root's
data (the same result, peak memory below 4 GiB). `test_guards.py` lists the head-search code among the identity
inputs.

## Research projects, deliveries and legacy import

Slice 9 adds the research projects: their request formats (`schemas.projects`), the store and service
(`server.workspace_projects`), the deliveries (`server.delivery`), the routes (`server.routes.projects`) and the
legacy import (`server.legacy_import`, `eeglayoutlab workspace import-legacy`). A project is stored in
`W/projects/<id>/`, never under R or Q; the import only reads Q. Everything that computes or writes runs on synthetic
roots, workspaces and queue directories in `tmp_path`; the Node references write only under their scratch
directories.

- `test_project_request.py`: the five normalizers (`project-create`, `project-patch`, `project-entry`,
  `project-entry-patch`, `project-entry-delete`) give Node's value or Node's exact message and status (409 for
  a layout entry whose `annotation_id` is not a string but converts to a digest, else 400) for every variant of
  their corpora (`tests/schema_parity/formats/project-*.mjs`, 998 variants, 302 accepted), which run Node's own
  `ProjectService` body and attachment checks and `ProjectStore` field checks (`project-validation.mjs`;
  `generate.mjs` awaits a normalizer's promise). The variants reach every message, the input is never changed, and
  Python values (`int`, tuples, `bool`, `UNDEFINED` members) are read as their JavaScript counterparts.
- `projects_support.py`: `run_driver(mode, cases, scratch)` runs `parity/projects.mjs`; `python_store`,
  `python_service` and `python_read` run the same cases on `workspace_projects` with the same clock, identifiers
  and, for a new project's `owner_key_hash`, Node's key of the same create, so both write the same bytes.
  `Fixtures` gives the results the cases attach: snapshots of each kind, library records and their bundles, editor
  caches Node's checks accept, source receipts and saved results, and electrode-name annotations.
- `test_projects.py`:
  - Ports: the 12 sites of check-project-store.mjs but the read-only sharing (R5), the service halves of
    check-project-api.mjs, check-project-workflow.mjs:96 (a layout summary's `simulation`) and the project halves of
    check-coordinate-review.mjs:139 and :161. Adapted to one local user: no credential is stored or needed, the
    restart reads a project without a key, and `share` and `revoke-share` are not endpoints.
  - Then what Python adds: the list (most recently updated first), no pruning and no count caps, ISO-only times,
    Node's `publicProject`, the middleware's methods, paths, content types and body bounds (65,536 and 65,537 bytes,
    multi-byte text among them), and building the service without loading a library module.
  - `parity/projects.mjs` runs Node's own `projects/` code (its header documents each mode), with `randomUUID`,
    `randomBytes` and the clock pinned:
    - `store`: `ProjectStore` on cases of lifecycle, refusals, bounds, files changed between steps (links, hard
      links, stray entries, temporaries, modes, renames), concurrent calls, a 16 MiB snapshot and the save's own
      path checks (`resave`). Values, refusals (status, message, code, whether the call threw) and the resulting
      trees (names, types, modes, bytes) must be equal.
    - `service`: Node's middleware on a flow of about 100 requests with stand-in records: every status, body and
      header.
    - `read`: 77 crafted metadata variants and 17 snapshot rows read as Node's `validateRecord` and snapshot read
      read them; and 500 comparison links through Node's workflow check.
    - A queue directory whose projects Node wrote reads back unchanged, and Python continues them with Node's bytes.
      On a real installation (`data_bundle`), the projects of its Q read as Node reads them (it skips while Q has
      none).
- `test_delivery.py` (`server.delivery`):
  - Ports: the 6 sites of check-research-delivery.mjs and the 4 of check-project-delivery.mjs (the owner's export;
    viewer and revoked access are R5).
  - `parity/delivery.mjs` runs Node's `delivery/` code: `build` (`buildResearchDelivery` on about 1,730 inputs,
    boundary cases of the 32 MiB bound among them: the bundle's JSON text and the input after the call, or the
    refusal), `validate` (`validateResearchDelivery` on 2,004 deliveries), `search` (1,549 comparison links through
    `new URL(...).searchParams`), `versions` (`runtimeLockPath` and `deliveryVersions` on synthetic roots) and
    `fixtures`.
  - `fixtures/delivery/` holds the 5 deliveries that the 7 delivery builds of check-research-delivery-reader.mjs
    (`reader.json`, `reader-named.json`, `reader-legacy.json`) and check-delivery-upload-contract.mjs
    (`upload-source-reception-1.json`, `-2.json`) became. They must be the Python builds of those checks' original
    inputs, and byte-equal to Node's builds of the same inputs; the upload check's 12 hash-valid mutations of a
    fixture equal Node's builds of the mutated results.
    `PYTHONPATH=src:tests python -m tests.service.test_delivery` writes them again.
  - Then what Python adds: the wire text and the bound as `JSON.stringify` counts them, the documented time and link
    readings, the default export time, and the build off the event loop.
  - Plan 0005 slice 4, Python only: the builder and the verifier take one name per point of a layout of 8 to 63
    points and 64 names otherwise (8, 16, 63 and 64 points, named or bare), and refuse other name counts and named
    7- and 65-point layouts with Node's messages.
- `test_project_routes.py` (`server.routes.projects`, the lifespan): the application with its lifespan over HTTP on a
  root with stored layouts, an electrode edit, signal results and electrode-name annotations
  (`compute_support.project_compute_root`). A project holds every kind of result and exports their snapshot bytes;
  two name variants of one evaluation keep their names in the snapshots and the delivery once the workspace's
  annotations are gone (the project half of check-electrode-annotations.mjs:148); the export is an uncached
  attachment within the delivery bound; the list, the key that is ignored, the token, a loopback origin and the
  session on every request; sharing that is no endpoint; signal attachments that refuse foreign, running or client
  results; 404 until the lifespan has started; a restart; and shutdown in Node's dispose order (the project store
  closes after the studies stop, later writes get 503 and reads still answer, and an accepted write is awaited before
  the queue's last write, also after `stop_soon`: check-product-operations-integration.mjs:113 without its log).
  - `parity/compute_routes.mjs` runs the 70 steps of `compute_support.project_steps` on Node's composed service. The
    answers (ids numbered, also inside `Content-Disposition`; the README digest, `source_files` and
    `manifest_sha256` masked after each file's SHA-256 is checked against its content), the design and reception
    trees and the project trees (Node's `Q/projects`, ours `W/projects`) must be equal, but for the deliberate
    differences of `compute_support.project_differences` (the list, sharing).
  - Plan 0005 slice 4, Python only (slice 3 refused it): a 16-point evaluation (2 + 14 electrodes) with 16 names is
    a project entry bare and with its names. The snapshots read back with their 16 points and 16 names, the summary
    has `simulation: false`, the delivery passes Python's verifier and is rebuilt from the snapshots once the
    workspace's annotations are gone, and the verifier refuses it once the 16-point layout carries any other number
    of names (7, 8, 15, 17, 63, 64 or 65: one per point, not Node's 64; the 8–64 bound is `test_delivery.py`'s). A
    64-point evaluation is saved with its 64 names beside them. With Node, the interface's reader
    (`webapp/features/projects/research-delivery-format.mjs`) opens the same delivery with its 16 points and names.
- `test_legacy_import.py` (`server.legacy_import` and the command):
  - `legacy_support.build_q(base)` has Node's own stores write a synthetic Q: projects through `parity/projects.mjs`
    (a project with every kind of entry, a name annotation, comparison settings and a detached snapshot; an empty
    one; a hand-written one with Node's `viewer_key_hash` and `creator_network`), studies through
    `parity/studies.mjs`, and `queue.json` through `parity/legacy_queue.mjs` `build` (Node's `CommunityQueue` with
    stub adapters: three visitors and receipts of every kind and status). Every import of the module, the
    command's too, compares `digest_tree` of the queue directory it reads before and after, whatever it returns or
    raises (`q_is_never_written`); the main import runs on a Q without write permission.
  - Node-written records are copied byte for byte, and read in Python as Node reads the originals: Node's project
    and study reads on Q equal Node's and Python's on W, and Node's `records()` (`parity/legacy_queue.mjs`
    `records`) for one owner of every receipt equals the workspace queue's. Python continues imported projects,
    studies and records.
  - Refusals with Node's messages: projects and studies Node refuses to read, a missing or altered study snapshot,
    links (never followed), detached snapshots Node would refuse, the studies' total bound, a queue file Node's
    constructor refuses, malformed receipts. Other kinds, unfinished receipts and older duplicates are counted and
    not imported; receipts join the workspace queue in creation order under its retention.
  - The workspace side: collisions keep W's copy, a re-run finds everything present and changes nothing, a re-run
    after Node's own store changed and added projects in Q imports the new one and refuses the changed one, a served
    workspace and nested directories are refused, `serve` refuses Q or a directory inside it as its workspace, a dry
    run writes nothing and, through a linked workspace path, reports what the import does, a Node host still serving
    Q is named, and a failed publish, a crash while staging and a failed queue write leave whole records and the old
    queue, which a second run completes. The command's report and exit codes.
  - On a real installation (`data_bundle`), a copy of its `queue.json` in `tmp_path` imports as Node lists it.

## Work budget, time limit and the other batch-3 changes

Optimization batch 3 stops the radius search at a fixed work budget and adds the run's time limit
(`time_limit_seconds`, an integer from 30 to 900, 135 by default), a wall-clock safety net that is a run option,
never part of a request or key. Node has no such option (the frozen host refuses it), so these tests are Python only.

- `test_radius_time_limit.py`: the option's values and the one refusal message (`schemas.radius_search`), the
  `radius-submission` format (the member kept last) beside `radius-search` (which refuses it), and the constants
  shared with `eeglayoutlab.workflows.local_radius_compute`; through `RadiusJobs` (`radius_support.FakeChild`,
  `test_serve_worker.FakeServeChild`) the adapter's split and the key without the limit, the worker input (the limit
  as its last member only when it is not the default) and the timeout of a one-shot worker and of the warm worker's
  request (180 s plus the excess over 135 s, also past the service's timeout); a cut result
  (`diagnostics.search_stop.deadline_reached`, `jobs.kinds.deadline_flagged`) completes with `DEADLINE_MESSAGE`,
  keeps its `job.json` and is never published, and a later full result is; a flagged `cache.json` reads as a miss
  and is replaced; the workspace queue checks a receipt's `run` member when it reads `queue.json`, keeps it and gives
  it back at dispatch after a restart, never reuses a cut receipt, and its view after the job is gone says
  `VIEW_DEADLINE_UNSAVED`; the status list keeps a cut receipt `completed` with its message after a restart; a
  lookup and `/api/local-compute/capacity` ignore a valid limit and every radius route refuses an invalid one; a
  sweep passes its limit to each run and marks a cut run in `summary.deadline_reached` (a summary written before
  stays valid). `compute_support`, `sweep_support` and `tests/cli/fake_worker.py` gained a `deadline` mode for this.
- `test_serve_worker.py`, `test_both_modes_take_the_time_limit_off_the_request`: both worker modes split the limit off
  before they check the request and refuse a bad one with status 2.
- `tests/cli/test_search_time_limit.py`: `eeglayoutlab search --time-limit` reaches the worker and changes neither
  the request nor the key, the worker timeout grows with it, a cut search is written with its warning and exit
  status 0, a bad limit is refused before any search, and the flag belongs to `search` alone.

The science side: `tests/test_local_radius_compute.py` (the work units and their weights, a budget never reached
changes nothing, a reached budget stops at the same point every time, the wall clock only flags a search it stops,
the time limit's values and constants, both radius workers taking the limit off the request, and the spacing
neighbour lists equal to the full distance test), `tests/test_seed_index.py` (`search_stop` is the last member of
`diagnostics`, and `compute` records the run's limit) and `tests/test_head_search.py` (the head worker and computer
hand the limit to the search, and a head search reads none of Ernie's fields). The other changes of the batch:

- `tests/test_code_closure.py` (until phase 4, slice 5): each worker reached exactly the code its identity's
  hand-kept list hashed. The lists are gone; `tests/test_worker_closure.py` keeps the manifest of the workers'
  import closures equal to the sources instead (see *Guards*).
- `tests/test_jsjson_numpy.py`: `jsjson` writes a `numpy.float64` as its double and other numpy scalars still raise.
- `tests/test_design_evaluation.py`: the hoisted robustness baseline equals the inline one; the bank sidecar
  (`results/v2/bank_mmap/`; `forward/bank.py` since phase 4) is published once and then read, a corrupt row or a failing check falls back to the bank
  and replaces it, an unwritable root or a held lock keeps the bank path, a publisher removes other bank versions,
  old leftovers and a killed publisher's temporary, and the real bank without its candidate fields gives the same
  rows.
- `tests/test_scalp_node_table.py`: node-load builds keep the bytes of earlier builds; reciprocal columns equal
  node-load rows and pass the source QA, failing solves are refused, workers take runs of whole global source
  blocks, the direct sample is the seeded one and its differences are per row, a reciprocal table round-trips with
  its method and QA, a failed or incomplete QA never publishes, and the result does not depend on `--jobs` or the
  block size. `tests/test_surface_projection.py` (native) checks one `SurfaceProjector` against cortech bit for bit,
  and `tests/test_design_robustness_k.py` that re-placement uses one projector and one baseline.
- `tests/test_head_package.py`: the batch's edits keep every stage of a package built before reusable
  (`SAME_STAGE_CODE`), `supporting_rows` equals the inline redirect it replaced and the source counts have one home;
  `tests/test_noise_models.py`, `tests/test_cortical_fem.py` and `tests/test_layout_search_metrics.py` cover the
  consolidated constants, the gauge node without a default and the bank alias.

## The exact-construction fallback (0.3.0)

The radius search tries an exact construction before it answers "no layout" (`strict-radius-local/9-...`, with its
final deadline check `strict-radius-local/10-...`), which changes the search module and so every radius key, but no
layout the search already built.

- `test_radius_fallback.py`: a record of an earlier search version is not read (phase 4, slice 5; until then a
  lookup also read a valid success of versions 8 to 11 under the key that version gave the request): a lookup
  of the request misses, a submission computes and publishes under the current key, the queue's adapter and a
  sweep's expansion name the current key, and the library lists the earlier record as not compatible, its file
  unchanged. A surface mask rewritten in place behind an unchanged pointer
  refuses the hits of the records and makes the library list them as incompatible, until its
  bytes are restored; the input check reads the mask for 3 and for every version since 8, not for 7. A result without a layout says in
  the job's message whether the search proved that none exists. With the scientific data bundle (`data_bundle`), a
  real Ernie request the fallback rescues runs in the one-request worker and in the serving worker under a clock that
  passes the deadline at the fallback's first spacing-table block or once it has built a layout: both cut results
  stay in `job.json` with `DEADLINE_MESSAGE` and are never published, and the same request without a deadline
  completes and is published. At the 30 s limit (`test_real_final_deadline_checks_*`), a request the fallback proves
  infeasible runs whole, then with the clock passing 30 s in the last spacing-table block and in the last short
  depth-first stretch: both cuts have no proof, stay in `job.json` with `DEADLINE_MESSAGE`, write no `cache.json` and
  are never found by a lookup; the whole proof is published and found.
- `tests/test_local_radius_compute.py` (the fallback section): a controllable clock stops the fallback before it
  starts, between the row blocks of its spacing table and within a check interval of its depth-first search; the
  node budget stops it at the same point every time without flagging the deadline; a layout the production validator
  refuses never starts the optimizer; the blocked spacing table equals the whole distance matrix; and a fallback that
  proves every centre tuple empty certifies infeasibility only for an exhaustive centre set whose orderings it covers.
  Under a 30 s deadline (10), a clock that passes it in the last spacing-table block starts no search, one that
  passes it after the last node check (a last stretch of 98 nodes) gives `stopped`, neither proves anything, and a
  layout found as the deadline passes stays, in a result flagged as cut.

The webapp checks are `check-local-compute.mjs` (the submission's last member, the per-viewer limit in this browser,
a cut result never presented as saved), `check-sweeps.mjs` (the sweep's limit, marked runs without links, both
languages), `check-design-state.mjs` (a cut search links no library page, editor or signal simulation),
and `check-personal-heads.mjs` (the `source_solves` step).

## Recordings of the Node host

What the host answered to the drivers is kept in `tests/service/recorded/` (63 runs of 23 driver files and one inline
script, 5.8 MB, made on macOS arm64 under Node 26.5.0 in slice 1 of the phase 4 plan), one file per run. It is
read by `tests/node_recording.py` at the one place every such run passes through, `subprocess.run(['node', ...])`;
`tests/conftest.py` installs it for every session. There is no switch, nothing runs the host, and nothing can
record: the last commit that holds the host and a recorder is the one titled "Correct what the review of slice 1
found in the recordings of the Node host".

- A recording holds the run's command, standard input and environment, a digest of each path under pytest's
  directory that these or the files given to the command name and of all that is under it (files with their modes,
  links, directories), and what the run answered in full: exit status, output, what it wrote and removed there and
  the files it wrote directly beside. Places are written `<tmp0>`, `<tmp1>`, ... (a test's directories, in the order
  they are named), `<base>`, `<repo>` and `<python>`, so a recording names no machine
  (`test_no_recording_of_the_host_names_a_machine_or_this_one`). The inputs are digests, not contents: a run that is
  not found is told which names differ in the nearest recording of the same command, and no more.
- Which runs are the host's: a driver of the repository that a recording names (they were in `tests/service/parity`),
  and a driver a test writes into its temporary directory or an inline script whose text loads the host. Any other
  run of `node` runs as it is.
- A run is found by the digest of what it could see. A run whose keys are those of another session (a key of 0.x
  holds absolute paths, the interpreter's among them) is found by its shape: the same request with every 64-digit
  hexadecimal value numbered in the order of first appearance. The recorded values of the request are then replaced
  by the values of now wherever the answer holds them. Two recordings of one shape answer nothing.
- A key the host computed itself stays the key of the session that recorded it. Where a test compares answers that
  hold one, it compares `keyless(...)` of both sides, which leaves the 64-digit values out.
- 48 of the 63 recordings gave the same answer in two recording runs. The other 15 gave the same exit status and
  output and differed only in what the host wrote: times, random ids (also as the names of job directories),
  durations, and in the queue's operations log the order and the states that timing gives, all of which the tests
  mask. The last run that held the host to every recording passed on 2026-12-10.
- On another platform a test that needs a recording is skipped (decision F6 of the plan). The tests that ask what
  Node does (`node_generation`: the sort's insertion limit, the wording of one error) are told what the recording
  Node did, since the recorded answers are that Node's.
- A replay does not depend on the length of pytest's directory. Four roots whose answer did, because Node cuts an
  inspected path at 128 characters, are in the recorded run and are not compared.
- `EEG_NODE_RECORDINGS_LOG=<file>` writes a line per run of `node` (replayed, replayed by shape, missing, ambiguous,
  live), which shows whether every recording is still used.
- A test or a fixture that is changed so that a recorded run sees something else loses its recording: the failure
  says so. The comparison with the host is then over for that test; what it asserts about the Python service has to
  stand without it.

`tests/test_node_recording.py` tests the replayer without Node; it makes its own recordings from a function that
stands in for the host. The host's command line has its own recordings (`tests/cli/recorded`,
`tests/cli/cli_support.py`), and its request normalizers theirs (`tests/schema_parity/formats.json.gz`).

## Node test map

Exit criterion 3 is that every Node test is ported or mapped. `node_tests.toml` has one entry per `test(` /
`dataTest(` call site in the `webapp/scripts/check-*.mjs` files that import `node:test`, keyed by file and title,
with its disposition: `P` with the Python `target`, `C` with the format-parity `mirror`, `D` with a reason R1-R7,
`N`, `E` or `CLI` (the docstring of `test_node_test_map.py` defines them). While phase 2 ran, a site could also be
`pending` (with the `slice` and `module` that would port it) or `NA` (stays in Node, adapted in slice 10).
`[scripts]` lists the opt-in live and Playwright scripts with the slice that retargeted them and, in their notes,
what they need and how they fared against `eeglayoutlab serve` in slice 10.

`test_node_test_map.py` reads the scripts with a small JavaScript lexer and fails on an unmapped or stale site, a
target or mirror that is not a test pytest collects (named without a parametrized `[id]`; a target in
`tests/service/`), a mirrored format still without a Node generator after its slice, and a pending or `NA` entry of
a finished slice (`SLICES_DONE`). Every slice of phase 2 is done: `SLICES_DONE` is 10, its last slice, and
`test_phase_2_left_nothing_pending` fails on any `pending` or `NA` entry. A Node test that is renamed, moved or
removed changes its entry in the same commit. `python tests/service/test_node_test_map.py` prints the counts (862
sites in 97 files: P 196, C 16, N 566, D 80, E 4).

## Guards

`test_guards.py` keeps Python's `json` out of the service's code (`jobs`, `server`, `core`, `figures`, `cli`,
`adapters`, `workflows`, `compat`; except the OpenAPI writer, the library's private index and two modules of the
science core that came from `compact_eeg`, whose JSON is the science's own: the text a localization noise stream's
seed is derived from, and a benchmark command's output) and keeps `os.path` out of the identity module. Until phase 4 it also compared
`identity_inputs.json` with every file the service's hand-kept lists hashed into a request key; the lists and that
file left in slice 5. What a key hashes of the code is now the import closure of its worker:
`tests/test_worker_closure.py` compares the manifest `src/eeglayoutlab/workers/closures.json` with the closure
computed from the sources (a stale manifest fails), checks that no closure holds a module of the service and that
the science package and the service give the same digests for every worker. After a change of imports that a
worker reaches, update the manifest in the same commit:

```sh
PYTHONPATH=src python -m eeglayoutlab.workers.closure --write
```
