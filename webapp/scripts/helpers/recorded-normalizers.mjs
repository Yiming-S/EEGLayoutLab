// What the Node host's request normalizers answered, read from the recording of them
// (tests/schema_parity/formats.json.gz: every variant of every request format with the host's outcome). The host left
// the repository in phase 4; the Python service is tested against the same recording (tests/test_schema_parity.py), so
// a request that is canonical here is canonical for the service.
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';

let formats;
const ordered = value => Array.isArray(value) ? value.map(ordered)
  : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])])) : value;
const sameMembers = value => JSON.stringify(ordered(value));

export class NotRecorded extends Error {}

/** `outcome(request)` for one format: `{ accepted, canonical, message }` as the host answered a request with these
 * members (in any order). A request the recording does not hold throws `NotRecorded`: the host cannot be asked any
 * more, so such a request has no answer here. */
export function recordedNormalizer(format) {
  formats ??= JSON.parse(gunzipSync(readFileSync(new URL('../../../tests/schema_parity/formats.json.gz', import.meta.url))).toString('utf8')).formats;
  if (!formats[format]) throw new Error(`no recorded format ${format}`);
  const byMembers = new Map();
  for (const variant of formats[format].variants) {
    if (variant.text === undefined || !variant.parsed) continue;
    let key;
    // A variant nested deeper than the stack allows is no request a test here would build.
    try { key = sameMembers(JSON.parse(variant.text)); } catch { continue; }
    const known = byMembers.get(key);
    // The same members in another order are the same request to the host, unless it answered them differently.
    if (known && (known.accepted !== variant.accepted || known.canonical !== variant.canonical)) known.ambiguous = true;
    else if (!known) byMembers.set(key, { accepted: variant.accepted, canonical: variant.canonical, message: variant.error ?? null });
  }
  return request => {
    const found = byMembers.get(sameMembers(request));
    if (!found || found.ambiguous) throw new NotRecorded(`the recorded ${format} corpus holds no ${found ? 'single ' : ''}answer for ${JSON.stringify(request).slice(0, 200)}`);
    return { accepted: found.accepted, canonical: found.accepted ? JSON.parse(found.canonical) : null, message: found.message };
  };
}

/** The lists of allowed values the host's normalizer of a format had (its `options`), from the same recording. */
export function recordedOptions(format) {
  recordedNormalizer(format);
  return formats[format].options ?? {};
}

/** The canonical request the host gave for `request`; fails when it refused it. */
export function canonicalRequest(normalizer, request) {
  const outcome = normalizer(request);
  if (!outcome.accepted) throw new Error(`the host refused this request: ${outcome.message}`);
  return outcome.canonical;
}
