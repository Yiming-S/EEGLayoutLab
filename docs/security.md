# Access boundaries and dependency status

`eeglayoutlab serve` runs locally on `127.0.0.1` for one user and one workspace ([design 0001](design/0001-local-first-architecture.md)). Before routing, it checks the loopback peer address, `Host`, `Origin`, and Fetch Metadata. Opening the launch URL (`/open?token=…`) sets a per-launch session cookie; every page and API request requires that cookie (missing or expired returns `401`), and write requests also require `X-EEG-Compute-Token` (constant-time comparison). Each start picks a fresh port (unless `--port` is passed) and rotates secrets.

## Computation, records and projects

At most two calculations run at a time per installation (one search, and one evaluation, edit or signal simulation; the second only when memory allows), and a personal-head build beside them, with bounded request sizes and queue length. Completed layout records live in the shared records directory of the data directory (`<data dir>/results`), read by every workspace and installation that uses it.

Projects (`projects/`) and robustness studies (`studies/`) live in the workspace directory with no access keys or sharing endpoints (`X-EEG-Project-Key` is ignored; `share`/`revoke-share` return `404`). Protect the workspace using OS file permissions (`0700`). Snapshots copy and checksum scientific payloads independently of queue receipts; project names and notes never enter cache keys, and delivery packages carry no credentials.

## The legacy Node host

The legacy Node host (`npm start` at the tag `node-host-freeze`; not in the repository since phase 4) also binds to `127.0.0.1` and supports hosted HTTPS reverse-proxy setups with Secure cookies, anonymous per-browser/per-network rate limits, and hashed project owner/viewer credentials. Use `eeglayoutlab workspace import-legacy` to copy its projects into a local workspace. Block its `/api/operations/status` endpoint at the public proxy ([server deployment](server-deployment.md)).

## Operational data

Keep workspaces, project archives, legacy queue state, and signing secrets out of Git and public releases. The Python service writes no request log (messages go to the terminal); the legacy Node host writes bounded, credential-free request logs and enforces disk/Node-RSS admission gates ([operations](web-operations.md)).

## Dependency audit: 2026-11-13

`npm ci` + `npm audit` (both full and `--omit=dev`) returned zero advisories for the lockfile (`React 19.2.9`, `react-server-dom-webpack 19.2.9`, `Vinext 1.0.1`, `Vite 8.1.6`, `@vitejs/plugin-rsc 0.5.34`, and `satori@0.33.5` → `fflate 0.7.5`; `shadcn` CLI removed while keeping its MIT CSS under `webapp/styles/vendor/shadcn/`). Reports are archived locally under `artifacts/productization/2026-11-13/`.

## Historical dependency audit: 2026-09-10

Archived record of an earlier lockfile (resolved in the 2026-11-13 audit above):

| Dependency in the historical audit | Recorded issue | Upstream advisory |
| --- | --- | --- |
| `image-size` | Malformed image parsing can loop indefinitely. | [ICNS](https://github.com/advisories/GHSA-w3rx-r6r6-pgpr), [JXL/HEIF](https://github.com/advisories/GHSA-5p2g-fcmc-qvqq) |
| `react-server-dom-webpack` | Resource exhaustion in Server Functions. | [Server Functions denial of service](https://github.com/advisories/GHSA-wx67-qw84-cm4g) |
| `undici` | Proxy, header, cache and WebSocket issues. | [Proxy certificate validation](https://github.com/advisories/GHSA-vmh5-mc38-953g), [cache disclosure/crash](https://github.com/advisories/GHSA-4cwx-7wf7-3272) |
| `vinext` | Affected through its `image-size` dependency. | Image-parser advisories above. |
| `vite` | Windows development-server path handling. | [File-deny bypass](https://github.com/advisories/GHSA-fx2h-pf6j-xcff), [UNC path handling](https://github.com/advisories/GHSA-v6wh-96g9-6wx3) |

Before cutting a release, run `cd webapp && npm audit` against the active lockfile and keep private env files, certificates, runtimes, and user records out of Git.
