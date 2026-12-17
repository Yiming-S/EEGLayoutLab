# Research projects and deliveries

Projects (`research-project/2`; a project of 0.3 or earlier, `/1`, is read too and saved as `/2` when it changes) store research notes and immutable copies of validated results under `<workspace>/projects/<id>/` (`project.json` + `snapshots/`) independently of the computation queue. For the frozen legacy Node host's credentialed store, see [Legacy Node host](#legacy-node-host).

## Access

Every project route requires the local session cookie (`401 authentication_required` otherwise); writes also require same-origin checks and `X-EEG-Compute-Token`. There are no project passwords or sharing keys in the local Python service (`X-EEG-Project-Key` is ignored; `POST /api/projects` returns an unused `access_key` for wire compatibility). Do not pass API parameters in query strings.

## Endpoints

| Method and path | Behavior |
| --- | --- |
| `GET /api/projects` | List workspace projects, newest updated first: `{projects: [{id, title, owner_name, revision, created_at, updated_at, entry_count}]}` |
| `POST /api/projects` | Create a project (`{title, owner_name, notes?}`) |
| `GET /api/projects/:id` | Read project metadata |
| `PATCH /api/projects/:id` | Update `title`, `owner_name`, `notes`, or `workflow` (requires current `revision`) |
| `POST /api/projects/:id/entries` | Attach a verified result (requires current `revision`) |
| `GET /api/projects/:id/entries/:entryId` | Read entry metadata and archived snapshot |
| `PATCH /api/projects/:id/entries/:entryId` | Update entry `title` or `notes` (requires current `revision`) |
| `DELETE /api/projects/:id/entries/:entryId` | Detach entry (`revision` in body or `If-Match`); keeps snapshot file on disk |
| `GET /api/projects/:id/export` | Download a verified `eeg-research-delivery/2` bundle |

`/share` and `/revoke-share` return `404`. Stale revisions return `409`. Source attachments require a completed signal task in the workspace.

## Saved entries

Attachments specify `kind: "layout" | "editor" | "source"` (`record_id` for layout/editor, `receipt_id` for source) plus optional `title` and `notes`. Each entry stores its UUID, `record_id`, protocol summary, byte size, and SHA-256 over the exact UTF-8 `JSON.stringify(snapshot)` of `research-project-snapshot/2` (a snapshot of 0.3 or earlier, `/1`, stays as it was written):

- **Layout:** reproducibility bundle (plus display-only `record.geometry` for coordinate evaluations; original evaluation preserved in `original_record`).
- **Editor:** saved editor record and validated evaluation cache.
- **Source:** complete signal simulation result including requests, provenance, conditions, and waveforms.

Renaming a project or entry never changes snapshot checksums. Detached snapshot files still count toward project storage limits.

## Research workflow

`workflow` holds `{reference_entry_id, candidate_entry_id, comparison_href}` (each nullable; entries must be layouts in the same project, and `comparison_href` uses `/decision` parameters `a`, `b`, `ar`, `thresholdMode`, `sensitivity`, `localization`, `p90`). Detaching a selected layout clears its workflow reference.

## Delivery bundle

`eeg-research-delivery/2` (the service and the `/deliveries` reader also verify the `/1` of 0.3 and earlier) packages project annotations, workflow, export-host metadata, record references, `README.md`, and exact `file.content` JSON strings with SHA-256 checksums and manifest digest (referencing large head meshes by manifest hash; excluding credentials).

- **Layout & spacing:** Supports 8–64 electrode layouts (with 1 name per point for 8–63 channels, 64 names otherwise) at the spacing their records were computed at (`spacing_mm` from `0.01` to `12 mm` in `0.01 mm` steps since 0.3.0; `4, 6, 8, 10, 12` before); a delivery does not check the spacing itself.
- **Signal files:** v2 entries (`source-reception-v2/2`, `source-reception/2` of 0.3 and earlier) may hold 8–63 channel layouts (`K` received candidate rows, 64 reconstructed/baseline rows, `physical_electrode_count: K`, `independent_reference_dimensions: K - 1`); v1 (`source-reception-v1/2`, `source-reception/1` of 0.3 and earlier) stays 64-channel.
- **Limits:** `16 MiB` per snapshot, `128 MiB` / 100 snapshot files per project, `512 KiB` metadata, `32 MiB` serialized delivery (`413` if exceeded; `429` if another export is already running).

## Named coordinate copies

Coordinate designs can attach `electrode_names` (one unique label per point: 8–64) and `source_metadata` (`docs/coordinate-file-interface.md`) via a `design-submission/1` envelope without changing the scientific request or cache key. Project entries carrying `annotation_id` store `electrode_annotation` alongside `payload` in `research-project-snapshot/2` and include it in the outer snapshot checksum.

## Legacy Node host

The frozen Node host (`node-host-freeze`) writes and reads the versions of 0.3 and earlier (`/1`) of these formats, which the Python service also reads, with the same limits and these differences:

- Projects require a 64-hex `X-EEG-Project-Key` (owner or revocable read-only share) and have no list endpoint (`GET /api/projects` returns `405`).
- Only 64-channel designs, 4 mm spacing, `standard/1` robustness, and 64-channel signal simulations are supported.
- Unused projects prune after 30 days with per-network/global caps; source attachments require browser receipt ownership.
- Delivery `host` metadata reflects Node vs. Python modules (`manifest_sha256` differs, scientific file checksums match).

Run `eeglayoutlab workspace import-legacy [WORKSPACE] [--root R] [--queue-directory Q] [--dry-run]` to copy legacy projects, studies, and completed signal tasks byte for byte into a local workspace.

## Repeated studies

Studies use `eeg-robustness-study/2` (a study of 0.3 or earlier, `/1`, is read too and saved as `/2` when it changes) and `eeg-robustness-study-export/2`, stored under `<workspace>/studies/`. Supports 8–64 point designs, optional `min_spacing_mm` (`6–12 mm`), and exports raw `cache_json` with `source_sha256` alongside parsed `cache` ([robustness studies](../docs/robustness-studies.md)).

## Radius sweeps

Python-only (`eeglayoutlab-radius-sweep/2`; a sweep of 0.3 or earlier, `/1`, is read too and saved as `/2` when it changes), stored at `<workspace>/sweeps/<uuid>/sweep.json` (max `2 MiB` per file, 100 sweeps per workspace): `{schema, id, title, notes, status, created_at, updated_at, finished_at, revision, input, last_error, runs}` ([API formats](api-formats.md#radius-sweeps-python-service-only)). Each run stores references to its key and receipt plus summary metrics (`summary.deadline_reached` for time-limit cuts, which are not cached). Unreadable records list as `{id, status: "unreadable"}` (`409` on read) and can be deleted. Deleting a sweep leaves computed layouts in place. Sweeps are not project entries or delivery items.
