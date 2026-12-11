# Anonymous visitors and the computation queue

This page documents the queue of the frozen legacy Node host (`npm start`, tag `node-host-freeze`). The host left the repository in phase 4: its commands on this page run in a checkout of that tag. The local Python service (`eeglayoutlab serve`) uses a single-user workspace queue (`<workspace>/.eeglayoutlab/queue.json`) with a [local session cookie](security.md) and no visitor tracking or moderation.

## In the interface

The **Tasks / Queue** badge polls `GET /api/community/status` every 15 seconds while the tab is visible (plus on focus or reconnect). The Node host issues a 30-day signed `HttpOnly`, `SameSite=Strict` cookie (`Secure` behind HTTPS) to isolate task receipts without accounts. Clearing cookies drops receipt management while leaving finished records in the library.

## Shared library visibility

Finished records (radius designs, coordinate evaluations, electrode edits) list publicly by default; signal runs, studies, and projects stay scoped to their submitting session or credentials. Moderate visitor records from `webapp/`:

```sh
npm run library:moderate -- --queue-directory /srv/eeg/queue remove <id> --reason "text shown to the owner"
npm run library:moderate -- --queue-directory /srv/eeg/queue restore <id>
npm run library:moderate -- --queue-directory /srv/eeg/queue list
```

Optional `EEG_LIBRARY_SCOPE=owner` hides visitor records from other visitors until published (and approved via `approve <id>` when `EEG_LIBRARY_REVIEW=1`).

## Scheduling and reuse

All four compute services share one FIFO execution slot:

1. Normalize the request and compute its scientific key.
2. Return verified caches immediately without taking the slot; join identical queued/running tasks.
3. Persist new requests in FIFO order, revalidate keys before dispatch, and release the slot only after worker exit and persistence.

**Limits:** 50 unfinished tasks globally, 3 per browser, 6 per client network (IPv4 or IPv6 `/64`, stored hashed); 20 submissions/min per browser, 100/min per network; 15 studies, 30 projects, and 60 electrode-name sets per network per hour; 100 studies and 1,000 projects globally (unstarted study drafts prune after 7 days, empty projects after 30 days).

## Storage and restart behavior

State defaults to `<scientific root>/results/web-service/` (`EEG_QUEUE_DIRECTORY` overrides). `queue.json` updates atomically (`temp → fsync → rename → dir fsync`) under an exclusive owner lock, retaining the newest 1,000 computed receipts and 300 cache-hit receipts (≤ 40/network).

After a restart, queued tasks keep their order while interrupted running tasks can be resubmitted (reusing valid caches). Live worker PIDs or an unconfirmed `starting: true` / stale `acquiring.lock` pause dispatch until you confirm all four Python worker scripts have exited before clearing the guard.

## Maintenance

`SIGUSR2` persists maintenance pause (blocking new uncached work while allowing cache reads and cancellation); `SIGUSR1` resumes; `EEG_MAINTENANCE=1` forces pause at startup. Wait for `drained: true` and stop the process before backing up ([web operations](web-operations.md)).

## IP logs and proxy access

Private access logs (UTC time, client IP, hashed browser ID) cap at 10 MiB/day with 7-day retention. Behind `EEG_PUBLIC_ORIGIN` + `EEG_TRUSTED_PROXIES`, the proxy must overwrite `Host`, `X-Forwarded-Proto: https`, and a single-IP `X-Forwarded-For` (do not enable Caddy's `trusted_proxies`, which produces a list). Header timeout is 15 s; body timeout is 30 s ([deployment preparation](server-deployment.md)).

## Verification

Run `npm run test:unit`, `npm run typecheck`, `npm run lint`, and `npm run build` from `webapp/` (queue tests run on temporary directories with simulated workers; see [Contributing](../CONTRIBUTING.md) for real-data tiers).
