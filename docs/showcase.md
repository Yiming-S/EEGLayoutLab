# Read-only showcase

The showcase is a static build of the web interface with no backend service ([design 0001](design/0001-local-first-architecture.md)). Visitors can browse curated layouts and 3D heads, compare schemes, run browser-side tools (cognitive/fMRI priors, geometric head fit, S/M/L hardware sizing, channel subsets), and open local delivery packages. Nothing is uploaded or stored.

## What it shows

The top bar shows four areas—Layout, Analysis, Findings, and Documentation—omitting Workspace, and `/` opens the Total-Area Study:

| Area | Page | In the showcase |
| --- | --- | --- |
| Layout | Layout List, layout page | Curated records from [`webapp/showcase/curation.json`](../webapp/showcase/curation.json): 30 current total-area layouts, 30 historical area layouts, and one saved coordinate evaluation |
| | Region Design, Coordinate Import | Viewable; browser-side cognitive/fMRI priors (`eeg-data-prior/1`) and geometric head fit (`eeg-personalized-montage/1`) run locally, while server calculations and sweeps show a read-only notice |
| | Electrode Editor | Lists curated layouts; loading into the editor shows the read-only notice |
| Analysis | Compare Layouts | Compares curated records and exports reports |
| | Robustness studies | Browser-side wearable S/M/L sizing (`eeg-hardware-sizing-reference/1`) runs locally; starting a study or MRI head build shows the read-only notice |
| | Signal Simulation | Curated layouts selectable; starting a simulation shows the read-only notice |
| | Channel Subsets | Runs locally in the browser on uploaded `.summary.json` files |
| Findings | Total-Area Study, Historical Batches | Full interactive view from `webapp/public/data` |
| Documentation | User Guide, Models & Methods | Opens the built EN / zh-CN docs site (falling back to GitHub Markdown if absent) |
| — | Research Projects (`/projects`), delivery reader (`/deliveries`) | Accessible by URL; `/deliveries` opens local delivery packages in the browser |

Every page carries a banner linking to the local installation instructions.

## Downloaded display copies

The curated coordinate evaluation exports **Redacted display copy JSON** (`*-display-copy.json`: `eeg-showcase-display-copy/2` when the data is rebuilt; the copies of 0.3 and earlier, `/1`, which the recorded data holds, verify too) with exact coordinates and scores and home paths redacted to `~`:

- `integrity.{result,display_record,payload}_sha256` checksums the included UTF-8 `JSON.stringify` payloads.
- `source_reference` records the original undisclosed file and cache key for reference.

Verify a display copy locally:

```bash
cd webapp
node --input-type=module - /path/to/eeg-record-display-copy.json <<'JS'
import { readFile } from 'node:fs/promises';
import { verifyShowcaseDisplayCopy } from './lib/showcase-display-copy.ts';
const copy = await verifyShowcaseDisplayCopy(JSON.parse(await readFile(process.argv[2], 'utf8')));
console.log(copy.schema, copy.integrity.payload_sha256);
JS
```

## How it works

Building with `EEG_SHOWCASE=1` sets `<html data-showcase="1">`, causing [`webapp/lib/showcase-api.ts`](../webapp/lib/showcase-api.ts) to intercept `/api` and `/open` in the browser: curated `GET` paths return static JSON from `showcase-api/index.json`, and all other requests return `403 {"code": "showcase_read_only"}`. Health endpoints report `available: false` so calculation actions display the read-only notice cleanly.

## Rebuilding the data

Generate `webapp/showcase/api` from a local cache-only Python service:

```bash
eeglayoutlab serve /path/to/workspace --root /path/to/checkout --cache-only --no-browser
cd webapp
EEG_SERVICE_RUNTIME=/path/to/workspace/.eeglayoutlab/runtime.json npm run showcase:data
```

The script sends `GET` requests only, filters catalogs to `curation.json`, redacts home paths to `~` (failing if any local path remains), and re-checksums redacted display copies. Edit `curation.json` and re-run to change what is published.

## Building and checking

```bash
(cd webapp && npm run build:showcase) # writes webapp/showcase-dist/
mkdocs build --strict --site-dir webapp/showcase-dist/docs
node webapp/scripts/serve-showcase.mjs # http://127.0.0.1:3332
```

English docs serve at `/docs/` and Simplified Chinese at `/docs/zh-CN/`. On the public site, which keeps a copy of the documentation for each release, these addresses forward to the newest release (`/docs/latest/`), and the Website workflow stops when a link of the showcase to `/docs/` leads nowhere (`scripts/docs_links.py`). `npm run test:fast` runs `scripts/check-showcase.mjs` and `scripts/check-layout-exports.mjs` to verify curation, redaction, checksums, and bilingual export labels.

## Hosting

Hosted at <https://eeglayout.org> (docs at <https://eeglayout.org/docs/>). Because asset and route links are root-relative (`/design`, `/data/…`, `/models/…`), deploy at a domain root rather than a subpath.

[`.github/workflows/pages.yml`](../.github/workflows/pages.yml) builds and deploys both the showcase and docs to GitHub Pages once Fast checks pass on a push to `main` (requires GitHub Pages set to GitHub Actions + custom domain + repository variable `SHOWCASE_CNAME=eeglayout.org`). Published Ernie models and results keep CC BY-NC 4.0 terms ([third-party notices](../THIRD_PARTY_NOTICES.md)).

## Not covered

- The showcase opens in English regardless of browser locale (the language switcher persists the visitor's choice).
- Non-Latin scripts (including CJK) use system fonts.
