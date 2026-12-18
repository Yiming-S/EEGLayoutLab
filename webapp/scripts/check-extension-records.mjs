/**
 * Records of requests that select a plugin (plan 0006, slice 6), read by the web app with no plugin installed: the
 * synthetic `design-evaluation/3` records of contracts/fixtures/plugin-records (a noise plugin, two metric plugins,
 * both together), as the library lists them (jobs/reception_records.py; tests/service/test_plugin_records.py holds
 * the service to them). Their labels come from the record in both languages, with the declared label and options, a
 * plugin's noise model is never shown or restored as independent noise and is compared as a model (id, canonical
 * options, code), never by label, comparison groups add the noise plugin's `identity_sha256` as Python's do, the
 * library keeps one record per plugin, options and code, the details, comparison and report show the metric outputs as
 * declared, and the showcase copies and renders such a record with no discovery and no request.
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
import { CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, isPluginNoiseModel, noiseModelId, noiseModelLabel, normalizeDataPrior, normalizeNoiseModel } from '../contracts/scientific-options.mjs';
import * as decision from '../lib/design-decision.ts';
import { localizedRecordTitle } from '../lib/i18n/records.ts';
import { isolateText, translateText, withoutBidiControls } from '../lib/i18n/core.ts';
import { comparisonGroup } from '../lib/pareto.ts';
import { exportParetoCsv, exportParetoJson, paretoConditionLabels, paretoFigureSvg } from '../lib/pareto-exports.ts';
import { plotFigureSvg } from '../lib/layout-figure.ts';
import { analyzeHardwareSizing, exportHardwareCadCsv, exportHardwareCadJson } from '../lib/hardware-sizing.ts';
import { exportHardwareOpenScad, hardwareSizingFigureSvg } from '../lib/hardware-cad-exports.ts';
import { SUBJECT_HEAD_PRESETS, exportPersonalizedMontageJson, morphLayoutToSubject } from '../lib/head-personalization.ts';
import { layoutSummaryMarkdown } from '../lib/layout-exports.ts';
import { evaluationLabels } from '../lib/layout-page.ts';
import { latestPerCondition } from '../lib/records-catalog.ts';
import {
  PLUGIN_RESTORE_UNAVAILABLE, extensionMetricRows, extensionMetricUnion, formatMetricValue, pluginNoiseIdentity, recordPluginNoiseLabel, selectsPlugin,
} from '../lib/extension-records.ts';
import { recordSearchText } from '../lib/i18n/records.ts';
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from '../lib/showcase-display-copy.ts';
import { showcaseDisplayCopy } from './build-showcase-data.mjs';
import { apiFetch } from '../client/task-client.ts';
import { canCompareRecord } from '../lib/workspace-navigation.ts';
import { safeReturnHref } from '../lib/ui-language.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';
import { PLUGIN_API_VERSION } from '../lib/plugin-options.ts';

const root = path.resolve(import.meta.dirname, '..');
const NAMES = ['noise', 'metrics', 'both'];
/** A `GET /api/extensions` answer whose evaluation interpreter was listed and holds no plugin. */
const LISTS_NONE = { schema: 'eeglayoutlab-extensions/1', api_version: PLUGIN_API_VERSION, plugins: true,
  builtins: [], environments: [{ roles: ['evaluation', 'search'], plugins: [] }] };
const NOISE = 'noise_models:example.exponential';
/** A fixture: 0.5's (`release` ''), or 1.0's (`'1.0'`), whose plugins' declarations and so identities differ (plan 0007, Q13). */
const cache = (name, release = '') => JSON.parse(fs.readFileSync(path.join(root, '../contracts/fixtures/plugin-records', release, `${name}.json`), 'utf8'));
const HAN = /[㐀-鿿]/;

/** The library's record of a fixture, as jobs/reception_records.py builds it (its listing row has no layout). */
function libraryRecord(saved) {
  const result = saved.result, design = result.request.design, nominal = result.nominal;
  const given = Object.fromEntries([...(result.request.noise_model?.kind === 'plugin' ? [[`noise_models:${result.request.noise_model.id}`, result.request.noise_model.options]] : []),
    ...(result.request.extension_metrics ?? []).map(item => [`metrics:${item.id}`, item.options])]);
  const options = (key, declaration) => Object.fromEntries(Object.entries(declaration.option_schema.properties).map(([name, spec]) => [name, {
    label: spec['x-label'], ...('x-unit' in spec ? { unit: spec['x-unit'] } : {}), ...('x-enum-labels' in spec ? { enum_labels: spec['x-enum-labels'] } : {}),
    value: given[key][name] }]));
  const extensions = Object.fromEntries(Object.entries(result.provenance.extensions).map(([key, item]) => [key, {
    label: item.declaration.label, identity_sha256: item.identity_sha256, options: options(key, item.declaration),
    ...(key.startsWith('noise_models:') ? { calibration: item.declaration.calibration } : { outputs: item.declaration.outputs }) }]));
  return {
    id: saved.key, dataset_id: 'design_evaluation', label: design.name, status: 'completed', region_count: 2, mode: 'imported_coordinates',
    spacing_mm: 4, compatible: false, request: null, geometry: null, finished_at: saved.finished_at,
    ...(result.request.noise_model ? { evaluation_condition: { noise_model: result.request.noise_model } } : {}),
    metrics: { ...nominal, conditional_global: Math.min(nominal.field_relative, nominal.sensitivity_tail, nominal.localization_relative) },
    extensions, ...(result.extension_metrics ? { extension_metrics: result.extension_metrics } : {}),
    layout: { id: saved.key, xyzMm: result.evaluated_xyz_mm, regionIndices: design.region_indices },
    provenance: { ...result.provenance, forward_mode: result.forward_mode },
  };
}
const records = Object.fromEntries(NAMES.map(name => [name, libraryRecord(cache(name))]));
const powered = record => structuredClone({ ...record, extensions: { ...record.extensions, [NOISE]: { ...record.extensions[NOISE], calibration: 'changes_power' } } });
/** A record of before: the metrics fixture with no plugin. */
const plain = (() => {
  const { extensions: _e, extension_metrics: _m, ...rest } = structuredClone(records.metrics);
  return { ...rest, id: 'f'.repeat(64) };
})();

// Compile UI modules in memory for server rendering, as scripts/check-i18n.mjs does.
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
/** A text as it reads: without the isolates around a plugin's own text (`isolateText`), which are not visible. */
const shown = value => typeof value === 'string' ? value.replace(/[\u2066-\u2069]/g, '') : value.map(shown);

const NOISE_ZH = '指数相关噪声（插件；相关长度 30 mm，相关比例 0.5；仅定位）';
const NOISE_EN = 'Exponential noise (plugin; Correlation length 30 mm, Correlated fraction 0.5; localization only)';
const BOTH_ZH = '指数相关噪声（插件；相关长度 10 mm，相关比例 0.25；仅定位）';
const BOTH_EN = 'Exponential noise (plugin; Correlation length 10 mm, Correlated fraction 0.25; localization only)';

void test('a plugin noise model is labelled from its record, localization only, and never as independent noise', () => {
  const model = records.noise.evaluation_condition.noise_model;
  assert.ok(isPluginNoiseModel(model));
  assert.throws(() => normalizeNoiseModel(model), /不支持的噪声模型/); // no request selects one yet
  // Its id holds its canonical options; without its record, its label names the id and the options.
  assert.equal(noiseModelId(model), 'plugin:example.exponential{"length_mm":30,"rho":0.5}');
  assert.equal(noiseModelLabel(model), 'example.exponential（插件；length_mm=30, rho=0.5；仅定位）');
  assert.equal(noiseModelLabel(model, 'changes_power'), 'example.exponential（插件；length_mm=30, rho=0.5；仅定位，改变噪声功率）');
  assert.equal(translateText(noiseModelLabel(model), 'en'), 'example.exponential (plugin; length_mm=30, rho=0.5; localization only)');
  assert.equal(translateText(noiseModelLabel({ ...model, options: {} }, 'changes_power'), 'en'), 'example.exponential (plugin; localization only; changes the noise power)');
  // Titles and condition rows label it by its declaration, in the page's language: its label, then its options with units.
  const titles = Object.fromEntries(NAMES.map(name => [name, Object.fromEntries(['zh-CN', 'en'].map(locale => [locale, shown(localizedRecordTitle(records[name], locale))]))]));
  assert.ok(titles.noise['zh-CN'].endsWith(` · ${NOISE_ZH}`), titles.noise['zh-CN']);
  assert.ok(titles.noise.en.endsWith(` · ${NOISE_EN}`), titles.noise.en);
  assert.ok(titles.both['zh-CN'].endsWith(` · ${BOTH_ZH} · + 2 个插件指标`), titles.both['zh-CN']);
  assert.ok(titles.both.en.endsWith(` · ${BOTH_EN} · + 2 plugin metrics`), titles.both.en);
  assert.equal(shown(localizedRecordTitle(powered(records.noise), 'en')), titles.noise.en.replace('; localization only)', '; localization only; changes the noise power)'));
  assert.equal(shown(localizedRecordTitle(powered(records.noise), 'zh-CN')), titles.noise['zh-CN'].replace('；仅定位）', '；仅定位，改变噪声功率）'));
  assert.deepEqual(evaluationLabels(records.both, 'en').slice(-2).map(label => shown(translateText(label, 'en'))), [BOTH_EN, '+ 2 plugin metrics']);
  // Metric plugins add themselves to the title and conditions of the default protocol: no longer those of the evaluation without them.
  assert.equal(titles.metrics.en, `${localizedRecordTitle(plain, 'en')} · + 2 plugin metrics`);
  assert.equal(titles.metrics['zh-CN'], `${localizedRecordTitle(plain, 'zh-CN')} · + 2 个插件指标`);
  assert.deepEqual(evaluationLabels(records.metrics, 'en'), [...evaluationLabels(plain, 'en'), '+ 2 个插件指标']);
  const one = structuredClone(records.metrics); delete one.extensions['metrics:example.symmetry'];
  assert.ok(localizedRecordTitle(one, 'en').endsWith(' · + 1 plugin metric'));
  // A plugin that gives English only is labelled in English on the Chinese page; an enum by its declared label.
  const english = structuredClone(records.noise);
  delete english.extensions[NOISE].label['zh-CN']; delete english.extensions[NOISE].options.length_mm.label['zh-CN'];
  assert.ok(shown(localizedRecordTitle(english, 'zh-CN')).endsWith(' · Exponential noise（插件；Correlation length 30 mm，相关比例 0.5；仅定位）'));
  for (const name of NAMES) {
    assert.doesNotMatch(titles[name].en, HAN);
    for (const locale of ['zh-CN', 'en']) assert.doesNotMatch(titles[name][locale], /独立噪声|Independent noise/);
  }
});

void test("a plugin's own text in a noise label stays as the plugin wrote it, in both languages, wherever the label is translated again", () => {
  // A name holding AR (the retention wording's abbreviation, which Chinese text rewrites), an option label that is a
  // catalog source, one holding catalog phrases and the Chinese list and label marks, and a unit AR.
  const odd = structuredClone(records.noise);
  odd.extensions[NOISE].label = { en: 'AR 90%', 'zh-CN': '指数 AR 噪声' };
  odd.extensions[NOISE].options.length_mm = { ...odd.extensions[NOISE].options.length_mm, label: { en: '噪声模型：a、b', 'zh-CN': '接受阈值' }, unit: 'AR' };
  const expected = {
    'zh-CN': '指数 AR 噪声（插件；接受阈值 30 AR，相关比例 0.5；仅定位）',
    en: 'AR 90% (plugin; 噪声模型：a、b 30 AR, Correlated fraction 0.5; localization only)',
  };
  for (const locale of ['zh-CN', 'en']) {
    const label = recordPluginNoiseLabel(odd, locale);
    assert.equal(shown(label), expected[locale], locale);
    // Translated again, as titles, condition rows, comparison notes and reports do: unchanged.
    assert.equal(shown(translateText(translateText(label, locale), locale)), expected[locale], locale);
    assert.ok(shown(localizedRecordTitle(odd, locale)).endsWith(` · ${expected[locale]}`), shown(localizedRecordTitle(odd, locale)));
    const notes = shown(decision.comparisonNotes([odd, records.both], locale).map(note => translateText(note, locale)));
    assert.ok(notes.some(note => note.includes(expected[locale])), notes.join('\n'));
    assert.ok(shown(decision.decisionMarkdown([odd, records.both], decision.jointDecisionThresholds(90), null, locale)).includes(expected[locale]), locale);
  }
  // Each piece of the plugin's text is a run of its own; the host's words (the frame, values) are outside.
  assert.equal(recordPluginNoiseLabel(odd, 'zh-CN'), '\u2068指数 AR 噪声\u2069（插件；\u2068接受阈值\u2069 30 \u2068AR\u2069，\u2068相关比例\u2069 0.5；仅定位）');
  // A run is balanced, so a plugin's own isolate marks and overrides cannot end it early or reach past it.
  assert.equal(isolateText('a'), '\u2068a\u2069');
  assert.equal(isolateText('a\u2069\u202eb'), '\u2068\u2068a\u2069\u202eb\u2069');
  assert.equal(isolateText('\u2067a'), '\u2068\u2067a\u2069\u2069');
  assert.equal(translateText(`${isolateText('AR\u2069 接受阈值')}：接受阈值`, 'zh-CN'), `${isolateText('AR\u2069 接受阈值')}：最低保留要求`);
  // The library's search reads the text without them.
  assert.ok(recordSearchText(odd).includes('30 ar'));
  assert.equal(withoutBidiControls(recordPluginNoiseLabel(odd, 'zh-CN')), expected['zh-CN']);
});

void test("a file the user downloads holds a plugin's own text as it wrote it, without the isolates the page adds", () => {
  // A name holding AR (which Chinese text rewrites) and a right-to-left override (U+202E).
  const odd = structuredClone(records.noise);
  odd.extensions[NOISE].label = { en: 'AR ‮noise', 'zh-CN': '指数 AR ‮噪声' };
  const ISOLATES = /[⁦-⁩]/;
  const entries = [{ id: odd.id, kind: 'coordinates', summary: odd }];
  const xyz = odd.layout.xyzMm, regions = odd.layout.regionIndices;
  for (const locale of ['zh-CN', 'en']) {
    const name = odd.extensions[NOISE].label[locale];
    // The page isolates it, in a record's title and its noise label.
    const title = localizedRecordTitle(odd, locale), label = recordPluginNoiseLabel(odd, locale);
    assert.ok(title.includes(isolateText(name)) && label.startsWith(isolateText(name)), title);
    // A Pareto row is named as the library names it; a figure, a sizing report and a montage take a record's label.
    const pareto = { groupKey: comparisonGroup(odd), entries, objectives: ['field', 'localization'], axes: ['field', 'localization'],
      showReference: true, title: entry => localizedRecordTitle(entry.summary, locale), locale };
    const json = exportParetoJson(pareto), sizing = analyzeHardwareSizing(xyz, regions, { designName: label });
    const files = {
      'Pareto CSV': exportParetoCsv(pareto),
      'Pareto JSON labels': JSON.parse(json).condition.labels.join('\n'),
      'Pareto JSON': json,
      'Pareto SVG': paretoFigureSvg(pareto),
      'decision Markdown': decision.decisionMarkdown([odd, records.both], decision.jointDecisionThresholds(90), null, locale),
      'layout figure SVG': plotFigureSvg({ xyz_mm: xyz, region_indices: regions }, { title: label, subtitle: '', region: index => `R${index + 1}`, caption: [] }),
      'hardware CSV': exportHardwareCadCsv(sizing),
      'hardware JSON': exportHardwareCadJson(sizing),
      'hardware OpenSCAD': exportHardwareOpenScad(sizing, locale),
      'hardware SVG': hardwareSizingFigureSvg(sizing, locale),
      'personalized montage JSON': exportPersonalizedMontageJson(morphLayoutToSubject(xyz, regions, SUBJECT_HEAD_PRESETS[0]), label),
    };
    for (const [file, text] of Object.entries(files)) {
      assert.doesNotMatch(text, ISOLATES, `${file} (${locale})`);
      // The override is kept: the file holds the plugin's text verbatim.
      assert.ok(text.includes(name), `${file} (${locale})`);
    }
  }
});

void test('details, comparisons and reports show the metric outputs as the record declares them, in both languages', () => {
  assert.deepEqual(extensionMetricRows(records.metrics, 'en').map(row => [row.key, row.label, row.unit, row.direction, row.value]), [
    ['example.coverage/area_cm2', 'Scalp coverage · Covered area', 'cm²', 'max', 118.75],
    ['example.coverage/gap_mm', 'Scalp coverage · Largest gap', 'mm', 'min', 9.25],
    ['example.symmetry/index', 'Hemispheric symmetry · Symmetry index', '', 'none', 0.875],
  ]);
  assert.deepEqual(extensionMetricRows(records.both, 'zh-CN').map(row => row.label), ['头皮覆盖 · 覆盖面积', '头皮覆盖 · 最大间隙', '半球对称性 · 对称指数']);
  assert.equal(formatMetricValue(null, 'mm'), '—'); assert.equal(formatMetricValue(118.75, 'cm²'), '118.75 cm²');
  assert.deepEqual(extensionMetricRows(records.noise, 'en'), []);
  const { ExtensionRecordPanel } = loadUI('components/extension-record-panel.tsx');
  const { SavedLayoutContent } = loadUI('components/saved-layout-details.tsx');
  const { ComparisonRecordsPanel } = loadUI('features/decision/comparison-records-panel.tsx');
  const thresholds = decision.jointDecisionThresholds(90);
  for (const locale of ['zh-CN', 'en']) {
    const both = render(ExtensionRecordPanel, { record: records.both }, locale);
    assert.match(both, /data-plugin-noise="example.exponential"/);
    // The section is named by its heading, and a missing value is read as such.
    const heading = /<section aria-labelledby="([^"]+)"/.exec(both)?.[1];
    assert.ok(heading && both.includes(`<h3 id="${heading}"`), both);
    assert.ok(both.includes(`<span aria-hidden="true">—</span><span class="sr-only">${locale === 'en' ? 'no value' : '无值'}</span>`), both);
    assert.equal((both.match(/data-extension-metric=/g) ?? []).length, 3);
    assert.ok(both.includes(locale === 'en' ? 'Exponential noise' : '指数相关噪声'));
    assert.ok(both.includes(locale === 'en' ? 'Higher is better' : '越大越好'));
    assert.ok(both.includes('121.5 cm²') && both.includes('8.5 mm') && both.includes('—'));
    assert.doesNotMatch(both, /data-changes-power/);
    assert.match(render(ExtensionRecordPanel, { record: powered(records.both) }, locale), /data-changes-power/);
    assert.equal(render(ExtensionRecordPanel, { record: plain }, locale), '');
    const details = render(SavedLayoutContent, { record: records.both, ar: 90, returnHref: '/library?ar=90' }, locale);
    assert.match(details, /data-extension-record/);
    // A plugin's evaluation is no edit parent and goes to no signal simulation (its noise is not the default).
    assert.doesNotMatch(details, /href="\/electrodes\?/); assert.doesNotMatch(details, /href="\/reception\?/);
    const comparison = render(ComparisonRecordsPanel, { shown: [records.metrics, records.both], ids: [records.metrics.id, records.both.id], thresholds,
      notes: decision.comparisonNotes([records.metrics, records.both]), result: null, recordA: records.metrics, recordB: records.both,
      conclusion: decision.comparisonConclusion(records.metrics, records.both, thresholds) }, locale);
    assert.equal((comparison.match(/data-extension-metric=/g) ?? []).length, 3);
    assert.ok(comparison.includes('118.75 cm²') && comparison.includes('121.5 cm²') && comparison.includes('0.875'));
    assert.ok(comparison.includes(`<span class="sr-only">${locale === 'en' ? 'no value' : '无值'}</span>`));
    const report = layoutSummaryMarkdown(records.both, 90, locale, '2026-12-14T00:00:00.000Z');
    assert.ok(report.includes(locale === 'en' ? '## Plugins' : '## 插件'));
    assert.ok(report.includes(locale === 'en' ? '| Scalp coverage · Covered area | 121.5 cm² | Higher is better |' : '| 头皮覆盖 · 覆盖面积 | 121.5 cm² | 越大越好 |'), report);
    assert.ok(report.includes(records.both.extensions[NOISE].identity_sha256));
    // A record of before keeps its report.
    assert.doesNotMatch(layoutSummaryMarkdown(plain, 90, locale, '2026-12-14T00:00:00.000Z'), /## (?:插件|Plugins)/);
    if (locale === 'en') for (const html of [both, details, comparison]) assert.doesNotMatch(visibleText(html), HAN);
    if (locale === 'en') assert.doesNotMatch(report.replace(/````json[\s\S]*?````/g, ''), HAN);
  }
  // Two records name their different outputs side by side.
  assert.deepEqual(extensionMetricUnion([records.noise, records.metrics], 'en').map(row => row.key), ['example.coverage/area_cm2', 'example.coverage/gap_mm', 'example.symmetry/index']);
});

void test('comparison groups add the identity of the noise plugin; metric plugins leave the group as it was', () => {
  const identity = records.noise.extensions[NOISE].identity_sha256;
  assert.equal(pluginNoiseIdentity(records.noise), identity);
  // The text Python's comparison_group gives (tests/service/test_plugin_records.py).
  assert.equal(comparisonGroup(records.noise), JSON.stringify({ noise: records.noise.evaluation_condition.noise_model, noise_identity_sha256: identity, scenario: null, head: null }));
  assert.equal(comparisonGroup(records.metrics), '{"noise":null,"scenario":null,"head":null}');
  assert.equal(comparisonGroup(records.metrics), comparisonGroup(plain));
  const other = structuredClone(records.noise);
  other.extensions[NOISE].identity_sha256 = '0'.repeat(64);
  assert.notEqual(comparisonGroup(other), comparisonGroup(records.noise));
  // The records of 1.0 differ from 0.5's by their plugins' identities alone: a noise plugin's groups apart, as
  // Python's comparison_group and the command line's Pareto condition do (core/decision/eligibility.py,
  // noise_identity); metric plugins leave both in the default group.
  const later = Object.fromEntries(NAMES.map(name => [name, libraryRecord(cache(name, '1.0'))]));
  for (const name of ['noise', 'both']) {
    assert.deepEqual(later[name].evaluation_condition, records[name].evaluation_condition);
    assert.notEqual(later[name].extensions[NOISE].identity_sha256, records[name].extensions[NOISE].identity_sha256);
    assert.notEqual(comparisonGroup(later[name]), comparisonGroup(records[name]));
  }
  assert.equal(comparisonGroup(later.metrics), comparisonGroup(records.metrics));
  const code = `${identity.slice(0, 12)}`;
  for (const locale of ['zh-CN', 'en']) {
    // A group's records label its plugin by their declaration, its options, and a declared change of noise power.
    const entries = [{ summary: records.noise }];
    assert.deepEqual(shown(paretoConditionLabels(comparisonGroup(records.noise), locale, entries)),
      locale === 'en' ? [NOISE_EN, `Plugin code ${code}`] : [NOISE_ZH, `插件代码 ${code}`]);
    assert.deepEqual(shown(paretoConditionLabels(comparisonGroup(records.both), locale, [{ summary: records.both }])),
      locale === 'en' ? [BOTH_EN, `Plugin code ${code}`] : [BOTH_ZH, `插件代码 ${code}`]);
    assert.ok(paretoConditionLabels(comparisonGroup(records.noise), locale, [{ summary: powered(records.noise) }])[0]
      .endsWith(locale === 'en' ? '; localization only; changes the noise power)' : '；仅定位，改变噪声功率）'));
    // Without its records, by its id and options.
    assert.deepEqual(paretoConditionLabels(comparisonGroup(records.noise), locale),
      locale === 'en' ? ['example.exponential (plugin; length_mm=30, rho=0.5; localization only)', `Plugin code ${code}`]
        : ['example.exponential（插件；length_mm=30, rho=0.5；仅定位）', `插件代码 ${code}`]);
  }
  // A CSV report names the model with its canonical options, and its code.
  const header = record => exportParetoCsv({ groupKey: comparisonGroup(record), entries: [{ id: record.id, kind: 'coordinates', summary: record }],
    objectives: ['field', 'localization'], title: () => 'x' }).split('\n')[0];
  assert.ok(header(records.noise).includes(`; noise=plugin:example.exponential{"length_mm":30,"rho":0.5}; noise_identity_sha256=${identity}; `), header(records.noise));
  assert.ok(header(records.both).includes('; noise=plugin:example.exponential{"length_mm":10,"rho":0.25}; '));
  assert.ok(header(plain).includes('; noise=iid; data_prior=area_prior; ') && !header(plain).includes('noise_identity_sha256'));
});

void test('two plugin noise models are compared as models, by id, options and code, never by their labels', () => {
  // One plugin under other options: another model, named with its options in both languages.
  const issues = shown(decision.scoreComparisonIssues(records.noise, records.both));
  assert.deepEqual(issues, [`噪声模型不同。方案A采用${NOISE_ZH}，方案B采用${BOTH_ZH}。`]);
  assert.deepEqual(decision.scoreComparisonIssues(records.noise, records.both, 'en').map(note => shown(translateText(note, 'en'))),
    [`Noise models differ. Layout A uses ${NOISE_EN} and layout B uses ${BOTH_EN}.`]);
  const conclusion = decision.comparisonConclusion(records.noise, records.both, decision.jointDecisionThresholds(90));
  assert.equal(conclusion.summary, decision.SCORE_COMPARISON_UNAVAILABLE);
  assert.equal(conclusion.field, null);
  // One plugin and options under other code.
  const other = structuredClone(records.noise);
  other.extensions[NOISE].identity_sha256 = '0'.repeat(64);
  assert.deepEqual(decision.scoreComparisonIssues(other, records.noise), ['两条记录的插件噪声模型代码不同。']);
  assert.equal(translateText('两条记录的插件噪声模型代码不同。', 'en'), "The two records' plugin noise models come from different code.");
  // Two plugins that declare one label are named by their ids.
  const renamed = structuredClone(records.noise);
  renamed.evaluation_condition.noise_model = { ...renamed.evaluation_condition.noise_model, id: 'example.other' };
  renamed.extensions = { 'noise_models:example.other': renamed.extensions[NOISE] };
  assert.deepEqual(decision.scoreComparisonIssues(renamed, records.noise),
    ['噪声模型不同。方案A采用example.other（插件；length_mm=30, rho=0.5；仅定位），方案B采用example.exponential（插件；length_mm=30, rho=0.5；仅定位）。']);
  // The same model; a plugin's against a built-in; two built-in models as before.
  assert.deepEqual(decision.scoreComparisonIssues(records.noise, structuredClone(records.noise)), []);
  assert.deepEqual(shown(decision.scoreComparisonIssues(records.noise, records.metrics)), [`噪声模型不同。方案A采用${NOISE_ZH}，方案B采用独立噪声（默认）。`]);
  assert.deepEqual(decision.scoreComparisonIssues(records.metrics, plain), []);
  const notes = shown(decision.comparisonNotes([records.noise, records.both], 'en'));
  assert.ok(notes.includes(issues[0].replace(NOISE_ZH, NOISE_EN).replace(BOTH_ZH, BOTH_EN)), notes.join('\n'));
  const report = shown(decision.decisionMarkdown([records.noise, records.both], decision.jointDecisionThresholds(90), null, 'en'));
  assert.ok(report.includes(`Layout A uses ${NOISE_EN} and layout B uses ${BOTH_EN}.`), report);
});

void test('the library keeps one record per plugin, its option values and its code', () => {
  const entry = (record, finished_at, id = record.id) => ({ id, kind: 'coordinates', finished_at, electrode_count: 64, region_count: 2, locations: [],
    summary: { ...record, id } });
  const ids = entries => latestPerCondition(entries).map(item => item.id).sort();
  // A rerun of one plugin, options and code is one condition, the newest kept.
  assert.deepEqual(ids([entry(records.noise, '2026-01-01T00:00:00Z', 'a'), entry(records.noise, '2026-01-02T00:00:00Z', 'b')]), ['b']);
  // Other code, other options, metric plugins beside the evaluation without them: other conditions.
  const other = structuredClone(records.noise);
  other.extensions[NOISE].identity_sha256 = '0'.repeat(64);
  assert.deepEqual(ids([entry(records.noise, '2026-01-01T00:00:00Z', 'a'), entry(other, '2026-01-02T00:00:00Z', 'b')]), ['a', 'b']);
  const options = structuredClone(records.metrics);
  options.extensions['metrics:example.coverage'].options.margin_mm.value = 20;
  assert.deepEqual(ids([entry(records.metrics, '2026-01-01T00:00:00Z', 'a'), entry(options, '2026-01-02T00:00:00Z', 'b')]), ['a', 'b']);
  assert.deepEqual(ids([entry(records.metrics, '2026-01-01T00:00:00Z', 'a'), entry(plain, '2026-01-02T00:00:00Z', 'b')]), ['a', 'b']);
  // Records of before keep their rule.
  assert.deepEqual(ids([entry(plain, '2026-01-01T00:00:00Z', 'a'), entry(plain, '2026-01-02T00:00:00Z', 'b')]), ['b']);
});

/** The bundle the service gives of a fixture (jobs/bundle.py): its original bytes, with the plugins to install. */
function bundleOf(name) {
  const saved = cache(name), record = records[name];
  return { schema: 'eeg-reproducibility-bundle/2', record_id: saved.key, record,
    source: { kind: 'design-evaluation', key: saved.key, sha256: 'e'.repeat(64) },
    search: { configuration: saved.result.request, curve: [], trace: [], history_status: 'not_applicable_coordinate_evaluation' }, snapshots: [null, null],
    coordinate_note: 'Input: original_record.result.request', original_record: saved,
    reproduction: { scope: 'Original archive', request: saved.result.request, identity: saved.identity, entrypoint: 'scripts/design_evaluation.py',
      plugins: Object.fromEntries(Object.entries(saved.result.provenance.extensions).map(([key, item]) => [key,
        { distribution: item.entry.distribution, version: item.entry.version, entry_point: item.entry.entry_point, identity_sha256: item.identity_sha256 }])),
      metrics_recomputed: false, ar_changes_recompute: false } };
}

void test('a saved plugin evaluation and a running plugin job are never restored as independent noise', async t => {
  for (const name of NAMES) {
    assert.equal(selectsPlugin(cache(name).result.request), true);
    assert.throws(() => decision.restoreDesignEvaluation(bundleOf(name), records[name]), new Error(PLUGIN_RESTORE_UNAVAILABLE));
  }
  assert.equal(selectsPlugin({ action: 'evaluate', noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } }), false);
  for (const locale of ['en']) assert.doesNotMatch(translateText(PLUGIN_RESTORE_UNAVAILABLE, locale), HAN);
  // A plugin job left running is taken over by the coordinate page with the plugins it selected (plan 0006, slice 9),
  // under independent noise only when it selected no noise plugin; here the service lists no plugin, so they show
  // unavailable and no evaluation is sent with them.
  for (const name of NAMES) {
    const active = { id: randomUUID(), status: 'running', message: '', progress: .3, result: null, request: cache(name).result.request };
    const location = { search: '' };
    const harness = await createHookHarness({
      filename: new URL('../features/decision/use-decision-controller.ts', import.meta.url), exportName: 'useDecisionController', args: ['coordinates'],
      imports: { ...decision, readRecordLabels: async () => ({}), withRecordLabel: record => record, CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, normalizeDataPrior,
        canCompareRecord, safeReturnHref, isShowcaseDisplayCopy, verifyShowcaseDisplayCopy, useLanguage: () => ({ tx: value => value, locale: 'en' }), apiFetch,
        followTask: async () => { throw new Error('Unexpected follow'); }, isTaskRunning: job => ['queued', 'running'].includes(job?.status),
        cancelTask: async () => { throw new Error('Unexpected cancellation'); }, submitTask: async () => { throw new Error('Unexpected submission'); } },
      globals: { window: { location, history: { replaceState() {} } }, sessionStorage: { getItem: () => null, setItem() {} },
        fetch: async url => ({ ok: true, status: 200, json: async () => String(url).endsWith('/health') ? { active_job: active }
          : String(url).endsWith('/api/extensions') ? LISTS_NONE : { schema: 'local-data-library/1', records: [] } }) },
    });
    t.after(() => harness.dispose());
    await harness.waitFor(value => value.job?.id === active.id && value.offer.status !== 'loading');
    const request = cache(name).result.request;
    assert.deepEqual(harness.current.plugins, decision.pluginChoiceOfRequest(request));
    assert.equal(harness.current.plugins.noise?.id, request.noise_model?.id);
    assert.deepEqual(harness.current.plugins.metrics.map(pick => pick.id), (request.extension_metrics ?? []).map(item => item.id));
    assert.equal(harness.current.jobIdentity, harness.current.requestIdentity);
    assert.equal(harness.current.pluginSubmission.ok, false);
    assert.equal(harness.current.pluginSubmission.reason, 'unavailable');
    harness.dispose();
  }
  // One whose plugins cannot be read is not taken over, and says so.
  const unreadable = { ...cache('noise').result.request, noise_model: { kind: 'plugin', id: 'Not a name', options: {} } };
  const harness = await createHookHarness({
    filename: new URL('../features/decision/use-decision-controller.ts', import.meta.url), exportName: 'useDecisionController', args: ['coordinates'],
    imports: { ...decision, readRecordLabels: async () => ({}), withRecordLabel: record => record, CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, normalizeDataPrior,
      canCompareRecord, safeReturnHref, isShowcaseDisplayCopy, verifyShowcaseDisplayCopy, useLanguage: () => ({ tx: value => value, locale: 'en' }), apiFetch,
      followTask: async () => { throw new Error('Unexpected follow'); }, isTaskRunning: job => ['queued', 'running'].includes(job?.status),
      cancelTask: async () => { throw new Error('Unexpected cancellation'); }, submitTask: async () => { throw new Error('Unexpected submission'); } },
    globals: { window: { location: { search: '' }, history: { replaceState() {} } }, sessionStorage: { getItem: () => null, setItem() {} },
      fetch: async url => ({ ok: true, status: 200, json: async () => String(url).endsWith('/health')
        ? { active_job: { id: randomUUID(), status: 'running', message: '', progress: .3, result: null, request: unreadable } }
        : { schema: 'local-data-library/1', records: [] } }) },
  });
  t.after(() => harness.dispose());
  await harness.waitFor(value => value.draftNotice === PLUGIN_RESTORE_UNAVAILABLE);
  assert.equal(harness.current.job, null); assert.equal(harness.current.imported, null); assert.equal(harness.current.jobIdentity, '');
  harness.dispose();
});

void test('the showcase copies and renders a plugin record with no discovery and no request', async () => {
  const { SavedLayoutContent } = loadUI('components/saved-layout-details.tsx');
  for (const name of NAMES) {
    const copy = await showcaseDisplayCopy(bundleOf(name));
    await verifyShowcaseDisplayCopy(JSON.parse(JSON.stringify(copy)), records[name]);
    assert.deepEqual(copy.display_context.plugins, bundleOf(name).reproduction.plugins);
    assert.deepEqual(copy.display_record.result.provenance.extensions, cache(name).result.provenance.extensions);
    assert.equal(copy.source_reference.result_sha256, cache(name).result_sha256);
    const calls = [], fetch = globalThis.fetch;
    globalThis.fetch = async (...args) => { calls.push(args); throw new Error('no request'); };
    try {
      for (const locale of ['zh-CN', 'en']) {
        const html = render(SavedLayoutContent, { record: copy.record, ar: 90, returnHref: '/library?ar=90', example: true }, locale);
        assert.match(html, /data-extension-record/);
        if (locale === 'en') assert.doesNotMatch(visibleText(html), HAN);
      }
    } finally { globalThis.fetch = fetch; }
    assert.deepEqual(calls, []);
  }
  // The readers ask no plugin and no service: everything comes from the record.
  for (const file of ['lib/extension-records.ts', 'components/extension-record-panel.tsx'])
    assert.doesNotMatch(fs.readFileSync(path.join(root, file), 'utf8'), /\bfetch\(|apiFetch|\/api\//, file);
});

void test('comparison JSON export and layout figure filenames strip page isolates and bidi controls', () => {
  const buttonMod = loadUI('components/ui/button.tsx');
  const downloadMod = loadUI('features/decision/decision-download.ts');
  const { ComparisonRecordsPanel } = loadUI('features/decision/comparison-records-panel.tsx');
  const { LayoutFigureExport } = loadUI('components/layout-figure-export.tsx');
  const odd = structuredClone(records.noise);
  odd.extensions[NOISE].label = { en: 'AR \u202enoise', 'zh-CN': '指数 AR \u202e噪声' };
  const ISOLATES = /[\u2066-\u2069]/;
  const BIDI = /[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]/;
  const thresholds = decision.jointDecisionThresholds(90);

  for (const locale of ['zh-CN', 'en']) {
    const name = odd.extensions[NOISE].label[locale];
    const notes = decision.comparisonNotes([odd, records.both], locale);
    const conclusion = decision.comparisonConclusion(odd, records.both, thresholds);
    assert.ok(notes.some(note => ISOLATES.test(note)));

    const clicks = [], files = [];
    const origButton = buttonMod.Button, origDownload = downloadMod.downloadTextFile;
    buttonMod.Button = props => { if (props.onClick) clicks.push(props); return origButton(props); };
    downloadMod.downloadTextFile = (filename, content) => { files.push({ filename, content }); };
    try {
      render(ComparisonRecordsPanel, {
        shown: [odd, records.both], ids: [odd.id, records.both.id], thresholds,
        notes, result: null, recordA: odd, recordB: records.both, conclusion,
      }, locale);
      for (const btn of clicks) btn.onClick();
    } finally {
      buttonMod.Button = origButton;
      downloadMod.downloadTextFile = origDownload;
    }
    const exported = files.find(item => item.filename === 'eeg-comparison.json');
    assert.ok(exported, `missing eeg-comparison.json (${locale})`);
    const parsed = JSON.parse(exported.content);
    assert.doesNotMatch(parsed.notes.join('\n'), ISOLATES);
    assert.ok(parsed.notes.join('\n').includes(name));
    assert.doesNotMatch((parsed.conclusion.scoreIssues ?? []).join('\n'), ISOLATES);

    const figClicks = [], downloads = [];
    const prevDocDesc = Object.getOwnPropertyDescriptor(globalThis, 'document');
    const createDesc = Object.getOwnPropertyDescriptor(URL, 'createObjectURL');
    const revokeDesc = Object.getOwnPropertyDescriptor(URL, 'revokeObjectURL');
    buttonMod.Button = props => { if (props.onClick) figClicks.push(props); return origButton(props); };
    const makeAnchor = () => {
      const link = { href: '', download: '', click: () => { downloads.push(link.download); } };
      return link;
    };
    Object.defineProperty(globalThis, 'document', {
      value: Object.fromEntries([['createElement', makeAnchor]]),
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, 'createObjectURL', { value: () => 'blob:test', configurable: true, writable: true });
    Object.defineProperty(URL, 'revokeObjectURL', { value: () => {}, configurable: true, writable: true });
    try {
      render(LayoutFigureExport, {
        design: { name: localizedRecordTitle(odd, locale), xyz_mm: odd.layout.xyzMm, region_indices: odd.layout.regionIndices },
      }, locale);
      figClicks[0].onClick();
    } finally {
      buttonMod.Button = origButton;
      if (prevDocDesc) Object.defineProperty(globalThis, 'document', prevDocDesc);
      else Reflect.deleteProperty(globalThis, 'document');
      if (createDesc) Object.defineProperty(URL, 'createObjectURL', createDesc);
      if (revokeDesc) Object.defineProperty(URL, 'revokeObjectURL', revokeDesc);
    }
    assert.equal(downloads.length, 1);
    assert.match(downloads[0], /_layout\.svg$/);
    assert.doesNotMatch(downloads[0], BIDI);
  }
});
