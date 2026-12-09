/**
 * Plan 0005 slice 11 (sweeps) on the interface: the design page builds a sweep's input from its own search (the axes
 * the visitor chooses, the shared settings of the form, no seed control), counts the combinations and refuses more than
 * 500, shows each run's capacity before it runs, follows a running sweep, offers the buttons its status allows, and
 * lists the results in a table that sorts and links but ranks nothing; in both languages, with the service's sweep
 * messages translated. The page's single search is unchanged.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, noiseModelId, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import * as spacing from '../lib/spacing.ts';
import * as sweeps from '../lib/sweeps.ts';
import * as client from '../client/sweeps.ts';
import { ApiError } from '../client/task-client.ts';
import { translateText } from '../lib/i18n/core.ts';
import { inCatalogOrder, parseSeedParam, requestKey, requestSeedIndex, seedField, SEED_INDICES, headField, parseHeadParam, jobDeadlineReached } from '../lib/local-compute.ts';
import { exactScenarioPreset, SCENARIO_PRIOR_PRESETS } from '../lib/scenario-presets.ts';
import { comparisonLink, parseAR, REGION_COUNTS } from '../lib/lab-workflow.ts';
import { MASK_NAMES } from '../lib/ui-language.ts';
import { DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots } from '../lib/placement-options.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';

const root = path.resolve(import.meta.dirname, '..');
const repository = path.resolve(root, '..');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;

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
const text = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ' ').replaceAll('简体中文', '')
  .replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');
const source = file => fs.readFileSync(path.join(root, file), 'utf8');
const python = file => fs.readFileSync(path.join(repository, file), 'utf8');
/** The string constants of a Python module: NAME = '...' (or "..."), one per line. */
const constants = file => Object.fromEntries([...python(file).matchAll(/^([A-Z][A-Z0-9_]*) = (['"])(.*)\2\s*$/gm)].map(match => [match[1], match[3]]));
const integers = file => Object.fromEntries([...python(file).matchAll(/^([A-Z][A-Z0-9_]*) = (\d+)\s*$/gm)].map(match => [match[1], Number(match[2])]));

// --- Fixtures -------------------------------------------------------------------------------------------------------

const SWEEP = '0b1c2d3e-4f50-4a61-8b72-93a4b5c6d7e8', OTHER = '0b1c2d3e-4f50-4a61-8b72-93a4b5c6d7e9';
const date = '2026-11-29T10:00:00Z';
const AL_AR = { mode: 'preset', region_count: 2, mask_codes: ['AL', 'AR'] };
const REFUSAL = '最小间距10 mm、半径30 mm时，AL区最多容纳20个电极（容量上界），本次需要24个。请增大半径、减少电极总数或减小间距。';
const capacity = (verdict, radius = 35, extra = {}) => ({ spacing_mm: 10, radius_mm: radius, available: true, verdict, message: verdict === 'refused' ? REFUSAL : null,
  regions: [{ site: 'AL', required: 4, lower: 19, upper: 29 }, { site: 'AR', required: 4, lower: 20, upper: 30 }], total: { required: 8, lower: 39, upper: 59 }, ...extra });
const unavailable = (spacing_mm = 4) => ({ spacing_mm, radius_mm: 35, available: false, verdict: null, message: null, regions: [], total: null });
const keyOf = index => index.toString(16).padStart(64, 'a');
const summary = (field, extra = {}) => ({ layout_id: 'f'.repeat(24), electrode_count: 8, field_relative: field, sensitivity_tail: 0.1911133062528914,
  localization_relative: 0.206796081550116, conditional_global: 0.19, median_mm: 20.12, p90_mm: 40.2, union_area_cm2: 50.123, common_graph_radius_mm: 35,
  minimum_chord_distance_mm: 17.44, elapsed_seconds: 1.19, ...extra });
const request = (k, radius) => ({ region_count: 2, radius_mm: radius, mode: 'preset', mask_codes: ['AL', 'AR'], ...(k === 64 ? {} : { electrode_count: k }), min_spacing_mm: 10 });
const run = (index, k, radius, status, extra = {}) => ({ index, axes: { electrode_count: k, radius_mm: radius, region_set: 0, data_prior: 0, seed_index: 0 },
  request: request(k, radius), key: keyOf(index), capacity: capacity('regions_fit', radius), status, message: null, receipt_id: null, cached: false,
  worker_reused: null, summary: null, submitted_at: null, finished_at: null, wall_seconds: null, ...extra });
// The live check's sweep: AL+AR at 10 mm, K 8, 16, 48 by 30 and 35 mm; K48 at 30 mm is refused, at 35 mm uncertain.
const sixRuns = () => [
  run(0, 8, 30, 'completed', { summary: summary(0.61), worker_reused: false, wall_seconds: 5.1 }),
  run(1, 8, 35, 'completed', { summary: summary(0.6286065249700595, { elapsed_seconds: 1.01 }), worker_reused: true, wall_seconds: 1.1 }),
  run(2, 16, 30, 'completed', { summary: summary(0.7, { electrode_count: 16, median_mm: null }), cached: true }),
  run(3, 16, 35, 'no_layout', { worker_reused: true, message: '本次预算未构造出完整布局' }),
  run(4, 48, 30, 'refused', { capacity: capacity('refused', 30), message: REFUSAL, key: keyOf(4) }),
  run(5, 48, 35, 'pending', { capacity: capacity('uncertain') }),
];
const countsOf = runs => ({ total: runs.length, ...Object.fromEntries(sweeps.SWEEP_RUN_STATUSES.map(status => [status, runs.filter(item => item.status === status).length])) });
const view = (status = 'running', extra = {}, runs = sixRuns()) => ({
  schema: 'eeglayoutlab-radius-sweep/1', id: SWEEP, title: '布局扫描', notes: '', status, created_at: date, updated_at: date, finished_at: null, revision: 1,
  input: { electrode_counts: [8, 16, 48], radii_mm: [30, 35], regions: [AL_AR], data_priors: [null], seed_indices: [0], min_spacing_mm: 10 },
  last_error: null, runs, counts: countsOf(runs), current: null, ...extra,
});
const entry = value => sweeps.sweepEntry(value);
const prior = SCENARIO_PRIOR_PRESETS[0].prior;

void test('a sweep input is built from the design page search: sorted axes, region sets in catalog order, the shared settings last, seeds 0–2 by default', () => {
  const seed = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], allocation_mode: 'adaptive', objective_mode: 'composite', electrode_count: 16, min_spacing_mm: 10 };
  const draft = sweeps.sweepDraftFrom(seed);
  assert.deepEqual(draft, { electrodeCounts: [16], radii: [35], regions: [AL_AR], priors: [null], seeds: 3, title: '', notes: '' });
  // The page's own seed index is no axis: a search at seed 2 seeds the same draft and shares nothing more (plan 0005 slice 12).
  assert.deepEqual(sweeps.sweepDraftFrom({ ...seed, seed_index: 2 }), draft);
  assert.deepEqual(sweeps.sweepShared({ ...seed, seed_index: 2 }), sweeps.sweepShared(seed));
  assert.deepEqual([...sweeps.SWEEP_SEED_CHOICES], [1, 3]); assert.equal(sweeps.DEFAULT_SWEEP_SEEDS, 3);
  assert.deepEqual(sweeps.sweepSeedIndices(3), [0, 1, 2]); assert.deepEqual(sweeps.sweepSeedIndices(1), [0]);
  // The shared settings are those of the page's search, in the canonical request's order; the axes are not among them.
  assert.equal(JSON.stringify(sweeps.sweepShared(seed)), '{"allocation_mode":"adaptive","objective_mode":"composite","min_spacing_mm":10}');
  assert.deepEqual(sweeps.sweepShared({ region_count: 1, radius_mm: 35, mode: 'whole_surface' }), {});
  const fieldShared = sweeps.sweepShared({ ...seed, objective_mode: 'field' });
  const fieldInput = sweeps.sweepInput(draft, fieldShared);
  assert.equal(sweeps.previewBody(fieldInput).objective_mode, 'field');
  assert.deepEqual(sweeps.sweepShareOf(fieldInput), fieldShared);
  assert.ok(sweeps.sharedLabels(fieldShared).includes('重建保留率优先'));
  // Chips toggle and stay sorted; the input sorts again.
  assert.deepEqual(sweeps.toggleValue([16], 8), [8, 16]); assert.deepEqual(sweeps.toggleValue([8, 16], 16), [8]);
  const axes = { ...draft, electrodeCounts: [48, 8, 16], radii: [35, 30], title: '  K sweep  ' };
  // Three seeds send seed_indices [0, 1, 2] after the priors and before the shared settings, as the service keeps them.
  assert.equal(JSON.stringify(sweeps.sweepInput(axes, sweeps.sweepShared(seed))),
    '{"title":"K sweep","electrode_counts":[8,16,48],"radii_mm":[30,35],"regions":[{"mode":"preset","region_count":2,"mask_codes":["AL","AR"]}],' +
    '"seed_indices":[0,1,2],"allocation_mode":"adaptive","objective_mode":"composite","min_spacing_mm":10}');
  // One seed (seed 0) leaves the member out: the input of slice 11, byte for byte.
  assert.equal(JSON.stringify(sweeps.sweepInput({ ...axes, seeds: 1 }, sweeps.sweepShared(seed))),
    '{"title":"K sweep","electrode_counts":[8,16,48],"radii_mm":[30,35],"regions":[{"mode":"preset","region_count":2,"mask_codes":["AL","AR"]}],' +
    '"allocation_mode":"adaptive","objective_mode":"composite","min_spacing_mm":10}');
  assert.deepEqual(Object.keys(sweeps.sweepInput({ ...draft, priors: [prior, null] }, {})), ['electrode_counts', 'radii_mm', 'regions', 'data_priors', 'seed_indices']);
  // Region sets in catalog order (decision K6): AR+AL is AL+AR, added once (live check 6); repeats kept; free modes by count.
  assert.deepEqual(sweeps.regionSetOf({ ...seed, mask_codes: ['AR', 'AL'] }), AL_AR);
  assert.equal(sweeps.regionSetKey({ mode: 'preset', mask_codes: ['AR', 'AL'] }), sweeps.regionSetKey(AL_AR));
  assert.deepEqual(sweeps.addRegionSet([AL_AR], { mode: 'preset', region_count: 2, mask_codes: ['AR', 'AL'] }), [AL_AR]);
  assert.deepEqual(sweeps.normalRegionSet({ mode: 'preset', mask_codes: ['PR', 'PL', 'PR'] }), { mode: 'preset', region_count: 3, mask_codes: ['PL', 'PR', 'PR'] });
  assert.deepEqual(sweeps.regionSetOf({ region_count: 3, radius_mm: 35, mode: 'whole_surface' }), { mode: 'whole_surface', region_count: 3 });
  assert.deepEqual(inCatalogOrder(sweeps.regionSetOf({ ...seed, mask_codes: ['FR', 'AL'] }).mask_codes), ['AL', 'FR']);
  let sets = [AL_AR];
  for (let i = 0; i < 40; i++) sets = sweeps.addRegionSet(sets, { mode: i % 2 ? 'whole_surface' : 'low_hair', region_count: REGION_COUNTS[i % 5] });
  assert.equal(sets.length, 11);
  const codes = ['PL', 'PR', 'AL', 'AR', 'FL', 'FM', 'FR', 'OL', 'OR'];
  const many = codes.flatMap((a, i) => codes.slice(i).map(b => ({ mode: 'preset', mask_codes: [b, a] })));
  assert.equal(many.length, 45);
  assert.equal(many.reduce(sweeps.addRegionSet, []).length, sweeps.SWEEP_REGION_SET_LIMIT);
  // Priors: the area prior alone is the default and left out; a list of priors is kept as listed, at most four, once each.
  const priors = sweeps.addPrior(sweeps.addPrior([prior], null), prior);
  assert.deepEqual(priors, [prior, null]);
  assert.deepEqual(sweeps.sweepInput({ ...draft, priors }, {}).data_priors, [prior, null]);
  assert.deepEqual(SCENARIO_PRIOR_PRESETS.map(item => item.prior).reduce(sweeps.addPrior, [null]).length, sweeps.SWEEP_PRIOR_LIMIT);
  // A shared noise model allows only the area prior (the service refuses a noise model with a data prior).
  const noise = { kind: 'spatial', rho: 0.5, length_mm: 20 };
  const noisy = sweeps.sweepInput({ ...draft, priors: [prior, null] }, sweeps.sweepShared({ ...seed, noise_model: noise }));
  assert.equal('data_priors' in noisy, false); assert.deepEqual(noisy.noise_model, noise);
  // Seeds 0–2 by default, none with one seed; notes are sent trimmed, a blank title is the service's default.
  assert.deepEqual(noisy.seed_indices, [0, 1, 2]);
  for (const input of [sweeps.sweepInput({ ...draft, seeds: 1 }, {}), sweeps.sweepInput({ ...draft, priors: [prior, null], seeds: 1 }, sweeps.sweepShared({ ...seed, noise_model: noise }))]) {
    assert.equal('seed_indices' in input, false); assert.equal('title' in input, false);
  }
  assert.equal('title' in noisy, false);
  assert.equal(sweeps.sweepInput({ ...draft, notes: ' a note \n' }, {}).notes, 'a note');
  assert.deepEqual(Object.keys(sweeps.previewBody({ ...noisy, title: 't', notes: 'n' })), Object.keys(noisy));
});

void test('the count is the product of the axes; an empty axis or more than 500 combinations disable creation with the service message', () => {
  const input = { electrode_counts: [8, 12, 16, 24, 32, 48, 64], radii_mm: sweeps.SWEEP_RADII_MM, regions: Array.from({ length: 5 }, () => AL_AR) };
  assert.equal(sweeps.SWEEP_RADII_MM.length, 14); assert.deepEqual(sweeps.SWEEP_RADII_MM.slice(0, 2), [15, 20]); assert.equal(sweeps.SWEEP_RADII_MM.at(-1), 80);
  assert.deepEqual(sweeps.SWEEP_ELECTRODE_COUNTS, ELECTRODE_COUNTS);
  assert.equal(sweeps.sweepRunCount(input), 490);
  assert.equal(sweeps.sweepRunCount({ ...input, data_priors: [null, prior] }), 980);
  assert.equal(sweeps.sweepRunCount({ ...input, seed_indices: [0] }), 490);
  // Three seeds triple the count, and the 500 limit counts them (plan 0005 slice 12).
  assert.equal(sweeps.sweepRunCount({ ...input, seed_indices: [0, 1, 2] }), 1470);
  assert.equal(sweeps.sweepRunCount({ electrode_counts: [8, 16], radii_mm: [30, 35], regions: [AL_AR], seed_indices: [0, 1, 2] }), 12);
  assert.equal(sweeps.sweepBlock(500), null); assert.equal(sweeps.sweepBlock(1), null);
  assert.equal(sweeps.sweepBlock(501), '组合数为501，超过500个上限；请减少取值');
  assert.equal(sweeps.sweepBlock(0), sweeps.SWEEP_EMPTY_AXIS);
  assert.equal(sweeps.sweepBlock(6, '所有组合都无法计算'), '所有组合都无法计算');
  // The page refuses exactly as the service would: its TOO_MANY template and its limits.
  const schema = constants('src/eeglayoutlab/schemas/radius_sweep.py'), limits = integers('src/eeglayoutlab/schemas/radius_sweep.py');
  assert.equal(sweeps.sweepTooMany(588), schema.TOO_MANY.replace('{n}', '588'));
  assert.equal(sweeps.SWEEP_DEFAULT_TITLE, schema.DEFAULT_TITLE);
  assert.equal(sweeps.SWEEP_NONE_RUNNABLE, constants('src/eeglayoutlab/server/radius_sweeps.py').NONE_RUNNABLE);
  assert.deepEqual([sweeps.SWEEP_RUN_LIMIT, sweeps.SWEEP_TITLE_LIMIT, sweeps.SWEEP_NOTES_LIMIT, sweeps.SWEEP_REGION_SET_LIMIT, sweeps.SWEEP_PRIOR_LIMIT],
    [limits.MAX_RUNS, limits.TITLE_UNITS, limits.NOTES_UNITS, limits.MAX_REGION_SETS, limits.MAX_PRIORS]);
  // The form: the count, and Start disabled with the message.
  const { SweepDraftForm, sweepCountLine } = loadUI('features/design/sweep-section.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const over = render(SweepDraftForm, { controller: draftController({ count: 588, block: sweeps.sweepTooMany(588) }), busy: false, disabled: false, onCreate() {} }, locale);
    assert.match(over, /data-sweep-create[^>]*disabled=""|disabled=""[^>]*data-sweep-create/);
    assert.ok(text(over).includes(tr('组合数为588，超过500个上限；请减少取值')), locale);
    assert.ok(text(over).includes(tr(sweepCountLine(588))), locale);
    const fine = render(SweepDraftForm, { controller: draftController(), busy: false, disabled: false, onCreate() {} }, locale);
    assert.doesNotMatch(fine, /data-sweep-create[^>]*disabled=""|disabled=""[^>]*data-sweep-create/);
    assert.doesNotMatch(fine, /data-sweep-block/);
    // Busy or an unknown outcome disables it too.
    for (const flags of [{ busy: true, disabled: false }, { busy: false, disabled: true }])
      assert.match(render(SweepDraftForm, { controller: draftController(), ...flags, onCreate() {} }, locale), /data-sweep-create[^>]*disabled=""|disabled=""[^>]*data-sweep-create/);
  }
  assert.equal(translateText(sweepCountLine(6), 'en'), 'Combinations: 6 (limit 500)');
  assert.equal(translateText(sweeps.sweepTooMany(588), 'en'), 'The sweep has 588 combinations, more than the limit of 500; use fewer values');
});

const draftController = (overrides = {}) => ({
  draft: { electrodeCounts: [8, 16, 48], radii: [30, 35], regions: [AL_AR], priors: [null], seeds: 3, title: '', notes: '' }, shared: { min_spacing_mm: 10 },
  input: { electrode_counts: [8, 16, 48], radii_mm: [30, 35], regions: [AL_AR], seed_indices: [0, 1, 2], min_spacing_mm: 10 }, count: 18, preview: { phase: 'idle' }, priorsLocked: false, block: null,
  canAddRegionSet: true, canAddAreaPrior: false, canAddSeedPrior: false, start() {}, discard() {}, toggleElectrodeCount() {}, toggleRadius() {}, addRegionSet() {},
  removeRegionSet() {}, addAreaPrior() {}, addSeedPrior() {}, removePrior() {}, setSeeds() {}, setTitle() {}, setNotes() {}, ...overrides,
});
const previewOf = (runs = sixRuns()) => ({
  input: { title: '布局扫描', notes: '', electrode_counts: [8, 16, 48], radii_mm: [30, 35], regions: [AL_AR], data_priors: [null], seed_indices: [0], min_spacing_mm: 10 },
  counts: { total: 6, invalid: 0, refused: 1, pending: 5, stored: 1 },
  runs: runs.map(({ index, axes, request: value, key, capacity: answer, status, message }) => ({ index, axes, request: value, key, capacity: answer,
    status: status === 'refused' ? 'refused' : 'pending', message: status === 'refused' ? message : null, stored: index === 2 })),
});

void test('capacity per run: regions_fit neutral, uncertain a warning, refused with its message, a dash at 4 mm and for invalid runs', () => {
  assert.deepEqual(sweeps.sweepCapacityCell(capacity('regions_fit')), { kind: 'regions_fit' });
  assert.deepEqual(sweeps.sweepCapacityCell(capacity('uncertain')), { kind: 'uncertain' });
  assert.deepEqual(sweeps.sweepCapacityCell(capacity('refused')), { kind: 'refused', message: REFUSAL });
  assert.deepEqual(sweeps.sweepCapacityCell(unavailable(4)), { kind: 'none' });
  assert.deepEqual(sweeps.sweepCapacityCell(unavailable(10)), { kind: 'unavailable' });
  assert.deepEqual(sweeps.sweepCapacityCell(null), { kind: 'none' });
  // 'fits' is no verdict (slice 9): such an answer is shown as no table.
  assert.deepEqual(sweeps.sweepCapacityCell(capacity('fits')), { kind: 'unavailable' });
  const { SweepCapacityCell, SweepPreviewTable } = loadUI('features/design/sweep-results-table.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const cells = [{ answer: capacity('regions_fit'), kind: 'regions_fit' }, { answer: capacity('uncertain'), kind: 'uncertain' }, { answer: capacity('refused'), kind: 'refused' },
      { answer: unavailable(4), kind: 'none' }, { answer: unavailable(10), kind: 'unavailable' }, { answer: null, kind: 'none' }];
    for (const { answer, kind } of cells) {
      const html = render(SweepCapacityCell, { capacity: answer }, locale);
      assert.match(html, new RegExp(`data-sweep-capacity="${kind}"`));
      assert.doesNotMatch(html, /text-success/, kind);
      assert.ok(text(html).includes(tr(sweeps.CAPACITY_CELL_LABELS[kind])), `${locale} ${kind}`);
      assert.equal(text(html).includes(tr(REFUSAL)), kind === 'refused', `${locale} ${kind}`);
      if (kind === 'regions_fit') assert.match(html, /text-ink-soft/);
      if (kind === 'uncertain') assert.match(html, /text-warning/);
    }
    assert.equal(tr(sweeps.CAPACITY_CELL_LABELS.none), '—');
    // The dry run: a stored result is read, a refusal says why once, an invalid run gives the search's message.
    const runs = [...sixRuns(), run(6, 8, 35, 'invalid', { request: null, key: null, capacity: null, message: '电极总数不足以分配到所选区域数（每区至少2导）' })];
    const preview = previewOf(runs);
    preview.runs[6] = { ...preview.runs[6], status: 'invalid', message: '电极总数不足以分配到所选区域数（每区至少2导）' };
    const html = render(SweepPreviewTable, { preview }, locale), visible = text(html);
    assert.equal([...html.matchAll(/data-sweep-preview-run="/g)].length, 7);
    assert.equal(visible.split(tr(REFUSAL)).length - 1, 1, locale);
    assert.ok(visible.includes(tr('电极总数不足以分配到所选区域数（每区至少2导）')), locale);
    assert.ok(visible.includes(tr(sweeps.RUN_SOURCE_LABELS.cache)), locale);
    assert.match(html, /data-sweep-run-status="invalid"/);
    if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
  }
});

// A sweep of AL+AR at 4 mm, K 8 and 16 by 30 and 35 mm with seeds 0–2 (plan 0005 slice 12): run indices follow the
// service's expansion, the seed changing fastest. K8@35 has a failed seed, K16@30 a no-layout seed, K16@35 none ended.
const LOC = [[0.1497, 0.1807, 0.1694], [0.206796081550116, 0.1924, null], [0.1880, 0.1700, 0.2012]];
const seedRuns = () => {
  const runs = [];
  const cells = [[8, 30, 0.6107], [8, 35, 0.6286065249700595], [16, 30, 0.6306], [16, 35, 0.6624]];
  cells.forEach(([k, radius, field], cell) => [0, 1, 2].forEach(seedIndex => {
    const index = 3 * cell + seedIndex, axes = { electrode_count: k, radius_mm: radius, region_set: 0, data_prior: 0, seed_index: seedIndex };
    const requested = { ...request(k, radius), ...(seedIndex ? { seed_index: seedIndex } : {}) };
    delete requested.min_spacing_mm;
    const base = { axes, request: requested, capacity: unavailable(4), worker_reused: index > 0 };
    if (cell === 3) runs.push(run(index, k, radius, 'pending', base));
    else if (cell === 1 && seedIndex === 2) runs.push(run(index, k, radius, 'failed', { ...base, message: '计算失败' }));
    else if (cell === 2 && seedIndex === 1) runs.push(run(index, k, radius, 'no_layout', base));
    else runs.push(run(index, k, radius, 'completed', { ...base, summary: summary(field + (cell === 0 ? 0.001 * seedIndex : 0), {
      electrode_count: k, localization_relative: LOC[cell][seedIndex], median_mm: seedIndex === 1 && cell === 0 ? null : 20 + seedIndex }) }));
  }));
  return runs;
};
const seedInput = { electrode_counts: [8, 16], radii_mm: [30, 35], regions: [AL_AR], data_priors: [null], seed_indices: [0, 1, 2] };

void test('seed combinations average their completed seeds in seed order, sort by the mean with missing values last and link each seed', () => {
  const runs = seedRuns();
  // Given in any order, runs group by their axes without the seed, in the order of each group's first run.
  const combos = sweeps.sweepCombinations([...runs].reverse());
  assert.deepEqual(combos.map(item => item.index), [0, 3, 6, 9]);
  assert.deepEqual(combos.map(item => item.axes), [[8, 30], [8, 35], [16, 30], [16, 35]].map(([k, radius]) => ({ electrode_count: k, radius_mm: radius, region_set: 0, data_prior: 0 })));
  assert.deepEqual(combos.map(item => item.seeds), [[0, 1, 2], [0, 1, 2], [0, 1, 2], [0, 1, 2]]);
  assert.deepEqual(combos.map(item => item.runs.map(entry => entry.index)), [[0, 1, 2], [3, 4, 5], [6, 7, 8], [9, 10, 11]]);
  assert.deepEqual(combos.map(item => item.completed), [3, 2, 2, 0]);
  // The mean of the completed runs that have a value, summed in seed order; the range is their minimum and maximum.
  const [a, b, c, d] = combos;
  assert.equal(a.mean.localization_relative, (LOC[0][0] + LOC[0][1] + LOC[0][2]) / 3);
  assert.deepEqual(a.range.localization_relative, [0.1497, 0.1807]);
  assert.equal(a.mean.field_relative, (0.6107 + 0.6117 + 0.6127) / 3);
  assert.equal(a.mean.median_mm, (20 + 22) / 2); assert.deepEqual(a.range.median_mm, [20, 22]);
  // K8@35: the failed seed is left out; field is the same in both seeds, so its range is a single value.
  assert.equal(b.mean.localization_relative, (0.206796081550116 + 0.1924) / 2);
  assert.equal(b.mean.field_relative, (0.6286065249700595 + 0.6286065249700595) / 2);
  assert.deepEqual(b.range.field_relative, [0.6286065249700595, 0.6286065249700595]);
  // K16@30: the no-layout seed has no scores; K16@35: nothing ended, so neither mean nor range.
  assert.equal(c.mean.localization_relative, (0.1880 + 0.2012) / 2);
  for (const key of sweeps.SWEEP_METRIC_KEYS) { assert.equal(d.mean[key], null, key); assert.equal(d.range[key], null, key); }
  assert.deepEqual([...sweeps.SWEEP_METRIC_KEYS], ['field_relative', 'sensitivity_tail', 'localization_relative', 'conditional_global', 'median_mm', 'p90_mm',
    'union_area_cm2', 'minimum_chord_distance_mm', 'elapsed_seconds']);
  // Sorting: the axes for #, K and radius; else the mean, missing last in either direction, ties by index.
  const by = (key, direction) => sweeps.sortCombinations(combos, { key, direction }).map(item => item.index);
  assert.deepEqual(by('index', 'ascending'), [0, 3, 6, 9]); assert.deepEqual(by('index', 'descending'), [9, 6, 3, 0]);
  assert.deepEqual(by('localization_relative', 'descending'), [3, 6, 0, 9]);
  assert.deepEqual(by('localization_relative', 'ascending'), [0, 6, 3, 9]);
  assert.deepEqual(by('field_relative', 'descending'), [6, 3, 0, 9]);
  assert.deepEqual(by('electrode_count', 'descending'), [6, 9, 0, 3]);
  assert.deepEqual(by('radius_mm', 'ascending'), [0, 6, 3, 9]);
  assert.deepEqual(sweeps.sortCombinations(combos).map(item => item.index), [0, 3, 6, 9]);
  assert.equal(sweeps.combinationStatusLine(b), '2/3个种子');
  assert.equal(translateText(sweeps.combinationStatusLine(b), 'en'), '2 of 3 seeds');
  // Links: each completed seed's layout page, and the design page of seed 0.
  assert.deepEqual(sweeps.combinationLinks(b, 90, SWEEP), {
    layouts: [{ seed: 0, href: `/layout?id=${keyOf(3)}&ar=90` }, { seed: 1, href: `/layout?id=${keyOf(4)}&ar=90` }],
    design: `/design?saved=${keyOf(3)}&ar=90&sweep=${SWEEP}`,
  });
  assert.deepEqual(sweeps.combinationLinks(c, 90).layouts.map(link => link.seed), [0, 2]);
  assert.deepEqual(sweeps.combinationLinks(d, 90), { layouts: [], design: null });
  // A combination whose seed 0 did not end links the design page of its first seed that did.
  const late = sweeps.sweepCombinations(runs.map(item => (item.index === 3 ? { ...item, status: 'pending', summary: null } : item)))[1];
  assert.equal(sweeps.combinationLinks(late, 90).design, `/design?saved=${keyOf(4)}&ar=90`);
  // A one-seed sweep's combinations are its runs.
  assert.deepEqual(sweeps.sweepCombinations(sixRuns()).map(item => [item.index, item.seeds, item.completed]),
    [[0, [0], 1], [1, [0], 1], [2, [0], 1], [3, [0], 0], [4, [0], 0], [5, [0], 0]]);
  assert.deepEqual(sweeps.sweepSeedsOf(seedInput), [0, 1, 2]); assert.deepEqual(sweeps.sweepSeedsOf({}), [0]);
});

void test('the results table lists every run with its scores, sorts numeric columns with missing values last, links each layout and ranks nothing and aggregates seeds', () => {
  const runs = sixRuns();
  const by = (key, direction) => sweeps.sortRuns(runs, { key, direction }).map(item => item.index);
  assert.deepEqual(by('index', 'ascending'), [0, 1, 2, 3, 4, 5]);
  assert.deepEqual(by('field_relative', 'descending'), [2, 1, 0, 3, 4, 5]);
  assert.deepEqual(by('field_relative', 'ascending'), [0, 1, 2, 3, 4, 5]);
  // Runs without a value come last in either direction; ties keep the index order.
  assert.deepEqual(by('median_mm', 'descending'), [0, 1, 2, 3, 4, 5]);
  assert.deepEqual(by('electrode_count', 'descending'), [4, 5, 2, 3, 0, 1]);
  assert.deepEqual(by('radius_mm', 'ascending'), [0, 2, 4, 1, 3, 5]);
  assert.deepEqual(by('elapsed_seconds', 'ascending'), [1, 0, 2, 3, 4, 5]);
  assert.deepEqual(sweeps.sortRuns(runs).map(item => item.index), [0, 1, 2, 3, 4, 5]);
  assert.deepEqual(sweeps.nextSort(sweeps.DEFAULT_SWEEP_SORT, 'index'), { key: 'index', direction: 'descending' });
  assert.deepEqual(sweeps.nextSort({ key: 'index', direction: 'descending' }, 'field_relative'), { key: 'field_relative', direction: 'ascending' });
  // Where each result came from.
  assert.deepEqual(runs.map(sweeps.runSource), ['fresh', 'reused', 'cache', 'reused', null, null]);
  assert.equal(sweeps.runSource({ status: 'failed', cached: false, worker_reused: true }), null);
  // Links: a completed run's layout page by its key, and the design page restoring its search with the sweep open.
  assert.deepEqual(sweeps.runLinks(runs[0], 75, SWEEP), { layout: `/layout?id=${keyOf(0)}&ar=75`, design: `/design?saved=${keyOf(0)}&ar=75&sweep=${SWEEP}` });
  assert.deepEqual(sweeps.runLinks(runs[3], 90), { layout: null, design: `/design?saved=${keyOf(3)}&ar=90` });
  for (const item of [runs[4], runs[5], { ...runs[0], key: 'not-a-key' }]) assert.deepEqual(sweeps.runLinks(item, 90), { layout: null, design: null });
  assert.equal(sweeps.sweepPercent(0.6286065249700595), '62.86%'); assert.equal(sweeps.sweepPercent(null), '—'); assert.equal(sweeps.sweepNumber(50.123, 2), '50.12');
  const { SweepResultsTable, sweepOneSeedNote, SWEEP_RESULT_COLUMNS } = loadUI('features/design/sweep-results-table.tsx');
  assert.equal(SWEEP_RESULT_COLUMNS.length, 17);
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(SweepResultsTable, { runs, input: view().input, ar: 75, sweepId: SWEEP }, locale), visible = text(html);
    assert.equal([...html.matchAll(/data-sweep-run="/g)].length, 6);
    for (const label of SWEEP_RESULT_COLUMNS) assert.ok(visible.includes(tr(label).trim()), `${locale} ${label}`);
    assert.ok(visible.includes(tr(sweepOneSeedNote(0))), locale);
    // Eleven numeric columns sort; the default order is by index.
    assert.equal([...html.matchAll(/data-sweep-sort="/g)].length, sweeps.SWEEP_SORT_KEYS.length);
    assert.match(html, /aria-sort="ascending"[^>]*>\s*<button[^>]*data-sweep-sort="index"/);
    assert.ok(html.includes(`href="/layout?id=${keyOf(0)}&amp;ar=75"`));
    assert.ok(html.includes(`href="/design?saved=${keyOf(3)}&amp;ar=75&amp;sweep=${SWEEP}"`));
    assert.ok(!html.includes(`saved=${keyOf(4)}`) && !html.includes(`id=${keyOf(5)}`));
    assert.ok(visible.includes('62.86%') && visible.includes('50.12') && visible.includes('17.44'), locale);
    assert.deepEqual([...html.matchAll(/data-sweep-source="(\w+)"/g)].map(match => match[1]), ['fresh', 'reused', 'cache', 'reused', 'none', 'none']);
    for (const label of Object.values(sweeps.RUN_SOURCE_LABELS)) assert.ok(visible.includes(tr(label)), `${locale} ${label}`);
    // Nothing is ranked or marked best (seed spread, plan 0005 risks).
    assert.doesNotMatch(visible, /最佳|最优|推荐|排名第|\bbest\b|recommend|\btop\b/i);
    assert.doesNotMatch(html, /text-success|bg-success/);
    if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
  }
  // A sorted render follows the column.
  const sorted = render(SweepResultsTable, { runs, input: view().input, ar: 75, sweepId: SWEEP, initialSort: { key: 'field_relative', direction: 'descending' } }, 'en');
  assert.deepEqual([...sorted.matchAll(/data-sweep-run="(\d+)"/g)].map(match => Number(match[1])), [2, 1, 0, 3, 4, 5]);
  // One seed renders as in slice 11 with its one-seed note: no combination view, no seed column, no toggle.
  const { sweepSeedsNote, SWEEP_PER_SEED_TOGGLE } = loadUI('features/design/sweep-results-table.tsx');
  for (const input of [view().input, { ...view().input, seed_indices: undefined }]) {
    const one = render(SweepResultsTable, { runs, input, ar: 75, sweepId: SWEEP }, 'zh-CN');
    assert.doesNotMatch(one, /data-sweep-view|data-sweep-per-seed|data-sweep-combination|data-sweep-run-seed|data-sweep-range/);
    assert.equal([...one.matchAll(/<th /g)].length, 17);
    assert.ok(text(one).includes(sweepOneSeedNote(0))); assert.ok(!text(one).includes(SWEEP_PER_SEED_TOGGLE));
  }
  assert.ok(sweepOneSeedNote(0).includes('每个组合只用一个搜索种子（0）') && !sweepOneSeedNote(0).includes('目前'));
  // A one-seed sweep at another index (the service takes any one of 0–9) names that seed, not 0.
  const third = sixRuns().map(item => ({ ...item, axes: { ...item.axes, seed_index: 3 }, request: { ...item.request, seed_index: 3 } }));
  for (const [locale, said, not] of [['zh-CN', '每个组合只用一个搜索种子（3）', '搜索种子（0）'], ['en', 'each combination uses one search seed (3)', 'search seed (0)']]) {
    const one = text(render(SweepResultsTable, { runs: third, input: { ...view().input, seed_indices: [3] }, ar: 75, sweepId: SWEEP }, locale));
    assert.ok(one.includes(said), locale); assert.ok(!one.includes(not), locale);
    if (locale === 'en') assert.doesNotMatch(one, CHINESE);
  }
  // Several seeds (plan 0005 slice 12): one row per combination with the mean and the minimum–maximum below, the seeds'
  // state, a link per completed seed and the design page of seed 0; the toggle lists each seed's run with its seed.
  const seeded = seedRuns(), combos = sweeps.sweepCombinations(seeded);
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(SweepResultsTable, { runs: seeded, input: seedInput, ar: 75, sweepId: SWEEP }, locale), visible = text(html);
    assert.match(html, /data-sweep-view="combinations"/);
    assert.deepEqual([...html.matchAll(/data-sweep-combination="(\d+)"/g)].map(match => Number(match[1])), [0, 3, 6, 9]);
    assert.doesNotMatch(html, /data-sweep-run="/);
    assert.equal([...html.matchAll(/<th /g)].length, 17);
    assert.ok(visible.includes(tr(sweepSeedsNote(3))), locale); assert.ok(!visible.includes(tr(sweepOneSeedNote(0))), locale);
    assert.ok(visible.includes(tr(SWEEP_PER_SEED_TOGGLE)), locale); assert.match(html, /data-sweep-per-seed/);
    assert.deepEqual([...html.matchAll(/data-sweep-seeds-completed="(\d)"/g)].map(match => Number(match[1])), [3, 2, 2, 0]);
    for (const combo of combos) assert.ok(visible.includes(tr(sweeps.combinationStatusLine(combo))), `${locale} ${combo.index}`);
    // The means and ranges as the table formats them.
    const [a, b] = combos;
    assert.ok(visible.includes(sweeps.sweepPercent(a.mean.localization_relative)), locale);
    assert.ok(visible.includes(`${sweeps.sweepPercent(0.1497)}–${sweeps.sweepPercent(0.1807)}`), locale);
    assert.ok(visible.includes(`${sweeps.sweepPercent(b.range.field_relative[0])}–${sweeps.sweepPercent(b.range.field_relative[1])}`), locale);
    assert.ok(visible.includes('20.0–22.0'), locale);
    // A combination that ended no seed has no range; its seeds' states are listed.
    const last = html.match(/<tr[^>]*data-sweep-combination="9"[\s\S]*?<\/tr>/)[0];
    assert.doesNotMatch(last, /data-sweep-range/); assert.equal([...last.matchAll(/data-sweep-seed-status="/g)].length, 3);
    assert.ok(text(last).includes(tr(sweeps.SWEEP_RUN_STATUS_LABELS.pending)) && text(last).includes(tr('搜索种子2')), locale);
    const second = html.match(/<tr[^>]*data-sweep-combination="3"[\s\S]*?<\/tr>/)[0];
    assert.deepEqual([...second.matchAll(/data-sweep-seed-status="(\d)"/g)].map(match => match[1]), ['2']);
    assert.ok(text(second).includes(tr('计算失败')), locale);
    assert.ok(second.includes(`href="/layout?id=${keyOf(3)}&amp;ar=75" data-sweep-seed-link="0"`) && second.includes(`href="/layout?id=${keyOf(4)}&amp;ar=75" data-sweep-seed-link="1"`));
    assert.ok(second.includes(`href="/design?saved=${keyOf(3)}&amp;ar=75&amp;sweep=${SWEEP}"`));
    assert.doesNotMatch(second, new RegExp(`id=${keyOf(5)}`));
    assert.ok(text(second).includes(tr('搜索种子0')) && text(second).includes(tr('搜索种子1')), locale);
    // Nothing is ranked or marked best, and no overlap marker.
    assert.doesNotMatch(visible, /最佳|最优|推荐|排名第|重叠的组合[^无]|\bbest\b|recommend|\btop\b|overlapping/i);
    assert.doesNotMatch(html, /text-success|bg-success/);
    // Listing each seed: every run with a seed column after the prior.
    const listed = render(SweepResultsTable, { runs: seeded, input: seedInput, ar: 75, sweepId: SWEEP, initialPerSeed: true }, locale);
    assert.match(listed, /data-sweep-view="seeds"/);
    assert.equal([...listed.matchAll(/data-sweep-run="/g)].length, 12);
    assert.deepEqual([...listed.matchAll(/data-sweep-run-seed="(\d)"/g)].map(match => Number(match[1])), [0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2]);
    const headings = [...listed.matchAll(/<th [^>]*>([\s\S]*?)<\/th>/g)].map(match => text(match[1]).trim());
    assert.equal(headings.length, 18); assert.equal(headings[5], tr('种子')); assert.equal(headings[4], tr('数据先验'));
    if (locale === 'en') for (const value of [visible, text(listed)]) assert.doesNotMatch(value, CHINESE);
  }
  // Sorting a combination view sorts by the mean.
  const byMean = render(SweepResultsTable, { runs: seeded, input: seedInput, ar: 75, sweepId: SWEEP, initialSort: { key: 'localization_relative', direction: 'descending' } }, 'en');
  assert.deepEqual([...byMean.matchAll(/data-sweep-combination="(\d+)"/g)].map(match => Number(match[1])), [3, 6, 0, 9]);
  // The dry run of a three-seed sweep lists each run's seed after its prior; a one-seed one is unchanged.
  const { SweepPreviewTable } = loadUI('features/design/sweep-results-table.tsx');
  const preview = { input: seedInput, counts: { total: 12, invalid: 0, refused: 0, pending: 12, stored: 0 },
    runs: seeded.map(({ index, axes, request: value, key, capacity: answer }) => ({ index, axes, request: value, key, capacity: answer, status: 'pending', message: null, stored: false })) };
  const dry = render(SweepPreviewTable, { preview }, 'en');
  assert.equal([...dry.matchAll(/data-sweep-run-seed="/g)].length, 12); assert.equal([...dry.matchAll(/<th /g)].length, 8);
  assert.doesNotMatch(render(SweepPreviewTable, { preview: previewOf() }, 'en'), /data-sweep-run-seed/);
});

void test('the buttons follow the sweep status: cancel while running, resume and cancel when paused, delete once ended or damaged', () => {
  assert.deepEqual(sweeps.sweepActions('running'), ['cancel']);
  assert.deepEqual(sweeps.sweepActions('paused'), ['resume', 'cancel']);
  assert.deepEqual(sweeps.sweepActions('cancelling'), []);
  for (const status of ['completed', 'cancelled', 'unreadable']) assert.deepEqual(sweeps.sweepActions(status), ['delete']);
  assert.equal(sweeps.sweepRunning('running'), true); assert.equal(sweeps.sweepRunning('cancelling'), true);
  for (const status of ['paused', 'completed', 'cancelled', undefined]) assert.equal(sweeps.sweepRunning(status), false);
  assert.deepEqual(sweeps.sweepProgress(countsOf(sixRuns())), { done: 4, runnable: 5 });
  const { SweepDetail, SweepUnreadable, currentRunLine, sweepDoneLine } = loadUI('features/design/sweep-section.tsx');
  const props = value => ({ sweep: value, ar: 90, busy: false, disabled: false, connection: 'connected', onCancel() {}, onResume() {}, onDelete() {}, onReload() {}, onClose() {} });
  const buttons = { cancel: '取消扫描', resume: '继续扫描', delete: '删除扫描' };
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    for (const status of sweeps.SWEEP_STATUSES) {
      const html = render(SweepDetail, props(view(status)), locale), visible = text(html);
      const actions = sweeps.sweepActions(status);
      assert.match(html, new RegExp(`data-sweep-actions="${actions.join(' ')}"`));
      for (const [action, label] of Object.entries(buttons)) {
        const button = html.match(new RegExp(`<button[^>]*data-sweep-action="${action}"[^>]*>([^<]*)</button>`));
        assert.equal(!!button, actions.includes(action), `${locale} ${status} ${action}`);
        if (button) assert.equal(text(button[1]).trim(), tr(label), `${locale} ${status} ${action}`);
      }
      assert.ok(visible.includes(tr(sweeps.SWEEP_STATUS_LABELS[status])), `${locale} ${status}`);
      if (locale === 'en') assert.doesNotMatch(visible, CHINESE, status);
    }
    // The run in the queue: its index, state, progress and message; the last error through the catalog; a blocked poll.
    const running = view('running', { current: { index: 5, receipt_id: 'r', status: 'running', stage: 'computing', progress: 0.42, message: '本地计算完成' },
      last_error: { code: 'restarting', message: '计算服务正在重启' } });
    const html = render(SweepDetail, { ...props(running), connection: 'blocked' }, locale), visible = text(html);
    assert.match(html, /data-sweep-current="5"[^>]*data-sweep-stage="computing"/);
    assert.ok(visible.includes(tr(currentRunLine(5))) && visible.includes('42%') && visible.includes(tr('本地计算完成')), locale);
    assert.ok(visible.includes(tr('计算服务正在重启')), locale);
    // A receipt the queue has dispatched before its job reports: no stage or progress, and the status word as its message.
    const dispatchedHtml = render(SweepDetail, props(view('running', { current: { index: 2, receipt_id: 'r', status: 'running', stage: null, progress: null, message: 'running' } })), locale);
    const dispatched = text(dispatchedHtml.match(/<p[^>]*data-sweep-current="2"[^>]*>[\s\S]*?<\/p>/)[0]);
    assert.equal(dispatched.trim(), `${tr(currentRunLine(2))} · ${tr(sweeps.SWEEP_CURRENT_LABELS.running)}`, locale);
    assert.doesNotMatch(dispatchedHtml, /data-sweep-stage=/, locale);
    assert.ok(visible.includes(tr(sweepDoneLine(4, 5))), locale);
    assert.match(html, /data-sweep-connection="blocked"/);
    for (const status of ['completed', 'no_layout', 'refused', 'pending']) assert.match(html, new RegExp(`data-sweep-count-status="${status}"`));
    assert.doesNotMatch(html, /data-sweep-count-status="(failed|timeout|invalid)"/);
    const damaged = render(SweepUnreadable, { id: SWEEP, message: '扫描记录未通过完整性检查', busy: false, disabled: false, onDelete() {}, onClose() {} }, locale);
    assert.match(damaged, /data-sweep-actions="delete"/); assert.match(damaged, /data-sweep-action="delete"/); assert.doesNotMatch(damaged, /data-sweep-action="(cancel|resume)"/);
    if (locale === 'en') { assert.doesNotMatch(visible, CHINESE); assert.doesNotMatch(text(damaged), CHINESE); }
  }
  assert.equal(translateText(sweepDoneLine(4, 5), 'en'), '4/5 combinations ended');
  assert.equal(translateText(currentRunLine(5), 'en'), 'Current combination #6');
});

// --- The hooks ------------------------------------------------------------------------------------------------------

const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; };
async function sweepHook(t, api = {}, selectedId = null) {
  const calls = [], selections = [];
  const props = { selectedId, onSelect: id => { props.selectedId = id; selections.push(id); } };
  const methods = { listSweeps: async () => [], readSweep: async id => view('completed', { id }), createSweep: async () => view('running'),
    cancelSweep: async id => view('cancelling', { id, revision: 2 }), resumeSweep: async id => view('running', { id, revision: 2 }), deleteSweep: async id => id,
    previewSweep: async () => { throw new Error('Unexpected preview'); }, ...api };
  const bound = Object.fromEntries(Object.entries(methods).map(([name, fn]) => [name, async (...args) => { calls.push({ name, args }); return fn(...args); }]));
  const harness = await createHookHarness({ filename: new URL('../features/design/use-sweeps.ts', import.meta.url), exportName: 'useSweeps',
    imports: { ...sweeps, ApiError, ...bound }, args: [props] });
  t.after(() => harness.dispose());
  await harness.flush();
  return { harness, calls, selections, props, writes: () => calls.filter(call => /^(create|cancel|resume|delete)Sweep$/.test(call.name)) };
}

void test('the sweep hook lists, opens the selected sweep, polls it while it runs and writes only on an action', async t => {
  let reads = 0;
  const { harness, calls, selections, props, writes } = await sweepHook(t, {
    listSweeps: async () => [entry(view('completed', { id: OTHER, title: 'Old sweep' }))],
    readSweep: async id => view(++reads < 3 ? 'running' : 'completed', { id, revision: reads }),
  });
  assert.equal(harness.current.listed, true); assert.deepEqual(harness.current.directory.map(row => row.id), [OTHER]);
  // Create: the sweep starts at once and the address selects it; polling reads it until it ends.
  await harness.act(state => state.create({ electrode_counts: [8], radii_mm: [35], regions: [AL_AR] }));
  assert.deepEqual(selections, [SWEEP]); assert.equal(props.selectedId, SWEEP);
  await harness.rerender();
  await harness.waitFor(state => state.sweep?.status === 'completed');
  const before = calls.length;
  await new Promise(resolve => setTimeout(resolve, 60));
  assert.equal(calls.length, before, 'no read after the sweep ended');
  assert.deepEqual(writes().map(call => call.name), ['createSweep']);
  assert.deepEqual(harness.current.directory.map(row => row.id), [SWEEP, OTHER]);
  assert.equal(harness.current.directory[0].status, 'completed');
  // Delete: the record goes from the list and the address.
  await harness.act(state => state.remove());
  assert.deepEqual(writes().at(-1), { name: 'deleteSweep', args: [SWEEP, writes().at(-1).args[1]] });
  assert.equal(props.selectedId, null); assert.equal(harness.current.sweep, null); assert.deepEqual(harness.current.directory.map(row => row.id), [OTHER]);
});

void test('a paused sweep resumes and cancels through the client; an older answer never replaces a newer revision', async t => {
  const late = deferred();
  let reads = 0;
  const { harness, writes } = await sweepHook(t, {
    readSweep: async id => (++reads === 1 ? view('paused', { id, revision: 3 }) : late.promise),
    resumeSweep: async id => view('running', { id, revision: 4 }),
    cancelSweep: async id => view('cancelling', { id, revision: 5 }),
  }, SWEEP);
  await harness.waitFor(state => state.sweep?.status === 'paused');
  await harness.act(state => state.resume());
  assert.equal(harness.current.sweep.status, 'running');
  await harness.act(state => state.cancel());
  assert.equal(harness.current.sweep.status, 'cancelling');
  assert.deepEqual(writes().map(call => [call.name, call.args[0]]), [['resumeSweep', SWEEP], ['cancelSweep', SWEEP]]);
  // A poll answer of revision 3 arrives after the cancel (revision 5): it is ignored.
  late.resolve(view('running', { revision: 3 }));
  await new Promise(resolve => setTimeout(resolve, 40)); await harness.flush();
  assert.equal(harness.current.sweep.status, 'cancelling'); assert.equal(harness.current.sweep.revision, 5);
});

void test('a refusal shows the service message; an unknown outcome blocks writes until the list is read again', async t => {
  let mode = 'active';
  const { harness, writes } = await sweepHook(t, {
    createSweep: async () => {
      if (mode === 'active') throw new ApiError('另一个扫描正在运行；请等待它完成或取消后再新建', 409, { error: 'x', code: 'active' });
      if (mode === 'maintenance') throw new ApiError('计算服务正在重启', 503, { error: 'x', code: 'maintenance' });
      throw new ApiError('任务连接中断', 0);
    },
  });
  const input = { electrode_counts: [8], radii_mm: [35], regions: [AL_AR] };
  assert.equal(await harness.act(state => state.create(input)), false);
  assert.equal(harness.current.error, '另一个扫描正在运行；请等待它完成或取消后再新建'); assert.equal(harness.current.uncertain, false);
  mode = 'maintenance';
  await harness.act(state => state.create(input));
  assert.equal(harness.current.error, '计算服务正在重启'); assert.equal(harness.current.uncertain, false);
  mode = 'lost';
  await harness.act(state => state.create(input));
  assert.equal(harness.current.uncertain, true);
  const { SWEEP_UNCERTAIN } = loadUI('features/design/use-sweeps.ts');
  assert.equal(harness.current.error, SWEEP_UNCERTAIN);
  await harness.act(state => state.create(input));
  assert.equal(writes().length, 3, 'no write while the outcome is unknown');
  await harness.act(state => state.reload());
  await harness.waitFor(state => !state.uncertain);
  assert.equal(harness.current.error, '');
  assert.doesNotMatch(translateText(SWEEP_UNCERTAIN, 'en'), CHINESE);
});

void test('a damaged sweep is shown with delete, a missing one leaves the address, three failed polls stop polling, and a poll that recovers clears only its own error', async t => {
  const { harness: damaged, writes } = await sweepHook(t, { readSweep: async () => { throw new ApiError('扫描记录未通过完整性检查', 409, { code: 'damaged' }); } }, SWEEP);
  await damaged.waitFor(state => state.unreadable !== null);
  assert.equal(damaged.current.unreadable, '扫描记录未通过完整性检查'); assert.equal(damaged.current.loading, false);
  await damaged.act(state => state.remove());
  assert.deepEqual(writes().map(call => [call.name, call.args[0]]), [['deleteSweep', SWEEP]]);
  const missing = await sweepHook(t, { readSweep: async () => { throw new ApiError('扫描不存在', 404, { code: 'missing' }); } }, SWEEP);
  await missing.harness.waitFor(state => state.error === '扫描不存在');
  assert.deepEqual(missing.selections, [null]);
  let reads = 0;
  const failing = await sweepHook(t, { readSweep: async id => { if (++reads === 1) return view('running', { id }); throw new ApiError('任务连接中断', 0); } }, SWEEP);
  await failing.harness.waitFor(state => state.connection === 'blocked');
  await new Promise(resolve => setTimeout(resolve, 80));
  assert.equal(reads, 1 + sweeps.SWEEP_MAX_FAILURES);
  await failing.harness.act(state => state.reload());
  await failing.harness.waitFor(() => reads > 1 + sweeps.SWEEP_MAX_FAILURES);
  // A poll that fails once and then reads the sweep again (a restart shorter than three polls) clears its error.
  const answers = [];
  const polled = async () => { const next = deferred(); answers.push(next); return next.promise; };
  const lost = () => new ApiError('任务连接中断', 0);
  let first = true;
  const recovering = await sweepHook(t, { readSweep: async id => (first ? (first = false, view('running', { id })) : polled()) }, SWEEP);
  await recovering.harness.waitFor(() => answers.length === 1);
  answers[0].reject(lost());
  await recovering.harness.waitFor(state => state.connection === 'reconnecting' && state.error === '任务连接中断' && answers.length === 2);
  answers[1].resolve(view('completed', { revision: 2 }));
  await recovering.harness.waitFor(state => state.sweep?.status === 'completed');
  assert.equal(recovering.harness.current.connection, 'connected'); assert.equal(recovering.harness.current.error, '');
  // A refused write keeps its message when the next poll succeeds, and an unknown outcome keeps its own through a
  // failed poll and a good one, until the list is read again.
  answers.length = 0; first = true;
  const refusing = await sweepHook(t, {
    readSweep: async id => (first ? (first = false, view('running', { id })) : polled()),
    cancelSweep: async () => { throw new ApiError('扫描已结束', 409, { error: 'x', code: 'finished' }); },
    resumeSweep: async () => { throw lost(); },
  }, SWEEP);
  await refusing.harness.waitFor(() => answers.length === 1);
  await refusing.harness.act(state => state.cancel());
  assert.equal(refusing.harness.current.error, '扫描已结束');
  answers[0].resolve(view('running', { revision: 2 }));
  await refusing.harness.waitFor(state => state.sweep?.revision === 2 && answers.length === 2);
  assert.equal(refusing.harness.current.error, '扫描已结束');
  await refusing.harness.act(state => state.resume());
  const { SWEEP_UNCERTAIN } = loadUI('features/design/use-sweeps.ts');
  assert.equal(refusing.harness.current.uncertain, true); assert.equal(refusing.harness.current.error, SWEEP_UNCERTAIN);
  answers[1].reject(lost());
  await refusing.harness.waitFor(state => state.connection === 'reconnecting' && answers.length === 3);
  assert.equal(refusing.harness.current.error, SWEEP_UNCERTAIN);
  answers[2].resolve(view('running', { revision: 3 }));
  await refusing.harness.waitFor(state => state.sweep?.revision === 3 && state.connection === 'connected');
  assert.equal(refusing.harness.current.error, SWEEP_UNCERTAIN);
});

void test('the draft previews its input after a pause, only for 1 to 500 combinations, and a shared noise model allows only the area prior', async t => {
  const previews = [];
  let answer = async () => previewOf();
  const seed = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 8, data_prior: prior };
  const harness = await createHookHarness({ filename: new URL('../features/design/use-sweeps.ts', import.meta.url), exportName: 'useSweepDraft',
    imports: { ...sweeps, ApiError, previewSweep: async (input, signal) => { previews.push(input); return answer(input, signal); } }, args: [seed] });
  t.after(() => harness.dispose());
  await harness.flush();
  assert.equal(harness.current.draft, null); assert.equal(harness.current.preview.phase, 'idle'); assert.equal(harness.current.block, null);
  await harness.act(state => state.start());
  // Three seeds by default (plan 0005 slice 12): three runs of the one combination.
  assert.deepEqual(harness.current.draft.priors, [prior]); assert.equal(harness.current.draft.seeds, 3); assert.equal(harness.current.count, 3);
  assert.equal(harness.current.canAddAreaPrior, true); assert.equal(harness.current.canAddSeedPrior, false); assert.equal(harness.current.canAddRegionSet, false);
  await harness.waitFor(state => state.preview.phase === 'ready');
  assert.equal(previews.length, 1); assert.equal('title' in previews[0], false);
  assert.deepEqual(previews[0], { electrode_counts: [8], radii_mm: [35], regions: [AL_AR], data_priors: [prior], seed_indices: [0, 1, 2] });
  // One seed: the input of slice 11, previewed again.
  await harness.act(state => state.setSeeds(1));
  assert.equal(harness.current.count, 1);
  await harness.waitFor(() => previews.length === 2);
  assert.deepEqual(previews[1], { electrode_counts: [8], radii_mm: [35], regions: [AL_AR], data_priors: [prior] });
  await harness.waitFor(state => state.preview.phase === 'ready');
  // A title does not change the runs, so no new preview.
  await harness.act(state => state.setTitle('Ear sweep'));
  await new Promise(resolve => setTimeout(resolve, 40)); await harness.flush();
  assert.equal(previews.length, 2); assert.equal(harness.current.input.title, 'Ear sweep');
  // More axes: one preview of the new input; the service's refusal of the settings (400) becomes the block.
  const RADII = '半径列表须为15–80 mm（步长5 mm）中的1–14个值';
  answer = async () => { throw new ApiError(RADII, 400, { code: 'bad_request' }); };
  await harness.act(state => { state.toggleElectrodeCount(16); state.toggleRadius(40); state.addAreaPrior(); });
  assert.equal(harness.current.count, 8);
  await harness.waitFor(state => state.preview.phase === 'refused');
  assert.equal(previews.length, 3); assert.equal(harness.current.block, RADII);
  // The service previews a sweep without a combination it can compute (200) and refuses to create it: the page blocks
  // with the same message (NONE_RUNNABLE of radius_sweeps.py) before asking.
  answer = async () => ({ ...previewOf(), counts: { total: 6, invalid: 0, refused: 6, pending: 0, stored: 0 } });
  await harness.act(state => state.toggleRadius(45));
  assert.equal(harness.current.count, 12);
  await harness.waitFor(state => state.preview.phase === 'ready');
  assert.equal(previews.length, 4); assert.equal(harness.current.block, sweeps.SWEEP_NONE_RUNNABLE);
  assert.equal(sweeps.SWEEP_NONE_RUNNABLE, '所有组合都无法计算（配置无效或超出容量）；请调整取值');
  assert.equal(sweeps.previewRefusal(previewOf()), null);
  // No region set: nothing to preview, and the empty axis blocks.
  await harness.act(state => state.removeRegionSet(0));
  assert.equal(harness.current.count, 0); assert.equal(harness.current.preview.phase, 'idle'); assert.equal(harness.current.block, sweeps.SWEEP_EMPTY_AXIS);
  assert.equal(harness.current.canAddRegionSet, true);
  await new Promise(resolve => setTimeout(resolve, 40));
  assert.equal(previews.length, 4);
  // A noise model on the page: the priors are locked to the area prior and the input has none.
  const noisy = await createHookHarness({ filename: new URL('../features/design/use-sweeps.ts', import.meta.url), exportName: 'useSweepDraft',
    imports: { ...sweeps, ApiError, previewSweep: async () => previewOf() }, args: [{ ...seed, data_prior: undefined, noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } }] });
  t.after(() => noisy.dispose());
  await noisy.act(state => state.start());
  assert.equal(noisy.current.priorsLocked, true); assert.equal(noisy.current.canAddAreaPrior, false); assert.equal(noisy.current.canAddSeedPrior, false);
  assert.equal('data_priors' in noisy.current.input, false); assert.deepEqual(noisy.current.input.noise_model, { kind: 'spatial', rho: 0.5, length_mm: 20 });
  // Without a search on the page there is nothing to seed.
  const none = await createHookHarness({ filename: new URL('../features/design/use-sweeps.ts', import.meta.url), exportName: 'useSweepDraft',
    imports: { ...sweeps, ApiError, previewSweep: async () => previewOf() }, args: [null] });
  t.after(() => none.dispose());
  await none.act(state => state.start());
  assert.equal(none.current.draft, null); assert.equal(none.current.input, null);
});

// --- Rendering, messages, client and page -----------------------------------------------------------------------

void test('the sweep section renders in both languages, and English has no Chinese text', () => {
  const { SweepSection, SweepDirectory, SweepDraftForm, SweepDetail, SWEEP_INTRO, SWEEP_PRIORS_LOCKED, previewSummaryLine, sweepSeedHint } = loadUI('features/design/sweep-section.tsx');
  assert.equal(sweepSeedHint({ editing: false, hasChoice: true, spacingOk: true }), '新建每区半径约束方案后才能新建扫描。');
  assert.equal(sweepSeedHint({ editing: true, hasChoice: false, spacingOk: true }), '请先选择与区域数量兼容的位置组合。');
  assert.equal(sweepSeedHint({ editing: true, hasChoice: true, spacingOk: false }), '请先修正电极直径与边缘间隙。');
  assert.equal(sweepSeedHint({ editing: true, hasChoice: true, spacingOk: true }), null);
  const entries = [entry(view('running')), entry(view('completed', { id: OTHER, title: 'Ear sweep' })), { id: '0b1c2d3e-4f50-4a61-8b72-93a4b5c6d7ea', status: 'unreadable' }];
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const section = render(SweepSection, { seed: request(8, 35), seedHint: null, selectedId: null, onSelect() {}, ar: 90 }, locale);
    assert.match(section, /aria-labelledby="design-sweeps"/);
    assert.ok(text(section).includes(tr('布局扫描')) && text(section).includes(tr(SWEEP_INTRO)), locale);
    const hint = render(SweepSection, { seed: null, seedHint: sweepSeedHint({ editing: false, hasChoice: false, spacingOk: true }), selectedId: null, onSelect() {}, ar: 90 }, locale);
    assert.match(hint, /data-sweep-new[^>]*disabled=""|disabled=""[^>]*data-sweep-new/); assert.match(hint, /data-sweep-seed-hint/);
    const directory = render(SweepDirectory, { entries, listed: true, selectedId: OTHER, onOpen() {} }, locale), listed = text(directory);
    assert.ok(listed.includes('Ear sweep') && listed.includes(tr('布局扫描')) && listed.includes(tr('扫描记录无法读取')) && listed.includes('4/5'), locale);
    assert.match(directory, new RegExp(`aria-current="true"[^>]*data-sweep-entry="${OTHER}"|data-sweep-entry="${OTHER}"[^>]*aria-current="true"`));
    const empty = render(SweepDirectory, { entries: [], listed: true, selectedId: null, onOpen() {} }, locale);
    assert.match(empty, /data-sweep-directory="empty"/);
    const ready = render(SweepDraftForm, { controller: draftController({ preview: { phase: 'ready', preview: previewOf() }, draft: { ...draftController().draft, priors: [null, prior] } }), busy: false, disabled: false, onCreate() {} }, locale);
    const form = text(ready);
    assert.equal([...ready.matchAll(/data-sweep-k="/g)].length, 7); assert.equal([...ready.matchAll(/data-sweep-radius="/g)].length, 14);
    assert.match(ready, /aria-pressed="true"[^>]*data-sweep-k="16"/); assert.match(ready, /aria-pressed="false"[^>]*data-sweep-k="12"/);
    assert.ok(form.includes(tr(previewSummaryLine({ pending: 5, stored: 1, refused: 1, invalid: 0 }))), locale);
    assert.ok(form.includes(tr(sweeps.priorLabel(prior))) && form.includes(tr(sweeps.AREA_PRIOR_LABEL)), locale);
    for (const label of sweeps.sharedLabels({ min_spacing_mm: 10 })) assert.ok(form.includes(tr(label)), `${locale} ${label}`);
    assert.ok(form.includes('AL + AR'), locale);
    // The seed chips (plan 0005 slice 12): 1 (seed 0) or 3 (seeds 0–2), 3 chosen; the shared settings never list a seed.
    assert.equal([...ready.matchAll(/data-sweep-seeds="/g)].length, 2);
    assert.match(ready, /aria-pressed="true"[^>]*data-sweep-seeds="3"/); assert.match(ready, /aria-pressed="false"[^>]*data-sweep-seeds="1"/);
    for (const label of ['搜索种子数', sweeps.SWEEP_SEED_LABELS[1], sweeps.SWEEP_SEED_LABELS[3]]) assert.ok(form.includes(tr(label)), `${locale} ${label}`);
    assert.doesNotMatch(ready.match(/<div[^>]*data-sweep-shared[\s\S]*?<\/ul>/)[0], /seed|种子/i);
    const locked = render(SweepDraftForm, { controller: draftController({ priorsLocked: true, shared: { noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } } }), busy: false, disabled: false, onCreate() {} }, locale);
    assert.match(locked, /data-sweep-priors="locked"/); assert.ok(text(locked).includes(tr(SWEEP_PRIORS_LOCKED)), locale);
    assert.ok(text(locked).includes(tr('空间相关噪声 ρ=0.5，L=20 mm')), locale);
    const field = { objective_mode: 'field' };
    const fieldDraft = render(SweepDraftForm, { controller: draftController({ shared: field }), busy: false, disabled: false, onCreate() {} }, locale);
    const fieldDetail = render(SweepDetail, { sweep: view('completed', { input: { ...view().input, ...field } }), ar: 90,
      busy: false, disabled: false, connection: 'connected', onClose() {}, onDelete() {} }, locale);
    for (const html of [fieldDraft, fieldDetail]) {
      assert.ok(text(html).includes(tr('重建保留率优先')), locale);
      assert.ok(!text(html).includes(tr('下尾极小极大（默认）')), locale);
      if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
    }
    for (const preview of [{ phase: 'checking' }, { phase: 'error', message: '扫描预览无法读取' }]) {
      const html = render(SweepDraftForm, { controller: draftController({ preview }), busy: false, disabled: false, onCreate() {} }, locale);
      assert.match(html, new RegExp(`data-sweep-preview="${preview.phase}"`));
      if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
    }
    if (locale === 'en') for (const html of [section, hint, directory, empty, ready, locked]) assert.doesNotMatch(text(html), CHINESE);
  }
  // Labels of region sets and priors.
  assert.equal(sweeps.regionSetLabel({ mode: 'preset', mask_codes: ['AR', 'AL'] }), 'AL + AR');
  assert.equal(translateText(sweeps.regionSetLabel({ mode: 'whole_surface', region_count: 2 }), 'en'), 'Whole-head candidate surface · 2 regions');
  assert.equal(translateText(sweeps.regionSetTitle(AL_AR), 'en'), translateText(MASK_NAMES.AL, 'en') + ' + ' + translateText(MASK_NAMES.AR, 'en'));
  assert.equal(sweeps.priorLabel(null), '面积先验'); assert.equal(sweeps.priorLabel(prior), SCENARIO_PRIOR_PRESETS[0].label);
  assert.equal(translateText(sweeps.priorLabel({ region_gain: [1, 1, 1, 1, 1, 1, 2], rho: 0.3, length_mm: 20 }), 'en'), 'Data prior (noise ρ=0.3, L=20 mm)');
  assert.equal(translateText(previewSummaryLine({ pending: 5, stored: 1, refused: 1, invalid: 0 }), 'en'), '5 to run (1 already stored, read directly) · 1 over capacity · 0 invalid');
  for (const label of [...Object.values(sweeps.SWEEP_STATUS_LABELS), ...Object.values(sweeps.SWEEP_RUN_STATUS_LABELS), ...Object.values(sweeps.SWEEP_CURRENT_LABELS),
    ...Object.values(sweeps.CAPACITY_CELL_LABELS), ...Object.values(sweeps.RUN_SOURCE_LABELS), sweeps.SWEEP_EMPTY_AXIS, sweeps.AREA_PRIOR_LABEL])
    assert.doesNotMatch(translateText(label, 'en'), CHINESE, label);
  // Chinese keeps every label as written (no catalog entry rewrites it).
  for (const label of [...Object.values(sweeps.SWEEP_RUN_STATUS_LABELS), ...Object.values(sweeps.RUN_SOURCE_LABELS)]) assert.equal(translateText(label, 'zh-CN'), label);
});

void test('the service messages of the sweep schema and store translate to English', () => {
  const messages = [];
  for (const file of ['src/eeglayoutlab/schemas/radius_sweep.py', 'src/eeglayoutlab/server/radius_sweeps.py']) {
    const found = Object.values(constants(file)).filter(value => /[㐀-鿿]/.test(value));
    assert.ok(found.length >= (file.endsWith('radius_sweep.py') ? 10 : 8), file);
    messages.push(...found.map(value => value.replace(/\{[a-z_]*\}/g, '12')));
  }
  for (const message of [...messages, '计算服务正在重启']) {
    const english = translateText(message, 'en');
    assert.doesNotMatch(english, CHINESE, message); assert.doesNotMatch(english, /\{\{\d/, message);
    assert.equal(translateText(message, 'zh-CN'), message);
  }
  assert.equal(translateText('布局扫描', 'en'), 'Layout sweep');
});

// --- Batch 3: the runs' time limit ---------------------------------------------------------------------------------

void test('a sweep sends the viewer time limit after its settings, marks the runs it cut and links neither page for them', () => {
  const input = sweeps.sweepInput(sweeps.sweepDraftFrom(request(16, 35)), {});
  assert.equal(JSON.stringify(sweeps.sweepWithTimeLimit(input, 300)), JSON.stringify(input).slice(0, -1) + ',"time_limit_seconds":300}');
  assert.deepEqual(sweeps.sweepWithTimeLimit(input, 135), input); assert.deepEqual(sweeps.sweepWithTimeLimit(input, 29), input);
  assert.deepEqual(sweeps.sweepWithTimeLimit({ ...input, time_limit_seconds: 600 }, 135), input);
  assert.deepEqual(sweeps.previewBody({ ...input, time_limit_seconds: 300 }), input);
  assert.equal(sweeps.sweepTimeLimitOf(input), 135); assert.equal(sweeps.sweepTimeLimitOf({ ...input, time_limit_seconds: 300 }), 300);
  // The service keeps the field last and names deadline_reached last in a run's summary (radius_sweep.py, radius_sweeps.py).
  assert.match(python('src/eeglayoutlab/schemas/radius_sweep.py'), /'time_limit_seconds'/);
  assert.match(python('src/eeglayoutlab/server/radius_sweeps.py'), /'minimum_chord_distance_mm', 'elapsed_seconds', 'deadline_reached'\)/);
  // A cut run: completed with a summary, but its result is in no library, so neither page can open it.
  const cut = run(0, 8, 30, 'completed', { summary: summary(0.61, { deadline_reached: true }), message: '已达到时间上限：结果为截至此时的最佳布局，未写入结果库；可提高时间上限后重新提交' });
  const kept = run(1, 8, 35, 'completed', { summary: summary(0.62, { deadline_reached: false }) });
  assert.deepEqual([sweeps.runDeadline(cut), sweeps.runDeadline(kept), sweeps.runDeadline(sixRuns()[0]), sweeps.runDeadline({ summary: null })], [true, false, false, false]);
  assert.deepEqual(sweeps.runLinks(cut, 90, SWEEP), { layout: null, design: null });
  assert.equal(sweeps.runLinks(kept, 90).layout, `/layout?id=${keyOf(1)}&ar=90`);
  const seeds = [0, 1, 2].map(seed => ({ ...cut, index: seed, key: keyOf(seed), axes: { ...cut.axes, seed_index: seed }, summary: summary(0.6, { deadline_reached: seed === 1 }) }));
  assert.deepEqual(sweeps.combinationLinks(sweeps.sweepCombinations(seeds)[0], 90).layouts.map(link => link.seed), [0, 2]);
  const { SweepResultsTable } = loadUI('features/design/sweep-results-table.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(SweepResultsTable, { runs: [cut, kept], input: view().input, ar: 90, sweepId: SWEEP }, locale), visible = text(html);
    assert.equal([...html.matchAll(/data-sweep-deadline/g)].length, 1);
    assert.match(html, /data-sweep-run="0"[\s\S]*?data-sweep-deadline[\s\S]*?data-sweep-run="1"/);
    assert.ok(visible.includes(tr(sweeps.SWEEP_DEADLINE_MARK)), locale);
    assert.equal([...html.matchAll(/href="\/layout\?id=/g)].length, 1);
    // With seeds, the combination lists its cut seed with the mark.
    const combined = render(SweepResultsTable, { runs: seeds, input: { ...view().input, seed_indices: [0, 1, 2] }, ar: 90, sweepId: SWEEP }, locale);
    assert.match(combined, /data-sweep-seed-status="1"[\s\S]*?data-sweep-deadline/);
    assert.equal([...combined.matchAll(/data-sweep-deadline/g)].length, 1);
    if (locale === 'en') for (const value of [html, combined]) assert.doesNotMatch(text(value), CHINESE);
  }
});

void test('a run the time limit cut before it built a layout is marked by its message and links neither page', () => {
  // Batch 3 review: a cut no_layout run has no summary; the service gives it DEADLINE_MESSAGE (radius_sweeps._terminal).
  const message = /^DEADLINE_MESSAGE = '([^']+)'$/m.exec(python('src/eeglayoutlab/jobs/kinds.py'))[1];
  const cut = run(0, 8, 30, 'no_layout', { message });
  const plain = run(1, 8, 35, 'no_layout', { message: '本次预算未构造出完整布局' });
  const failed = run(2, 8, 40, 'failed', { message });
  assert.deepEqual([cut, plain, failed].map(sweeps.runDeadline), [true, false, false]);
  assert.deepEqual(sweeps.runLinks(cut, 90, SWEEP), { layout: null, design: null });
  assert.deepEqual(sweeps.runLinks(plain, 90), { layout: null, design: `/design?saved=${keyOf(1)}&ar=90` });
  const { SweepResultsTable } = loadUI('features/design/sweep-results-table.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(SweepResultsTable, { runs: [cut, plain], input: view().input, ar: 90, sweepId: SWEEP }, locale);
    assert.match(html, /data-sweep-run="0"[\s\S]*?data-sweep-deadline[\s\S]*?data-sweep-run="1"/);
    assert.equal([...html.matchAll(/data-sweep-deadline/g)].length, 1);
    assert.equal([...html.matchAll(/href="\/design\?saved=/g)].length, 1);
    assert.ok(!html.includes(`saved=${keyOf(0)}`));
    if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
  }
});

void test('the sweep form and the run panel show the viewer time limit, and the detail shows a sweep limit, in both languages', () => {
  const { SweepDraftForm, SweepDetail, TIME_LIMIT_DETAIL } = loadUI('features/design/sweep-section.tsx');
  const panel = loadUI('components/local-compute-panel.tsx');
  const control = { limit: 300, text: '300', change() {}, settle() {} };
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const form = render(SweepDraftForm, { controller: draftController(), busy: false, disabled: false, onCreate() {}, timeLimit: control }, locale);
    assert.match(form, /data-sweep-time-limit="300"/);
    const field = form.match(/<input id="sweep-time-limit"[^>]*>/)[0];
    for (const attribute of ['type="number"', 'min="30"', 'max="900"', 'step="5"', 'value="300"', 'data-time-limit="300"']) assert.ok(field.includes(attribute), attribute);
    for (const value of [panel.TIME_LIMIT_LABEL, panel.TIME_LIMIT_HINT, sweeps.SWEEP_TIME_LIMIT_NOTE]) assert.ok(text(form).includes(tr(value)), `${locale} ${value}`);
    assert.doesNotMatch(render(SweepDraftForm, { controller: draftController(), busy: false, disabled: false, onCreate() {} }, locale), /time-limit/);
    // A value the field refuses is marked, and the last valid limit stays.
    const typed = render(panel.TimeLimitField, { id: 'local-compute-time-limit', control: { ...control, text: '12' } }, locale);
    const typedField = typed.match(/<input id="local-compute-time-limit"[^>]*>/)[0];
    for (const attribute of ['value="12"', 'data-time-limit="300"', 'aria-invalid="true"']) assert.ok(typedField.includes(attribute), attribute);
    const detail = name => render(SweepDetail, { sweep: view('completed', name ? { input: { ...view().input, time_limit_seconds: 300 } } : {}), ar: 90, busy: false,
      disabled: false, connection: 'connected', onCancel() {}, onResume() {}, onDelete() {}, onReload() {}, onClose() {} }, locale);
    assert.match(detail(true), /data-sweep-time-limit="300">300</); assert.match(detail(false), /data-sweep-time-limit="135">135</);
    assert.ok(text(detail(true)).includes(tr(TIME_LIMIT_DETAIL)), locale);
    if (locale === 'en') for (const value of [form, typed, detail(true)]) assert.doesNotMatch(text(value), CHINESE);
  }
  // The panel's texts and the service's messages about the limit translate fully.
  const service = [constants('src/eeglayoutlab/jobs/kinds.py').DEADLINE_MESSAGE, constants('src/eeglayoutlab/jobs/queue.py').VIEW_DEADLINE_UNSAVED,
    constants('src/eeglayoutlab/schemas/radius_search.py').TIME_LIMIT];
  assert.equal(service.filter(Boolean).length, 3);
  for (const value of [panel.PANEL_LIMITS, panel.PANEL_DEADLINE, panel.TIME_LIMIT_LABEL, panel.TIME_LIMIT_HINT, sweeps.SWEEP_DEADLINE_MARK, sweeps.SWEEP_TIME_LIMIT_NOTE,
    TIME_LIMIT_DETAIL, ...service]) {
    assert.doesNotMatch(translateText(value, 'en'), CHINESE, value); assert.equal(translateText(value, 'zh-CN'), value);
  }
  assert.equal(translateText(panel.TIME_LIMIT_LABEL, 'en'), 'Time limit (s)');
  assert.ok(!panel.PANEL_LIMITS.includes('180'));
});

void test('the client sends the session token on every write, checks what the service answers and refuses a malformed id', async t => {
  const requests = [];
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  let answers = {};
  t.mock.method(globalThis, 'fetch', async (url, options = {}) => {
    if (url === '/api/local-compute/health') return json({ token: 't'.repeat(43) });
    requests.push({ url, method: options.method ?? 'GET', token: new Headers(options.headers).get('X-EEG-Compute-Token'), body: options.body ?? null });
    return answers[`${options.method ?? 'GET'} ${url}`] ?? json({ error: 'Unexpected' }, 500);
  });
  const base = client.SWEEP_BASE;
  answers = {
    [`GET ${base}`]: json({ schema: 'eeglayoutlab-radius-sweeps/1', sweeps: [entry(view()), { id: OTHER, status: 'unreadable' }] }),
    [`GET ${base}/${SWEEP}`]: json({ sweep: view() }),
    [`POST ${base}/preview`]: json({ preview: previewOf() }),
    [`POST ${base}`]: json({ sweep: view() }, 201),
    [`POST ${base}/${SWEEP}/cancel`]: json({ sweep: view('cancelling') }),
    [`POST ${base}/${SWEEP}/resume`]: json({ sweep: view('running') }),
    [`DELETE ${base}/${SWEEP}`]: json({ deleted: SWEEP }),
  };
  const input = { electrode_counts: [8], radii_mm: [35], regions: [AL_AR] };
  assert.equal((await client.listSweeps()).length, 2);
  assert.equal((await client.readSweep(SWEEP)).id, SWEEP);
  assert.equal((await client.previewSweep(input)).runs.length, 6);
  assert.equal((await client.createSweep(input)).status, 'running');
  assert.equal((await client.cancelSweep(SWEEP)).status, 'cancelling');
  assert.equal((await client.resumeSweep(SWEEP)).status, 'running');
  assert.equal(await client.deleteSweep(SWEEP), SWEEP);
  assert.deepEqual(requests.map(item => `${item.method} ${item.url}`), [`GET ${base}`, `GET ${base}/${SWEEP}`, `POST ${base}/preview`, `POST ${base}`,
    `POST ${base}/${SWEEP}/cancel`, `POST ${base}/${SWEEP}/resume`, `DELETE ${base}/${SWEEP}`]);
  for (const item of requests) assert.equal(item.token, item.method === 'GET' ? null : 't'.repeat(43), item.url);
  assert.deepEqual(requests.slice(2, 4).map(item => JSON.parse(item.body)), [input, input]);
  assert.deepEqual(requests.slice(4, 6).map(item => item.body), ['{}', '{}']);
  assert.equal(requests[6].body, null);
  // A malformed id is refused before any request; a malformed or mismatched answer is an error.
  const sent = requests.length;
  for (const id of ['../x', SWEEP.toUpperCase(), '', SWEEP + '/cancel']) {
    for (const call of [client.readSweep, client.cancelSweep, client.resumeSweep, client.deleteSweep])
      await assert.rejects(call(id), error => error instanceof ApiError && error.message === client.SWEEP_ID_INVALID);
  }
  assert.equal(requests.length, sent);
  answers[`GET ${base}/${SWEEP}`] = json({ sweep: view('running', { id: OTHER }) });
  await assert.rejects(client.readSweep(SWEEP), error => error instanceof ApiError && error.status === 502);
  answers[`GET ${base}/${SWEEP}`] = json({ sweep: { ...view(), runs: [{ ...sixRuns()[1] }] } });
  await assert.rejects(client.readSweep(SWEEP), error => error.status === 502);
  answers[`GET ${base}/${SWEEP}`] = json({ sweep: { ...view(), status: 'draft' } });
  await assert.rejects(client.readSweep(SWEEP), error => error.status === 502);
  answers[`DELETE ${base}/${SWEEP}`] = json({ deleted: OTHER });
  await assert.rejects(client.deleteSweep(SWEEP), error => error.status === 502);
  // The service's refusal keeps its message and status.
  answers[`POST ${base}`] = json({ error: '另一个扫描正在运行；请等待它完成或取消后再新建', code: 'active' }, 409);
  await assert.rejects(client.createSweep(input), error => error.status === 409 && error.message === '另一个扫描正在运行；请等待它完成或取消后再新建');
  for (const message of ['扫描编号无效', '扫描记录格式无效', '扫描列表无法读取', '扫描无法读取', '扫描预览无法读取', '扫描无法创建', '扫描无法取消', '扫描无法继续', '扫描无法删除'])
    assert.doesNotMatch(translateText(message, 'en'), CHINESE, message);
  // The client goes through the task client only.
  assert.doesNotMatch(source('client/sweeps.ts'), /(?<![\w.$])fetch\(/);
});

async function designController(t, search) {
  const history = [];
  const apiJson = async url => {
    if (url === '/data/experiment_protocol_v2.json') return { anatomical_preset_matrix: { 2: [{ masks: ['AL', 'AR'] }] } };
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

void test('the design page shows its sweeps below the next step, keeps the selected sweep in its address and leaves its single search as it was', async t => {
  const workspace = source('features/design/design-workspace.tsx');
  const next = workspace.indexOf('id="design-next"'), section = workspace.indexOf('<SweepSection ');
  assert.ok(next > 0 && section > next, 'the sweep section follows the next step');
  assert.match(workspace, /<SweepSection seed=\{editing \? request : null\}[^>]*selectedId=\{sweepId\} onSelect=\{selectSweep\}/);
  assert.ok(workspace.includes("request ? <LocalComputePanel key={originId + ':editor'} request={request}"));
  const draft = '?draft=1&r=2&radius=35&mode=preset&masks=AL,AR&electrodes=8';
  const plain = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 8 };
  const { harness, history } = await designController(t, draft);
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify(plain));
  assert.equal(harness.current.sweepId, null); assert.doesNotMatch(harness.current.here, /sweep=/);
  // Selecting a sweep puts it last in the address; the search is unchanged; deselecting removes it.
  await harness.act(state => state.selectSweep(SWEEP));
  assert.match(harness.current.here, new RegExp(`&sweep=${SWEEP}$`)); assert.equal(history.at(-1), harness.current.here);
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify(plain));
  await harness.act(state => state.selectSweep(null));
  assert.doesNotMatch(harness.current.here, /sweep=/);
  // The address reopens it; anything but a lowercase UUID is no sweep.
  const { harness: reopened } = await designController(t, draft + '&sweep=' + SWEEP);
  assert.equal(reopened.current.sweepId, SWEEP); assert.equal(reopened.current.error, ''); assert.match(reopened.current.here, new RegExp(`sweep=${SWEEP}`));
  assert.equal(JSON.stringify(reopened.current.request), JSON.stringify(plain));
  for (const bad of ['x', SWEEP.toUpperCase(), SWEEP + '0']) {
    const { harness: ignored } = await designController(t, draft + '&sweep=' + encodeURIComponent(bad));
    assert.equal(ignored.current.sweepId, null, bad); assert.equal(ignored.current.error, '', bad); assert.doesNotMatch(ignored.current.here, /sweep=/, bad);
  }
});

void test('an invalid time-limit draft disables run submission, automatic calculation and sweep creation until settled', async () => {
  const { SweepDraftForm } = loadUI('features/design/sweep-section.tsx');
  for (const locale of ['zh-CN', 'en']) {
    for (const badControl of [
      { limit: 300, text: '12', valid: false, change() {}, settle() {} },
      { limit: 300, text: '', change() {}, settle() {} },
    ]) {
      const html = render(SweepDraftForm, { controller: draftController(), busy: false, disabled: false, onCreate() {}, timeLimit: badControl }, locale);
      assert.match(html, /data-sweep-create[^>]*disabled=""|disabled=""[^>]*data-sweep-create/);
      assert.match(html, /<input id="sweep-time-limit"[^>]*aria-invalid="true"/);
      if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
    }
    const validHtml = render(SweepDraftForm, { controller: draftController(), busy: false, disabled: false, onCreate() {}, timeLimit: { limit: 300, text: '300', valid: true, change() {}, settle() {} } }, locale);
    assert.doesNotMatch(validHtml, /data-sweep-create[^>]*disabled=""|disabled=""[^>]*data-sweep-create/);
  }
  const panelSrc = source('components/local-compute-panel.tsx');
  assert.match(panelSrc, /const valid = parseTimeLimit\(text\) !== null;\s*return \{ limit, text, valid, change, settle \};/);
  assert.match(panelSrc, /if \(!health \|\| connection !== 'ready' \|\| submitting \|\| busy \|\| unsupported \|\| refused \|\| !timeLimitValid\) return;/);
  assert.match(panelSrc, /if \(!automatic \|\| connection !== 'ready' \|\| unsupported \|\| refused \|\| !timeLimitValid \|\| busy/);
  assert.match(panelSrc, /disabled=\{busy \|\| submitting \|\| !!unsupported \|\| refused \|\| !timeLimitValid\}/);
  const sweepSrc = source('features/design/sweep-section.tsx');
  assert.match(sweepSrc, /if \(!timeLimit\.valid\) return;/);
  await Promise.resolve();
});

void test('sweep CSV and JSON exports preserve full precision, follow active sort, strip cut record keys and render bilingually', () => {
  const sweepExports = loadUI('lib/sweep-exports.ts');
  const { SweepResultsTable } = loadUI('features/design/sweep-results-table.tsx');
  assert.equal(sweepExports.SWEEP_EXPORT_SCHEMA, 'eeg-radius-sweep-export/1');
  assert.equal(sweepExports.SWEEP_RUNS_CSV_COLUMNS.length, 21);
  assert.equal(sweepExports.SWEEP_COMBINATIONS_CSV_COLUMNS.length, 38);
  assert.equal(sweepExports.sweepExportFilename(SWEEP, 'runs-csv'), 'sweep-0b1c2d3e-runs.csv');
  assert.equal(sweepExports.sweepExportFilename(SWEEP, 'combinations-csv'), 'sweep-0b1c2d3e-combinations.csv');
  assert.equal(sweepExports.sweepExportFilename(SWEEP, 'json'), 'sweep-0b1c2d3e.json');

  // A5: Only completed and no_layout runs (when not cut by deadline) carry a saved library record_key;
  // pre-assigned 64-hex keys on refused, pending, running, failed, cancelled, or invalid runs are stripped.
  for (const nonSavedStatus of ['refused', 'pending', 'running', 'failed', 'cancelled', 'invalid']) {
    assert.equal(
      sweepExports.sweepSavedRecordKey(run(9, 16, 35, nonSavedStatus, { key: keyOf(9) })),
      null,
      `expected null record_key for status=${nonSavedStatus}`,
    );
  }
  assert.equal(sweepExports.sweepSavedRecordKey(sixRuns()[0]), keyOf(0)); // completed
  assert.equal(sweepExports.sweepSavedRecordKey(sixRuns()[3]), keyOf(3)); // no_layout

  // Per-run CSV: sorted descending by field_relative, full floating-point precision, cut & unfinished runs omit record_key.
  const cutRun = run(6, 16, 40, 'completed', {
    key: keyOf(6),
    summary: summary(0.75, { deadline_reached: true }),
    worker_reused: true,
  });
  const failedRun = run(7, 24, 40, 'failed', { key: keyOf(7), message: '计算失败' });
  const allRuns = [...sixRuns(), cutRun, failedRun];
  const runsCsv = sweepExports.exportSweepRunsCsv(allRuns, view().input, {
    sweepId: SWEEP,
    sort: { key: 'field_relative', direction: 'descending' },
  });
  const runLines = runsCsv.trimEnd().split('\n');
  assert.match(runLines[0], /^# schema=eeg-radius-sweep-export\/1; view=runs; sweep_id=0b1c2d3e-/);
  assert.equal(runLines[1], sweepExports.SWEEP_RUNS_CSV_COLUMNS.join(','));
  // First sorted row is cutRun (0.75), whose deadline_reached is true and record_key is empty!
  const firstCols = runLines[2].split(',');
  assert.equal(firstCols[0], '7'); // run_index = 6 + 1
  assert.equal(firstCols[9], 'true'); // deadline_reached
  assert.equal(firstCols[11], ''); // record_key strictly omitted for cut run
  assert.equal(firstCols[12], '0.75'); // field_relative
  // Third sorted row is run #1 (0.6286065249700595) with full precision preserved and valid record_key.
  const thirdCols = runLines[4].split(',');
  assert.equal(thirdCols[0], '2');
  assert.equal(thirdCols[9], 'false');
  assert.equal(thirdCols[11], keyOf(1));
  assert.equal(thirdCols[12], '0.6286065249700595');
  // Tail rows without field_relative: no_layout (#4 -> index 3) keeps keyOf(3), while refused (#5), pending (#6), failed (#8) omit record_key.
  const byRunIdx = Object.fromEntries(runLines.slice(2).map((line) => [line.split(',')[0], line.split(',')]));
  assert.equal(byRunIdx['4'][8], 'no_layout');
  assert.equal(byRunIdx['4'][11], keyOf(3));
  assert.equal(byRunIdx['5'][8], 'refused');
  assert.equal(byRunIdx['5'][11], '');
  assert.equal(byRunIdx['6'][8], 'pending');
  assert.equal(byRunIdx['6'][11], '');
  assert.equal(byRunIdx['8'][8], 'failed');
  assert.equal(byRunIdx['8'][11], '');

  const allRunsJson = JSON.parse(sweepExports.exportSweepJson(allRuns, view().input, { sweepId: SWEEP }));
  assert.equal(allRunsJson.runs[3].record_key, keyOf(3)); // no_layout
  assert.equal(allRunsJson.runs[4].record_key, null); // refused
  assert.equal(allRunsJson.runs[5].record_key, null); // pending
  assert.equal(allRunsJson.runs[6].record_key, null); // cut completed
  assert.equal(allRunsJson.runs[7].record_key, null); // failed

  // Multi-seed combination CSV: splits mean / min / max into separate numeric columns and strips cut/failed/pending seed keys.
  const seeded = seedRuns().map((item) =>
    item.index === 1 ? { ...item, summary: { ...item.summary, deadline_reached: true } } : item,
  );
  const comboCsv = sweepExports.exportSweepCombinationsCsv(seeded, seedInput, {
    sweepId: SWEEP,
    sort: { key: 'localization_relative', direction: 'descending' },
  });
  const comboLines = comboCsv.trimEnd().split('\n');
  assert.match(comboLines[0], /^# schema=eeg-radius-sweep-export\/1; view=combinations; .*seeds=0\|1\|2/);
  assert.equal(comboLines[1], sweepExports.SWEEP_COMBINATIONS_CSV_COLUMNS.join(','));
  assert.equal(comboLines.length, 2 + 4);
  // Combo index 0 (run_index 1..3 -> combo_index 1) is sorted 3rd by localization_relative descending; seed 1 was cut so record_keys keeps seeds 0 and 2 only.
  const combo0Cols = comboLines[4].split(',');
  assert.equal(combo0Cols[0], '1');
  assert.equal(combo0Cols[7], '3'); // seeds_completed
  assert.equal(combo0Cols[8], '3'); // seeds_total
  assert.equal(combo0Cols[9], '0|1|2');
  assert.equal(combo0Cols[10], `${keyOf(0)}|${keyOf(2)}`);

  // JSON export contains metadata, runs (with cut/failed/pending record_key null) and combinations.
  const exportedJson = JSON.parse(
    sweepExports.exportSweepJson(seeded, seedInput, { sweepId: SWEEP, meta: view('completed', { title: 'Ear sweep' }, seeded) }),
  );
  assert.equal(exportedJson.schema, 'eeg-radius-sweep-export/1');
  assert.equal(exportedJson.id, SWEEP);
  assert.equal(exportedJson.title, 'Ear sweep');
  assert.equal(exportedJson.runs[1].deadline_reached, true);
  assert.equal(exportedJson.runs[1].record_key, null);
  assert.equal(exportedJson.runs[0].record_key, keyOf(0));
  assert.equal(exportedJson.runs[5].status, 'failed');
  assert.equal(exportedJson.runs[5].record_key, null);
  assert.equal(exportedJson.runs[9].status, 'pending');
  assert.equal(exportedJson.runs[9].record_key, null);
  assert.equal(exportedJson.combinations.length, 4);
  assert.deepEqual(exportedJson.combinations[0].record_keys, [keyOf(0), keyOf(2)]);

  // UI buttons render in both languages with zero Han leaks and disable when runs is empty.
  for (const locale of ['zh-CN', 'en']) {
    const html = render(SweepResultsTable, { runs: seeded, input: seedInput, ar: 75, sweepId: SWEEP }, locale);
    assert.match(html, /data-sweep-export="csv"/);
    assert.match(html, /data-sweep-export="json"/);
    assert.doesNotMatch(html, /data-sweep-export="csv"[^>]*disabled=""/);
    const emptyHtml = render(SweepResultsTable, { runs: [], input: seedInput, ar: 75, sweepId: SWEEP }, locale);
    assert.match(emptyHtml, /data-sweep-export="csv"[^>]*disabled=""|disabled=""[^>]*data-sweep-export="csv"/);
    assert.match(emptyHtml, /data-sweep-export="json"[^>]*disabled=""|disabled=""[^>]*data-sweep-export="json"/);
    if (locale === 'en') {
      assert.doesNotMatch(text(html), CHINESE);
      assert.doesNotMatch(text(emptyHtml), CHINESE);
      assert.ok(text(html).includes('Export sweep CSV') && text(html).includes('Export sweep JSON'));
    }
  }
});
