import test from 'node:test';
import assert from 'node:assert/strict';
import { buildRecordCatalog, groupConditionVariants, latestPerCondition, parseCatalogView, catalogViewLink, matchesCatalogFilters, savedSourceLink, completedTaskLink, editorRecordLink, activeTaskLink, locationsFor } from '../lib/records-catalog.ts';
import { primaryRecord } from '../lib/layout-page.ts';
import { sourceKey } from '../lib/source-reception.ts';

const parent = { id: 'a'.repeat(64), dataset_id: 'cache', label: 'AL + AR', region_count: 2, mode: 'preset',
  status: 'completed', request: { region_count: 2, radius_mm: 20, mode: 'preset', mask_codes: ['AL', 'AR'] }, finished_at: '2026-10-01T00:00:00Z' };
const edited = { key: 'b'.repeat(64), parent_id: parent.id, parent_label: parent.label, electrode_count: 63, active_regions: 2,
  finished_at: '2026-10-02T00:00:00Z', protocol: 'electrode-editor/1', request: { parent_id: parent.id, slots: [] } };
const sourceRequest = { record_id: parent.id, mode: 'cross_region', brain_regions: ['frontal', 'occipital'],
  waveform: 'rhythm', artifact_scale: 4, seed: 42, region_definition: 'dk40-six-roi-v1' };
const receipt = { id: 'source-receipt', key: 'c'.repeat(64), kind: 'source-reception', status: 'completed',
  created_at: '2026-10-03T00:00:00Z', finished_at: '2026-10-03T00:01:00Z', request: sourceRequest };

void test('unified catalog keeps actual electrode counts, parent associations and independent schemas', () => {
  const noLayout = { ...parent, id: 'd'.repeat(64), status: 'no_layout' };
  const coordinate = { ...parent, id: 'e'.repeat(64), dataset_id: 'design_evaluation', mode: 'imported_coordinates', request: null };
  const entries = buildRecordCatalog([parent, coordinate, noLayout], [edited], [receipt]);
  assert.deepEqual(entries.map(entry => entry.kind), ['layout', 'coordinates', 'layout', 'editor', 'source']);
  assert.deepEqual(entries.map(entry => entry.electrode_count), [64, 64, null, 63, 64]);
  assert.equal(entries[3].editor, edited); assert.ok(!('summary' in entries[3]));
  assert.equal(entries[3].parent_id, parent.id); assert.deepEqual(entries[4].locations, ['AL', 'AR']);
  const view = parseCatalogView(new URLSearchParams('kind=editor&electrodes=63&location=AR&regions=2'));
  assert.deepEqual(entries.filter(entry => matchesCatalogFilters(entry, view)).map(entry => entry.id), ['editor:' + edited.key]);
  const historical = parseCatalogView(new URLSearchParams('filter=cache'));
  assert.equal(entries.filter(entry => matchesCatalogFilters(entry, historical)).length, 2);
  // The records of 0.x (phase 4, slice 12): a coordinate evaluation of 0.x is listed as coordinates, and the filter
  // "legacy" keeps both of their datasets and nothing else.
  const legacy = buildRecordCatalog([{ ...parent, id: '1'.repeat(64), dataset_id: 'legacy_radius', compatible: false },
    { ...coordinate, id: '2'.repeat(64), dataset_id: 'legacy_design_evaluation', compatible: false }, parent], [], []);
  assert.deepEqual(legacy.map(entry => entry.kind), ['layout', 'coordinates', 'layout']);
  const legacyView = parseCatalogView(new URLSearchParams('filter=legacy'));
  assert.equal(legacyView.filter, 'legacy');
  assert.deepEqual(legacy.filter(entry => matchesCatalogFilters(entry, legacyView)).map(entry => entry.id), ['1'.repeat(64), '2'.repeat(64)]);
  // A record of 0.x never leads its layout, even against a record of this version under another condition, and an
  // imported evaluation of 0.x keeps the locations its title names.
  const current = { ...coordinate, id: '3'.repeat(64), layout_key: 'k', evaluation_condition: { noise_model: 'spatial' } };
  const nominal0x = { ...coordinate, id: '4'.repeat(64), layout_key: 'k', dataset_id: 'legacy_design_evaluation', compatible: false };
  assert.equal(primaryRecord([nominal0x, current]).id, current.id);
  const titled = { ...coordinate, label: '2区 · PL + PR · 半径≤30 mm' };
  assert.deepEqual(locationsFor({ ...titled, dataset_id: 'legacy_design_evaluation' }), locationsFor(titled));
  assert.deepEqual(locationsFor(titled), ['PL', 'PR']);
  // A coordinate evaluation of 8 points is listed with its count (the service's listing, plan 0005 slice 4): the row,
  // the electrode filter and a signal read of it say 8; a 64-point one has no such field and stays 64.
  const partial = { ...coordinate, id: 'f'.repeat(64), electrode_count: 8 };
  const read = { ...receipt, key: '9'.repeat(64), request: { ...sourceRequest, record_id: partial.id } };
  const counted = buildRecordCatalog([partial, coordinate], [], [read]);
  assert.deepEqual(counted.map(entry => [entry.kind, entry.electrode_count]), [['coordinates', 8], ['coordinates', 64], ['source', 8]]);
  const byCount = count => counted.filter(entry => matchesCatalogFilters(entry, parseCatalogView(new URLSearchParams(`electrodes=${count}`)))).map(entry => entry.id);
  assert.deepEqual(byCount(8), [partial.id, 'source:' + read.key]); assert.deepEqual(byCount(64), [coordinate.id]);
});
void test('repeated saved signal reads produce one row bound to the newest owned receipt', () => {
  const newer = { ...receipt, id: 'newest-receipt', created_at: '2026-10-04T00:00:00Z' };
  const failed = { ...receipt, id: 'failed-read', status: 'failed', created_at: '2026-10-05T00:00:00Z' };
  const entries = buildRecordCatalog([parent], [], [newer, receipt, failed]);
  assert.equal(entries.filter(entry => entry.kind === 'source').length, 1);
  assert.equal(entries.find(entry => entry.kind === 'source').receipt.id, 'newest-receipt');
});
void test('catalog filters round-trip with established selection, search, paging and historical protocol fields', () => {
  const q = new URLSearchParams('filter=offline_radius&history=1&regions=2&q=ear&page=3&kind=layout&electrodes=64&location=AR&sort=oldest');
  const view = parseCatalogView(q), href = catalogViewLink(50, parent.id, view), restored = new URL(href, 'http://localhost');
  assert.deepEqual(parseCatalogView(restored.searchParams), view);
  assert.equal(restored.searchParams.get('record'), parent.id); assert.equal(restored.searchParams.get('history'), '1');
  assert.equal(restored.searchParams.get('ar'), '50');
  assert.equal(parseCatalogView(new URLSearchParams('electrodes=65&kind=unknown&sort=bad')).electrodes, 0);
  assert.equal(parseCatalogView(new URLSearchParams('regions=5')).region, 5);
});
void test('signal result links preserve every current request field and reject older source protocols', () => {
  const requests = [sourceRequest,
    { ...sourceRequest, mode: 'single_source', source_index: 255, brain_regions: undefined },
    { ...sourceRequest, mode: 'multi_source', brain_region: 'temporal_right', brain_regions: undefined }];
  for (const request of requests) {
    const href = savedSourceLink(request, 80, '/library?kind=source&record=source:test'), q = new URL(href, 'http://localhost').searchParams;
    const common = { record_id: q.get('record'), mode: q.get('sourceMode'), waveform: q.get('wave'), artifact_scale: Number(q.get('scale')),
      seed: Number(q.get('seed')), region_definition: 'dk40-six-roi-v1' };
    const restored = request.mode === 'single_source' ? { ...common, source_index: Number(q.get('source')) }
      : request.mode === 'cross_region' ? { ...common, brain_regions: q.get('sources').split(',') } : { ...common, brain_region: q.get('region') };
    assert.equal(sourceKey(restored), sourceKey(request));
    assert.equal(q.get('returnTo'), '/library?kind=source&record=source:test');
  }
  assert.equal(savedSourceLink({ ...sourceRequest, region_definition: undefined }, 90, '/library'), null);
  assert.equal(savedSourceLink({ record_id: parent.id, brain_region: 'frontal', waveform: 'burst', artifact_scale: 1, seed: 2026 }, 90, '/library'), null);
});
void test('completed tasks reopen exact editor records and coordinate evaluations; incomplete tasks and perturbations do not open nominal records', () => {
  const editor = { ...receipt, kind: 'electrode-editor', key: edited.key, request: { action: 'evaluate', parent_id: parent.id } };
  const url = new URL(completedTaskLink(editor), 'http://localhost');
  assert.equal(url.searchParams.get('editorRecord'), edited.key); assert.equal(url.searchParams.get('parent'), parent.id);
  assert.equal(editorRecordLink(edited, 90, '/library'), completedTaskLink(editor));
  assert.equal(completedTaskLink({ ...receipt, kind: 'local-compute' }), `/layout?id=${receipt.key}&ar=90`);
  assert.equal(completedTaskLink({ ...receipt, kind: 'design-evaluation', request: { action: 'evaluate' } }), `/layout?id=${receipt.key}&ar=90`);
  assert.equal(completedTaskLink({ ...receipt, kind: 'design-evaluation', request: { action: 'perturb' } }), null);
  assert.equal(completedTaskLink({ ...receipt, status: 'failed' }), null);
});

void test('condition variants of one coordinate design fold into one row at its first position', () => {
  const coordinate = (id, finished, condition) => ({ ...parent, id: id.repeat(64), dataset_id: 'design_evaluation', mode: 'imported_coordinates',
    label: 'AL + AR', request: null, finished_at: finished, ...(condition ? { evaluation_condition: condition } : {}) });
  const plain = coordinate('1', '2026-11-21T00:00:00Z');
  const heads = [coordinate('2', '2026-11-20T03:00:00Z', { head_id: 'ixi231' }), coordinate('3', '2026-11-20T02:00:00Z', { head_id: 'ixi230' }),
    coordinate('4', '2026-11-19T00:00:00Z', { head_id: 'ixi231' })];
  const lone = { ...coordinate('5', '2026-11-18T00:00:00Z', { head_id: 'ixi017' }), label: 'Other design' };
  const entries = buildRecordCatalog([plain, heads[0], parent, heads[1], heads[2], lone], [], []);
  const rows = groupConditionVariants(entries);
  assert.deepEqual(rows.map(row => row.kind), ['entry', 'group', 'entry', 'entry']);
  assert.deepEqual(rows[1].entries.map(entry => entry.id), heads.map(entry => entry.id));
  assert.equal(rows[3].entry.id, lone.id);
  assert.deepEqual(latestPerCondition(rows[1].entries).map(entry => entry.id).sort((a, b) => a.localeCompare(b)), [heads[0].id, heads[1].id].sort((a, b) => a.localeCompare(b)));
});

void test('evaluations sharing a layout key fold into one row, whatever their protocol or condition', () => {
  const evaluation = (id, extra) => ({ ...parent, id: id.repeat(64), layout_key: 'k'.repeat(64), ...extra });
  const nominal = evaluation('1', { dataset_id: 'strict_area', finished_at: '2026-11-20T00:00:00Z' });
  const imported = evaluation('2', { dataset_id: 'design_evaluation', request: null, finished_at: '2026-11-22T00:00:00Z' });
  const skull = evaluation('3', { dataset_id: 'design_evaluation', request: null, evaluation_condition: { conductivity_scenario: 'skull_x2' }, finished_at: '2026-11-23T00:00:00Z' });
  const other = { ...parent, id: '4'.repeat(64), layout_key: 'm'.repeat(64) };
  const rows = groupConditionVariants(buildRecordCatalog([skull, other, nominal, imported], [], []));
  assert.deepEqual(rows.map(row => row.kind), ['group', 'entry']);
  assert.deepEqual(rows[0].entries.map(entry => entry.id), [skull.id, nominal.id, imported.id]);
  // Each protocol and condition counts once.
  assert.equal(latestPerCondition(rows[0].entries).length, 3);
});

void test('searches at two seed indices that found one layout fold into one row and count as two conditions', () => {
  // Plan 0005 slice 12: each seed localizes with its own noise stream, so the two records are not reruns of one condition.
  const request = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 8, min_spacing_mm: 10 };
  const search = (id, seed, finished) => ({ ...parent, id: id.repeat(64), layout_key: 'k'.repeat(64), finished_at: finished,
    request: { ...request, ...(seed ? { seed_index: seed } : {}) } });
  const [one, three] = [search('1', 1, '2026-11-30T01:00:00Z'), search('3', 3, '2026-11-30T02:00:00Z')];
  const rows = groupConditionVariants(buildRecordCatalog([three, one], [], []));
  assert.deepEqual(rows.map(row => row.kind), ['group']);
  assert.deepEqual(latestPerCondition(rows[0].entries).map(entry => entry.id).sort((a, b) => a.localeCompare(b)), [one.id, three.id]);
  // A rerun at one seed index still counts once (the newer), and seed 0 is the request without the field.
  const rerun = search('4', 3, '2026-11-30T03:00:00Z'), zero = search('5', 0, '2026-11-30T00:00:00Z');
  const latest = latestPerCondition(groupConditionVariants(buildRecordCatalog([rerun, three, one, zero], [], []))[0].entries);
  assert.deepEqual(latest.map(entry => entry.id).sort((a, b) => a.localeCompare(b)), [one.id, rerun.id, zero.id]);
  assert.equal(latestPerCondition(groupConditionVariants(buildRecordCatalog([zero, search('6', 0, '2026-11-29T00:00:00Z')], [], []))[0].entries).length, 1);
});

void test('a running search reopens the design page with its electrode count as electrodes= and its seed index as seed=', () => {
  // Plan 0005 slice 12: the design page reads `electrodes` (the link wrote `k` before, which nothing read) and `seed`.
  const task = (request, status = 'running') => ({ kind: 'local-compute', status, request });
  const base = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'] };
  assert.equal(activeTaskLink(task(base)), '/design?ar=90&draft=1&r=2&radius=35&mode=preset&masks=AL%2CAR');
  assert.equal(activeTaskLink(task({ ...base, electrode_count: 8 }), 75), '/design?ar=75&draft=1&r=2&radius=35&mode=preset&masks=AL%2CAR&electrodes=8');
  assert.equal(activeTaskLink(task({ ...base, electrode_count: 64 })), activeTaskLink(task(base)));
  assert.equal(activeTaskLink(task({ ...base, electrode_count: 16, min_spacing_mm: 8, seed_index: 2 }), 90),
    '/design?ar=90&draft=1&r=2&radius=35&mode=preset&masks=AL%2CAR&electrodes=16&spacing=8&seed=2');
  assert.equal(activeTaskLink(task({ ...base, seed_index: 9 }, 'queued')), '/design?ar=90&draft=1&r=2&radius=35&mode=preset&masks=AL%2CAR&seed=9');
  for (const mode of ['field', 'composite']) {
    const q = new URL(activeTaskLink(task({ ...base, objective_mode: mode })), 'http://localhost').searchParams;
    assert.equal(q.get('objective'), mode);
  }
  assert.doesNotMatch(activeTaskLink(task({ ...base, objective_mode: 'min' })), /objective=/);
  for (const link of [activeTaskLink(task({ ...base, electrode_count: 8, seed_index: 2 }))]) {
    const q = new URL(link, 'http://localhost').searchParams;
    assert.equal(q.has('k'), false); assert.equal(q.get('electrodes'), '8'); assert.equal(q.get('seed'), '2');
  }
  // Seed 0, absent or anything outside 1 to 9 writes no seed.
  for (const value of [0, undefined, null, 10, 1.5, '2']) assert.doesNotMatch(activeTaskLink(task({ ...base, seed_index: value })), /seed=/, String(value));
  assert.equal(activeTaskLink(task({ ...base, seed_index: 2 }, 'completed')), null);
});
