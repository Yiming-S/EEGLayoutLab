/**
 * Plan 0005 slice 15 in the interface: a radius search on another head. The request carries `head_id` as its last
 * member (absent for the Ernie template head) and never together with a data prior (decision K12); the design page
 * offers the heads, keeps the head in its address, reads it back from a saved record, shows the share of candidate
 * positions each region kept and the cross-head notes, and runs no sweep on a head (decision R2). Head-search records
 * are titled and grouped by their head, kept apart from Ernie's in "latest per condition", and left out of the editor
 * and signal simulation (decision L1). Every new text has its English.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, noiseModelId, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import * as spacing from '../lib/spacing.ts';
import { HEAD_DATA_PRIOR, headField, inCatalogOrder, isHeadId, jobDeadlineReached, parseHeadParam, parseSeedParam, requestHead, requestKey, requestSeedIndex, seedField, SEED_INDICES } from '../lib/local-compute.ts';
import * as headSearch from '../lib/head-search.ts';
import { dataPriorParam, parseDataPriorParam } from '../lib/data-prior.ts';
import { exactScenarioPreset } from '../lib/scenario-presets.ts';
import { comparisonLink, parseAR, REGION_COUNTS } from '../lib/lab-workflow.ts';
import { MASK_NAMES, recordConditionLabels, recordTitle } from '../lib/ui-language.ts';
import { DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots } from '../lib/placement-options.ts';
import { localizedRecordTitle } from '../lib/i18n/records.ts';
import { translateText } from '../lib/i18n/core.ts';
import { activeTaskLink, latestPerCondition } from '../lib/records-catalog.ts';
import { canSimulateRecord } from '../lib/local-library.ts';
import { canEditRecord } from '../lib/electrode-editor.ts';
import { conditionRank, evaluationLabels } from '../lib/layout-page.ts';
import { comparisonGroup } from '../lib/pareto.ts';
import { comparisonNotes } from '../lib/design-decision.ts';
import catalog from '../lib/i18n/catalog.json' with { type: 'json' };
import { createHookHarness } from './helpers/hook-harness.mjs';

const root = path.resolve(import.meta.dirname, '..');
const repository = path.resolve(root, '..');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;

// Compile interface modules in memory for static rendering, as check-personal-heads.mjs does.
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
const render = (component, props, locale) =>
  renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const entities = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'" };
const text = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ' ').replaceAll('简体中文', '')
  .replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');
const source = file => fs.readFileSync(path.join(root, file), 'utf8');

// --- Fixtures -------------------------------------------------------------------------------------------------------

const K8 = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 8 };
const PRIOR = normalizeDataPrior({ region_gain: [1.5, 1, 1, 1, 1, 1, 1], rho: 0.2, length_mm: 20 });
const PERSONAL = 'personal-0123456789ab';
// The share table of the K8 AL+AR 35 mm search on ixi002 (spec A2): AL 820/861, AR 764/835.
const PROVENANCE = { head_search: { schema: 'head-radius-search/1', head: { head_id: 'ixi002', table_id: 'd'.repeat(64), protocol: 'cross-head search' },
  spacing_mm: 4, share_floor: 0.8,
  candidates: { ernie_allowed: 4847, kept: 4703, kept_sha256: 'e'.repeat(64), dropped: { projection_over_10mm: 13, head_inadmissible: 0, outside_table: 0, spacing_cover: 131 }, spacing_conflict_pairs: 140 },
  regions: [{ site: 'AL', ernie_candidates: 861, kept_candidates: 820, share: 820 / 861 }, { site: 'AR', ernie_candidates: 835, kept_candidates: 764, share: 764 / 835 }],
  layout_on_head: { minimum_spacing_mm: 17.1, maximum_projection_mm: 3.2 } } };
const layout = { id: 'f'.repeat(24), xyzMm: Array.from({ length: 8 }, (_, index) => [index, 0, 0]), regionIndices: [0, 0, 0, 0, 1, 1, 1, 1],
  referenceXyzMm: [], regionPatchVertexIndices: [[1, 2], [3, 4]], candidateBankIndices: [], electrodeVertexIndices: [] };
const summaryOf = (id, request, extra = {}) => ({ id, dataset_id: 'cache', label: '2区 · AL + AR · 半径≤35 mm', region_count: 2, mode: 'preset', status: 'completed',
  compatible: true, request, radius_cap_mm: 35, spacing_mm: 4, finished_at: '2026-11-30T10:00:00Z',
  metrics: { field_relative: 0.6258903558216228, sensitivity_tail: 0.1935638752974996, localization_relative: 0.21703824213215728 }, geometry: null, ...extra });
const ERNIE = summaryOf('a'.repeat(64), K8), ON_HEAD = summaryOf('b'.repeat(64), { ...K8, head_id: 'ixi002' });
const ON_PERSONAL = summaryOf('c'.repeat(64), { ...K8, head_id: PERSONAL });

async function designController(t, search, records = []) {
  const history = [];
  const apiJson = async url => {
    if (url === '/data/experiment_protocol_v2.json') return { anatomical_preset_matrix: { 2: [{ masks: ['AL', 'AR'] }] } };
    throw new Error('Unexpected controller request: ' + url);
  };
  const readLibraryRecord = async id => {
    const record = records.find(item => item.id === id);
    if (!record) throw new Error('Unexpected record read');
    return { record };
  };
  const harness = await createHookHarness({
    filename: new URL('../features/design/use-design-controller.ts', import.meta.url), exportName: 'useDesignController',
    imports: {
      requestKey, inCatalogOrder, parseSeedParam, requestSeedIndex, seedField, SEED_INDICES, headField, parseHeadParam, jobDeadlineReached, exactScenarioPreset, ELECTRODE_COUNTS,
      MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, normalizeDataPrior, presetIdFor: noiseModelId, comparisonLink, parseAR, REGION_COUNTS, MASK_NAMES,
      DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots, dataPriorParam, parseDataPriorParam, apiJson, readLibraryRecord,
      saveRecordLabel: async () => { throw new Error('Unexpected record label'); }, ...spacing,
    },
    globals: { window: { location: { search }, matchMedia: () => ({ matches: false }), history: { replaceState: (_state, _title, href) => history.push(href) } } },
  });
  t.after(() => harness.dispose());
  await harness.waitFor(state => state.ready || state.error);
  return { harness, history };
}

// --- Request --------------------------------------------------------------------------------------------------------

void test('the request names a head as its last member and leaves it out for Ernie', () => {
  assert.deepEqual(headField(''), {});
  assert.deepEqual(headField('ixi002'), { head_id: 'ixi002' });
  // After the spacing and the seed index, whatever the input order; an Ernie request keeps its bytes.
  const full = { head_id: 'ixi002', seed_index: 2, min_spacing_mm: 10, ...K8 };
  assert.equal(requestKey(full), JSON.stringify({ ...K8, min_spacing_mm: 10, seed_index: 2, head_id: 'ixi002' }));
  assert.equal(requestKey(K8), JSON.stringify(K8));
  assert.equal(requestKey({ ...K8, head_id: '' }), JSON.stringify(K8));
  assert.notEqual(requestKey({ ...K8, head_id: 'ixi002' }), requestKey(K8));
  // The service's pattern and length: lower-case words joined by - or _, at most 40 characters.
  for (const [value, valid] of [['ixi002', true], ['ernie_xh', true], [PERSONAL, true], ['a'.repeat(40), true], ['a'.repeat(41), false],
    ['IXI002', false], ['ixi--002', false], ['-ixi', false], ['ixi002_', false], ['../ixi002', false], [2, false], ['', false]])
    assert.equal(isHeadId(value), valid, String(value));
  assert.equal(parseHeadParam(null), '');
  assert.equal(parseHeadParam(''), '');
  assert.equal(parseHeadParam('ixi035'), 'ixi035');
  assert.equal(parseHeadParam('IXI035'), null);
  assert.equal(requestHead({ head_id: 'ixi002' }), 'ixi002');
  assert.equal(requestHead({ head_id: 'Bad' }), '');
  assert.equal(requestHead(null), '');
  assert.equal(HEAD_DATA_PRIOR, '数据先验只用于Ernie模板头；在其他头模上搜索只用面积先验');
});

void test('the design page keeps the head in its address, reads it back from a record, and runs nothing with a data prior', async t => {
  const draft = '?draft=1&r=2&radius=35&mode=preset&masks=AL,AR&electrodes=8';
  const { harness, history } = await designController(t, draft);
  assert.equal(harness.current.head, '');
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify(K8));
  assert.doesNotMatch(harness.current.here, /head=/);
  // A head joins the request last, after the seed index, and the address after the seed.
  await harness.act(state => state.selectSeed(2));
  await harness.act(state => state.selectHead('ixi002'));
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify({ ...K8, seed_index: 2, head_id: 'ixi002' }));
  assert.match(harness.current.here, /&seed=2&head=ixi002$/);
  assert.equal(history.at(-1), harness.current.here);
  // Something that is not a head id changes nothing; Ernie removes the member and the parameter.
  await harness.act(state => state.selectHead('IXI002'));
  assert.equal(harness.current.head, 'ixi002');
  await harness.act(state => state.selectHead(''));
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify({ ...K8, seed_index: 2 }));
  assert.doesNotMatch(harness.current.here, /head=/);
  // The address reopens the head; an invalid one is refused as the other draft parameters are.
  const { harness: reopened } = await designController(t, draft + '&head=' + PERSONAL);
  assert.equal(reopened.current.error, '');
  assert.equal(JSON.stringify(reopened.current.request), JSON.stringify({ ...K8, head_id: PERSONAL }));
  assert.match(reopened.current.here, new RegExp(`head=${PERSONAL}`));
  const { harness: invalid } = await designController(t, draft + '&head=IXI002');
  assert.equal(invalid.current.error, headSearch.HEAD_DRAFT_INVALID);
  // A data prior with a head has no request (K12): nothing is looked up or run; the address keeps both.
  const { harness: refused } = await designController(t, draft + '&prior=' + dataPriorParam(PRIOR) + '&head=ixi002');
  assert.equal(refused.current.error, '');
  assert.equal(refused.current.request, null);
  assert.equal(refused.current.headPriorRefused, true);
  assert.match(refused.current.here, /&prior=[^&]+&electrodes=8&head=ixi002$/);
  await refused.act(state => state.selectHead(''));
  assert.equal(refused.current.headPriorRefused, false);
  assert.deepEqual(refused.current.request.data_prior, PRIOR);
  // A saved head search restores its head; the record's own request is the one looked up.
  const { harness: saved } = await designController(t, `?saved=${ON_HEAD.id}`, [{ ...ON_HEAD, layout, provenance: {} }]);
  assert.equal(saved.current.error, '');
  assert.equal(saved.current.head, 'ixi002');
  assert.equal(JSON.stringify(saved.current.request), JSON.stringify(ON_HEAD.request));
  // A new radius scheme from the record starts on Ernie, as at every other default.
  await saved.act(state => state.startRadius());
  assert.equal(saved.current.head, '');
  assert.equal(saved.current.request.head_id, undefined);
});

void test('a completed head search hides the editor and signal simulation and the page shows where its scores come from', async t => {
  const key = 'd'.repeat(64);
  const complete = async (harness, request) => {
    await harness.act(state => {
      state.setComputed({ status: 'completed', request, layout, metrics: ON_HEAD.metrics, geometry: null, provenance: PROVENANCE });
      state.setStatus({ id: 'job', key, request, status: 'completed', stage: 'done', progress: 1, message: '', result: null });
    });
  };
  const { harness: ernie } = await designController(t, '?draft=1&r=2&radius=35&mode=preset&masks=AL,AR&electrodes=8');
  await complete(ernie, K8);
  assert.deepEqual([ernie.current.savedId, ernie.current.editorId, ernie.current.receptionId, ernie.current.headSearch], [key, key, key, false]);
  const { harness: onHead } = await designController(t, '?draft=1&r=2&radius=35&mode=preset&masks=AL,AR&electrodes=8&head=ixi002');
  await complete(onHead, { ...K8, head_id: 'ixi002' });
  assert.deepEqual([onHead.current.savedId, onHead.current.editorId, onHead.current.receptionId, onHead.current.headSearch], [key, null, null, true]);
  assert.equal(onHead.current.result.provenance, PROVENANCE);
  const workspace = source('features/design/design-workspace.tsx');
  assert.ok(workspace.includes('<HeadSelect value={head} lists={headLists} priorRefused={headPriorRefused} onChange={selectHead} />'));
  assert.ok(workspace.includes('{editing && layout && request?.head_id && <HeadSearchNote head={request.head_id} provenance={result?.provenance} />}'));
  assert.ok(workspace.includes('headSearch ? HEAD_NEXT_STEP'));
  assert.ok(workspace.indexOf('<HeadSelect ') > workspace.indexOf('<EvaluationConditions '), 'the selector follows the noise model and the data prior');
});

void test('the limits text names the head a search scores on in place of the Ernie head, in both languages', () => {
  const { designLimitsText } = loadUI('features/design/design-workspace.tsx');
  const ernie = designLimitsText(4);
  assert.ok(ernie.includes(' · 单Ernie头模 · ') && designLimitsText(4, '') === ernie && designLimitsText(null, '') === ernie);
  const onHead = designLimitsText(4, 'ixi002');
  assert.equal(onHead, ernie.replace('单Ernie头模', '头模 ixi002（跨头协议）'));
  assert.equal(designLimitsText(10, PERSONAL), designLimitsText(10).replace('单Ernie头模', headSearch.headLimitsPart(PERSONAL)));
  assert.equal(translateText(onHead, 'zh-CN'), onHead);
  assert.equal(translateText(onHead, 'en'), translateText(ernie, 'en').replace('one Ernie head model', 'head model ixi002 (cross-head protocol)'));
  assert.match(translateText(designLimitsText(12, 'ixi035'), 'en'), /spacing of 12 mm · head model ixi035 \(cross-head protocol\) · nominal/);
  // One catalog entry, `design.` and the template's digest, whose English has no Chinese.
  const template = designLimitsText('{{0}}', '{{1}}');
  const entry = catalog[`design.${digest(template)}`];
  assert.equal(entry?.source, template);
  assert.doesNotMatch(entry.en, CHINESE);
  assert.ok(source('features/design/design-workspace.tsx').includes('{tx(designLimitsText(spacing, head))}'));
});

// --- Selector, notes and share table ---------------------------------------------------------------------------------

void test('the selector offers Ernie first, the packages, then the ready personal heads by label, in both languages', () => {
  const { HeadSelect } = loadUI('features/design/head-select.tsx');
  const lists = { heads: [{ head_id: 'ernie_xh', dataset: 'SimNIBS', subject: 'ernie' }, { head_id: 'ixi002', dataset: 'IXI', subject: 'IXI002' },
    { head_id: PERSONAL, dataset: '', subject: '', personal: true, label: '受试者甲' }], error: '' };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(HeadSelect, { value: '', lists, priorRefused: false, onChange() {} }, locale), shown = text(html);
    const options = [...html.matchAll(/<option value="([^"]*)"[^>]*>([^<]*)<\/option>/g)].map(match => [match[1], match[2]]);
    assert.deepEqual(options, [['', translateText('Ernie模板头（默认）', locale)], ['ernie_xh', 'ernie_xh · SimNIBS'], ['ixi002', 'ixi002 · IXI'],
      [PERSONAL, `受试者甲 · ${translateText('个人头模', locale)}`]]);
    assert.ok(shown.includes(translateText('头模', locale)));
    assert.doesNotMatch(html, /data-head-hint|data-head-prior-refused/);
    if (locale === 'en') assert.doesNotMatch(shown.replace('受试者甲', ''), CHINESE);
    // A head shows the protocol note; a head with a data prior shows the K12 refusal instead.
    const chosen = text(render(HeadSelect, { value: 'ixi002', lists, priorRefused: false, onChange() {} }, locale));
    assert.ok(chosen.includes(translateText(headSearch.headScoreNote('ixi002'), locale)) && chosen.includes(translateText(headSearch.HEAD_COMPARE_NOTE, locale)), locale);
    const refused = render(HeadSelect, { value: 'ixi002', lists, priorRefused: true, onChange() {} }, locale);
    assert.match(refused, /data-head-prior-refused/);
    assert.ok(text(refused).includes(translateText(HEAD_DATA_PRIOR, locale)));
    if (locale === 'en') {
      assert.ok(text(refused).includes('Data priors apply to the Ernie template head only; a search on another head uses the area prior only'));
      assert.doesNotMatch(text(refused).replace('受试者甲', ''), CHINESE);
    }
    // A head the lists do not hold (another workspace's, a list not read) is still the one shown, by its id.
    const missing = render(HeadSelect, { value: 'personal-ffffffffffff', lists: { heads: [], error: '头模列表读取失败' }, priorRefused: false, onChange() {} }, locale);
    assert.match(missing, /<option value="personal-ffffffffffff" selected="">personal-ffffffffffff · /);
    assert.ok(text(missing).includes(translateText('头模列表读取失败', locale)));
  }
  assert.deepEqual(headSearch.designHeadOptions([], 'ixi035'), [{ head_id: 'ixi035', dataset: '', subject: '' }]);
  assert.deepEqual(headSearch.designHeadOptions(lists.heads, 'ixi002'), lists.heads);
  assert.deepEqual(headSearch.designHeadOptions(lists.heads, ''), lists.heads);
});

void test('the share table reads the regions of the provenance, one decimal per share, and leaves out a malformed table', () => {
  assert.deepEqual(headSearch.headShareRows(PROVENANCE), PROVENANCE.head_search.regions);
  assert.deepEqual(headSearch.headShareRows(PROVENANCE).map(row => headSearch.shareText(row.share)), ['95.2%', '91.5%']);
  const free = { head_search: { regions: [{ site: 'whole_surface', ernie_candidates: 4847, kept_candidates: 4703, share: 4703 / 4847 }] } };
  assert.equal(headSearch.headShareRows(free).length, 1);
  for (const bad of [null, {}, { head_search: {} }, { head_search: { regions: [] } }, { head_search: { regions: 'AL' } },
    { head_search: { regions: [{ ...PROVENANCE.head_search.regions[0], site: 'XX' }] } },
    { head_search: { regions: [{ ...PROVENANCE.head_search.regions[0], share: 1.5 }] } },
    { head_search: { regions: [{ ...PROVENANCE.head_search.regions[0], share: Number.NaN }] } },
    { head_search: { regions: [{ ...PROVENANCE.head_search.regions[0], kept_candidates: 900 }] } },
    { head_search: { regions: [{ ...PROVENANCE.head_search.regions[0], ernie_candidates: -1 }] } },
    { head_search: { regions: [PROVENANCE.head_search.regions[0], { ...PROVENANCE.head_search.regions[1], kept_candidates: 1.5 }] } }])
    assert.equal(headSearch.headShareRows(bad), null, JSON.stringify(bad));
  const { HeadSearchNote } = loadUI('features/design/head-search-note.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(HeadSearchNote, { head: 'ixi002', provenance: PROVENANCE }, locale), shown = text(html);
    assert.match(html, /data-head-shares/);
    const rows = [...html.matchAll(/<tr[^>]*data-head-share="([A-Z]+)"[^>]*>([\s\S]*?)<\/tr>/g)].map(match => [match[1], text(match[2]).trim()]);
    assert.deepEqual(rows, [['AL', `AL ${translateText('左耳周扩展区', locale)} 820 861 95.2%`], ['AR', `AR ${translateText('右耳周扩展区', locale)} 764 835 91.5%`]]);
    for (const value of [headSearch.headScoreNote('ixi002'), headSearch.HEAD_SHARE_TITLE, ...headSearch.HEAD_SHARE_COLUMNS, headSearch.HEAD_COMPARE_NOTE])
      assert.ok(shown.includes(translateText(value, locale)), value);
    if (locale === 'en') {
      assert.doesNotMatch(shown, CHINESE);
      assert.ok(shown.includes('Scores are computed on head ixi002 under the cross-head protocol; electrode positions and regions are shown on the Ernie template head.'));
      assert.ok(shown.includes('Region Kept Ernie Share'));
    }
    // Without a well-formed table, the notes stay and no table is drawn.
    const bare = render(HeadSearchNote, { head: PERSONAL, provenance: {} }, locale);
    assert.doesNotMatch(bare, /<table/);
    assert.ok(text(bare).includes(translateText(headSearch.headScoreNote(PERSONAL), locale)));
  }
});

void test('a head seeds no sweep: the section offers no new sweep and says why, in both languages', () => {
  const { SweepSection, sweepSeedHint } = loadUI('features/design/sweep-section.tsx');
  assert.equal(sweepSeedHint({ editing: true, hasChoice: true, spacingOk: true, head: true }), headSearch.HEAD_SWEEP_ONLY);
  assert.equal(sweepSeedHint({ editing: true, hasChoice: false, spacingOk: true, head: true }), headSearch.HEAD_SWEEP_ONLY);
  assert.equal(sweepSeedHint({ editing: false, hasChoice: true, spacingOk: true, head: true }), '新建每区半径约束方案后才能新建扫描。');
  assert.equal(sweepSeedHint({ editing: true, hasChoice: true, spacingOk: true }), null);
  for (const locale of ['zh-CN', 'en']) {
    // The page passes its request as the seed; one with a head, or none because of a head and a prior, seeds nothing.
    for (const [seed, seedHint] of [[{ ...K8, head_id: 'ixi002' }, null], [null, headSearch.HEAD_SWEEP_ONLY]]) {
      const html = render(SweepSection, { seed, seedHint, selectedId: null, onSelect() {}, ar: 90 }, locale);
      assert.match(html, /data-sweep-new[^>]*disabled=""|disabled=""[^>]*data-sweep-new/);
      const hint = html.match(/<p[^>]*data-sweep-seed-hint[^>]*>([^<]*)<\/p>/)?.[1];
      assert.equal(hint, translateText(headSearch.HEAD_SWEEP_ONLY, locale));
    }
    const ernie = render(SweepSection, { seed: K8, seedHint: null, selectedId: null, onSelect() {}, ar: 90 }, locale);
    assert.doesNotMatch(ernie, /data-sweep-seed-hint/);
    assert.doesNotMatch(ernie, /data-sweep-new[^>]*disabled=""|disabled=""[^>]*data-sweep-new/);
  }
  assert.equal(translateText(headSearch.HEAD_SWEEP_ONLY, 'en'), 'Parameter sweeps run on the Ernie template head only');
  assert.match(source('features/design/design-workspace.tsx'), /sweepSeedHint\(\{ editing, hasChoice: !!choice, spacingOk: spacing !== null, head: !!head \}\)/);
});

// --- Records --------------------------------------------------------------------------------------------------------

void test('a head search is titled by its head in both languages, and the library shows a personal head by its id', () => {
  assert.deepEqual(recordConditionLabels(ERNIE), []);
  assert.deepEqual(recordConditionLabels(ON_HEAD), ['头模：ixi002']);
  assert.deepEqual(recordConditionLabels(ON_PERSONAL), [`头模：${PERSONAL}`]);
  assert.deepEqual(recordConditionLabels(summaryOf('e'.repeat(64), { ...K8, head_id: 'Bad Id' })), []);
  assert.equal(recordTitle(ON_HEAD), recordTitle(ERNIE) + ' · 头模：ixi002');
  assert.match(recordTitle(ON_HEAD), / · 8导 · 头模：ixi002$/);
  assert.equal(localizedRecordTitle(ON_HEAD, 'zh-CN'), localizedRecordTitle(ERNIE, 'zh-CN') + ' · 头模：ixi002');
  assert.equal(localizedRecordTitle(ON_HEAD, 'en'), localizedRecordTitle(ERNIE, 'en') + ' · Head model: ixi002');
  assert.equal(localizedRecordTitle(ON_PERSONAL, 'en'), localizedRecordTitle(ERNIE, 'en') + ` · Head model: ${PERSONAL}`);
  assert.doesNotMatch(localizedRecordTitle(ON_HEAD, 'en'), CHINESE);
  // A seed index comes before the head, as in the request.
  const seeded = summaryOf('f'.repeat(64), { ...K8, seed_index: 2, head_id: 'ixi002' });
  assert.match(recordTitle(seeded), / · 搜索种子2 · 头模：ixi002$/);
  // The layout page's condition rows and order: a head search is a condition, after the nominal Ernie search.
  assert.deepEqual(evaluationLabels(ON_HEAD).slice(-1), ['头模：ixi002']);
  assert.deepEqual([conditionRank(ERNIE), conditionRank(ON_HEAD)], [0, 2]);
});

void test('a head search is its own condition, compares with evaluations on its head, and never enters the editor or signal simulation', () => {
  const entry = (summary, finished_at = summary.finished_at) => ({ id: summary.id, kind: 'layout', finished_at, electrode_count: 8, region_count: 2, locations: ['AL', 'AR'], summary });
  const later = summaryOf('9'.repeat(64), K8, { finished_at: '2026-11-30T11:00:00Z' });
  const latest = latestPerCondition([entry(ERNIE), entry(ON_HEAD), entry(ON_PERSONAL), entry(later, later.finished_at)]);
  assert.deepEqual(new Set(latest.map(item => item.id)), new Set([later.id, ON_HEAD.id, ON_PERSONAL.id]));
  assert.equal(latest.length, 3);
  // Pareto and comparisons: a head search groups with evaluations on that head, never with Ernie's.
  const evaluation = { dataset_id: 'design_evaluation', status: 'completed', compatible: true, request: null, evaluation_condition: { head_id: 'ixi002' } };
  assert.equal(comparisonGroup(ON_HEAD), comparisonGroup(evaluation));
  assert.notEqual(comparisonGroup(ON_HEAD), comparisonGroup(ERNIE));
  assert.notEqual(comparisonGroup(ON_HEAD), comparisonGroup(ON_PERSONAL));
  assert.equal(JSON.parse(comparisonGroup(ON_HEAD)).head, 'ixi002');
  assert.equal(JSON.parse(comparisonGroup(ERNIE)).head, null);
  // An evaluation's own condition wins over a request's head.
  assert.equal(JSON.parse(comparisonGroup({ ...ON_HEAD, evaluation_condition: { head_id: 'ixi035' } })).head, 'ixi035');
  // The decision page identifies both head models when the scores are not comparable.
  const record = summary => ({ ...summary, layout, provenance: { bank_sha256: 'b', code_sha256: { a: 'c' } } });
  const note = '头模不同。方案A为Ernie，方案B为ixi002。';
  assert.ok(comparisonNotes([record(ERNIE), record(ON_HEAD)]).includes(note));
  assert.ok(!comparisonNotes([record(ERNIE), record(later)]).includes(note));
  // The editor and signal simulation evaluate on Ernie.
  assert.equal(canEditRecord(record(ERNIE)), true);
  assert.equal(canSimulateRecord(record(ERNIE)), true);
  assert.equal(canEditRecord(record(ON_HEAD)), false);
  assert.equal(canSimulateRecord(record(ON_HEAD)), false);
  assert.equal(canSimulateRecord(record(ON_PERSONAL)), false);
  // A running head search reopens the design page on its head.
  const task = request => ({ id: 'job', key: 'k', kind: 'local-compute', status: 'running', created_at: '2026-11-30T10:00:00Z', request });
  const link = new URL(activeTaskLink(task({ ...K8, seed_index: 2, head_id: 'ixi002' })), 'http://localhost');
  assert.equal(link.searchParams.get('head'), 'ixi002');
  assert.equal(link.searchParams.get('seed'), '2');
  assert.equal(new URL(activeTaskLink(task(K8)), 'http://localhost').searchParams.has('head'), false);
  assert.equal(new URL(activeTaskLink(task({ ...K8, head_id: '../x' })), 'http://localhost').searchParams.has('head'), false);
});

// --- Messages -------------------------------------------------------------------------------------------------------

const SERVER_MESSAGES = [
  [HEAD_DATA_PRIOR, 'Data priors apply to the Ernie template head only; a search on another head uses the area prior only'],
  ['头模 ixi002 上 AR 区只剩 1 个候选电极位置，少于该区需要的 4 个电极；此配置不在该头模上搜索',
    'On head ixi002, region AR keeps too few candidate electrode positions (1; it needs at least 4); this configuration is not searched on that head'],
  ['头模 personal-0123456789ab 上 whole_surface 区只剩 7 个候选电极位置，少于该区需要的 8 个电极；此配置不在该头模上搜索',
    'On head personal-0123456789ab, region whole_surface keeps too few candidate electrode positions (7; it needs at least 8); this configuration is not searched on that head'],
  ['头模 ixi002 上 AR 区只保留了 79.5% 的候选电极位置（下限80%）；此配置不在该头模上搜索',
    'On head ixi002, region AR keeps only 79.5% of its candidate electrode positions (minimum 80%); this configuration is not searched on that head'],
  ['头模 ixi231 上映射后的标准64参照未通过映射筛选；该头模不用于搜索', 'On head ixi231 the mapped standard64 reference fails the mapping screen; this head is not used for search'],
  ['映射候选电极位置到头模 ixi002', 'Mapping candidate electrode positions onto head ixi002'],
];
const INTERFACE_TEXTS = [headSearch.ERNIE_HEAD_OPTION, headSearch.headScoreNote('{{0}}'), headSearch.HEAD_SHARE_TITLE, ...headSearch.HEAD_SHARE_COLUMNS,
  headSearch.HEAD_COMPARE_NOTE, headSearch.HEAD_SWEEP_ONLY, headSearch.HEAD_DRAFT_INVALID, headSearch.HEAD_NEXT_STEP];

void test('every service message and interface text of a head search has its English in the catalog', () => {
  for (const [message, english] of SERVER_MESSAGES) {
    assert.equal(translateText(message, 'en'), english, message);
    // A region code before 区 names the region, never the retention threshold, in Chinese too.
    assert.equal(translateText(message, 'zh-CN'), message, message);
  }
  // The capacity refusal of slice 9 names region AR the same way.
  const capacity = '最小间距12 mm、半径35 mm时，AR区最多容纳21个电极（容量上界），本次需要24个。请增大半径、减少电极总数或减小间距。';
  assert.equal(translateText(capacity, 'zh-CN'), capacity);
  assert.equal(translateText('AL + AR · AR阈值90%', 'zh-CN'), 'AL + AR · 最低保留要求90%');
  // One entry per source: `server.` (the service's texts, section 10a) or `design.` (the page's, 10b) and the source's digest.
  const sources = new Map(Object.entries(catalog).map(([id, entry]) => [entry.source, id]));
  const own = [[HEAD_DATA_PRIOR, 'server'], ...['头模 {{0}} 上 {{1}} 区只剩 {{2}} 个候选电极位置，少于该区需要的 {{3}} 个电极；此配置不在该头模上搜索',
    '头模 {{0}} 上 {{1}} 区只保留了 {{2}}% 的候选电极位置（下限80%）；此配置不在该头模上搜索', '头模 {{0}} 上映射后的标准64参照未通过映射筛选；该头模不用于搜索',
    '映射候选电极位置到头模 {{0}}'].map(template => [template, 'server']), ...INTERFACE_TEXTS.map(value => [value, 'design'])];
  for (const [value, prefix] of own) {
    assert.equal(sources.get(value), `${prefix}.${digest(value)}`, value);
    assert.doesNotMatch(catalog[sources.get(value)].en, CHINESE, value);
  }
  assert.equal(sources.size, Object.keys(catalog).length);
  assert.equal(translateText('草稿头模无效', 'en'), 'Invalid draft head model');
  // The service's head-search modules: every Chinese constant or raised message translates fully (values sampled as 12).
  const files = ['src/eeglayoutlab/jobs/head_search.py', 'src/eeglayoutlab/workflows/head_search.py', 'src/eeglayoutlab/schemas/radius_search.py'];
  for (const file of files) {
    if (!fs.existsSync(path.join(repository, file))) continue;
    for (const message of pythonMessages(file)) assert.doesNotMatch(translateText(message, 'en'), CHINESE, `${file}: ${message}`);
  }
  // The refusals the service formats (`refusal_message`) are the catalog's templates, values in order.
  const refusals = path.join(repository, 'src/eeglayoutlab/jobs/head_search.py');
  if (fs.existsSync(refusals)) {
    const templates = [...fs.readFileSync(refusals, 'utf8').matchAll(/f'(头模 \{[^'\n]*)'/g)].map(match => {
      let index = 0;
      return match[1].replace(/\{[^{}]*(?:\([^()]*(?:\([^()]*\))?[^()]*\))?[^{}]*\}/g, () => `{{${index++}}}`);
    });
    assert.equal(templates.length, 3, templates.join(' | '));
    for (const template of templates) assert.ok(sources.has(template), template);
  }
});

function digest(value) {
  return createHash('sha256').update(value).digest('hex').slice(0, 12);
}
function pythonMessages(file) {
  const text = fs.readFileSync(path.join(repository, file), 'utf8'), found = [];
  const literal = /'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"/g;
  for (const match of text.matchAll(/^[A-Z][A-Z0-9_]*\s*=\s*\(?((?:\s*(?:'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"))+)/gm))
    found.push([...match[1].matchAll(literal)].map(part => part[1] ?? part[2]).join(''));
  for (const line of text.split('\n')) if (/raise \w+\(\s*f?['"]/.test(line)) for (const part of line.matchAll(literal)) found.push(part[1] ?? part[2]);
  return found.filter(message => /[㐀-鿿]/.test(message)).map(message => message.replace(/\{[^{}]*\}/g, '12'));
}
