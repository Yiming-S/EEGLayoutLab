/**
 * Plan 0005 slice 4 on the coordinate page: an imported design of 8 to 63 electrodes loads with its point count and
 * names, takes edited names under the service's rules, is evaluated nominally with a design-submission/1 envelope,
 * shows one review row per point and exports its files with its names. Slice 5: such a design, imported or saved, is
 * offset-tested (3, 6 or 10 mm) with its names, the comparison page, its pair cards and the layout page offer
 * re-evaluation and offsets for every valid design, and an offset result shows and exports one row per electrode.
 * Slice 6: such a design takes session robustness under protocol standard/2 (decision K5) on both pages, its result
 * panel shows every single removal with its name and the random levels with standard64's own counts, and it goes to a
 * robustness study from the coordinate page and the layout page, with its names. 64-point designs keep their behaviour.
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
import { CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import * as decision from '../lib/design-decision.ts';
import { ERNIE_MNI_MAPPING } from '../lib/ernie-mni.ts';
import { exportBIDSElectrodes, parseBIDSElectrodes } from '../lib/bids-electrodes.ts';
import { exportEeglabSfp, exportMneElc, readMontageFile } from '../lib/montage-files.ts';
import { localize, translateText } from '../lib/i18n/core.ts';
import { coordinateReview } from '../features/decision/coordinate-review.ts';
import { designNames, electrodeNameCheck, isPartialDesign } from '../features/decision/electrode-names.ts';
import { apiFetch } from '../client/task-client.ts';
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from '../lib/showcase-display-copy.ts';
import { canCompareRecord } from '../lib/workspace-navigation.ts';
import { layoutHref, withLayoutNames } from '../lib/layout-page.ts';
import { recordAnnotationId } from '../lib/local-library.ts';
import { savedLayoutActions } from '../lib/results-library.ts';
import { safeReturnHref } from '../lib/ui-language.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';
import { robustnessBlock, robustnessBlockK } from './helpers/robustness-fixture.mjs';
import { robustnessProtocol, robustnessRows, singleRemovals, standard2Levels } from '../lib/design-robustness.ts';
import { createStudyInput, readStudyHandoff, saveStudyHandoff, studyDesign } from '../features/robustness/robustness-draft.ts';

const { defaultElectrodeNames, designCSV, designSubmission, parseDesign, scientificDesign, validateDesign } = decision;
const root = path.resolve(import.meta.dirname, '..');

// Eight 10-05 cap positions, each moved 0.75 mm on every axis: off the cap, still nearest to its own label.
const LABELS = ['Fp1', 'Fp2', 'C3', 'C4', 'P3', 'P4', 'O1', 'O2'];
const cap = new Map(ERNIE_MNI_MAPPING.labels.positions_mm.map(([label, ...point]) => [label, point]));
const eight = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Eight-channel fixture',
  xyz_mm: LABELS.map(label => cap.get(label).map(value => value + 0.75)), region_indices: [0, 0, 1, 1, 2, 2, 3, 3] };
const named = { ...eight, electrode_names: LABELS };
const sixtyFour = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Sixty-four fixture',
  xyz_mm: Array.from({ length: 64 }, (_, index) => [(index % 8) * 6, Math.floor(index / 8) * 6, 80]), region_indices: Array.from({ length: 64 }, (_, index) => Number(index >= 32)) };
const metrics = { field_relative: .9, field_absolute: .8, reference_field_absolute: .9, sensitivity_tail: .9, median_mm: 10, p90_mm: 20, localization_relative: .9, reference_median_mm: 9, reference_p90_mm: 18 };
const resultFor = design => ({ forward_mode: 'direct_fem', evaluated_xyz_mm: design.xyz_mm.map(([x, y, z]) => [x, y, z + 0.5]), nominal: metrics, projection_max_mm: 0.5, trials: [] });
// An offset result as the service returns it (plan 0005 slice 5): four trials, each with one row per electrode of the
// design; trial `rejected` failed the 4 mm spacing check.
const perturbResultFor = (design, rejected = 3) => ({ ...resultFor(design), forward_mode: 'cached_fem', evaluated_xyz_mm: design.xyz_mm, projection_max_mm: 0,
  trials: Array.from({ length: 4 }, (_, index) => {
    const xyz_mm = design.xyz_mm.map(([x, y, z], i) => [x + index + 1, y, z + (i % 2)]);
    const trial = { index, status: 'completed', actual_max_mm: Math.hypot(index + 1, 1), actual_mean_mm: index + 1.2, target_error_max_mm: 1.5, unchanged_fraction: 0,
      minimum_chord_distance_mm: 6, xyz_mm, requested_xyz_mm: xyz_mm.map(([x, y, z]) => [x + .25, y, z]), candidate_bank_indices: design.xyz_mm.map((_, i) => 1000 + 100 * index + i),
      region_indices: design.region_indices, field_relative: .8 - index / 100, sensitivity_tail: .7, fixed_estimator_field_relative: .75 - index / 100 };
    return index === rejected ? { ...trial, status: 'geometry_rejected', message: '偏移后点距小于4 mm', minimum_chord_distance_mm: 3.5, field_relative: null, fixed_estimator_field_relative: null } : trial;
  }) });
const spatial20 = NOISE_MODEL_PRESETS.find(preset => preset.id === 'spatial_20').value;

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
const entities = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'" };
const text = html => visibleText(html).replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');

void test('an imported 8-point design is a partial design named by the nearest unused 10-05 labels', () => {
  assert.equal(isPartialDesign(eight), true); assert.equal(isPartialDesign(sixtyFour), false); assert.equal(isPartialDesign(null), false);
  assert.deepEqual(defaultElectrodeNames(eight.xyz_mm), LABELS);
  assert.deepEqual(designNames(named), LABELS);
  // A 64-point design without names keeps E1 … E64.
  assert.deepEqual(designNames(sixtyFour), Array.from({ length: 64 }, (_, index) => `E${index + 1}`));
});

void test('edited names follow the service rules: one per point, distinct, not blank, at most 128 units, no control characters', () => {
  const refusal = '需要8个不重复的电极名称，每个名称最多128个字符且不含控制字符。';
  assert.deepEqual(electrodeNameCheck(eight, LABELS), { message: '', invalid: new Set() });
  assert.deepEqual(electrodeNameCheck(eight, LABELS.map((name, index) => index === 2 ? ' C3 left ' : name)).message, '');
  assert.equal(electrodeNameCheck(eight, LABELS.map((name, index) => index === 7 ? 'x'.repeat(128) : name)).message, '');
  for (const [names, invalid] of [
    [LABELS.map((name, index) => index === 1 ? 'Fp1' : name), [0, 1]],
    [LABELS.map((name, index) => index === 3 ? '   ' : name), [3]],
    [LABELS.map((name, index) => index === 4 ? '' : name), [4]],
    [LABELS.map((name, index) => index === 5 ? 'P4\tx' : name), [5]],
    [LABELS.map((name, index) => index === 6 ? 'O1\u007f' : name), [6]],
    [LABELS.map((name, index) => index === 7 ? 'x'.repeat(129) : name), [7]],
  ]) {
    const check = electrodeNameCheck(eight, names);
    assert.equal(check.message, refusal, JSON.stringify(names));
    assert.deepEqual([...check.invalid].sort((a, b) => a - b), invalid, JSON.stringify(names));
  }
  assert.doesNotMatch(translateText(refusal, 'en'), /[㐀-鿿]/);
});

void test('an 8-point review has one row and one bar per point and its own count in the chart title', () => {
  const result = resultFor(named), review = coordinateReview(named, result);
  assert.equal(review.rows.length, 8); assert.equal(review.evaluated, true);
  assert.deepEqual(review.rows.map(row => row.name), LABELS);
  assert.ok(review.rows.every(row => row.status === 'within_projection_limit' && Math.abs(row.movement_mm - 0.5) < 1e-12));
  const { CoordinateReviewPanel } = loadUI('features/decision/coordinate-review-panel.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(CoordinateReviewPanel, { design: named, result }, locale);
    assert.equal([...html.matchAll(/<rect /g)].length, 8);
    assert.equal([...html.matchAll(new RegExp('>' + translateText('合格', locale) + '</td>', 'g'))].length, 8);
    assert.ok(html.includes(locale === 'en' ? '8-electrode projection movement distribution (2.0 mm limit)' : '8电极投影位移分布（2.0 mm 合格上限）'));
    if (locale === 'en') assert.doesNotMatch(visibleText(html), /[㐀-鿿]/);
    // 64 points keep their title.
    const full = render(CoordinateReviewPanel, { design: sixtyFour, result: resultFor(sixtyFour) }, locale);
    assert.ok(full.includes(translateText('64电极投影位移分布（2.0 mm 合格上限）', locale)));
  }
});

void test('BIDS, MNE and EEGLAB files of an 8-point design carry its edited names and read back', () => {
  const edited = { ...named, electrode_names: LABELS.map((name, index) => index === 0 ? 'Fp1-left' : name) };
  const bids = exportBIDSElectrodes(edited), parsed = parseBIDSElectrodes(bids);
  assert.deepEqual(parsed.electrode_names, edited.electrode_names); assert.deepEqual(scientificDesign(parsed), scientificDesign(edited));
  for (const file of [exportMneElc(edited), exportEeglabSfp(edited)]) {
    const read = readMontageFile(file);
    assert.deepEqual(read.names, edited.electrode_names, file.name); assert.deepEqual(read.points, edited.xyz_mm, file.name);
  }
  const csv = designCSV({ ...edited, xyz_mm: resultFor(edited).evaluated_xyz_mm });
  assert.equal(csv.split('\n').length, 10); assert.deepEqual(parseDesign(csv).electrode_names, edited.electrode_names);
  const { CoordinateFileExports } = loadUI('features/decision/coordinate-file-exports.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(CoordinateFileExports, { design: edited }, locale);
    for (const name of ['electrodes.tsv', 'coordsystem.json', 'electrodes.json', 'electrodes.elc', 'electrodes.sfp']) assert.ok(html.includes(name), name);
    assert.doesNotMatch(html, /role="alert"/);
    if (locale === 'en') assert.doesNotMatch(visibleText(html), /[㐀-鿿]/);
  }
});

async function controllerHarness(t, { mode = 'coordinates', search = '', records = [], active = null, bundles = {} } = {}) {
  const writes = [], location = { search };
  const globals = {
    window: { location, history: { replaceState(_state, _unused, href) { location.search = new URL(href, 'http://localhost').search; } } },
    sessionStorage: { getItem: () => null, setItem() {} },
    fetch: async url => {
      const { pathname, searchParams } = new URL(url, 'http://localhost'), [, id, bundle] = /\/library\/([0-9a-f]{64})(\/bundle)?$/.exec(pathname) ?? [];
      // As the service answers a record read (server/routes/library.py): with the record's electrode-name annotation only
      // when the query names it (?annotation_id=), 404 when it names another.
      const found = records.find(record => record.id === id), asked = searchParams.get('annotation_id');
      const { electrode_annotation: names, ...unnamed } = found ?? {};
      if (id && asked && names?.id !== asked) return { ok: false, status: 404, json: async () => ({ error: '电极名称注释不存在' }) };
      return { ok: true, status: 200, json: async () => pathname === '/api/local-compute/library' ? { schema: 'local-data-library/1', records }
        : pathname.endsWith('/health') ? { active_job: active } : bundle ? bundles[id] : { record: found && (asked ? found : unnamed) } };
    },
  };
  const imports = { ...decision, readRecordLabels: async () => ({}), withRecordLabel: record => record, CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, normalizeDataPrior,
    canCompareRecord, safeReturnHref, isShowcaseDisplayCopy, verifyShowcaseDisplayCopy, useLanguage: () => ({ tx: value => value, locale: 'en' }), apiFetch,
    followTask: async () => {}, isTaskRunning: job => ['queued', 'running'].includes(job?.status), cancelTask: async () => { throw new Error('Unexpected cancellation'); },
    submitTask: async (_kind, body) => {
      writes.push(body);
      const request = body.request ?? body, design = request.design;
      return { job: { id: randomUUID(), key: 'e'.repeat(64), status: 'completed', message: '设计评价已完成并保存', progress: 1,
        result: request.action === 'perturb' ? perturbResultFor(design) : resultFor(design) } };
    } };
  const harness = await createHookHarness({ filename: new URL('../features/decision/use-decision-controller.ts', import.meta.url), exportName: 'useDecisionController', imports, globals, args: [mode] });
  t.after(() => harness.dispose());
  await harness.waitFor(value => value.loaded);
  return { harness, writes };
}

void test('an imported 8-point design gets default names and is evaluated nominally with a design-submission/1 envelope', async t => {
  const { harness, writes } = await controllerHarness(t);
  await harness.act(value => value.setImported(validateDesign(eight)));
  assert.deepEqual(harness.current.design.electrode_names, LABELS); assert.equal(harness.current.testTarget, 'import');
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.equal(writes.length, 1);
  assert.equal(writes[0].schema, 'design-submission/1'); assert.deepEqual(writes[0].electrode_names, LABELS);
  assert.deepEqual(writes[0].request, { action: 'evaluate', design: scientificDesign(named), radius_mm: 6, seed: 42 });
  assert.ok(harness.current.result, 'the result is shown for the conditions it was computed under');
  assert.equal(harness.current.result.evaluated_xyz_mm.length, 8);
  // Noise models and conductivity scenarios go with an 8-point evaluation.
  await harness.act(value => { value.setNoiseModelId('spatial_20'); value.setScenarioId('skull_x2'); });
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[1].request.noise_model, NOISE_MODEL_PRESETS.find(preset => preset.id === 'spatial_20').value);
  assert.equal(writes[1].request.conductivity_scenario, 'skull_x2'); assert.equal('robustness' in writes[1].request, false);
  // Edited names go with the next evaluation.
  const edited = LABELS.map((name, index) => index === 0 ? 'Left frontal' : name);
  await harness.act(value => value.setImported({ ...value.design, electrode_names: edited }));
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[2].electrode_names, edited);
});

void test('a 64-point import keeps its bare request, its robustness block and E1 … E64 when it has no names', async t => {
  const { harness, writes } = await controllerHarness(t);
  await harness.act(value => value.setImported(validateDesign(sixtyFour)));
  assert.equal(harness.current.design.electrode_names, undefined);
  await harness.act(value => value.setRobustness(true));
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[0], designSubmission(sixtyFour, 'evaluate', 6, 42, undefined, undefined, true));
  assert.equal(writes[0].robustness, 'standard/1');
});

// A valid design of `count` points on the 6 mm grid of the 64-point fixture, in two regions (plan 0005, decision K4), with
// the default names the page gives it.
const gridDesign = count => {
  const design = validateDesign({ ...sixtyFour, name: `${count}-point fixture`, xyz_mm: sixtyFour.xyz_mm.slice(0, count), region_indices: Array.from({ length: count }, (_, index) => index % 2) });
  return count < 64 ? { ...design, electrode_names: defaultElectrodeNames(design.xyz_mm) } : design;
};

void test('session robustness is sent as standard/2 for 8 to 63 points, with the names in design-submission/1, and as standard/1 for 64 points', async t => {
  for (const count of [8, 12, 16, 63]) {
    const design = gridDesign(count), body = designSubmission(design, 'evaluate', 6, 42, undefined, undefined, true);
    assert.equal(robustnessProtocol(count), 'standard/2');
    assert.equal(body.schema, 'design-submission/1'); assert.deepEqual(body.electrode_names, design.electrode_names);
    assert.equal(JSON.stringify(body.request), JSON.stringify({ action: 'evaluate', design: scientificDesign(design), radius_mm: 6, seed: 42, robustness: 'standard/2' }), String(count));
    // As at 64: no robustness with an offset test or a conductivity scenario.
    assert.equal('robustness' in designSubmission(design, 'perturb', 6, 42, undefined, undefined, true).request, false);
    assert.equal('robustness' in designSubmission(design, 'evaluate', 6, 42, undefined, 'skull_x2', true).request, false);
  }
  // A 64-point request keeps its form byte for byte.
  assert.equal(robustnessProtocol(64), 'standard/1');
  assert.equal(JSON.stringify(designSubmission(validateDesign(sixtyFour), 'evaluate', 6, 42, undefined, undefined, true)),
    JSON.stringify({ action: 'evaluate', design: scientificDesign(sixtyFour), radius_mm: 6, seed: 42, robustness: 'standard/1' }));
  // The page sends it for the imported 8-point design with its default names, with a noise model, not with a scenario.
  const { harness, writes } = await controllerHarness(t);
  await harness.act(value => value.setImported(validateDesign(eight)));
  await harness.act(value => value.setRobustness(true));
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[0], { schema: 'design-submission/1', request: { action: 'evaluate', design: scientificDesign(named), radius_mm: 6, seed: 42, robustness: 'standard/2' },
    electrode_names: LABELS });
  assert.ok(harness.current.result, 'the result is shown for the conditions it was computed under');
  await harness.act(value => value.setNoiseModelId('spatial_20'));
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.equal(writes[1].request.robustness, 'standard/2'); assert.deepEqual(writes[1].request.noise_model, spatial20);
  await harness.act(value => value.setScenarioId('skull_x2'));
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.equal('robustness' in writes[2].request, false);
  // A 64-point design on the same page keeps standard/1.
  await harness.act(value => { value.setImported(validateDesign(sixtyFour)); value.setNoiseModelId('iid'); value.setScenarioId(''); });
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[3], designSubmission(sixtyFour, 'evaluate', 6, 42, undefined, undefined, true)); assert.equal(writes[3].robustness, 'standard/1');
});

void test('a saved or running 8-point robustness evaluation comes back with its standard/2 option; the protocol of the other count is refused', async t => {
  const custom = LABELS.map(name => name + '-saved'), kRequest = { action: 'evaluate', design: scientificDesign(named), radius_mm: 6, seed: 42, robustness: 'standard/2' };
  const bundleFor = (design, request, record) => ({ schema: 'eeg-reproducibility-bundle/1', record_id: record.id, reproduction: { request },
    original_record: { result: { ...resultFor(design), request, ...(request.robustness ? { robustness: design.xyz_mm.length < 64 ? robustnessBlockK(8) : robustnessBlock() } : {}) } } });
  const record = { id: 'r'.repeat(64), layout: { xyzMm: resultFor(named).evaluated_xyz_mm },
    electrode_annotation: { schema: 'eeg-electrode-annotation/1', id: '9'.repeat(64), record_id: 'r'.repeat(64), request_sha256: '8'.repeat(64), electrode_names: custom } };
  const restored = decision.restoreDesignEvaluation(bundleFor(named, kRequest, record), record);
  assert.equal(restored.robustness, true); assert.deepEqual(restored.design.electrode_names, custom); assert.equal(restored.result.robustness.protocol, 'standard/2');
  assert.equal(decision.restoreDesignEvaluation(bundleFor(named, { ...kRequest, robustness: undefined }, record), record).robustness, false);
  assert.throws(() => decision.restoreDesignEvaluation(bundleFor(named, { ...kRequest, robustness: 'standard/1' }, record), record), /评价条件/);
  // 64 points keep standard/1 only.
  const fullRequest = { ...kRequest, design: scientificDesign(sixtyFour), robustness: 'standard/1' }, full = { id: 'r'.repeat(64), layout: { xyzMm: resultFor(sixtyFour).evaluated_xyz_mm } };
  assert.equal(decision.restoreDesignEvaluation(bundleFor(sixtyFour, fullRequest, full), full).robustness, true);
  assert.throws(() => decision.restoreDesignEvaluation(bundleFor(sixtyFour, { ...fullRequest, robustness: 'standard/2' }, full), full), /评价条件/);
  // A running job keeps its option with the names it was submitted with.
  for (const [protocol, robust] of [['standard/2', true], ['standard/1', false]]) {
    const active = { id: randomUUID(), status: 'running', message: '', progress: .5, result: null, request: { ...kRequest, robustness: protocol }, electrode_annotation: { electrode_names: custom } };
    const { harness } = await controllerHarness(t, { active });
    await harness.waitFor(value => value.job?.id === active.id);
    assert.equal(harness.current.robustness, robust, protocol); assert.deepEqual(harness.current.design.electrode_names, custom);
    if (robust) assert.equal(harness.current.jobIdentity, harness.current.requestIdentity);
    harness.dispose();
  }
});

// The panel's lead (slice 6 review): standard/1 keeps its sentence that standard64 is computed under the same random
// draws; standard/2 says only that it shares the random streams, since its random-dropout sets are its own draws.
const LEAD_STANDARD1 = '重建保留率的中位数与P10，均相对未扰动的标准全头64；标准64在同一批随机抽样下计算。电极脱落后其余电极重新平均参考并重新估计；噪声不均时典型电极保持名义噪声，重建器已知各通道噪声；重新佩戴为整帽绕头中心随机轴旋转加2 mm独立抖动。';
const LEAD_STANDARD1_EN = 'Median and P10 of reconstruction retention, both relative to the unperturbed standard full-head 64; standard 64 is computed with the same random draws. After dropout the remaining electrodes are re-referenced to their average and the estimator is retrained. With unequal noise the typical electrode keeps the nominal noise and the estimator knows each channel\'s noise. Re-placement rotates the whole cap about the head centre around a random axis, with 2 mm independent jitter.';
const LEAD_STANDARD2 = '重建保留率的中位数与P10，均相对未扰动的标准全头64；标准64使用相同的随机流计算。电极脱落后其余电极重新平均参考并重新估计；噪声不均时典型电极保持名义噪声，重建器已知各通道噪声；重新佩戴为整帽绕头中心随机轴旋转加2 mm独立抖动。';

void test('the standard/2 panel shows every single removal with its name and the random levels with standard64\'s own counts, in both languages', () => {
  const { RobustnessPanel } = loadUI('features/decision/robustness-panel.tsx');
  for (const count of [8, 12, 16, 63]) {
    const block = robustnessBlockK(count), levels = standard2Levels(count);
    assert.deepEqual(levels.map(level => level.removed), [Math.ceil(count / 8), Math.ceil(count / 4)]);
    assert.deepEqual(block.dropout.random.map(({ removed, reference_removed }) => ({ removed, reference_removed })), levels);
    assert.deepEqual(robustnessRows(block).slice(0, 2).map(row => row.label), levels.map(level => `随机脱落${level.removed}个电极（标准64脱落${level.reference_removed}个）`));
    assert.equal(singleRemovals(block, undefined).length, count);
  }
  // The rounding of the reference's share: 12 points remove 2 and 3, standard64 11 and 16; 63 points 8 and 16, standard64 8 and 16.
  assert.deepEqual(standard2Levels(12), [{ removed: 2, reference_removed: 11 }, { removed: 3, reference_removed: 16 }]);
  assert.deepEqual(standard2Levels(63), [{ removed: 8, reference_removed: 8 }, { removed: 16, reference_removed: 16 }]);
  const block = robustnessBlockK(8);
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(RobustnessPanel, { block, names: LABELS }, locale), visible = text(html);
    assert.match(html, /data-robustness-protocol="standard\/2"/); assert.match(html, /data-single-removals="8"/);
    const rows = [...html.matchAll(/<tr[^>]*data-single-removal="(\d+)"[^>]*><td[^>]*>([^<]*)<\/td><td[^>]*>([^<]*)<\/td><\/tr>/g)];
    assert.deepEqual(rows.map(match => match[2]), LABELS); assert.deepEqual(rows.map(match => match[3]), block.dropout.single.candidate.map(value => decision.pct(value)));
    assert.ok(visible.includes(tr('随机脱落1个电极（标准64脱落8个）')) && visible.includes(tr('随机脱落2个电极（标准64脱落16个）')), locale);
    assert.ok(visible.includes(tr('逐个移除每个电极（8次）')), locale);
    // The lead says standard64 shares the random streams, not the draws: the protocol paragraph below says its
    // random-dropout sets are drawn separately.
    assert.ok(visible.includes(tr(LEAD_STANDARD2)), locale);
    assert.ok(!visible.includes(tr(LEAD_STANDARD1)) && !visible.includes('同一批') && !visible.includes('same random draws'), locale);
    assert.ok(visible.includes(tr(`标准64逐个移除其64个电极：中位数${decision.pct(.9996)}，P10 ${decision.pct(.9986)}，最小值${decision.pct(.9976)}。`)), locale);
    // Impedance and re-placement rows as at 64.
    for (const row of robustnessRows(block).slice(2)) assert.ok(visible.includes(tr(row.label)), row.label);
    // The worst single removals name their electrodes: the last points of the fixture.
    assert.ok(visible.includes(`O2 ${decision.pct(.983)}${locale === 'en' ? ', ' : '，'}O1 ${decision.pct(.984)}`), locale);
    if (locale === 'en') {
      assert.doesNotMatch(text(html), CHINESE);
      assert.ok(visible.includes('1 electrode dropped at random (standard 64: 8 dropped)') && visible.includes('2 electrodes dropped at random (standard 64: 16 dropped)'));
      assert.ok(visible.includes('Protocol standard/2 (8 electrodes): each electrode is removed in turn;'));
    }
  }
  // A 64-point block (standard/1) keeps its rows and lists no single removals.
  for (const locale of ['zh-CN', 'en']) {
    const html = render(RobustnessPanel, { block: robustnessBlock(), names: undefined }, locale), visible = text(html);
    assert.match(html, /data-robustness-protocol="standard\/1"/); assert.doesNotMatch(html, /data-single-removal/);
    // Its lead is unchanged, in both languages.
    assert.equal(translateText(LEAD_STANDARD1, 'en'), LEAD_STANDARD1_EN);
    assert.ok(visible.includes(translateText(LEAD_STANDARD1, locale)) && !visible.includes(translateText(LEAD_STANDARD2, locale)), locale);
    for (const removed of [2, 4, 8]) assert.ok(visible.includes(translateText(`随机脱落${removed}个电极`, locale)), String(removed));
    assert.ok(!visible.includes(translateText('标准64脱落', locale)) && !visible.includes('standard/2'));
    if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
  }
});

void test('a running 8-point job comes back with the names it was submitted with, or the default names', async t => {
  const request = { action: 'evaluate', design: scientificDesign(named), radius_mm: 6, seed: 7 };
  const custom = LABELS.map(name => name + '-cap');
  for (const [annotation, names] of [[{ electrode_names: custom }, custom], [undefined, LABELS], [{ electrode_names: ['too', 'few'] }, LABELS]]) {
    const active = { id: randomUUID(), status: 'running', message: '', progress: .2, result: null, request, ...(annotation ? { electrode_annotation: annotation } : {}) };
    const { harness } = await controllerHarness(t, { active });
    await harness.waitFor(value => value.job?.id === active.id);
    assert.deepEqual(harness.current.design.electrode_names, names);
    assert.equal(harness.current.seed, 7); assert.equal(harness.current.jobIdentity, harness.current.requestIdentity);
    harness.dispose();
  }
});

void test('an 8-point design is offset-tested with a design-submission/1 envelope: its names, action perturb and the chosen radius', async t => {
  const { harness, writes } = await controllerHarness(t);
  await harness.act(value => value.setImported(validateDesign(eight)));
  // Session robustness is not sent with an offset test, at any point count.
  await harness.act(value => value.setRobustness(true));
  for (const radius of decision.PERTURBATION_RADII) {
    await harness.act(value => value.setRadius(radius));
    await harness.act(value => value.runEvaluation('perturb'));
    const body = writes.at(-1);
    assert.equal(body.schema, 'design-submission/1'); assert.deepEqual(body.electrode_names, LABELS);
    assert.deepEqual(body.request, { action: 'perturb', design: scientificDesign(named), radius_mm: radius, seed: 42 });
    assert.deepEqual(body, designSubmission(named, 'perturb', radius, 42, undefined, undefined, true));
    // The result is shown for the conditions it was computed under: four trials of 8 rows each.
    assert.equal(harness.current.action, 'perturb'); assert.equal(harness.current.result?.trials.length, 4);
    assert.ok(harness.current.result.trials.every(trial => trial.xyz_mm.length === 8 && trial.candidate_bank_indices.length === 8));
  }
  assert.equal(writes.length, 3);
  // A noise model goes with an offset test; a conductivity scenario does not (the evaluation alone takes it).
  await harness.act(value => { value.setNoiseModelId('spatial_20'); value.setScenarioId('skull_x2'); value.setSeed(7); });
  await harness.act(value => value.runEvaluation('perturb'));
  assert.deepEqual(writes[3].request, { action: 'perturb', design: scientificDesign(named), radius_mm: 10, seed: 7, noise_model: spatial20 });
  // Edited names go with the next offset test.
  const edited = LABELS.map((name, index) => index === 7 ? 'Right occipital' : name);
  await harness.act(value => value.setImported({ ...value.design, electrode_names: edited }));
  await harness.act(value => value.runEvaluation('perturb'));
  assert.deepEqual(writes[4].electrode_names, edited); assert.equal(writes[4].request.action, 'perturb');
  // A 64-point design without names keeps its bare offset request.
  await harness.act(value => { value.setImported(validateDesign(sixtyFour)); value.setNoiseModelId('iid'); value.setScenarioId(''); value.setRadius(6); value.setSeed(42); });
  await harness.act(value => value.runEvaluation('perturb'));
  assert.deepEqual(writes[5], { action: 'perturb', design: scientificDesign(sixtyFour), radius_mm: 6, seed: 42 });
  assert.deepEqual(writes[5], designSubmission(sixtyFour, 'perturb', 6, 42));
});

void test('a running 8-point offset test comes back on the coordinate page with its radius, seed and names', async t => {
  const custom = LABELS.map(name => name + '-cap');
  for (const [annotation, names] of [[{ electrode_names: custom }, custom], [undefined, LABELS]]) {
    const active = { id: randomUUID(), status: 'running', message: '', progress: .9, result: null,
      request: { action: 'perturb', design: scientificDesign(named), radius_mm: 10, seed: 9 }, ...(annotation ? { electrode_annotation: annotation } : {}) };
    const { harness } = await controllerHarness(t, { active });
    await harness.waitFor(value => value.job?.id === active.id);
    assert.deepEqual(harness.current.design.electrode_names, names);
    assert.equal(harness.current.action, 'perturb'); assert.equal(harness.current.radius, 10); assert.equal(harness.current.seed, 9);
    assert.equal(harness.current.jobIdentity, harness.current.requestIdentity);
    harness.dispose();
  }
});

void test('a saved 8-point search layout or evaluation is re-evaluated and offset-tested from the page with its names; an adaptive 64-point layout is not', async t => {
  const layout = design => ({ xyzMm: design.xyz_mm, regionIndices: design.region_indices, referenceXyzMm: sixtyFour.xyz_mm });
  const custom = LABELS.map(name => name + '-saved');
  const records = [
    { id: 'a'.repeat(64), dataset_id: 'cache', status: 'completed', label: 'K search', region_count: 4,
      request: { region_count: 4, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR', 'AL', 'AR'], electrode_count: 8 }, layout: layout(eight), provenance: {} },
    { id: 'b'.repeat(64), dataset_id: 'cache', status: 'completed', label: '64 search', region_count: 2, layout: layout(sixtyFour), provenance: {} },
    { id: 'c'.repeat(64), dataset_id: 'cache', status: 'completed', label: 'Adaptive 64 search', region_count: 2,
      request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], allocation_mode: 'adaptive' },
      layout: { ...layout(sixtyFour), regionIndices: sixtyFour.region_indices.map((_, index) => Number(index >= 48)) }, provenance: {} },
    { id: 'd'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', label: 'K evaluation', region_count: 4, request: null, layout: layout(eight), provenance: {},
      electrode_annotation: { schema: 'eeg-electrode-annotation/1', id: '9'.repeat(64), record_id: 'd'.repeat(64), request_sha256: '8'.repeat(64), electrode_names: custom } },
  ];
  const [kSearch, full, adaptive, kEvaluation] = records;
  for (const mode of ['compare', 'coordinates']) {
    const { harness, writes } = await controllerHarness(t, { mode, search: `?a=${kSearch.id}&b=${full.id}`, records });
    await harness.waitFor(value => value.shown.length === 2);
    // The K search layout, slot A, is the target, named by the default 10-05 labels.
    assert.equal(harness.current.testTarget, 'a');
    assert.deepEqual(scientificDesign(harness.current.design), scientificDesign(validateDesign({ ...eight, name: kSearch.label })), mode);
    assert.deepEqual(harness.current.design.electrode_names, LABELS, mode);
    await harness.act(value => value.runEvaluation('evaluate'));
    await harness.act(value => value.runEvaluation('perturb'));
    assert.deepEqual(writes.map(body => [body.schema, body.request.action, body.request.radius_mm, body.electrode_names]),
      [['design-submission/1', 'evaluate', 6, LABELS], ['design-submission/1', 'perturb', 6, LABELS]], mode);
    if (mode === 'compare') {
      await harness.act(value => value.setTestTarget('b'));
      assert.equal(harness.current.design.xyz_mm.length, 64); assert.equal(harness.current.design.electrode_names, undefined);
      await harness.act(value => value.runEvaluation('perturb'));
      assert.deepEqual(writes[2], { action: 'perturb', design: scientificDesign(harness.current.design), radius_mm: 6, seed: 42 });
    }
    harness.dispose();
  }
  // An adaptive 64-point layout is no design: nothing to evaluate or offset-test.
  {
    const { harness, writes } = await controllerHarness(t, { mode: 'compare', search: `?a=${adaptive.id}&b=${kSearch.id}`, records });
    await harness.waitFor(value => value.shown.length === 2);
    assert.equal(harness.current.design, null);
    await harness.act(value => value.runEvaluation('perturb'));
    assert.equal(writes.length, 0);
    await harness.act(value => value.setTestTarget('b'));
    assert.equal(harness.current.design.xyz_mm.length, 8);
    harness.dispose();
  }
  // A K coordinate evaluation is offset-tested and re-evaluated on the comparison page with its saved names when the
  // page's address names them. The service reads a record's names only for a query that names the annotation (the
  // harness answers so), and the layout page's link carries them when the coordinate page's "open the layout's page"
  // opened it with them (`withLayoutNames`). Without them the page names the points with the default 10-05 labels.
  const annotation = kEvaluation.electrode_annotation.id;
  const decisionLink = decision.decisionHref([kEvaluation.id], decision.jointDecisionThresholds(90));
  {
    const { electrode_annotation: _names, ...unnamed } = kEvaluation, row = { ...unnamed, electrode_count: 8 };
    const fromLayoutPage = withLayoutNames(decisionLink, row, layoutHref({ id: kEvaluation.id }, 90) + '&annotation_id=' + annotation);
    assert.equal(fromLayoutPage, decisionLink + '&annotation_a=' + annotation);
    assert.equal(withLayoutNames(decisionLink + '#compare-pick', row, `/layout?key=${'7'.repeat(64)}&id=${kEvaluation.id}&ar=90&annotation_id=${annotation}`),
      decisionLink + '&annotation_a=' + annotation + '#compare-pick');
    // No names in the layout page's address, or names of another record: the link is unchanged.
    assert.equal(withLayoutNames(decisionLink, row, layoutHref({ id: kEvaluation.id }, 90)), decisionLink);
    assert.equal(withLayoutNames(decisionLink, row, layoutHref({ id: full.id }, 90) + '&annotation_id=' + annotation), decisionLink);
    // A 64-electrode layout keeps its link (64-point behaviour unchanged).
    const fullLink = decision.decisionHref([full.id], decision.jointDecisionThresholds(90));
    assert.equal(withLayoutNames(fullLink, full, layoutHref({ id: full.id }, 90) + '&annotation_id=' + annotation), fullLink);
    for (const [href, names] of [[fromLayoutPage, custom], [decisionLink, LABELS]]) {
      const { harness, writes } = await controllerHarness(t, { mode: 'compare', search: new URL(href, 'http://localhost').search, records });
      await harness.waitFor(value => value.shown.length === 1);
      assert.deepEqual(harness.current.design.electrode_names, names);
      await harness.act(value => value.runEvaluation('perturb'));
      await harness.act(value => value.setNoiseModelId('spatial_20'));
      await harness.act(value => value.runEvaluation('evaluate'));
      assert.deepEqual(writes.map(body => [body.schema, body.request.action, body.electrode_names]),
        [['design-submission/1', 'perturb', names], ['design-submission/1', 'evaluate', names]]);
      // The page's link to the coordinate page carries the names it has.
      assert.equal(harness.current.coordinateNames, names === custom ? annotation : undefined);
      harness.dispose();
    }
  }
  // On the coordinate page it reopens with its saved result, and with its names when the address names them, as the
  // comparison page's link gives it; it is offset-tested from there.
  {
    const request = { action: 'evaluate', design: scientificDesign(named), radius_mm: 6, seed: 42 };
    const result = { ...resultFor(named), evaluated_xyz_mm: eight.xyz_mm, request };
    const bundles = { [kEvaluation.id]: { schema: 'eeg-reproducibility-bundle/1', record_id: kEvaluation.id, reproduction: { request }, original_record: { result } } };
    const { PositionEvaluationSection } = loadUI('features/decision/position-evaluation-section.tsx');
    const link = coordinateNames => {
      const props = { ...pageState('en', null, null), mode: 'compare', ids: [kEvaluation.id, ''], testTarget: 'a', selectedTargetRecord: kEvaluation, coordinateNames,
        savedEvaluation: false, simulationReady: false };
      const html = render(PositionEvaluationSection, props, 'en'), [, href] = /href="(\/coordinates\?[^"]*)"/.exec(html) ?? [];
      return href?.replaceAll('&amp;', '&');
    };
    assert.equal(link(undefined), decisionLink.replace('/decision?', '/coordinates?'));
    assert.equal(link(annotation), decisionLink.replace('/decision?', '/coordinates?') + '&annotation_a=' + annotation);
    for (const [href, names] of [[link(annotation), custom], [link(undefined), LABELS]]) {
      const { harness, writes } = await controllerHarness(t, { search: new URL(href, 'http://localhost').search, records, bundles });
      await harness.waitFor(value => value.job?.key === kEvaluation.id);
      assert.equal(harness.current.testTarget, 'import'); assert.deepEqual(harness.current.design.electrode_names, names);
      assert.ok(harness.current.result, 'the saved result is shown');
      await harness.act(value => value.runEvaluation('perturb'));
      assert.deepEqual(writes[0].electrode_names, names); assert.deepEqual(writes[0].request, { ...request, action: 'perturb' });
      harness.dispose();
    }
  }
  // A 64-point record opened with names gives the coordinate-page link none (64-point behaviour unchanged).
  {
    const fullAnnotation = { schema: 'eeg-electrode-annotation/1', id: '6'.repeat(64), record_id: full.id, request_sha256: '8'.repeat(64),
      electrode_names: Array.from({ length: 64 }, (_, index) => `E${index + 1}`) };
    const withNames = records.map(record => record.id === full.id ? { ...record, electrode_annotation: fullAnnotation } : record);
    const { harness } = await controllerHarness(t, { mode: 'compare', search: `?a=${full.id}&annotation_a=${fullAnnotation.id}`, records: withNames });
    await harness.waitFor(value => value.loaded && value.shown.some(row => row.id === full.id));
    assert.equal(harness.current.testTarget, 'a'); assert.equal(harness.current.design.xyz_mm.length, 64);
    assert.equal(harness.current.coordinateNames, undefined);
    harness.dispose();
  }
});

const pageState = (locale, design, result, extra = {}) => ({ tx: value => localize(value, locale), locale, dataPrior: null, dataPriorSource: '', setDataPrior() {}, ids: ['', ''], setIds() {}, error: '',
  thresholds: decision.jointDecisionThresholds(90), setThresholds() {}, setImported() {}, importError: '', draftNotice: '', setImportError() {},
  job: result ? { id: 'job', key: 'c'.repeat(64), status: 'completed', message: '设计评价已完成并保存', progress: 1, result } : null, computeError: '',
  testTarget: 'import', setTestTarget() {}, radius: 6, setRadius() {}, seed: 42, setSeed() {}, noiseModelId: 'iid', setNoiseModelId() {}, scenarioId: '', setScenarioId() {},
  robustness: true, setRobustness() {}, action: 'evaluate', showEvaluated: true, setShowEvaluated() {}, here: '/coordinates?ar=90&resume=1', shown: [], loaded: true, choices: [], notes: [],
  design, requestIdentity: 'same', jobIdentity: 'same', result, resultQualification: result ? { state: 'pass', missing: [], failed: [] } : null, computing: false,
  connection: 'connected', reconnect() {}, runEvaluation() {}, cancel() {}, preview: undefined, ...extra });

function renderWorkspace(state, locale, mode = 'coordinates') {
  const workspace = path.join(root, 'features/decision/decision-workspace.tsx'), controller = path.join(root, 'features/decision/use-decision-controller.ts');
  modules.delete(workspace); modules.set(controller, { exports: { useDecisionController: () => state } });
  try { return render(loadUI('features/decision/decision-workspace.tsx').default, { mode }, locale); }
  finally { modules.delete(workspace); modules.delete(controller); }
}

// The note beside a design of 8 to 63 points (plan 0005 slice 6): its session robustness is protocol standard/2, with
// the removal counts of its own point count (8 points: 1 and 2, standard64 8 and 16).
const K_NOTE = '8个电极的布局按稳健性协议standard/2评价：逐个移除每个电极，并随机移除1个和2个电极（标准64在同一随机流中另行抽样，移除相同比例：8个和16个）；电极噪声不均与重新佩戴同64电极布局。';
const ROBUSTNESS_OPTION = '同时评价跨会话稳健性（电极脱落、电极噪声不均、重新佩戴）';
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿\u3000-\u303f\uff00-\uffef]/;

void test('the coordinate page shows an 8-point design with its count and editable names, its conditions with session robustness, its study link and its exports', () => {
  const result = resultFor(named), key = 'c'.repeat(64);
  const robust = { ...result, robustness: robustnessBlockK(8) };
  assert.deepEqual(standard2Levels(8), [{ removed: 1, reference_removed: 8 }, { removed: 2, reference_removed: 16 }]);
  assert.equal(translateText(K_NOTE, 'en'), 'Layouts of 8 electrodes are evaluated for cross-session robustness under protocol standard/2: each electrode is removed in turn, and 1 and 2 electrodes are removed at random (standard 64 loses the same share in its own draws from the same stream: 8 and 16); unequal electrode noise and cap re-placement are as for 64-electrode layouts.');
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    for (const evaluated of [null, result, robust]) {
      const html = renderWorkspace(pageState(locale, named, evaluated), locale), visible = text(html);
      assert.ok(visible.includes(locale === 'en' ? '8 coordinates loaded ·' : '已载入8点 ·'), locale);
      assert.match(html, /data-electrode-names="editable"/);
      assert.ok(visible.includes(tr('查看并编辑电极名称与区域')));
      const inputs = [...html.matchAll(/<input\b[^>]*>/g)].map(match => match[0]);
      LABELS.forEach((name, index) => {
        const input = inputs.find(tag => tag.includes(`aria-label="${tr(`第${index + 1}个电极的名称`)}"`));
        assert.ok(input?.includes(`value="${name}"`), input ?? name);
      });
      // The robustness choice, with the note on standard/2, and the study link (plan 0005 slice 6). The coordinate page
      // offers no offset test at any count: it is the comparison page's (check-i18n.mjs, coordinate import is separate).
      assert.ok(visible.includes(tr(K_NOTE)), locale);
      assert.ok(visible.includes(tr(ROBUSTNESS_OPTION)));
      assert.match(html, /<input type="checkbox" class="mt-1" checked=""\/>/);
      assert.ok(visible.includes(tr('用此坐标创建稳健性研究'))); assert.ok(!visible.includes(tr('运行4次网格偏移')));
      assert.ok(visible.includes(tr('导入Ernie原生毫米坐标系中的8–64点设计。已在前向库中的点直接使用原FEM结果；新位置执行新的FEM计算。其他头模的数字化坐标须先配准。')));
      for (const name of ['electrodes.tsv', 'electrodes.elc', 'electrodes.sfp']) assert.ok(html.includes(name), name);
      assert.match(visible, /· 8 (?:电极|electrodes)/);
      if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
      // The standard/2 block is shown with the result that has one, with every electrode's single removal.
      assert.equal(html.includes('data-robustness-protocol="standard/2"'), evaluated === robust, locale);
      assert.equal([...html.matchAll(/data-single-removal="\d+"/g)].length, evaluated === robust ? 8 : 0);
      if (!evaluated) continue;
      // The result keeps the standard64 reference column and, under the default protocol, hands the 8 points to
      // signal simulation (plan 0005 slice 8) with the names they were saved with.
      assert.ok(visible.includes(tr('标准全头64')));
      assert.ok(html.includes('/layout?id=' + key) && html.includes('/projects?record=' + key));
      assert.ok(html.includes('/reception?record=' + key + '&amp;ar=90&amp;returnTo='), locale);
      assert.ok(visible.includes(tr('用实际评价坐标进行源—接收仿真 →')));
      assert.ok(!visible.includes(tr('此评价已按其噪声模型或电导率情景标注保存到结果库；信号仿真只接受默认协议下的布局。')));
      assert.doesNotMatch(visible, locale === 'en' ? /only accepts 64-electrode|only 64-electrode/ : /信号仿真目前只接受64电极布局/);
      const annotation = 'f'.repeat(64), state = pageState(locale, named, evaluated);
      const withNames = renderWorkspace({ ...state, job: { ...state.job, annotation_id: annotation } }, locale);
      assert.ok(withNames.includes('/reception?record=' + key + '&amp;annotation_id=' + annotation + '&amp;ar=90&amp;returnTo='), locale);
      // Under another noise model the evaluation is saved with its label and goes to no signal simulation.
      const spatial = renderWorkspace(pageState(locale, named, evaluated, { noiseModelId: 'spatial_20' }), locale);
      assert.ok(!spatial.includes('/reception?record='));
      assert.ok(text(spatial).includes(tr('此评价已按其噪声模型或电导率情景标注保存到结果库；信号仿真只接受默认协议下的布局。')));
      assert.equal([...html.matchAll(new RegExp('>' + tr('合格') + '</td>', 'g'))].length, 8);
    }
    // A 64-point design keeps its fixed names, its robustness choice, its study link and its simulation hand-off, and
    // its standard/1 block shows no list of single removals.
    const full = renderWorkspace(pageState(locale, sixtyFour, { ...resultFor(sixtyFour), robustness: robustnessBlock() }), locale), visible = text(full);
    assert.ok(visible.includes(tr('已载入64点 · ').trim()));
    assert.match(full, /data-electrode-names="fixed"/); assert.doesNotMatch(full, /aria-label="[^"]*(?:个电极的名称|Name of electrode)/);
    assert.ok(visible.includes(tr(ROBUSTNESS_OPTION)));
    assert.ok(visible.includes(tr('用此坐标创建稳健性研究')));
    assert.ok(!full.includes('data-partial-design-note')); assert.ok(!visible.includes(tr('运行4次网格偏移')));
    assert.ok(full.includes('data-robustness-protocol="standard/1"')); assert.ok(!full.includes('data-single-removal'));
    assert.ok(full.includes('/reception?record=' + key));
  }
});

void test('the comparison note says which saved layouts this page re-evaluates and offset-tests when the selected one is no design', () => {
  const { PositionEvaluationSection } = loadUI('features/decision/position-evaluation-section.tsx');
  const note = '当前所选方案是64导跨区自适应配额或不满足坐标设计规则的布局；上方已完成并排性能与空间对比。本页的跨条件重新评价与网格偏移适用于8–63导布局和均衡分配的64导布局。';
  const state = pageState('en', null, null);
  const props = { ...state, mode: 'compare', ids: ['a'.repeat(64), ''], shown: [], testTarget: 'a', selectedTargetRecord: { id: 'a'.repeat(64) }, design: null,
    savedEvaluation: false, simulationReady: false };
  for (const locale of ['zh-CN', 'en']) {
    const visible = text(render(PositionEvaluationSection, props, locale));
    assert.ok(visible.includes(translateText(note, locale)), locale);
    if (locale === 'en') { assert.match(visible, /apply to layouts of 8–63 electrodes and to equal-split 64-electrode layouts/); assert.doesNotMatch(visible, /[㐀-鿿]/); }
    // A selected layout that is a design, 8 points included, has no such note.
    const k = text(render(PositionEvaluationSection, { ...props, design: named }, locale));
    assert.ok(!k.includes(translateText(note, locale)), locale);
  }
});

void test('the comparison page offers the 3, 6 and 10 mm offset test and session robustness under standard/2 for an 8-point layout', () => {
  const { PositionEvaluationSection } = loadUI('features/decision/position-evaluation-section.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    for (const design of [named, sixtyFour]) {
      const props = { ...pageState(locale, design, null), mode: 'compare', ids: ['a'.repeat(64), ''], testTarget: 'a', selectedTargetRecord: { id: 'a'.repeat(64) },
        savedEvaluation: false, simulationReady: false };
      const html = render(PositionEvaluationSection, props, locale), visible = text(html);
      assert.ok(visible.includes(tr('网格偏移上限').trim()), locale);
      assert.deepEqual([...html.matchAll(/<option value="(\d+)"[^>]*>\d+ mm<\/option>/g)].map(match => Number(match[1])), [...decision.PERTURBATION_RADII]);
      assert.match(html, new RegExp('<button[^>]*>' + tr('运行4次网格偏移') + '</button>'));
      assert.doesNotMatch(html, new RegExp('<button[^>]*disabled=""[^>]*>' + tr('运行4次网格偏移')));
      assert.ok(visible.includes(tr('网格测试固定区域标签，对每区施加同方向目标偏移，再匹配邻近候选点。输出实际位移、目标匹配误差和未移动比例；这是离散网格敏感性检查。')));
      // Session robustness for both (plan 0005 slice 6); the 8-point layout's note gives its standard/2 counts. The study
      // link is the coordinate page's.
      assert.ok(visible.includes(tr(ROBUSTNESS_OPTION)), locale);
      assert.equal(visible.includes(tr(K_NOTE)), design === named, locale);
      assert.ok(!visible.includes(tr('用此坐标创建稳健性研究')), locale);
      if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
    }
    // The page's introduction says which layouts take the offset test.
    const intro = text(renderWorkspace(pageState(locale, named, null), locale, 'compare'));
    assert.ok(intro.includes(tr('选择两个已保存布局（支持8–64导及跨区自适应配额），并排核对约束、空间分布与三项保留率；8–63导布局和64导均衡方案还可检查网格位置偏移。')), locale);
    if (locale === 'en') assert.match(intro, /test grid position shifts on 8–63-channel layouts and 64-channel equal-split designs/);
  }
});

void test('an 8-point offset result shows each trial with its own count and one coordinate row per electrode with its name, and exports them', () => {
  const { PositionEvaluationSection, OffsetTrialCoordinates } = loadUI('features/decision/position-evaluation-section.tsx');
  const result = perturbResultFor(named);
  // One row per electrode, in the design's order, with its name, region, bank point, displacement and bank index.
  const rows = decision.offsetTrialRows(named, result.trials[1]);
  assert.equal(rows.length, 8); assert.deepEqual(rows.map(row => row.name), LABELS);
  assert.deepEqual(rows.map(row => row.region), named.region_indices); assert.deepEqual(rows.map(row => row.xyz_mm), result.trials[1].xyz_mm);
  assert.deepEqual(rows.map(row => row.candidate_bank_index), result.trials[1].candidate_bank_indices);
  rows.forEach((row, index) => assert.ok(Math.abs(row.displacement_mm - Math.hypot(2, index % 2)) < 1e-12));
  // Nothing assumes 64 rows: a trial without one point per electrode has none.
  assert.equal(decision.offsetTrialRows(named, { ...result.trials[0], xyz_mm: result.trials[0].xyz_mm.slice(1) }), null);
  assert.equal(decision.offsetTrialRows(named, { ...result.trials[0], xyz_mm: undefined }), null);
  // Each trial's CSV is the import template with the names and reads back as that trial's layout.
  const csv = decision.offsetTrialCSV(named, result.trials[2]), back = parseDesign(csv);
  assert.equal(csv.split('\n').length, 10); assert.deepEqual(back.electrode_names, LABELS);
  assert.deepEqual(back.xyz_mm, result.trials[2].xyz_mm); assert.deepEqual(back.region_indices, named.region_indices);
  // The evaluation export carries the names of its rows; a 64-point design without names writes the result alone, as before.
  const exported = JSON.parse(decision.positionEvaluationJSON(result, named));
  assert.deepEqual(exported.electrode_names, LABELS); assert.deepEqual(exported.trials, result.trials);
  const full = perturbResultFor(sixtyFour);
  assert.equal(decision.positionEvaluationJSON(full, sixtyFour), JSON.stringify(full, null, 2));
  assert.equal(decision.positionEvaluationJSON(full, null), JSON.stringify(full, null, 2));
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const props = { ...pageState(locale, named, result), mode: 'compare', action: 'perturb', ids: ['a'.repeat(64), ''], testTarget: 'a',
      selectedTargetRecord: { id: 'a'.repeat(64) }, savedEvaluation: false, simulationReady: false };
    const html = render(PositionEvaluationSection, props, locale), visible = text(html);
    // The summary ends with its locale's full stop, and English lists the metrics below the reference line with commas.
    if (locale === 'en') assert.doesNotMatch(visible, /[。、]/);
    else assert.match(visible, /mm。/);
    assert.ok(visible.includes(tr('本次坐标评价：') + tr('均高于启用参考线') + (locale === 'en' ? '.' : '。')), locale);
    const failed = text(render(PositionEvaluationSection, { ...props, resultQualification: { state: 'fail', missing: [], failed: ['场重建保留率', '定位效用保留率'] } }, locale));
    if (locale === 'en') {
      assert.doesNotMatch(failed, /[。、]/);
      assert.ok(failed.includes('below reference line: Model-based field reconstruction retention, Localization utility retention.'), failed);
    } else assert.ok(failed.includes('本次坐标评价：低于参考线：模型场重建保留率、定位效用保留率。'), failed);
    // The trial table: one row per trial, its scores, the 8-point spacing check and the rejected trial's reason.
    const passed = locale === 'en' ? '8 distinct points; spacing passes' : '8点互异，点距通过';
    assert.equal(tr('8点互异，点距通过'), passed);
    assert.equal([...html.matchAll(new RegExp('>' + passed + '</td>', 'g'))].length, 3, locale);
    assert.ok(!visible.includes(tr('64点互异，点距通过')), locale);
    assert.ok(html.includes('>' + tr('偏移后点距小于4 mm') + '</td>'), locale);
    for (const value of ['80.00%', '79.00%', '78.00%', '75.00%', '74.00%', '73.00%']) assert.ok(visible.includes(value), value);
    // The coordinates of every trial: 8 rows each, with the names, and a CSV per trial.
    assert.match(html, /data-offset-trial-coordinates/);
    assert.equal([...html.matchAll(/data-offset-trial="\d"/g)].length, 4);
    for (const trial of result.trials) {
      const block = html.split(`data-offset-trial="${trial.index}"`)[1].split('data-offset-trial=')[0];
      assert.equal([...block.matchAll(/<tr class="border-b border-border\/60/g)].length, 8, `${locale}: trial ${trial.index}`);
      LABELS.forEach(name => assert.ok(block.includes(`>${name}</td>`), name));
      trial.candidate_bank_indices.forEach(index => assert.ok(block.includes(`>${index}</td>`), String(index)));
      // Coordinates are shown to 0.01 mm (the CSV keeps them whole).
      trial.xyz_mm.flat().forEach(value => assert.ok(block.includes(`>${value.toFixed(2)}</td>`), String(value)));
      assert.ok(text(block).includes(tr(`偏移试验${trial.index + 1}`)), `${locale}: trial ${trial.index}`);
    }
    // A CSV of each trial that passed the 4 mm spacing check; a geometry-rejected trial's points are closer than 4 mm,
    // which every evaluation refuses, so it lists its coordinates only and the note says so.
    const exports = markup => text(markup).split(tr('导出此次偏移坐标（CSV）')).length - 1;
    assert.equal(exports(html), 3);
    for (const trial of result.trials) {
      const block = html.split(`data-offset-trial="${trial.index}"`)[1].split('data-offset-trial=')[0];
      assert.equal(exports(block), trial.status === 'completed' ? 1 : 0, `${locale}: trial ${trial.index}`);
    }
    assert.ok(visible.includes(tr('每行是一个电极在此次偏移后所处的候选库位置；位移相对提交的坐标计算。点距通过的试验可导出CSV（坐标导入模板），重新导入评价；点距未通过的试验只列出坐标。')));
    if (locale === 'en') assert.match(visible, /a trial that fails it lists its coordinates only/);
    assert.ok(visible.includes(tr('查看每次偏移后的电极坐标')) && visible.includes(tr('相对提交坐标的位移')) && visible.includes(tr('候选库编号')));
    assert.ok(visible.includes(tr('导出本次评价与偏移坐标')));
    if (locale === 'en') {
      assert.match(visible, /Shift trial 4 · Electrode spacing after displacement is less than 4 mm/);
      assert.doesNotMatch(visibleText(html), /[㐀-鿿]/);
    }
    // 64 points keep their word for word spacing check, and their trials list 64 rows.
    const sixty = render(PositionEvaluationSection, { ...props, design: sixtyFour, result: full }, locale);
    assert.equal([...sixty.matchAll(new RegExp('>' + tr('64点互异，点距通过') + '</td>', 'g'))].length, 3, locale);
    const sixtyTrials = render(OffsetTrialCoordinates, { design: sixtyFour, trials: full.trials }, locale);
    assert.equal([...sixtyTrials.matchAll(/<tr class="border-b border-border\/60/g)].length, 256);
    assert.equal(exports(sixtyTrials), 3);
  }
  // A nominal result has no trial section.
  assert.equal(render(OffsetTrialCoordinates, { design: named, trials: [] }, 'en'), '');
});

// Saved layouts as the comparison page and the layout page see them (plan 0005 slice 5): re-evaluation under other
// conditions and the offset test take every valid design, 8 to 63 points in any allocation or a balanced 64.
const savedLayout = design => ({ xyzMm: design.xyz_mm, regionIndices: design.region_indices, referenceXyzMm: sixtyFour.xyz_mm });
const search = (extra) => ({ region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], ...extra });
const savedRecords = {
  kEvaluation: { id: 'd'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', label: 'K evaluation', region_count: 4, mode: 'imported_coordinates',
    spacing_mm: 4, compatible: false, request: null, geometry: null, metrics, layout: savedLayout(eight), provenance: {} },
  kSearch: { id: 'e'.repeat(64), dataset_id: 'cache', status: 'completed', label: 'K search', region_count: 4, mode: 'preset', spacing_mm: 4, compatible: true,
    request: { region_count: 4, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR', 'AL', 'AR'], electrode_count: 8 }, geometry: null, metrics, layout: savedLayout(eight), provenance: {} },
  // A 12-point adaptive search: 4 and 8 electrodes, a valid design under decision K4.
  kAdaptive: { id: '1'.repeat(64), dataset_id: 'cache', status: 'completed', label: 'K adaptive search', region_count: 2, mode: 'preset', spacing_mm: 4, compatible: true,
    request: search({ allocation_mode: 'adaptive', electrode_count: 12 }), geometry: null, metrics,
    layout: { xyzMm: sixtyFour.xyz_mm.slice(0, 12), regionIndices: Array.from({ length: 12 }, (_, index) => Number(index >= 4)), referenceXyzMm: sixtyFour.xyz_mm }, provenance: {} },
  full: { id: 'f'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', label: '64 evaluation', region_count: 2, mode: 'imported_coordinates',
    spacing_mm: 4, compatible: false, request: null, geometry: null, metrics, layout: savedLayout(sixtyFour), provenance: {} },
  fullSearch: { id: '2'.repeat(64), dataset_id: 'cache', status: 'completed', label: '64 search', region_count: 2, mode: 'preset', spacing_mm: 4, compatible: true,
    request: search(), geometry: null, metrics, layout: savedLayout(sixtyFour), provenance: {} },
  // An adaptive 64-point search, 48 and 16 electrodes: no design (64 points are balanced).
  adaptive: { id: '3'.repeat(64), dataset_id: 'cache', status: 'completed', label: 'Adaptive 64 search', region_count: 2, mode: 'preset', spacing_mm: 4, compatible: true,
    request: search({ allocation_mode: 'adaptive' }), geometry: null, metrics,
    layout: { ...savedLayout(sixtyFour), regionIndices: sixtyFour.region_indices.map((_, index) => Number(index >= 48)) }, provenance: {} },
};

void test('the comparison cards offer the offset test for every valid design, 8 points included, as the page controller does', () => {
  const { LayoutPairComparisonPanel } = loadUI('features/decision/layout-pair-comparison-panel.tsx');
  const { kEvaluation, kSearch, full, adaptive } = savedRecords;
  const note = '仅8–63导布局和64导均衡方案支持偏移测试';
  assert.equal(decision.tryComparisonDesign(kEvaluation).xyz_mm.length, 8); assert.equal(decision.tryComparisonDesign(kSearch).xyz_mm.length, 8);
  assert.equal(decision.tryComparisonDesign(full).xyz_mm.length, 64); assert.equal(decision.tryComparisonDesign(adaptive), null);
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const cards = (records, testTarget) => text(render(LayoutPairComparisonPanel, { shown: records, ids: records.map(record => record.id), locale, testTarget, onSelectTarget() {} }, locale));
    for (const k of [kEvaluation, kSearch]) {
      // Either card is the target or can be made the target, whichever slot the K layout takes.
      for (const records of [[k, full], [full, k]]) for (const target of ['a', 'b']) {
        const visible = cards(records, target);
        assert.ok(visible.includes(tr('当前偏移测试对象')) && visible.includes(tr('设为偏移测试对象')), `${locale}: ${k.label} ${target}`);
        assert.ok(!visible.includes(tr(note)), `${locale}: ${k.label}`);
      }
    }
    // An adaptive 64-point layout is no design: its card says which layouts take the test.
    const visible = cards([adaptive, kSearch], 'b');
    assert.ok(visible.includes(tr(note)) && visible.includes(tr('当前偏移测试对象')) && !visible.includes(tr('设为偏移测试对象')), locale);
    if (locale === 'en') { assert.match(visible, /Offset test takes 8–63 electrodes or 64 equal-split channels/); assert.doesNotMatch(visible, /[㐀-鿿]/); }
  }
});

void test('the layout page offers re-evaluation and the offset test for every valid design, 8 points included, not an adaptive 64', async () => {
  const { offersConditionTests } = await import('../lib/layout-page.ts');
  // Listing rows: the service lists a coordinate evaluation without request or layout, and one of 8 to 63 points with
  // its electrode_count (jobs/library.py _design_listing).
  const listed = ({ layout: _layout, provenance: _provenance, ...summary }, extra = {}) => ({ ...summary, ...extra });
  const { kEvaluation, kSearch, kAdaptive, full, fullSearch, adaptive } = savedRecords;
  // The listing row decides as the comparison page does with the full record (tryComparisonDesign).
  for (const [record, offered] of [[listed(kEvaluation, { electrode_count: 8 }), true], [listed(kSearch), true], [listed(kAdaptive), true], [listed(full), true],
    [listed(fullSearch), true], [listed(adaptive), false]]) {
    assert.equal(offersConditionTests(record), offered, record.label);
    assert.equal(!!decision.tryComparisonDesign(Object.values(savedRecords).find(saved => saved.id === record.id)), offered, record.label);
  }
  assert.equal(offersConditionTests(listed(full, { status: 'no_layout' })), false);
  assert.equal(offersConditionTests(listed(kSearch, { status: 'no_layout' })), false);
  assert.equal(offersConditionTests(listed(full, { dataset_id: 'offline_radius' })), false);
  assert.equal(offersConditionTests(listed(kSearch, { dataset_id: 'historical_area' })), false);
  // The page decides both its buttons with this rule: the offset link, and which of the two is the filled one.
  const page = fs.readFileSync(path.join(root, 'features/layout/layout-workspace.tsx'), 'utf8');
  assert.match(page, /\{offersConditionTests\(shown\) && <>\s*<a className=\{buttonVariants\(\{ variant: 'default' \}\)\} href=\{compare\}>\{tx\('在其他条件下评价 · 位置偏移测试'\)\}/);
  assert.match(page, /variant: offersConditionTests\(shown\) \? 'outline' : 'default' \}\)\} href=\{compare \+ '#compare-pick'\}>/);
  // Both links carry the electrode names the page was opened with (withLayoutNames, tested with the controller above).
  assert.match(page, /const compare = shown \? withLayoutNames\(decisionHref\(\[shown\.id\], jointDecisionThresholds\(ar\)\), shown, '\/layout\?' \+ search\) : '';/);
  assert.doesNotMatch(page, /shown\.request\?\.electrode_count/);
  // The page reads its record with those names, so its details, exports and bundle carry them, and keeps them in its own address.
  assert.match(page, /const annotation = shown \? recordAnnotationId\('\/layout\?' \+ search, shown\.id\) : undefined;/);
  assert.match(page, /readLibraryRecord\(shown\.id, \{ signal: controller\.signal, errorMessage: '[^']+' \}, annotation\)/);
  assert.match(page, /\}, \[shown, annotation\]\);/);
  assert.match(page, /\+ \(annotation \? '&annotation_id=' \+ annotation : ''\) : '\/layout';/);
  assert.equal(recordAnnotationId('/layout?id=' + kEvaluation.id + '&annotation_id=' + 'c'.repeat(64) + '&ar=90', kEvaluation.id), 'c'.repeat(64));
  assert.equal(recordAnnotationId('/layout?key=' + 'd'.repeat(64) + '&id=' + kEvaluation.id + '&ar=90', kEvaluation.id), undefined);
  // The details' "加入方案对比" link keeps the names a K record was read with; a 64-point one keeps its link.
  const annotated = (record) => ({ ...record, electrode_annotation: { id: 'e'.repeat(64), record_id: record.id, electrode_names: [] } });
  const compareOf = (record) => new URL(savedLayoutActions(record, 90, '/layout?id=' + record.id).compare, 'http://localhost').searchParams;
  assert.equal(compareOf(annotated(kEvaluation)).get('annotation_a'), 'e'.repeat(64));
  assert.equal(compareOf(annotated(kEvaluation)).get('a'), kEvaluation.id);
  assert.equal(compareOf(kEvaluation).get('annotation_a'), null);
  assert.equal(compareOf(annotated(full)).get('annotation_a'), null);
  assert.equal(translateText('在其他条件下评价 · 位置偏移测试', 'en'), 'Evaluate under other conditions · Position displacement test');
});

// Robustness studies of K layouts (plan 0005 slice 6): the record picker, the draft, the hand-off from the coordinate
// page and the layout page, the study detail and its export, each with the layout's names.
const memory = () => { const items = new Map(); return { setItem: (key, value) => items.set(key, value), getItem: key => items.get(key) ?? null }; };
const custom8 = LABELS.map(name => name + '-cap');
const annotationOf = (record, id, names) => ({ schema: 'eeg-electrode-annotation/1', id, record_id: record.id, request_sha256: '8'.repeat(64), electrode_names: names });

void test('the study record picker offers 8-point layouts with their saved names and hands them over with names; the coordinate and layout pages link them', () => {
  const { studyDesignChoices } = loadUI('features/robustness/record-design-picker.tsx');
  const listed = ({ layout: _layout, provenance: _provenance, ...summary }, extra = {}) => ({ ...summary, ...extra });
  const { kEvaluation, full } = savedRecords;
  const library = { records: [listed(kEvaluation, { electrode_count: 8, layout_key: '7'.repeat(64) }), listed(full, { layout_key: '6'.repeat(64) })],
    electrode_annotations: [annotationOf(kEvaluation, '9'.repeat(64), custom8), annotationOf(full, '5'.repeat(64), Array.from({ length: 64 }, (_, index) => `N${index}`)),
      { id: 'not-a-digest', record_id: kEvaluation.id, electrode_names: custom8 }] };
  for (const locale of ['zh-CN', 'en']) {
    const saved = translateText('已保存的电极名称', locale), choices = studyDesignChoices(library, locale, saved);
    // The K layout, once more with its saved names; the 64-electrode layout keeps its one choice.
    assert.deepEqual(choices.map(choice => [choice.value, choice.id, choice.annotation_id]),
      [[kEvaluation.id, kEvaluation.id, undefined], [`${kEvaluation.id}:${'9'.repeat(64)}`, kEvaluation.id, '9'.repeat(64)], [full.id, full.id, undefined]]);
    assert.equal(choices[1].title, `${choices[0].title} · ${saved} 99999999`);
    if (locale === 'en') for (const choice of choices) assert.doesNotMatch(choice.title, CHINESE);
  }
  // The picker reads the chosen record with the chosen names and gives the draft its design (no 64-point refusal).
  const picker = fs.readFileSync(path.join(root, 'features/robustness/record-design-picker.tsx'), 'utf8');
  assert.match(picker, /apiJson<\{ record: SavedRecord \}>\('\/api\/local-compute\/library\/' \+ choice\.id \+ query,/);
  assert.match(picker, /const design = studyDesign\(exportDesign\(record\)\);/); assert.doesNotMatch(picker, /!== 64/);
  // What the draft gets: the saved names, else the default 10-05 labels; a 64-point layout keeps its own.
  const namedRecord = { ...kEvaluation, electrode_annotation: annotationOf(kEvaluation, '9'.repeat(64), custom8) };
  assert.deepEqual(studyDesign(decision.exportDesign(namedRecord)).electrode_names, custom8);
  assert.deepEqual(studyDesign(decision.exportDesign(kEvaluation)).electrode_names, LABELS);
  assert.equal(studyDesign(decision.exportDesign(full)).electrode_names, undefined);
  // Both pages link every valid design to a study draft: the coordinate page (rendered above with the link) and the
  // layout page, which hands over the design it read, with the names in its address.
  const page = fs.readFileSync(path.join(root, 'features/layout/layout-workspace.tsx'), 'utf8');
  // Slice 9: with the layout's own minimum spacing.
  assert.match(page, /\{design && !isLegacyRecord\(shown\) && <CoordinateStudyLink design=\{design\} spacing=\{layoutSpacingMm\(record\)\} \/>\}/); assert.doesNotMatch(page, /design\.xyz_mm\.length === 64/);
  for (const [record, names] of [[kEvaluation, LABELS], [namedRecord, custom8]]) {
    const storage = memory(); saveStudyHandoff(storage, decision.exportDesign(record));
    const handed = readStudyHandoff(storage);
    assert.equal(handed.xyz_mm.length, 8); assert.deepEqual(handed.electrode_names, names);
    assert.deepEqual([handed.xyz_mm, handed.region_indices], [named.xyz_mm, named.region_indices]);
  }
  const { CoordinateStudyLink } = loadUI('features/robustness/coordinate-study-link.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const visible = text(render(CoordinateStudyLink, { design: named }, locale));
    assert.ok(visible.includes(translateText('用此坐标创建稳健性研究', locale)));
    if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
  }
});

void test('a study draft of an 8-point design shows its count and names, and every protocol takes it', () => {
  const { StudyDraftSection } = loadUI('features/robustness/study-draft-section.tsx');
  const draft = design => ({ input: { design, title: 'K study', setTitle() {}, chooseDesign() {}, readFile: async () => {}, error: '', loading: false },
    disabled: false, busy: false, protocol: 'grid_displacements', setProtocol() {}, cases: [{ seed: '42', radius: '6' }], setCases() {}, batchStartSeed: '42',
    setBatchStartSeed() {}, noiseModelId: 'iid', setNoiseModelId() {}, scenarioId: '', setScenarioId() {}, notes: '', setNotes() {}, heads: [{ head_id: 'ixi002' }],
    headsError: '', setHeadsError() {}, formError: '', setFormError() {}, onCreate: async () => {} });
  const design = studyDesign({ ...named, electrode_names: custom8 });
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    for (const protocol of ['noise_seeds', 'grid_displacements', 'heads']) {
      const html = render(StudyDraftSection, { ...draft(design), protocol }, locale), visible = text(html);
      assert.ok(visible.includes(`Eight-channel fixture · 8 ${tr('电极')} · 4 ${tr('区').trim()}`), locale);
      const rows = [...html.matchAll(/<tr class="border-b border-border\/60 last:border-0"><td[^>]*>([^<]*)<\/td>/g)].map(match => match[1]);
      assert.deepEqual(rows, custom8, `${locale} ${protocol}`);
      assert.ok(visible.includes(tr('导入8–64电极CSV或JSON')), locale);
      if (protocol === 'grid_displacements') assert.ok(visible.includes(tr('每案例执行原4次网格偏移；每个电极须是候选前向库中的点，半径使用毫米。')), locale);
      if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
    }
    // A 64-point draft keeps its count.
    assert.ok(text(render(StudyDraftSection, draft(studyDesign(sixtyFour)), locale)).includes(`Sixty-four fixture · 64 ${tr('电极')} · 2 ${tr('区').trim()}`), locale);
  }
  for (const [protocol, rows] of [['noise_seeds', [{ seed: '42', radius: '6' }, { seed: '43', radius: '6' }]], ['grid_displacements', [{ seed: '42', radius: '10' }]],
    ['heads', [{ seed: '42', radius: '6', head: 'ixi002' }]]]) {
    const input = createStudyInput(design, protocol, rows, 'K study', '');
    assert.equal(input.design.xyz_mm.length, 8, protocol); assert.deepEqual(input.design.electrode_names, custom8, protocol);
  }
});

void test('an 8-point study shows its names, its count and every trial\'s electrodes, and its export keeps the original bytes', async () => {
  const { StudyDetailSection } = loadUI('features/robustness/study-detail-section.tsx');
  const id = '18358bf4-143e-4431-8456-b99328462b37', summary = { n: 1, median: .8, p10: .8, p90: .8 };
  const studyOf = (design, names) => {
    const trials = perturbResultFor(design).trials, request = { action: 'perturb', design: scientificDesign(design), radius_mm: 6, seed: 42 };
    return { schema: 'eeg-robustness-study/1', id, title: 'K study', notes: '', protocol: 'grid_displacements', status: 'completed', revision: 3,
      created_at: '2026-11-29T00:00:00Z', updated_at: '2026-11-29T00:01:00Z', design: scientificDesign(design), annotation: names ? { electrode_names: names } : {},
      cases: [{ index: 0, request, key: 'a'.repeat(64), status: 'completed', receipt_id: null, error: null,
        summary: { nominal: metrics, trials, valid_trials: 3, rejected_trials: 1, trial_metrics: { field_relative: summary } } }],
      aggregation: { protocol: 'grid_displacements', case_count: 1, completed_cases: 1, failed_cases: 0, cancelled_cases: 0, pending_cases: 0, quantile_method: 'type7_linear',
        interpretation: 'Ernie_within_model_empirical_cases', groups: [{ radius_mm: 6, case_count: 1, completed_cases: 1, failed_cases: 0, nominal: { field_relative: summary },
          trial_case_medians: { field_relative: summary }, trial_case_p10: { field_relative: summary } }] } };
  };
  const props = study => ({ study, disabled: false, controller: { act: async () => {}, busy: false, reload() {}, connection: 'connected' }, exporting: { busy: false, error: '', run: async () => {} } });
  const study = studyOf(named, custom8);
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(StudyDetailSection, props(study), locale), visible = text(html);
    assert.ok(visible.includes(`Eight-channel fixture · 8 ${tr('电极')} · Ernie · mm`), locale);
    // The input table: one row per point with its name.
    const inputRows = [...html.matchAll(/<tr class="border-b border-border\/60 last:border-0"><td class="px-3 py-1\.5 font-medium">([^<]*)<\/td><td class="px-2\.5 py-1\.5 font-mono tabular-nums">\d<\/td><td/g)];
    assert.ok(inputRows.length >= 8);
    assert.deepEqual(inputRows.slice(0, 8).map(match => match[1]), custom8, locale);
    // Every trial lists its 8 electrodes with their names; a trial that passed the spacing check exports its CSV.
    const trials = [...html.matchAll(/data-offset-trial="(\d+)"/g)].map(match => Number(match[1]));
    assert.deepEqual(trials, [0, 1, 2, 3], locale);
    for (const trial of study.cases[0].summary.trials) {
      const rows = decision.offsetTrialRows({ ...study.design, electrode_names: custom8 }, trial);
      assert.deepEqual(rows.map(row => row.name), custom8);
      if (trial.status === 'completed') assert.deepEqual(parseDesign(decision.offsetTrialCSV({ ...study.design, electrode_names: custom8 }, trial)).electrode_names, custom8);
    }
    assert.equal(visible.split(tr('导出此次偏移坐标（CSV）')).length - 1, 3, locale);
    if (locale === 'en') assert.doesNotMatch(visible, CHINESE);
  }
  // A 64-point study lists its 64 points (E1 … E64 without names) and 64 rows per trial.
  const fullHtml = render(StudyDetailSection, props(studyOf(sixtyFour)), 'zh-CN');
  assert.ok(text(fullHtml).includes('Sixty-four fixture · 64 电极 · Ernie · mm'));
  assert.ok(fullHtml.includes('>E64</td>'));
  // The export is the service's text, byte for byte, names and K trial rows included.
  const { exportRobustnessStudy } = await import('../client/robustness.ts');
  const raw = JSON.stringify({ schema: 'eeg-robustness-study-export/1', study, cases: [{ index: 0, key: 'a'.repeat(64), source_sha256: null, cache: null, cache_json: '{"v":-0}' }] }) + '\r\n';
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response(raw, { headers: { 'X-EEG-API-Version': '1' } });
  try {
    const exported = await exportRobustnessStudy(id);
    assert.equal(exported, raw);
    const parsed = JSON.parse(exported);
    assert.deepEqual(parsed.study.annotation.electrode_names, custom8);
    assert.ok(parsed.study.cases[0].summary.trials.every(trial => trial.xyz_mm.length === 8));
  } finally { globalThis.fetch = original; }
});
