/**
 * Plan 0005 slice 9 (decision K8) on the interface: the electrode diameter plus edge gap gives the minimum spacing
 * (0.01 to 12 mm); a request carries `min_spacing_mm` only when it is not 4 mm; the design
 * page shows each region's capacity before a run and does not run a request the capacity refuses; the coordinate page
 * takes a typed spacing for imported coordinates and a saved layout's own spacing otherwise; the editor keeps its
 * parent's spacing; and records, labels and notes name a spacing other than 4 mm, in both languages. Every 4 mm text and
 * request stays as it was.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import { randomUUID } from 'node:crypto';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { CONDUCTIVITY_SCENARIOS, ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, noiseModelId, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import * as decision from '../lib/design-decision.ts';
import * as spacing from '../lib/spacing.ts';
import { ERNIE_MNI_MAPPING } from '../lib/ernie-mni.ts';
import { localize, translateText } from '../lib/i18n/core.ts';
import { localizedRecordTitle } from '../lib/i18n/records.ts';
import { capacityRefusal, capacityState, designHeadField, inCatalogOrder, parseSeedParam, requestKey, requestSeedIndex, seedField, SEED_INDICES, headField, parseHeadParam, jobDeadlineReached } from '../lib/local-compute.ts';
import { draftError, editorSpacingMm } from '../lib/electrode-editor.ts';
import { evaluationLabels } from '../lib/layout-page.ts';
import { activeTaskLink } from '../lib/records-catalog.ts';
import { exactScenarioPreset } from '../lib/scenario-presets.ts';
import { comparisonLink, parseAR, REGION_COUNTS } from '../lib/lab-workflow.ts';
import { MASK_NAMES, recordTitle, safeReturnHref } from '../lib/ui-language.ts';
import { DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots } from '../lib/placement-options.ts';
import { apiFetch } from '../client/task-client.ts';
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from '../lib/showcase-display-copy.ts';
import { canCompareRecord } from '../lib/workspace-navigation.ts';
import { createStudyInput, readStudyHandoff, readStudyHandoffSpacing, saveStudyHandoff, studyDesign } from '../features/robustness/robustness-draft.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';

const { designSubmission, scientificDesign, validateDesign } = decision;
const { fieldsForSpacing, parseSpacingParam, presetFieldsLabel, spacingField, spacingFromFields, SPACING_PRESETS } = spacing;
const root = path.resolve(import.meta.dirname, '..');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;

// Eight 10-05 cap positions: at least 12 mm apart. A 64-point grid at 6 mm: closer than 8 mm.
const LABELS = ['Fp1', 'Fp2', 'C3', 'C4', 'P3', 'P4', 'O1', 'O2'];
const cap = new Map(ERNIE_MNI_MAPPING.labels.positions_mm.map(([label, ...point]) => [label, point]));
const eight = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Eight-channel fixture',
  xyz_mm: LABELS.map(label => cap.get(label).map(value => value + 0.75)), region_indices: [0, 0, 1, 1, 2, 2, 3, 3] };
const sixtyFour = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Sixty-four fixture',
  xyz_mm: Array.from({ length: 64 }, (_, index) => [(index % 8) * 6, Math.floor(index / 8) * 6, 80]), region_indices: Array.from({ length: 64 }, (_, index) => Number(index >= 32)) };
const metrics = { field_relative: .9, field_absolute: .8, reference_field_absolute: .9, sensitivity_tail: .9, median_mm: 10, p90_mm: 20, localization_relative: .9, reference_median_mm: 9, reference_p90_mm: 18 };
const resultFor = design => ({ forward_mode: 'direct_fem', evaluated_xyz_mm: design.xyz_mm, nominal: metrics, projection_max_mm: 0.5, trials: [] });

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
const entities = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'" };
const text = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, '').replaceAll('简体中文', '')
  .replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');
const source = file => fs.readFileSync(path.join(root, file), 'utf8');

void test('electrode diameter plus edge gap gives its exact sum up to 12 mm', () => {
  const choose = (diameter, gap) => spacingFromFields({ diameter, gap });
  // Both fields empty: the default 4 mm, with no sum.
  assert.deepEqual(choose('', ''), { ok: true, spacing: 4, sum: null });
  assert.deepEqual(choose(' ', ''), { ok: true, spacing: 4, sum: null });
  for (const [diameter, gap, sum, expected] of [
    ['3', '0.8', 3.8, 3.8], ['3.84', '0.01', 3.85, 3.85], ['4', '', 4, 4], ['4', '0.5', 4.5, 4.5],
    ['5', '1', 6, 6], ['6', '2', 8, 8], ['6.5', '1', 7.5, 7.5], ['8', '2', 10, 10], ['8.5', '2', 10.5, 10.5],
    ['10', '2', 12, 12], ['', '12', 12, 12], ['0', '0', 0, 4], ['.5', '0', 0.5, 0.5], ['', '0.01', 0.01, 0.01],
  ]) assert.deepEqual(choose(diameter, gap), { ok: true, spacing: expected, sum }, `${diameter} + ${gap}`);
  // Above 12 mm: refused, saying the sum.
  for (const [diameter, gap, sum] of [['10', '2.5', 12.5], ['12', '0.5', 12.5], ['12', '12', 24]]) {
    const choice = choose(diameter, gap);
    assert.equal(choice.ok, false);
    assert.equal(choice.message, `直径与间隙之和为${sum} mm，超过12 mm；最小电极间距最多支持12 mm。`);
  }
  for (const [diameter, gap] of [['-1', '2'], ['6.301', '2'], ['13', '0'], ['abc', '1'], ['1e1', '0'], ['6', '0.251'], ['Infinity', '']])
    assert.deepEqual(choose(diameter, gap), { ok: false, message: spacing.SPACING_FIELD_MESSAGE }, `${diameter} + ${gap}`);
  for (const locale of ['en']) {
    assert.equal(translateText(choose('10', '2.5').message, locale), 'Diameter plus gap is 12.5 mm, more than 12 mm; the minimum electrode spacing supports at most 12 mm.');
    assert.doesNotMatch(translateText(spacing.SPACING_FIELD_MESSAGE, locale), CHINESE);
  }
});

void test('the presets are example values for dry electrodes, and a spacing reopens with its own fields', () => {
  assert.deepEqual(SPACING_PRESETS.map(preset => [preset.spacing, preset.fields]), [
    [4, { diameter: '', gap: '' }], [8, { diameter: '6', gap: '2' }], [10, { diameter: '8', gap: '2' }], [12, { diameter: '10', gap: '2' }]]);
  // Slice 9 review: a preset is labelled by the spacing it gives, never by an electrode size its diameter is not
  // ('干电极 8 mm' filled in a 6 mm diameter); its diameter and gap are its second line.
  assert.deepEqual(SPACING_PRESETS.map(preset => preset.label), ['默认 4 mm', '间距 8 mm', '间距 10 mm', '间距 12 mm']);
  for (const preset of SPACING_PRESETS.slice(1)) {
    assert.equal(preset.label, `间距 ${preset.spacing} mm`);
    assert.equal(translateText(preset.label, 'en'), `Spacing ${preset.spacing} mm`);
    assert.equal(translateText(presetFieldsLabel(preset.fields), 'en'), `Diameter ${preset.fields.diameter} + gap 2 mm`);
  }
  for (const preset of SPACING_PRESETS) assert.equal(spacingFromFields(preset.fields).spacing, preset.spacing, preset.label);
  for (const value of [...spacing.SPACINGS_MM, 0.01, 3.8, 3.85, 4.5]) assert.equal(spacingFromFields(fieldsForSpacing(value)).spacing, value, String(value));
  assert.deepEqual(fieldsForSpacing(4), { diameter: '', gap: '' });
  // The URL names a spacing other than 4 mm; anything else is invalid (null).
  assert.equal(parseSpacingParam(null), 4);
  for (const value of [0.01, 3.8, 3.85, 4.5, 6, 7, 8, 10, 12]) assert.equal(parseSpacingParam(String(value)), value);
  assert.equal(parseSpacingParam('8.0'), 8);
  for (const value of ['4', '3.851', '', 'x', '16', 'Infinity']) assert.equal(parseSpacingParam(value), null, value);
  assert.equal(translateText(spacing.SPACING_PRESET_NOTE, 'en'), 'Example values; change them to match your electrodes.');
  // A running search at a wider spacing reopens with it; a 4 mm link is unchanged.
  const task = request => ({ kind: 'local-compute', status: 'running', request });
  const base = { region_count: 2, radius_mm: 35, mode: 'whole_surface' };
  assert.equal(activeTaskLink(task(base)), '/design?ar=90&draft=1&r=2&radius=35&mode=whole_surface');
  assert.equal(activeTaskLink(task({ ...base, min_spacing_mm: 8 })), '/design?ar=90&draft=1&r=2&radius=35&mode=whole_surface&spacing=8');
  assert.equal(activeTaskLink(task({ ...base, min_spacing_mm: 3.85 })), '/design?ar=90&draft=1&r=2&radius=35&mode=whole_surface&spacing=3.85');
});

void test('a request at 4 mm carries no spacing member and keeps its bytes; any other spacing is its last member', () => {
  assert.deepEqual(spacingField(4), {}); assert.deepEqual(spacingField(10), { min_spacing_mm: 10 });
  // Radius search: the lookup and submission body.
  const prior = { region_gain: [1.5, 1, 1, 1, 1, 1, 1], rho: 0.3, length_mm: 20 };
  const search = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AR', 'AL'], data_prior: prior, allocation_mode: 'adaptive', objective_mode: 'composite', electrode_count: 32 };
  assert.equal(requestKey(search), JSON.stringify({ region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], data_prior: prior, allocation_mode: 'adaptive', objective_mode: 'composite', electrode_count: 32 }));
  assert.deepEqual(Object.keys(JSON.parse(requestKey({ ...search, min_spacing_mm: 8 }))).at(-1), 'min_spacing_mm');
  assert.equal(requestKey({ ...search, min_spacing_mm: 8 }), requestKey(search).slice(0, -1) + ',"min_spacing_mm":8}');
  assert.equal(requestKey({ ...search, min_spacing_mm: 4 }), requestKey(search));
  const joint = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], objective_mode: 'field', min_spacing_mm: 3.85 };
  const heads = ['personal-0123456789ab', 'ernie_xh', 'ixi002'];
  assert.equal(requestKey({ ...joint, ...designHeadField(heads) }), requestKey({ ...joint, design_head_ids: heads }));
  assert.equal(requestKey({ ...joint, design_head_ids: heads }), requestKey({ ...joint, design_head_ids: heads.slice().reverse() }));
  assert.deepEqual(JSON.parse(requestKey({ ...joint, design_head_ids: heads })), {
    ...joint, design_head_ids: ['ernie_xh', 'ixi002', 'personal-0123456789ab'],
  });
  assert.throws(() => designHeadField(['ixi002', 'ixi002']));
  // Coordinate evaluation: after the data prior, absent at 4 mm.
  // An 8-point design goes with its names (design-submission/1); its request is the evaluation's.
  const design = validateDesign({ ...eight, electrode_names: LABELS });
  const plain = designSubmission(design, 'evaluate', 6, 42, undefined, undefined, true, prior);
  assert.equal(plain.schema, 'design-submission/1');
  assert.equal(JSON.stringify(designSubmission(design, 'evaluate', 6, 42, undefined, undefined, true, prior, 4)), JSON.stringify(plain));
  assert.equal('min_spacing_mm' in plain.request, false);
  const wide = designSubmission(design, 'evaluate', 6, 42, undefined, undefined, true, prior, 8);
  assert.deepEqual(Object.keys(wide.request).at(-1), 'min_spacing_mm'); assert.equal(wide.request.min_spacing_mm, 8);
  assert.deepEqual({ ...wide.request, min_spacing_mm: undefined }, { ...plain.request, min_spacing_mm: undefined });
  const offset = designSubmission(validateDesign(sixtyFour), 'perturb', 6, 42, undefined, undefined, false, undefined, 12);
  assert.deepEqual(offset, { action: 'perturb', design: scientificDesign(validateDesign(sixtyFour)), radius_mm: 6, seed: 42, min_spacing_mm: 12 });
  // A saved evaluation reopens with its spacing; one outside the choices is refused.
  const record = { id: 'r'.repeat(64), layout: { xyzMm: design.xyz_mm } };
  const bundleFor = request => ({ schema: 'eeg-reproducibility-bundle/1', record_id: record.id, reproduction: { request }, original_record: { result: { ...resultFor(design), request } } });
  const request = { action: 'evaluate', design: scientificDesign(design), radius_mm: 6, seed: 42 };
  assert.equal(decision.restoreDesignEvaluation(bundleFor(request), record).spacing, 4);
  // A bundle as 1.0 writes it (phase 4, slice 14) reopens the same; a version never written does not.
  assert.equal(decision.restoreDesignEvaluation({ ...bundleFor(request), schema: 'eeg-reproducibility-bundle/2' }, record).spacing, 4);
  assert.throws(() => decision.restoreDesignEvaluation({ ...bundleFor(request), schema: 'eeg-reproducibility-bundle/3' }, record), /原始输入不匹配/);
  assert.equal(decision.restoreDesignEvaluation(bundleFor({ ...request, min_spacing_mm: 10 }), record).spacing, 10);
  assert.equal(decision.restoreDesignEvaluation(bundleFor({ ...request, min_spacing_mm: 3.85 }), record).spacing, 3.85);
  for (const value of [4, 3.851, '8']) assert.throws(() => decision.restoreDesignEvaluation(bundleFor({ ...request, min_spacing_mm: value }), record), /评价条件/, String(value));
  // Robustness study: after the conductivity scenario, absent at 4 mm; the coordinate hand-off carries it likewise.
  const rows = [{ seed: '42', radius: '6' }, { seed: '43', radius: '6' }];
  const study = createStudyInput(design, 'noise_seeds', rows, 'Spacing study', '', undefined, 'skull_x2');
  assert.equal(JSON.stringify(createStudyInput(design, 'noise_seeds', rows, 'Spacing study', '', undefined, 'skull_x2', 4)), JSON.stringify(study));
  const wideStudy = createStudyInput(design, 'noise_seeds', rows, 'Spacing study', '', undefined, 'skull_x2', 8);
  assert.deepEqual(Object.keys(wideStudy).slice(-2), ['conductivity_scenario', 'min_spacing_mm']); assert.equal(wideStudy.min_spacing_mm, 8);
  const storage = () => { const values = new Map(); return { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), values }; };
  const plainStore = storage(); saveStudyHandoff(plainStore, design);
  assert.equal([...plainStore.values.values()][0], JSON.stringify({ schema: 'eeg-robustness-coordinate-draft/1', design: studyDesign(design) }));
  assert.equal(readStudyHandoffSpacing(plainStore), 4);
  const wideStore = storage(); saveStudyHandoff(wideStore, design, 10);
  assert.deepEqual(readStudyHandoff(wideStore), readStudyHandoff(plainStore)); assert.equal(readStudyHandoffSpacing(wideStore), 10);
  assert.equal(readStudyHandoffSpacing(storage()), 4); assert.equal(readStudyHandoffSpacing({ getItem: () => '{' }), 4);
});

// --- The design page ------------------------------------------------------------------------------------------------

async function designController(t, search) {
  const history = [];
  const apiJson = async url => {
    if (url === '/data/experiment_protocol_v2.json') return { anatomical_preset_matrix: { 2: [{ masks: ['PL', 'PR'] }] } };
    throw new Error('Unexpected controller request: ' + url);
  };
  const harness = await createHookHarness({
    filename: new URL('../features/design/use-design-controller.ts', import.meta.url), exportName: 'useDesignController',
    imports: {
      requestKey, inCatalogOrder, parseSeedParam, requestSeedIndex, seedField, SEED_INDICES, headField, parseHeadParam, jobDeadlineReached, exactScenarioPreset, ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, normalizeDataPrior, presetIdFor: noiseModelId, comparisonLink, parseAR, REGION_COUNTS, MASK_NAMES, DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots,
      apiJson, readLibraryRecord: async () => { throw new Error('Unexpected record read'); }, saveRecordLabel: async () => { throw new Error('Unexpected record label'); }, ...spacing,
    },
    globals: { window: { location: { search }, matchMedia: () => ({ matches: false }), history: { replaceState: (_state, _title, href) => history.push(href) } } },
  });
  t.after(() => harness.dispose());
  await harness.waitFor(state => state.ready || state.error);
  return { harness, history };
}

void test('the design page takes the spacing after the electrode total, keeps it in its address and leaves a 4 mm request as it was', async t => {
  const draft = '?draft=1&r=2&radius=35&mode=whole_surface&electrodes=32';
  const { harness } = await designController(t, draft);
  const plain = { region_count: 2, radius_mm: 35, mode: 'whole_surface', electrode_count: 32 };
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify(plain));
  assert.equal(harness.current.spacing, 4); assert.doesNotMatch(harness.current.here, /spacing=/);
  // A dry-electrode preset: 6 + 2 mm, the last member of the request and a parameter of the address.
  await harness.act(state => state.selectSpacingFields({ diameter: '6', gap: '2' }));
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify({ ...plain, min_spacing_mm: 8 }));
  assert.match(harness.current.here, /[?&]spacing=8(&|$)/);
  // Above 12 mm there is no request to run.
  await harness.act(state => state.selectSpacingFields({ diameter: '10', gap: '2.5' }));
  assert.equal(harness.current.request, null); assert.equal(harness.current.spacing, null); assert.equal(harness.current.spacingChoice.ok, false);
  // Back to empty fields: the 4 mm request, byte for byte.
  await harness.act(state => state.selectSpacingFields({ diameter: '', gap: '' }));
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify(plain));
  // A draft address restores the preset's fields; a spacing outside the choices is an invalid draft.
  const { harness: reopened } = await designController(t, draft + '&spacing=10');
  assert.deepEqual(reopened.current.spacingFields, { diameter: '8', gap: '2' }); assert.equal(reopened.current.request.min_spacing_mm, 10);
  const { harness: decimal } = await designController(t, draft + '&spacing=3.85');
  assert.equal(decimal.current.request.min_spacing_mm, 3.85);
  const { harness: invalid } = await designController(t, draft + '&spacing=3.851');
  assert.equal(invalid.current.error, '草稿最小电极间距无效'); assert.equal(invalid.current.ready, false);
  assert.equal(translateText('草稿最小电极间距无效', 'en'), 'Draft minimum electrode spacing is invalid');
});

const capacityAnswer = (verdict, extra = {}) => ({ spacing_mm: 8, radius_mm: 35, available: true, verdict, message: verdict === 'refused' ? REGION_REFUSAL : null,
  regions: [{ site: 'AL', required: 16, lower: 12, upper: 14 }, { site: 'AR', required: 16, lower: 16, upper: 20 }], total: { required: 32, lower: 28, upper: 34 }, ...extra });
const REGION_REFUSAL = '最小间距8 mm、半径35 mm时，AL区最多容纳14个电极（容量上界），本次需要16个。请增大半径、减少电极总数或减小间距。';

void test('the capacity answer is shown per region before a run; a refused request is not run, and a 4 mm request asks nothing', async t => {
  // The answer's shape; anything else (no table, 4 mm, a malformed answer) shows the unavailable note.
  assert.deepEqual(capacityState(capacityAnswer('regions_fit')), { phase: 'ready', answer: capacityAnswer('regions_fit') });
  // 'fits' is no verdict (slice 9 review: the table bounds each region alone, so nothing it says promises a layout).
  for (const answer of [null, { ...capacityAnswer('regions_fit'), available: false, verdict: null, regions: [], total: null }, capacityAnswer('maybe'), capacityAnswer('fits'),
    capacityAnswer('refused', { message: null }), capacityAnswer('regions_fit', { regions: [{ site: 'AL', required: 1.5, lower: 1, upper: 2 }] }), capacityAnswer('regions_fit', { regions: [] })])
    assert.deepEqual(capacityState(answer), { phase: 'unavailable' }, JSON.stringify(answer));
  assert.equal(capacityRefusal(capacityState(capacityAnswer('refused'))), REGION_REFUSAL);
  for (const state of [capacityState(capacityAnswer('regions_fit')), capacityState(capacityAnswer('uncertain')), { phase: 'idle' }, { phase: 'checking' }, { phase: 'unavailable' }, { phase: 'error', message: 'x' }])
    assert.equal(capacityRefusal(state), null);
  // The notice, in both languages.
  const { CAPACITY_FOOTNOTE, CAPACITY_VERDICT, CapacityNotice, capacityRegionLine, capacityTotalLine } = loadUI('features/design/capacity-notice.tsx');
  assert.deepEqual(Object.keys(CAPACITY_VERDICT), ['regions_fit', 'uncertain']);
  assert.match(CAPACITY_VERDICT.regions_fit, /^每个区域单独都能容纳所需电极.*但这不保证整个布局可以构造/);
  assert.match(translateText(CAPACITY_VERDICT.regions_fit, 'en'), /^Each region alone has room .* but that does not guarantee the whole layout/);
  assert.match(translateText(CAPACITY_FOOTNOTE, 'en'), /in a single region \(lower bound\)/);
  assert.equal(capacityRegionLine({ site: 'whole_surface', required: null, lower: 30, upper: null }, 1), '区域2 · 全头候选区 · 可构造 ≥30 · 上界 ≥64');
  assert.equal(capacityTotalLine({ required: 32, lower: 28, upper: 34 }), '合计 · 需要32个 · 可构造 ≥28 · 上界 34');
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    assert.equal(render(CapacityNotice, { capacity: { phase: 'idle' } }, locale), '');
    for (const verdict of ['regions_fit', 'uncertain', 'refused']) {
      const html = render(CapacityNotice, { capacity: capacityState(capacityAnswer(verdict)) }, locale), visible = text(html);
      assert.match(html, new RegExp(`data-capacity="${verdict}"`));
      // No verdict is shown as a success; only a refusal is certain.
      assert.doesNotMatch(html, /text-success/, verdict);
      if (verdict !== 'refused') assert.ok(visible.includes(tr(CAPACITY_VERDICT[verdict])), `${locale} ${verdict}`);
      assert.ok(visible.includes(tr(CAPACITY_FOOTNOTE)), locale);
      assert.doesNotMatch(visible, /此请求可以构造|this request can be constructed/, verdict);
      assert.equal([...html.matchAll(/data-capacity-region="/g)].length, 2);
      assert.ok(visible.includes(tr(`区域1 · ${MASK_NAMES.AL} · 需要16个 · 可构造 ≥12 · 上界 14`)), locale);
      assert.ok(visible.includes(tr('合计 · 需要32个 · 可构造 ≥28 · 上界 34')), locale);
      assert.ok(visible.includes(tr('最小间距8 mm、半径35 mm下的各区容量')), locale);
      assert.equal(visible.includes(tr(REGION_REFUSAL)), verdict === 'refused', `${locale} ${verdict}`);
      if (locale === 'en') assert.doesNotMatch(visible, CHINESE, verdict);
    }
    for (const [phase, note] of [['unavailable', '当前模型数据没有对应的容量表，无法预先检查容量。'], ['checking', '正在检查各区容量…']]) {
      const visible = text(render(CapacityNotice, { capacity: { phase } }, locale));
      assert.ok(visible.includes(tr(note)), `${locale} ${phase}`);
      if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
    }
  }
  assert.equal(translateText(REGION_REFUSAL, 'en'),
    'At 8 mm minimum spacing and a 35 mm radius, region AL holds at most 14 electrodes (capacity upper bound); this request needs 16. Increase the radius, lower the electrode count or reduce the spacing.');
  for (const message of ['最小间距10 mm、半径20 mm时，每个区域最多容纳9个电极（容量上界），本次需要32个。请增大半径、减少电极总数或减小间距。',
    '最小间距12 mm、半径25 mm时，各区合计最多容纳40个电极（容量上界），本次需要64个。请增大半径、减少电极总数或减小间距。', '最小电极间距只支持4、6、8、10、12 mm'])
    assert.doesNotMatch(translateText(message, 'en'), CHINESE, message);
  // The check runs only at a spacing other than 4 mm, after the request settles, with the lookup's body.
  const asked = [], args = [{ region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AR', 'AL'], electrode_count: 32 }];
  const harness = await createHookHarness({ filename: new URL('../features/design/use-capacity.ts', import.meta.url), exportName: 'useCapacity', maxTimerMs: 1, args,
    imports: { requestKey, readCapacity: async request => { asked.push(requestKey(request)); return capacityState(capacityAnswer('refused')); } } });
  t.after(() => harness.dispose());
  await harness.flush();
  assert.deepEqual(harness.current, { phase: 'idle' }); assert.equal(asked.length, 0);
  args[0] = { ...args[0], min_spacing_mm: 8 };
  const rendered = harness.rerender();
  assert.deepEqual(harness.current, { phase: 'checking' });
  await rendered;
  await harness.waitFor(state => state.phase === 'ready');
  assert.deepEqual(asked, [requestKey({ region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 32, min_spacing_mm: 8 })]);
  assert.equal(capacityRefusal(harness.current), REGION_REFUSAL);
  // The page hands the refusal to the run panel, which neither submits nor enables its button for it.
  const workspace = source('features/design/design-workspace.tsx'), panel = source('components/local-compute-panel.tsx');
  assert.match(workspace, /const capacity = useCapacity\(editing \? request : null\);/);
  assert.match(workspace, /<LocalComputePanel [^>]*blocked=\{capacityRefusal\(capacity\)\}/);
  assert.match(panel, /const refused = !!blocked && !result;/);
  assert.match(panel, /if \(!health \|\| connection !== 'ready' \|\| submitting \|\| busy \|\| unsupported \|\| refused \|\| !timeLimitValid\) return;/);
  assert.match(panel, /disabled=\{busy \|\| submitting \|\| !!unsupported \|\| refused \|\| !timeLimitValid\}/);
});

void test('the spacing control shows the presets, the two fields and the spacing they give, in both languages', () => {
  const { SpacingControl, spacingResultText } = loadUI('components/spacing-control.tsx');
  assert.equal(spacingResultText(spacingFromFields({ diameter: '', gap: '' })), '最小电极间距：4 mm（默认）');
  assert.equal(spacingResultText(spacingFromFields({ diameter: '6.5', gap: '1' })), '最小电极间距：7.5 mm');
  assert.equal(spacingResultText(spacingFromFields({ diameter: '6', gap: '2' })), '最小电极间距：8 mm');
  assert.equal(spacingResultText(spacingFromFields({ diameter: '12', gap: '1' })), null);
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    for (const [diameter, gap, expected] of [['', '', '4'], ['6', '2', '8'], ['3.35', '.5', '3.85'], ['11', '2', 'invalid']]) {
      const fields = { diameter, gap }, choice = spacingFromFields(fields), html = render(SpacingControl, { fields, choice, onChange() {} }, locale), visible = text(html);
      assert.ok(html.includes(`data-spacing="${expected}"`), expected);
      assert.deepEqual([...html.matchAll(/data-spacing-preset="(\d+)"/g)].map(match => Number(match[1])), [4, 8, 10, 12]);
      // The preset that matches the fields is pressed.
      const pressed = [...html.matchAll(/aria-pressed="true"[^>]*data-spacing-preset="(\d+)"/g)].map(match => Number(match[1]));
      assert.deepEqual(pressed, expected === '4' ? [4] : expected === '8' ? [8] : [], JSON.stringify(fields));
      for (const label of ['电极直径与最小间距', '电极直径 (mm)', '边缘间隙 (mm)', '默认 4 mm', '间距 8 mm', '间距 10 mm', '间距 12 mm', '直径6 + 间隙2 mm', '直径10 + 间隙2 mm', spacing.SPACING_PRESET_NOTE])
        assert.ok(visible.includes(tr(label)), `${locale} ${label}`);
      if (choice.ok) assert.ok(visible.includes(tr(spacingResultText(choice))), locale);
      else { assert.match(html, /role="alert"/); assert.ok(visible.includes(tr(choice.message))); }
      assert.doesNotMatch(visible, /干电极|Dry electrode/, locale);
      if (locale === 'en') assert.doesNotMatch(visible, CHINESE, JSON.stringify(fields));
    }
  }
});

// --- Records and labels ---------------------------------------------------------------------------------------------

const cacheRecord = (extra = {}) => ({ id: 'c'.repeat(64), dataset_id: 'cache', status: 'completed', label: '2区 · 全头候选区 · 半径≤35 mm', region_count: 2, radius_cap_mm: 35,
  mode: 'whole_surface', spacing_mm: 4, request: { region_count: 2, radius_mm: 35, mode: 'whole_surface', electrode_count: 32, ...extra } });
const designRecord = spacingMm => ({ id: 'd'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', label: 'Eight-channel fixture', region_count: 4, mode: 'design_evaluation', spacing_mm: spacingMm });

void test('records name a spacing other than 4 mm after their electrode count or at the end, in both languages; 4 mm titles are unchanged', () => {
  const plain = cacheRecord(), wide = { ...cacheRecord({ min_spacing_mm: 8 }), spacing_mm: 8 };
  assert.equal(recordTitle(wide), recordTitle(plain) + ' · 最小间距8 mm');
  assert.equal(localizedRecordTitle(wide, 'zh-CN'), localizedRecordTitle(plain, 'zh-CN') + ' · 最小间距8 mm');
  assert.equal(localizedRecordTitle(wide, 'en'), localizedRecordTitle(plain, 'en') + ' · Minimum spacing 8 mm');
  assert.doesNotMatch(localizedRecordTitle(wide, 'en'), CHINESE);
  // A noise suffix stays before the electrode count and the spacing.
  const noisy = { ...wide, request: { ...wide.request, noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } } };
  assert.match(recordTitle(noisy), / · 空间相关噪声 [^·]+ · [^·]+ · 最小间距8 mm$/);
  assert.deepEqual(evaluationLabels(wide), [...evaluationLabels(plain).slice(0, 2), '最小间距8 mm', ...evaluationLabels(plain).slice(2)]);
  // A coordinate evaluation names its spacing last; at 4 mm nothing.
  assert.equal(localizedRecordTitle(designRecord(10), 'zh-CN'), localizedRecordTitle(designRecord(4), 'zh-CN') + ' · 最小间距10 mm');
  assert.equal(localizedRecordTitle(designRecord(10), 'en'), localizedRecordTitle(designRecord(4), 'en') + ' · Minimum spacing 10 mm');
  assert.deepEqual(evaluationLabels(designRecord(10)), [...evaluationLabels(designRecord(4)), '最小间距10 mm']);
  // An area record's stored spacing belongs to its own protocol: never named.
  const area = { id: 'a'.repeat(64), dataset_id: 'strict_area', status: 'completed', label: 'x', region_count: 2, mode: 'whole_surface', area_cap_cm2: 60, spacing_mm: 6 };
  assert.equal(spacing.layoutSpacingMm(area), 4); assert.equal(spacing.recordSpacingLabel(area), '');
  assert.equal(spacing.layoutSpacingMm(wide), 8); assert.equal(spacing.layoutSpacingMm(designRecord(12)), 12);
  assert.equal(spacing.layoutSpacingMm(designRecord(3.85)), 3.85); assert.equal(spacing.layoutSpacingMm(designRecord(3.851)), 4);
  assert.equal(localizedRecordTitle(designRecord(3.85), 'en'), localizedRecordTitle(designRecord(4), 'en') + ' · Minimum spacing 3.85 mm');
  // The design page's limits: the 4 mm text word for word, the spacing named otherwise.
  const { designLimitsText } = loadUI('features/design/design-workspace.tsx');
  const limits = '支持8–64导（默认48导） · 最小电极直线间距4 mm · 单Ernie头模 · 标准64导名义SNR＝20 dB。各布局使用相同物理噪声尺度。算法在有限候选网格内搜索，位置范围按模型坐标近似定义。';
  assert.equal(designLimitsText(4), limits); assert.equal(designLimitsText(null), limits);
  assert.equal(designLimitsText(12), limits.replace('间距4 mm', '间距12 mm'));
  assert.equal(translateText(designLimitsText(4), 'en'), translateText(limits, 'en'));
  assert.match(translateText(designLimitsText(12), 'en'), /^Supports 8–64 channels \(default 48\) · minimum straight-line electrode spacing of 12 mm · /);
  // The comparison table adds a spacing row only when a layout is not at 4 mm.
  const panel = source('features/decision/comparison-records-panel.tsx');
  assert.match(panel, /\.\.\.\(shown\.some\(\(r\) => layoutSpacingMm\(r\) !== 4\)\s*\? \[\['最小电极间距', \(r: SavedRecord\) => `\$\{layoutSpacingMm\(r\)\} mm`\] as const\]\s*: \[\]\)/);
  // The run panel names a search's spacing.
  assert.equal(translateText('本次搜索的最小电极间距为10 mm。', 'en'), 'This search uses a minimum electrode spacing of 10 mm.');
});

// --- The coordinate page --------------------------------------------------------------------------------------------

async function decisionController(t, { search = '', stored = new Map(), records = [] } = {}) {
  const writes = [], location = { search };
  const globals = {
    window: { location, history: { replaceState(_state, _unused, href) { location.search = new URL(href, 'http://localhost').search; } } },
    sessionStorage: { getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value) },
    fetch: async url => {
      const { pathname } = new URL(url, 'http://localhost'), [, id] = /\/library\/([0-9a-f]{64})$/.exec(pathname) ?? [];
      return { ok: true, status: 200, json: async () => pathname === '/api/local-compute/library' ? { schema: 'local-data-library/1', records }
        : pathname.endsWith('/health') ? { active_job: null } : { record: records.find(record => record.id === id) } };
    },
  };
  const imports = { ...decision, readRecordLabels: async () => ({}), withRecordLabel: record => record, CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, normalizeDataPrior,
    canCompareRecord, safeReturnHref, isShowcaseDisplayCopy, verifyShowcaseDisplayCopy, useLanguage: () => ({ tx: value => value, locale: 'en' }), apiFetch,
    followTask: async () => {}, isTaskRunning: job => ['queued', 'running'].includes(job?.status), cancelTask: async () => { throw new Error('Unexpected cancellation'); },
    submitTask: async (_kind, body) => {
      writes.push(body);
      const request = body.request ?? body;
      return { job: { id: randomUUID(), key: 'e'.repeat(64), status: 'completed', message: '设计评价已完成并保存', progress: 1, result: resultFor(request.design) } };
    } };
  const harness = await createHookHarness({ filename: new URL('../features/decision/use-decision-controller.ts', import.meta.url), exportName: 'useDecisionController', imports, globals, args: ['coordinates'] });
  t.after(() => harness.dispose());
  await harness.waitFor(value => value.loaded);
  return { harness, writes, stored };
}

void test('the coordinate page submits the typed spacing last, refuses points closer than it before submitting and keeps it in its draft', async t => {
  const { harness, writes, stored } = await decisionController(t);
  await harness.act(value => value.setImported(validateDesign(sixtyFour)));
  assert.equal(harness.current.spacing, 4); assert.equal(harness.current.spacingProblem, '');
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[0], { action: 'evaluate', design: scientificDesign(validateDesign(sixtyFour)), radius_mm: 6, seed: 42 });
  const draft = () => JSON.parse(stored.get('eeg-coordinate-tab-draft'));
  assert.equal('spacing_fields' in draft(), false);
  // A 6 mm grid at 8 mm: refused here, nothing submitted.
  await harness.act(value => value.setSpacingFields({ diameter: '6', gap: '2' }));
  assert.equal(harness.current.spacing, 8);
  assert.equal(harness.current.spacingProblem, '最小直线点距需达到8 mm；请修改坐标后计算。');
  assert.equal(harness.current.result, null, 'a result for another spacing is not shown');
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.equal(writes.length, 1);
  assert.deepEqual(draft().spacing_fields, { diameter: '6', gap: '2' });
  // At 6 mm the grid passes, and the request ends with the spacing.
  await harness.act(value => value.setSpacingFields({ diameter: '5', gap: '1' }));
  assert.equal(harness.current.spacingProblem, '');
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.equal(writes.length, 2); assert.deepEqual(Object.keys(writes[1]).at(-1), 'min_spacing_mm'); assert.equal(writes[1].min_spacing_mm, 6);
  assert.ok(harness.current.result);
  // Invalid fields: no spacing, nothing submitted.
  await harness.act(value => value.setSpacingFields({ diameter: '12', gap: '1' }));
  assert.equal(harness.current.spacing, null);
  await harness.act(value => value.runEvaluation('perturb'));
  assert.equal(writes.length, 2);
  // The draft reopens with its fields.
  await harness.act(value => value.setSpacingFields({ diameter: '8', gap: '2' }));
  const { harness: reopened } = await decisionController(t, { search: '?resume=1', stored: new Map(stored) });
  await reopened.waitFor(value => value.imported);
  assert.deepEqual(reopened.current.spacingFields, { diameter: '8', gap: '2' }); assert.equal(reopened.current.spacing, 10);
});

void test('a saved layout is evaluated and offset-tested at its own spacing, shown read-only', async t => {
  const id = 'b'.repeat(64);
  const record = { id, dataset_id: 'cache', status: 'completed', label: 'x', region_count: 4, mode: 'whole_surface', radius_cap_mm: 40, spacing_mm: 10, compatible: true,
    request: { region_count: 4, radius_mm: 40, mode: 'whole_surface', electrode_count: 8, min_spacing_mm: 10 },
    layout: { xyzMm: eight.xyz_mm, regionIndices: eight.region_indices, referenceXyzMm: [] } };
  const { harness, writes } = await decisionController(t, { search: `?a=${id}`, records: [record] });
  await harness.waitFor(value => value.design);
  assert.equal(harness.current.testTarget, 'a'); assert.equal(harness.current.spacing, 10); assert.equal(harness.current.spacingProblem, '');
  await harness.act(value => value.runEvaluation('perturb'));
  assert.equal(writes.length, 1); assert.equal(writes[0].request.action, 'perturb'); assert.equal(writes[0].request.min_spacing_mm, 10);
  assert.deepEqual(Object.keys(writes[0].request).at(-1), 'min_spacing_mm');
  // The section: the typed fields for imported coordinates, the saved layout's spacing as a note otherwise.
  const { PositionEvaluationSection } = loadUI('features/decision/position-evaluation-section.tsx');
  const design = validateDesign({ ...eight, electrode_names: LABELS });
  const props = (locale, extra) => ({ tx: value => localize(value, locale), locale, mode: 'coordinates', ids: ['', ''], shown: [], thresholds: decision.jointDecisionThresholds(90),
    testTarget: 'import', setTestTarget() {}, draftNotice: '', importError: '', setImported() {}, setImportError() {}, design, radius: 6, setRadius() {}, seed: 42, setSeed() {},
    noiseModelId: 'iid', setNoiseModelId() {}, scenarioId: '', setScenarioId() {}, robustness: false, setRobustness() {}, dataPrior: null, dataPriorSource: '', setDataPrior() {},
    action: 'evaluate', showEvaluated: true, setShowEvaluated() {}, here: '/coordinates?ar=90', job: null, computeError: '', requestIdentity: 'same', jobIdentity: 'same',
    result: null, resultQualification: null, computing: false, connection: 'connected', reconnect() {}, runEvaluation() {}, cancel() {}, preview: undefined,
    savedEvaluation: false, simulationReady: false, ...extra });
  const typed = fields => ({ spacingFields: fields, setSpacingFields() {}, spacingChoice: spacingFromFields(fields), spacing: spacingFromFields(fields).spacing ?? null });
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const disabled = (html, label) => new RegExp(`<button[^>]*disabled=""[^>]*>${tr(label)}</button>`).test(html);
    // At 4 mm: the control, no spacing in the loaded line, nothing blocked.
    let html = render(PositionEvaluationSection, props(locale, typed({ diameter: '', gap: '' })), locale);
    assert.match(html, /data-spacing-control/); assert.doesNotMatch(html, /data-evaluation-spacing|data-layout-spacing|data-spacing-problem/);
    assert.equal(disabled(html, '评价当前坐标'), false);
    // At 10 mm: the loaded line names it.
    html = render(PositionEvaluationSection, props(locale, typed({ diameter: '8', gap: '2' })), locale);
    assert.ok(text(html).includes(tr('最小间距10 mm')), locale); assert.match(html, /data-evaluation-spacing/);
    if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
    // Points closer than the spacing: the refusal, and no run.
    html = render(PositionEvaluationSection, props(locale, { ...typed({ diameter: '10', gap: '2' }), spacingProblem: spacing.spacingRefusal(12) }), locale);
    assert.match(html, /data-spacing-problem/); assert.ok(text(html).includes(tr('最小直线点距需达到12 mm；请修改坐标后计算。')), locale);
    assert.equal(disabled(html, '评价当前坐标'), true);
    // Invalid fields: no run.
    html = render(PositionEvaluationSection, props(locale, { ...typed({ diameter: '12', gap: '1' }), spacing: null }), locale);
    assert.equal(disabled(html, '评价当前坐标'), true);
    // A saved layout on the comparison page: its spacing read-only, the offset note, no control.
    html = render(PositionEvaluationSection, props(locale, { mode: 'compare', testTarget: 'a', spacing: 10 }), locale);
    const visible = text(html);
    assert.doesNotMatch(html, /data-spacing-control/);
    assert.ok(visible.includes(tr('按所选布局的最小电极间距10 mm检查点距。')), locale);
    assert.ok(visible.includes(tr('偏移后的点距按最小间距10 mm检查。')), locale);
    assert.equal(disabled(html, '运行4次网格偏移'), false);
    if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
    // At 4 mm the comparison page is as before.
    html = render(PositionEvaluationSection, props(locale, { mode: 'compare', testTarget: 'a' }), locale);
    assert.doesNotMatch(html, /data-layout-spacing|data-offset-spacing|data-evaluation-spacing/);
    // The study hand-off waits for valid fields.
    const { CoordinateStudyLink } = loadUI('features/robustness/coordinate-study-link.tsx');
    assert.match(render(CoordinateStudyLink, { design, spacing: null }, locale), /<button[^>]*disabled=""/);
    assert.doesNotMatch(render(CoordinateStudyLink, { design, spacing: 10 }, locale), /disabled=""/);
  }
  assert.match(source('features/layout/layout-workspace.tsx'), /<CoordinateStudyLink design=\{design\} spacing=\{layoutSpacingMm\(record\)\} \/>/);
});

// --- The editor -----------------------------------------------------------------------------------------------------

void test("the editor keeps its parent's own minimum spacing and names it", () => {
  // Two regions of three candidates on a line 5 mm apart; the parent uses candidates 0 and 3.
  const point = index => [index * 5, 0, 80];
  const domain = minSpacing => ({
    parent: { id: 'p'.repeat(64), dataset_id: 'cache', status: 'completed', request: { region_count: 2, radius_mm: 35, mode: 'whole_surface', electrode_count: 8, ...(minSpacing ? { min_spacing_mm: minSpacing } : {}) },
      layout: { xyzMm: [point(0), point(9)], regionIndices: [0, 1] } },
    original_indices: [0, 9],
    regions: [{ bank_indices: [0, 1, 2], xyz_mm: [point(0), point(1), point(2)] }, { bank_indices: [9, 10, 11], xyz_mm: [point(9), point(10), point(11)] }],
  });
  const slots = (a, b) => [{ bank_index: a, enabled: true }, { bank_index: b, enabled: true }];
  assert.equal(editorSpacingMm(domain()), 4); assert.equal(editorSpacingMm(domain(8)), 8); assert.equal(editorSpacingMm(null), 4);
  // Candidates 2 and 9 are 35 mm apart: valid at any spacing.
  assert.equal(draftError(slots(2, 9), domain()), null); assert.equal(draftError(slots(2, 9), domain(12)), null);
  // With candidate 9 at x = 15 mm: 5 mm from candidate 2, 10 mm from candidate 1. A parent at 4 mm allows both, one at
  // 8 mm refuses the first, one at 12 mm the second, and one at 10 mm keeps the second.
  const close = { ...domain(), regions: [{ bank_indices: [0, 1, 2], xyz_mm: [point(0), point(1), point(2)] }, { bank_indices: [9, 10, 11], xyz_mm: [point(3), point(9), point(10)] }] };
  const closeAt = minSpacing => ({ ...close, parent: domain(minSpacing).parent });
  assert.equal(draftError(slots(2, 9), closeAt()), null); assert.equal(draftError(slots(1, 9), closeAt()), null);
  assert.equal(draftError(slots(2, 9), closeAt(8)), 'spacing'); assert.equal(draftError(slots(1, 9), closeAt(8)), null);
  assert.equal(draftError(slots(1, 9), closeAt(12)), 'spacing'); assert.equal(draftError(slots(1, 9), closeAt(10)), null);
  // The messages: the 4 mm text word for word, the parent's spacing otherwise, in both languages.
  const controller = source('features/electrodes/use-electrodes-controller.ts'), sidebar = source('features/electrodes/electrode-slot-sidebar.tsx');
  assert.match(controller, /const spacingFailure = \(spacing: number\) => `操作未应用：启用电极之间需至少\$\{spacing\} mm间距。`;/);
  assert.match(controller, /spacingMm: editorSpacingMm\(domain\),/);
  assert.match(sidebar, /tx\(`区内候选点吸附 · 最小点距\$\{editorSpacingMm\(domain\)\} mm · 移除不补点 · 原编号保持不变`\)/);
  assert.match(source('viewer/head-scene.ts'), />= \(editor!\.spacingMm \?\? 4\) - 1e-7/);
  assert.equal(translateText('操作未应用：启用电极之间需至少4 mm间距。', 'en'), 'Change not applied: active electrodes must remain at least 4 mm apart.');
  assert.equal(translateText('操作未应用：启用电极之间需至少8 mm间距。', 'en'), 'Change not applied: active electrodes must remain at least 8 mm apart.');
  assert.equal(translateText('区内候选点吸附 · 最小点距4 mm · 移除不补点 · 原编号保持不变', 'en'), 'Snap within original regions · 4 mm minimum spacing · No automatic replacement · Stable electrode IDs');
  assert.equal(translateText('区内候选点吸附 · 最小点距12 mm · 移除不补点 · 原编号保持不变', 'en'), 'Snap within original regions · 12 mm minimum spacing · No automatic replacement · Stable electrode IDs');
  assert.equal(translateText('Active electrodes must be distinct and at least 8 mm apart', 'en'), 'Active electrodes must be distinct and at least 8 mm apart');
});

void test('the service and worker messages at a wider spacing render in English, and the 4 mm ones keep their text', () => {
  for (const [zh, en] of [
    ['最小直线点距需达到4 mm', 'Minimum straight-line electrode spacing must be at least 4 mm'],
    ['最小直线点距需达到10 mm', 'Minimum straight-line electrode spacing must be at least 10 mm'],
    ['表面投影后的电极点距小于4 mm。', 'Electrode spacing after surface projection is less than 4 mm.'],
    ['表面投影后的电极点距小于8 mm。', 'Electrode spacing after surface projection is less than 8 mm.'],
    ['偏移后点距小于4 mm', 'Electrode spacing after displacement is less than 4 mm'],
    ['偏移后点距小于12 mm', 'Electrode spacing after displacement is less than 12 mm'],
    ['在当前候选网格、4mm间距和有限搜索预算内，未构造出满足严格区域约束的64点布局；这不是数学不可行证明。', 'No 64-point layout satisfying the strict region constraints was constructed on the current candidate grid with 4 mm spacing and a limited search budget. This is not a mathematical proof of infeasibility.'],
    ['在当前候选网格、4mm间距和有限搜索预算内，未构造出满足严格区域约束的16点布局；这不是数学不可行证明。', 'Within the current candidate grid, 4 mm spacing, and bounded search budget, no 16-electrode layout satisfying strict region constraints was constructed; this does not certify mathematical infeasibility.'],
    ['在当前候选网格、10mm间距和有限搜索预算内，未构造出满足严格区域约束的16点布局；这不是数学不可行证明。', 'Within the current candidate grid, 10 mm spacing, and bounded search budget, no 16-electrode layout satisfying strict region constraints was constructed; this does not certify mathematical infeasibility.'],
    ['布局映射到头模 ixi012 后最小电极间距为 2.50 mm，低于3 mm；该布局在此头模上不评价。', 'After mapping to head model ixi012, the minimum electrode spacing is 2.50 mm, below 3 mm; the layout is not evaluated on this head model.'],
    ['布局映射到头模 ixi012 后最小电极间距为 5.20 mm，低于6 mm；该布局在此头模上不评价。', 'After mapping to head model ixi012, the minimum electrode spacing is 5.20 mm, below 6 mm; the layout is not evaluated on this head model.'],
    ['最小电极间距只支持4、6、8、10、12 mm', 'Minimum electrode spacing supports only 4, 6, 8, 10 or 12 mm'],
  ]) assert.equal(translateText(zh, 'en'), en, zh);
});
