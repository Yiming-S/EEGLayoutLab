# 0001 phase 4 — One service, one package, one identity: the way to 1.0, in slices

- **Status:** accepted on 2026-12-10 with every recommended default (decisions F1–F13); slices 0 to 16 done on macOS arm64 (2026-12-13): a release candidate 0.4.0; public up to the plan of slice 15, 72a9aeb, the rest local; the tag and the release are the maintainer's
- **Date:** 2026-12-10
- **Design:** [0001 — Local-first application](0001-local-first-architecture.md), phase 4 and decisions 3, 7, 8, 9; [0003 — The identity change at 1.0](0003-identity-at-1.0.md), sections 1–7 and the amendment of 2026-12-10; [phase 3 plan](0001-phase-3-plan.md) and [plan 0005](0005-k-channel-workflow-plan.md), rules for every slice

## Context

0.3.0 holds two Python packages and two services. `src/compact_eeg` (46 modules, 14,395 lines) is the science and its workers; `src/eeglayoutlab` is the service, the command line and, since December, the sorted layers (`compat`, `core`, `adapters`, `workflows`). The frozen Node host (`webapp/server`, 44 files) is kept only as the reference that the Python service is compared with.

Four things are left of the restructuring, and each of them edits a file that is hashed into cache keys:

1. `compact_eeg` moves into `eeglayoutlab`, and the identity rules become one rule per kind of input (0003).
2. The thread and process settings leave `workflows/design_evaluation.py`, which sets four thread variables and `sys.dont_write_bytecode` when it is imported; only then can there be a public Python API (`eeglayoutlab/api.py`).
3. The internal science types.
4. The metric and simulation modules are grouped by what they do.

Decided on 2026-12-10: they are done together, so that every key changes once. That is the 1.0 identity change of 0003, and 0003 places it "in phase 4, after the Node host is removed". This plan is therefore phase 4 of 0001 and the whole of 0003, in slices that each leave `main` passing.

## What exists (facts behind the slices)

- **Keys.** Every key is `sha256(stringify({request, identity}))`. The identities hash hand-kept lists of repository paths (`DESIGN_WORKFLOW` 14 files, `DESIGN_CODE_FILES` 9, `RADIUS_WORKER_CODE` 23, the head, joint, reception and prior lists), pointer files, and for design, editor and reception v2 the absolute path of the native interpreter. Reception v2 hashes an object that holds the absolute prefix and the path of every hashed file. Records are in `R/results/v2/<kind>_jobs`.
- **Workers.** The service runs `python -u R/scripts/<name>.py` with `cwd=R`. Nineteen scripts put `R/src` on the import path themselves; five replace themselves with a `compact_eeg` module in `sys.modules`. Fourteen scripts are hashed into keys. The package hashes its own paths in six modules, and `workflows/paths.py` finds the root by its own position.
- **Installed form.** The conda build installs `eeglayoutlab` alone and copies `src/compact_eeg`, `scripts`, `configs` and `examples` into `share/eeglayoutlab/root`.
- **Node.** Seventeen Python test files are named as comparisons with the Node host (`NODE_COMPARISONS`), and more hold single comparisons or key snapshots made under its rules (`frozen_node_rules`); `checks.yml` and the push gate run them and 101 `node:test` scripts, and `data.yml` runs the key comparison on real data. The five drivers of `tests/cli/parity` compare the Python mirrors with the interface's TypeScript, not with the host, and stay; eleven command-line tests go through the host's command line (`webapp/scripts/eeglayoutlab.mjs`) and do not.
- **Guards of today's identity.** `tests/test_code_closure.py`, `tests/service/identity_inputs.json` (77 files), `PREVIOUS_SEARCH`, key snapshots in the head-search and personal-head tests.
- **The move in numbers.** About 165 import lines and 29 dotted strings in tests, 216 path strings in 42 test files, 50 import lines in scripts, 34 inside the package, and path strings on about 26 lines of `src/eeglayoutlab` and 49 of the webapp outside the host.
- **Data packages.** All 15 declare `accepts_code >=0.2.0,<1.0.0`; the store and the installer enforce it.

## Rules for every slice

1. **Same numbers.** A slice that touches code a worker runs repeats the request suite of slice 0 and compares with its baseline bit for bit, on this Mac. A slice says in its result what it could not compare.
2. **One thing at a time.** A slice moves files or changes behaviour, not both. Moved definitions are compared with their old text; every top-level statement of an old module is found in the new ones.
3. **Old import paths are run before and after** where they still exist, on the same inputs, including absent and damaged inputs.
4. **`main` passes after every slice:** the push gate, then one independent review, its findings reproduced and fixed, then a local commit. Nothing is pushed without the maintainer's word.
5. **Keys.** Until slice 14 the identity schemas keep their names and key values change as files change; no release is made in between. Slice 14 changes every schema to `/2` once.
6. **The plan is the record.** Each slice ends with "Result: done on …", what was checked and what was left open.

## Slices

| # | Stage | Slice | Usable afterwards | Size |
| --- | --- | --- | --- | --- |
| 0 | — | The last 0.x: request suite and baseline | Every later slice can prove the numbers are unchanged | medium |
| 1 | A | What the Node comparison proved, kept without Node | Response bytes and messages stay pinned by files in the repository | large |
| 2 | A | The Node host and its tests leave | One service implementation; CI needs Node only for the interface | large |
| 3 | B | Workers as modules | `python -m eeglayoutlab.workers.<name>`; thread and process settings in the worker entries only | large |
| 4 | B | Importing the science changes nothing in the process | `design_evaluation` and the reception provider set no variable at import or call | medium |
| 5 | C | Code identity from the import closure | No hand-kept file list; a module added to a worker enters its key by itself | large |
| 6 | D | The science moves: metrics, geometry, search, evaluation, simulation | `eeglayoutlab.core.*` holds the numbers; `compact_eeg` holds use cases and model data only | large |
| 7 | D | The use cases and the model data move | No `compact_eeg`; `eeglayoutlab.workflows`, `forward`, `adapters` | large |
| 8 | D | The internal types, where values cross a layer | A layout, a forward input, a search outcome and an evaluation result have one meaning each | medium |
| 9 | E | Data identity by package content | A key names the packages a request uses by their content digest; no pointer file in a key | large |
| 10 | E | Runtime identity, the platform, no absolute path | The same key in a checkout and in an installation, at any path | large |
| 11 | E | Records and caches in the data directory | `<data dir>/results/<kind>/<key>`; references by `{kind, key, sha256}` | large |
| 12 | E | 0.x records, read only | Old results are listed as 0.x and are never a cache hit | medium |
| 13 | E | No scientific root for users | Nothing under `share/eeglayoutlab/root`; configurations and model inputs are package data | medium |
| 14 | E | Every identity schema to `/2`, and the key matrix | The keys of 1.0; a test for each thing that must and must not change a key | medium |
| 15 | F | The public Python API | `eeglayoutlab.api`: the use cases that run in the caller's process, with no effect on it | medium |
| 16 | F | Documentation, release notes, version 1.0.0 | A release candidate | medium |

### Slice 0 — the last 0.x: request suite and baseline

- The suite existed for the most part: `tests/regression/k64_baseline.py` (plan 0005, slice 0) runs 111 cases through the command line and the root's workers as the service runs them, on a scratch clone of a scientific root: 12 searches, 34 evaluations (noise models, a conductivity scenario, another head, position offsets, robustness), 20 electrode edits and 45 signal simulations (v1 and v2). It compares within a relative 1e-12.
- `tests/regression/phase4_baseline.py` runs those cases and seven more, the request kinds that file lacks: the field objective; two decimal minimum spacings on either side of a layout's own (7.2 and 7.4 mm, where the 4 mm search leaves 7.28 mm: rounded to a whole millimetre in either direction, one of them would give the other's layout); a search on another head; a joint search over two heads, with the numbers of each head; and a data prior in a search and in an evaluation. It compares with tolerance 0.
- `tests/regression/phase4-baseline.json` keeps the scores of the tree at 0.3.0 before any worker changes, and the two input files the new cases use; keys, code digests and timings are not in it.
- `tests/regression/test_phase4_baseline.py`: the file checks always run (every case as defined, tolerance 0, and the 111 shared cases equal to `k64-baseline.json` bit for bit); the rerun needs `EEG_REGRESSION_ROOT`, the native runtime and macOS arm64.

**Result: done on macOS, 2026-12-10.**

- The 111 recorded cases pass on the tree of today (3 min 50 s), and their numbers are the recorded ones bit for bit, not only within 1e-12. They were recorded from 2026-11-28 to 2026-11-30 (the file names version 0.2.0): the restructuring of December changed no number in a search, an evaluation, an edit or a simulation.
- The cases were captured and run again in full, bit for bit. Each time a case was replaced after review, the capture was repeated and the unchanged cases kept their bits (115 of 115 the last time); the new cases were run again and matched (8 of 8 with the search they evaluate).
- A full run takes about five minutes.
- Review fixes: the first decimal-spacing case (7.75 mm) gave the layout of the 8 mm case and so showed nothing, replaced by the two above; the joint search recorded its summary only, now each head; the input files are recorded; the rerun is marked for the native runtime and macOS arm64. In this plan: decision F8 (the range is in the manifests), what 0003 requires and three slices did not say (slices 3, 9, 13, 14), and five wrong counts.
- Left open:
  - Linux (decision F6): no file was captured there. The baseline is bit for bit on macOS arm64 with the bundled runtime only.
  - Not in the suite yet: the examples compared exactly and a study as a whole (both before slice 3 changes a worker); a personal head; a search that proves no layout exists.
  - The scratch clone is the author's (`artifacts/`, not in the repository); another machine needs its own clone with the heads.

### Slice 1 — what the Node comparison proved, kept without Node

What exists (counted on 7a08981): about 203 test functions run Node, in some 150 processes a run, through 20 launchers and 30 drivers. They are of six kinds, and each kind has its own answer.

| Kind | Where | What becomes of it |
| --- | --- | --- |
| The host's request normalizers on a corpus (10,342 variants of 11 formats) | `tests/schema_parity`, the request tests of `tests/service` | Recorded: `tests/schema_parity/formats.json.gz`, the host's outcome of every variant; the tests read the file |
| V8 and the Node runtime itself (number formatting, key order, the sort, `util.inspect`, `fs` and `path`) | `tests/schema_parity/reference.mjs`, `fs.mjs`, `test_nodepath`, `test_jsjson_*` | Stay live: they need `node`, which the interface keeps, and nothing of the host. (The messages of `test_library_messages` come through a driver that loads the host, so they are recorded whole with the service, the runtime's own wording in them) |
| The interface's own code | the five drivers of `tests/cli/parity`, `webapp/contracts` | Stay live |
| The host's command line (11 tests) | `run_node_cli` | Recorded: the files it writes for fixed inputs |
| The host's service: responses, stored records, messages, most of them with keys or record ids in them | routes, run paths, library, catalogs, bundle, projects, studies, annotations, delivery, legacy import, storage, queue, worker, health | Recorded, each run of a driver whole (part 3). A run whose input holds keys of another session is found by its shape; where the compared answers hold a key the host computed, the 64-digit values are left out of the comparison on a replay. Five route tests in which everything follows from such a key, and three that see their session, cannot be kept and are listed for slice 2 |
| Keys, identities and their inputs | `test_key_parity`, the identity comparison of `test_studies`, key snapshots | Listed for deletion in slice 2 with what each guarded; slice 14 gives the keys of 1.0 their own tests. (`test_runtime_digest` and `test_fingerprint`, first counted here, compare no key of a session and are recorded with the service) |

- A recorded file is generated with Node at a commit that has the host, by a command the test module names. For the normalizer corpus and the command line, a test holds the host to the recording on every run while the host is there. For the service nothing does so by itself: `EEG_NODE_RECORDINGS=verify` is run by hand, and was run over everything before slice 2 (part 3).
- No recording holds a path, a user name or a host name of the machine that made it. The corpus and the command line's recordings hold no time, port or random id either. The service's recordings hold what the host wrote as it wrote it, so the times, the random ids and the CSRF token of the recorded host process are in them (that process existed for one test); the tests mask these on both sides, as they did against the live host.
- In parts, each a commit: the normalizer corpus; the command line; then the service by area.

**Part 1, the normalizer corpus: done on macOS, 2026-12-10.**

- `tests/schema_parity/formats.json.gz` (405 KB; 13.4 MB of JSON) records the host's outcome of all 10,342 variants; `record_formats.py` writes it from `generate.mjs --formats`, with the same bytes each time.
- `tests/schema_parity_support.py` reads the recording; `generate.mjs --reference` gives the corpora of V8 and the runtime and loads nothing of the host.
- Two tests: the recording is whole (no Node needed), and, while the host is there, the host run now gives the recorded bytes.
- The 39 tests that read the corpus, and the key comparison that takes its requests from it, pass on the recording (push gate, 144 s).
- The review of the slice is made once, at its end.

**Part 2, the host's command line: done on macOS, 2026-12-10.**

- `tests/cli/cli_support.py`: every call a test makes through `run_node_cli` is recorded in `tests/cli/recorded/<module>/<test>.json` (11 tests, 960 KB): arguments, exit status, output and each file written under the test's temporary directory, with the temporary directory, the checkout and the interpreter written as `<tmp>`, `<repo>` and `<python>`. `EEG_NODE_RECORDINGS=record` writes the recordings, `replay` answers from them; by default, with Node and the host there, the host is run and must answer as recorded.
- Three tests hold values that depend on where they run (cache keys and identity digests, which hold absolute paths; a fake worker's digest of a recording's path). The recordings keep `<varies>` there, and a replayed comparison masks both sides (`VOLATILE`, `tree_bytes`); with the host running, the two sides are compared whole, as before. Those keys are compared nowhere once the host has left.
- The 21 tests of the four files pass recorded, held to the recordings twice, and replayed, here and in the gate's own checkout with another interpreter; the push gate passes (151 s).
- A recording names its platform (macOS arm64). On another platform the host is run and not held to it, and a replay is skipped: the host's answers hold a worker's numbers and the runtime member that macOS leaves out. Until the recordings are also made on Linux (decision F6), they pin macOS. The check of part 1 compares messages only under the Node version that recorded them, since another version may word one differently; variants, acceptance and canonical texts are compared under any.

**Part 3, the host's service: done on macOS, 2026-12-10.**

- `tests/node_recording.py` records at the one place every service comparison passes through, `subprocess.run(['node', ...])`; `tests/conftest.py` installs it for the session when `EEG_NODE_RECORDINGS` is `record`, `verify` or `replay`. A run that loads the host is kept whole: command, standard input, environment, the paths under pytest's directory that these or the given files name with all that is under them (files with modes, links, directories), and the answer: exit status, output, what was written and removed there and the files written directly beside. Places are `<tmpN>`, `<base>`, `<repo>` and `<python>`. A run that loads nothing of the host (the corpora of V8 and the runtime, `fs`, the interface's own code) is never recorded and always runs.
- 64 recordings of 23 driver files and 2 inline scripts (5.8 MB, `tests/service/recorded/<aa>/<address>.json.gz`), started by 52 tests or their fixtures in 24 files, made on macOS arm64 under Node 26.5.0 (`recorded/PLATFORM`, `recorded/NODE`). 49 gave the same answer in two recording runs. The other 15 gave the same exit status and output and differed in what the host wrote: times, random ids (also as names of job directories), durations, and in the queue's operations log the order and states that timing gives, which the tests mask (checked by running the 13 files concerned twice: with times, ids and numbers masked, only that log still differs in a kept recording).
- Keys. A key of 0.x holds absolute paths, the interpreter's among them, so a fixture with records under their keys is literally another input in every environment. A recording has a second address, its shape: the request with every 64-digit hexadecimal value numbered in the order of first appearance, the named paths walked in an order that does not depend on the values. A run with no recording at its literal address is answered from the one recording of its shape, the recorded values of the request replaced by those of now (two recordings of one shape answer nothing). A key the host computed itself stays the recording session's: `keyless()` leaves the 64-digit values out of a comparison on a replay and compares whole while the host runs. It is used in one test.
- Checked: recorded twice with the host (24,757 passed each time); replayed in the checkout with no failure (19,791 passed); replayed in the push gate's own checkout with another interpreter, where every such key differs, with no failure (19,893 passed with the command line's tests; 65 runs answered, 63 at their literal address and 2 by shape, every one of the 64 recordings used and none missing). The push gate passes (152 s). A test checks all three sets of recordings for a home or temporary directory of any machine and for the home directory, user name and host name of the machine it runs on.
- The recorder is tested without Node, a function standing in for the host (`tests/test_node_recording.py`; the counts after the review are below). Writing those tests found that a read-only directory opened during a replay kept the wrong mode; checking the recordings found that a path given on standard input or in the environment was not made neutral (one recording, never committed, held the temporary directory with the user's name). Both are corrected and tested.
- What cannot be kept, and leaves in slice 2 (`HOST_SESSION_TESTS` of `tests/conftest.py`; skipped on a replay):

| Test | What it guarded | Why no recording serves |
| --- | --- | --- |
| `test_compute_routes`: the design, the editor and the reception routes "answer and write as Node does" | Every answer of the step lists (submit, look up, cancel, export, library, refusals) and the record trees, byte for byte against the host's composed service | Every answer and record holds the key the host computed; records are stored under it; digests and byte counts of texts that hold it follow from it. In another environment nothing of that compares, with or without the values |
| `test_project_routes`, `test_study_routes`: the routes "answer and write as Node does" | The same for research projects (with deliveries and snapshots) and robustness studies | The same; the project steps also read files whose integrity digests cover such keys |
| `test_design::test_run_path_writes_the_bytes_and_reports_the_states_of_node[managed]` | The run path with a managed interpreter: views, spawn arguments, record bytes | Its key holds the temporary path of the session (the other 19 cases of the test are kept) |
| `test_studies::test_identity_equals_node` | Case keys and `identity_sha256` of studies against the host's | A comparison of keys alone |
| `test_service_reconciliation`: the actual Node inspector reads a legacy queue | That the host's read-only inspector accepts a queue of the old layout without starting anything | The inspector runs while the service holds `acquiring.lock`, which names the process and the time |
| `tests/service/test_key_parity.py`: 18 tests, 4,959 cases | Keys, identity texts and admission texts against the host's, on synthetic and real roots | Comparisons of keys alone. The five tests of the file that run no host are not listed and stay |
| `test_library_messages_parity[pointer-nul-quote, -quotes, -backtick, -long]` | The message for a pointer path with a NUL byte: how Node quotes the inspected path and cuts it at 128 characters | The cut depends on the length of pytest's directory, the host's and the service's alike (the other 23 cases are kept). It is the runtime's wording, not the host's: slice 2 compares it with plain Node instead |

Not recorded at all, and leaving with the host as well:

| Tests | What they guarded | Why |
| --- | --- | --- |
| Seven comparisons on a real installation, run only with `EEG_KEY_PARITY_ROOT` (the data tier of CI): `test_real_root_catalog_parity`, `test_real_root_library_parity`, `test_real_root_bundle_parity`, `test_real_root_library_routes_parity`, `test_the_installations_projects_read_as_node_reads_them`, `test_the_installations_queue_directory_imports_as_node_lists_it`, `test_the_real_inspector_gives_nodes_digest`. (An eighth, `test_all_30_actual_strict_area_records_...` of `test_radius`, was listed here by mistake: it runs the interface's `lab-workflow.ts`, not the host, and stays) | That on real data the service lists, reads and digests what the host does | A recording would hold the installation: its records, paths and 45 GB of inputs by digest. The same reads on synthetic roots are recorded |
| `test_fingerprint::test_bare_names_are_searched_as_execvp_does_off_macos` | The interpreter lookup against the host on Linux | Runs on Linux only; the recordings are macOS's |
| Seven tests that read the host's source text: `test_health::test_mask_codes_are_nodes`, `test_access` (write messages, fallback messages, body limits), `test_bundle::test_messages_are_nodes_verbatim`, `test_runtime_digest::test_constants_are_nodes`, `test_service_backup` (the inventory of the server's Python dependencies). (An eighth, `test_fingerprint::test_probe_is_nodes`, was found in slice 2) | That messages, limits and constants of the service are the host's, letter for letter | They read `webapp/server`, which leaves. Slice 2 writes the values they read into the tests as literals, or lists the test |

- This is less than the table above promised when the plan was written ("the key members are masked and the rest recorded"): for the five route tests that was tried and does not hold, because the answers differ in more than the values (lengths, digests of texts that hold keys, the order of records listed by key). Until slice 2 they still run against the host itself on every run. What they guarded in the routes is not pinned by a Node comparison afterwards; the same-numbers suite of slice 0 and the service's own tests remain.
- For slice 2, found here and by the review: with the drivers gone a run of the host can no longer be told by its script's text (54 of the 64 recordings name a driver of `tests/service/parity`), so a replay has to tell it by the recorded command; the recorder then only replays (`record`, `verify`, the list of tests and the switch to run them all leave with the host). The replayed tests carry `needs_node` and would be skipped on a machine without Node, although a replay runs none: the mark comes off them. `tests/service/parity/fs.mjs` and `static_requests.mjs` load nothing of the host and stay. Whether the replayed tests need Node's identity rules (`frozen_node_rules`) is settled there by removing them and replaying.
- On Linux nothing of this is checked: a replay is skipped there (decision F6).

**The review of slice 1 (one independent reviewer, 2026-12-10).** It found no way for a replayed test to pass on a wrong answer, no machine's path or name in any recording, and every recording reproducible byte for byte from its content. It found, and these are corrected:

- Four replays depended on the length of pytest's directory (the four cases above; reproduced with another `--basetemp`, which is what the push gate uses). They are listed; the other files replay under a shorter and a longer directory.
- The recordings are Node 26.5.0's and nothing said so, while the tests asked the installed Node what its sort and one of its messages do. `recorded/NODE` now holds that Node's answer, a replay gives it to the tests, and another Node may neither add recordings nor be held to them.
- `verify` failed on files beside a named path that the run had not touched, and held a recording that is not repeatable to nothing. It now compares those files before and after, and holds every recording to its exit status, output and removals. Run over everything with the host: see the result below.
- `record` on another platform would have mixed two platforms' answers; it refuses.
- The whole-file entry for the key comparisons also skipped five tests that run no host; the entry now names the 18 that do.
- A run that is not found is now told which recorded names differ in the nearest recording of its command (the recordings hold digests of what a run saw, not the contents; the README said otherwise).
- The losses in the second table above were written nowhere.
- A test of the recorder passed for the wrong reason, and none passed a working directory or verified with a file beside a named path. Corrected and added (27 tests; 44 deliberate defects in the recorder are each noticed).
- Statements of this section that were wrong: the count of kinds and of drivers, the size of the corpus, which comparisons stay live, which are listed, and that no recording holds a time or a random id.

After the corrections, on 2026-12-10: `verify` over the service's and the command line's tests with the host running passed (24,869 passed; the 49 repeatable recordings answered the same in every member, the 15 others in exit status, output and removals; 13 runs of the listed tests have no recording and were not held). The replay passed in the checkout under a longer base directory (19,903 passed) and in the push gate's checkout, with its interpreter and under its base directory (19,898 passed), all 64 recordings used in both and none missing. The push gate passed (145 s).

Left as they are, and known: `keyless()` leaves out every 64-digit value, also those a replay by shape has already replaced, so it does not tell which key is which (one test). In one command-line test the digests of the real EDF file are masked together with the ones that vary. A command-line recording is found by its test, the order of its calls, the arguments and the environment, not by the contents of its inputs: a changed input shows as a failed comparison, not as a missing recording.


**Result of slice 1: done on macOS arm64, 2026-12-10** (commits 2c4e79e, fc07a10, c5b62e1, ee3e6ac and the corrections after the review). What the host answered is in three sets of recordings: the request normalizers (10,342 variants of 11 formats), the command line (11 tests) and the service (64 runs). What could not be kept is in the two tables of part 3. Nothing of the recordings is checked on Linux (decision F6), and nothing since c701ebf has run in CI.


### Slice 2 — the Node host and its tests leave

- Removed: `webapp/server`, the host's command line and example runner, the drivers of `tests/service/parity` that load the host, and the `node:test` tests that need the host. `node-host-freeze` keeps the host. (CI and the push gate find the interface's test scripts by their names, so no step of theirs had to go; the data tier's step keeps its tests of the stored records.)
- The Python rules that exist only to equal Node (0001 phase 2, B1–B25) are listed; none is changed here.
- Documentation: architecture, contributing, changelog.
- Corrected while doing it (2026-12-10): `frozen_node_rules` and `NODE_COMPARISONS` were to leave here and stay (see part 1). The offline reconciliation tool for the host's queue (`scripts/reconcile_service.py`) loads the host through `scripts/inspect_service_reconciliation.mjs`; the plan did not name it, 0001 phase 2 kept the hosted operations tools "until phase 4", and the service's `recover()` at startup has replaced it. It leaves with the host, and the tag keeps it. If the maintainer wants it kept, the inspector has to be written again in Python, which is new work.

**Part 1, the tests answer from the recordings: done on macOS, 2026-12-10.** After it no Python test runs the host.

- `tests/node_recording.py` only replays, and is installed for every session: no switch. `record`, `verify`, the list of tests that could not be replayed and the switch to run them are gone; the last commit that can record is the one titled "Correct what the review of slice 1 found in the recordings of the Node host". A run is the host's when a recording names its driver (whether or not the file is still there), or when a driver in pytest's directory or an inline script loads the host. Recordings are made for the replayer's own tests by a helper in `tests/test_node_recording.py` (23 tests). The command line's recorder (`tests/cli/cli_support.py`) only replays too, and the test that ran the host's normalizers against the recorded corpus is gone.
- Node's identity rules stay. Without `frozen_node_rules`, 119 of the comparisons with the recorded answers fail (53 failed and 66 errors in one run: the run paths, the library, the catalogs, the bundle, the routes, the command line, and the three key snapshots): the recorded answers are Node's, and the Python side has to compute identities as Node did to be compared with them. `NODE_COMPARISONS` now lists the tests that compare with recorded answers, and five step lists written for Node's rules. Both leave when the recordings do, with the identity of 1.0.
- The `needs_node` marks stay as they are. A machine without Node skips the replayed comparisons with the live ones, as it skipped both before; CI and a development checkout have Node, which the interface needs. Taking the mark off the replayed tests one by one (about 250 marks) was judged not worth the risk. The mark also stays on eleven tests that now run neither Node nor a recording: they read the request corpus, which is put together with the reference part that Node generates. A run of plain Node on a machine without it is now skipped where it would have failed.
- What became of the tests that slice 1 listed. Much of what was listed as leaving is kept, because most of those tests assert things about the Python service that never needed Node:

| Tests | What became of them |
| --- | --- |
| The four "variants reach their branches" tests of `test_key_parity` (design, radius, editor, reception: what each broken or odd root makes of a request, about 150 assertions) | Kept. Their fixtures now compute the service's outcome of every case where they ran the host; one assertion named a field only Node's raw failure had |
| Electrode names never enter the request, the worker input or the key; a source declaration cannot change the normalization, the context or an annotation's id; the atlas and its definition enter the v2 code identity of the requests that name a region definition and of no other | Kept, on the Python side alone |
| The five step lists "answer and write as Node does" (design, editor, reception, project, study routes) | Kept as runs of the steps on the Python application. What each of their 385 steps reaches (its status, and the refusal's message or the job's kind, state and message: 160 refusals, 114 job states) is held to `tests/service/steps_reached.json`, written while those answers equalled the host's; for the editor and reception also the records listed, the saved results and the record counts. The bodies beyond that, and the record trees, are no longer compared with anything |
| On a real installation (`EEG_KEY_PARITY_ROOT`): every stored reception cache read back; the real runtime inspector's digest per environment; the import of the installation's queue directory, which is only read | Kept without the host's side, and run here on the regression root |
| The eight tests that read the host's source (seven listed in slice 1 and the interpreter probe) | Seven hold the values as literals, read from the source before it left: mask codes, body limits, the refusals of a write (now held against the service's own constants), the constants and messages of the runtime digest, every non-ASCII text of the bundle with the limits of its script, the scripts the host started, the probe's lines. One only checked that fallback messages were spelled as in the host's files and is removed; the routes' own tests hold those messages |
| `test_design` run path, case `managed`; `test_library_messages_parity`, the four `pointer-nul` cases | Not compared; they stay in the recorded runs. The wording and the 128-character cut for a NUL path are compared on fixed strings by `test_inspect_and_nul_paths_are_nodes`, so slice 1's note that slice 2 would compare them with plain Node is not needed |
| Removed: the comparisons of keys, identity texts and admission texts case by case (`test_key_parity`, `test_radius_key_parity`, `test_envelope_prepare_parity`, `test_editor_context_parity`, `test_reception_context_parity`: 4,946 cases), `test_node_constants_match`, their four real-installation counterparts, `test_studies::test_identity_equals_node`, five real-installation comparisons of the library, catalogs, bundle, routes and projects, `test_fingerprint::test_bare_names_match_node` (Linux only), and the actual Node inspector of the reconciliation | Nothing of them can run without the host. The library of a real installation is still read by the strict-area test and the stored-records test |

- Checked: the whole Python suite, 51,976 passed and none failed; every one of the 64 recordings is used, and the runs of `node` that remain are the interface's drivers and the references of the runtime (`fs.mjs`, `static_requests.mjs`, the corpora), none of the host. The three real-installation tests pass on the regression root.
- Found by the push gate, which now replays on every run: a recording does not hold the environment a run inherits, and one comparison depends on it (the stub runtime inspector reports the process's `PYTHONPATH` and `CHOICE`; the host was recorded with `PYTHONPATH=src`, the gate runs without). The Python side of that comparison is now given the recording session's two values, and it passes with the variable set, unset and set otherwise. The replays of slice 1 in the gate's checkout had been started by hand with the variable set, so they did not show it; the gate's own run is the check from here on (114 s). Whether another recorded answer depends on an inherited variable that differs in CI on macOS is not known until it runs there.


**Part 2, the host leaves: done on macOS, 2026-12-11.** 116 files of 17,082 lines are removed, and about 3,600 lines more from files that stay.

- Removed: `webapp/server` (44 files, 6,289 lines); in `webapp/scripts` the host's command line (`eeglayoutlab.mjs`), eight modules that only passed on to the host, `probe-service.mjs` and `library-moderation.mjs`; `examples/run-examples.mjs`, the example runner on the host's command line; the 18 drivers of `tests/service/parity` that load the host (`fs.mjs` and `static_requests.mjs` stay); the 12 format modules of `tests/schema_parity/formats` and `record_formats.py` (`generate.mjs` now writes the reference corpora only, the same bytes as before).
- The `node:test` scripts were sorted test by test: a test leaves when it needs the host, that is when its statement, or anything it uses, imports or loads a module of the host (found with the TypeScript parser on the scripts as they were). 23 scripts whose every test needed the host are removed. 19 scripts held both kinds: the tests that need the host and what only they used were taken out, and the others stay and pass. Five of the tests that stay called a host function in passing (a normalizer, a guard, or the host's objects to make a fixture): the calls are gone, and one fixture now holds the annotation the service gives, read from the host before it left.
- Thirteen tests that need the host also held assertions about the interface alone, and those halves are kept as tests of their own: the key the browser builds for a reception request (`sourceKey`) against the canonical request, for the 63 region subsets, the atlas definition and the legacy keys; the placement choices and their links; the request the decision page builds with a prior, with robustness, with names and with a source declaration; the request keys of the allocation, objective and electrode-count options; the export of a stored source declaration; the project choices of name variants. Where such a test asked the host's normalizer for the canonical request, it now reads the recording of that normalizer (`webapp/scripts/helpers/recorded-normalizers.mjs`, over `tests/schema_parity/formats.json.gz`); a request the recording does not hold has no answer, and those assertions are gone.
- The interface's unit tests: 687 pass in 78 scripts. The Node test map (`tests/service/node_tests.toml`) lost the 294 sites of the removed tests (196 ported to Python tests, 14 mirrored, 80 dropped, 4 of the host's structure), gained the 13 kept halves, and holds 644.
- Six live checks (`check-app-live.mjs` and five others) ran the host's validator on each result the Python service answered. The calls are removed and the checks stay; they were checked for syntax and lint only, not run against a service.
- `webapp/vite.config.ts` no longer mounts the host (`EEG_NODE_API=1`); `npm start` and `npm run library:moderate` are gone. The development configuration loads with a service named and refuses without one, and the interface builds.
- Beyond what this slice named, because they cannot work without the host and the plan said nothing of them: `scripts/reconcile_service.py` with `scripts/inspect_service_reconciliation.mjs` and its tests (see above), and the three scripts of the atlas cache-warming campaign of the legacy service (`preflight_source_cache.py`, which imports a host module, `precompute_source_cache.mjs` and `test-precompute.mjs`), which their own page already told to run "from the root of the legacy checkout". All are at the tag. `scripts/backup_service.py`, which needs nothing of the host, stays. `check-key-parity.mjs` and `check-key-parity-live.mjs` stay too: they compare with a host that runs elsewhere, and are over when the keys of 1.0 come (slice 14).
- An eighth test read the host's source (`test_fingerprint::test_probe_is_nodes`); it holds the probe's lines as a literal now.
- Documentation: the pages about the hosted deployment (`server-deployment`, `web-operations`, `anonymous-queue`, `task-reconciliation`, `CACHE_PRECOMPUTE`, `security`) say that their commands run in a checkout of the tag; `architecture`, `CONTRIBUTING`, the `scripts`, `webapp`, `tests/service` and `tests/schema_parity` READMEs and the changelog are brought up to date. `configs/deploy` is left as it is: it is the tag's deployment.
- Checked: see the result below.

**The review of slice 2 (one independent reviewer, 2026-12-11).** It found nothing broken by the deletions in code, configuration, packaging, CI or release tooling, every literal equal to the host's source, and no test of the interface's own (`N`) removed. It found, and these are corrected:

- The scripts had first been split by the map's letters, taking every test that was not `N` for the host's. `C` and `P` say that Python has the behaviour too, not that the Node test needs the host: one test that needs nothing of it had been removed whole, and twelve more had lost assertions about the interface alone (`dataPriorLabel`, `placementDesignLink` and the preset counts, `sourceKey`). The split was made again by what a test needs, and the thirteen halves above are the result.
- One recording was of an interface helper (`helpers/service-session.mjs`), taken for the host's by a pattern that matched all of `webapp/scripts`; the test that checks where the helper sends its secrets was answered from it. The pattern also matched a checkout whose own path holds `server`. It now matches only the three ways a script loads the host; the recording is removed (63 remain) and that test runs under Node again.
- Rewritten Python tests that had become weak: a refusal compared with a constant of the test file itself, the five step lists asserting only their length, a bundle test whose docstring promised the script's limits, the atlas rule checked on five requests where it had been over fifty. Each now asserts what it says.
- Helpers that would still run the host for comparisons that are gone are removed.
- Counts in this section that were wrong.

**Result of slice 2: done on macOS arm64, 2026-12-11.** The repository holds one service. Checked on the final state: the whole Python suite, 51,966 passed and none failed (136 skipped, 1 expected failure), with all 63 recordings of the service replayed and 18 runs of Node left live, every one of them a driver of the interface's own code or of the runtime; the interface, lint and type check clean, 687 of 688 tests passed in 78 scripts (1 skipped), build complete; the push gate on a clean checkout of that state, passed in 116 s. Not checked: the six live checks of the interface were not run against a service, the interface was not opened in a browser, and nothing since c701ebf has run in CI or on Linux.

**The rules that exist only to equal Node** (0001 phase 2, B1 to B25; none is changed in this slice). They stay while recorded answers of the host are compared, and each is decided with the identity of 1.0 (0003, slices 9 to 14):

| Rule | What it reproduces | Where |
| --- | --- | --- |
| B1, B2, B21, B23 | V8's key order, number and string spelling; no Python `json` in the service; the three kinds of hash input | `schemas/jsjson`, `compat` |
| B3, B22, B24 | The canonical request of each format; envelope fields out of keys; body bytes counted before decoding | `schemas/*`, `server` |
| B4, B5, B6, B7, B25 | The root and interpreter strings, managed-runtime rows on exact path equality, raw pointer strings as digest keys, POSIX joins, Node's two kinds of real path | `jobs/runtime`, `jobs/identity`, `jobs/nodepath`, `jobs/nodefs`, `jobs/integrity` |
| B8, B11, B12, B17, B18, B20 | Digest semantics per kind, the code-file sets, optional rows and their order, the editor's identity order, study identity hashes, literal record paths in identities | `jobs/identity`, `jobs/editor`, `jobs/studies` |
| B9, B10, B15 | The interpreter fingerprint, thread constants and worker environment, the reception runtime digest | `jobs/fingerprint`, `jobs/runtime_digest`, the workers |
| B13, B14, B16, B19 | Library record bytes, design `cache.json` bytes, publish once, batch `request.json` bytes | `jobs/library`, `jobs/design`, `jobs/records` |


### Slice 3 — workers as modules

- `eeglayoutlab/workers/<name>.py` for each worker the service starts: arguments, the stdin and stdout protocol, the thread variables and `sys.dont_write_bytecode`, set before anything numerical is imported, with the values of today (1 or 2 threads per worker).
- The service starts `python -m eeglayoutlab.workers.<name>`; the five self-replacing scripts and the worker scripts leave `scripts/`, which keeps the maintainer tools.
- Before a worker changes, the suite of slice 0 gains what 0003 section 7 names and it lacks: the examples, compared exactly and not within their 1e-6, and one study as a whole.
- Rule 1 for every worker. Where a worker sets the variables after numpy is loaded today (personal head, data prior inside a radius search), the entry sets them at the equivalent point and the result names the comparison that shows it.

**What slice 3 did (2026-12-11).**

*Before a worker changed* (commit 34d793c): `tests/regression/phase4_baseline.py` gained the four examples, every number of their results compared at tolerance 0, the third of them (one layout on eleven heads) as a study as a whole: its aggregation, each case's summary and each case's result. The 118 cases captured again on that tree were the numbers of slice 0 bit for bit, so slices 1 and 2 changed none; the examples add 3,205 numbers, 2,460 of them the study's.

*The workers.* Twelve are modules of `src/eeglayoutlab/workers/`, under the names the scripts had: `design_evaluation`, `personal_head_evaluation`, `electrode_editor`, `run_local_radius_compute`, `run_head_radius_compute`, `run_shared_radius_compute`, `run_source_reception`, `run_source_reception_v2`, `eeg_data`, `export_history_coordinates`, `inspect_reception_runtime` and `inspect_reception_runtime_snapshot`, with `runtime_identity_watch`, which the last imports. The three scripts that only passed an import on to `compact_eeg` and started nothing (`source_reception.py`, `source_reception_v2.py`, `reception_forward_provider.py`) are deleted; a workflow has one import path. A worker imports nothing of `eeglayoutlab` but its own package.

*How one is started* (`jobs/launch.py`). A worker is named by its file relative to the root, as before, and that name is what its key hashes. A file under `src/` is started as its module, `python -u -m eeglayoutlab.workers.<name>`, with `R/src` first on `PYTHONPATH`; any other file as a script, as before. The path is needed because the interpreter that computes is not the one that serves: in a checkout it is the managed runtime, which has neither package installed. Two more variables make the start what a script's was: `PYTHONSAFEPATH=1` keeps the working directory off the import path (`python -m` puts it first, and the history export is started where the service runs, not in R), and `PYTHONDONTWRITEBYTECODE=1` keeps R free of bytecode (the interpreter compiles the package and the worker before the worker's first line can forbid it). The worker that runs is therefore the file under R that the key hashes, whatever the working directory holds.

Decisions made in the slice, each a departure from or an addition to the text above:

| Matter | Decision |
| --- | --- |
| The two builders the service starts for a personal head (`build_head_package.py`, `build_scalp_node_table.py`) | They stay in `scripts/`. They are maintainer tools as well, documented by that path, with about 900 lines of their own; they enter no key. They become workers when `head_package` and `scalp_node_table` move (slice 7) |
| `scripts/inspect_ernie_cortical_forward.py` | Stays: the design identity hashes it, nothing runs it |
| The scientific root of a worker | Two levels above the `compact_eeg` it imported, as the import path names it, and then its real path (`Path(compact_eeg.__file__).parents[2].resolve()`), where a script took its own place in `R/scripts`. The same tree in a checkout and in the installed form, and still R when `R/src` is a link to another tree; `workflows/paths.py` is not imported for it, so the radius identity gains no file |
| The installed form | R gains a copy of `eeglayoutlab/__init__.py` and `eeglayoutlab/workers/` (`build.sh`, checked byte for byte against the installed package by `run_test.py`). With `R/src` first on the path, the worker that runs is R's copy, which is the one hashed, as the scripts were. The copy leaves with the root (slice 13) |
| The hashed lists | Each names the worker's new file where it named the script, in the same position; the three deleted scripts leave the reception lists and the forward cache's code list. `eeglayoutlab/__init__.py` and `workers/__init__.py` run in every worker and are in no list: they enter with the import closure (slice 5) |
| Records of search versions 8 to 11 | No longer read. Their identities named `scripts/run_local_radius_compute.py`, and by the rule written at `PREVIOUS_SEARCH` a renamed file cannot be put back. The pins are kept at this tree's digests and the mechanism stays, without effect on a real root, until slice 5 removes it as planned |
| The comparisons with the recorded Node host | Run with the workers as the host's scripts: a fifth rule of `frozen_node_rules` (`workers-as-modules`) gives the service the host's names for the eight workers it had, the lists that name them and the entry points a bundle records, and the personal-head worker's script name for the identity snapshots taken when it was one. Four more tests run under those rules: the two comparisons of the runtime digest, the health comparison and one bundle comparison |
| The last bullet above (variables set after numpy is loaded) | Nothing to do in this slice: `design_evaluation` still sets the variables when it is imported, so a radius search with a data prior and a personal head set them exactly where they did. The entry takes that over in slice 4, when the module stops |
| The thread variables of the two inspectors and the history export | They set none, as the scripts set none: the service's environment gives theirs |
| A bundle's `reproduction.entrypoint` | Names the worker module's file |
| `scripts/release_manifest.py` | Takes every file under `src/` as scientific already; its list of scripts keeps the two that remain, and it starts the runtime inspector as the module, as the service does |

**The review of slice 3** (one independent reading of the whole change; every finding was reproduced before it was fixed):

- *The working directory came first on the import path.* `python -m` puts it before `R/src`, and the history export of a bundle is started where the service runs: a `hashlib.py` there was run in place of the real one, and an `eeglayoutlab` there would have replaced R's worker. The start now sets `PYTHONSAFEPATH=1`. It also ends a second effect: the runtime inspector watched R itself with full stamps, so any file created at the top of R ran the inspection again.
- *The radius workers wrote bytecode into R.* Their environment is Node's, without `PYTHONDONTWRITEBYTECODE`, and under `-m` three files are compiled before the worker's first line; the inspector watches those files, so the first search invalidated the runtime digest's memo. The start now sets the variable for every module.
- *A root whose `src` is a link.* Four workers took the tree the link points into as their root, where the scripts took R. The root is now taken from the package's path before links are resolved; the head-search test that has such a root, which had been changed to a copy, has its link again.
- *Tests.* The export's start had no test of its own (it ran only under the Node rules, as a script); five tests of the runtime digest had been moved under the Node rules only because their stand-in was written at a script's path; the worker tests did not start from another directory or look for bytecode; nothing asserted that the records of versions 8 to 11 are no longer found. Each is added or put back: the stand-in inspector is placed by the rules in force, so those five tests start it as a module.
- *Statements.* `tests/service/README.md` and the interface's key-parity helper still named four departures and a reception v1 key that does not depart; `scripts/README.md` said every worker enters a key; a comment of `build.sh` said the workers find the root from their own place. Corrected.

Left as they are, and known: a bundle's `reproduction.entrypoint` names the worker module's file for every record, also one computed when the entry was a script (it says how this version computes it); `designContextRoot` of the interface's test helpers, which nothing calls, still builds a root with the script.

**Result of slice 3: done on macOS arm64, 2026-12-11.** The service and the command line start every worker of a calculation as a module; `scripts/` holds the setup, build and release tools and the two head builders. Checked on the final state: the request suite of slice 0 with the examples, on the scratch root synchronized with this tree, 118 of 118 cases and 4 of 4 examples the recorded numbers bit for bit, and no bytecode written into the root by the run; the whole Python suite, 52,019 passed and none failed (136 skipped, 1 expected failure), with all 63 recordings of the Node host replayed; the push gate on a clean checkout of that state (build, type check, lint, the interface's tests and the 14 shards), passed. Not compared: an evaluation on a personal head (the scratch root has none; its worker sets one thread before numpy is imported, as the import of `design_evaluation` did) and a data-prior fit, which slice 4 adds to the suite before it changes one. Not checked: the conda package was not built, so `build.sh` and `run_test.py` are untried (the tests build the installed tree themselves, with the workers' copy); nothing since c701ebf has run in CI or on Linux.

### Slice 4 — importing the science changes nothing in the process

- The import-time and call-time settings leave `workflows/design_evaluation.py` and `reception_forward_provider.py`; scoped `threadpool_limits` blocks stay.
- From slice 3: where a worker gets its variables from that import after numpy is loaded (a radius search with a data prior, a personal head), the worker's entry sets them at the equivalent point, and the result names the comparison that shows it.
- A test imports every science module in a fresh process and compares the environment and `sys` flags before and after.

**What slice 4 did (2026-12-11).**

*Before the change* (commit 5d82225): the suite of slice 0 gained a data-prior fit, the one path the next paragraph changes that it did not have. It fits a prior from three covariance summaries kept as files (`tests/regression/prior-summaries/`: the cortical model's own covariance on the scratch root's forward fields, which a fit accepts and which makes its held-out check run) and compares the whole file the fit writes. That file rounds its numbers to four to six digits, so this comparison is of those digits, not of the last bit.

*The change.* Three settings left `compact_eeg`: the four thread variables and `sys.dont_write_bytecode` that `workflows/design_evaluation.py` set when it was imported, and the thread variables it set in `native_field` and that `reception_forward_provider._run_native` set. The scoped `threadpool_limits` blocks stay. Who relied on them, and what each has now:

| Process | Before | Now |
| --- | --- | --- |
| The workers of an evaluation, an edit, a personal-head evaluation and reception v2 | One thread from the environment the service gives, and again from the import and the two functions | The worker's entry sets one thread on its first lines (slice 3); the same values at every point |
| The radius and head-search workers, reception v1 | Two threads; none of them imports the evaluation module (the code closure test, `ALLOWED`) | Unchanged |
| A data-prior fit (`eeg_data`, action `prior`) | Whatever it was started with (the command line gives four) until `data_prior.channel_fields` imported the evaluation module, then one. The plan called this "a data prior inside a radius search"; it is the fit, not a search | The worker sets the four variables to one after the fit's module is imported and before it calls the fit. Between that point and the old one the fit imports `scalp_node_table`, `artifacts`, `forward_pilot`, `metrics` and `uuid`, which load no numerical library that was not loaded already. The libraries loaded before (numpy's and SciPy's) keep the threads the process started with, then as now; the variables govern what the fit loads afterwards |
| `scripts/build_head_package.py`, `scripts/build_scalp_node_table.py` | One thread and no bytecode from the import of the evaluation module on | They set the same themselves, a few imports earlier (no library is loaded in between; five to seven fewer bytecode files are written). The head builder's previous digest is in its `SAME_STAGE_CODE`, so the stages it finished are reused |
| `scripts/build_ernie_mni_mapping.py` | One thread and no bytecode from its import of the evaluation module on, after numpy, nibabel and SimNIBS were loaded | Not edited: the mapping it built records its digest, and the mapping is hashed into keys. It sets neither now. Its output does not depend on it: rebuilt on the scratch root with no thread variable and with all four at one, the mapping and its buffer are the committed files byte for byte |
| A process that imports the science to call it (a test, the Python interface of slice 15) | One thread for everything loaded afterwards, and no bytecode | Nothing is set |

A personal head is not a case of the second bullet above: its worker imports the evaluation module before numpy, so the entry's first lines are the same point.

*The test* (`tests/test_science_import.py`). A fresh process imports the 92 modules of `compact_eeg` and of the packages of `eeglayoutlab` the science moves into (`core`, `workflows`, `adapters`, `forward`), one by one; its environment, `sys.dont_write_bytecode`, import path, working directory and thread-pool limits are compared with a control process that imports the same third-party libraries and nothing of this project (`threadpoolctl` sets a variable of its own when it is imported). A second test reads the same modules for anything that changes the environment, the bytecode flag or the working directory, at import or in a function, under any name (a store or a mutating call on something named `environ`, a mention of `dont_write_bytecode` outside a read, an alias of either), and for an import of a worker. A setting put back at import fails both; one put back in a function fails the second.

**The review of slice 4** (one independent reading; each finding reproduced before it was fixed). No worker and no service process has another thread configuration than before, and the table above misses no process. Corrected:

- `scripts/build_head_package.py` was edited without its previous digest entering `SAME_STAGE_CODE`, the script's own rule for a change that leaves every stage's computation alone: a head build finished or interrupted under the previous builder would have recomputed two stages. The digest is added, with a test.
- The reading of the science modules saw only the literal spellings `os.environ[...]` and `sys.dont_write_bytecode`, and only absolute imports of a worker, though the four packages of `eeglayoutlab` import relatively. It now follows aliases and relative imports.
- The import test compiled what it imported into the checkout's `src/`; its child writes bytecode into the test's own directory.
- What the README said of the Ernie mapping builder was a recipe that is not the old configuration. It is replaced by what was measured (the row above).

**Result of slice 4: done on macOS arm64, 2026-12-11.** A process that imports the science gets nothing set; each worker and builder that needs one thread sets it. Checked on the final state: the request suite with the examples and the data-prior fit, on the scratch root synchronized with this tree, 118 of 118 cases and 4 of 4 examples the recorded numbers bit for bit and the fit's file the recorded one; the whole Python suite, 52,024 passed and none failed (136 skipped, 1 expected failure) before the review's corrections, which changed tests, two scripts and texts and were checked by the push gate on a clean checkout of the final state, passed. Not compared: an evaluation on a personal head and a head or table build (none in the suite; the builders' change is the same values set a few imports earlier). Not checked: nothing since c701ebf has run in CI or on Linux.

### Slice 5 — code identity from the import closure

- 0003 section 1: per worker, `{module name: sha256}` of the modules of this project that its entry imports, computed at build time into a manifest shipped with the package; a test compares the manifest with the computed closure.
- The hand-kept lists, `identity_inputs.json`, the paths the package hashes of itself and the first-form closure test leave. `PREVIOUS_SEARCH` leaves with them (0003 decision 4: no reuse of 0.x results).

**How slice 5 is done** (written before the work, 2026-12-11; the result follows it).

What exists: every identity holds one mapping of root-relative paths to digests in which code files and data files are mixed, in the order the Node host gave them (`digests` of a coordinate evaluation, `code` of a radius search and of reception v2). The paths come from fourteen hand-kept lists in `jobs/identity.py`, `jobs/radius.py`, `jobs/reception.py` and `jobs/head_search.py`, and the workers of the radius family keep lists of their own, whose digests they write into a result's `provenance.code_sha256` and the service compares with its identity.

Decisions:

1. **The closure is the whole static one.** For a worker, every module of `eeglayoutlab` and `compact_eeg` that an import statement reaches from its entry, at module level or inside a function, with the packages above each module. No gate for a request option and no list of imports that "never run": both are hand-kept knowledge. A radius key therefore also changes when a module only the data-prior fit runs is edited. The splits of slices 6 and 7 make the closures finer; nothing by hand does.
2. **Where it is computed and kept.** `eeglayoutlab/workers/closure.py` (standard library only, so a worker may import it) reads the sources and gives the closure; `eeglayoutlab/workers/closures.json` records it for every worker. `python -m eeglayoutlab.workers.closure --write` makes the file and `--check` compares, and a test does the same, so a stale manifest fails. The service and the workers read the manifest and hash the files; neither parses sources at run time.
3. **Which files are hashed.** The modules under `R/src`, which is what a worker imports (slice 3): the name in the identity is the module's, the bytes are `R/src/<path>`.
4. **The shape of an identity.** The code is one member, `code: {module name: sha256}`, sorted by name; the data files keep their paths and their mapping, in their order, without the code rows that were among them. A radius identity gains `inputs` for the three files that were in its `code` and are not code (the search configuration and the two pointers). The schema names stay until slice 14 (rule 5).
5. **What is in no closure leaves the identity.** `scripts/inspect_ernie_cortical_forward.py`, which no worker imports; the editor's two extra members (`editor_sha256`, `editor_implementation_sha256`), which its closure covers. Reception v2 hashes the closures of its worker and of the runtime inspector whose output it holds.
6. **The workers' own lists.** A radius-family worker takes its closure's digests from its entry and writes them as `provenance.code_sha256`, by module name; the service's check that they are the identity's stays. The other workers' code digests in a result (a single file's, or a short list's) become the closure's too. The native forward cache is keyed by the design worker's closure.
7. **The comparisons with the Node host.** Its lists and the shape of its identities live in the tests (`key_parity_support`), and `frozen_node_rules` puts them in place of the service's builders, as it does for the rules that departed before. The service keeps no list.
8. **`PREVIOUS_SEARCH` leaves** with everything that reads it: a lookup reads the record of the current key or computes.

Order: the closure and its manifest first (nothing else changes); then the removal of `PREVIOUS_SEARCH`; then the identities and the workers' lists. Each part passes the gate and is committed; the review is of the whole slice.

**Result of slice 5: done on macOS arm64, 2026-12-11.** Every identity names its code in one member, the import closure of the worker that computes, and the service keeps no list of code files. Checked on the final state: the request suite with the examples and the data-prior fit, on the scratch root synchronized with this tree, 118 of 118 cases and 4 of 4 examples the recorded numbers bit for bit and the fit's file the recorded one, though every key is another; the whole Python suite, 52,013 passed and none failed (136 skipped, 1 expected failure), with all 63 recordings of the Node host replayed; the Fast checks of the push gate (build, typecheck, lint, the interface's fast tests, the Python suite in 14 shards) passed in 103 s. Not checked: a conda build (the recipe's `run_test.py` ran only in the simulated prefix of the tests), Linux, CI.

| Identity | `code` | The rows that are not code |
| --- | --- | --- |
| Coordinate evaluation (`D`), study (`St`) | Closure of `design_evaluation`, 29 modules; of `personal_head_evaluation`, 30, for a personal head | `digests`: the data rows in the Node host's order; a data prior adds the atlas file |
| Electrode editor (`E`) | Closure of `electrode_editor`, 30 | As the evaluation's, and `parent_digest`; `editor_sha256` and `editor_implementation_sha256` are gone |
| Radius search (`Rad`) | Closure of `run_local_radius_compute`, 42 | `inputs`: the search configuration, the bank pointer and the admission pointer; a data prior adds the atlas file |
| Search on another head, joint search | The radius code joined with the closure of `run_head_radius_compute` (44) or `run_shared_radius_compute` (45) | `inputs` as above; `head` or `shared_heads` unchanged |
| Reception v1 (`V1`) | Closure of `run_source_reception`, 9 | `digests`: the bank pointer and the bank's files |
| Reception v2 (`V2`) | Closures of `run_source_reception_v2` (32) and `inspect_reception_runtime_snapshot` (30), joined | `region_files`: the atlas and its definition, only with a region definition; the other members unchanged |
| Native forward cache | Closure of `design_evaluation`, whichever worker computes the field | Unchanged |

- **How it is built.** `eeglayoutlab/workers/closure.py` reads the sources and `closures.json` records the closure of the twelve workers; the service (`jobs.identity.code_digests`) and the science (`compact_eeg.code_identity`) read that manifest under `R/src` and hash the same files, a package as its `__init__.py`. A root without a valid manifest is refused with a message of its own. The places where the Node host's identities held code are one object (`jobs.identity.CODE_RULES`), empty but for the data files; the comparisons with the host's recordings replace it with the host's lists, which live in `tests/service/key_parity_support.py` with a sixth named departure, `code-as-closure`.
- **Where the work departs from what was written before it.**
  - Decision 5, the inspector of reception v2: the closure hashed is the snapshot inspector's, which the service runs, with the module that observes; the Node host's list named the inspector it replaced. A root without the snapshot inspector now fails the identity, so the fallback to the older inspector in `jobs.runtime_digest` is no longer reached through reception v2.
  - Decision 6, the workers' own lists: the computer names its worker (`LocalRadiusComputer.worker`, the head computer's, `shared_radius_search.WORKER`) and reads the manifest; nothing is taken "from its entry". The two single digests in a coordinate evaluation's result (`code_sha256`, `provider_code_sha256`) stay the module's own digest: the evaluation module runs under several workers and cannot say which one's closure it is in, and the key already holds the closure.
  - The atlas of a data prior is data, so it left `provenance.code_sha256` with the other paths. The worker names it in `provenance.input_sha256` and the service compares it with the identity's `inputs`, as it compared it among the code (found by the review: without this a search queued before the atlas changed was published under the old key).
  - The library and the sweeps read the three fixed inputs of a radius identity once per listing (`RadiusCache.get_inputs`), as they read the code, and a missing one fails the listing as it did when they were code files. A head search's own closure is hashed through the memo of the head's rows, so a listing does not read forty files for every stored head search.
  - The reading refuses what it cannot follow: a star import of this project, an import by a computed name, and a source directory that lacks one of the project's packages (the installed package's own directory, where the command would otherwise write a small closure).
- **Left as found, for a decision.**
  - `configs/single_head_optimization.json` is one of the three `inputs` of every radius identity, as decision 4 says, and no code reads it. The data rows of the identities were not audited in this slice.
  - `tests/service/identity_inputs.json` pinned the bytes of 19 data files beside the code (three configurations and 16 files under `webapp/public`). The plan removes the file; nothing pins those bytes now, so a change of one changes keys without a test saying so.
- **Review.** One independent review of the whole slice, each finding reproduced before its fix. Defects: the atlas check above; `closures.json` was not package data, so a wheel would not have carried it (named in `pyproject.toml`; the simulated prefix of the tests now holds what a wheel holds, and the recipe's test hashes every closure under R and checks the manifest there); the manifest message advised a command that cannot repair an installed root. Tests added for rules that none held, each checked by removing the rule: the worker's check that its code did not change while it computed (radius and joint search), the joint result's own closure, the three read-once rules, a package beside a plain module of the same name, the refusals of the reading. Stale statements corrected in the READMEs, the changelog and the docstrings that named the removed lists.

### Slices 6 and 7 — the move

- By what a module does (0003 section 6, "Where the modules go"): metrics, noise, scoring and the LMMSE kernels to `core/metrics` and `core/evaluation`; surfaces, packing, domains to `core/geometry`; the search to `core/search`; the pure parts of the reception simulation to `core/simulation`; the use cases to `workflows`; bank, scalp-node table, head packages, the forward caches and FEM to `forward`; recordings to `adapters` and `core/recordings`.
- Slice 6 moves what is numbers in, numbers out; slice 7 the rest, the tests' imports, the interface's check scripts, the packaging and `workflows/paths.py`.
- From slice 3: the two builders the service starts for a personal head (`scripts/build_head_package.py`, `scripts/build_scalp_node_table.py`) become worker modules in slice 7, with the modules they build from.
- Modules that mix kinds (`design_evaluation`, `source_reception*`, `head_package`, `data_prior`) are split at their functions, as the fMRI prior and the coordinates were.
- The ten old homes in `eeglayoutlab/core` leave in slice 7. There is no `compact_eeg` package afterwards (decision F9).

**How slice 6 is done** (written before the work, 2026-12-11; the result follows it).

What exists: `compact_eeg` has 23 modules outside `workflows/`. Sixteen of them take arrays and return arrays and import only one another; none reads a file in what a worker calls (`layout_search_metrics` ends in a benchmark command that loads two). The other seven read or write (`artifacts`, `code_identity`, `protocol`, `surface_admissibility`), run the solver (`cortical_fem`), write a field (`forward_pilot`) or hold the rules of a request (`local_radius_compute`), and go in slice 7 with `workflows/`. Of the reception simulation, `source_reception`, `source_reception_v2` and `source_roi` each hold a calculation and the reading of its inputs in one module.

Decisions:

1. **A module keeps its file name.** The slice moves; it renames nothing but the package. A name that tells of an early stage (`packing_pilot`, `prototype_metrics`, `fixed64_geometry`) stays, because a new name is a judgement of its own and costs no more later than now: a key holds a module's bytes, so any release that edits a module changes the keys that hold it, renamed or not.
2. **Where the sixteen go.**

   | `compact_eeg` | `eeglayoutlab.core` |
   | --- | --- |
   | `metrics`, `noise_models`, `scoring`, `layout_search_metrics`, `prototype_metrics`, `prototype_localization`, `inverse_pilot` | `metrics/`, under the same names |
   | `evaluation/lmmse` | `evaluation/lmmse` |
   | `surface`, `packing_pilot`, `fixed64_geometry`, `multiregion_geometry`, `geometry/radius_domain` | `geometry/`, beside the electrode and head geometry that is there |
   | `search/local_radius`, `multiregion_search`, `area_budget_study` | `search/` |

   `area_budget_study` is a search with its domain, and the radius domain imports it; that import stays as it is, from `core.geometry` into `core.search`.
3. **The reception simulation is split at its functions.** What computes from arrays goes to `core/simulation/` under the module's name (`source_reception`, `source_reception_v2`, `source_roi`); what reads the inputs of a root, names the code and runs a request stays in `compact_eeg/workflows` until slice 7 and imports the calculation. Every top-level statement of the three modules is in one of the two files, unchanged.
4. **No name is left behind.** `compact_eeg` keeps no module that passes an import on: every import in the package, the workers, the scripts, the tests and the documents names the new module. The tests that replace a function of a module name the module where the function now is.
5. **The moved modules import nothing outside `eeglayoutlab.core`**: no `compact_eeg`, no task system, no reader. A test holds that for each of them.
6. **The installed root.** A worker imports from `R/src` (slice 3), so the installed root holds, of `eeglayoutlab`, the package's own file, the workers and every module of `core` that a closure names, and nothing else of the service. The recipe copies what the manifest lists; its test compares.
7. **Same numbers.** No function body changes: the request suite, the examples and the prior fit give the recorded numbers bit for bit, and every key is another.

Order: the sixteen modules (one commit); the reception simulation (one commit); the review is of the whole slice.

**Result of slice 6: done on macOS arm64, 2026-12-11.** The sixteen numeric modules are modules of `eeglayoutlab.core`, and the calculation of the reception simulation is `core/simulation`. Checked on the final state: the request suite with the examples and the data-prior fit, on the scratch root synchronized with this tree, 118 of 118 cases and 4 of 4 examples the recorded numbers bit for bit and the fit's file the recorded one; 18 reception runs on real inputs (versions 1 and 2; single, local and cross-region sources; with and without the atlas; 64 points and K = 8, 16 and 32), every number of every result the same before and after the split; the whole Python suite, 52,020 passed and none failed (136 skipped, 1 expected failure), with all 63 recordings of the Node host replayed; the Fast checks of the push gate passed in 108 s. Not checked: a conda build, Linux, CI, `mkdocs build --strict`.

| What | Where it is now |
| --- | --- |
| `metrics`, `noise_models`, `scoring`, `layout_search_metrics`, `prototype_metrics`, `prototype_localization`, `inverse_pilot` | `eeglayoutlab/core/metrics/` |
| `evaluation/lmmse` | `eeglayoutlab/core/evaluation/` |
| `surface`, `packing_pilot`, `fixed64_geometry`, `multiregion_geometry`, `geometry/radius_domain` | `eeglayoutlab/core/geometry/` |
| `search/local_radius`, `multiregion_search`, `area_budget_study` | `eeglayoutlab/core/search/` |
| Of `workflows/source_reception`, `source_reception_v2`, `source_roi`: the constants and every function that computes (33, 13 and 5 top-level statements) | `eeglayoutlab/core/simulation/`, under the same module names |
| Of the same three: `sha256_file`, `_contained`, `load_inputs`, `run_experiment`; `CATALOG_SCHEMA_VERSION`, `get_source_catalog`, `load_inputs`, `run_experiment`; `ATLAS_PATH`, `DEFINITION_PATH`, `load_atlas` | `compact_eeg/workflows/`, as before, until slice 7 |

- **Keys.** Every closure names the moved modules by their new names and holds the packages above them, so each grew by two (a coordinate evaluation's from 29 to 31 modules, a radius search's from 42 to 44) and reception's by the simulation modules (version 1 from 9 to 12, version 2 from 32 to 37). Version 2's closure no longer holds the reading module of version 1, which it never ran: its calculation calls version 1's calculation, and that is in the core.
- **The installed root** holds, of `eeglayoutlab`, the package's own file, the workers and the modules of `core` that the manifest names: 40 files. One command copies them, `python -m eeglayoutlab.workers.closure --copy-to`; the recipe runs it and the tests build their installed root with it.
- **Where the work departs from what was written before it.**
  - Decision 3, "unchanged": the two halves of each reception module have docstrings of their own, and two calls in version 2's reading changed their spelling, `source_roi.load_atlas(...)` to `load_atlas(...)`. The functions that read the atlas also use the regions' rules, and with one name for both the reading module would have had to pass the core's names on. The algorithm version of version 2 is with its calculation.
  - Decision 4, "no name is left behind": no module is left under an old name and no module of `compact_eeg` only passes imports on, and for the reception split no file takes a moved name through the module it left (`tests/test_reception_split.py`). Two modules still give names of the core beside what they define: `compact_eeg.local_radius_compute` the public names of the search and its domain, as it has since the search became a module of its own, and `compact_eeg.workflows.design_evaluation` the three LMMSE kernels. Three workflows and about ten test files take them there. They go when the two modules move in slice 7.
  - The slice table says that after this slice `compact_eeg` holds use cases and model data only. It also still holds the numeric parts of the use cases (`design_evaluation`, `design_robustness`, `electrode_editor`, the engines in `radius_search` and `shared_radius_search`), which slice 7 splits off as it moves them.
- **Review.** One independent review of the whole slice. It compared every statement of the sixteen modules and of the three split ones with the files before (no change beyond imports, the docstrings and the two calls named above), resolved all 3,437 import statements of the project, imported every module first in a fresh interpreter, and ran the reception runs again. One defect: `scripts/run_area_budget_study.py` listed the code of a run by file name under `src/compact_eeg` and failed at its start; it lists the files where they are, so the identifier of a new `strict_area` run is another. Tests added for what none held, each checked by breaking the rule: the copy command and the recipe's use of it, the scripts of the root importing only what the root holds, a module of `compact_eeg` that only passes imports on, a moved module that imports a reader. Stale statements corrected in two docstrings of hashed modules, the recipe's README and the contributing guide.
- **Left as found.** `webapp/scripts/helpers/robustness-fixture.mjs` still has `designContextRoot`, a fixture of the Node host's tests that nothing has called since slice 2; it names the host's files and is left with them.

**How slice 7 is done** (written before the work, 2026-12-11; the result follows it).

What exists: `compact_eeg` has seven modules at its top and nineteen in `workflows/`. None is only numbers: each reads or writes files, runs the solver, or puts a request together. `eeglayoutlab` already has `forward/`, `adapters/` and `workflows/` with a few modules that are in no key, and ten modules in `core/` that only give the names of modules that moved in 0.3.0. Two builders the service starts for a personal head are scripts.

Decisions:

1. **Whole modules first, splits after.** 0003 allows a module to move whole into `workflows/` before it is split. The slice first moves every remaining module whole, under its own file name, so that `compact_eeg` is gone and every importer names a module of `eeglayoutlab`; then it splits the modules that mix kinds at their functions, each split checked statement by statement as the reception simulation's was. A split that is not made in this slice is named in the result with what it holds.
2. **Where the modules go.**

   | `compact_eeg` | `eeglayoutlab` |
   | --- | --- |
   | `cortical_fem`, `forward_pilot`, `surface_admissibility`, `workflows/head_model`, `workflows/head_package`, `workflows/scalp_node_table`, `workflows/shared_native_forward`, `workflows/reception_forward_provider` | `forward/`: the solver, the bank's admission mask, head and scalp, head packages, the scalp-node table and the two forward caches |
   | `artifacts`, `code_identity`, `protocol`, `workflows/paths`, `workflows/source_roi` | `adapters/`: file primitives, the manifest of the workers' code, the protocol file, where the root is, the atlas of a root |
   | `workflows/eeg_recording` | `adapters/formats/` |
   | `local_radius_compute`, `workflows/data_prior`, `design_evaluation`, `design_robustness`, `electrode_editor`, `head_search`, `personal_head`, `radius_capacity`, `radius_search`, `shared_radius_search`, `source_reception`, `source_reception_v2` | `workflows/` |

   `paths.py` keeps its depth under `src`, so the root it gives is the same without a change. `forward/reception_forward_provider` imports upward (`workflows.design_evaluation`) until the evaluation is split; the test of the import direction names it.
3. **The names that two modules still pass on leave.** `local_radius_compute` stops giving the search's and the domain's names and `design_evaluation` the LMMSE kernels'; their importers take them from the core.
4. **The root.** A worker finds the scientific root from the place of the `eeglayoutlab` it imported (`R/src/eeglayoutlab`), as it did from `compact_eeg`'s; the service knows a root by `src/eeglayoutlab/workers`. The installed root holds no `compact_eeg`; of `eeglayoutlab` it holds what the manifest names, now also under `forward`, `adapters` and `workflows`, and still nothing of the task system. The closure reads one package.
5. **The two head builders become workers** (`eeglayoutlab.workers.build_head_package`, `build_scalp_node_table`), started as the other workers are; what they build from is already in `forward/`. Their closures are recorded and enter no key: a head package and a table are identified by their content.
6. **The ten old homes in `eeglayoutlab/core` leave**; their importers name the modules that hold the code. No key holds them.
7. **The comparisons with the Node host** keep the host's file lists at their old paths; the table of where each module is now (`key_parity_support`) gains the modules of this slice, and a recorded fixture text stays byte for byte under the host's rules.
8. **Same numbers.** No function body changes but for what a moved file must say differently (the root rule in four workers, an import). The request suite, the examples, the prior fit and the reception runs give the recorded numbers bit for bit.
9. **The distribution's name** (decision F7) changes with the version, in slice 16, not here.

Order: the whole modules, with the names passed on and the root (one commit); the builders; the old homes; the splits; the review is of the whole slice.

**Result of slice 7: done on macOS arm64, 2026-12-12.** There is no `compact_eeg` package. Its 26 modules are modules of `eeglayoutlab/forward`, `adapters` and `workflows`, the two head builders are workers, the ten old homes in `core` are gone, and two modules are split at their functions. Checked on the final state: the request suite with the examples and the data-prior fit, on the scratch root synchronized with this tree, 118 of 118 cases and 4 of 4 examples the recorded numbers bit for bit and the fit's file the recorded one; the 18 reception runs of slice 6, every number the same as before that slice's split (a result differs only in the provider's own code digest); the whole Python suite, 52,054 passed and none failed (136 skipped, 1 expected failure), with all 63 recordings of the Node host replayed; the Fast checks of the push gate passed in 124 s. Not checked: a conda build, Linux, `mkdocs build --strict`, a real charm run, a real build of a head package or of a table shard, and CI for the commits after 002f5c9, which are local.

| What | Where it is now |
| --- | --- |
| `cortical_fem`, `forward_pilot`, `surface_admissibility`, `workflows/head_model`, `head_package`, `scalp_node_table`, `shared_native_forward`, `reception_forward_provider` | `eeglayoutlab/forward/` |
| `artifacts`, `code_identity`, `protocol`, `workflows/paths`, `workflows/source_roi`; `workflows/eeg_recording` | `eeglayoutlab/adapters/`; `adapters/formats/` |
| `local_radius_compute`, `workflows/data_prior`, `design_evaluation`, `design_robustness`, `electrode_editor`, `head_search`, `personal_head`, `radius_capacity`, `radius_search`, `shared_radius_search`, `source_reception`, `source_reception_v2` | `eeglayoutlab/workflows/` |
| Of `design_evaluation`: the candidate bank and its memory-mapped sidecar (15 top-level statements: `load_bank`, `candidate_rows`, `publish_bank_mmap` and what they use) | `forward/bank.py` |
| Of the same: the forward fields of a layout (12: `ernie_scalp`, `scenario_tables`, `scenario_fields`, `candidate_projector`, `frozen_sources`, `checked_native_model`, `ernie_projection`, `table_field`, `native_field`, the source exceptions, `DEFAULT_SPACING_MM`) | `forward/layout_fields.py` |
| Of the same: the rules of a request, `layout_engine`, `head_space`, `displaced_indices`, `evaluate`, `main` (15) | `workflows/design_evaluation.py` |
| Of `data_prior`: the canonical form of a prior, its identifier, noise model and kernel, `describe`, `Model` | `core/models/data_prior.py` |
| Of the same: the schema and atlas constants, `atlas_groups`, `apply`, `channel_fields`, `fit` | `workflows/data_prior.py` |
| `scripts/build_head_package.py`, `scripts/build_scalp_node_table.py` | `eeglayoutlab/workers/` |
| The ten old homes in `eeglayoutlab/core` | gone; the changelog and `tests/cli/test_package_layers.py` say where each name is |

- **Commits.** a21ea91 (the whole modules) and 002f5c9 (the tests corrected) are public. a21ea91 was pushed with tests that still named `compact_eeg`, and CI's Fast checks failed (85 tests on Linux, 87 on macOS); on 002f5c9 two of eleven jobs still failed, each on one test: Python 3.13 gives a class one attribute more than the test counted, and a five-second idle limit expired on a slow runner. cdcc59b corrects both. The names passed on (de20846), the builders and the old homes (dfebada), the two splits (b1f1686, aca81f8) and the corrections after the review (7d6b3bb) are local commits.
- **Keys.** Every closure names the moved modules by their new names. Since the split nothing in `forward` imports a use case, so the workers that reached the evaluation only through `load_bank` no longer hold it, its robustness protocol and the LMMSE kernels; a head search and a joint search still hold them, through the personal head.

  | Worker | After slice 6 | Now |
  | --- | --- | --- |
  | coordinate evaluation | 31 | 36 |
  | electrode editor, personal-head evaluation | 32 | 37 |
  | radius search on the template head | 44 | 44 |
  | head search, joint search | 46, 47 | 51, 52 |
  | reception version 1, version 2 | 12, 37 | 11, 28 |
  | prior fit | 31 | 25 |
  | the two inspectors of the reception runtime | 31, 32 | 21, 22 |
  | the head builder, the table builder (in no key) | not recorded | 19, 21 |

- **The installed root** holds 74 files of `eeglayoutlab`: the modules of the 14 closures, under `workers`, `core`, `forward`, `adapters` and `workflows`, and nothing of the task system. It no longer holds `scripts/build_radius_capacity.py`, whose module (`workflows/radius_capacity`) is in no closure. A module of the four packages is in a closure or one of 31 that no worker runs (the service's own use cases and file formats, and two that only scripts run: `adapters/protocol`, `workflows/radius_capacity`); a test lists them.
- **Where the work departs from what was written before it.**
  - Decision 1, the splits that were not made. `forward/head_package.py` holds the reading and the checks of a package beside the numbers of its mapping; the head builder keys each stage by this file, so it is left whole. `adapters/formats/eeg_recording.py` has three functions that take the root; the direction test names them. Slice 6's result said this slice would split off the numeric parts of the use cases. It did for the evaluation's bank and fields and for the prior's model. Left in `workflows/`, each a function that takes an engine or arrays and reads no file: the draws and statistics of the robustness protocol in `design_robustness` (`subset_relative`, `stats`, `dropout`, `k_dropout`, `impedance`, the rotation helpers), `validate_slots`, `field_metrics` and `localize` in `electrode_editor`, the maximin engine in `shared_radius_search` (`MaximinState`, `MaximinFieldEngine`), `spacing_cover` in `head_search`. Left whole because one body reads a root and computes: `evaluate`, `head_space` and `validate_request` of the evaluation, `fit` and `apply` of the prior, `LocalRadiusComputer` and the head and joint computers. They can move at their functions when a slice needs the boundary; slice 8 names the values that cross it.
  - Decision 2. The provider's upward import went with the split, and the direction test names the provider only for its reading of the installed distributions' metadata. Three modules are outside the table: `forward/bank.py`, `forward/layout_fields.py`, `core/models/data_prior.py`.
  - Decision 3. `LocalRadiusComputer` left `local_radius_compute` as well (a module `__getattr__` gave it). The evaluation module imports two kernels, the metrics engine and the digest of a file for its own use, and nothing takes them through it; the electrode editor, which took the digest and the root there, takes them where they are defined.
  - Decision 4. The four workers that name the root take it from the place of the package. The two builders take it from their own file with links followed, three levels up; a test holds the depth.
  - Decision 5 says "started as the other workers are". More was needed. A stage finished by any earlier version of the builder is reused: `MOVED_STAGE_CODE` maps the old paths, and `SAME_STAGE_CODE` lists the builder's digest at each commit of this slice and of two stage files whose docstrings changed. charm is started with the environment the script gave it (`tool_environment()`: without the root's `src` on `PYTHONPATH` and without `PYTHONSAFEPATH`, which a module start adds). The table's shard processes still start by file path under `-I`. A command given to the service in place of the builder gets no module environment. The builders' lists of code files name `forward/bank.py` and `forward/layout_fields.py` in place of the evaluation module. The Ernie–MNI mapping records its builder's digest: the script changed twice (its import lines, then the module named in front of the bank's functions), each time a rebuild gave the committed files but for that digest, and the two digests are listed (`SAME_MAPPING_BUILDERS`), so the mapping keeps its identifier.
  - Decision 8, "no function body changes". The bodies that differ: the root rule in four workers; in the builders the root, the code lists, the reuse rule (`same_inputs`) and the start of charm; the service's start of the builders; the module named in front of a moved name (`prior_model.` in three bodies, the bank's and the fields' modules in the builders and in the mapping script, the digest and the root in the editor); and the closure reader, which now refuses an import of a module of the project that the tree does not hold (found by the review: a tree that lacked a file gave a smaller closure without a word).
  - The code digest of an evaluation. `provenance.code_sha256` of a coordinate evaluation is the evaluation module's own digest (slice 5's result). Since the split that file no longer holds the bank and the fields, so a change to the projection or to the table's superposition no longer changes the digest, and the interface's note that two records were computed by different code reads it. The key holds the whole closure. Left as it is until the result formats change in slice 14, where the record can name its closure.
  - From the first part: the test of the import direction has `forward` between `adapters` and `workflows`; the moved modules that read and write the science's own JSON may import `json`, as the core's did; the comparisons with the host write each moved module and each moved package's `__init__.py` under both names. Two replayed comparisons ran in CI on macOS for the first time since slice 2 and depended on the recording session: one gives its processes this session's `PATH`, so under another `PATH` it runs its Python side and leaves the comparison out; in the other the python.org framework build names its bundle's executable in its own messages, and the test reads past that.
- **Tests that hold the slice**, each seen to fail when its rule is broken: `forward` imports no use case and the science no task system; there is no `compact_eeg` package and no import of it in any Python file; no old home, as a module or as a name; no name of the core taken through the two use-case modules; each top-level name of the split modules on one side, and no file taking a moved name through the module it left (`tests/test_data_prior_split.py`, `tests/test_design_evaluation_split.py`); the task system imports no module that a worker runs (the installed form holds those twice, and only the root's copy is in a key); the builders' lists; the root rule at its depth.
- **Review.** One independent review of the whole slice. It compared every statement of the 26 moved modules, the two builders and the split modules with the files before (no change beyond imports, docstrings and the spellings named above), resolved all 1,842 import statements of the project, imported each of the 200 modules first in a fresh interpreter, ran every script's `--help`, started the builders as the service does, checked with stages written as each commit's builder wrote them that every one is reused, and imported the 14 workers from a simulated installed root. Its findings: the narrower code digest of an evaluation (above); the closure reader's lost refusal (corrected); five rules that no test held (tests added, above); stale sentences in the changelog, the contributing guide, three comments of hashed modules, test docstrings and READMEs (corrected).
- **Left as found.** `PersonalHeadService.cancel` has a race that its tests meet in about one run in fourteen of the file: a cancel is answered 409 with another code than the test expects. The 13 published heads record `head_package.py` at a digest that `SAME_STAGE_CODE` does not list, so a rebuild of one reuses no stage, before this slice as after. The comments in the two builders that say where the evaluation module was once imported are history and stay, since the builder's bytes are in every stage's key.

### Slice 8 — the internal types

- Only where a value crosses from a use case into the core or back and its meaning is carried by position or by a dictionary key today: the layout with its electrode identity and frame, the forward input with its row and column order and reference, the search outcome with its stop reason, the evaluation result with the status of each number. Small dataclasses or protocols in `core/types.py`; no request model is copied.

**How slice 8 is done** (written before the work, 2026-12-12; the result follows it).

What exists, from a reading of every place where one of the four values passes between a use case and the core:

- **A layout** goes into the engine as an index vector with a count (`make_state(indices, count=K)`), and into the domain and back out of a search as a dictionary (`candidate_bank_indices`, `region_indices`, `centers`). Five kinds of integer have one dtype: a row of the bank, a row of the smaller bank a head search derives, a scalp vertex, a row of the engine (the bank's row in a search, the position 0..K-1 in an evaluation, whose engine holds the reference after the layout), a slot of the editor. No value says which frame or unit its coordinates are in: Ernie's space in mm, the scalp in metres inside a search, a head's own space.
- **A forward input** is arrays by position. Rows are electrodes in the layout's order, columns are sources, the dictionary first and the generation sources after it; the split is taken by slicing at 47 places in 9 files. What is handed over is always the raw potential: each kernel applies its own reference. `head_space` returns seven values in a tuple, the radius computer keeps nine members that a head search binds again, and the robustness protocol takes a dictionary.
- **A search outcome** is `(snapshot or None, diagnostics)`. Why it stopped is two flags in `diagnostics["search_stop"]`, which three places write: the search, the joint search when its heads share too few candidates, and the computers, which add the time limit. The service keeps a result out of the library when `deadline_reached` is true, so a writer that leaves the member out publishes a result that the clock cut.
- **An evaluation result** is put together in the use cases and never passes into the core. What comes back from the core is the engine's report, the three numbers of `mismatch_field_retention` in a tuple, and a tail that is a number or `None`. "No value" is `None`, NaN or a missing member, by place.
- **The request suite compares a chosen part of each result**: the scores, the geometry, the bank rows, the regions and the seed, as dictionaries without their order. It reads no `diagnostics`, no `provenance`, no order of members, and has no search that ends without a layout. This slice edits what puts those members together.

Decisions:

1. **The types are where a use case puts a value together or receives one; the kernels keep arrays.** The engine, the LMMSE kernels, the localization and the noise models are hot or pinned bit for bit, and tests call them about a hundred times; they take arrays as now. A use case builds one typed value and passes its named members.
2. **Seven classes in `core/types.py`**, which imports numpy and nothing of the project. They are frozen, check shape and dtype when made, and hold arrays as given: no copy, no conversion, no scan of values.
   - `BankLayout`: the rows of the bank a search ran on, in layout order, the region of each and the centre of each region.
   - `SearchStop`: the work done, the budget, and the two flags; its `json` is the only writer of `search_stop`. `SearchOutcome`: the layout or none, the final snapshot, the stop, whether no layout was proven, and the diagnostics as written.
   - `SourceSet`: the columns of every field of one head (the head, or none for the template; the coordinates and weights of the dictionary and of the generation sources). `ElectrodeFields`: the rows (raw potentials, coordinates in mm, where the dictionary ends). `ForwardInput`: a source set, the 64 reference rows and a layout's or a bank's rows.
   - `FieldRetention`: the three numbers of the mismatch evaluation, as a named tuple.
3. **The search's working snapshot stays a dictionary.** It is the bytes of `diagnostics.initial` and `.final`, the domain reads it for every scored layout, and what an exchange carries over in it is behaviour (below).
4. **The evaluation result gets no class**, because it does not cross. The result of this slice lists each member that can be absent with its condition, and a test holds the list.
5. **The inputs of the reception simulation stay a dictionary.** Its keys are the names of the provider's stored arrays; a type would change reception's keys and remove no ambiguity.
6. **Nothing under `forward/` is edited.** Three of its files and the head builder key the stages of a head package. The tuples that `forward` returns are given their names where a use case receives them.
7. **Whole outputs are compared.** Before the first edit every result file of the request suite and of the examples is kept; after each step the files are compared as text, in order, with only the times and the code digests masked. Added: a search that ends without a layout, a refusal of a head search, and the diagnostics of synthetic searches that end freely, at the budget, at the clock, without a layout and with the proof that there is none.
8. **A test holds "one meaning each"** (`tests/test_internal_types.py`): each typed function returns its class; no use case unpacks or indexes such a return; `search_stop` has one writer; no tuple is written where a noise kernel is given; the module of the types imports nothing of the project.

Order, each step with the comparison of decision 7: the comparison itself; the search outcome; the retention; the forward input of the coordinate evaluation; the forward input of the radius computers, after a test that a head search binds every member again; the test of the rules.

Found by the reading and not changed here: in the composite mode a snapshot made from an accepted exchange keeps `margin20` and `stage_merit` of the layout before it (`score({**current, ...})`, and `eval_stage_merit` returns a value that is already there). Finalists are then ranked, and the winner reported, by a merit that may not be the layout's own. A change of a search is not in this plan; the snapshot is left as it is and the finding goes to the user.

**Result of slice 8: done on macOS arm64, 2026-12-12.** Seven classes in `core/types.py` carry the outcome of a search, the three numbers of the mismatch evaluation and the forward input of the coordinate evaluation; the radius computers' fields are not one value yet (below). Checked on the final state: every result file of the request suite and of the examples (198 JSON files and 7 exported files, 195,462 lines of text), the same text before the slice, after steps 1 and 2 (compared then; that capture was not kept) and after step 3, but for the times, the code digests and what is derived from them (keys, record identifiers, digests of records, the paths a key names; an identifier of a layout or of a prior is not one of these and is compared); the suite's own comparison, 118 of 118 cases and 4 of 4 examples the recorded numbers bit for bit and the fit's file the recorded one; the winner and the whole diagnostics of 20 synthetic searches that end freely, at the budget, at the clock, without a start, in the exact fallback and with the proof that no layout exists, the same text; the 18 reception runs, every number the same; the whole Python suite, 52,067 passed and none failed (136 skipped, 1 expected failure), with all 63 recordings of the Node host replayed (the tests added after that run, for the robustness block and after the review, ran in the gate); the Fast checks of the push gate passed in 121 s. Not checked: a conda build, Linux, CI, `mkdocs build --strict`.

| Class | What it holds | Made by | Received by |
| --- | --- | --- | --- |
| `BankLayout` | the rows of the bank a search ran on, in the layout's order, the region of each, the centre of each region | the search | the radius computer, the joint search |
| `SearchStop` | the work done, the budget, whether the budget and whether the clock ended the search; `json()` writes `search_stop` | the search; the joint search when its heads share too few candidates and no search runs | the computers, which add the run's time limit |
| `SearchOutcome` | the layout or none, the final snapshot, its tail, the stop, the proof that there is no layout, the diagnostics | `bounded_radius_search` | `LocalRadiusComputer.compute`, the joint search |
| `FieldRetention` | relative, candidate, reference (a named tuple) | `mismatch_field_retention` | the coordinate evaluation |
| `SourceSet`, `ElectrodeFields`, `ForwardInput` | the sources of one head; the raw potentials and the coordinates of a layout's electrodes, with where the dictionary ends; both with the reference | the coordinate evaluation for the template head, `head_space` for another head | `layout_engine`, the robustness protocol |

- **Keys.** `eeglayoutlab.core.types` is in the closure of the six workers that run a search or an evaluation, each one module larger: the coordinate evaluation 37, the editor and the personal-head evaluation 38, the three radius workers 45, 52 and 53. Reception, the prior fit, the inspectors and the builders hold none of the edited modules, and no file that keys a stage of a head package was edited. The installed root holds 75 files of the package.
- **Where the work departs from what was written before it.**
  - The forward input of the radius computers is not one value. The computer is three things at once: the template's geometry, which a joint search loads without any field; the fields of the head it searches on; and the object a head search binds twelve members of again. One `ForwardInput` there means taking the class apart, which is more than this slice. What the slice does instead: a test lists every member the search reads of the computer as the head's (twelve, each bound again by a head search) or the template's (ten), so a member added later joins one side knowingly and a head search cannot run on Ernie's array of the same shape. The radius computers still slice the dictionary and write their noise kernel themselves.
  - Decision 2. `ForwardInput` also has `with_electrodes` (the same sources and reference with other rows: a displaced or re-placed layout) and `noise_kernel` (the order of a kernel's members, written once). The classes check shapes and that potentials are floating-point, and a `BankLayout` that its K rows are distinct and each region has a centre; no field is scanned. They do not demand 64 reference rows, which the kernels check where they need them. An outcome's diagnostics hold its stop when it is made; the use case then writes the member again with the run's time limit.
  - Decision 7. The comparison is kept as a tool, `tests/regression/whole_outputs.py`, with the masks it needed. The refusal of a head search was not added to it: a refusal is raised before the search, which this slice does not touch, and the native tests hold it. The synthetic searches were compared as text and are not kept with pinned numbers, since their last bits follow the machine's BLAS.
  - Decision 4 says a test holds the list of absent members. No single test does: each row of the table below names the test of its condition, and says where there is none.
  - Decision 8. `tests/test_internal_types.py` holds what each class checks and four rules, each seen to fail on a text that breaks it: no module of the science unpacks, indexes, loops over or makes a sequence of the return of a typed function, also through a name it was bound to in the same function; `search_stop` has one writer, `SearchStop.json()`, and no module sets, removes or updates a member of a stop, also through a name the stop was given; the evaluation takes its forward input as one value (`head_space` returns it, `layout_engine` takes it, the robustness protocol's context names it); the module of the types imports numpy only and each class is defined once.
- **The members of a result that can be absent** (decision 4), each with its condition and the test that holds it:

  | Member | Absent as | When | Held by |
  | --- | --- | --- | --- |
  | `layout`, `metrics`, `geometry` of a search | `None`, with `status: no_layout` and a `message` that says whether the search proved there is no layout | the search ended without a layout | `tests/test_seed_index.py`, `tests/test_shared_radius_search.py`, `tests/service/test_radius_fallback.py` |
  | `sensitivity_tail` of a search | `None` | the engine has no tail for the source set (its batch arrays then hold NaN: `tests/test_layout_search_metrics.py`) | `tests/test_seed_index.py`. The evaluation writes what its engine gives; no test runs it on an engine without a tail |
  | `localization_relative` | `None` | the reference's utility is not above 1e-12 | `tests/test_seed_index.py` for the search. The evaluation, the editor and the joint search write the same rule; no test of theirs reaches it |
  | `conditional_global` | `None` | one of its three numbers is absent; in the radius search also when one is not finite | `tests/test_seed_index.py`, `tests/test_electrode_editor_k.py` |
  | `field_relative`, `fixed_estimator_field_relative` of an offset trial | `None`, with `status: geometry_rejected`; the trial has no `sensitivity_tail` member | the displaced points are closer than the spacing | `tests/test_min_spacing.py` |
  | `replacement` of the robustness block | `{status: unavailable, reason}` | the root has no scalp-node table | `tests/test_design_robustness_k.py` |
  | the statistics of a robustness level and its `displacement_rms_mm` | `None`, beside the count of rejected trials | no trial of the level completed | `tests/test_design_robustness_k.py` holds the statistics of no value; no test runs a level whose every trial is rejected |
  | the localization numbers of the editor | `None`, with `localization_unavailable` | fewer than three electrodes, a dictionary column of zeros, no reference utility | `tests/test_electrode_editor.py`, `tests/test_electrode_editor_k.py` for the first two; no test reaches the third |
  | the margin of the engine | `None` | the engine was given no dictionary coordinates | `tests/test_layout_search_metrics.py` |
  | the ratios of a reception result | `None` | a power of zero, or a condition the ratio does not apply to | `tests/test_source_reception.py`, `tests/regression/test_k64_baseline.py` |

  The diagnostics of a search have further members that are `None` by mode and are no numbers of a result: `min_adaptive_region_electrodes` outside the adaptive allocation, `winner_margin20` and `winner_stage_merit` without the margin proxy, `pruned_before_exact_tail_fraction` in the field mode.

- **Review.** One independent review of the slice. It ran the code before the slice, after step 1 and at the end on the same inputs (160 evaluations through every forward mode, with a stand-in for the solver; 27 searches through the radius computer and the joint search; the 20 synthetic searches) and found every output identical, and no check of a class that a value of real code can fail. It found no defect. Its findings were in the tests and the text, and each is corrected: the reading that holds the one writer of `search_stop` did not see the form the radius computer had before the slice (a member set through a name), and the reading of typed returns only saw the call itself; no test ran the joint search past its search (three tests now: the layout in the template's rows, and each verdict without a layout); the comparison tool masked every member named `id`, among them the identifiers of layouts, and read only JSON (it masks an identifier only when it is a key of the tree, and compares the exported files by digest; the kept captures are still the same text); four rows of the table above named tests that did not hold their condition.
- **Found and left.** The carried-over merit of the composite search, described above. `conditional_global` has two rules: the radius search gives `None` for a number that is not finite, the joint search and the editor only for one that is absent. `LocalRadiusComputer.compute` reads a member `median_mm` of the localization report that only a test's stand-in writes; the report has `median_error_mm`, which it then takes. The request suite itself still compares its chosen part; the whole outputs are compared by the tool, by hand.

### Slices 9 to 14 — the identity of 1.0

- 0003 sections 2 to 5 and 7, one section a slice, in the order of the table. Slice 9 reads the data from the installed packages themselves, without a composed root (0003 section 5), since a key then names packages. Slice 12 is the read-only reader of 0.x records and their place in the library. Slice 13 gives the configurations and the model inputs of `webapp/public` that workers read a place in the package (a gap 0003 leaves, decision F13); they enter a worker's code identity as its declared data files, by the rule 0003 section 1 gives for an extension's.
- Slice 14: every identity schema to `/2`, and the result and record formats that hold an identity or a reference to a record to their next version. The key matrix of 0003 section 7 as tests. Equal keys when only the install path, the checkout or installed form, an unrelated package or a data version label varies; other keys for one byte of a module in the closure, one byte of a data file, a numerical distribution's version or build, the thread count, the platform.

**How slice 9 is done** (written before the work, 2026-12-12, from a reading of every identity and every reader of data; three consequences are put to the user before a key changes, below).

What exists:

- **Data enters each identity as 0.x had it.** A coordinate evaluation's identity has 217 rows on the scratch root: 16 files of data packages, one configuration and 200 rows of the runtime. The rows are named by fixed paths and by strings read out of pointer files. A radius search names two pointer files and one configuration and no bank: the bank, the candidates, the report and the mask are tied to it by the worker's checks and by the check made when a result is published or reused. Reception version 1 names the bank pointer, the bank, the candidates and the report; version 2 takes its data through the evaluation's identity of an empty request and two files of the atlas. A head adds nine rows, a personal head the same nine under `workspace:heads/<id>/`.
- **The packages.** `base` (21 files, 406 MB: the files `data/manifest.json` lists, among them three result reports and `data/SOURCES.md`), `scalp-node-table` (4 files, 1.4 GB), `scalp-node-table-<scenario>` (4) and `head-<id>` (10). A package's `content_sha256` is the digest of the sorted lines `<sha256> <size> <path>` of its files. On the scratch root the catalog's rules give exactly the published digests, in 0.2 to 0.6 s a package with the files in the system's cache.
- **Not package data today:** the atlas and the Ernie–MNI mapping, which are files of the code tree under `webapp/public`, and the configurations under `configs/` (slice 13); the records a record refers to (slice 11); the bank's memory-mapped sidecar and the forward cache (slices 10 and 11); a personal head in its folder.
- **The data-prior fit and a study have no key of their own.** The fit writes one file; a study's identity is the digest of its evaluations' identities.
- **Workers read all data under one root**, except a personal head, which comes from its folder, and the code, which comes from `code_root`.

Decisions:

1. **One member, `data: {package name: content_sha256}`, sorted by name, in each identity.** The schema names stay `/1` until slice 14. The members that held data rows keep what is not package data: a configuration, the atlas, the runtime rows.
2. **Which packages a key names is what today's rows select.** A coordinate evaluation and the editor: `base`, the nominal table when there is one, the scenario's table and the head that a request names. A radius search: `base`, and the head or heads of a head or joint search. Reception version 1: `base`; version 2 through its forward identity.
3. **A package is identified where it is read, by one formula.** From the store: the installed manifest, with every file checked against it and a file the manifest does not list refused. From a root: the catalog's set of files for that package, hashed as found. Both are remembered in the process by real path and file stamp. A checkout root that holds the published bytes therefore gives the published digest, and a bank or a head built locally gets the digest of what it is.
4. **A personal head is `head-personal-<id>`**, identified by the head's rule on its folder. The `workspace:` rows leave.
5. **On the science side, one module of the standard library, `adapters/data_files.py`:** a value that holds the root and one directory for each package in use. Every reader takes a plain root, as now, or this value; a reader of one package keeps its `root` parameter and is handed that package's directory. `forward/head_package.py` and `forward/surface_admissibility.py` are not edited; `forward/scalp_node_table.py` is, and its outgoing digest is listed for the stages of the head builder.
6. **The service tells the worker where each package is.** A worker does not look for the store itself.
7. **Where a package comes from.** A checkout takes it from its root when the root holds it, else from the store. The installed form takes the store only, and `install` stops composing a root; `compose` stays as a command.
8. **The comparisons with the Node host** get a seventh departure, `data-as-packages`. The host's building of data rows moves to the test support, and the frozen rules install it, as slice 5 did for the code.
9. **Left to later slices:** the runtime rows and `python` (10); the key of the forward cache, which still holds the admission pointer's path (10); the configuration and atlas rows, and the configuration that a radius identity names and nothing reads (13); the members this slice empties, and `/2` (14).

Order:

| # | Step | Files a worker runs | Keys |
| --- | --- | --- | --- |
| 0 | The whole-output tool also compares identities; the outputs before the slice are kept | none | the same |
| 1 | The service can identify a package, from a root and from the store; nothing uses it yet | none | the same |
| 2 | The evaluation, the editor, reception version 2 and the studies name packages | none | change |
| 3 | The radius searches and reception version 1 name packages; the check at publication reads the package's digest | none | change |
| 4 | The readers take the data value and the workers its argument; the service passes none yet | edited | change, with the code |
| 5 | The service passes the directories; the store as a source; the installed form without a composed root | none | the same as step 4 |
| 6 | Documents, dead code, the review, the result | none | the same |

What each comparison shows. Steps 2 and 3 edit no file a worker runs, so every result file is the same text, and in each identity every row that left is a file of a package now in `data`, with the digest its package's manifest gives (a package holds more files than the rows named: step 1 counted them), while the rows that stay are unchanged and in their order. Step 4 is under the replay of the request suite, with whole outputs compared. Step 5 gives step 4's keys in a checkout; in the store form it is checked on a second scratch root that has the code and no data, with the packages installed from the first: the same numbers bit for bit and the same `data`. Whole keys cannot be equal across two roots before slice 10, because `python` is still an absolute path.

**Step 1 is done** (2026-12-12, one local commit; no key changed). `jobs/data_packages.py` identifies a package from a root and from the store, with a memo that reads no file for an unchanged package; on the real data the 15 packages identified from a root have the published digests, each in 0.15 to 0.52 s the first time. What it found for the steps after it: a personal head is named `head-` and its whole identifier (`head-personal-0123456789ab`); `stages.json` is a file of a head only when it is there, so a head without it is a package of nine files with another digest; `base` is the files its manifest lists, so a pointer that names a bank at another path names bytes outside the package, and step 2 must refuse a pointed file that is not of the package, as it must keep today's checks of a pointer against what it names; the memo's stamp has the change time beside the four of 0003, which sees bytes rewritten under an old modification time; the messages of a refusal are new and are not yet in the interface's catalogue of translations.

Put to the user before step 2 (a key changes there):

- **Every file of a package enters every key that names it.** 0003 chose the package's content digest. Of the 21 files of `base`, today's rows of an evaluation name 12; the other nine are `data/SOURCES.md`, the candidate report, three result reports and four pointers. A head's rows are nine of its ten files; the tenth, `stages.json`, enters with the package. With the rule as written, an edit of `data/SOURCES.md` changes every key. The alternative is to take the documents out of `base` first, which is a change of the packages.
- **Every key changes three more times** (steps 2, 3 and 4), so cached results are computed again each time; decision F4 accepts this for the phase. Old records stay on disk and readable, snapshots stay valid, and a draft of a study reports that its identity changed.
- **The check of the store form copies about 18 GB** of packages into a scratch directory, which is removed afterwards.

**Result of slice 9: done on macOS arm64, 2026-12-12** (the maintainer accepted the three consequences above: every file of a package is in every key that names it, the keys change three more times, the scratch copy). Six local commits, one a step.

What is in place:

| Part | Where | What it does |
| --- | --- | --- |
| The member `data` | `jobs/identity.py` (`Rows`, `DataRules`), `jobs/head_search.py`, `jobs/reception.py`, `jobs/radius.py` | `{package name: content_sha256}`, sorted by name, in the identity of an evaluation, an edit, a simulation of either version, a radius, head or joint search; the rows that were files of a package are gone from `digests`, `inputs`, `head.digests` and `shared_heads.digests` |
| The packages of a request | `jobs/data_packages.py` (`PackageIdentities`, `Locations`) | identified from a root or from the store by one formula, remembered by file stamps; found in the root when the root holds them, else in the store; in the installed form in the store alone |
| The readers | `adapters/data_files.py` and the readers of `forward` and `workflows` | a `DataFiles` is a root with the directory of each package; `root / relative` is the file in the package that holds it; caches and records are written under the root |
| The workers | `jobs/launch.py`, the workers' entries | the service gives the directories of the packages its root does not hold in `EEGLAYOUTLAB_DATA_PACKAGES`; a root that holds its data gives none |
| Installing | `data/cli.py`, `cli/quickstart.py`, the interface's hints | no root is composed; `--compose` and `eeglayoutlab data compose` stay |
| The Node comparisons | `tests/service/key_parity_support.py` | a seventh departure, `data-as-packages`; the host's rule (each data file a row) is installed with the frozen rules |

What was checked, on the scratch root of plan 0005 and its copy without data:

- **The identities follow the rule of the slice.** `tests/regression/whole_outputs.py compare-identities` pairs every identity before and after: 69 identities of the request suite and 17 formed directly (the evaluation with each scenario, two heads, a prior and a protocol; the editor's; signal simulation's of both versions; the radius, head and joint searches). In all of them every row that left is a file of a package of `data`, with the digest the file has; the rows that stay have their values and their order; no row is new; every other member is equal; and each content digest is the one `data/packages.json` publishes.
- **No result changed.** After each of steps 2 to 5 the request suite gives the recorded numbers bit for bit (118 cases, 4 examples, the prior fit), and the text of its 198 result files and 7 exported files, without the identities, is the text of before the slice, line for line.
- **The store form.** A root with the code and no data, and the fifteen packages installed in a scratch store (17 GB, copied from the scratch root): the same recorded numbers bit for bit, the same result text line for line (the provenance paths among it), and the same `data` in all 69 identities and in the 17 formed directly.
- The whole Python suite after step 5: 52,146 passed, none failed; the 82 recorded comparisons with the Node host replayed. The push gate after every step.

Departures from the way of doing set out above:

- **A worker is told its packages in an environment variable**, `EEGLAYOUTLAB_DATA_PACKAGES`, not by an argument: the workers take their input in four different ways (standard input alone, `--repository-root`, `--head-root`, a served loop), and one variable reaches all of them through the one function that builds a worker's environment.
- **The rule that says which package a path belongs to is written twice**, in `adapters/data_files.py` for the workers and in `jobs/data_packages.py` for the service, because the task system imports no module a worker runs (slice 7). A test holds the two together, on the variable, on the package of a path and on where both find a list of paths that are not written as a package writes them.
- **A package the root lacks is taken from the store also when the root holds others** (decision 7 as written). A checkout with its own bank and no table therefore uses an installed table; when that table was built for another bank, the evaluation is refused by the table's own check, where it solved by FEM before. The tests start with an empty store; a tool run by hand reads the store of the machine.
- **`RADIUS_INPUTS` is the search configuration alone.** The two pointers it held are files of `base`.
- **The base files of the synthetic test roots are under `data/external`**, where a package can hold them, with the list `data/manifest.json`; under the Node host's rules the roots are the ones its recorded answers were made on.

Review: one independent round. It found no case where a key names other bytes than a worker reads. It found, and the fix follows each: the head and Ernie measurements were read under the root in the store form (read where the package is); the service and the workers chose a package differently for a path with `..` in it, an empty path and a directory (one rule: the package is read off the normalized path, an empty path is the root's, and a path of `base` is the package's only where the package has a file, never a directory, so nothing a worker writes can land in a package); with two installed versions of a package a read took the first while the identity refused (no version is chosen, the read fails under the root, the identity refuses by name); `doctor --data-dir` did not look in that directory (it does; `serve` and the calculation commands read `EEGLAYOUTLAB_DATA_DIR`, which the documents now say); the head builder read the bank under the root alone (it reads where the base package is; its outgoing digests are in `SAME_STAGE_CODE`); a warm radius worker's fingerprint did not hold the data packages (it does). Tests were added for the store form of the input check, for two installed versions and for the paths above.

Found and left:

- **The table builder and `radius_capacity` read a plain root.** They are maintainer tools that write into a root; building a table for a head of the store, or measuring capacity without a root that holds the bank, is not possible. A personal head is built in its own folder and is not affected.
- **The Ernie m2m folder a personal-head build needs** (`data/external/simnibs4_examples/m2m_ernie`) is in no package, so that build needs a root that holds it, as before.
- **`serve` has no `--data-dir`.** It reads the variable; `quickstart --data-dir` sets it for the service it starts.
- **`InputIntegrity`'s `workspace:` rows** are read by no identity any more (a personal head is a package of its folder); the code stays until slice 14 empties the members.
- **Not checked:** a conda build of the installed form with the store as its only source (the synthetic installed prefix of the tests is), Linux, CI for the local commits, a real build of a head or a table, a real FEM solve without a table.

**How slice 10 is done** (written before the work, 2026-12-12, from a reading of every place where an interpreter, a platform or an absolute path enters a key).

What exists:

- **The interpreter is in a key four ways.** As the member `python` of an evaluation's identity, which is the interpreter string itself (an absolute path, or `python3`), and through it in an edit, in signal simulation's version 2 (`forward`) and in a study. As rows of `digests` (`.runtime/...` or `environment:...`: the interpreter, every conda record of the managed runtime or the closure of the environment's, the metadata of a few distributions, two files of SimNIBS), only when the string is exactly the managed or the installed interpreter. As the member `runtime`, a fingerprint `{machine, numpy, python, scipy, system}` that a subprocess gives. And in version 2 as `numerical_runtime_sha256`, the digest of an inspector's reading of the native prefix: absolute paths, every conda record, every source and library file of four distributions.
- **The forward cache's key** (formed in the worker) holds that same reading, `native_runtime`, with its absolute paths.
- **No key names the platform** but through `system` and `machine` of the fingerprint.
- **The managed runtime is a conda prefix with pip distributions in it:** numpy, SciPy, the BLAS and the OpenMP library have conda records (version and build); SimNIBS, cortech, numba, llvmlite, nibabel and threadpoolctl have distribution metadata alone (version and wheel tag). A checkout's `.venv` is a virtual environment of that prefix.

Decisions (0003 sections 3 and 4, and what they leave open):

1. **One member, `runtime: {platform, distributions}`.** `platform` is the conda name of the machine (`osx-arm64`, `linux-64`, ...). `distributions` is `{name: "version build"}`, sorted by name, for those of a fixed list that the interpreter's prefix has: `python`, `numpy`, `scipy`, `numba`, `llvmlite`, `nibabel`, `cortech`, `matplotlib` (the conda record `matplotlib-base` is it), `threadpoolctl`, `libblas`, `libcblas`, `liblapack`, `libopenblas`, `mkl`, `blis`, `llvm-openmp`, `libgomp`; and, for the calculations that can solve FEM (the evaluation, the edit, version 2 and the forward cache), `simnibs`, `mumps-seq`, `mumps-mpi`, `python-mumps` and `libscotch`. A distribution that is not there is not named.
2. **Where a version and a build come from.** The conda record of the prefix when there is one (`version` and `build`); else the distribution's metadata, `version` and the tag of its `WHEEL`. A virtual environment is read with the prefix it stands on. A distribution installed from a directory (`direct_url.json` with `dir_info`, editable or not) has instead of a build the digest of the files its `RECORD` lists: 0003's rule for a modified distribution. A distribution installed from a wheel file (`archive_info`, which conda's own numpy and the pinned SimNIBS wheel have) is not a modified one.
3. **Read in the interpreter that computes, by one file.** `adapters/runtime_identity.py` (the standard library alone) gives the member; a worker calls it, and the service runs it as a script under the interpreter (`python -I <root>/src/eeglayoutlab/adapters/runtime_identity.py`), as it ran its fingerprint probe. The answer is remembered for the interpreter while the prefix's `conda-meta` and `site-packages` directories keep their stamps, so an upgrade in place is seen. An interpreter that cannot be run gives `{'python': None}`, as now.
4. **What leaves.** The member `python`; the runtime and environment rows of `digests`, `head.digests` and `shared_heads.digests`; the fingerprint. `numerical_runtime_sha256` stays as a member until slice 14 and holds the digest of `runtime`; the inspector that gave it is no longer run for a key. The forward cache's `native_runtime` becomes the same member.
5. **The table builder keeps the old reading** for `native_runtime_sha256` of a table's manifest, which is package data and is not rebuilt here.
6. **The comparisons with the Node host** get an eighth departure, `runtime-by-distribution`; the host's rule is installed with the frozen rules.
7. **Left to later slices:** the root-relative paths of the head and admission files in the forward cache's key, which the content of the packages now covers (11, with the cache's move); the members this slice empties (14).

What shows it: the identities of the two roots of slice 9's check (the scratch root, and the root without data at another path with the packages in the store) are equal byte for byte, and so are their keys, where they differed in `python` and nothing else that mattered; the request suite gives the recorded numbers and the same result text; the identity of the scratch root changes in the members above alone.

**Result of slice 10: done on macOS arm64, 2026-12-12.** Two local commits and this one.

What is in place:

| Part | Where | What it does |
| --- | --- | --- |
| The member `runtime` | `adapters/runtime_identity.py` | `{platform, distributions}` of the running interpreter: the conda name of the platform; of a fixed list, each distribution it has as `"version build"` |
| The service's reading | `jobs/fingerprint.py` (`runtime_identity`) | runs that file under the interpreter that computes, with a worker's import path; remembers the answer while the file, the interpreter and the directories it read keep their stamps |
| The identities | `jobs/identity.py` (`RuntimeRules`), `jobs/radius.py`, `jobs/head_search.py`, `jobs/reception.py`, `cli/run.py` | no member `python`, no row of a prefix; `numerical_runtime_sha256` is the digest of `runtime` |
| The forward cache | `forward/reception_forward_provider.py` (`_runtime_member`) | its key holds the same member |
| The Node comparisons | `tests/service/key_parity_support.py` | an eighth departure, `runtime-by-distribution` |

What was checked:

- **The same key at another path, in another form.** On the scratch root, which holds its data, and on the root without data at another path with the fifteen packages in a store: the 69 identities of the request suite are equal byte for byte and so are the 69 keys; the 17 identities formed directly are one file byte for byte. No identity holds an absolute path.
- **No result changed.** The recorded numbers bit for bit in both forms (118 cases, 4 examples, the prior fit), and the result text of before slice 9, line for line.
- The reading against the real environments by hand (the managed runtime, the checkout's virtual environment of it, the system's Python): each named distribution has the version and build of its conda record or the version and tag of its metadata. One reading takes 0.1 s.
- The push gate after each change.

How 0003's rule was filled in (decisions of this slice):

- **A distribution in the site directory with another version than the conda record names itself** (pip installed over conda; a virtual environment's own copy): the site directory is what is imported.
- **A wheel file is not a modification.** `direct_url.json` with `archive_info` (conda's own builds, the pinned SimNIBS wheel) is an ordinary distribution; `dir_info` is named by the digest of its files, without the files that hold where it was installed from; `vcs_info` by its commit; an egg by its version.
- **The FEM distributions** (SimNIBS, MUMPS, SCOTCH) are named for the evaluation, the edit, version 2 and the forward cache; the radius, head and joint searches superpose tables and name none.
- **A reading that failed is `{'python': None}`,** as the fingerprint was, and is asked again after a minute.

Review: one independent round. It confirmed that no path is left in a key or in the forward cache's key, that the reading agrees with the environments, and that the FEM flag is right for each kind. It found, and each is fixed with a test: the reading hashed every distribution installed from a directory, listed or not, and walked the whole checkout for the editable project (3.5 to 6.7 s a reading; now only a listed distribution without a matching record is read that far, and hidden and build directories are not walked); a conda record won over a newer pip distribution of the same name; the digest of a directory-installed distribution held the place it was installed from; a failed reading was remembered until the service restarted; the memo did not see an edit of a directory-installed distribution (such an answer is no longer remembered); the reading ran with `-I`, which hides an import path a worker has (it runs with `-P`); eggs and repository installs were not told apart; and a library record's `provenance.file` of an offline report was cut by the root's length when the report is in the store (slice 9's code; it is the path below the package's directory now).

Found and left:

- **The inspector of version 2** (`jobs/runtime_digest.py`, the two inspector workers, the watch module) is run for no key under the service's rules; it is still built, still in the code of a version 2 identity, and still what the Node comparisons and a caller with its own reader use. It leaves with the members this slice emptied (slice 14).
- **The forward cache's key** still holds `python` (`sys.version`), `numpy` and `scipy` beside the member that names them, and the root-relative paths of the head and admission files (slice 11).
- **A distribution on `PYTHONPATH` without metadata, and two metadata directories of one name in one site directory,** are not told apart from what the first metadata found says.
- **The table builder** records the old file-by-file reading in a table's manifest, which is package data.
- **Not checked:** Linux and its `libgomp` record, an MKL environment, a conda build, CI for the local commits.

**How slice 11 is done** (written before the work, 2026-12-12, from a reading of every path under `results/v2` that is not package data).

What exists:

- **Records** of five kinds are under the scientific root, `R/results/v2/<kind>_jobs/<key>/` (`cache.json`, and `request.json` and `job.json` under each job id), all through one class, `jobs/records.RecordStore(root)`, whose checks keep every path inside the root. The library, the editor's and signal simulation's listings, a study's and a project's snapshots, the sweep preview, `doctor` and the backup script walk those trees.
- **The execution locks** are files of `R/results/v2`.
- **A worker writes three caches under the root:** the native forward cache and the fields a design shares with it (`results/v2/reception_forward`), and the bank's mapped copy (`results/v2/bank_mmap`). It is told no place for them.
- **Two references name a record by its path:** `provenance.design_result` of a saved coordinate evaluation used as a layout (`{path, sha256}`; the version 2 worker opens that path under the root and checks its bytes), and `provenance.file` of a library row of a radius search. Both are in the key of a version 2 simulation, through `record_provenance`. `provenance.file` of an offline row names a file of the base package, not a record.
- **`serve` refuses a root it cannot write to**, because records were kept there.

Decisions:

1. **Records are in `<data dir>/results/<kind>/<key>/`,** with the files they had; the kinds are `radius-search`, `design-evaluation`, `electrode-editor`, `source-reception` and `source-reception-v2`. `RecordStore` is given that directory; the old trees keep their names in one table for the import of a legacy workspace and for slice 12's reader, and nothing writes them.
2. **A reference to a record is `{kind, key, sha256}`** (the digest of the record's `cache.json`): `provenance.design_result`, and a library radius row's `provenance.record` in place of `provenance.file`. A reference to a file of a package keeps its root-relative path and digest.
3. **A worker is told the two places,** as it is told its packages: `EEGLAYOUTLAB_RESULTS` and `EEGLAYOUTLAB_CACHE`. `adapters/data_files.py` gives `record_file(root, kind, key)` and `cache_directory(root)`. A worker started by hand without them keeps its caches under the root it was given, as before.
4. **Caches are in `<data dir>/cache/`:** `reception-forward/` (the native fields and the shared fields) and `bank-mmap/`. A cache entry names its own files relative to the cache directory. The bank's mapped copy no longer removes the copies of other banks, since two roots can share the directory.
5. **The execution locks are in `<data dir>/results/`:** two installations that share a data directory share its slot and publish under one lock.
6. **Nothing is written under the scientific root any more.** The refusal of an unwritable root becomes the refusal of an unwritable data directory.
7. **One data directory:** `data.store.data_dir()` (which honours `EEGLAYOUTLAB_DATA_DIR`) for the packages, the records and the caches; the workspace's own state stays in the workspace.
8. **The tests** get an empty data directory each, not one a session.
9. **Left to slice 12:** reading the records of 0.x under `R/results/v2`. Until then a root's old records are not listed.

Order: (1) the records, their references and the locks; (2) the caches; (3) the refusal, `doctor`, the backup script, the documents, the review, the result. After (1) and after (2): the request suite in both forms, the recorded numbers bit for bit; the result text differs from before in the references and cache paths above and in nothing else.

**Result of slice 11: done on macOS arm64, 2026-12-12.** Four local commits, one a step and one for the review (part of step 1 was committed from GitHub Desktop, `f254a0b`).

What was checked:

- **No result changed, in either form.** After step 1 and after step 2, on the scratch root that holds its data and on the root without data at another path with its packages in a store: 118 cases, 4 examples and the prior fit are the recorded numbers bit for bit, and the two forms' result texts are one file. From slice 10's text they differ in the 73 references and nothing else (48 `design_result` from `{path, sha256}` to `{kind, key, sha256}`, 25 `provenance.file` to `provenance.record`); step 2's texts equal step 1's. The suite's results hold no native cache path (their forward modes are `cached_fem` 83, `exact_bank` 44, `exact_bank_rows` 16, `head_scalp_node_table` 14), so the cache names do not reach them.
- **Nothing is written under a root.** No file under either root changed during those runs; the records and the bank's mapped copy were in the scratch data directory. A test serves a read-only root, computes a search and finds the root unchanged and the record in the data directory.
- No test reads or writes the data directory of the machine (only the `head-build.lock` of before is there).
- The push gate after each step, and the whole suite after the review: 52,162 passed, 136 skipped, and one failed, the test of the workspace's user context, which expected the platform's data directory where it now follows `EEGLAYOUTLAB_DATA_DIR` (the test is changed).

How the plan was filled in (decisions of this slice):

- **A radius row's reference is `{kind, key}`,** beside its `result_sha256`: it replaces `provenance.file`, which had no digest either. The bundle names the same record with the digest of its `cache.json`, as a coordinate evaluation's reference does.
- **`data_files.cache_directory(root, kind)`** names the kind of cache. A worker started by hand keeps its caches at the old places under its root; `scripts/verify_native_release.py`, which starts workers by hand, therefore uses those.
- **The lock of a native solve is in the shared cache directory:** one direct FEM solve at a time for every installation of the data directory, and one on the command line while the service solves stops at once, as it did for one root.
- **`doctor --json` is `eeglayoutlab-doctor/2`** (`data_directory {path, writable, error}`; the root's `writable` and `error` gone), and `--data-dir` names the directory for the whole report. `quickstart` also checks `packages/`. The lock of a personal head's build follows `EEGLAYOUTLAB_DATA_DIR` (`server.workspace.user_data_dir`).
- **`scripts/backup_service.py` stays the Node host's tool,** which reads that host's records under its checkout.

Review: one independent round. It confirmed that nothing the service runs writes under the root, that two roots share one slot and nothing waits forever, that records stay inside their directory through links, that references are parsed strictly in the bundle and the worker, that a cache name cannot leave the cache directory, that caches shared between roots are keyed by everything that differs, and that `serve`, `quickstart` and `doctor` name one directory. It found, and each is fixed, with a test for each change of code: the showcase builder refused every bundle whose source is a record; the version 2 worker followed a link out of the records' directory when it read a record by kind and key (the digest still guarded the bytes); a data directory below the root through a link stopped every computation at the lock; `record_file` raised `TypeError` for a kind that is not a string; the records' and caches' directories counted as places of data files for the pointer checks; `quickstart` did not check `packages/`; the head build's lock ignored `EEGLAYOUTLAB_DATA_DIR`; three tests whose assertions could not fail (the stop of `serve`, the layout test, `doctor`'s count of records); no test of serving a read-only root, of the worker's reading by kind and key, of `record_file`, of the bank's copy in a cache directory or of the constants the worker's side repeats; stale text in eight documents, a diagram and fifteen module docstrings.

Found and left:

- **Nothing removes old cache entries** (`cache/bank-mmap` is 179 MB a bank version); the documents say `cache/` may be deleted while nothing computes.
- **The forward cache's key** still holds `python`, `numpy` and `scipy` beside the member that names them (slice 14, with the members slice 10 emptied).
- **The tests in one process keep a root's records beside it** (`tests/conftest.py`), so the data directory itself is exercised by the layout test, the read-only serve test and the tests that start a process.
- **In a checkout Python still writes its bytecode under R;** a read-only R is unaffected.
- **The records of 0.x** under `R/results/v2/*_jobs` are not read (slice 12).
- **Not checked:** Linux, CI for the local commits.

**How slice 12 is done** (written before the work, 2026-12-12, from a reading of every reader of records, the web app's library, and the 0.x records of the scratch roots).

What exists:

- **The 0.x records are where 0.x left them:** `R/results/v2/<kind>_jobs/<key>/` of a checkout, or of the environment's `$PREFIX/share/eeglayoutlab/root`. The scratch root holds 71 radius searches, 243 coordinate evaluations, 45 edits, 4 version 1 and 55 version 2 signal simulations, and today's readers accept every one of them (key, checksum, request, validators). Their identity schemas are those of 1.0, so only the tree a record is in tells it apart. The trees also hold the records of slices 3 to 10 of this phase, written there before slice 11.
- **Every reader has one store** (`RecordStore`, the data directory since slice 11). The library's rows of a radius search and of a coordinate evaluation build their references from the layout in force, which would name the data directory for a record that is not there.
- **The web app's actions are gated by `dataset_id`** (simulation, editing, comparison, condition and offset tests, study sources, the design page's restore), and the read-only historical datasets `offline_radius` and `historical_area` already exist, with labels, a filter and the note 此历史协议的记录仅供查看与导出.
- **A receipt of a workspace whose result is a 0.x record** (`saved_result`) answers that the result is missing since slice 11.

Decisions:

1. **One place:** the 0.x trees of the root the service runs on, `R/results/v2/*_jobs` of the checkout or of the environment (slice 13 keeps that path known when the root goes). No setting names another place. Under the frozen Node rules the reader is off, since the store reads those trees itself.
2. **One read-only reader,** `jobs/legacy_records.LegacyRecords(root)`: `keys`, `path`, `stored_cache` and `contained` with the store's checks (a key's directory, `realpath(3)` inside the tree), and no method that writes. A record is checked as today's readers check it; what fails is skipped and counted in the library's warnings.
3. **The library lists 0.x radius searches and coordinate evaluations** as two datasets of their own, `legacy_radius` and `legacy_design_evaluation` (0.x 半径搜索 · 仅供查阅, 0.x 坐标评价 · 仅供查阅), every row `compatible: false`. A row's id is its 0.x key, so labels, annotations and links still name it, and its `provenance` is what the record holds (`provenance.file`, `design_result {path, sha256}`), not built again. A key that is also a record of the data directory is listed once, as that record. The library index keeps their rows in two datasets of its own.
4. **What a 0.x row offers is what 0003 names: opened, compared, exported and cited.** Its layout page, metrics and provenance; the comparison page and Pareto (as a historical row, outside the current group); coordinate exports and the reproducibility bundle (its source `{path, sha256}` below the 0.x tree and the scope 0.x); labels. It is not the parent of an edit, the layout of a signal simulation, the source of a robustness study or the start of condition and offset tests; the service refuses those by dataset, as the web app hides them. Restoring its request in the design page is offered: that starts a new calculation and reuses nothing.
5. **0.x edits and signal simulations are not library rows,** as they never were. A receipt whose result is a 0.x record downloads it from the 0.x tree (`saved_result` reads it when the data directory has none), and `server/legacy_import.py` names the trees by the records module's table.
6. **`doctor`** counts the 0.x trees beside the records (`legacy_records` in `eeglayoutlab-doctor/2`, which is not released yet).
7. **Nothing of a 0.x record enters a key,** and no request is answered from one (0003, decision 4).

Order: (1) the reader, the library rows and the index; (2) the service's refusals, `saved_result`, the bundle, `doctor`, `legacy_import`; (3) the web app (types, labels, filter, the actions of a 0.x row), its build and a look at it in a browser; the documents, the review, the result. After (1): on the scratch root the library lists the 0.x records it accepts, and the request suite's results are unchanged in both forms.

**Result of slice 12: done on macOS arm64, 2026-12-12.** Two local commits, one for step 1 and one for steps 2 and 3 with the review.

What was checked:

- **The library on the scratch root:** of 71 radius searches and 243 coordinate evaluations of 0.x, the library lists the 71 searches and the 229 evaluations (the other 14 are offset trials, which are no row of the library in 0.x or now), 300 rows with no warning, each `compatible: false` with the provenance its record holds; no file under the root changed. In the browser: the filter of 0.x records, a radius search's page (the note, the exports, the bundle, the design page's restore, the comparison and nothing else), a coordinate evaluation's page, and the comparison page with a record of 0.x as design A (its note; no evaluation or offset test offered).
- **No result changed, in either form.** After the review, on the scratch root and on the root without data with its packages in a store: 118 cases, 4 examples and the prior fit are the recorded numbers bit for bit, and both forms give the result text of slice 11, line for line. No file under either root changed, and the data directory of the machine still holds only its `head-build.lock`.
- The whole Python suite after the review: 52,175 passed, 136 skipped, none failed; the 82 recorded comparisons with the Node host replayed. The web app's checks (types, lint, 687 fast tests, the i18n and catalogue checks) and its build. The push gate after each step.

How the plan was filled in (decisions of this slice):

- **The reader is the store with a layout of its own** (`records.LegacyRecordLayout`, `records.legacy_store(root)`), not a class beside it: the same checks of a key's directory and of `realpath(3)`, inside the root's `results/v2` (`LegacyRecordLayout.boundary`), and a layout that refuses every write (`The records of 0.x are only read.`) and has no lock or cache directory. `legacy_store` is `None` under the frozen Node rules. A `get` lists the trees but reads only its own record of 0.x and those not read yet, as it does in the data directory.
- **The index keeps a row of 0.x as it keeps a coordinate evaluation's:** the file's stamp, the row or none, and the digest of the reference report the row read; its schema is `eeglayoutlab-library-index/3`. On the scratch root the first listing of a process reads the 300 records in 2.8 s, and 0.37 s from the index.
- **Where the service has a record to refuse, it refuses one of 0.x:** the editor by its dataset (`A record of 0.x is only read; choose a layout saved by this version`), signal simulation by its dataset as before (a project's snapshot already says such a layout is not simulated). A robustness study and the condition and offset tests are sent coordinates, not a record, so the web app is what does not offer them: a layout page of 0.x offers only the comparison, and the comparison page sets a record of 0.x beside another layout as saved but gives it no design to re-evaluate or offset-test (`tryComparisonDesign`), with a note saying so. **Pareto is the one place of decision 4 left out:** it plots the current comparison groups only and leaves out every historical dataset, so a row of 0.x is not in it either.
- **A layout's page and library group lead with a record of this version** when the layout has one (`byCondition`), so a record of 0.x never hides the questions the current record offers.
- **The design page restores the request of a radius search of 0.x** (with the notice of an older record); a coordinate evaluation of 0.x is exported and imported again to be evaluated anew.
- **The bundle of a radius search of 0.x** names its source by its path and digest, keeps the search's saved history as a current search's bundle does, and takes nothing from today's bank: a snapshot without its coordinates gets the note that they were not loaded.
- **`doctor`** prints `[INFO] Records of 0.x: …` when there are any, and `legacy_records` in the JSON always.

Review: one independent round. It confirmed that no store of 0.x writes, that no lookup, publish or sweep reads the trees of 0.x (a receipt's download alone falls back to them, and only when the data directory has no result), that the editor and signal simulation refuse a record of 0.x, that the web app's edit, simulation, study and coordinate-page gates leave it out, that nothing changes under the frozen Node rules, and that the index rebuilds a key that moves between the data directory and the trees. It found, and each is fixed, with a test for each change of code that fails without it: the bundle of a radius search of 0.x lost the search's saved history (and with it the note meant for a snapshot without coordinates); every `get` read all the records of 0.x again (37 ms where 4 ms is enough); a record's file was held inside the whole root, not inside `results/v2`, so a link to another file of the root was read as a record; a record of 0.x could lead a layout's page and hide the questions of the current record beside it; an imported evaluation of 0.x lost the locations its title names; the documents said the rows are compared where neither the comparison page nor Pareto took them (the comparison page now takes them as saved; Pareto, which plots current groups only, is noted above); stale text in the import's and the library's docstrings and in `docs/command-line.md`, a claim in this result about a project's snapshot that the code did not need (the change is undone), and a test of the Node rules that used a stand-in layout (it now uses the Node host's).

Found and left:

- **Editor drafts and signal simulations of 0.x are not listed** (decision 5); a receipt of 0.x still downloads its result.
- **The records of 0.x stay where they are;** nothing copies or moves them into the data directory.
- **Not checked:** Linux, CI for the local commits.

**How slice 13 is done** (written before the work, 2026-12-12 and 13, from a reading of every place that still needs the scientific root R: worker starts, identities, readers of `configs/` and `webapp/public`, the recipe and its test, the tests' roots; four consequences are put to the user before a key changes, below).

What exists:

- **R holds code, files in no package, and the service's own reads.** Workers start as `python -m eeglayoutlab.workers.<name>` with `R/src` first on their path and `cwd=R`; the service and the workers hash the closure's modules under `R/src` from `R/src/eeglayoutlab/workers/closures.json`; every key's `runtime` member runs `R/src/eeglayoutlab/adapters/runtime_identity.py`; `/api/health` asks for a worker file under `R/src`. Workers find R from `eeglayoutlab.__file__` (`parents[2]`, `adapters/paths.PROJECT_ROOT`) or from `--repository-root`, and `data_files.plain(root)` is where they read the configurations, the atlas and the mapping.
- **Files of R that enter keys:** `configs/ernie_fem_point_pilot.json` (design, editor, personal-head and, through the forward input, reception v2 keys), `configs/conductivity_scenarios.json` (with a scenario), the atlas `webapp/public/models/ernie/source-roi.json` (with a data prior; reception v2 with its definition `source-roi-definition.json`) and `configs/single_head_optimization.json` (every radius, head and shared search), which nothing reads. They are rows named by their path in `digests`, `inputs` and `region_files`; a radius worker's `input_sha256` and the native field cache's head inputs name them by path too.
- **Files of R read without a key:** the mapping `webapp/public/data/ernie-mni-mapping.json` (EEG recordings and priors in workers; the CLI; studies), the two surfaces `scalp.bin` and `ernie-scalp-mni.bin` (the CLI's `verified_surface`), the offline radius dataset `webapp/public/data/single_head_optimization.json` (the library), `configs/radius_capacity.json`, the package index `data/manifest.json` and `data/packages.json`, the runtime locks `configs/runtime/manifest*.json` (deliveries) and `examples/`.
- **What else is under R:** a checkout's `data/` packages (slice 9), the 0.x records and the Node queue under `results/` (slice 12, `legacy_import`), the managed interpreters `.runtime/`, the built interface and the documentation site, and the inputs of the author's tools in no package (the Ernie m2m folder of personal heads; the head and table builders, whose code lists are names in published manifests).
- **The installed form copies R** into `P/share/eeglayoutlab/root` (`build.sh`, about 22 MB of `webapp/public` among it), and "installed form" means "R is that root" in `runtime_config`, `data_packages`, deliveries, `data-status` and `doctor`.
- About 35 test files plant stand-in workers and `closures.json` under a test root's `src` (`tests/worker_files.py`); `tests/service/installed_support.fake_prefix` builds `P/share/eeglayoutlab/root`.

Decisions:

1. **The code tree C is where code and its files are:** a root's `src` when it holds the workers (a checkout's, and a test's planted tree, as `R/src` is today), else the directory that holds the imported `eeglayoutlab` (`model_data.code_tree(root)`). The service hashes a closure under C and a worker hashes its own there. A worker starts as `python -m eeglayoutlab.workers.<name>` with C first on its path unless C is a `site-packages` or `dist-packages` directory, so a managed interpreter imports the package its key names and the environment's interpreter imports its own; the service tells it C (`EEGLAYOUTLAB_CODE_TREE`), and a worker that imports `eeglayoutlab` from elsewhere stops before it computes.
2. **The files workers and the service read become package data, `eeglayoutlab/resources/`** (decision F13): `configs/` (the FEM configuration, the scenarios, the capacity table, the two runtime locks), `ernie/` (the atlas and its definition, the mapping, the two surfaces), `offline/single_head_optimization.json`, `index/` (`manifest.json`, `packages.json`) and `examples/`, about 4.5 MB. Each is a copy of the checkout's file, which the web app, the documents and the maintainer's scripts keep naming; one test and one command (`python -m eeglayoutlab.adapters.model_data --check` / `--write`) hold every copy equal, as `closures.json` is held. Git stores equal bytes once. `model_data.resource(name, root)` is the one reader: `C/eeglayoutlab/resources/<name>`, and under the frozen Node rules the checkout's path of the file under the root, as the Node host read it (a layout like `records.LAYOUT`). Test roots plant their files in their tree's `resources/`.
3. **Declared data files enter the code identity** by 0003's rule for an extension's: a module that reads a resource declares it (`RESOURCES`), the closure manifest records each worker's files beside its modules, and `code` names them `eeglayoutlab/resources/<name>` with their SHA-256. A worker's declared files enter every key of that worker, the scenarios and the atlas included whether a request uses them or not. The rows leave `digests`, `inputs` and `region_files` (slice 14 removes what is left empty); `configs/single_head_optimization.json`, which nothing reads, leaves the radius keys. A radius worker's `input_sha256` and the native field cache's head inputs name the resources the same way, so cached fields are computed again.
4. **No R in the installed form.** The recipe installs no `share/eeglayoutlab/root`: the interface goes to `P/share/eeglayoutlab/web` and the documentation to `P/share/eeglayoutlab/docs`, which `serve` finds from `sys.prefix` when it is not in a checkout. "Installed form" becomes "not in a checkout" everywhere it is asked.
5. **`--root` and `EEG_REPOSITORY_ROOT` name a checkout** (by default the one that holds the package, else none): its `data/` packages, its 0.x records and Node queue, its `.runtime/` interpreters, its built interface and documentation, and the author's tools (`data build`, `compose`, personal heads, the builders), which stay checkout tools as they are in practice today. Without a checkout the service runs on the package, the store and the data directory, and reads the 0.x records of an environment where 0.x left them, `P/share/eeglayoutlab/root/results/v2`, while that folder exists.
6. **Names in records stay** where they name a published file: the offline dataset's `provenance.file`, the builders' code lists, a bundle's `entrypoint`.

Put to the user before step 3 (keys change):

- (a) every key of a worker names its declared files, so an edit of the scenarios or of the atlas computes every design evaluation again, not only those that use them;
- (b) `configs/single_head_optimization.json` leaves the radius keys;
- (c) the installed form puts the interface and the documentation in `P/share/eeglayoutlab/web` and `docs`, not in the package;
- (d) the resources are copies of the checkout's files, held equal by a test, rather than moved.

Order: (1) the resources and their reader, every reader of R's files moved to them, no key changed (a row keeps its name and bytes); (2) code from the package: the closure, the runtime script, the inspector, health, worker starts and the workers' own reading of R, no key changed in a checkout; (3) declared data files in `code`, the rows out, keys change (69 identities follow the rule, whole outputs identical); (4) the installed form without R (recipe, its test, `fake_prefix`, `doctor`, `data-status`, deliveries, `serve`'s defaults, the 0.x path); (5) the documents, the review, the result. After each step: the request suite on the scratch root in both forms.

**Step 1, as done.** Where it departs from the above:

- *The reader is its own module.* `eeglayoutlab/adapters/resources.py` (standard library only, so a worker may import it) holds `RESOURCES`, the ten files moved in this step, and `code_tree`, `base` and `path(name, root)`. The command is `python -m eeglayoutlab.adapters.resources --check` / `--write`, and `tests/test_resources.py` does the same check. Under the frozen Node rules `resources.LAYOUT` is the Node host's, beside `records.LAYOUT` in `tests/service/key_parity_support.py`. `model_data` reads its mapping, atlas and surfaces through it and needs no root; a root that is given must still exist.
- *The copies keep the checkout's paths* under `eeglayoutlab/resources/` (`configs/…`, `webapp/public/…`), 4.2 MB. A reader names one path for both forms, and `data_packages.Locations.base_of` gives the resources' base for a resource, so the integrity checks, the bundle and the library read what the workers read. The index and the examples are not in this step; they leave R with step 4.
- *C is a root's `src` when it holds the package* (`src/eeglayoutlab/__init__.py`), not when it holds the workers. A test that plants its own configuration, atlas or offline dataset makes the root its own code tree's resources (`tests/worker_files.resources_link`: `src/eeglayoutlab/resources` a link to the root, and the package's file). The shared writers do this when they write a resource, as do `forward_inputs` and `write_cache`. A test that plants none reads the package's.
- *`closure --copy-to` copies the resources too,* so the installed root's `src` holds them. `run_test.py` checks them byte for byte against the installed package, and `fake_prefix` copies package data by glob from the package's directory, as setuptools does. A wheel built from this tree carries the ten.
- *Rows did not change; keys did.* Every row keeps its name and bytes. But the code digests of the modules this step edited, and `adapters.resources`, now in 12 of the 14 closures, move the keys of the workers that import them. The whole outputs are compared without identities. "No key changed" above means no row changed.

Checks: the gate passed (415 s). The 41 test files the first gate failed pass. The whole outputs of the QA root and of the code-only root with the 15-package store are equal, and equal to slice 12's (198 JSON files and 7 others, 4 of 4 examples bit for bit, the prior fit), with nothing written under either root.

**Step 2, as done.** The code is read in C:

- *Starts.* `jobs.launch` puts C first on the path (`launch.code_tree`), unless C is a `site-packages` or `dist-packages` directory. It names C and the root to the worker (`EEGLAYOUTLAB_CODE_TREE`, `EEGLAYOUTLAB_ROOT`). `launch.path(root, script)` is where a worker's file is: in C for a module, under the root for a script, which is how the Node host's workers still start under its rules.
- *Hashing.* The service hashes a closure in C (`identity.closure_files`). Its rows stay named `src/…` when C is the root's `src`. When C is elsewhere they become `code:` rows, which `InputIntegrity` reads inside C as it reads `environment:` rows inside P. A worker hashes its own closure in the same C (`adapters.code_identity`). The runtime script (`fingerprint.runtime_identity`), health and the radius search's presence check (`launch.path`) read C too. The inspectors start through `launch`.
- *The worker's own R.* `adapters.paths.PROJECT_ROOT` is the root the service named, else the checkout that holds the package. The four radius and data workers take R from it, not from `eeglayoutlab.__file__`. The head builder takes both names off charm's environment, as it takes off the rest of a module start.
- *A worker run from another package stops.* `eeglayoutlab/workers/__init__.py`, which `python -m` imports before the worker's first line, compares its own directory with the C it was named and exits with a message when they differ. It is the package's only statement besides its import of `os`. The two names are kept in `jobs.launch` and in `adapters.paths`, since the task system imports no module a worker runs, and a test holds them equal.
- *A root without the package now computes with the service's package* instead of being refused with the manifest's message. The listing of an empty root fails at the first input it lacks, the bank's pointer. A root that holds the package without a manifest is still refused.

Checks: the gate passed (407 s), after 14 tests whose roots hold no package were brought to the rule. Two new tests: C in `site-packages` is named but not put on the path, and a worker named another C stops. The whole outputs in both forms are equal to each other and to slice 12's, with nothing written under either root.

**Step 3, as done.** The user accepted (a) to (d) as written (2026-12-13).

- *The declaration.* A module names the resources it reads in a module-level `RESOURCES` tuple. Each item is a string literal or the name of one of the module's own string constants above it. `workers/closure.py` reads the tuple from the module's syntax tree without importing it. It refuses what it cannot follow: another kind of value, any other item, a second declaration, or a name that is not a resource path. The manifest (`eeglayoutlab-worker-closures/2`) records, beside each worker's modules, `resources`: the sorted union of what its closure declares. The catalogue of every resource is now `resources.NAMES`, so that `RESOURCES` means a declaration everywhere.
- *Who declares what.* Seven modules declare:
  - the recording format: the mapping;
  - the data prior: the atlas;
  - the atlas reader: the atlas and its definition;
  - the head model: the scenarios and the FEM configuration;
  - the forward provider: the FEM configuration;
  - the head builder: the FEM configuration;
  - the table builder: the scenarios.

  A test holds every module of a closure to declare each resource whose path it spells as a string constant. Per worker:
  - the design evaluation, the editor, the personal-head evaluation, EEG data and the three radius searches name the scenarios, the FEM configuration, the mapping and the atlas;
  - reception v2 names the scenarios, the FEM configuration, the atlas and its definition;
  - the two reception inspectors and the two builders name the scenarios and the FEM configuration;
  - reception v1 and the history export name none.
- *`code`.* `code` lists the modules, then the declared resources as `eeglayoutlab/resources/<name>` with their SHA-256 in C. The service hashes them in `identity.closure_files`, a worker in `adapters.code_identity`. A `/` sorts after the modules' `.`, so a sorted `code` keeps that order.
- *The rows leave.* `CodeRules` loses `radius_fixed`. The design rules name no configuration (`design_config` and `scenario` are empty; Node's rules keep both), and the prior and the reception regions name no atlas. As a result:
  - the design `digests` is `{}` until slice 14 removes it;
  - the radius `inputs` and v2's `region_files` are left out.

  `identity.ATLAS_FILE`, `ATLAS_DEFINITION_FILE` and `RADIUS_INPUTS` are gone. The identity reads the FEM configuration as `identity.FEM_CONFIG`. A request with a prior or a robustness protocol forms the same identity as one without. A scenario's identity differs only in `data`, by the scenario's packages.
- *Names in results.* A radius search with a prior names the atlas in `input_sha256` as `eeglayoutlab/resources/webapp/public/models/ernie/source-roi.json`. The service checks `input_sha256` against `code`, and against a record's `inputs` for a 0.x record. The native field cache names the FEM configuration the same way among its head inputs, so its fields are computed again.
- *A listing needs every declared file.* Reception v1 reads its record through the library, whose listing hashes the radius code identity. Without the atlas, a v1 request therefore fails as it does without a module of that closure.
- *The tests.* `tests/worker_files.py` gains `declared` and `resource_paths`. `code_tree` plants a one-line stand-in for each declared resource that a test root lacks, after `resources_link`. `closure_paths` stays modules only.

Checks:
- **Gate.** The gate passed (413 s), after 43 tests were brought to the rule. Three tests are new: the declaration and what its reading refuses, every closure module declaring the resources it names, and a declared resource in the code of every worker that reads it.
- **Identities.** `compare-identities --rule resources` (`compare_resources`) checks, before and after:
  - every row that is a resource left;
  - each is in `code` with its digest, except the search configuration, which is in none;
  - the modules are unchanged, then the resources follow, each with the digest of its file;
  - every other member is equal.

  Results:
  - The 17 identities formed on the QA root, and on the code-only root with the 15-package store, follow the rule, with 24 rows left and 72 resources named. The two roots form equal identities before and after.
  - The 69 identities of the request suite's results follow the rule in both forms, with 73 rows left and 276 resources named.
- **Whole outputs.** Without identities, the whole outputs of both forms are equal to each other. They are equal to step 2's but for one line: the prior search's `input_sha256` names the atlas `eeglayoutlab/resources/webapp/public/models/ernie/source-roi.json`, with the same digest.
- **Writes.** Nothing was written under either root.

**How step 4 is done** (written before the work, 2026-12-13, from a survey of every reader of R that is left).

- *Without a checkout the root is the package's resources.* The service's root is the real path of the imported package's `eeglayoutlab/resources` (`runtime.package_root()`), so that every function that takes a root keeps its signature.
  - It always exists and holds R's files at the checkout's paths, and nothing else: no `src/`, `results/`, `.runtime/` or built interface.
  - C is therefore the imported package, the store is the only source of data, and the environment's interpreter runs the workers.
  - Nothing writes there. Records and caches are in the data directory (slice 11), compose refuses, and a test checks that P is unchanged after a served suite.
  - `default_repository_root` is the checkout, else `package_root()`. `installed_form(root)` means the package is in no checkout and the root is `package_root()`. A `--root` naming a checkout is a checkout, whatever runs it.
  - `installed_root`, `INSTALLED_ROOT_RELATIVE` and the root's copy in `build.sh` go.
- *The rest of R's files become resources:* the two runtime locks, the index (`data/manifest.json`, `data/packages.json`) and the examples' inputs, ten files of 123 kB. Their readers read them through `resources.path`. No closure module names them, so no key gains a resource. The code digest of `adapters.resources` changes, as in step 1.
- *The 0.x records have a root of their own,* `runtime.legacy_root(root)`:
  - in a checkout, the checkout;
  - without one, `P/share/eeglayoutlab/root` while its `results/v2` is a directory;
  - else none.

  The library, the bundle, reception, doctor and the 0.x import read through it. Only `results/v2` is read there, never composed data left beside it.
- *The interface and the documentation:* `R/webapp/dist/client` and `R/site` in a checkout, else `P/share/eeglayoutlab/web` and `docs` (answer c). `build.sh` installs them there, without the `.br` and `.gz` sidecars.
- *Checkout tools refuse without a checkout:* `data compose` and `install --compose`, before any write check. The builders and personal heads stay checkout tools (decision 5).
- *Two fixes found by the survey:*
  - The offline dataset's `provenance.file` names the file below the resources' base, so it reads `webapp/public/data/single_head_optimization.json` in both forms again. Since step 1 a real checkout gave `src/eeglayoutlab/resources/…`; the tests' linked resources hid it.
  - The runtime digest's presence check reads `launch.path`.
- *Tests.* `fake_prefix` loses R and gains `web` and `docs`; installed tests fill a store; `run_test.py` checks the new layout.
- *Order.* (a) the resources; (b) `legacy_root`; (c) interface and docs; (d) refusals and the two fixes; (e) the switch: `package_root`, `fake_prefix`, `build.sh`, `run_test.py` and the recipe.

  After (e) comes the request suite in three forms: the QA root; the code-only root with the store; and no root, in a fake prefix with the store. Whole outputs must be equal, identities equal between forms, and nothing written under a root or P.

**Step 4, as done.** As written above, with these departures and additions:

- *Commits.* Parts (a)–(d) were committed before the switch (e). The checks after (a)–(d):
  - whole outputs equal to step 3's in both forms;
  - identities that differ only in the digest of `adapters.resources`;
  - the gate passed (405 s).

  Part (a) also made `examples/README.md` a resource, though nothing reads it, so that an installed environment has the examples' explanation beside their inputs. In a checkout, `examples run --update-expected` reminds the user to copy the new scores into the package.
- *Without a checkout `examples run` refuses an output directory anywhere in P,* not only in the root, since P is the installed application.
- *The tests' installed form is P with its package and a store.* `fake_prefix` builds no root; it has `web`, `docs` and optionally the 0.x folder. Its `bin/python` puts P's site-packages first, as a real environment's interpreter does. `cli/fake_worker.py` reads data from the package directories the service names and hashes its code in the code tree it is named.
  - New tests: the 0.x folder present, absent, and with composed data beside `results/v2` that is never read; and a served session in the installed form leaves P's tree as it was.
- *`closure --copy-to` stays:* `tests/test_workers.py` builds a code-only root with it. `build.sh` no longer uses it.
- *CI.* `.github/workflows/package.yml` no longer composes a cached store, and checks that no `share/eeglayoutlab/root` is installed.
- *The harness runs without a root.* With `EEG_REGRESSION_PACKAGE=DIR` (a copy of the package outside every checkout), `tests/regression/whole_outputs.py` and the baseline import and start that copy, and `--root` is its resources.

Checks:
- The gate passed (408 s).
- The request suite ran in three forms: the QA root; the code-only root with the 15-package store; and no root, the package copied outside the checkout with that store. In the third form `installed_form` holds, there is no 0.x folder, and the workers run on the environment's interpreter.
- In each form, 118 of 118 cases, 4 of 4 examples and the prior fit are the baseline's numbers bit for bit.
- Their whole outputs are equal to one another and to (a)–(d)'s. The 17 identities are equal across the three forms and to (a)–(d)'s, so the switch changes no key.
- Nothing was written under either root or the copied package.
- Not checked: a real `rattler-build` package (`build.sh`, `mkdocs build --strict`, `run_test.py` in a conda environment) and Linux.

**Step 5, as done.** The documents, and one independent review of the slice (`a47dce6..d0639d9`).

- *The documents.* These now describe the code tree, the resources and the installed form without a root:
  - the installation guide in both languages and its storage figure;
  - the command line, the architecture (its section "Code, resources, checkout and workspace") and the data packages;
  - the packaging README, the showcase and the task reconciliation;
  - the user manual in both languages: outside a checkout, the 0.x import needs `--queue-directory`;
  - `CONTRIBUTING.md` (the code tree; `resources --write` and `RESOURCES`), `scripts/README.md` and the release notes;
  - design 0002, which now says that this slice replaced it.

  The recipe no longer lists two test files its test does not run.
- *The review* found three problems. Each is fixed, with a test that fails without the fix:
  - **No other interpreter could run a worker of an installed package.** In the installed form C is `site-packages`, which is never put on a worker's path. An interpreter other than the environment's own, such as one that `EEG_COMPUTE_PYTHON` or `--python` names, therefore could not import `eeglayoutlab`. In 0.x, `R/src` first on the path let it. A worker of the installed form now starts as `python -u -c LOADER eeglayoutlab.workers.<name>` (`jobs.launch.LOADER`). The loader imports only the package `eeglayoutlab`, from the C the service names, and runs the module as `-m` does. Nothing else of `site-packages` is imported, so the interpreter keeps its own numpy. In a checkout the start is `-m`, as before.
  - **An installer that links each file would stop every worker.** `adapters.resources` and `runtime.package_root` found C from the real path of their own file, while the worker's check used the real path of its directory. Where conda links each file into the environment (`always_softlink`), the first is the package cache and the second is the environment. Both now take the real path of the directory, as the check does. This changes the digest of `adapters.resources` again, and with it every key whose closure holds that module.
  - **A declaration that the reading could not see was ignored.** `RESOURCES` is now refused when it is assigned under `if` or `try`, in a function, or extended with `+=`. A name bound again to anything but a string is no longer a constant that an item may name.
- *Left for slice 14.* The docstring of `eeglayoutlab/workers/__init__.py` still speaks of the scientific root and does not name the loader. Editing it changes every key, so it changes with slice 14's keys.

Checks:
- **Gate.** The gate passed on the final code (411 s): 52,158 tests in 14 shards, none failed. The first run after the review failed one test, whose stand-in interpreter did not know the loader's start; it does now.
- **The request suite in three forms.** The three forms are the QA root, the code-only root with the 15-package store, and no root (the package copied outside every checkout, with that store; its workers start through the loader). In each form, 118 of 118 cases, 4 of 4 examples and the prior fit are the baseline's numbers bit for bit.
- **Whole outputs.** Without identities, the whole outputs of the three forms are equal to one another and to step 4's.
- **Identities.** The 17 identities are equal across the three forms. They differ from step 4's only in the digest of `adapters.resources`.
- **Writes.** Nothing was written under either root or the copied package. The machine's data directory still holds only its `head-build.lock`.

**Result of slice 13: done on macOS arm64, 2026-12-13.** Seven local commits: this slice's plan, one for each of steps 1 to 3, two for step 4, and one for step 5 with the review.

There is no scientific root:
- *Code.* The service and the workers read code in the code tree C: a checkout's `src`, or the installed package.
- *Files.* The files they read are 20 resources in `eeglayoutlab/resources`. Each is a copy of the checkout's file, and a command and a test hold them equal.
- *Keys.* A worker's key names the resources its modules declare, beside the modules, and the rows of configuration and atlas files are gone.
- *Installed form.* The installed form has no root. Its root is the package's resources, the interface and the documentation are in `P/share/eeglayoutlab/web` and `docs`, and the records of 0.x are read where 0.x left them, while that folder exists.

What was checked is in each step's notes above. On the final state:
- the gate passed;
- the request suite gives the baseline's numbers bit for bit in all three forms, with whole outputs equal across them;
- nothing was written under a root, the package or the machine's data directory.

Every key changed in this slice:
- in steps 1, 2 and 4 by the code digests of the edited modules;
- in step 3 by the rule the user accepted, which 86 identities were checked to follow;
- in step 5 by the digest of `adapters.resources`.

Departures from "How slice 13 is done":
- The reader is `adapters.resources`, not `model_data`.
- A root without the package computes with the service's package rather than being refused.
- The examples' `README.md` is a resource too.
- In the installed form a worker starts through `jobs.launch.LOADER`, not with `-m`, so that any interpreter runs the installed package.

Found and left:
- **The docstring of `eeglayoutlab/workers/__init__.py`** is stale (step 5); it changes with slice 14's keys.
- **Not checked:**
  - a real `rattler-build` package: `build.sh`, `mkdocs build --strict` and `run_test.py` in a conda environment. mkdocs is not installed here.
  - an installer that links each file, other than in the test's simulation;
  - Linux;
  - CI for the local commits. Public CI fails on 002f5c9; the fix is in these local commits.

**How slice 14 is done** (written before the work, 2026-12-13, from a survey of every identity, every format that holds one or a record reference, the frozen Node rules and the tests of the key behaviour).

What exists:

- **Seven identities under the service's rules**, each with a version string and members that slices 9 to 13 emptied:
  - the design evaluation `design-evaluation-cache/1` (`schema, code, data, digests: {}, threads, runtime`), which the personal head shares and reception v2's `forward` embeds;
  - the editor `electrode-editor-cache/1`, the design's members with its own `code` and `parent_digest`;
  - the radius search `local-radius-queue/1` (`version, code, data, [inputs], threads, runtime`), with `head: {schema, digests: {}}` for a head search and `shared_heads: {…}` for the joint search;
  - reception v1 `source-reception-cache/1` (`…, digests: {}, threads`) and v2 `source-reception-cache/2` (`forward, code` with the inspector's closure, `[region_files]`, `numerical_runtime_sha256`, …);
  - the forward cache key (`reception-exact-forward/2`), which still holds `python`, `numpy` and `scipy` beside its runtime member, and the shared fields' `shared-native-forward/1`.
- **No code reads an identity's version to decide anything;** a stored identity is only hashed again to check its key. Two names are used for the member: `schema` (design, editor) and `version` (radius, reception).
- **About twenty formats hold an identity, its digest or a record reference,** and their readers, in the service and in the web app, compare the version exactly. A record of 0.x goes through the same readers (slice 12).
- **The frozen Node rules** replace the rule objects, not the version strings, so a `/2` would reach the comparisons with the host's recordings.
- **The key matrix of 0003 section 7** has tests for a few kinds only. The checkout against the installed form, the thread count and a declared resource's byte have none.

Decisions:

1. **Every identity under the service's rules gets the member `schema` and a new version.**
   - The design, the editor and the radius search go to `/2`: `design-evaluation-cache/2`, `electrode-editor-cache/2`, `local-radius-queue/2`.
   - Reception's two kinds share one name today, told apart by `/1` and `/2`, so each takes a name of its own: `source-reception-v1-cache/2` and `source-reception-v2-cache/2`.
   - The forward cache's provider version goes to `reception-exact-forward/3`, and the shared fields to `shared-native-forward/2`.
   - The frozen Node rules keep the `/1` strings and Node's shapes, in the test support.
2. **The emptied members leave:**
   - design and v1 `digests`, radius `inputs`, v2 `region_files`;
   - `head.digests` and `shared_heads.digests`: `head` and `shared_heads` keep only their `schema`, which marks the kind;
   - v2's `numerical_runtime_sha256`, which under the service's rules repeats the runtime member of its `forward`, and the inspector's closure in v2's `code`;
   - the forward cache key's `python`, `numpy` and `scipy`.

   The inspector stays as a tool (the release manifest and the Node comparisons run it), in no key. The docstring of `eeglayoutlab/workers/__init__.py` is brought up to date with this change of keys.
3. **The formats that hold an identity or a record reference go to their next version** (0003 section 7), and every reader, in the service and in the web app, accepts both versions, so 0.x records, exports and projects stay readable. A record id counts as a record reference. A coordinate evaluation's result goes to `design-evaluation/2` as well: its `provenance.code_sha256` becomes the digest of its identity's `code`, the closure and its resources (the step after slice 7 left this to here). The editor parent's digest, a digest of the parent's layout, keeps `electrode-editor-parent/1`.
4. **The key matrix is one test module** (`tests/service/test_key_matrix.py`). For each kind it computes keys while one thing varies.
   - *Keys stay equal* for the installation path, a checkout against the installed form (the package copied outside every checkout, with a store), an unrelated distribution in the runtime reading, and a data package's version label.
   - *Keys change* for one byte of a module of the closure, one byte of a declared resource, one byte of a data package's file, a numerical distribution's version or build, the thread count (patched, since it is a constant of each kind) and the platform.
   - The closure guard exists and stays.
5. **Left as they are:**
   - the Node-only rules in the service's modules (interpreter, runtime and environment rows, the `workspace:` rows of `InputIntegrity`), which the frozen rules use;
   - a runtime reading that fails, which enters the key as `{'python': None}`;
   - `MASK_CHECKED_VERSIONS`;
   - the warm radius worker's fingerprint, which is no key.

Order:

1. The identities: decisions 1 and 2. Every key changes.
2. The formats: decision 3, in the service and the web app.
3. The key matrix: decision 4.
4. The documents, one review, the result.

After steps 1 and 2: the gate, and the request suite in the three forms of slice 13. Its numbers must be bit for bit, its whole outputs equal but for the version strings and what is derived from the keys, and the identities must follow the rule of step 1 (`compare-identities --rule slice14`: the version and its member renamed, the emptied members gone, every other member equal).

**Step 1, as done.** As decided above, with these details:

- *Reception's identities are functions* (`reception.v1_identity`, `v2_identity`), as the radius search's was, so the frozen Node rules replace them with the host's (`node_v1_identity`, `node_v2_identity` in `tests/service/key_parity_support.py`). The frozen rules also put back the five version strings (`NODE_IDENTITY_VERSIONS`) and the design's `digests` (`DataRules.digests_member`). The recordings replay unchanged.
- *One radius version.* `head_search` reads `radius.RADIUS_IDENTITY_VERSION`; its copies are gone, and `head` and `shared_heads` hold only `{schema}`. `check_provenance` checks a result's `input_sha256` against `code` alone. `identity.radius_inputs` is gone; `RadiusInputs` carries only `data`.
- *v2's runtime.* Its interpreter, the native one, is the one whose `runtime` its `forward` names, so the key still changes with the native runtime. The inspector runs under the Node host's rules only.
- *What a reader sees.* A v2 result's `provenance.provider_version` is now `reception-exact-forward/3`. No reader checks it, and no data package holds either forward version.
- *Docstrings.* `eeglayoutlab/workers/__init__.py` now describes the code tree, the two starts and the inspector as a tool. The docstrings of the edited modules describe the new members.

Checks:
- **Gate.** The gate passed (403 s).
- **The request suite in the three forms of slice 13.** In each form, 118 of 118 cases, 4 of 4 examples and the prior fit are the baseline's numbers bit for bit.
- **Whole outputs.** The whole outputs of the three forms are equal. They differ from slice 13's only in the 44 lines of `provider_version`.
- **Identities.** The 17 formed identities are equal across the three forms. They and the 69 identities of the suite's results, in both forms, follow the rule (`--rule slice14`). The members that left: 15 and 51 empty `digests`, 2 `numerical_runtime_sha256` and the inspector's 4 modules. The digests that moved are those of the three closure modules this step edited.
- **Writes.** Nothing was written under a root or the package, and the machine's data directory holds only its `head-build.lock`.

**Step 2, as done.** Asked before the step (about twenty formats, their readers in the service and in the web app), the maintainer chose to follow 0003 in full (2026-12-13).

- *What moved.* The formats that hold an identity, its digest, a key or a record id moved to their next version. Writers write it; readers in the service, the command line and the web app read both, so the files of 0.x stay readable.
  - Results: the coordinate evaluation `design-evaluation/2`, the editor `electrode-editor/2`, and reception, whose two kinds shared one name and now each have one: `source-reception-v1/2` and `source-reception-v2/2`.
  - Records and exports: the reproducibility bundle, the annotation, the queue, the record label, the radius sweep, the project and its snapshot, the delivery, the robustness study and its export, the command line's run and study records, all to `/2`.
  - The web app's own exports: the Pareto report, the sweep export and the showcase's display copy, to `/2`.
  - The library index, a cache, to `/4`; an index of `/3` is rebuilt.
- *What stayed.* The editor parent's digest; the formats a user writes (a design submission, a coordinate source, a prior, a channel subset and the like); configuration, diagnostics and data-package formats; and answers of the service that are not stored.
- *A coordinate evaluation's code.* Its `provenance.code_sha256` is the digest of its worker's whole code identity (`code_identity.digest`). A personal head names its own worker. In the web app, a record of 0.x beside one of 1.0 shows that their code differs.
- *0.x files changed under 1.0* (a project, a study, a sweep, a label, the queue) are saved in 1.0's version. The version is set before the change, so no version that was never released can be written.
- *The frozen Node rules* write 0.x's versions (`key_parity_support.versions_of_0x`, `NODE_FORMAT_VERSIONS`). The comparisons of a study's and of an annotation's files with the host's run under those rules too (`tests/conftest.py`), as slice 11's did. The delivery fixtures stay deliveries of 0.x, built under those versions.
- *Each moved format has a test:* it reads 0.x's version and 1.0's, writes 1.0's, and refuses any other.

Checks:
- **Gate.** The gate passed on steps 2 and 3 together (409 s, 52,278 tests). The first run failed one test, which found that the new check of the delivery reader was not mapped in `tests/service/node_tests.toml`; it is now.
- **The web app.** The type check and lint pass, and the 37 changed check scripts pass (414 checks). The live and browser checks were changed but not run.
- **The request suite in the three forms.** In each form, 118 of 118 cases, 4 of 4 examples and the prior fit are the baseline's numbers bit for bit.
- **Whole outputs.** The whole outputs of the three forms are equal to one another. They differ from step 1's only in the version strings:
  - the command line's run (69 lines) and study (1);
  - the coordinate evaluation (49) and the editor (20);
  - reception v2 (88) and v1 (1).
- **Identities.** The 17 formed identities and the 69 of the results are equal to step 1's but for the digests of the closure modules this step edited (`--ignore-code`), and equal across the three forms.
- **Writes.** Nothing was written under a root or the package.

**Step 3, as done** (before step 2, which was waiting on the maintainer's answer; written against step 1's code).

- *The matrix.* `tests/service/test_key_matrix.py` holds 99 cells (9 kinds × 11 rows), one test that the label `threads` names the count, and one test that the table is whole. The kinds are the design, the editor, the personal head, the three radius searches, reception v1 and v2, and the native forward cache.
  - Each cell compares two identities whole: an equal cell has no difference; a changing cell differs only in the member that row names.
  - Five cells are skipped, each with its reason: reception v1 has no runtime member (4 cells), and its closure declares no resource.
- *The runtime reading* is the real `runtime_identity.identity`, run in the test process on a fake conda prefix, with the platform it sees patched.
- *The thread count is set in the worker's code,* by the `threadpool_limits` that wraps the calculation, so it is a byte of the closure and in `code`. The identity's `threads` (the forward key's `thread_limit`) is a label of it.
  - The row changes that `limits` in the test's code tree; the cell is found by reading the source, not by a line number.
  - A second test holds every label equal to the count its worker's code sets.
  - A first version of the row patched the service's constants and found that, for six kinds, the label and the worker's environment (`WORKER_ENV`) are not tied. Neither sets the count the calculation uses.
- *Seen to fail.* Every changing row was broken once on purpose (a digest held fixed, a member not passed on), and its cells failed.

Checks: the module, 104 passed and 5 skipped in 7 s.

**Step 4, as done.** The documents, one independent review of the slice's code (`d820728..9ac5314`), and the fixes.

- *The documents.* These now describe the identities and formats of 1.0:
  - the command line, the architecture (an "Identities" bullet), the robustness studies, the method details;
  - the user manual and the installation guide in both languages, and the showcase;
  - `contracts/api-formats.md` and `contracts/project-formats.md`;
  - the release notes, `CONTRIBUTING.md`, `scripts/README.md`, the packaging README and the examples' README (a resource, copied again);
  - the two test READMEs (the departures from the host, `versions_of_0x`, the key matrix).

  0003 section 7 now says that this slice carried it out. Two texts outside every closure say the new names: the doctor's line on signal simulation v2, and the docstring of `schemas/source_reception.py`.
- *The live key comparison with a Node host is retired,* as slice 1's note foresaw: `webapp/scripts/check-key-parity.mjs`, `check-key-parity-live.mjs` and `helpers/key-parity.mjs`, and their entries in `tests/service/node_tests.toml`. Every key of 1.0 departs from the host's. Its rule for the layouts Node does not take stays in `tests/service/library_support.py`.
- *The review* found no wrong key, unreadable file, refused valid file or accepted invalid one. Its findings, each fixed:
  - **Reception v1 named no runtime,** in 0.x as since, so a result of one platform or numerical library was reused on another, against 0003 section 7. `v1_identity` now names the runtime of its interpreter (the service's compute interpreter, as the radius search does). The frozen Node rules keep the host's v1 identity.
  - **The matrix compared keys only,** not the identities whole, and **its runtime stub answered for any interpreter.** Each changing cell now diffs the two identities and allows a difference only where its row says (`CHANGED`). Each equal cell also holds the identities equal. The stub answers per interpreter, and a new row varies the other interpreter's numpy and holds every key equal. Which interpreter each kind reads, checked in the code: the compute interpreter for the radius search and v1; the native one for the design, the editor, the personal head, the head and joint searches, v2 and the native cache.
  - The web app's fallback names of a reception protocol were 0.x's; a comment in `workspace_studies.py` was cut short.

Checks:
- **The matrix.** 108 cells (9 kinds × 12 rows), 9 tests of the label `threads` and one of the table: 117 passed and 1 skipped (v1's closure declares no resource) in 8 s.
- **Gate.** The gate passed on the final code (420 s, 52,291 tests).
- **The request suite in the three forms.** In each form, 118 of 118 cases, 4 of 4 examples and the prior fit are the baseline's numbers bit for bit.
- **Whole outputs.** The whole outputs are equal across the three forms and to step 2's.
- **Identities.** The 17 formed identities are equal across the forms. They differ from step 2's only in reception v1's new `runtime` (`platform` and `distributions`).
- **Writes.** Nothing was written under a root or the package, and the machine's data directory holds only its `head-build.lock`.

**Result of slice 14: done on macOS arm64, 2026-12-13.** Four local commits: the plan, step 1, steps 2 and 3, and step 4 with the review.

- *Identities.* Every identity under the service's rules names its version in `schema` at 1.0's, and holds what can change its result and nothing emptied: the request, the code of its worker's closure with the resources it declares, the data packages, the runtime of its interpreter, and the thread count its code sets. Reception v1 gained its runtime. The runtime inspector is a tool in no key.
- *Formats.* About twenty result and record formats moved to their next version. Their readers, in the service, the command line and the web app, read 0.x's and 1.0's.
- *Tests.* The key matrix of 0003 section 7 is a test (`tests/service/test_key_matrix.py`). The frozen Node rules still replay the host's recordings with its versions and shapes.

Found and left:
- *Forward cache key.* It names `python`, `numpy` and `scipy` only through the runtime member now. An interpreter with neither conda records nor the distributions' metadata names neither of them. This is the rule of every identity since slice 10.
- *Annotation ids.* An annotation's id covers its version, so an annotation saved again under 1.0 with the same names is a second file beside 0.x's, and both are listed.
- *The code note.* A personal head's evaluation and Ernie's now have different `code_sha256`, so the web app's comparison also says their code differs (it already says their heads differ).
- *Not checked:* the web app's live and browser checks that step 2 changed; a conda build; Linux; CI for the local commits.

### Slice 15 — the public Python API

- `eeglayoutlab/api.py`: design evaluation and layout search as synchronous calls, the coordinate imports and exports, the priors, the comparisons. Importing it sets nothing and needs no service dependency; each entry is tested from a fresh process.

**How slice 15 is done** (written before the work, 2026-12-13, from a survey of the command line, the use cases it calls, their side effects and their dependencies; three questions were put to the maintainer first).

What exists:

- **The command line computes in two ways.**
  - In its own process: the coordinate import (`design`), the exports, the Pareto report and the channel subsets.
  - In a worker process under the managed interpreter: the evaluation, the search, a study, a prior and an EEG summary.

  It writes no records and looks up no cached result. Its workers keep the performance caches of the data directory (`<data dir>/cache`).
- **The use cases can run in a caller's process:**
  - `workflows.design_evaluation.evaluate` and `workflows.radius_search.LocalRadiusComputer` (with `head_search` and `shared_radius_search` for other heads);
  - `workflows.coordinates` and the coordinate formats;
  - `workflows.data_prior` and `fmri_prior`;
  - `core.pareto` and `core.recordings.channel_subset`.

  Each validates its own request strictly and needs no pydantic. An evaluation of bank coordinates needs only the `base` package. New coordinates need the scalp-node table, and without it fall back to FEM, which only the SimNIBS interpreter has.
- **Importing them sets nothing,** as principle 2 required: no thread variable, no bytecode flag, no path, logging or signal handler. Three things still need care:
  - the default root of `adapters.paths`, which in the installed form is `lib/pythonX.Y`;
  - the caches a plain root puts under `R/results/v2`;
  - the request normalization of the service, which is pydantic's.

Decisions (the maintainer's answers of 2026-12-13 to the first three):

1. **No records and no cached results.** A call computes and returns its result, as the command line does, and forms no key. The performance caches stay where a worker keeps them, in `<data dir>/cache`.
2. **What needs FEM is refused.** Examples are new coordinates without the scalp-node table, or a scenario or head whose table is not installed. The error names the missing package and the command line's `eeglayoutlab evaluate`, which computes it in the managed interpreter. A call never starts a process.
3. **Functions with keyword arguments.** Each use case is a function of typed arguments (numbers, strings, sequences of coordinates and names, `None` for a default). It builds the canonical request a worker reads, and the workflow's own validation checks it, so the API needs no service dependency. The results are the wire dictionaries the command line writes (`design-evaluation/2` and the others).
4. **No effect on the caller's process.**
   - Each calculation runs inside the thread limit its worker sets (`threadpool_limits`, restored after), so its numbers are a worker's on the same runtime.
   - A call sets no environment variable and writes nothing but the data directory's caches.
   - The root and the data files are passed explicitly: the root is `runtime.repository_root()`, and the packages come from the store.
   - A progress callback `progress(fraction, message)` is optional.
5. **The surface.** `eeglayoutlab.api.__all__` is the public surface of 1.0:
   - design evaluation;
   - layout search, on Ernie and on an installed head;
   - the coordinate imports, the placement on Ernie and the exports;
   - the EEG summary and the data prior's fit, and the fMRI prior;
   - the Pareto report and the channel subsets.

   A study is a loop over evaluations and is left to the caller. Signal simulation, the editor and the head builders stay in the service and on the command line. The HTTP header's `API_VERSION` keeps its name.
6. **Tests.** Each entry is tested from a fresh process. Importing `eeglayoutlab.api` changes no environment variable, flag, path or thread limit, and loads no pydantic, fastapi, starlette, uvicorn or `eeglayoutlab.server`. A call gives the numbers of the command line's worker on the same request and interpreter, and leaves the process as it found it. A request that needs FEM is refused before anything is computed.
7. **The documents.** A page `docs/python-api.md`, linked from the user manual, and the release notes.

Order:
1. `eeglayoutlab/api.py` with its tests.
2. The documents, one review, the result.

After step 1: the gate.

**Step 1, as done.** `eeglayoutlab/api.py` exports eleven functions and two exceptions:

- `evaluate_design` and `search_layout` (Ernie, an installed head, or several heads at once);
- `read_coordinates`, `place_on_ernie` and `export_coordinates`;
- `summarize_recording`, `fit_data_prior`, `project_fmri_peaks` and `project_fmri_volume`;
- `rank_results` and `select_channels`;
- `MissingDataPackage`, and its kind `NeedsFEM`.

How the functions work:
- *Requests.* Each builds the request the command line forms for the same options and passes it to the use case's own validation; tests hold the requests byte-equal to the command line's.
- *Thread limits.* A calculation runs under the thread limit the command line's worker computes with: one for an evaluation and an EEG summary, two for a search, four for the data prior's fit. The command line starts that worker with four, and the worker's later setting of the variables to one reaches no library already loaded. The modules of the worker's import closure are imported first.
- *The environment.* threadpoolctl sets `KMP_DUPLICATE_LIB_OK` when it is imported, and Intel's OpenMP reads it when a runtime starts. The API therefore sets that variable only while a calculation runs, as a worker has it, and removes it after.
- *Refusals before anything is computed:*
  - new coordinates without the scalp-node table (`NeedsFEM`, naming `eeglayoutlab evaluate`);
  - a scenario, head or `base` that is not installed (`MissingDataPackage`);
  - a request the capacity table proves impossible.

The read and export dispatch of `eeglayoutlab design` and `export` moved from `cli/science.py` to `eeglayoutlab/layout_files.py`. The command line and the API both use it, and the command line's outputs are byte for byte as before on the cases tried.

The gate passed (409 s, 52,312 tests).

**Step 2, as done.** The documents, one independent review, and the fixes.

- *The documents.* `docs/python-api.md` is new, in the mkdocs navigation and linked from both user manuals, the README and the command line page. The architecture places `api.py` and `layout_files.py` above the layers. The release notes have the entry.
- *The review* confirmed:
  - the requests equal the command line's;
  - the FEM refusals follow how the evaluation picks its forward mode;
  - the caches go to the data directory, also in the installed form;
  - the moved dispatch is byte-equal on 15 cases.

  Its findings, each reproduced and fixed:
  - **Two threads calling the API** restored the environment and the thread limits out of order and left the process changed. Calculations now hold one re-entrant lock: they run one at a time, and a progress callback may call the API again.
  - **The fit ran at one thread,** where the command line's worker runs at four. It now runs at four, and a test compares its numbers with the worker's when the scalp-node table is installed. The test ran against the slice's store: equal.
  - Smaller findings:
    - a noise model in another key order gave a request of other bytes (now rebuilt in the canonical order);
    - a `root` holding another checkout's code would have named that code in the result's provenance (now refused);
    - a missing `base` surfaced as a bare `FileNotFoundError` (now `MissingDataPackage('base')`);
    - an environment naming another code tree stopped the caller with `SystemExit`. `jobs/identity.py`, which no worker imports, now imports the closure module only where it reads it. The API reads `workers/closures.json` itself.
  - *Tests the review asked for.* A progress report now checks the thread limit during each calculation, and a test runs two threads with a nested call.
  - *Documented, not changed.* Python's import system may write the bytecode of the modules a first call imports, as for any import.

Checks:
- **The API's tests.** 31 tests; 30 pass and one is skipped without the scalp-node table. The skipped one passed against the slice's store.
- **Related suites.** The structure, key matrix and design-export tests: 218 passed and 2 skipped. The web app's i18n check passed (46 of 46).
- **Not run.** mkdocs is not installed here, so `mkdocs build --strict` did not run.
- **The first gate failed in three of the API's tests.** The gate's own interpreter has numpy's pip wheel, built on Accelerate, in which threadpoolctl sees no thread pool, and its tree has no bank. Two tests asked for a pool at the worker's count; they now ask for none where a fresh process shows none. The test of uninstalled packages needs `base`, without which every call is refused for `base` first; it is now skipped without the bank, as the other tests that compute are. The page says that Accelerate is not limited. The API's tests pass under both interpreters, 30 passed and one skipped each.
- **Gate.** The gate passed on the final code (410 s, 52,316 tests).

**Result of slice 15: done on macOS arm64, 2026-12-13.** Three local commits: the plan, step 1, and step 2 with the review.

`eeglayoutlab.api` is the public Python surface of 1.0. It computes in the caller's process with the command line's numbers, refuses what needs FEM or a missing package before computing, and leaves the process as it found it. Its use cases are design evaluation, layout search, the coordinate files, the EEG summary and the priors, and the comparisons.

Found and left:
- *The bank is read twice* when an installation without the scalp-node table evaluates new coordinates: once for the refusal and once by the evaluation (about 0.1 s).
- *The tests compare the shared dispatch with itself.* They compare the API's coordinate files with the command line's, which now share `layout_files`. The command line's own tests, which pin its bytes and Node's, guard that code.
- *Not checked:*
  - the head and joint searches through the API (no head installed here; only their refusals are tested);
  - `mkdocs build`, a conda build, Linux, CI for the local commits.


### Slice 16 — documentation, release notes, version 1.0.0

- The request suite of slice 0 on the final tree; the release notes of 0003 section 7; the data packages (decision F8); the recipe; the version. The result is a release candidate. The release itself is the maintainer's, and so is whether 1.0.0 waits for the plugin API (decision F10).

**How slice 16 is done** (written before the work, 2026-12-13, from a survey of where the version, the name, the data packages' manifests, the recipe and the release notes live; four questions were put to the maintainer first).

Decisions (the maintainer's answers of 2026-12-13):

1. **The release is 0.4.0, not 1.0.0 (decision F10).** 1.0 waits for the plugin API, as 0001 says ("0.x until the Python service and plugin API are stable; 1.0 then"). What slices 3 to 15 call "of 1.0" ships in 0.4.0:
   - the identities and formats of slice 14;
   - the public Python API of slice 15, whose surface is provisional until 1.0.

   0003 section 7's requirements of the identity change hold for 0.4.0. Under 0.x a minor version may break, as semantic versioning allows.
2. **The distribution is `eeglayoutlab` from 0.4.0 (decision F7, brought forward).** The import package and the conda recipe already have that name. Neither name was ever published on PyPI.
3. **The data packages get their new manifests now (decision F8).**
   - *Manifests.* The 15 packages keep their contents, content digests, archives and label `1.0.0`. Their manifests say `accepts_code` `>=0.2.0,<2.0.0`.
   - *Index.* The repository's index (`data/packages.json` and its copy among the resources) names the new manifests by digest.
   - *Where.* The manifests and the index go into `WORK/Research/EEGLayoutLab/reproduction/release-0.4.0/packages/`, beside the script that makes them. The archives are not copied: they are the 0.3.0 mirror's bytes.
   - *Defaults.* The `accepts_code` that `data build` writes, and the one `prepare_release.py` checks, move to the same range.
4. **Wording.** The documents a user reads say 0.4.0 where they said 1.0 for the identity change, and "0.3 and earlier" where they said 0.x. This plan and 0003 keep their text, with a note that the change shipped as 0.4.0.

What changes:
- *The version* `0.4.0`. It goes in the seven fields `prepare_release.py` checks, in the recipe's run test, in `release.yml` (its dry-run tag and the documentation's version), and in `SECURITY.md`, the README and the release checklist.
- *The name* `eeglayoutlab`. It goes in `pyproject.toml` and `data/store.py` together, in the tests' installed forms, and in the docstring of `eeglayoutlab/__init__.py`. That module is in every closure, so every key's code changes once more before the release.
- *The release notes.* A `## 0.4.0 — 2026-12` section with 0003 section 7's summary and what a user of 0.3 sees: results recomputed once, workspaces opened unchanged, records of 0.3 read and never rewritten. It also covers the rename and the new manifests.
- *The request suite.* Slice 0's suite runs once more, on the final tree, in the three forms of slices 13 and 14.

The result is a release candidate. The tag, the GitHub release, the archives' publication and the push are the maintainer's.

Order:
1. The data packages' manifests and index.
2. The version, the name and the wording; the release notes; the recipe.
3. The gate, the request suite, one review, the result.

**Step 1, as done.** The data packages' new manifests and index.

- *The 13 staged manifests.* The 0.3.0 mirror holds 13 manifests. Each, read and written by the repository's own code, gives the digest the 0.3.0 index names; with `accepts_code` changed it is the new manifest.
- *The two skull tables.* Their manifests were never staged. They were rebuilt from the QA root, and their archives' digests computed by streaming the deterministic archive without writing it. Rebuilt with the old range, both give the digests the 0.3.0 index names.
- *A cross-check.* `data build --digest-archives` of all 15 packages at code 0.4.0 gave the same 15 manifests and the same index, byte for byte.
- *Where they are.* The manifests, the index and `make_packages.py`, which makes them and `--check`s them, are in `WORK/Research/EEGLayoutLab/reproduction/release-0.4.0/packages/`, with a README that lists the digests. The 0.3.0 mirror is unchanged.
- *The repository.*
  - `data/packages.json` and its resource copy name the new manifests.
  - `data build` writes the new range.
  - `prepare_release.py` checks the new range and pins the 15 new manifest digests. Its `--verify-archives`, which read members no index has, now checks each manifest against the index and each archive against its manifest, with `--archive-dir` when the archives lie elsewhere.
  - `docs/release-checklist.md` is rewritten for 0.4.0.
- *Installs, checked in a temporary data directory at code 0.4.0:*
  - a mirror of the new manifests beside the 0.3.0 archives installs;
  - a package installed with its 0.3.0 manifest is used as it is and not installed again;
  - the old range accepts 0.4.0 and refuses 1.0.0, and the new one accepts both and refuses 2.0.0.
- *Not done.* The two skull tables were never archived. Their archives must be written (`data build --archive`, 2.8 GB) before they are published.

**Step 2, as done.** The version, the name, the wording and the release notes.

- *The version.* `0.4.0` is in the seven fields, the recipe's run test, `release.yml`, `SECURITY.md` and the README. The release date in `CITATION.cff` is a placeholder until the tag.
- *The name.* `eeglayoutlab` is in `pyproject.toml` and `data/store.py` (`code_version()` gives 0.4.0 in the checkout and in an installed form), and in the tests' installed forms. The docstring of `eeglayoutlab/__init__.py`, which is in every closure, changed with it.

  Two places keep `compact-eeg` on purpose: the runtime rows of the frozen Node rules, which read environments of 0.3 and earlier, and a test's fake checkout, whose bytes the recorded Node answers hold. The `compact-eeg-*` format names stay.
- *The wording.* It changed in the documents in both languages, the contracts, the web app's strings, and the messages of the command line and the service (the doctor, the library, the bundle, the editor, the records).
- *The release notes.* The release notes are `## 0.4.0 — 2026-12`.

**Step 3, as done.** The gate, the request suite on the final tree, one review, the result.

- *The request suite,* in the three forms of slices 13 and 14:
  - in each form, 118 of 118 cases, 4 of 4 examples and the prior fit are the baseline's numbers bit for bit;
  - the whole outputs are equal across the forms and to slice 14's;
  - the 17 formed identities are equal across the forms, and differ from slice 14's only in the digest of `eeglayoutlab` (19 values), the module whose docstring changed;
  - nothing was written under a root or the package, and the machine's data directory holds only its `head-build.lock`.
- *The review* found nothing of high or medium weight. Its findings, each checked and fixed:
  - the release notes stated the numbers before this run gave them (they now stand on it);
  - the command that writes the two skull archives could overwrite a staged index (`--out` must be a new, empty directory);
  - 0003's status line still said "not yet implemented";
  - three comments said 0.x.
- *Gate.* It passed on steps 1 and 2 (442 s, 52,320 tests) and again on the final code (423 s, 52,320 tests).

**Result of slice 16: a release candidate 0.4.0, 2026-12-13.** Three local commits: the plan, steps 1 and 2, and step 3 with the review and this result.

The maintainer's, not done here:
- *Releasing.* The commit and push of these local commits, the tag `v0.4.0` (which starts the draft release of `release.yml`), and the GitHub release.
- *The data packages.*
  - writing the two skull tables' archives;
  - publishing the manifests and archives (the index's `urls` are empty);
  - refilling the CI cache of the packages.
- *Zenodo and the date.* Zenodo, and the release date in `CITATION.cff`.

Found and left:
- *0.3.0 was never tagged* (the remote has v0.1.1, v0.1.2, v0.2.0 and architecture-v1.0); the comparison "with 0.3.0" is with the baseline of slice 0, recorded on its tree.
- *Not checked:* Linux and Windows (decision F6; the Linux machine is not free), a conda build of the recipe, `mkdocs build` (CI built the documentation of 72a9aeb), CI for the local commits.

**Result of phase 4.** Slices 0 to 16 are done on macOS arm64. The service and the command line run without the Node host; every calculation's identity is that of 0003; the formats moved once; and the Python API is public. All of it is a release candidate 0.4.0, whose numbers are 0.3.0's bit for bit on the request suite. 1.0 waits for the plugin API (decision F10).


## Decisions

| # | Question | Recommended default | Reason |
| --- | --- | --- | --- |
| F1 | Does the Node host leave first? | Yes, slices 1 and 2 | 0003 section 7; every key comparison with it fails the moment an identity changes |
| F2 | What pins response bytes after Node? | Files generated with Node at the last commit that has it | The behaviour stays pinned; the oracle is recorded, not kept running |
| F3 | Is all of 0003 in this plan, or the move alone? | All of it | Otherwise keys change again for data, runtime and paths |
| F4 | Where is the work done? | On `main`, one local commit a slice, pushed when the maintainer says | No extra branches; key values change between slices, so the author's own cache is recomputed until slice 12 reads the old records |
| F5 | Other tools editing `main` during slices 6 and 7? | A freeze for those two slices | They rewrite the imports of almost every file |
| F6 | The Linux half of "same numbers"? | A CI job on the data tier for what its data allows; the full suite on Linux before the release | The Linux test machine is not available now |
| F7 | The distribution's name | `eeglayoutlab` from 1.0 | No `compact_eeg` package is left to name it after |
| F8 | `accepts_code` of the data packages | New manifests for the 15 packages with `>=0.2.0,<2.0.0`, their contents and content digests unchanged, and the index that names them; issued with the release | The range is in each package's manifest, which the index pins by digest and the store enforces, so the index alone cannot widen it. Until slice 16 the version stays 0.x and the packages of today install |
| F9 | A `compact_eeg` package that forwards imports? | None, and the old homes in `core` leave too | 0003: one move, one release |
| F10 | The plugin API of phase 4 | Not in this plan, which ends at a release candidate | 0003 wants the identity change before it is published; 0001 lists it in phase 4 and in its exit, so whether 1.0.0 is released before it is decided at slice 16 |
| F11 | Review | One independent round a slice, findings reproduced before they are fixed | As in plan 0005 |
| F12 | Where records go | The data directory of the package store | 0003 decision 3 |
| F13 | Configurations and `webapp/public` model inputs once R is gone | Package data of `eeglayoutlab`, read by `adapters/model_data.py` | 0003 does not place them |

## Cost

Seventeen slices, nine of them large. Each is a working session of its own with real-data runs; the two move slices and the Node slices are the longest.

## Not in this plan

- The plugin API and extension options (0004).
- The server edition; publication on PyPI.
- Any change of a metric, a search or a result. A slice that would need one stops and says so.

## Risks

- **The thread settings.** Some workers set them after numpy is loaded. Whether that reaches Accelerate on macOS or a late OpenMP start is not known; slice 3 measures it instead of assuming.
- **Linux.** Until F6 is met, "same numbers" is shown on macOS only.
- **The oracle.** After slice 2 nothing recomputes what Node gave; slice 1 must record enough.
- **Size of the move.** About 540 lines of imports and paths; rule 2 and the request suite are the check.
- **The author's records.** From slice 3 to slice 12 the cache of the working installation is recomputed slice by slice.
