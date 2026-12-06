# Research projects and deliveries

Projects use `research-project/1`. They store research annotations and immutable copies of validated scientific results independently of computation receipts. The existing scientific request schemas, cache identities and numerical result formats are unchanged.

The application's host, the Python service (`eeglayoutlab serve`), keeps projects in its workspace, `<workspace>/projects/<id>/project.json` with the snapshots in `snapshots/`, for its one local user. The legacy Node host keeps them under its queue directory, `<queue directory>/projects/`, behind credentials; the differences are listed under [Legacy Node host](#legacy-node-host).

## Access

Every project request needs the service's session cookie, which the `eeglayoutlab` command's launch link sets (`401` with code `authentication_required` otherwise). Write requests also require a same-origin request and `X-EEG-Compute-Token`. There is no project credential: the projects of a workspace are open to its user. API parameters must not be put in a project API query string.

`POST /api/projects` accepts `{title, owner_name, notes?}` and returns `{project, role: "owner", access_key}`. The server generates the project UUID. A new project's `owner_key_hash` hashes a random key that is never stored and `viewer_key_hash` is `null`; the returned `access_key` is stored nowhere and opens nothing, and the interface ignores it and `role`. `X-EEG-Project-Key` is accepted and ignored. Project lead names are annotations, not authenticated researcher accounts.

## Endpoints

| Method and path | Behavior |
| --- | --- |
| `GET /api/projects` | List the workspace's projects, most recently updated first: `{projects: [{id, title, owner_name, revision, created_at, updated_at, entry_count}]}` |
| `POST /api/projects` | Create a project |
| `GET /api/projects/:id` | Read project metadata |
| `PATCH /api/projects/:id` | Change `title`, `owner_name`, `notes` or `workflow`; requires current `revision` |
| `POST /api/projects/:id/entries` | Attach a verified completed result; requires current `revision` |
| `GET /api/projects/:id/entries/:entryId` | Read entry metadata and its archived scientific snapshot |
| `PATCH /api/projects/:id/entries/:entryId` | Change entry `title` or `notes`; requires current `revision` |
| `DELETE /api/projects/:id/entries/:entryId` | Detach an entry using body `revision` or `If-Match`; retain its scientific file |
| `GET /api/projects/:id/export` | Download a verified `eeg-research-delivery/1` bundle |

`POST /api/projects/:id/share` and `/revoke-share` answer `404` `Project endpoint not found.`. Stale revisions return `409`. Source attachments require a completed signal task of the workspace, not a caller-provided scientific payload. Invalid, missing or corrupted scientific records do not become project snapshots.

## Saved entries

An attachment has `kind: "layout" | "editor" | "source"`. Layout and editor attachments supply a scientific `record_id`; source attachments supply `receipt_id`. Titles and notes are optional. The server resolves, validates and copies the underlying result.

Each entry records its own UUID, scientific record identifier, title, notes, creation time, protocol summary, snapshot byte count and SHA-256. A snapshot uses `research-project-snapshot/1` and contains `kind`, `record_id` and `payload`:

- Layout payload: the layout reproducibility bundle. For coordinate evaluations, `record.geometry` can show the measured minimum electrode spacing and the area of an unambiguous matching search. The original evaluation stays in `original_record`.
- Editor payload: the saved editor record and validated evaluation cache.
- Source payload: the complete signal result, including requests, provenance, quality checks, conditions and waveforms.

Snapshot checksums cover the exact UTF-8 `JSON.stringify(snapshot)` text. Project or entry renaming does not change that text. Metadata and scientific copies are written atomically beneath `<workspace>/projects/`. Physical detached copies still count toward storage limits.

## Research workflow

`workflow` contains `reference_entry_id`, `candidate_entry_id` and `comparison_href`; each can be `null`. Selected entries must be layouts in the same project. A saved comparison must refer to those layouts and use the existing `/decision` parameters: `a`, `b`, `ar`, `thresholdMode`, `sensitivity`, `localization`, `p90`.

The comparison page retains its established interpretation. Joint requirements use one 10–100 percent limit; optional amplitude/localization parameters must match it and no P90 limit is stored in joint mode. Custom requirements retain their independent limits. Changing these annotations does not alter scientific requests or recompute scores. Detaching a selected layout clears the affected selection and comparison link.

## Delivery bundle

`eeg-research-delivery/1` contains public project annotations, saved workflow, export-host metadata, record references and files. Each `file.content` retains the exact original scientific JSON text; SHA-256 and UTF-8 size identify that text. `README.md` provides a readable summary, original metric readings, comparison requirements and reproduction instructions. The manifest checksum covers bundle metadata and file descriptors. Checksums verify internal integrity; they are not an author signature.

The export host is identified separately from the original calculation identities inside each snapshot. Model payloads are referenced through recorded manifests and checksums. Original scientific provenance, including original calculation paths, is retained. Project access keys, credential hashes and private operator configuration are excluded.

A layout file holds 8 to 64 electrodes, and its annotation one name per point of a layout of 8 to 63 electrodes, 64 names otherwise (plan 0005 slice 4). The service's builder and verifier (`server/delivery.py`) and the interface's reader (`webapp/features/projects/research-delivery-format.mjs`) count the names the same way; the reader also refuses a layout of fewer than 8 or more than 64 points.

A layout snapshot of a search or coordinate evaluation at a minimum spacing other than 4 mm (plan 0005 slice 9) carries it as the library record does: `spacing_mm` 6, 8, 10 or 12, and a search's `request.min_spacing_mm` and title suffix ` · 最小间距<s> mm`. Every earlier snapshot keeps `spacing_mm` 4 and its bytes. The format does not change; the builder, the verifier and the reader copy and check such a snapshot as any other.

A signal file (`source-reception/2`) may hold the result of a layout of 8 to 63 electrodes (plan 0005 slice 8): its candidate's received traces (`brain_uv`, `ecg_uv`, `eog_uv`, `noise_uv`) have K rows, its reconstructions and every standard64 trace 64, its `layout` K points and region labels, and its protocol `physical_electrode_count` K and `independent_reference_dimensions` K − 1; the entry's summary has `electrode_count` K. A layout entry's summary has `simulation: true` for a K layout that signal simulation takes (a K search or K-point evaluation without a noise model, data prior or other evaluation condition). The summary is stored when the entry is attached, so a K layout entry attached before slice 8, or by the Node host, keeps `simulation: false` whatever its protocol; the interface's project workflow therefore reads `false` as a refusal only for a 64-electrode entry, and for a K entry shows a note and the link to the reception page, which lists the layouts the service takes. The service copies and verifies such a file as a 64-electrode one. The interface's reader checks the K rows and protocol counts and gives the shared reception contract the 64-row parts; a `source-reception/1` file stays 64-electrode. A signal entry carries no electrode-name annotation, so a project's view names a K result's channels with the default 10-05 labels of its coordinates.

Current limits are 16 MiB per scientific snapshot, 128 MiB of physical snapshot data and 100 snapshot files per project, 512 KiB of project metadata, and 32 MiB per serialized delivery bundle. One delivery is prepared at a time. Oversized requests return `413`; concurrent export preparation returns `429`. The browser verifies file and manifest hashes before download. Cancelling download preparation does not cancel scientific tasks or delete saved results.

## Named coordinate copies

A coordinate design can carry `electrode_names` (unique ordered labels, one per point: 64, or 8 to 63 for a design of that many points since plan 0005 slice 3) and `source_metadata` (the bounded coordinate-file declaration described in `docs/coordinate-file-interface.md`: `electrode-coordinate-source/1` for Ernie-native files, `/2` with a `conversion` record for MNI files and 10-05 name lists). The browser submits these as presentation metadata in a `design-submission/1` envelope around the original mathematical request. Bare legacy requests remain valid.

Per-electrode labels and source declarations do not enter the scientific request or cache key. The legacy overall `design.name` field retains its original request/key semantics. Two label sets can therefore reference one scientific result while retaining separate immutable annotation IDs.

A project entry may contain `annotation_id`. Its `research-project-snapshot/1` file then carries `electrode_annotation` beside `payload`. The original scientific payload remains unchanged. The outer snapshot checksum includes the annotation, so differently named copies have different snapshot checksums even when their scientific record ID is identical. Explicit annotation selection is required when reopening a named copy; an unrelated latest label set is not substituted. Since plan 0005 slice 4, a layout of 8 to 64 electrodes, a design evaluation of fewer than 64 points included, is a project entry with or without names; its annotation carries one name per point of the snapshot's layout when that layout has 8 to 63 points, and 64 names otherwise (`snapshot_name_count` in `jobs/annotations.py`; the interface's delivery reader and snapshot view count the same). The frozen Node host takes 64 names only.

## Legacy Node host

The Node host (`npm start`, kept until phase 4 of design 0001; hosted deployments stay at the tag `node-host-freeze`) writes the same `research-project/1` and `research-project-snapshot/1` bytes, keeps the same revisions, size limits and delivery bundle, and answers the endpoints above with the same statuses and messages, except:

- A project has an owner credential, a random 32-byte key encoded as 64 hexadecimal characters, whose hash alone is stored. Every project request carries it in `X-EEG-Project-Key`. The owner can create, rotate or revoke a separate read-only credential (`share`, `revoke-share`); a read-only write returns `403`. The current interface sends no project key, so it cannot open the Node host's projects.
- There is no project list: `GET /api/projects` answers `405`.
- Its library lists no design evaluation of fewer than 64 electrodes, and its snapshot and delivery checks take 64 electrode names whatever the layout, so its builder and verifier refuse a delivery that carries a named layout of 8 to 63 electrodes (plan 0005 slice 4, decision K2). Its studies take 64-point designs only, and its robustness evaluations `standard/1` only (slice 6). Its signal simulation takes 64-point layouts only, so a K layout's summary has `simulation: false` there (slice 8). Its normalizers refuse `min_spacing_mm`, so its library leaves out the searches and evaluations at a spacing other than 4 mm and its studies take 4 mm only (slice 9).
- A source attachment needs a completed task receipt that the browser owns.
- Unused projects are pruned after 30 days, and the number of projects is capped per network and in total.
- A delivery's `host` describes the Node host. The Python service's `application_version` is the version in `pyproject.toml`, and its `source_files` hash the service's project and delivery modules and `pyproject.toml` (an installed package, which has no `pyproject.toml`: its distribution's version and the four modules). So the `manifest_sha256` of the two hosts' deliveries of one project differ; the scientific files and their checksums do not.

`eeglayoutlab workspace import-legacy [WORKSPACE] [--root R] [--queue-directory Q] [--dry-run]` copies the projects, the robustness studies and the completed signal tasks of the Node host's queue directory (default `R/results/web-service`) into a workspace. It only reads the queue directory. Each project and study is checked as the Node host reads it, every snapshot against its checksum, and copied byte for byte with its identifier; a record the workspace already holds with the same bytes is reported as present, and one with other bytes is refused, keeping the workspace's copy. The signal tasks join the workspace's task list without their owners. The command prints what it imported, found and refused, and exits `1` when it refused something.

## Repeated studies

Repeated studies use separate `eeg-robustness-study/1` and `eeg-robustness-study-export/1` schemas. The Python service stores them in its workspace, `<workspace>/studies/`, for its one local user; the legacy Node host stores them under its queue's `studies/` tree, owned by the browser session. Each case retains a normalized original `design-evaluation/1` request, scientific key, receipt reference, outcome and verified cache copy. A study's design has 8 to 64 points (plan 0005 slice 6), and its annotation one electrode name per point; the legacy Node host takes 64-point studies only (decision K2). A study at a minimum spacing other than 4 mm (plan 0005 slice 9) has `min_spacing_mm` after `conductivity_scenario`, and each case request has it as its last key; a 4 mm study has neither. Export includes `cache_json`, the original UTF-8 cache text, and `source_sha256`, its checksum. The parsed `cache` is supplied for reading the values.

See `docs/robustness-studies.md` for protocols, case-level summaries and recovery. These study wrappers keep the original scientific evaluation and its default trial/noise counts.

## Radius sweeps

Radius sweeps (plan 0005 slice 11; Python service only, the legacy Node host has none) use `eeglayoutlab-radius-sweep/1`, one file per sweep, `<workspace>/sweeps/<id>/sweep.json` with `<id>` a lowercase UUID 4, for the workspace's one local user. The record is `{schema, id, title, notes, status, created_at, updated_at, finished_at, revision, input, last_error, runs}`: `input` is the canonical sweep input without its title and notes (since optimization batch 3 it may end with the run option `time_limit_seconds`, present only when it is not the default 135), `revision` starts at 1 and grows by one with each write, and each run is `{index, axes, request, key, capacity, status, message, receipt_id, cached, worker_reused, summary, submitted_at, finished_at, wall_seconds}` (`contracts/api-formats.md`, Radius sweeps). Since optimization batch 3 a run's `summary` ends with `deadline_reached`; a summary written before has none and stays valid. A run the time limit cut keeps its status with the time-limit message, `summary.deadline_reached` `true` for a cut `completed` run and `summary` `null` for a cut `no_layout` run, and its result is not in the result tree. The record keeps references only: each run's result is the radius record of its key, in the root's result tree like any other, and its receipt is the queue's. A record is at most 2 MiB and a workspace holds at most 100 sweep directories, unreadable ones included. Writes go to a temporary file in the sweep's directory (`sweep.json.<uuid>.tmp`), synced and renamed into place; temporaries an interrupted write left are removed when the service starts, and other entries of `sweeps/` that are not sweep directories are ignored.

A record is checked whenever it is read: its members and their types, the statuses, the run indices, and that normalizing its `input` gives `input` again and expanding it gives each run's `axes` and `request` (or, for a run the radius normalizer refuses, the same message). A record that fails is listed as `{id, status: "unreadable"}`, read as `409`, and can be deleted. Deleting a sweep removes its directory and leaves its results and receipts in place. Sweeps are not project entries and are not part of a delivery bundle.
