# Contributing

Start with [source installation](docs/source-installation.md), [architecture](docs/architecture.md), and [model definitions](docs/model-and-metrics.md). To add a search, optimization or evaluation method, read the [developer guide](docs/developer-guide.md) first: where such a method plugs in, what it must not move, and the tests it needs. EEGLayoutLab is maintained as a local web application; the native Mac wrapper has been retired.

## Change boundaries

- **Frontend (`webapp/`):** Routes in `app/`, feature UIs in `features/`, shared task transport in `client/`, 3D rendering in `viewer/`, display utilities in `lib/`. Browser modules must never import server code (enforced by tests).
- **Local Python service (`src/eeglayoutlab/`):** HTTP host, access guards, static files, and workspace stores in `server/`; queue, worker lifecycle, and record storage in `jobs/`; request schemas in `schemas/`. Any new compute workflow must share the execution slot and installation lock.
- **The science (`src/eeglayoutlab/core/`, `forward/`, `adapters/`, `workflows/`; the package `compact_eeg` until phase 4):** Metrics, geometry, searches, evaluation kernels and the reception simulation in `core/`, with the classes of the values that a use case hands to the core or receives from it in `core/types.py` (numbers in, numbers out: no file and no task system, and nothing imported from outside `core` by the modules a worker runs); the solver, the bank, head packages, the scalp-node table and the forward caches in `forward/`; file primitives and formats in `adapters/`; the use cases in `workflows/`. A worker imports these from the code tree (the checkout's `src`, or the installed package), so no module that a worker runs imports the task system (`jobs`, `server`, `cli`, `schemas`, `compat`), and the task system imports none of those modules: it starts workers. The modules of the four packages that no worker runs are the service's own use cases and file formats; `tests/test_worker_closure.py` lists them. Changes to numerical assumptions require an explicit protocol/identity update—remember that the bytes and module names of the code enter cache keys, so moving code can change cache keys without changing scores. A cache key hashes every module its worker imports (`src/eeglayoutlab/workers/closures.json`): after adding or removing an import that a worker reaches, run `PYTHONPATH=src python -m eeglayoutlab.workers.closure --write` and commit the manifest with the change (`tests/test_worker_closure.py` fails on a stale one). A module that reads a file of the package's resources (`src/eeglayoutlab/resources/`) declares it in `RESOURCES`, and the file then enters the key of every worker that imports the module. Those files are copies of the checkout's `configs/`, `webapp/public/`, `data/manifest.json`, `data/packages.json` and `examples/` files: after editing one of them, run `PYTHONPATH=src python -m eeglayoutlab.adapters.resources --write` and commit both (`tests/test_resources.py` fails on a stale copy).
- **Legacy Node host:** No longer in the repository (phase 4); the tag `node-host-freeze` keeps it. What it answered is recorded under `tests/service/recorded`, `tests/cli/recorded` and `tests/schema_parity/formats.json.gz`, and the tests compare the Python service with those recordings. A test or fixture changed so that a recorded run no longer matches loses that comparison for good.
- **Shared contracts (`contracts/`):** Layout types, wire docs, and cross-language fixtures.

Keep scientific dependency upgrades separate from UI changes and refactors. Large model payloads, installed runtimes, generated records, and captures stay out of Git (put local QA outputs under `artifacts/`). Update the root `.gitignore` allowlist if you add a new top-level directory.

## Verification tiers

| Tier | Inputs and scope | Commands |
| --- | --- | --- |
| Fast | Source, browser assets, and synthetic fixtures (no external data or SimNIBS) | Commands below; `.github/workflows/checks.yml` (Linux x86_64 & macOS arm64) |
| Data | Default packages (`base` + `scalp-node-table`) composed into a clean checkout | `.github/workflows/data.yml` (`data verify`, `data compose`, `pytest -m data_bundle`, key parity, Examples 1, 2, 4) |
| Package | Locally built `cortech` and `eeglayoutlab` Conda packages in a clean env | `.github/workflows/package.yml` (`rattler-build`, `data install`, `examples run`) |
| Native | Qualified Python/SimNIBS runtime and native inputs | Environment check + `--native` integration (manual on Apple Silicon macOS) |
| Browser | `eeglayoutlab serve --cache-only` + Chrome on precomputed fixtures | `.github/workflows/browser.yml` (`build-browser-fixtures.mjs`, viewer & bilingual workflows) |

The fast tier needs Python 3.11 and Node.js 22.18+:

```sh
cd webapp
npm ci
npm run typecheck
npm run lint
npm run test:fast
npm run build
cd ..
python -m pip install -e '.[dev,service]'
EEG_REQUIRE_SCHEMA_PARITY=1 python -m pytest -m 'not data_bundle and not native_runtime' -q
```

Build `webapp/` before running pytest: `tests/service/test_static.py` tests `webapp/dist/client` and imports vinext from `webapp/node_modules`. Setting `EEG_REQUIRE_SCHEMA_PARITY=1` (as in CI) fails if Pydantic/FastAPI/Node are missing rather than skipping parity tests. After editing any request schema, regenerate `contracts/generated/` ([contracts](contracts/README.md#generated-request-types)).

**Checking a push to `main` locally:** `python3 .githooks/push_gate.py --install` (once per clone; all worktrees share the hook) makes `git push` run the fast tier on the pushed commit before it reaches `main`, and refuse the push if a check fails. The commit is checked out in `.push-gate/tree`, not your working tree, so uncommitted and unadded files cannot make it pass. It runs with the dependencies CI installs: a Python 3.11 virtual environment of the `dev` and `service` extras (without the native runtime's packages, such as nibabel) and the locked npm packages. The interface checks and the whole Python suite, split by file into parallel processes, then the comparison of the web bundle built with and without the example plugins (as Fast checks does), take about 8 minutes on an M3 Ultra. A commit that passed is not checked again, so `python3 .githooks/push_gate.py --commit HEAD` can check it before the push. `EEG_SKIP_PUSH_GATE=1 git push` skips the check for one push. Logs go to `.push-gate/logs/`.

**CI workflows (`.github/workflows/`):**
- `checks.yml`: Frontend + Python fast checks across Node 22.18.0 / 24.22.3 / 26.5.0 and Python 3.11–3.13, on Ubuntu 24.04, macOS 15 and macOS 26.
- `install.yml`: Weekly, by hand, and on pushes and pull requests that touch the setup; runs the documented Linux source route as root in fresh Ubuntu 22.04 / 24.04, Debian 12 and Rocky Linux 8 / 9 containers (`setup_local.py --smoke` with the public base data), then opens the interface from outside the container through the `socat` relay of the Intel Mac steps.
- `data.yml`: Restores `base` + `scalp-node-table` (`1.80 GB`) from `actions/cache` (stored at `~/eeglayoutlab-data-store` across OSes), runs `data verify`, `data compose`, `data_bundle` tests, key parity, and Examples 1, 2, 4. On a cache miss it installs the default set from its published URLs (the GitHub Release `data-1.0.0`) and saves the cache; only an index without those URLs leaves the tier unrun, and the job summary then says NOT READY, not a pass. Each job ends with PASS or FAIL in its summary.
- `package.yml`: On `v*` tags / manual dispatch, builds `cortech` and `eeglayoutlab` with `rattler-build`, installs into a clean micromamba env outside any checkout, installs the default set (cache or published URLs), and runs examples 1, 2 and 4 (`examples run --skip-cross-head`) with no `--root` or `EEG_COMPUTE_PYTHON`. Example 3 needs the ten unpublished IXI heads: it runs on the maintainer's machine from the local mirror ([release checklist](docs/release-checklist.md)), or here by dispatch with `data_release_tag` holding all 13 example packages. The job summary says which examples passed, failed or did not run.
- `browser.yml`: Nightly / manual dispatch; installs the default set as `data.yml` does on a cache miss, runs `build-browser-fixtures.mjs --skip-v2` then Playwright Chrome checks against `eeglayoutlab serve --cache-only`, and ends with PASS, FAIL or NOT READY in the job summary.
- `release.yml`: On `v*` tags / manual dry run, builds Conda packages, archives `webapp/dist/client` and `webapp/showcase-dist` with SHA-256 checksums and `THIRD_PARTY_WEB_LICENSES.txt`, deploys versioned `mike` docs to `docs-versions`, and creates a draft GitHub Release.

Full local checks (with data bundle and native runtime installed):

```sh
python3 scripts/data_bundle.py verify
.runtime/simnibs-4.6.0/bin/python scripts/check_environment.py
.runtime/simnibs-4.6.0/bin/python -B -m pytest tests -q -p no:cacheprovider
cd webapp
npm run test:unit
```

On Linux x86_64, substitute `.runtime/compute-linux-64/bin/python` ([source installation](docs/source-installation.md#linux-x86_64)).

## Isolated integration and browser checks

Always run write-producing checks against an isolated QA copy under `artifacts/` rather than your main checkout:

```sh
python3 scripts/prepare_verification_workspace.py \
  --output "$PWD/artifacts/qa-candidate" \
  --runtime-source "$PWD/.runtime/simnibs-4.6.0" \
  --link-node-modules --copy-dist
```

Preview first, then re-run with `--execute`. On APFS, `cp -cR` (excluding `.git`, `node_modules`, `.runtime`) with `EEG_COMPUTE_PYTHON` pointing to your runtime is a faster copy. Since 0.4.0 keys no longer depend on where the checkout is ([design 0003](docs/design/0003-identity-at-1.0.md)), so the copy computes the checkout's keys.

### The local service

Install `eeglayoutlab serve` into your own Python 3.11 `.venv` (not inside `.runtime/`):

```sh
python -m pip install -e '.[service]'
(cd webapp && npm run build)
eeglayoutlab serve /absolute/path/to/workspace --no-browser
```

The service prints `http://127.0.0.1:<port>/open?token=<token>` (always use `127.0.0.1`, not `localhost`, to match the session cookie). Without `--no-browser`, it opens via `<workspace>/.eeglayoutlab/open.html` so the launch token stays off process command lines. Key flags: `--root`, `--static`, `--docs` (default `R/site`), `--port`, `--cache-only`, and `--clear-interrupted` (clears a crash-orphaned launch lock once you confirm no worker is running). Workspaces must sit on a local POSIX disk that honors `chmod 0700`.

### Data from the Node host

Copy projects, robustness studies, and completed signal records from a stopped legacy Node host (`R/results/web-service`) into a workspace:

```sh
eeglayoutlab workspace import-legacy /absolute/path/to/workspace --dry-run
eeglayoutlab workspace import-legacy /absolute/path/to/workspace
```

The command only reads the legacy queue directory (`--queue-directory` / `--root` to override), validates every checksum, copies records byte for byte, and skips already-matching records on re-runs (refusing modified collisions and exiting `1`).

### Live and browser scripts

Run opt-in scripts from `webapp/`. Authenticate via `EEG_SERVICE_RUNTIME=/path/to/workspace/.eeglayoutlab/runtime.json` (or `EEG_SERVICE_TOKEN` + `EEG_TEST_URL=http://127.0.0.1:<port>`). Never pass `localhost` (Node tries `[::1]` first). Computing scripts refuse your main checkout or an installed Conda root unless `--shared-root` is passed, preventing test records from polluting your real library.

```sh
python3 scripts/prepare_verification_workspace.py --output "$PWD/artifacts/qa-live" \
  --runtime-source "$PWD/.runtime/simnibs-4.6.0" --link-node-modules --copy-dist --execute
eeglayoutlab serve "$PWD/artifacts/qa-live-workspace" --root "$PWD/artifacts/qa-live" --no-browser &
cd webapp
EEG_SERVICE_RUNTIME="$PWD/../artifacts/qa-live-workspace/.eeglayoutlab/runtime.json" \
  EEG_REPOSITORY_ROOT="$PWD/../artifacts/qa-live" npm run test:integration
```

Key scripts:
- `npm run test:integration` (`check-app-live.mjs`, optional `--native`): full API, library, radius search, edit, coordinate evaluation, and signal simulation suite.
- `check-local-compute-live.mjs`, `check-local-library-live.mjs`, `check-design-evaluation-live.mjs`, `check-electrode-editor-live.mjs`, `check-source-reception-live.mjs`: targeted live compute checks (`check-radius-recovery-live.mjs` awaits a refreshed fixture).
- `check-compression-live.mjs`: read-only HTTP and compression checks.
- `build-browser-fixtures.mjs`: populates the cached records needed by all `--cache-only` Playwright scripts and writes `fixtures.env`.
- `npm run test:viewer` (`check-head-viewer.mjs`), `check-model-loading-browser.mjs`, `check-workflows-browser.mjs --cache-only`, `check-coordinate-names-browser.mjs`, `check-coordinate-review-browser.mjs`, `check-project-workflow-browser.mjs`, `check-research-workflow-browser.mjs`, `check-robustness-browser.mjs`, `check-workspace-projects-browser.mjs`: Playwright browser workflows (`npm exec playwright install chromium` first; set `EEG_BROWSER_EXECUTABLE` / `EEG_QA_OUTPUT` as needed; `EEG_BROWSER_ANGLE` names Chrome's WebGL backend, `swiftshader` by default, or `metal` to use a Mac's GPU).

### Interface development

Run `npm run dev` in `webapp/` with `EEG_WORKSPACE=/absolute/path/to/workspace` (reads `.eeglayoutlab/runtime.json` on each request) or `EEG_API_TARGET=http://127.0.0.1:<port>`, then open `/open?token=<token>` once on the Vite port to set the cookie. The legacy Node API (`EEG_NODE_API=1`) left with the Node host in phase 4; the tag `node-host-freeze` keeps the Node host, whose `npm run dev` mounts the Node API.

## Notes and suggestions beside the code

The [architecture map](https://eeglayout.org/docs/architecture-map/) shows, beside each function, class and method of `core`, `forward` and `workflows`, a note on what it computes and how (`docs/architecture-map/source/notes.json`) and suggestions for improving it (`docs/architecture-map/source/suggestions.json`). Both are open to pull requests.

- To add or correct one, edit only these two files. Do not commit `docs/architecture-map/index.html` or `docs/architecture-map/code/`: the documentation workflows build them again from each commit, and the maintainers commit them at a release.
- A note is `"<path>": {"<function, class or Class.method>": ["<Chinese>", "<English>"]}`; the key `""` is the note on the whole file. Leave the digest (a third member) out: it is recorded when the note is accepted, with `python scripts/architecture_map.py --stamp <path>::<name>`, for that function or class only and after its note and suggestions have been read against the code. The command takes one function or class at a time, never a whole file.
- A suggestion is `{"path", "symbol" ("" for the whole file), "kind": "accuracy" | "robustness" | "simplicity" | "documentation", "title": ["<Chinese>", "<English>"], "text": ["<Chinese>", "<English>"], "keys": true}`, with `keys` true when the file is in a worker closure of `src/eeglayoutlab/workers/closures.json`, so that the change would alter the keys of saved results. Leave `digest` out here too. Remove a suggestion in the commit that carries it out; a suggestion on a function that has changed since it was written is marked on the page until it has been read again.
- Write both languages, say what the code does now and what you checked, and name no path of your own machine.
- `python scripts/architecture_map.py --check --sources` is the check for such a change: it reads the two files and `content.json`, says which entry is not of the form, holds a key twice or names a file, function or class that is not there, and compares no page. (Without `--sources` the command also compares the committed page with the checkout, which differs after almost any change and is the maintainers' step at a release.)

## Review and release

See [project formats](contracts/project-formats.md) when modifying projects or deliveries, and verify optimistic revisions and snapshot checksums. Keep `webapp/styles/vendor/shadcn/` CSS + MIT license intact and preserve the scoped `satori@0.33.5` → `fflate@0.7.5` lockfile override unless re-verified. In PRs, note which verification tiers ran and which were skipped.

## Building the documentation

Docs use [MkDocs](https://www.mkdocs.org/) 1.6 and [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) 9.8 (`mkdocs.yml` for English at `/`, `mkdocs.zh-CN.yml` for `*.zh-CN.md` at `/zh-CN/`). Write normal GitHub-relative links—`docs/mkdocs_hooks.py` rewrites site and repo links automatically.

```sh
python -m pip install -r docs/requirements.txt
mkdocs build                 # builds both locales and checks links/anchors
mkdocs serve --no-strict     # live preview at http://127.0.0.1:8000
```

Outputs go to `site/` (gitignored). `docs.yml` runs strict builds on every push; `pages.yml` deploys the docs under <https://eeglayout.org/docs/>, once Fast checks pass on that commit, alongside the [showcase](docs/showcase.md). Release tags deploy versioned docs (`X.Y` → `latest`) to `docs-versions` via [mike](https://github.com/jimporter/mike) (`NO_MKDOCS_2_WARNING=1` silences Material's EOL banner). Since the first release the site serves the newest release at `/docs/latest/` and `main` at `/docs/dev/`; `scripts/docs_links.py` makes `/docs/<page>/` forward to them and checks the showcase's links to `/docs/`.

## Licensing

© 2026 Yiming Shen. Original code and docs are [GPL-3.0-only](LICENSE); third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
