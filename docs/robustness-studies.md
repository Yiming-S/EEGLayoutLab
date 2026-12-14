# Repeated evaluation studies

The `/robustness` workspace runs explicit batches of coordinate evaluations (`eeg-robustness-study/2`; studies of 0.3 and earlier, `/1`, open too, and are saved as `/2` when changed), keeping each case's original coordinate-evaluation request and cache key.

Start from **Coordinates → Create a robustness study with these coordinates**, import an 8–64 electrode coordinate file, or pick a saved layout on `/robustness`. Set a title, protocol, and 1–12 cases, save the draft, and click **Start**.

## Protocols

- `noise_seeds`: re-evaluates the same coordinates across explicit localization-noise seeds at a fixed radius (16 noise draws per source; `R_field` and `R_sens` stay unchanged).
- `grid_displacements`: runs the four candidate-bank grid-displacement trials for each listed seed and radius (`3`, `6`, or `10 mm`), keeping each trial's spacing pass/fail status and scores.
- `heads`: evaluates the coordinates once per listed head (`{head_id, seed, radius_mm}`, shared seed and radius across cases; [Model and metrics](model-and-metrics.md#model-mismatch-and-other-heads)). Available heads include packages from `GET /api/design-evaluation/heads` plus ready personal MRI heads in the current workspace ([Personal head from MRI](user-manual.md#personal-head-from-mri-robustness)). Missing or unbuilt personal heads are refused at creation; deleting a personal head later refuses its case if re-run.

Studies can set a shared `noise_model`, a `conductivity_scenario` (`noise_seeds` only), and a `min_spacing_mm` of `6`, `8`, `10`, or `12 mm` (default `4 mm`; `heads` enforces `0.75×` that spacing on mapped heads). Every protocol accepts 8–64 electrodes (unnamed sources receive `E1`–`E64` for 64 channels or nearest unused 10-05 names for fewer). Layouts searched on another head are stored in Ernie coordinates, so `heads` studies map them like any other design.

One study runs at a time per workspace, submitting one case at a time through the workspace queue. *(On the frozen legacy Node host, studies are limited to 64 electrodes and default 4 mm spacing.)*

## Session robustness is not a study

A study repeats coordinate evaluations across seeds, offsets, or heads. Session robustness (dropout, unequal noise, cap re-placement) is instead an option on a single evaluation (`/coordinates` or `eeglayoutlab evaluate --robustness`: `standard/1` for 64 channels, `standard/2` for 8–63; see [Model and metrics](model-and-metrics.md#cross-session-robustness) and [API formats](../contracts/api-formats.md)).

The `/robustness` page also hosts the browser-side **wearable S/M/L hardware sizing** panel (`eeg-hardware-sizing-reference/1`, [details](model-and-metrics.md#wearable-sml-sizing-and-plunger-geometry)), which runs locally without creating a study.

## Read the results

Nominal scores stay separate from displacement-trial summaries. For each radius, the study reports Type-7 median, P10, and P90 across cases (displacement studies summarize valid trials per case first, then weight cases equally).

`n` counts finite readings. Cases with four rejected displacement trials remain listed with `n = 0` and null quantiles; failed, uncertain, and cancelled cases stay visible. In `heads` studies, a head that rejects a mapped layout counts as failed rather than a low score.

## Stop and recover

Viewing, refreshing, or exporting a study never submits work. After a service restart, active studies pause until you click **Resume**. Queue backpressure or `--cache-only` pauses the study with `submission_deferred` until resumed. On recovery, interrupted submissions check for a matching receipt or verified cache; if neither exists, the case is marked uncertain instead of auto-resubmitting.

**Cancel** stops pending cases and cancels the active case while keeping finished snapshots. Changes in scientific identity require a new study. In `heads` studies, each case records its own `identity_sha256` and the study hashes the ordered list; `noise_seeds` and `grid_displacements` share one identity.

Studies live in `<workspace>/studies/`. Exporting produces `eeg-robustness-study-export/2`, bundling every case state, summary, and verified `cache_json` string (checkable against `source_sha256`).

## Service interface

All routes require the local session cookie; writes require same-origin checks and the CSRF token.

| Method | Route | Result |
| --- | --- | --- |
| GET | `/api/robustness-studies` | List workspace studies |
| POST | `/api/robustness-studies` | Save a draft (`protocol`, `design`, `cases`, `title`, `notes`) |
| GET | `/api/robustness-studies/:id` | Read study state and summaries |
| POST | `/api/robustness-studies/:id/start` | Start a draft (`{}`) |
| POST | `/api/robustness-studies/:id/resume` | Reconcile and resume a paused study (`{}`) |
| POST | `/api/robustness-studies/:id/cancel` | Cancel active and remaining cases (`{}`) |
| GET | `/api/robustness-studies/:id/export` | Export case states, parsed caches, raw `cache_json`, and checksums |

If cancellation arrives while a completed result is still saving, recovery finishes saving that result and closes the cancellation without submitting further cases.
