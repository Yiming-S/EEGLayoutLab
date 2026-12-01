/**
 * Plan 0005 slice 13 in the interface: the head measurements' mirror and the morph reference (decision G) with the photo
 * solve's crown on it, the nearest heads by normalized circumference and CI (decisions K10, N2, N4, N6), the requests
 * that evaluate the layout itself on them and the Ernie row on Ernie's cross-head package (N3, N5, N7), the coordinate
 * page's restore that leaves such jobs alone, and the panel in both languages.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };
import { ERNIE_HEAD_MEASUREMENTS, STANDARD64_EQUATOR, equatorMeasurements } from '../lib/head-measurements.ts';
import {
  ERNIE_CRANIAL_FRAME, ERNIE_FIT_REFERENCE, PHOTO_NASION_INION_PER_FIT_LENGTH, SUBJECT_HEAD_PRESETS, calibrateFromPhotoLandmarks, morphLayoutToSubject,
} from '../lib/head-personalization.ts';
import { analyzeHardwareSizing } from '../lib/hardware-sizing.ts';
import {
  FAR_DISTANCE, NEAREST_COUNT, headDistance, headEvaluationBody, headMeasurementListing, isFar, nearestHeads, referenceHead, runTargets, scoreRange,
} from '../lib/nearest-heads.ts';
import { designSubmission, restorableCoordinateRequest, validateDesign } from '../lib/design-decision.ts';
import { translateText } from '../lib/i18n/core.ts';

const root = path.resolve(import.meta.dirname, '..');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;

// Compile interface modules in memory for static rendering, as check-pareto-panel.mjs does.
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
const { NearestHeadsView, ERNIE_ROW } = loadUI('features/personalize/nearest-heads-panel.tsx');
const { HeadPhotoPersonalizer } = loadUI('features/personalize/head-photo-personalizer.tsx');
const { readHeadMeasurements } = loadUI('client/head-measurements.ts');
const render = (component, props, locale) =>
  renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const entities = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'" };
const text = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ' ').replaceAll('简体中文', '')
  .replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');
const rowOf = (html, id) => html.match(new RegExp(`<tr[^>]*data-nearest-head-row="${id}"[^>]*>[\\s\\S]*?</tr>`))?.[0] ?? null;
const attribute = (row, name) => row.match(new RegExp(`${name}="([^"]*)"`))?.[1];
// Whether the panel's run button carries the disabled attribute (its classes name `disabled:` variants either way).
const runDisabled = html => /\sdisabled=""/.test(html.match(/<button[^>]*data-nearest-heads-run[^>]*>/)[0]);

// --- Fixtures: the measurement table of the slice 13 design (scratch root, 2026-11-30) ---------------------------------

const ERNIE = { circumference_mm: 600.687611230426, cephalic_index: 74.72073031735202, length_mm: 211.2575185271813, breadth_mm: 157.85316069382515 };
const TABLE = {
  ixi002: [559.0377263771773, 82.16286422070289, 188.90997192692737, 155.21384373368926],
  ixi012: [595.3608077077416, 78.01636564172922, 208.9714547801931, 163.0319342481563],
  ixi013: [589.6382056221283, 74.11409218504033, 206.94611840475017, 153.37623696785926],
  ixi015: [584.611629868574, 73.95494145944234, 205.36939729544315, 151.88081754545453],
  ixi017: [565.6922185471719, 78.38264457127988, 196.9652167511262, 154.3865457750863],
  ixi019: [608.447577463102, 76.11523176416507, 210.31635446284264, 160.08278063733562],
  ixi020: [577.6792926694014, 85.36388642455161, 191.66431478102464, 163.61210798606896],
  ixi035: [582.6205345336962, 78.97601867820794, 201.24913536110586, 158.93855473251892],
  ixi230: [558.884401202032, 79.89919572587739, 192.2451265539264, 153.60230993878235],
  ixi231: [563.3378683531987, 78.78393694751009, 194.07021984160073, 152.8961596339009],
};
const measured = ([circumference_mm, cephalic_index, length_mm, breadth_mm]) => ({ circumference_mm, cephalic_index, length_mm, breadth_mm });
const head = (head_id, measurements, same = false) => ({ head_id, dataset: head_id === 'ernie_xh' ? 'SimNIBS example dataset v4.1' : 'IXI',
  subject: head_id === 'ernie_xh' ? 'ernie' : head_id.toUpperCase() + '-Guys-0001', same_subject_as_ernie: same, measurements });
// In the service's order (UTF-16 order of head ids): ernie_xh is Ernie's subject, ixi016 has no measurements.
const RAW = {
  schema: 'eeglayoutlab-head-measurements/1', definition: 'standard64-equator/1', scales: { circumference_mm: 17, cephalic_index: 3.5 },
  ernie: ERNIE,
  heads: [head('ernie_xh', ERNIE, true), ...Object.keys(TABLE).flatMap(id => id === 'ixi017' ? [head('ixi016', null), head(id, measured(TABLE[id]))] : [head(id, measured(TABLE[id]))])],
};
const LISTING = headMeasurementListing(RAW);
const person = (circumferenceMm, cephalicIndex) => ({ circumferenceMm, cephalicIndex });
const golden = mapping.golden.standard64;
const capPoints = names => names.map(name => golden.xyz_mm[golden.names.indexOf(name)]);
const K8_NAMES = ['FT7', 'T7', 'TP7', 'P7', 'FT8', 'T8', 'TP8', 'P8'];
const k8 = (extra = {}) => validateDesign({ schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'K8 ear',
  xyz_mm: capPoints(K8_NAMES), region_indices: [0, 0, 0, 0, 1, 1, 1, 1], ...extra });
const nextUp = (x) => { const view = new DataView(new ArrayBuffer(8)); view.setFloat64(0, x); view.setBigUint64(0, view.getBigUint64(0) + 1n); return view.getFloat64(0); };

void test('the measurement mirror gives Ernie the service\'s equator values, and the fit reference is that equator\'s ellipse', () => {
  const expected = { circumferenceMm: 600.687611230426, cephalicIndex: 74.72073031735202, lengthMm: 211.2575185271813, breadthMm: 157.85316069382515 };
  for (const [key, value] of Object.entries(expected)) assert.ok(Math.abs(ERNIE_HEAD_MEASUREMENTS[key] - value) < 1e-9, key);
  assert.equal(STANDARD64_EQUATOR.length, 20);
  assert.equal(new Set(STANDARD64_EQUATOR).size, 20);
  for (const name of STANDARD64_EQUATOR) assert.ok(golden.names.includes(name), name);
  assert.ok(Math.abs(ERNIE_FIT_REFERENCE.lengthMm - 217.728) < 1e-3, String(ERNIE_FIT_REFERENCE.lengthMm));
  assert.ok(Math.abs(ERNIE_FIT_REFERENCE.breadthMm - 162.688) < 1e-3, String(ERNIE_FIT_REFERENCE.breadthMm));
  // A regular 20-gon of radius r on the ring: C = 40 r sin(π/20), L = W = 2r, CI = 100.
  const r = 90, ring = STANDARD64_EQUATOR.map((_, i) => [r * Math.sin(2 * Math.PI * i / 20), r * Math.cos(2 * Math.PI * i / 20), 5]);
  const polygon = equatorMeasurements(STANDARD64_EQUATOR, ring);
  assert.ok(Math.abs(polygon.circumferenceMm - 40 * r * Math.sin(Math.PI / 20)) < 1e-9);
  assert.ok(Math.abs(polygon.lengthMm - 2 * r) < 1e-9 && Math.abs(polygon.breadthMm - 2 * r) < 1e-9 && Math.abs(polygon.cephalicIndex - 100) < 1e-9);
  // A missing equator electrode, a value that is not finite, or Fpz on Oz give no measurements.
  assert.equal(equatorMeasurements(golden.names.filter(name => name !== 'O1'), golden.xyz_mm), null);
  assert.equal(equatorMeasurements(golden.names, golden.xyz_mm.map((p, i) => i === golden.names.indexOf('T8') ? [p[0], NaN, p[2]] : p)), null);
  const fpz = golden.names.indexOf('Fpz'), oz = golden.names.indexOf('Oz');
  assert.equal(equatorMeasurements(golden.names, golden.xyz_mm.map((p, i) => i === oz ? golden.xyz_mm[fpz] : p)), null);
});

void test('the nearest heads are the three candidates closest by normalized circumference and CI, never Ernie\'s subject', () => {
  const nearest = (c, ci, listing = LISTING) => nearestHeads(person(c, ci), listing).map(({ head: { head_id }, distance }) => [head_id, distance.toFixed(2)]);
  // The design's table of distances (A6), to 2 decimals.
  const expected = [
    [585, 81.5, [['ixi035', '0.73'], ['ixi012', '1.17'], ['ixi020', '1.18']]],
    [600.7, 74.7, [['ixi019', '0.61'], ['ixi013', '0.67'], ['ixi015', '0.97']]],
    [565.3, 77.6, [['ixi017', '0.22'], ['ixi231', '0.36'], ['ixi230', '0.76']]],
    [538, 82.5, [['ixi002', '1.24'], ['ixi230', '1.44'], ['ixi231', '1.83']]],
    [606, 73.2, [['ixi019', '0.85'], ['ixi013', '1.00'], ['ixi015', '1.28']]],
    [590, 84, [['ixi020', '0.82'], ['ixi035', '1.50'], ['ixi012', '1.74']]],
    [560, 78, [['ixi231', '0.30'], ['ixi017', '0.35'], ['ixi230', '0.55']]],
    [575, 80, [['ixi035', '0.54'], ['ixi017', '0.72'], ['ixi231', '0.77']]],
    [550, 76, [['ixi231', '1.12'], ['ixi017', '1.15'], ['ixi230', '1.23']]],
    [620, 80, [['ixi019', '1.30'], ['ixi012', '1.56'], ['ixi035', '2.22']]],
    [500, 70, [['ixi230', '4.47'], ['ixi231', '4.49'], ['ixi017', '4.55']]],
    [500, 89, [['ixi002', '3.98'], ['ixi230', '4.33'], ['ixi020', '4.69']]],
    [635, 70, [['ixi019', '2.34'], ['ixi013', '2.92'], ['ixi015', '3.17']]],
    [635, 89, [['ixi020', '3.53'], ['ixi012', '3.91'], ['ixi019', '4.00']]],
  ];
  for (const [c, ci, heads] of expected) assert.deepEqual(nearest(c, ci), heads, JSON.stringify([c, ci]));
  assert.equal(NEAREST_COUNT, 3);
  assert.ok(nearestHeads(person(500, 70), LISTING).every(({ distance }) => isFar(distance)));
  assert.ok(!nearestHeads(person(585, 81.5), LISTING).some(({ distance }) => isFar(distance)));
  // ernie_xh measures as Ernie and is at distance 0 from a subject with Ernie's measurements, yet never chosen.
  const ernieLike = person(ERNIE.circumference_mm, ERNIE.cephalic_index);
  assert.equal(headDistance(ernieLike, LISTING.heads[0].measurements, LISTING.scales), 0);
  assert.ok(!nearestHeads(ernieLike, LISTING, 20).some(({ head }) => head.head_id === 'ernie_xh' || head.head_id === 'ixi016'));
  assert.equal(nearestHeads(ernieLike, LISTING, 20).length, 10);
  // A head of unknown subject (same_subject_as_ernie null) is not offered either.
  const unknown = { ...LISTING, heads: LISTING.heads.map(h => h.head_id === 'ixi019' ? { ...h, same_subject_as_ernie: null } : h) };
  assert.equal(nearest(600.7, 74.7, unknown)[0][0], 'ixi013');
  // Exact ties keep the listing's order; fewer candidates give fewer heads.
  const twins = { ...LISTING, heads: [head('aa', measured(TABLE.ixi035)), head('bb', measured(TABLE.ixi035)), head('cc', measured(TABLE.ixi002))] };
  assert.deepEqual(nearest(582.62, 78.98, twins).map(([id]) => id), ['aa', 'bb', 'cc']);
  assert.deepEqual(nearest(582.62, 78.98, { ...twins, heads: [twins.heads[2], twins.heads[1], twins.heads[0]] }).map(([id]) => id), ['bb', 'aa', 'cc']);
  assert.equal(nearestHeads(person(585, 81.5), { ...LISTING, heads: LISTING.heads.slice(0, 3) }).length, 2);
});

void test('the rounded scales pick the unrounded SDs\' nearest heads except near ties, as the documentation counts', () => {
  const sd = values => { const mean = values.reduce((a, b) => a + b) / values.length; return Math.sqrt(values.reduce((a, x) => a + (x - mean) ** 2, 0) / (values.length - 1)); };
  const sdScales = { circumference_mm: sd(Object.values(TABLE).map(row => row[0])), cephalic_index: sd(Object.values(TABLE).map(row => row[1])) };
  assert.deepEqual([sdScales.circumference_mm.toFixed(2), sdScales.cephalic_index.toFixed(3)], ['16.73', '3.473']);
  const ids = p => nearestHeads(p, LISTING).map(({ head }) => head.head_id), sdIds = p => nearestHeads(p, { ...LISTING, scales: sdScales }).map(({ head }) => head.head_id);
  const differences = (from, count, ciFrom, ciCount) => {
    const tally = { inputs: 0, order: 0, set: 0, nearest: 0 };
    for (let i = 0; i < count; i++) for (let j = 0; j < ciCount; j++) {
      const p = person(from + i, ciFrom + j * 0.2), a = ids(p), b = sdIds(p);
      tally.inputs++;
      if (a.join() !== b.join()) tally.order++;
      if ([...a].sort().join() !== [...b].sort().join()) tally.set++;
      if (a[0] !== b[0]) tally.nearest++;
    }
    return tally;
  };
  // The sliders' grid (500–635 mm by 1 mm, CI 70–89 by 0.2) and the typical adult box (530–610 mm, CI 74–86).
  assert.deepEqual(differences(500, 136, 70, 96), { inputs: 13056, order: 290, set: 111, nearest: 77 });
  assert.deepEqual(differences(530, 81, 74, 61), { inputs: 4941, order: 92, set: 39, nearest: 23 });
  assert.deepEqual([ids(person(532, 78)), sdIds(person(532, 78))], [['ixi230', 'ixi231', 'ixi017'], ['ixi230', 'ixi231', 'ixi002']]);
  // The documentation says so, and no longer that the two rank alike.
  const metrics = fs.readFileSync(path.join(root, '../docs/model-and-metrics.md'), 'utf8');
  const plan = fs.readFileSync(path.join(root, '../docs/design/0005-k-channel-workflow-plan.md'), 'utf8');
  for (const doc of [metrics, plan]) assert.doesNotMatch(doc, /ranks? (the heads )?exactly as the unrounded SDs/);
  assert.match(metrics, /13,056 inputs\) the set of three differs for 111 \(0\.85 %\), their order for 290 \(2\.2 %\)/);
});

void test('far is strictly beyond 2, and a score range takes only finite values', () => {
  assert.equal(FAR_DISTANCE, 2);
  assert.equal(isFar(2), false);
  assert.ok(nextUp(2) > 2);
  assert.equal(isFar(nextUp(2)), true);
  assert.deepEqual(scoreRange([0.7, null, 0.6, undefined, NaN, Infinity, 0.75]), { min: 0.6, max: 0.75, n: 3 });
  assert.equal(scoreRange([null, NaN, undefined]), null);
  assert.equal(scoreRange([]), null);
});

void test('the service listing is read only in its own schema and definition, with positive scales', async () => {
  assert.equal(LISTING.heads.length, 12);
  assert.equal(LISTING.heads.find(h => h.head_id === 'ixi016').measurements, null);
  for (const broken of [{ ...RAW, schema: 'eeglayoutlab-head-measurements/2' }, { ...RAW, definition: 'other/1' }, { ...RAW, heads: {} },
    { ...RAW, scales: { circumference_mm: 0, cephalic_index: 3.5 } }, { ...RAW, scales: undefined }, { ...RAW, heads: [{ dataset: 'IXI' }] }, null])
    assert.equal(headMeasurementListing(broken), null, JSON.stringify(broken)?.slice(0, 80));
  // A head whose measurements are not four positive numbers counts as unmeasured.
  const partial = headMeasurementListing({ ...RAW, heads: [{ ...RAW.heads[1], measurements: { circumference_mm: 559 } }] });
  assert.equal(partial.heads[0].measurements, null);
  const original = globalThis.fetch;
  try {
    const answers = [RAW, { ...RAW, definition: 'other/1' }];
    const urls = [];
    globalThis.fetch = async (url) => { urls.push(typeof url === 'string' ? url : url.url); return new Response(JSON.stringify(answers.shift()), { headers: { 'X-EEG-API-Version': '1' } }); };
    assert.deepEqual(await readHeadMeasurements(), LISTING);
    await assert.rejects(readHeadMeasurements(), { message: '头模测量无法读取' });
    assert.deepEqual(urls, ['/api/design-evaluation/head-measurements', '/api/design-evaluation/head-measurements']);
  } finally { globalThis.fetch = original; }
});

void test('a head evaluation is the coordinate page\'s request with head_id after the seed, and the page restores none', () => {
  const named = k8({ electrode_names: K8_NAMES });
  for (const [design, spacing] of [[k8(), 4], [named, 4], [k8(), 6]]) {
    const ernie = headEvaluationBody(design, null, spacing);
    const page = designSubmission(design, 'evaluate', 6, 42, undefined, undefined, false, undefined, spacing);
    assert.deepEqual(ernie, page);
    assert.equal(JSON.stringify(ernie), JSON.stringify(page));
    const onHead = headEvaluationBody(design, 'ixi035', spacing);
    const request = onHead.schema ? onHead.request : onHead;
    assert.deepEqual(Object.keys(request), ['action', 'design', 'radius_mm', 'seed', 'head_id', ...(spacing === 6 ? ['min_spacing_mm'] : [])]);
    assert.equal(request.head_id, 'ixi035');
    assert.equal(request.action, 'evaluate');
    assert.deepEqual(request.design, (page.schema ? page.request : page).design);
    if (design.electrode_names) {
      assert.equal(onHead.schema, 'design-submission/1');
      assert.deepEqual(onHead.electrode_names, K8_NAMES);
      assert.deepEqual(Object.keys(onHead), Object.keys(page));
    } else assert.equal(onHead.schema, undefined);
  }
  assert.equal(restorableCoordinateRequest({ action: 'evaluate', design: {}, radius_mm: 6, seed: 42, head_id: 'ixi035' }), false);
  assert.equal(restorableCoordinateRequest({ action: 'evaluate', design: {}, radius_mm: 6, seed: 42 }), true);
  assert.equal(restorableCoordinateRequest({ action: 'perturb', design: {}, radius_mm: 6, seed: 42 }), true);
  assert.equal(restorableCoordinateRequest({ region_count: 2 }), false);
  // The coordinate page's restore of a running job goes through that rule.
  const controller = fs.readFileSync(path.join(root, 'features/decision/use-decision-controller.ts'), 'utf8');
  assert.match(controller, /if \(!restorableCoordinateRequest\(request\)\) return;/);
});

void test('the Ernie row is scored on Ernie\'s cross-head package, so a run compares like with like and every job names a head', () => {
  assert.equal(referenceHead(LISTING).head_id, 'ernie_xh');
  const nearest = nearestHeads(person(585, 81.5), LISTING);
  const targets = runTargets(nearest, referenceHead(LISTING));
  assert.deepEqual(targets, [{ row: 'ixi035', headId: 'ixi035' }, { row: 'ixi012', headId: 'ixi012' }, { row: 'ixi020', headId: 'ixi020' },
    { row: ERNIE_ROW, headId: 'ernie_xh' }]);
  for (const [design, spacing] of [[k8(), 4], [k8({ electrode_names: K8_NAMES }), 4], [k8(), 6]]) for (const { headId } of targets) {
    const body = headEvaluationBody(design, headId, spacing), request = body.schema ? body.request : body;
    assert.equal(request.head_id, headId);
    // The coordinate page takes none of them back as its own Ernie evaluation after a reload.
    assert.equal(restorableCoordinateRequest(request), false, headId);
  }
  // No measured head of Ernie's subject: the Ernie row is not scored, and the run submits the nearest heads only.
  const without = { ...LISTING, heads: LISTING.heads.filter(h => h.head_id !== 'ernie_xh') };
  const unmeasured = { ...LISTING, heads: LISTING.heads.map(h => h.head_id === 'ernie_xh' ? { ...h, measurements: null } : h) };
  const unknown = { ...LISTING, heads: LISTING.heads.map(h => h.head_id === 'ernie_xh' ? { ...h, same_subject_as_ernie: null } : h) };
  for (const listing of [without, unmeasured, unknown]) assert.equal(referenceHead(listing), null);
  assert.deepEqual(runTargets(nearest, null).map(({ headId }) => headId), ['ixi035', 'ixi012', 'ixi020']);
  // The panel submits the targets' heads, never the production request without head_id.
  const panel = fs.readFileSync(path.join(root, 'features/personalize/nearest-heads-panel.tsx'), 'utf8');
  assert.match(panel, /const targets = runTargets\(nearest, reference\);/);
  assert.match(panel, /for \(const \{ row, headId \} of targets\)/);
  assert.match(panel, /submitTask<\{ job: DesignJob \}>\('design-evaluation', headEvaluationBody\(design, headId, spacing\)/);
  for (const locale of ['zh-CN', 'en']) {
    const html = render(NearestHeadsView, view({}), locale), visible = text(html);
    assert.match(text(rowOf(html, ERNIE_ROW)), /ernie_xh/);
    assert.match(html, /data-nearest-heads-reference="ernie_xh"/);
    assert.ok(visible.includes(locale === 'en'
      ? "The Ernie row is scored on ernie_xh, Ernie packaged under the cross-head protocol: it samples sources as the other head rows do"
      : 'Ernie行在ernie_xh上评分，即按跨头协议打包的Ernie'), locale);
    const bare = render(NearestHeadsView, view({ listing: { phase: 'ready', listing: without } }), locale);
    assert.equal(attribute(rowOf(bare, ERNIE_ROW), 'data-status'), 'unscored');
    assert.match(bare, /data-nearest-heads-reference=""/);
    assert.ok(text(bare).includes(locale === 'en' ? 'so the Ernie row is not scored' : 'Ernie行不评分'), locale);
    // A run without a reference leaves the Ernie row unscored even with a state under its key.
    const unscored = render(NearestHeadsView, view({ run: { ...runFor(person(585, 81.5), { [ERNIE_ROW]: { kind: 'job', job: done(0.75, 0.25, 0.4) } }), reference: null } }), locale);
    assert.equal(attribute(rowOf(unscored, ERNIE_ROW), 'data-status'), 'unscored');
    assert.doesNotMatch(text(rowOf(unscored, ERNIE_ROW)), /75\.0000%/);
    if (locale === 'en') for (const page of [html, bare, unscored]) assert.doesNotMatch(text(page), CHINESE);
  }
});

void test('the geometric fit scales against Ernie\'s measured equator, which moves the hardware sizing numbers', () => {
  const preset = SUBJECT_HEAD_PRESETS.find(p => p.id === 'ernie_reference');
  assert.equal(preset.circumferenceMm, 600.7);
  assert.equal(preset.cephalicIndex, 74.7);
  assert.equal(preset.vertexHeightMm, Number(ERNIE_CRANIAL_FRAME.vertexHeightMm.toFixed(1)));
  assert.match(preset.label, /60\.1 cm · CI 74\.7/);
  assert.equal(translateText(preset.label, 'en'), 'Ernie template head (circumference 60.1 cm · CI 74.7)');
  const regions64 = golden.names.map((_, i) => i % 4);
  assert.ok(morphLayoutToSubject(golden.xyz_mm, regions64, preset).maxShiftMm < 0.05);
  // The former preset (the fiducial ellipse, 565.3 mm and CI 77.6) is now a smaller head than Ernie.
  const former = { id: 'x', label: 'x', circumferenceMm: 565.3, cephalicIndex: 77.6, vertexHeightMm: preset.vertexHeightMm };
  assert.ok(morphLayoutToSubject(golden.xyz_mm, regions64, former).meanShiftMm > 3);
  // Hardware sizing shares the fit: the 16-channel example's strokes of the slice 13 design (A4).
  const names16 = ['Fp1', 'Fpz', 'Fp2', 'AF7', 'AF3', 'AF4', 'AF8', 'Fz', 'FT7', 'T7', 'TP7', 'P7', 'FT8', 'T8', 'TP8', 'P8'];
  const sixteen = analyzeHardwareSizing(capPoints(names16), names16.map((_, i) => (i < 8 ? 0 : i < 12 ? 1 : 2))).summary;
  assert.deepEqual([sixteen.maxRadialStrokeMm, sixteen.meanRadialStrokeMm, sixteen.maxTangentialDriftMm, sixteen.maxCephalicDriftMm].map(v => v.toFixed(2)),
    ['6.46', '5.12', '3.66', '6.81']);
  assert.deepEqual(sixteen.mountCounts, { rigid_pod: 0, spring_plunger: 16, slotted_rail: 0 });
  const cap = analyzeHardwareSizing(golden.xyz_mm, regions64).summary;
  assert.deepEqual([cap.meanRadialStrokeMm, cap.maxCephalicDriftMm].map(v => v.toFixed(2)), ['4.49', '6.86']);
});

void test('the photo solve puts the crown on the fit\'s reference, so photos of Ernie\'s proportions scale the crown as the length', () => {
  const F = ERNIE_CRANIAL_FRAME;
  assert.equal(PHOTO_NASION_INION_PER_FIT_LENGTH, F.lengthMm / ERNIE_FIT_REFERENCE.lengthMm);
  assert.equal(PHOTO_NASION_INION_PER_FIT_LENGTH.toFixed(4), '0.9271');
  // Ideal photos, 0.002 normalized units per millimetre: tragus to tragus and nasion to inion across, the crown up.
  const k = 0.002;
  const photos = (width, length, height) => ({
    front: { leftTragus: [0.5 - k * width / 2, 0.7], rightTragus: [0.5 + k * width / 2, 0.7], vertexTop: [0.5, 0.7 - k * height] },
    side: { nasion: [0.5 - k * length / 2, 0.7], inion: [0.5 + k * length / 2, 0.7], tragus: [0.5, 0.7], vertexTop: [0.5, 0.7 - k * height] },
  });
  const regions64 = golden.names.map((_, i) => i % 4);
  // Photos with Ernie's equator CI and crown proportion and Ernie's tape value give Ernie back.
  const equator = photos(F.lengthMm * ERNIE_HEAD_MEASUREMENTS.cephalicIndex / 100, F.lengthMm, F.vertexHeightMm);
  const profile = calibrateFromPhotoLandmarks(equator.front, equator.side, 600.7);
  assert.deepEqual([profile.cephalicIndex, profile.vertexHeightMm], [74.7, 130.5]);
  assert.ok(morphLayoutToSubject(golden.xyz_mm, regions64, profile).maxShiftMm < 0.05);
  // Ernie's fiducial photos solve to the photo CI (77.6, decision P); the crown still scales as the length at any tape.
  const fiducial = photos(F.breadthMm, F.lengthMm, F.vertexHeightMm);
  for (const tape of [540, 565.3, 600.7, 640]) {
    const fitted = calibrateFromPhotoLandmarks(fiducial.front, fiducial.side, tape);
    assert.equal(fitted.cephalicIndex, 77.6);
    const { sy, sz } = morphLayoutToSubject(golden.xyz_mm, regions64, fitted).scaleFactors;
    assert.ok(Math.abs(sz - sy) < 1e-3, `${tape}: sy ${sy}, sz ${sz}`);
  }
  const ernieTape = morphLayoutToSubject(golden.xyz_mm, regions64, calibrateFromPhotoLandmarks(fiducial.front, fiducial.side, 600.7));
  assert.deepEqual(Object.values(ernieTape.scaleFactors).map(v => v.toFixed(3)), ['1.023', '0.985', '0.985']);
  assert.equal(ernieTape.maxShiftMm.toFixed(2), '2.12');
  // On those proportions a crown below 104 mm is refused for tapes under about 486 mm, as before the slice (485.4 mm);
  // the tape field accepts 480–650 mm.
  assert.throws(() => calibrateFromPhotoLandmarks(fiducial.front, fiducial.side, 485), /颅顶高度 .* 超出成人范围 104–152 mm/);
  assert.ok(calibrateFromPhotoLandmarks(fiducial.front, fiducial.side, 487).vertexHeightMm >= 104);
  assert.equal(calibrateFromPhotoLandmarks(fiducial.front, fiducial.side, 524).vertexHeightMm, 112.1);
});

// --- The panel ------------------------------------------------------------------------------------------------------

const job = (status, message, extra = {}) => ({ id: status + '-job', status, message, progress: status === 'completed' ? 1 : 0.2, result: null, ...extra });
const done = (field, sensitivity, localization) => job('completed', '设计评价已完成', { result: { nominal: { field_relative: field, sensitivity_tail: sensitivity, localization_relative: localization } } });
const REFUSAL = '布局映射到头模 ixi231 后，有电极距该头模头皮 12.3 mm，超过10 mm；该布局在此头模上不评价。';
const runFor = (p, states) => ({ id: 1, personKey: JSON.stringify(p), designKey: '{}', person: p, spacing: 4, heads: nearestHeads(p, LISTING), ernie: ERNIE,
  reference: 'ernie_xh', states });
const view = (props) => ({ listing: { phase: 'ready', listing: LISTING }, person: person(585, 81.5), photoMode: false, spacing: 4, problem: null,
  run: null, stale: false, running: false, canRun: true, ...props });

void test('before a run the panel lists the subject, the nearest heads with their distances and Ernie for reference', () => {
  for (const locale of ['zh-CN', 'en']) {
    const html = render(NearestHeadsView, view({}), locale), visible = text(html);
    assert.match(html, /data-nearest-heads-panel/);
    assert.deepEqual([...html.matchAll(/data-nearest-head-row="([^"]+)"/g)].map(m => m[1]), ['subject', 'ixi035', 'ixi012', 'ixi020', ERNIE_ROW]);
    assert.equal(Number(attribute(rowOf(html, 'ixi035'), 'data-distance')).toFixed(2), '0.73');
    assert.equal(attribute(rowOf(html, 'ixi020'), 'data-far'), 'false');
    assert.equal(attribute(rowOf(html, 'ixi035'), 'data-status'), 'pending');
    assert.match(rowOf(html, 'subject'), /58\.5 cm[\s\S]*81\.5/);
    assert.match(rowOf(html, 'ixi035'), /58\.3 cm[\s\S]*79\.0[\s\S]*0\.73/);
    // Ernie: its own measurements and its distance from the subject (2.15), never a candidate and never marked far.
    assert.match(rowOf(html, ERNIE_ROW), /60\.1 cm[\s\S]*74\.7[\s\S]*2\.15/);
    assert.doesNotMatch(html, /data-nearest-heads-range|data-nearest-heads-far-note|data-nearest-heads-stale|data-nearest-heads-photo-note/);
    assert.equal(runDisabled(html), false);
    if (locale === 'en') {
      assert.doesNotMatch(visible, CHINESE, visible.match(/.{0,30}[㐀-鿿　-〿＀-￯].{0,30}/)?.[0]);
      for (const phrase of ['Scores on the nearest heads', 'The 3 head models closest to the subject', 'ΔC/17 mm', 'ΔCI/3.5', 'Evaluate on the nearest heads',
        'minimum spacing 4 mm', 'Ernie (design head, reference)', 'Subject', 'Circumference', 'Distance', 'ernie_xh is the same subject as Ernie'])
        assert.ok(visible.includes(phrase), phrase);
    } else for (const phrase of ['相近头模评分', '在相近头模上评价', 'ernie_xh与Ernie是同一被试，不作为相近头模。', '最小间距4 mm'])
      assert.ok(visible.includes(phrase), phrase);
  }
});

void test('after a run each head shows its queue position, progress, refusal or scores, and two completed heads a range', () => {
  const p = person(585, 81.5);
  const states = {
    ixi035: { kind: 'job', job: job('queued', '准备本地坐标评价', { queue_position: 3 }) },
    ixi012: { kind: 'job', job: job('running', '核对8点坐标与前向模型') },
    ixi020: { kind: 'job', job: job('failed', REFUSAL) },
    [ERNIE_ROW]: { kind: 'job', job: done(0.750607, 0.2578, 0.4083) },
  };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(NearestHeadsView, view({ run: runFor(p, states), running: true, canRun: false }), locale), visible = text(html);
    assert.deepEqual(['ixi035', 'ixi012', 'ixi020', ERNIE_ROW].map(id => attribute(rowOf(html, id), 'data-status')), ['queued', 'running', 'failed', 'completed']);
    assert.equal(runDisabled(html), true);
    assert.doesNotMatch(html, /data-nearest-heads-range/);
    assert.match(text(rowOf(html, ERNIE_ROW)), /75\.0607%[\s\S]*25\.7800%[\s\S]*40\.8300%/);
    if (locale === 'en') {
      assert.doesNotMatch(visible, CHINESE, visible.match(/.{0,30}[㐀-鿿　-〿＀-￯].{0,30}/)?.[0]);
      assert.ok(text(rowOf(html, 'ixi035')).includes('2 waiting tasks ahead'));
      assert.ok(text(rowOf(html, 'ixi012')).includes('Checking the 8-point coordinates and forward model'));
      assert.ok(text(rowOf(html, 'ixi020')).includes("an electrode lies 12.3 mm from that head model's scalp"));
      assert.ok(visible.includes('Computing…'));
    } else {
      assert.ok(text(rowOf(html, 'ixi020')).includes(REFUSAL));
      assert.ok(text(rowOf(html, 'ixi035')).includes('前方等待任务：2项'));
    }
  }
  // Two heads done: the range over them, not Ernie; a submit error is shown on its own row.
  const finished = { ...states, ixi035: { kind: 'job', job: done(0.71, 0.24, 0.38) }, ixi012: { kind: 'job', job: done(0.69, 0.25, 0.36) },
    ixi020: { kind: 'error', message: '计算未启动' } };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(NearestHeadsView, view({ run: runFor(p, finished) }), locale);
    const range = html.match(/<tr[^>]*data-nearest-heads-range[^>]*>[\s\S]*?<\/tr>/)?.[0];
    assert.ok(range, locale);
    assert.ok(text(range).includes(locale === 'en' ? 'Range (2 heads)' : '范围（2个头模）'), text(range));
    assert.match(text(range), /69\.0000% – 71\.0000%[\s\S]*24\.0000% – 25\.0000%[\s\S]*36\.0000% – 38\.0000%/);
    assert.equal(attribute(rowOf(html, 'ixi020'), 'data-status'), 'error');
    assert.ok(text(rowOf(html, 'ixi020')).includes(locale === 'en' ? 'Calculation not started' : '计算未启动'));
    if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
  }
});

void test('far heads, a changed subject and photo mode each add their note in both languages', () => {
  for (const locale of ['zh-CN', 'en']) {
    const far = render(NearestHeadsView, view({ person: person(500, 70) }), locale);
    assert.deepEqual(['ixi230', 'ixi231', 'ixi017'].map(id => attribute(rowOf(far, id), 'data-far')), ['true', 'true', 'true']);
    assert.match(far, /data-nearest-heads-far-note/);
    assert.ok(text(far).includes(locale === 'en' ? 'Heads marked "far" lie more than 2 from the subject' : '标“较远”的头模与受试者的距离超过2'));
    assert.ok(text(rowOf(far, 'ixi230')).includes(locale === 'en' ? 'far' : '较远'));
    // The subject moved after the run: the old heads and subject stay, with the note, and the button is offered again.
    const p = person(585, 81.5);
    const stale = render(NearestHeadsView, view({ person: person(600, 75), run: runFor(p, { ixi035: { kind: 'job', job: done(0.7, 0.2, 0.3) } }), stale: true }), locale);
    assert.match(stale, /data-nearest-heads-stale/);
    assert.ok(text(stale).includes(locale === 'en' ? "The subject's head or the layout has changed" : '受试者头型或布局已改变'));
    assert.deepEqual([...stale.matchAll(/data-nearest-head-row="([^"]+)"/g)].map(m => m[1]), ['subject', 'ixi035', 'ixi012', 'ixi020', ERNIE_ROW]);
    assert.match(rowOf(stale, 'subject'), /58\.5 cm/);
    assert.equal(runDisabled(stale), false);
    // Photo mode before the solve: no subject yet, the photo-CI note and the reason the button waits.
    const photo = render(NearestHeadsView, view({ person: null, photoMode: true, canRun: false }), locale);
    assert.match(photo, /data-nearest-heads-photo-note/);
    assert.deepEqual([...photo.matchAll(/data-nearest-head-row="([^"]+)"/g)].map(m => m[1]), ['subject', ERNIE_ROW]);
    assert.ok(text(photo).includes(locale === 'en' ? 'Solve the photo landmarks first.' : '请先完成照片标志点解算。'));
    assert.ok(text(photo).includes(locale === 'en' ? 'differs from the equator one by −4.6 to +2.9' : '相差−4.6至+2.9'));
    if (locale === 'en') for (const html of [far, stale, photo]) assert.doesNotMatch(text(html), CHINESE);
  }
});

void test('loading, an unreadable listing, no heads and an invalid source are explained in both languages', () => {
  const noHeads = { phase: 'ready', listing: { ...LISTING, heads: LISTING.heads.filter(h => h.head_id === 'ernie_xh' || h.head_id === 'ixi016') } };
  for (const locale of ['zh-CN', 'en']) {
    const states = [
      { props: { listing: { phase: 'loading' }, canRun: false }, phrase: locale === 'en' ? 'Reading the head measurements…' : '正在读取头模测量…' },
      { props: { listing: { phase: 'error' }, canRun: false }, phrase: locale === 'en' ? 'The head measurements could not be read' : '头模测量无法读取' },
      { props: { listing: noHeads, canRun: false },
        phrase: locale === 'en' ? 'install the head models with eeglayoutlab data install --examples first' : 'eeglayoutlab data install --examples' },
      { props: { problem: '该布局不能提交为坐标评价（例如跨区自适应配额的64点布局），因此不能在其他头模上评分。', canRun: false },
        phrase: locale === 'en' ? 'This layout cannot be submitted as a coordinate evaluation' : '因此不能在其他头模上评分' },
      { props: { problem: '坐标导入的电极间距设置无效，请先在上方修正。', spacing: null, canRun: false },
        phrase: locale === 'en' ? 'minimum spacing — mm' : '最小间距— mm' },
    ];
    for (const { props, phrase } of states) {
      const html = render(NearestHeadsView, view(props), locale);
      assert.ok(text(html).includes(phrase), locale + ': ' + phrase);
      assert.equal(runDisabled(html), true, phrase);
      if (locale === 'en') assert.doesNotMatch(text(html), CHINESE, phrase);
    }
  }
});

void test('the personalizer says geometric fit, hands the panel the imported layout with the page\'s spacing, and keeps English free of Chinese', () => {
  const imported = k8({ electrode_names: K8_NAMES });
  for (const locale of ['zh-CN', 'en']) {
    const plain = render(HeadPhotoPersonalizer, { importedDesign: null }, locale);
    assert.match(plain, /data-head-photo-personalizer/);
    assert.match(plain, /data-nearest-heads-panel/);
    assert.ok(text(plain).includes(locale === 'en' ? 'Geometric fit of a layout to a subject\'s head' : '按受试者头型对布局做几何拟合'));
    assert.ok(text(plain).includes(locale === 'en' ? 'This is not an MRI-based anatomical registration' : '这不是基于MRI的个体解剖配准'));
    assert.doesNotMatch(text(plain), /三维解剖配准|3D Cranial Morphing/);
    const invalid = render(HeadPhotoPersonalizer, { importedDesign: imported, importedSpacing: null }, locale);
    assert.ok(text(invalid).includes(locale === 'en' ? 'The spacing settings of the coordinate import are invalid' : '坐标导入的电极间距设置无效'));
    const six = render(HeadPhotoPersonalizer, { importedDesign: imported, importedSpacing: 6 }, locale);
    assert.ok(text(six).includes(locale === 'en' ? 'minimum spacing 6 mm' : '最小间距6 mm'));
    if (locale === 'en') for (const html of [plain, invalid, six]) {
      const leaked = text(html).match(/.{0,30}[㐀-鿿　-〿＀-￯].{0,30}/g);
      assert.equal(leaked, null, JSON.stringify(leaked));
    }
  }
});
