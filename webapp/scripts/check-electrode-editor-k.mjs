/**
 * Plan 0005 slice 7 in the interface: the electrode editor takes a parent of 8 to 63 electrodes (a completed radius
 * search with saved region boundaries under independent noise) with one stable slot per parent electrode, in the
 * parent's order. A slot moves within its region, is removed and added back; the draft keeps the parent's slot count
 * and at least 2 active slots. The slots carry the names the layout's page shows for the parent (its saved names when
 * the address names them, else the default 10-05 labels), the comparison names the parent's count, and the result's
 * export carries the active slots' names. 64-point parents keep their slots, labels, links, texts and export bytes.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import * as taskClient from '../client/task-client.ts';
import * as editor from '../lib/electrode-editor.ts';
import { ERNIE_MNI_MAPPING } from '../lib/ernie-mni.ts';
import { defaultElectrodeNames } from '../lib/design-decision.ts';
import { layoutExportAvailability, layoutPageCoordinates } from '../lib/layout-exports.ts';
import { parseAR } from '../lib/lab-workflow.ts';
import { recordAnnotationId } from '../lib/local-library.ts';
import { savedLayoutActions } from '../lib/results-library.ts';
import { editorRecordLink } from '../lib/records-catalog.ts';
import { layoutCapabilities, workspaceLinks } from '../lib/workspace-navigation.ts';
import { translateText } from '../lib/i18n/core.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';

const { canEditRecord, draftError, editHistory, editedNames, editorNamesParameter, editorResultJSON, editorSlotNames, initialSlots, slotAccessibleName,
  slotCount, slotKey, slotLabel } = editor;
const root = path.resolve(import.meta.dirname, '..');
const parentId = 'a'.repeat(64), parent64Id = 'b'.repeat(64), digest = 'c'.repeat(64), annotationId = 'e'.repeat(64);

// An 8-point parent on eight 10-05 cap positions in two regions; its default names are these labels.
const LABELS = ['TP7', 'P7', 'P5', 'PO7', 'TP8', 'P8', 'P6', 'PO8'];
const SAVED = ['BTE-L1', 'BTE-L2', 'BTE-L3', 'BTE-L4', 'BTE-R1', 'BTE-R2', 'BTE-R3', 'BTE-R4'];
const cap = new Map(ERNIE_MNI_MAPPING.labels.positions_mm.map(([label, ...point]) => [label, point.map(Number)]));
const xyz = LABELS.map(label => cap.get(label));
const regionIndices = [0, 0, 0, 0, 1, 1, 1, 1];
const shift = (p, d) => p.map((v, k) => v + d[k]);
// Each region's bank: its 4 parent points, a point 6 mm from the first (a free move) and one 1 mm from the second.
const regions = [0, 1].map(r => ({
  bank_indices: [0, 1, 2, 3, 10, 11].map(i => 100 * (r + 1) + i),
  xyz_mm: [...xyz.slice(4 * r, 4 * r + 4), shift(xyz[4 * r], [0, 0, 6]), shift(xyz[4 * r + 1], [1, 0, 0])],
}));
const referenceXyzMm = ERNIE_MNI_MAPPING.golden.standard64.xyz_mm;
const parent = {
  id: parentId, dataset_id: 'cache', label: '2区 · PL + PR · 半径≤35 mm · 8导', region_count: 2, mode: 'preset', status: 'completed', compatible: true,
  request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], electrode_count: 8 }, spacing_mm: 4, radius_cap_mm: 35,
  metrics: { field_relative: .62, sensitivity_tail: .18, localization_relative: .2, median_mm: 30, p90_mm: 60 }, geometry: { union_area_cm2: 40, common_graph_radius_mm: 35 },
  layout: { id: 'k8', xyzMm: xyz, regionIndices, referenceXyzMm, regionPatchVertexIndices: [[1], [2]], regionAreasCm2: [20, 20] }, provenance: {},
};
const domain = { parent, original_indices: [100, 101, 102, 103, 200, 201, 202, 203], regions };
// A 64-point parent, as check-editor-ar-restoration.mjs builds it.
const xyz64 = Array.from({ length: 64 }, (_, i) => [i * 5, 0, 0]), labels64 = Array.from({ length: 64 }, (_, i) => Number(i >= 32));
const domain64 = {
  parent: { ...parent, id: parent64Id, label: '2区 · AL + AR · 半径≤35 mm', request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'] },
    layout: { id: 'k64', xyzMm: xyz64, regionIndices: labels64, referenceXyzMm, regionPatchVertexIndices: [[1], [2]], regionAreasCm2: [30, 30] } },
  original_indices: Array.from({ length: 64 }, (_, i) => i),
  regions: [0, 1].map(r => ({ bank_indices: Array.from({ length: 32 }, (_, i) => i + r * 32), xyz_mm: xyz64.slice(r * 32, (r + 1) * 32) })),
};
const metrics = { field_relative: .62, field_absolute: .61, sensitivity_tail: .18, localization_relative: .2, median_mm: 30, p90_mm: 60, conditional_global: .18 };
const resultFor = (request, regionsOf = regionIndices) => {
  const active = request.slots.flatMap((s, i) => s.enabled ? [i] : []), points = editor.pointMap(request.parent_id === parentId ? domain : domain64);
  return { schema: 'electrode-editor/1', status: 'completed', request, electrode_count: active.length, active_regions: new Set(active.map(i => regionsOf[i])).size,
    declared_regions: 2, baseline: { ...metrics, field_relative: 1 }, parent_metrics: metrics, edited_metrics: { ...metrics, field_relative: .6 },
    active_slots: active, evaluated_xyz_mm: active.map(i => points.get(request.slots[i].bank_index)), region_indices: active.map(i => regionsOf[i]),
    minimum_distance_mm: 6, provenance: { seed: 2026 } };
};

// Compile interface modules in memory for static rendering, as check-i18n.mjs does.
const modules = new Map();
function loadUI(file) {
  let target = path.resolve(root, file);
  if (!fs.existsSync(target)) target = ['.tsx', '.ts', '.json'].map(e => target + e).find(p => fs.existsSync(p));
  if (!target) throw new Error('Fixture module not found: ' + file);
  if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
  if (modules.has(target)) return modules.get(target).exports;
  const unit = new Module(target); modules.set(target, unit);
  unit.filename = target; unit.paths = Module._nodeModulePaths(path.dirname(target));
  const require = createRequire(target);
  unit.require = (specifier) => {
    if (specifier.startsWith('@/')) return loadUI(specifier.slice(2));
    if (specifier.startsWith('.')) return loadUI(path.relative(root, path.resolve(path.dirname(target), specifier)));
    return require(specifier);
  };
  unit._compile(ts.transpileModule(fs.readFileSync(target, 'utf8'), { compilerOptions: {
    jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true,
  }, fileName: target }).outputText, target);
  return unit.exports;
}
const { LanguageProvider } = loadUI('components/language-provider.tsx');
const render = (component, props, locale) => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const visibleText = html => html.replace(/<(script|style|pre|code)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, '').replaceAll('简体中文', '');

void test('a K parent has one stable slot per electrode: drafts keep its count and 2 active slots, slots move within their region and come back', () => {
  const slots = initialSlots(domain);
  assert.equal(slotCount(domain), 8); assert.equal(slots.length, 8); assert.equal(draftError(slots, domain), null);
  // Not the parent's count (64, 7, 9 slots) or fewer than 2 active slots: the count message.
  for (const wrong of [initialSlots(domain64), slots.slice(0, 7), [...slots, { bank_index: 110, enabled: false }],
    slots.map((s, i) => ({ ...s, enabled: i === 0 }))]) assert.equal(draftError(wrong, domain), 'count');
  assert.equal(draftError(slots.map((s, i) => ({ ...s, enabled: i === 0 || i === 4 })), domain), null);
  // A move within the region; across regions; next to an active electrode.
  const moved = slots.map((s, i) => i === 0 ? { ...s, bank_index: 110 } : s);
  assert.equal(draftError(moved, domain), null);
  assert.equal(draftError(slots.map((s, i) => i === 0 ? { ...s, bank_index: 210 } : s), domain), 'region');
  assert.equal(draftError(slots.map((s, i) => i === 0 ? { ...s, bank_index: 111 } : s), domain), 'spacing');
  // ... allowed once the neighbour is removed; removed slots are added back as they were.
  const removed = slots.map((s, i) => i === 1 || i === 6 ? { ...s, enabled: false } : s);
  assert.equal(draftError(removed.map((s, i) => i === 0 ? { ...s, bank_index: 111 } : s), domain), null);
  let h = editHistory({ past: [], present: slots, future: [] }, removed);
  assert.equal(h.present.filter(s => s.enabled).length, 6);
  h = editHistory(h, h.present.map(s => ({ ...s, enabled: true })));
  assert.equal(slotKey(h.present), slotKey(slots));
  // 64-point parents keep their 64 slots.
  assert.equal(draftError(initialSlots(domain64), domain64), null);
  assert.equal(draftError(slots, domain64), 'count');
});

void test('a K parent\'s slots carry the names its layout page shows, saved names when read with them; 64 keeps E01–E64', () => {
  const names = editorSlotNames(domain);
  assert.deepEqual(names, LABELS);
  assert.deepEqual(defaultElectrodeNames(xyz), LABELS);
  // The layout page's names for the record: its importable design's.
  assert.deepEqual(layoutExportAvailability(parent).design.electrode_names, names);
  assert.deepEqual(layoutExportAvailability({ ...parent, electrode_annotation: { schema: 'eeg-electrode-annotation/1', id: annotationId, record_id: parentId,
    request_sha256: 'f'.repeat(64), electrode_names: SAVED } }).design.electrode_names, editorSlotNames(domain, SAVED));
  assert.deepEqual(editorSlotNames(domain, SAVED), SAVED);
  // Saved names that are not one distinct name per slot are not used.
  for (const bad of [SAVED.slice(0, 7), [...SAVED.slice(0, 7), SAVED[0]], [...SAVED.slice(0, 7), ' '], null]) assert.deepEqual(editorSlotNames(domain, bad), LABELS);
  // Without the parent's coordinates, its bank points name it the same way.
  assert.deepEqual(editorSlotNames({ ...domain, parent: { ...parent, layout: { ...parent.layout, xyzMm: [] } } }), LABELS);
  assert.deepEqual([0, 7].map(i => [slotLabel(names, i), slotAccessibleName(names, i)]), [['TP7', 'TP7'], ['PO8', 'PO8']]);
  // A 64-point parent has no names: its slots keep E01 … E64 (accessible E1 … E64).
  assert.equal(editorSlotNames(domain64), null); assert.equal(editorSlotNames(domain64, Array.from({ length: 64 }, (_, i) => 'N' + i)), null);
  assert.deepEqual([0, 9, 63].map(i => [slotLabel(null, i), slotAccessibleName(null, i)]), [['E01', 'E1'], ['E10', 'E10'], ['E64', 'E64']]);
});

void test('the layout page draws and labels a K search with the names the editor gives its slots; a 64-point page keeps E1 … E64', () => {
  const { SavedLayoutContent } = loadUI('components/saved-layout-details.tsx');
  // The page's 2D figure is an SVG data URI; each electrode's marker has a title "<name> · <region>".
  const figureNames = (record, locale) => {
    const html = render(SavedLayoutContent, { record, ar: 60, returnHref: '/library?ar=60' }, locale);
    const src = html.match(/<img[^>]*src="data:image\/svg\+xml;charset=utf-8,([^"]+)"/)?.[1];
    assert.ok(src, 'the page draws no 2D figure');
    const svg = decodeURIComponent(src.replaceAll('&#x27;', "'").replaceAll('&quot;', '"').replaceAll('&amp;', '&'));
    return [...svg.matchAll(/<title>([^<]+?) · /g)].map(match => match[1]);
  };
  const named = { ...parent, electrode_annotation: { schema: 'eeg-electrode-annotation/1', id: annotationId, record_id: parentId,
    request_sha256: 'f'.repeat(64), electrode_names: SAVED } };
  for (const locale of ['zh-CN', 'en']) {
    // An unnamed K search: the default 10-05 labels, as its exports and the editor's slots carry them.
    assert.deepEqual(figureNames(parent, locale), editorSlotNames(domain), locale);
    assert.deepEqual(figureNames(parent, locale), layoutExportAvailability(parent).design.electrode_names, locale);
    // Read with its saved names, those.
    assert.deepEqual(figureNames(named, locale), editorSlotNames(domain, SAVED), locale);
    // A 64-point layout keeps E1 … E64.
    assert.deepEqual(figureNames(domain64.parent, locale), Array.from({ length: 64 }, (_, i) => `E${i + 1}`), locale);
  }
  // The 3D head takes the same names for 8 to 63 points and none for 64 (its contacts stay E1 … E64).
  assert.deepEqual(layoutPageCoordinates(parent).electrode_names, LABELS);
  assert.deepEqual(layoutPageCoordinates(named).electrode_names, SAVED);
  assert.equal(layoutPageCoordinates(domain64.parent).electrode_names, undefined);
  assert.equal(layoutPageCoordinates({ ...parent, status: 'no_layout' }), null);
  const page = fs.readFileSync(path.join(root, 'components/saved-layout-details.tsx'), 'utf8');
  assert.match(page, /const headNames = layout && layout\.xyzMm\.length < 64 \? figure\?\.electrode_names : undefined;/);
  assert.match(page, /recordedLayout=\{layout\} electrodeNames=\{headNames\}/);
});

void test('a project names a K layout entry as its layout page does; an edit\'s entry has no names to show', () => {
  const { ProjectSnapshotViewer } = loadUI('features/projects/project-snapshot-viewer.tsx');
  const shown = (entry, snapshot, locale) => {
    const html = render(ProjectSnapshotViewer, { entry, snapshot }, locale);
    const src = html.match(/<img[^>]*src="data:image\/svg\+xml;charset=utf-8,([^"]+)"/)?.[1];
    const svg = src ? decodeURIComponent(src.replaceAll('&#x27;', "'").replaceAll('&quot;', '"').replaceAll('&amp;', '&')) : '';
    return { figure: [...svg.matchAll(/<title>([^<]+?) · /g)].map(match => match[1]),
      table: [...html.matchAll(/<tr><td>([^<]+)<\/td>/g)].map(match => match[1]) };
  };
  const layoutEntry = record => ({ id: 'entry', kind: 'layout', record_id: record.id, ...(record.electrode_annotation ? { annotation_id: annotationId } : {}) });
  const layoutSnapshot = record => ({ schema: 'research-project-snapshot/1', kind: 'layout', record_id: record.id, payload: { record },
    ...(record.electrode_annotation ? { electrode_annotation: record.electrode_annotation } : {}) });
  const annotation = { schema: 'eeg-electrode-annotation/1', id: annotationId, record_id: parentId, request_sha256: 'f'.repeat(64), electrode_names: SAVED };
  const e64 = Array.from({ length: 64 }, (_, i) => `E${i + 1}`);
  for (const locale of ['zh-CN', 'en']) {
    assert.deepEqual(shown(layoutEntry(parent), layoutSnapshot(parent), locale), { figure: LABELS, table: LABELS }, locale);
    const named = { ...parent, electrode_annotation: annotation };
    assert.deepEqual(shown(layoutEntry(named), layoutSnapshot(named), locale), { figure: SAVED, table: SAVED }, locale);
    assert.deepEqual(shown(layoutEntry(domain64.parent), layoutSnapshot(domain64.parent), locale), { figure: e64, table: e64 }, locale);
    // An edit's snapshot holds its result, not its parent's coordinates: its electrodes stay E1 … En (left open).
    const request = { action: 'evaluate', parent_id: parentId, parent_digest: digest, seed: 2026,
      slots: initialSlots(domain).map((slot, i) => ({ ...slot, enabled: i !== 2 })) };
    const result = resultFor(request), key = 'd'.repeat(64);
    const edit = shown({ id: 'edit', kind: 'editor', record_id: key }, { schema: 'research-project-snapshot/1', kind: 'editor', record_id: key,
      payload: { cache: { key, result } } }, locale);
    assert.deepEqual(edit.table, Array.from({ length: 7 }, (_, i) => `E${i + 1}`), locale);
  }
});

void test('the edited result exports its active slots\' names for a K parent and the same bytes as before for 64', () => {
  const request = { action: 'evaluate', parent_id: parentId, parent_digest: digest, seed: 2026,
    slots: initialSlots(domain).map((s, i) => i === 0 ? { ...s, bank_index: 110 } : { ...s, enabled: i !== 2 }) };
  const result = resultFor(request), names = editorSlotNames(domain);
  assert.deepEqual(editedNames(result, names), ['TP7', 'P7', 'PO7', 'TP8', 'P8', 'P6', 'PO8']);
  const exported = JSON.parse(editorResultJSON(result, names));
  assert.deepEqual(exported, { ...result, electrode_names: editedNames(result, names) });
  assert.equal(exported.electrode_names.length, exported.evaluated_xyz_mm.length);
  const result64 = resultFor({ ...request, parent_id: parent64Id, slots: initialSlots(domain64).map((s, i) => ({ ...s, enabled: i !== 5 })) }, labels64);
  assert.equal(editedNames(result64, null), null);
  assert.equal(editorResultJSON(result64, null), JSON.stringify(result64, null, 2));
});

void test('a K search with region boundaries under independent noise links to the editor, with the names it was read with; 64-point links are unchanged', () => {
  assert.equal(canEditRecord(parent), true); assert.equal(canEditRecord(domain64.parent), true);
  for (const other of [{ ...parent, layout: { ...parent.layout, xyzMm: xyz.slice(0, 7), regionIndices: regionIndices.slice(0, 7) } },
    { ...parent, dataset_id: 'design_evaluation' }, { ...parent, status: 'no_layout' }, { ...parent, layout: { ...parent.layout, regionPatchVertexIndices: undefined } },
    { ...parent, request: { ...parent.request, noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } } },
    { ...parent, request: { ...parent.request, data_prior: { region_gain: [1, 1], rho: 0, length_mm: null } } }]) {
    assert.equal(canEditRecord(other), false);
    assert.equal(savedLayoutActions(other, 32, '/library').edit, null);
  }
  const annotation = { schema: 'eeg-electrode-annotation/1', id: annotationId, record_id: parentId, request_sha256: 'f'.repeat(64), electrode_names: SAVED };
  assert.equal(savedLayoutActions(parent, 32, '/library').edit, `/electrodes?parent=${parentId}&ar=32&returnTo=%2Flibrary`);
  assert.equal(savedLayoutActions({ ...parent, electrode_annotation: annotation }, 32, '/library').edit,
    `/electrodes?parent=${parentId}&ar=32&annotation_id=${annotationId}&returnTo=%2Flibrary`);
  const named64 = { ...domain64.parent, electrode_annotation: { ...annotation, record_id: parent64Id, electrode_names: Array.from({ length: 64 }, (_, i) => 'N' + i) } };
  assert.equal(savedLayoutActions(named64, 32, '/library').edit, `/electrodes?parent=${parent64Id}&ar=32&returnTo=%2Flibrary`);
  assert.equal(editorNamesParameter(8, annotationId), '&annotation_id=' + annotationId);
  for (const [count, value] of [[64, annotationId], [8, 'x'], [8, undefined], [8, null]]) assert.equal(editorNamesParameter(count, value), '');
  // The header: the editor tab of a K layout read with names carries them; a 64-point one does not.
  const saved = { id: parentId, phase: 'saved' };
  assert.equal(layoutCapabilities(parent, saved).edit, true);
  const links = workspaceLinks(`/layout?id=${parentId}&annotation_id=${annotationId}&ar=32`, 32, parent, saved);
  assert.equal(new URL(links.electrodes, 'http://localhost').searchParams.get('annotation_id'), annotationId);
  assert.equal(new URL(links.electrodes, 'http://localhost').searchParams.get('parent'), parentId);
  const links64 = workspaceLinks(`/layout?id=${parent64Id}&annotation_id=${annotationId}&ar=32`, 32, domain64.parent, { id: parent64Id, phase: 'saved' });
  assert.equal(new URL(links64.electrodes, 'http://localhost').searchParams.has('annotation_id'), false);
  // The editor's own address names them for its parent, and so do an editor record's links from the layout page.
  assert.equal(recordAnnotationId(`/electrodes?parent=${parentId}&ar=32&annotation_id=${annotationId}`, parentId), annotationId);
  assert.equal(recordAnnotationId(`/electrodes?parent=${parent64Id}&ar=32&annotation_id=${annotationId}`, parentId), undefined);
  const record = { parent_id: parentId, key: 'd'.repeat(64) };
  assert.equal(new URL(editorRecordLink(record, 32, '/layout', annotationId), 'http://localhost').searchParams.get('annotation_id'), annotationId);
  assert.equal(editorRecordLink(record, 32, '/layout'), `/electrodes?parent=${parentId}&editorRecord=${'d'.repeat(64)}&ar=32&returnTo=%2Flayout`);
});

// --- The controller with an isolated service -------------------------------------------------------------------

const controllerFile = new URL('../features/electrodes/use-electrodes-controller.ts', import.meta.url);
function environment(href, { annotation = 'ok' } = {}) {
  const location = new URL(href, 'http://localhost'), requests = [], storage = new Map();
  const window = { location, addEventListener() {}, removeEventListener() {}, confirm: () => true,
    history: { replaceState(_state, _title, next) { location.href = new URL(next, location).href; } } };
  const sessionStorage = { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) };
  const fetch = async (url, options = {}) => {
    const body = options.body && JSON.parse(options.body);
    requests.push({ url, body });
    let value, status = 200;
    if (url.endsWith('/parents')) value = { records: [parent, domain64.parent] };
    else if (url.endsWith('/records')) value = { records: [] };
    else if (url.endsWith('/health')) value = { token: 'isolated-test' };
    else if (url.startsWith('/api/local-compute/library/' + parentId + '?annotation_id=')) {
      if (annotation === 'missing') { status = 404; value = { error: 'not found' }; }
      else value = { record: { ...parent, electrode_annotation: { schema: 'eeg-electrode-annotation/1', id: new URL(url, 'http://localhost').searchParams.get('annotation_id'),
        record_id: parentId, request_sha256: 'f'.repeat(64), electrode_names: SAVED } } };
    } else if (url.endsWith('/jobs')) {
      const target = body.parent_id === parentId ? domain : domain64;
      const result = body.action === 'prepare' ? target : resultFor(body, target.parent.layout.regionIndices);
      value = { job: { id: 'isolated-job', key: 'd'.repeat(64), parent_digest: digest, status: 'completed', progress: 1, cached: false, result } };
    } else throw new Error(`Unexpected test request: ${url}`);
    return { ok: status < 400, status, headers: { get: name => name.toLowerCase() === 'content-type' ? 'application/json' : null }, json: async () => value };
  };
  return { window, requests, globals: { window, sessionStorage, fetch, localStorage: sessionStorage,
    document: { createElement: () => ({ click() {} }) } } };
}
async function open(env) {
  const hook = await createHookHarness({ filename: controllerFile, exportName: 'useElectrodesController',
    imports: { ...taskClient, ...editor, parseAR, useLanguage: () => ({ tx: x => x, locale: 'en', date: x => x }) }, globals: env.globals });
  try { await hook.waitFor(current => !!current.domain && !current.busy); }
  catch (error) { hook.dispose(); throw error; }
  return hook;
}
const jobs = env => env.requests.filter(r => r.url.endsWith('/jobs')).map(r => r.body);
// The object-URL functions an export replaces, kept as property descriptors and put back afterwards.
const urlMethods = () => ['createObjectURL', 'revokeObjectURL'].map(name => [name, Object.getOwnPropertyDescriptor(URL, name)]);
const restoreURLMethods = saved => { for (const [name, descriptor] of saved) if (descriptor) Object.defineProperty(URL, name, descriptor); else delete URL[name]; };

void test('the editor loads a K parent with its default names, selects all of its slots and evaluates K slots in its order', async () => {
  const env = environment(`/electrodes?parent=${parentId}&ar=90`), hook = await open(env);
  const created = [], revoked = [], saved = urlMethods();
  try {
    assert.deepEqual(jobs(env)[0], { action: 'prepare', parent_id: parentId });
    assert.equal(hook.current.slots.length, 8); assert.equal(hook.current.activeCount, 8);
    assert.deepEqual(hook.current.names, LABELS); assert.equal(hook.current.annotation, undefined);
    assert.ok(!env.requests.some(r => r.url.startsWith('/api/local-compute/library/')), 'default names need no request');
    assert.equal(env.window.location.pathname + env.window.location.search, `/electrodes?parent=${parentId}&ar=90`);
    await hook.act(current => current.selectAll());
    assert.deepEqual(hook.current.selection, [0, 1, 2, 3, 4, 5, 6, 7]);
    // Remove slot 2, move slot 0 within its region, evaluate: 8 slots in the parent's order, 7 active.
    await hook.act(current => current.commit(current.slots.map((s, i) => i === 2 ? { ...s, enabled: false } : s)));
    await hook.act(current => current.move(0, 110));
    assert.equal(hook.current.activeCount, 7);
    assert.deepEqual(hook.current.names, LABELS, 'a moved slot keeps its name');
    await hook.act(current => current.evaluate());
    const request = jobs(env).at(-1);
    assert.deepEqual(request, { action: 'evaluate', parent_id: parentId, parent_digest: digest, seed: 2026,
      slots: domain.original_indices.map((bank_index, i) => ({ bank_index: i === 0 ? 110 : bank_index, enabled: i !== 2 })) });
    assert.equal(hook.current.result.electrode_count, 7);
    // The export carries the active slots' names.
    URL.createObjectURL = blob => { created.push(blob); return 'blob:editor'; }; URL.revokeObjectURL = value => revoked.push(value);
    hook.current.exportResult();
    const exported = JSON.parse(await created[0].text());
    assert.deepEqual(exported.electrode_names, ['TP7', 'P7', 'PO7', 'TP8', 'P8', 'P6', 'PO8']);
    assert.deepEqual(exported.request, request); assert.deepEqual(revoked, ['blob:editor']);
    // Added back: the draft is the parent's again.
    await hook.act(current => current.commit(current.slots.map((s, i) => i === 2 ? { ...s, enabled: true } : i === 0 ? { ...s, bank_index: 100 } : s)));
    assert.equal(hook.current.activeCount, 8); assert.equal(hook.current.originalLayout, true);
    // A draft of another count is refused with the count message.
    await hook.act(current => current.commit(current.slots.slice(0, 7)));
    assert.equal(hook.current.slots.length, 8); assert.equal(hook.current.notice, '至少保留两个启用电极。');
  } finally { restoreURLMethods(saved); hook.dispose(); }
});

void test('the editor names a K parent\'s slots with the saved names its address names, and keeps them in its address', async () => {
  const env = environment(`/electrodes?parent=${parentId}&ar=90&annotation_id=${annotationId}&returnTo=%2Flayout`), hook = await open(env);
  try {
    assert.deepEqual(hook.current.names, SAVED); assert.equal(hook.current.annotation, annotationId);
    assert.ok(env.requests.some(r => r.url === `/api/local-compute/library/${parentId}?annotation_id=${annotationId}`));
    const q = env.window.location.searchParams;
    assert.equal(q.get('parent'), parentId); assert.equal(q.get('annotation_id'), annotationId); assert.equal(q.get('returnTo'), '/layout');
    assert.equal(hook.current.notice, '');
  } finally { hook.dispose(); }
  // Names that cannot be read: the default labels, a notice, and no names in the address.
  const missing = environment(`/electrodes?parent=${parentId}&ar=90&annotation_id=${annotationId}`, { annotation: 'missing' }), fallback = await open(missing);
  try {
    assert.deepEqual(fallback.current.names, LABELS); assert.equal(fallback.current.annotation, undefined);
    assert.equal(fallback.current.notice, '所选电极名称无法读取，已使用默认10-05名称。');
    assert.equal(missing.window.location.searchParams.has('annotation_id'), false);
    assert.equal(fallback.current.error, '');
  } finally { fallback.dispose(); }
  assert.doesNotMatch(translateText('所选电极名称无法读取，已使用默认10-05名称。', 'en'), /[㐀-鿿]/);
});

void test('a 64-point parent keeps its slots, its unnamed labels, its address and its export bytes', async () => {
  const env = environment(`/electrodes?parent=${parent64Id}&ar=90&annotation_id=${annotationId}`), hook = await open(env);
  const created = [], saved = urlMethods();
  try {
    assert.equal(hook.current.slots.length, 64); assert.equal(hook.current.names, null); assert.equal(hook.current.annotation, undefined);
    assert.ok(!env.requests.some(r => r.url.startsWith('/api/local-compute/library/')));
    assert.equal(env.window.location.pathname + env.window.location.search, `/electrodes?parent=${parent64Id}&ar=90`);
    await hook.act(current => current.selectAll());
    assert.equal(hook.current.selection.length, 64);
    await hook.act(current => current.commit(current.slots.map((s, i) => ({ ...s, enabled: i !== 0 }))));
    await hook.act(current => current.evaluate());
    assert.equal(jobs(env).at(-1).slots.length, 64);
    URL.createObjectURL = blob => { created.push(blob); return 'blob:64'; }; URL.revokeObjectURL = () => {};
    hook.current.exportResult();
    assert.equal(await created[0].text(), JSON.stringify(hook.current.result, null, 2));
  } finally { restoreURLMethods(saved); hook.dispose(); }
});

// --- Rendering -------------------------------------------------------------------------------------------------

const sidebarProps = (target, names, selection = [0]) => ({ domain: target, layout: target.parent.layout, allocation: [4, 4], slots: initialSlots(target), selection,
  setSelection() {}, selectAll() {}, names, select() {}, commit() {}, history: { past: [], present: [], future: [] }, setHistory() {}, coords: target.regions[0].xyz_mm[0],
  candidate: '', setCandidate() {}, move() {}, busy: false, evaluate() {}, saveDraft() {}, readDraft() {} });

void test('the slot sidebar lists a K parent\'s slots by name and a 64-point parent\'s by number, in both languages', () => {
  const { ElectrodeSlotSidebar } = loadUI('features/electrodes/electrode-slot-sidebar.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(ElectrodeSlotSidebar, sidebarProps(domain, LABELS), locale);
    for (const name of LABELS) assert.ok(html.includes(`aria-label="${name}"`), name);
    assert.ok(html.includes('<strong>TP7</strong>'));
    assert.doesNotMatch(html, /aria-label="E\d+"|>E0\d</);
    assert.ok(html.includes(translateText('启用 4 / 原有 4 点', locale)));
    const html64 = render(ElectrodeSlotSidebar, { ...sidebarProps(domain64, null), allocation: [32, 32] }, locale);
    assert.equal((html64.match(/aria-label="E\d+"/g) ?? []).length, 64);
    assert.ok(html64.includes('aria-label="E1"') && html64.includes('>E01<') && html64.includes('<strong>E01</strong>'));
    if (locale === 'en') for (const content of [html, html64]) assert.doesNotMatch(visibleText(content), /[㐀-鿿]/);
  }
});

void test('the comparison names the parent\'s electrode count for K and keeps its 64-point texts word for word', () => {
  const { EditorComparisonSection } = loadUI('features/electrodes/editor-comparison-section.tsx');
  const request = { action: 'evaluate', parent_id: parentId, parent_digest: digest, seed: 2026, slots: initialSlots(domain).map((s, i) => ({ ...s, enabled: i !== 2 })) };
  const props = (result, activeCount, parentCount) => ({ result, activeCount, parentCount, ar: 32, exportResult() {}, arControl: null });
  const texts = {
    'zh-CN': { k: ['原始8点竖线对照', '原始区域布局 · 8点', '编辑布局 · 7点'], full: ['原始64点竖线对照', '原始区域布局 · 64点', '编辑布局 · 63点'] },
    en: { k: ['Line marks original 8-point value', 'Original regional layout · 8 electrodes', 'Edited layout · 7 electrodes'],
      full: ['Line marks original 64-point value', 'Original regional layout · 64 electrodes', 'Edited layout · 63 electrodes'] },
  };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(EditorComparisonSection, props(resultFor(request), 7, 8), locale);
    for (const text of texts[locale].k) assert.ok(html.includes(text), text);
    assert.doesNotMatch(html, /64点竖线|· 64点|64-point value|· 64 electrodes/);
    // The protocol stays the one of standard 64 for every parent.
    assert.ok(html.includes(translateText('三套布局按本次统一协议重新评价：同一头模与源先验、相同物理噪声、固定标准64重建目标。历史定位分数不直接混入此表。', locale)));
    const result64 = resultFor({ ...request, parent_id: parent64Id, slots: initialSlots(domain64).map((s, i) => ({ ...s, enabled: i !== 0 })) }, labels64);
    const html64 = render(EditorComparisonSection, props(result64, 63, 64), locale);
    for (const text of texts[locale].full) assert.ok(html64.includes(text), text);
    if (locale === 'en') for (const content of [html, html64]) assert.doesNotMatch(visibleText(content), /[㐀-鿿]/);
  }
  // The 64-point English texts are those of before the slice.
  assert.equal(translateText('原始64点竖线对照', 'en'), 'Line marks original 64-point value');
  assert.equal(translateText('原始区域布局 · 64点', 'en'), 'Original regional layout · 64 electrodes');
});

void test('the editor page introduces a K parent with its count, a 64-point one word for word and no parent without a count', () => {
  const controller = path.resolve(root, 'features/electrodes/use-electrodes-controller.ts'), workspace = path.resolve(root, 'features/electrodes/electrodes-workspace.tsx');
  const viewer = path.resolve(root, 'components/cluster-head-viewer.tsx');
  const previous = [controller, workspace, viewer].map(file => [file, modules.get(file)]);
  let state;
  modules.delete(workspace);
  modules.set(controller, { exports: { useElectrodesController: () => state, running: () => false } });
  modules.set(viewer, { exports: { ClusterHeadViewer: () => null } });
  const stateFor = (target, names, locale) => {
    const slots = initialSlots(target);
    return { tx: value => translateText(value, locale), locale, date: x => x, parents: [target.parent], parentId: target.parent.id, setParentId() {}, domain: target,
      history: { past: [], present: slots, future: [] }, setHistory() {}, selection: [], setSelection() {}, selectAll() {}, names, annotation: undefined, editMode: false, setEditMode() {},
      ar: 90, setAr() {}, candidate: '', setCandidate() {}, job: null, pending: false, connection: 'connected', error: '', notice: '', records: [], slots, busy: false,
      commit() {}, select() {}, move() {}, layout: { ...target.parent.layout, id: 'editor-draft' }, allocation: [slots.length / 2, slots.length / 2], editor: undefined,
      result: null, activeCount: slots.length, originalLayout: true, coords: null, evaluate() {}, cancel() {}, reconnect() {}, saveDraft() {}, readDraft() {}, switchLayout() {},
      dirty: false, exportResult() {} };
  };
  try {
    const Page = loadUI('features/electrodes/electrodes-workspace.tsx').default;
    for (const locale of ['zh-CN', 'en']) {
      state = stateFor(domain, LABELS, locale);
      const html = render(Page, {}, locale);
      assert.ok(html.includes(locale === 'en' ? 'Keep its original region boundaries and preserve the original 8-electrode record.' : '原区域边界不变，原始8点记录不被覆盖。'));
      state = stateFor(domain64, null, locale);
      const html64 = render(Page, {}, locale);
      assert.ok(html64.includes(locale === 'en' ? 'Create a copy of a recorded layout. Keep its original region boundaries and preserve the original 64-electrode record.'
        : '从已有布局创建副本。原区域边界不变，原始64点记录不被覆盖。'));
      state = { ...stateFor(domain64, null, locale), domain: null, parentId: '' };
      const empty = render(Page, {}, locale);
      assert.ok(empty.includes(locale === 'en' ? 'Keep its original region boundaries and preserve the original layout record.' : '原区域边界不变，原布局记录不被覆盖。'));
      if (locale === 'en') for (const content of [html, html64, empty]) assert.doesNotMatch(visibleText(content), /[㐀-鿿]/);
    }
  } finally {
    for (const [file, unit] of previous) if (unit) modules.set(file, unit); else modules.delete(file);
  }
});

void test('the design page offers the editor and signal simulation for K layouts, and no note limits signal simulation to 64 channels', () => {
  const source = fs.readFileSync(path.join(root, 'features/design/design-workspace.tsx'), 'utf8');
  assert.match(source, /editorId && layout\?\.regionPatchVertexIndices && <a [^>]*href=\{editorLink\(editorId, ar\)\}/);
  // Plan 0005 slice 8: signal simulation takes layouts of 8 to 64 electrodes, so the design page offers it for K.
  assert.match(source, /receptionId && <a [^>]*href=\{sourceExperimentLink\(receptionId, ar, here\)\}/);
  const details = fs.readFileSync(path.join(root, 'components/saved-layout-details.tsx'), 'utf8');
  for (const removed of ['信号仿真仅适用于默认协议下的64导布局', '此布局少于64导：信号仿真目前仅适用于64导布局。'])
    for (const text of [source, details]) assert.ok(!text.includes(removed), removed);
  // A 64-point page keeps its sentence word for word; another count names no 64.
  for (const [zh, en] of [
    ['计算出完整布局后，可打开布局详情、加入方案对比，或在64导默认协议下用同一脑源测试。',
      'Once a complete layout is computed, open its page, compare it with another layout, or test it with the same brain sources under the default 64-channel protocol.'],
    ['计算出完整布局后，可打开布局详情、加入方案对比，或在默认协议下用同一脑源测试。',
      'Once a complete layout is computed, open its page, compare it with another layout, or test it with the same brain sources under the default protocol.'],
  ]) {
    assert.equal(translateText(zh, 'en'), en);
    assert.ok(source.includes(zh), zh);
  }
  for (const file of ['features/design/design-workspace.tsx', 'components/saved-layout-details.tsx'])
    assert.doesNotMatch(fs.readFileSync(path.join(root, file), 'utf8'), /信号仿真与电极编辑仅适用|电极编辑与信号仿真目前仅适用/, file);
});
