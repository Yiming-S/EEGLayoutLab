import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { IDENTITY_DEPARTURES, KINDS, coverage, coverageKind, departureOutcome, identityDeparts, identityOutcome, isDeparture, kLayoutIds, libraryDepartures,
  libraryDifferences, libraryIdentityDepartures, nodeEditorParent, outcome, spacingLayoutIds, storedRequests, summary } from './helpers/key-parity.mjs';

// The comparisons of check-key-parity-live.mjs (tier C of design 0001 phase 2), offline.
const key = 'a'.repeat(64), other = 'b'.repeat(64);
const request = { region_count: 2, radius_mm: 35, mode: 'whole_surface' };
const hit = (jobKey = key, jobRequest = request) => summary({ status: 200, value: { hit: true, job: { key: jobKey, request: jobRequest, status: 'completed' } } });
const miss = summary({ status: 200, value: { hit: false } });
const refused = message => summary({ status: 400, value: { error: message } });

void test('a lookup that misses on both hosts compares no key', () => {
  // A miss is {hit: false} with no job on both hosts, so nothing about the key can differ: it is not compared.
  assert.deepEqual(miss, { status: 200, hit: false });
  assert.deepEqual(outcome(miss, miss), { outcome: 'not_compared', differences: [] });
  assert.deepEqual(outcome(hit(), hit()), { outcome: 'compared', differences: [] });
  assert.deepEqual(outcome(refused('该头模尚未预计算'), refused('该头模尚未预计算')), { outcome: 'refused', differences: [] });
  // Only compared keys count; a kind with none leaves the run incomplete.
  const results = [{ coverage: 'radius search', ...outcome(hit(), hit()) }, { coverage: 'coordinate evaluation', ...outcome(miss, miss) },
    { coverage: 'signal reception v2', ...outcome(refused('x'), refused('x')) }];
  const { compared, missing } = coverage(results);
  assert.deepEqual(compared, { 'radius search': 1, 'coordinate evaluation': 0, 'electrode editor': 0, 'signal reception v1': 0, 'signal reception v2': 0 });
  assert.deepEqual(missing, KINDS.slice(1));
  assert.deepEqual(coverage(KINDS.map(kind => ({ coverage: kind, outcome: 'compared' }))).missing, []);
  // The live script fails an incomplete run unless told to accept it, and labels a miss on both as not compared.
  const script = readFileSync(new URL('./check-key-parity-live.mjs', import.meta.url), 'utf8');
  assert.match(script, /passed: mismatches === 0 && \(allowIncomplete \|\| !covered\.missing\.length\)/);
  assert.match(script, /not_compared: 'not compared \(miss on both\)'/);
  assert.doesNotMatch(script, /fetch\([^)]*\/jobs/);
});

void test('two hosts agree only in status, hit, key and request, or in the message of a refusal', () => {
  for (const [python, node, found] of [
    [hit(), miss, ['hit']], [miss, hit(), ['hit']], [hit(key), hit(other), ['job.key']],
    [hit(key, request), hit(key, { ...request, radius_mm: 30 }), ['job.request']],
    [hit(key, request), hit(key, { mode: 'whole_surface', region_count: 2, radius_mm: 35 }), ['job.request member order']],
    [refused('a'), refused('b'), ['error']], [refused('a'), miss, ['status']],
  ]) {
    assert.deepEqual(outcome(python, node), { outcome: 'mismatch', differences: found });
  }
  assert.equal(coverageKind('local-compute', request), 'radius search');
  assert.equal(coverageKind('source-reception', { record_id: key }), 'signal reception v1');
  assert.equal(coverageKind('source-reception', { record_id: key, mode: 'single_source' }), 'signal reception v2');
});

void test('a stored record of the current identity must hit with its own key and request', () => {
  const stored = { key, request };
  assert.equal(outcome(hit(), hit(), stored).outcome, 'compared');
  // Both hosts agreeing on another key is still a divergence from what the record was stored under.
  assert.deepEqual(outcome(hit(other), hit(other), stored), { outcome: 'mismatch', differences: ['python key'] });
  assert.deepEqual(outcome(hit(key, { ...request, seed: 1 }), hit(key, { ...request, seed: 1 }), stored), { outcome: 'mismatch', differences: ['python request'] });
  // A cache row names its key only.
  assert.equal(outcome(hit(key, { ...request, seed: 1 }), hit(key, { ...request, seed: 1 }), { key }).outcome, 'compared');
  // An older identity misses on both hosts: nothing compared, nothing wrong.
  assert.equal(outcome(miss, miss, stored).outcome, 'not_compared');
});

void test('both libraries must hold the same rows with the same members', () => {
  const row = { id: key, dataset_id: 'cache', status: 'completed', compatible: true, request };
  assert.deepEqual(libraryDifferences([row], [{ ...row, visibility: { public: false } }]), { only_python: [], only_node: [], differing: [] });
  // A diverging compatible flag would move the row out of one host's cache-row check.
  assert.deepEqual(libraryDifferences([row, { ...row, id: other }], [{ ...row, compatible: false }, { ...row, id: '0'.repeat(64) }]),
    { only_python: [other], only_node: ['0'.repeat(64)], differing: [{ id: key, members: ['compatible'] }] });
  assert.deepEqual(libraryDifferences([{ ...row, label: 'x' }], [row]).differing, [{ id: key, members: ['label'] }]);
});

void test('stored requests are read from the completed records of the root', t => {
  const root = mkdtempSync(join(tmpdir(), 'key-parity-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const record = (tree, id, body, { complete = true } = {}) => {
    const directory = join(root, 'results', 'v2', tree, id);
    mkdirSync(join(directory, 'f3d1c2b4-0000-4000-8000-000000000000'), { recursive: true });
    writeFileSync(join(directory, 'f3d1c2b4-0000-4000-8000-000000000000', 'request.json'), JSON.stringify({ request: body, identity: { schema: 'x' } }));
    if (complete) writeFileSync(join(directory, 'cache.json'), '{}');
  };
  const design = { action: 'evaluate', design: { schema: 'eeg-electrode-design/1' }, seed: 2026 };
  record('design_evaluation_jobs', key, design);
  record('design_evaluation_jobs', other, design, { complete: false });
  record('electrode_editor_jobs', other, { action: 'prepare', parent_id: key });
  record('source_reception_jobs', key, { record_id: key, brain_region: 'frontal' });
  record('source_reception_v2_jobs', key, { record_id: key, mode: 'single_source' });
  record('local_app_jobs', key, request);
  mkdirSync(join(root, 'results', 'v2', 'design_evaluation_jobs', 'not-a-key'));
  assert.deepEqual(storedRequests(root).map(({ kind, coverage: kindCoverage, stored }) => [kind, kindCoverage, stored.key]), [
    ['design-evaluation', 'coordinate evaluation', key],
    ['electrode-editor', 'electrode editor', other],
    ['source-reception', 'signal reception v1', key],
    ['source-reception', 'signal reception v2', key],
  ]);
  assert.deepEqual(storedRequests(root)[0].body, design);
  assert.deepEqual(storedRequests(join(root, 'missing')), []);
});

void test('a layout of 8 to 63 electrodes is checked on Python alone and kept out of the fixed lookups', () => {
  // Plan 0005, decision K2: Node refuses a K design and a K editor parent; the live script must not count either as a
  // mismatch, nor take a K layout for a lookup it compares.
  const k8 = { id: other, dataset_id: 'cache', status: 'completed', request: { ...request, electrode_count: 8 } };
  const k16Design = { id: '1'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', request: null, electrode_count: 16 };
  const full = { id: key, dataset_id: 'cache', status: 'completed', request };
  const strict = { id: '2'.repeat(64), dataset_id: 'strict_area', status: 'completed' };
  const kIds = kLayoutIds([k8, k16Design, full, strict]);
  assert.deepEqual([...kIds], [other, '1'.repeat(64)]);
  // The editor's listing is newest first, so its first row may be a K search: the fixed lookup takes the first 64.
  assert.equal(nodeEditorParent([k8, full, strict]), full);
  assert.equal(nodeEditorParent([strict, k8]), strict);
  assert.equal(nodeEditorParent([k8]), undefined);
  const slots = count => Array.from({ length: count }, (_, index) => ({ bank_index: index, enabled: true }));
  const points = count => ({ action: 'evaluate', design: { xyz_mm: Array.from({ length: count }, (_, index) => [index, 0, 0]) }, seed: 1 });
  for (const [kind, body, departs] of [
    ['electrode-editor', { action: 'prepare', parent_id: other }, true],
    ['electrode-editor', { action: 'evaluate', parent_id: other, slots: slots(8) }, true],
    // A K edit whose parent has left the library still carries its K slots.
    ['electrode-editor', { action: 'evaluate', parent_id: '3'.repeat(64), slots: slots(16) }, true],
    ['electrode-editor', { action: 'prepare', parent_id: key }, false],
    ['electrode-editor', { action: 'evaluate', parent_id: key, slots: slots(64) }, false],
    ['electrode-editor', { action: 'evaluate', parent_id: key, slots: slots(7) }, false],
    ['design-evaluation', points(8), true], ['design-evaluation', points(63), true],
    ['design-evaluation', points(64), false], ['design-evaluation', points(7), false],
    ['local-compute', { ...request, electrode_count: 8 }, false],
    // Signal reception v2 on a K layout (slice 8); v1 (no mode) on one is no departure (both hosts form the same context
    // for a K search, whose worker then fails, and refuse a K evaluation with V1_LAYOUT), a 64 layout compared.
    ['source-reception', { record_id: other, mode: 'single_source', source_index: 2 }, true],
    ['source-reception', { record_id: '1'.repeat(64), mode: 'cross_region', brain_regions: ['frontal', 'occipital'] }, true],
    ['source-reception', { record_id: other }, false], ['source-reception', { record_id: other, brain_region: 'frontal' }, false],
    ['source-reception', { record_id: key, mode: 'multi_source', brain_region: 'frontal' }, false],
  ]) assert.equal(isDeparture(kind, body, kIds), departs, JSON.stringify([kind, body.parent_id ?? body.record_id, body.mode, body.slots?.length ?? body.design?.xyz_mm?.length]));
  // Node refuses; Python's answer is checked alone, a stored record's against its key and request.
  const nodeRefuses = refused('Choose a completed layout with saved region boundaries'), stored = { key, request };
  assert.deepEqual(departureOutcome(hit(), nodeRefuses, stored), { outcome: 'python_only', differences: [] });
  assert.deepEqual(departureOutcome(hit(), nodeRefuses), { outcome: 'python_only', differences: [] });
  assert.deepEqual(departureOutcome(miss, nodeRefuses, stored), { outcome: 'not_compared', differences: [] });
  assert.deepEqual(departureOutcome(refused('Parent changed; reload the layout before editing'), nodeRefuses, stored),
    { outcome: 'python_refused', differences: [] });
  assert.deepEqual(departureOutcome(hit(other), nodeRefuses, stored), { outcome: 'mismatch', differences: ['python key'] });
  assert.deepEqual(departureOutcome(hit(key, { ...request, seed: 1 }), nodeRefuses, stored), { outcome: 'mismatch', differences: ['python request'] });
  assert.deepEqual(departureOutcome(hit(), hit(), stored), { outcome: 'mismatch', differences: ['node accepts'] });
  assert.deepEqual(departureOutcome(miss, miss), { outcome: 'mismatch', differences: ['node accepts'] });
  // The rows of K design evaluations are Python's alone; any other difference stays.
  const difference = libraryDifferences([full, k8, k16Design, strict], [full, k8]);
  assert.deepEqual(libraryDepartures(difference, [full, k8, k16Design, strict]),
    { only_python: ['2'.repeat(64)], only_node: [], differing: [], python_only_k: ['1'.repeat(64)] });
  // The live script uses these rules, the fixed editor lookup on a 64-electrode parent and no K layout as an input.
  const script = readFileSync(new URL('./check-key-parity-live.mjs', import.meta.url), 'utf8');
  assert.match(script, /isDeparture\(kind, body, kIds, spacingIds\) \? departureOutcome\(/);
  assert.match(script, /const editorParent = nodeEditorParent\(parents\);/);
  assert.match(script, /parent_id: editorParent\.id/);
  assert.doesNotMatch(script, /parents\[0\]/);
  assert.match(script, /const layouts = library\.records\.filter\([^\n]*!kIds\.has\(row\.id\)\)/);
  assert.match(script, /libraryDepartures\(libraryDifferences\(library\.records, nodeLibrary\.records\), library\.records\)/);
});

void test('a layout or request at a wider minimum spacing is checked on Python alone (plan 0005 slice 9)', () => {
  // Decision K8: Node refuses `min_spacing_mm` and does not load a record that carries it; a 4 mm request has no field.
  const wide = { id: other, dataset_id: 'cache', status: 'completed', request: { ...request, min_spacing_mm: 8 } };
  const wideDesign = { id: '1'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', request: null, spacing_mm: 10 };
  const plainDesign = { id: '3'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', request: null, spacing_mm: 4 };
  const full = { id: key, dataset_id: 'cache', status: 'completed', request };
  // An area record's spacing belongs to its own protocol: it is no departure.
  const strict = { id: '2'.repeat(64), dataset_id: 'strict_area', status: 'completed', spacing_mm: 8 };
  const rows = [wide, wideDesign, plainDesign, full, strict];
  assert.deepEqual([...spacingLayoutIds(rows)], [other, '1'.repeat(64)]);
  assert.deepEqual([...kLayoutIds(rows)], [other, '1'.repeat(64)]);
  const kIds = kLayoutIds(rows), spacingIds = spacingLayoutIds(rows);
  // The fixed editor lookup takes no parent searched at a wider spacing.
  assert.equal(nodeEditorParent([wide, full]), full);
  assert.equal(nodeEditorParent([wide]), undefined);
  const evaluation = { action: 'evaluate', design: { xyz_mm: Array.from({ length: 64 }, (_, index) => [index, 0, 0]) }, radius_mm: 6, seed: 42 };
  for (const [kind, body, departs] of [
    ['local-compute', { ...request, min_spacing_mm: 6 }, true], ['local-compute', { ...request, min_spacing_mm: 12 }, true],
    ['local-compute', request, false], ['local-compute', { ...request, electrode_count: 16 }, false],
    ['design-evaluation', { ...evaluation, min_spacing_mm: 8 }, true], ['design-evaluation', evaluation, false],
    ['electrode-editor', { action: 'prepare', parent_id: other }, true], ['electrode-editor', { action: 'prepare', parent_id: key }, false],
    // Any reception request on a wider-spacing layout, v1 too: Node does not load the record.
    ['source-reception', { record_id: other }, true], ['source-reception', { record_id: '1'.repeat(64), mode: 'single_source', source_index: 2 }, true],
    ['source-reception', { record_id: key, brain_region: 'frontal' }, false], ['source-reception', { record_id: '3'.repeat(64) }, false],
  ]) assert.equal(isDeparture(kind, body, kIds, spacingIds), departs, JSON.stringify([kind, body]));
  // Without the spacing ids, a v1 reception request stays compared, as before.
  assert.equal(isDeparture('source-reception', { record_id: other }, kIds), false);
  // Plan 0005 slice 12: a radius record or request at a seed index of 1 to 9 is Python's alone the same way; 0 is no field.
  const seeded = { id: '4'.repeat(64), dataset_id: 'cache', status: 'completed', request: { ...request, seed_index: 2 } };
  assert.deepEqual([...spacingLayoutIds([seeded, full])], ['4'.repeat(64)]);
  assert.deepEqual([...kLayoutIds([seeded, full])], ['4'.repeat(64)]);
  assert.equal(nodeEditorParent([seeded, full]), full);
  for (const [body, departs] of [[{ ...request, seed_index: 1 }, true], [{ ...request, seed_index: 9 }, true], [{ ...request, seed_index: 0 }, false],
    [{ ...request, seed_index: 10 }, false]])
    assert.equal(isDeparture('local-compute', body, kIds, spacingIds), departs, JSON.stringify(body));
  assert.equal(isDeparture('source-reception', { record_id: seeded.id }, kLayoutIds([seeded]), spacingLayoutIds([seeded])), true);
  assert.deepEqual(libraryDepartures(libraryDifferences([seeded, full], [full]), [seeded, full]).python_only_k, [seeded.id]);
  // Node does not list the rows at a wider spacing; they are Python's alone.
  const difference = libraryDifferences(rows, [plainDesign, full, strict]);
  assert.deepEqual(libraryDepartures(difference, rows), { only_python: [], only_node: [], differing: [], python_only_k: ['1'.repeat(64), other].sort() });
  // The live script looks a wider-spacing cache row up as a departure, which must be Python's hit.
  const script = readFileSync(new URL('./check-key-parity-live.mjs', import.meta.url), 'utf8');
  assert.match(script, /spacingIds = spacingLayoutIds\(library\.records\)/);
  assert.match(script, /const departs = isDeparture\('local-compute', row\.request, kIds, spacingIds\);/);
  assert.match(script, /const hits = departs \? result\.outcome === 'python_only' : /);
});

void test('a design evaluation on a personal head is checked on Python alone (plan 0005 slice 14)', () => {
  // Decision K1: Node does not know the workspace's personal heads and refuses such a request as a missing head; an
  // installed head of the scientific root (ixi002) is compared on both hosts as before.
  const evaluation = { action: 'evaluate', design: { xyz_mm: Array.from({ length: 64 }, (_, index) => [index, 0, 0]) }, radius_mm: 6, seed: 42 };
  const kIds = new Set(), spacingIds = new Set();
  for (const [kind, body, departs] of [
    ['design-evaluation', { ...evaluation, head_id: 'personal-0123456789ab' }, true],
    ['design-evaluation', { ...evaluation, head_id: 'personal-f00dfacecafe', min_spacing_mm: 8 }, true],
    ['design-evaluation', { ...evaluation, head_id: 'ixi002' }, false],
    ['design-evaluation', { ...evaluation, head_id: 'ernie_xh' }, false],
    ['design-evaluation', evaluation, false],
    // Only `personal-` and 12 lower-case hex digits name a personal head.
    ['design-evaluation', { ...evaluation, head_id: 'personal-0123456789AB' }, false],
    ['design-evaluation', { ...evaluation, head_id: 'personal-0123456789a' }, false],
    ['design-evaluation', { ...evaluation, head_id: 'personal-0123456789abc' }, false],
    ['design-evaluation', { ...evaluation, head_id: 'xpersonal-0123456789ab' }, false],
    // A radius search on any head other than Ernie is a departure of its own since slice 15 (the next test).
    ['local-compute', { region_count: 2, radius_mm: 35, mode: 'whole_surface', head_id: 'personal-0123456789ab' }, true],
  ]) assert.equal(isDeparture(kind, body, kIds, spacingIds), departs, JSON.stringify([kind, body.head_id, body.min_spacing_mm]));
  // Python's answer is checked alone: a hit is python_only, Node's refusal as a missing head is expected.
  const nodeRefuses = refused('该头模或其头皮节点表尚未预计算');
  assert.deepEqual(departureOutcome(hit(), nodeRefuses, { key, request }), { outcome: 'python_only', differences: [] });
  assert.deepEqual(departureOutcome(refused('该个人头模不在此工作区或尚未构建完成'), nodeRefuses), { outcome: 'python_refused', differences: [] });
});

void test('a radius search on another head is checked on Python alone, and so are its library rows (plan 0005 slice 15)', () => {
  // Decisions K1 and R1: `head_id` is the last member of a radius request (absent for Ernie). Node refuses the field
  // ('配置含未支持字段'), so a lookup with it is Python's alone, whatever the head; one without it is compared as before.
  const kIds = new Set(), spacingIds = new Set();
  for (const [body, departs] of [
    [{ ...request, head_id: 'ixi002' }, true], [{ ...request, head_id: 'ernie_xh' }, true], [{ ...request, head_id: 'personal-0123456789ab' }, true],
    [{ ...request, electrode_count: 8, min_spacing_mm: 10, seed_index: 2, head_id: 'ixi035' }, true],
    [request, false], [{ ...request, electrode_count: 8 }, false], [{ ...request, head_id: '' }, false], [{ ...request, head_id: null }, false],
  ]) assert.equal(isDeparture('local-compute', body, kIds, spacingIds), departs, JSON.stringify(body));
  const nodeRefuses = refused('配置含未支持字段');
  assert.deepEqual(departureOutcome(hit(key, { ...request, head_id: 'ixi002' }), nodeRefuses, { key }), { outcome: 'python_only', differences: [] });
  assert.deepEqual(departureOutcome(miss, nodeRefuses), { outcome: 'not_compared', differences: [] });
  // A head-search row is Python's alone in the library and as an input: no fixed lookup, editor parent or reception
  // request takes it as a compared layout.
  const ernie = { id: key, dataset_id: 'cache', status: 'completed', request };
  const onHead = { id: '5'.repeat(64), dataset_id: 'cache', status: 'completed', request: { ...request, head_id: 'ixi002' } };
  assert.deepEqual([...spacingLayoutIds([onHead, ernie])], [onHead.id]);
  assert.deepEqual([...kLayoutIds([onHead, ernie])], [onHead.id]);
  assert.equal(nodeEditorParent([onHead, ernie]), ernie);
  assert.equal(isDeparture('source-reception', { record_id: onHead.id }, kLayoutIds([onHead]), spacingLayoutIds([onHead])), true);
  assert.equal(isDeparture('electrode-editor', { action: 'prepare', parent_id: onHead.id }, kLayoutIds([onHead]), spacingLayoutIds([onHead])), true);
  assert.deepEqual(libraryDepartures(libraryDifferences([onHead, ernie], [ernie]), [onHead, ernie]),
    { only_python: [], only_node: [], differing: [], python_only_k: [onHead.id] });
});

void test('a key whose identity departs in batch 3 is checked on what still holds and reported as a batch-3 identity departure', async () => {
  // Decision 5 and phase 4: the five rules of tests/service/key_parity_support.py NODE_DEPARTURES, in the same order.
  const support = readFileSync(new URL('../../tests/service/key_parity_support.py', import.meta.url), 'utf8');
  assert.deepEqual([...support.matchAll(/^    '([a-z-]+)': /gm)].map(match => match[1]).filter(name => IDENTITY_DEPARTURES.includes(name)), IDENTITY_DEPARTURES);
  for (const [kind, body, departs] of [['local-compute', request, true], ['design-evaluation', { action: 'evaluate' }, true],
    ['electrode-editor', { action: 'prepare', parent_id: key }, true], ['source-reception', { record_id: key, mode: 'single_source' }, true],
    ['source-reception', { record_id: key, brain_region: 'frontal' }, true], ['library', {}, false]]) assert.equal(identityDeparts(kind, body), departs, kind);
  const stored = { key, request };
  // What the departure makes differ: one host hits (a record of the other host's identity), or both hit other keys.
  assert.deepEqual(identityOutcome(hit(), miss, stored), { outcome: 'identity_departure', differences: [], checked: true });
  assert.deepEqual(identityOutcome(hit(), miss), { outcome: 'identity_departure', differences: [], checked: false });
  assert.deepEqual(identityOutcome(miss, hit(), stored), { outcome: 'identity_departure', differences: [], checked: false });
  assert.deepEqual(identityOutcome(hit(key), hit(other), stored), { outcome: 'identity_departure', differences: [], checked: true });
  // What still holds is compared.
  assert.deepEqual(identityOutcome(hit(), hit(), stored), { outcome: 'compared', differences: [] });
  assert.deepEqual(identityOutcome(miss, miss, stored), { outcome: 'not_compared', differences: [] });
  assert.deepEqual(identityOutcome(refused('a'), refused('a')), { outcome: 'refused', differences: [] });
  assert.deepEqual(identityOutcome(refused('a'), refused('b')), { outcome: 'mismatch', differences: ['error'] });
  assert.deepEqual(identityOutcome(refused('a'), miss), { outcome: 'mismatch', differences: ['status'] });
  assert.deepEqual(identityOutcome(hit(other), miss, stored), { outcome: 'mismatch', differences: ['python key'] });
  assert.deepEqual(identityOutcome(hit(key, { ...request, seed: 1 }), miss, stored), { outcome: 'mismatch', differences: ['python request'] });
  // A departing kind counts as checked only when Python hit a stored record by its own key.
  const results = [{ coverage: 'radius search', ...identityOutcome(hit(), miss, stored) }, { coverage: 'coordinate evaluation', ...identityOutcome(miss, hit(), stored) },
    { coverage: 'signal reception v1', ...outcome(hit(), hit()) }];
  const covered = coverage(results);
  assert.deepEqual([covered.compared['signal reception v1'], covered.departed['radius search'], covered.departed['coordinate evaluation']], [1, 1, 0]);
  assert.deepEqual(covered.missing, ['coordinate evaluation', 'electrode editor', 'signal reception v2']);
  // Library rows of a departing kind whose compatible flag alone differs are the departure; any other difference stays.
  const row = { id: key, dataset_id: 'cache', status: 'completed', compatible: true, request };
  const design = { ...row, id: other, dataset_id: 'design_evaluation' }, strict = { ...row, id: '0'.repeat(64), dataset_id: 'strict_area' };
  const labelled = { ...row, id: '1'.repeat(64) };
  const python = [row, design, strict, labelled];
  const node = [{ ...row, compatible: false }, { ...design, compatible: false }, { ...strict, compatible: false }, { ...labelled, compatible: false, label: 'x' }];
  assert.deepEqual(libraryIdentityDepartures(libraryDifferences(python, node), python), { only_python: [], only_node: [],
    differing: [{ id: '0'.repeat(64), members: ['compatible'] }, { id: '1'.repeat(64), members: ['compatible', 'label'] }], identity_compatible: [key, other] });
  // The live script applies it to every departing lookup, cache row and library row, and says so.
  const script = readFileSync(new URL('./check-key-parity-live.mjs', import.meta.url), 'utf8');
  assert.match(script, /: identityDeparts\(kind, body\) \? identityOutcome\(answers\.python, answers\.node, stored\) : outcome\(/);
  assert.match(script, /identity_departure: 'batch-3 identity departure'/);
  assert.match(script, /: identityOutcome\(answer, nodeAnswer, \{ key: row\.id \}\);/);
  assert.match(script, /libraryIdentityDepartures\(libraryDepartures\(/);
});
