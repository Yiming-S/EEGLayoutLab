# Recover interrupted task receipts

## Local Python service

Restart `eeglayoutlab serve` with the same workspace (and the same `--root`, if one was given). It checks interrupted receipts in `<workspace>/.eeglayoutlab/queue.json` against validated caches and restores any matches; tasks without a match can be resubmitted.

If startup reports an unresolved worker launch, confirm no worker from the earlier run is still active, then start once with `--clear-interrupted` to release the dispatch guard. Corrupt queue files are preserved for inspection.

## Legacy Node host

If a stopped legacy Node host left receipts marked running or interrupted even though their caches finished saving, `reconcile_service.py` reconciles them without launching workers or altering scientific results, projects, or credentials. The tool reads the queue through the host's own code, so it left the repository with the host in phase 4: run it in a checkout of the tag `node-host-freeze`.

Pause, drain, and stop the Node host first (so maintenance state is persisted), then preview a plan under `artifacts/`:

```bash
python scripts/reconcile_service.py \
  --root /absolute/path/scientific-root \
  --plan /absolute/path/scientific-root/artifacts/reconciliation/preview.json
```

Pass `--queue-directory` if the queue is outside `results/web-service`, or `--python` for a custom interpreter. Review `changes`, `retained`, and `blocked_reasons`, then apply with the printed `queue_sha256`:

```bash
python scripts/reconcile_service.py \
  --root /absolute/path/scientific-root \
  --plan /absolute/path/scientific-root/artifacts/reconciliation/preview.json \
  --execute --expected-queue-sha256 THE_PREVIEW_QUEUE_SHA256
```

Apply re-verifies queue bytes, identities, caches, and locks, backs up the original `queue.json` beside the plan, and replaces it atomically. Only interrupted running receipts with a validated completed result (or valid `no_layout` radius search) are updated; cancelled tasks and queue order remain intact.
