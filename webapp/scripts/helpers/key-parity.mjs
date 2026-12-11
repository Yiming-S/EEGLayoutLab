/** The comparisons of check-key-parity-live.mjs, kept apart so that check-key-parity.mjs tests them offline. */
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { PERSONAL_HEAD_ID } from '../../lib/personal-heads.ts';

/** The kinds of request key that the comparison must reach, each with at least one key compared on both hosts. */
export const KINDS = ['radius search', 'coordinate evaluation', 'electrode editor', 'signal reception v1', 'signal reception v2'];

/** Record trees whose stored requests are looked up again: tree, the lookup kind, the coverage kind. The radius
 * search's records are the library's cache rows. */
export const STORED_TREES = [
  ['design_evaluation_jobs', 'design-evaluation', 'coordinate evaluation'],
  ['electrode_editor_jobs', 'electrode-editor', 'electrode editor'],
  ['source_reception_jobs', 'source-reception', 'signal reception v1'],
  ['source_reception_v2_jobs', 'source-reception', 'signal reception v2'],
];

const HASH = /^[a-f0-9]{64}$/;
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/** What a lookup answer says about identity; a pending task counts as a hit on both hosts. */
export const summary = ({ status, value }) => status === 200
  ? { status, hit: value?.hit === true, ...value?.hit === true ? { key: value.job?.key, request: value.job?.request, job_status: value.job?.status } : {} }
  : { status, error: value?.error, ...value?.code === undefined ? {} : { code: value.code } };

/** Where two answers to one lookup disagree. */
export function differences(a, b) {
  const found = [];
  if (a.status !== b.status) found.push('status');
  else if (a.status === 200) {
    if (a.hit !== b.hit) found.push('hit');
    else if (a.hit) {
      if (a.key !== b.key) found.push('job.key');
      if (!isDeepStrictEqual(a.request, b.request)) found.push('job.request');
      else if (JSON.stringify(a.request) !== JSON.stringify(b.request)) found.push('job.request member order');
    }
  } else if (a.error !== b.error) found.push('error');
  return found;
}

/**
 * The outcome of one lookup on both hosts: `mismatch` (they disagree, or Python's key or request is not the stored
 * record's); `compared` (both hit with the same key and request: the only outcome that shows key equality);
 * `refused` (both refuse with the same message); `not_compared` (both miss: a miss carries no key, so nothing was
 * compared). `stored` names the record the request was read from: Python's hit must carry its key, and its request
 * when given.
 * @param {ReturnType<typeof summary>} python
 * @param {ReturnType<typeof summary>} node
 * @param {{ key: string, request?: unknown }} [stored]
 */
export function outcome(python, node, stored) {
  const found = differences(python, node);
  if (stored && python.status === 200 && python.hit) {
    if ('request' in stored && !isDeepStrictEqual(python.request, stored.request)) found.unshift('python request');
    if (python.key !== stored.key) found.unshift('python key');
  }
  if (found.length) return { outcome: 'mismatch', differences: found };
  if (python.status !== 200) return { outcome: 'refused', differences: [] };
  return { outcome: python.hit ? 'compared' : 'not_compared', differences: [] };
}

/**
 * Plan 0005, decision K2: layouts of 8 to 63 electrodes, which the Python service takes and the frozen Node host
 * refuses or does not load. `kLayoutIds` names the library's: a radius search with an `electrode_count` (64 is never
 * written) and a design evaluation's row with `electrode_count` (Python's listing only, slice 4).
 */
const kCount = value => Number.isInteger(value) && value >= 8 && value < 64;
/**
 * Plan 0005 slice 9 (decision K8): a minimum spacing of 6, 8, 10 or 12 mm, which only Python takes. A request names it
 * as `min_spacing_mm` (absent at 4 mm); Node refuses the field and does not load a record that carries it.
 */
const wideSpacing = value => [6, 8, 10, 12].includes(value);
/**
 * Plan 0005 slice 12 (decision K7): a search seed index of 1 to 9, which only Python takes. A radius request names it
 * as `seed_index` (absent at 0); Node refuses the field and does not load a record that carries it.
 */
const seedIndex = value => Number.isInteger(value) && value >= 1 && value <= 9;
const seedRow = row => seedIndex(row?.request?.seed_index);
/**
 * Plan 0005 slice 15 (decisions K1, R1): a radius search on another head, which only Python takes. A radius request
 * names the head as `head_id` (absent for Ernie); Node refuses the field and does not load a record that carries it.
 */
const headSearch = value => typeof value === 'string' && value !== '';
/**
 * Python-only radius rows: wider spacing (slice 9), a seed index (slice 12) or another head (slice 15); a design
 * evaluation's row at a wider spacing.
 */
const spacingRow = row => wideSpacing(row?.request?.min_spacing_mm) || seedRow(row) || (row?.dataset_id === 'cache' && headSearch(row?.request?.head_id))
  || (row?.dataset_id === 'design_evaluation' && wideSpacing(row?.spacing_mm));
/** The library's layouts at a wider spacing (slice 9) or searched at a seed index (slice 12), which Node does not list. */
export const spacingLayoutIds = rows => new Set(rows.filter(spacingRow).map(row => row.id));
/** The layouts Node does not take as inputs: those of 8 to 63 electrodes (K2), and the Python-only rows of `spacingRow`. */
export const kLayoutIds = rows => new Set(rows.filter(row => kCount(row?.electrode_count ?? row?.request?.electrode_count) || spacingRow(row)).map(row => row.id));

/**
 * Plan 0005 slice 14 (decisions P2, K1): a design evaluation on a personal head (`head_id` fullmatching
 * `PERSONAL_HEAD_ID`, `personal-` and 12 hex digits). Its head lives in a workspace, which Node does not know: Node
 * refuses it as a missing head ('该头模或其头皮节点表尚未预计算'), while Python evaluates it on the workspace's head.
 */
const personalHead = value => typeof value === 'string' && PERSONAL_HEAD_ID.test(value);

/**
 * Whether a lookup is a K2 departure, which Python answers and Node refuses by design: a radius search on another
 * head (slice 15), a coordinate evaluation of 8 to 63 points (slice 3) or on a personal head (slice 14), an
 * electrode-editor request that names a parent of 8 to 63 electrodes (`kIds`, from `kLayoutIds`) or carries 8 to 63 slots (slice 7), or a signal-reception v2 request (one
 * with a `mode`) on such a layout (slice 8). Such a lookup is checked on Python alone (`departureOutcome`). A v1
 * request (no `mode`) on a K layout is no departure: both hosts answer it alike, forming the same context for a K
 * search (whose worker then fails) and refusing a K evaluation with `V1_LAYOUT`.
 */
export function isDeparture(kind, body, kIds, spacingIds = new Set()) {
  // Slice 9: a radius search or a coordinate evaluation at a wider spacing; a request naming a layout at one
  // (`spacingIds`, from `spacingLayoutIds`, also in `kIds`), which Node does not load, whatever the request's version.
  // Slice 12: a radius search at a seed index, and a request naming a layout searched at one (also in `spacingIds`).
  // Slice 15: a radius search on another head, and a request naming a layout searched on one (also in `spacingIds`).
  if (kind === 'local-compute') return wideSpacing(body?.min_spacing_mm) || seedIndex(body?.seed_index) || headSearch(body?.head_id);
  if (kind === 'design-evaluation') return kCount(body?.design?.xyz_mm?.length) || wideSpacing(body?.min_spacing_mm) || personalHead(body?.head_id);
  if (kind === 'electrode-editor') return kIds.has(body?.parent_id) || kCount(body?.slots?.length);
  if (kind === 'source-reception') return (body?.mode !== undefined && kIds.has(body?.record_id)) || spacingIds.has(body?.record_id);
  return false;
}

/**
 * The first editor parent that Node also takes, one of 64 electrodes (no `electrode_count`) at 4 mm (no
 * `min_spacing_mm`), seed index 0 (no `seed_index`) and on Ernie (no `head_id`), for the fixed lookup.
 */
export const nodeEditorParent = parents => parents.find(row => !kCount(row?.request?.electrode_count) && !wideSpacing(row?.request?.min_spacing_mm) && !seedRow(row)
  && !headSearch(row?.request?.head_id));

/**
 * The outcome of a K2 departure (`isDeparture`): Node must refuse it, and Python's answer is checked alone, a stored
 * record's as `outcome` checks it: `python_only` (Python hits, with the stored record's key and request when given:
 * nothing is compared with Node), `not_compared` (Python misses: an older identity), `python_refused` (Python refuses
 * too, for example an edit whose parent changed) or `mismatch` (Node does not refuse, or Python's hit is not the
 * stored record).
 * @param {ReturnType<typeof summary>} python
 * @param {ReturnType<typeof summary>} node
 * @param {{ key: string, request?: unknown }} [stored]
 */
export function departureOutcome(python, node, stored) {
  const found = [];
  if (node.status === 200) found.push('node accepts');
  if (stored && python.status === 200 && python.hit) {
    if ('request' in stored && !isDeepStrictEqual(python.request, stored.request)) found.unshift('python request');
    if (python.key !== stored.key) found.unshift('python key');
  }
  if (found.length) return { outcome: 'mismatch', differences: found };
  if (python.status !== 200) return { outcome: 'python_refused', differences: [] };
  return { outcome: python.hit ? 'python_only' : 'not_compared', differences: [] };
}

/**
 * The library rows only Python lists by design: the rows of design evaluations of 8 to 63 points (K2), and every row
 * at a wider spacing (K8, slice 9), searched at a seed index (K7, slice 12) or on another head (slice 15), which Node
 * does not load. They leave `only_python` for `python_only_k`; any other
 * difference stays.
 * @param {ReturnType<typeof libraryDifferences>} difference
 * @param {{ id: string, dataset_id?: string, electrode_count?: unknown, spacing_mm?: unknown, request?: { min_spacing_mm?: unknown, seed_index?: unknown } | null }[]} pythonRows
 */
export function libraryDepartures(difference, pythonRows) {
  const k = new Set(pythonRows.filter(row => (row.dataset_id === 'design_evaluation' && kCount(row.electrode_count)) || spacingRow(row)).map(row => row.id));
  return { ...difference, only_python: difference.only_python.filter(id => !k.has(id)),
    python_only_k: difference.only_python.filter(id => k.has(id)) };
}

/**
 * Optimization batch 3 (decision 5): the Python service's identities depart from the frozen Node host's in four rules
 * on purpose (tests/service/key_parity_support.py, NODE_DEPARTURES): the runtime fingerprint enters on macOS too, the
 * radius code identity hashes the radius worker's modules, the design identity hashes four more modules its worker
 * imports, and an electrode edit's parent digest is that of the parent's layout. Since phase 4 a fifth: every worker
 * is a module of eeglayoutlab.workers, hashed as that module where Node hashes its script. And a sixth: an identity
 * names its code in one member, `code`, by module name over the import closure of the worker that computes, and its
 * other rows are data, where Node's identities hold code files among their rows. So the keys of a radius
 * search, a coordinate evaluation, an electrode edit and a signal-reception request of either version differ on the
 * two hosts, on every platform. The Python tests compare such keys under Node's rules (the node_identity_rules
 * seam); live, a lookup of such a kind is checked by `identityOutcome`.
 */
export const IDENTITY_DEPARTURES = ['runtime-on-macos', 'radius-code-closure', 'design-worker-code', 'editor-parent-digest',
  'workers-as-modules', 'code-as-closure'];
export const identityDeparts = kind => kind === 'local-compute' || kind === 'design-evaluation' || kind === 'electrode-editor'
  || kind === 'source-reception';

/**
 * The outcome of a lookup whose key departs (`identityDeparts`): what still holds is compared. `mismatch` (the statuses
 * differ, two refusals differ, or Python's hit is not the stored record's key or request); `refused` (both refuse
 * alike); `compared` (both hit with the same key: as `outcome`); `not_compared` (both miss); else
 * `identity_departure`, the answers differing as the departure makes them: one host hits and the other misses, or they
 * hit under different keys. `checked` says Python hit the stored record by its own key, which shows Python's key.
 * @param {ReturnType<typeof summary>} python
 * @param {ReturnType<typeof summary>} node
 * @param {{ key: string, request?: unknown }} [stored]
 */
export function identityOutcome(python, node, stored) {
  if (python.status !== node.status) return { outcome: 'mismatch', differences: ['status'] };
  if (python.status !== 200) return python.error === node.error ? { outcome: 'refused', differences: [] } : { outcome: 'mismatch', differences: ['error'] };
  if (python.hit && node.hit && python.key === node.key) return outcome(python, node, stored);
  const found = [];
  if (stored && python.hit) {
    if ('request' in stored && !isDeepStrictEqual(python.request, stored.request)) found.unshift('python request');
    if (python.key !== stored.key) found.unshift('python key');
  }
  if (found.length) return { outcome: 'mismatch', differences: found };
  if (!python.hit && !node.hit) return { outcome: 'not_compared', differences: [] };
  return { outcome: 'identity_departure', differences: [], checked: Boolean(stored && python.hit) };
}

/**
 * The library rows whose `compatible` flag differs on the two hosts only because of the batch-3 departure (the same
 * record is current under one host's identity and stale under the other's): a radius search's or a coordinate
 * evaluation's row whose other members all agree. They leave `differing` for `identity_compatible`.
 * @param {ReturnType<typeof libraryDifferences>} difference
 * @param {{ id: string, dataset_id?: string }[]} pythonRows
 */
export function libraryIdentityDepartures(difference, pythonRows) {
  const departing = new Set(pythonRows.filter(row => row.dataset_id === 'cache' || row.dataset_id === 'design_evaluation').map(row => row.id));
  const only = item => departing.has(item.id) && item.members.length === 1 && item.members[0] === 'compatible';
  return { ...difference, differing: difference.differing.filter(item => !only(item)),
    identity_compatible: difference.differing.filter(only).map(item => item.id) };
}

/**
 * Keys checked per kind: compared on both hosts, or, for a kind whose identity departs (batch 3), Python's key shown
 * by a stored record it hits (`identity_departure` with `checked`); the kinds with neither, which the run could not
 * check.
 */
export function coverage(results) {
  const counts = Object.fromEntries(KINDS.map(kind => [kind, 0])), departed = Object.fromEntries(KINDS.map(kind => [kind, 0]));
  for (const item of results) {
    if (item.outcome === 'compared') counts[item.coverage]++;
    else if (item.outcome === 'identity_departure' && item.checked) departed[item.coverage]++;
  }
  return { compared: counts, departed, missing: KINDS.filter(kind => !counts[kind] && !departed[kind]) };
}

/** The coverage kind of a lookup: v2 reception requests name a mode. */
export function coverageKind(kind, body) {
  if (kind === 'local-compute') return 'radius search';
  if (kind === 'design-evaluation') return 'coordinate evaluation';
  if (kind === 'electrode-editor') return 'electrode editor';
  return body?.mode === undefined ? 'signal reception v1' : 'signal reception v2';
}

/**
 * Both hosts serve one root, so their libraries hold the same rows with the same members, Node's per-visitor
 * `visibility` view aside (the service has none, R6). A row whose `compatible` flag differs would leave the
 * cache-row check of one host, so every member is compared.
 */
export function libraryDifferences(pythonRows, nodeRows) {
  const byId = rows => new Map(rows.map(row => [row.id, row]));
  const python = byId(pythonRows), node = byId(nodeRows);
  const plain = ({ visibility: _visibility, ...row }) => row;
  const differing = [];
  for (const [id, row] of python) {
    const other = node.get(id);
    if (!other) continue;
    const a = plain(row), b = plain(other);
    const members = [...new Set([...Object.keys(a), ...Object.keys(b)])]
      .filter(name => !isDeepStrictEqual(a[name], b[name])).sort(byText);
    if (members.length) differing.push({ id, members });
  }
  return {
    only_python: [...python.keys()].filter(id => !node.has(id)).sort(byText),
    only_node: [...node.keys()].filter(id => !python.has(id)).sort(byText),
    differing,
  };
}

/**
 * The stored requests of the root's completed records (`R/results/v2/<tree>/<key>/cache.json` beside
 * `<key>/<job>/request.json`), read only. Each is looked up again: a record of the current identity must hit on both
 * hosts with its own key; one of an older identity misses on both and is not compared.
 * @param {string} root
 * @returns {{ name: string, kind: string, coverage: string, body: unknown, stored: { key: string, request: unknown } }[]}
 */
export function storedRequests(root) {
  const found = [];
  for (const [tree, kind, kindCoverage] of STORED_TREES) {
    const directory = join(root, 'results', 'v2', tree);
    if (!existsSync(directory)) continue;
    for (const key of readdirSync(directory).filter(name => HASH.test(name)).sort(byText)) {
      if (!existsSync(join(directory, key, 'cache.json'))) continue;
      const jobs = readdirSync(join(directory, key), { withFileTypes: true })
        .filter(entry => entry.isDirectory() && existsSync(join(directory, key, entry.name, 'request.json'))).map(entry => entry.name).sort(byText);
      if (!jobs.length) continue;
      let request;
      try { request = JSON.parse(readFileSync(join(directory, key, jobs[0], 'request.json'), 'utf8')).request; } catch { continue; }
      if (request === null || typeof request !== 'object') continue;
      found.push({ name: `stored ${tree} ${key.slice(0, 12)}`, kind, coverage: kindCoverage, body: request, stored: { key, request } });
    }
  }
  return found;
}
