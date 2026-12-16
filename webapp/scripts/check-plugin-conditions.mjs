/**
 * The plugins the coordinate evaluation's form offers and sends (plan 0006, slice 9; lib/plugin-conditions.ts,
 * features/conditions/evaluation-conditions.tsx, components/extension-options.tsx): the ready noise and metric plugins
 * of `GET /api/extensions`'s evaluation interpreter, offered only to a design evaluation of a page that manages them;
 * the request they give (`noise_model: {kind: "plugin", …}` and `extension_metrics` sorted by id, options canonical,
 * no conductivity scenario, robustness or data prior at all); at most 8 metrics; plugin text in the page's language,
 * else English, as plain text; the form of before when nothing is offered or the request fails; and a restored draft
 * or running job that keeps its plugins, never independent noise. The declarations are those of the synthetic records
 * of contracts/fixtures/plugin-records/1.0, as plugins of API 1.0.0 declare them (a number, an integer, an enum and a
 * boolean option among them); a plugin listed with 0.5's range is not offered (plan 0007, Q7).
 *
 * The review of slice 9 added: the form's changes as pure transitions (lib/plugin-conditions.ts) and the form's use of
 * them, a data prior that finishes loading after a plugin was chosen, options a declaration no longer has, the
 * accessible names and reasons, plugin text that is long or holds direction controls, a plugin list that could not be
 * read (with its retry), the layout of the plugin parts, plugins of one label told apart, and the section around the
 * form: the run button's reason, the offset test, the result's plugin label and panel.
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
import { conditionChoices } from '../lib/evaluation-conditions.ts';
import { localize, translateText } from '../lib/i18n/core.ts';
import {
  CONDITION_REFUSED_PLUGINS, FAILED_OFFER, LOADING_OFFER, NO_PLUGINS, PLUGINS_CHOSEN_NOTE, PLUGINS_EXCLUDED_NOTE, PLUGINS_UNLISTED,
  PLUGIN_CONDITIONS_REFUSED, PLUGIN_METRICS_LIMIT, PRIOR_REFUSED_PLUGINS, chooseMetric, chooseNoise, dropStaleOptions, editPluginOption,
  optionField, optionRangeHint, optionStep, pluginBlockMessage, pluginChoiceOfRequest, pluginIdentity, pluginNoiseOption, pluginOffer,
  pluginRequest, readPluginChoice, resultExtensionRecord, setOtherCondition, staleOptions,
} from '../lib/plugin-conditions.ts';
import { PLUGIN_API_VERSION } from '../lib/plugin-options.ts';
import { recordPluginNoiseLabel } from '../lib/extension-records.ts';
import { apiFetch } from '../client/task-client.ts';
import { canCompareRecord } from '../lib/workspace-navigation.ts';
import { safeReturnHref } from '../lib/ui-language.ts';
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from '../lib/showcase-display-copy.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';

const root = path.resolve(import.meta.dirname, '..');
const HAN = /[㐀-鿿]/;
const cache = name => JSON.parse(fs.readFileSync(path.join(root, '../contracts/fixtures/plugin-records/1.0', `${name}.json`), 'utf8'));
const both = cache('both').result;
const declarations = Object.fromEntries(Object.entries(both.provenance.extensions).map(([key, item]) => [key.split(':')[1], item.declaration]));
const NOISE = 'example.exponential', COVERAGE = 'example.coverage', SYMMETRY = 'example.symmetry';

/** One plugin of an environment as the route lists it (server/routes/extensions.py). */
const entry = (group, name, declaration, extra = {}) => ({
  group, name, builtin: false, distribution: 'example-plugins', version: '0.1.0', status: 'ready', declaration,
  reason: null, detail: null, at: null, ...extra,
});
/** A `GET /api/extensions` answer whose evaluation interpreter lists `plugins`; a search interpreter lists another. */
const extensions = (plugins, overrides = {}) => ({
  schema: 'eeglayoutlab-extensions/1', api_version: PLUGIN_API_VERSION, plugins: true,
  builtins: { noise_models: ['iid'], metrics: [], coordinate_formats: [] },
  environments: [
    { roles: ['search'], plugins: [entry('noise_models', 'search.only', declarations[NOISE])] },
    { roles: ['evaluation'], plugins },
  ],
  ...overrides,
});
const READY = [
  entry('noise_models', NOISE, declarations[NOISE]),
  entry('metrics', SYMMETRY, declarations[SYMMETRY]),
  entry('metrics', COVERAGE, declarations[COVERAGE]),
];
const offer = pluginOffer(extensions(READY));
/** A metric declaration of `name`, `label` and no option, for the limit and the label cases. */
const metric = (label, extra = {}) => ({ ...structuredClone(declarations[SYMMETRY]), label, option_schema: { additionalProperties: false, properties: {}, type: 'object' }, ...extra });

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
const { EvaluationConditions } = loadUI('features/conditions/evaluation-conditions.tsx');
const { ExtensionOptions } = loadUI('components/extension-options.tsx');
const render = (component, props, locale) => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
/** A text as it reads: without the isolates around a plugin's own text (`isolateText`), which are not visible. */
const shown = text => text.replace(/[\u2066-\u2069]/g, '');
const visibleText = html => shown(html.replace(/<(script|style|pre|code)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, '').replaceAll('简体中文', ''));
const form = (props, locale = 'en') => render(EvaluationConditions, { action: 'evaluate', onChange() {}, ...props }, locale);
const BASE = { noiseModelId: 'iid', scenarioId: '', robustness: false, dataPrior: null, dataPriorSource: '' };

/** A choice equal to the `both` fixture's request, as a person types it (number fields hold text). */
const BOTH_CHOICE = {
  noise: { id: NOISE, options: { length_mm: '10', rho: '0.25' } },
  metrics: [{ id: SYMMETRY, options: { axis: 'coronal', weighted: true } }, { id: COVERAGE, options: { margin_mm: '10' } }],
};
const EVALUATE = { action: 'evaluate', electrodes: 64, scenario: false, robustness: false, dataPrior: false };

void test('only a design evaluation of a page that manages plugins offers the ready plugins of the evaluation interpreter', () => {
  assert.equal(offer.status, 'ready');
  assert.deepEqual(offer.noise.map(plugin => plugin.name), [NOISE]);
  // Metrics by name; the search interpreter's plugin is not offered to a design evaluation.
  assert.deepEqual(offer.metrics.map(plugin => plugin.name), [COVERAGE, SYMMETRY]);
  assert.deepEqual(offer.metrics.map(plugin => plugin.electrodes), [{ minimum: 16, maximum: 64 }, { minimum: 8, maximum: 64 }]);
  // Disabled, refused, built-in, unchecked and twice-listed entries are not offered.
  const listed = pluginOffer(extensions([...READY,
    entry('metrics', 'example.off', metric({ en: 'Off' }), { status: 'disabled', declaration: null, reason: 'not_enabled' }),
    entry('metrics', 'example.refused', metric({ en: 'Refused' }), { status: 'refused', reason: 'declaration' }),
    entry('metrics', 'example.builtin', metric({ en: 'Built in' }), { builtin: true }),
    entry('metrics', 'example.unchecked', { ...metric({ en: 'Unchecked' }), label: 'not a label' }),
    // A range without API 1.0.0, as a plugin of 0.5 declares it, is checked by the page as by the service (plan 0007, Q7).
    entry('metrics', 'example.old', { ...metric({ en: 'Old' }), api: '>=0.1.0,<0.2.0' }),
    entry('metrics', 'example.twice', metric({ en: 'Twice' })), entry('metrics', 'example.twice', metric({ en: 'Twice' }), { distribution: 'other' }),
  ]));
  assert.deepEqual(listed.metrics.map(plugin => plugin.name), [COVERAGE, SYMMETRY]);
  // Under --no-plugins, another interface, or an evaluation interpreter that could not be listed: nothing.
  for (const document of [extensions(READY, { plugins: false }), extensions(READY, { api_version: '0.2.0' }),
    { ...extensions(READY), environments: [{ roles: ['evaluation'], error: 'timeout', plugins: [] }] },
    { ...extensions(READY), environments: [{ roles: ['search'], plugins: READY }] }]) {
    assert.deepEqual([pluginOffer(document).noise, pluginOffer(document).metrics], [[], []]);
  }
  // A design evaluation of a page that manages plugins gets them after the built-ins; nothing else does.
  const managed = { ...BASE, plugins: NO_PLUGINS };
  const evaluate = conditionChoices('evaluate', managed, undefined, { offer });
  assert.equal(evaluate.pluginsOffered, true);
  assert.deepEqual(evaluate.noisePresets.map(preset => preset.id), NOISE_MODEL_PRESETS.map(preset => preset.id));
  for (const action of ['search', 'perturb', 'study']) assert.equal(conditionChoices(action, managed, undefined, { offer }).pluginsOffered, false, action);
  assert.equal(conditionChoices('evaluate', BASE, undefined, { offer }).pluginsOffered, false, 'a page that does not manage plugins');
  assert.equal(conditionChoices('evaluate', managed).pluginsOffered, false, 'no offer');
  // A conductivity scenario, robustness or a data prior excludes adding one; a chosen plugin excludes adding those.
  const prior = { schema: 'eeg-data-prior/1' };
  for (const patch of [{ scenarioId: 'skull_x2' }, { robustness: true }, { dataPrior: prior }])
    assert.equal(conditionChoices('evaluate', { ...managed, ...patch }, undefined, { offer }).pluginsExcluded, true, JSON.stringify(patch));
  assert.equal(evaluate.pluginsExcluded, false);
  assert.equal(conditionChoices('evaluate', { ...managed, plugins: BOTH_CHOICE }, undefined, { offer }).pluginsChosen, true);
  // The form says so in both directions, beside the controls it disables.
  const chosen = form({ values: { ...managed, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'zh-CN');
  assert.ok(chosen.includes(PLUGINS_CHOSEN_NOTE));
  assert.match(chosen, /<select[^>]*aria-label="数据生成头模电导率"[^>]*disabled=""/);
  assert.match(chosen, /<input type="checkbox" class="mt-1" disabled="" aria-describedby="[^"]+"\/><span>同时评价跨会话稳健性/);
  const excluded = form({ values: { ...managed, scenarioId: 'skull_x2' }, offer, electrodes: 64 }, 'zh-CN');
  assert.ok(excluded.includes(PLUGINS_EXCLUDED_NOTE));
  assert.match(excluded, /<option value="plugin:example.exponential" disabled="" aria-describedby="([^"]+)">/);
  for (const name of [COVERAGE, SYMMETRY]) assert.match(excluded, new RegExp(`data-plugin-metric="${name}"><label[^>]*><input type="checkbox" class="mt-1 shrink-0" disabled=""`));
  // A plugin outside the design's electrode count cannot be chosen, and says for which counts it is.
  const eight = form({ values: managed, offer, electrodes: 8 }, 'en');
  assert.match(eight, /data-plugin-metric="example.coverage"><label[^>]*><input type="checkbox" class="mt-1 shrink-0" disabled=""/);
  assert.ok(visibleText(eight).includes('only for 16–64 electrodes'));
});

void test('the request holds the chosen plugins, sorted by id with canonical options, and none of the members a plugin excludes', () => {
  const request = pluginRequest(BOTH_CHOICE, offer, EVALUATE);
  assert.equal(request.ok, true);
  const design = decision.validateDesign(both.request.design);
  const body = decision.designSubmission(design, 'evaluate', 6, 42, undefined, undefined, false, undefined, 4, request.members);
  // The fixture request, in the canonical member order, byte for byte.
  assert.equal(JSON.stringify(body), JSON.stringify(both.request));
  assert.deepEqual(body.extension_metrics.map(item => item.id), [COVERAGE, SYMMETRY]);
  assert.deepEqual(Object.keys(body.noise_model.options), ['length_mm', 'rho']);
  // Defaults are filled, options by name; a non-default spacing comes before the metrics, the last member.
  const defaults = pluginRequest({ noise: null, metrics: [{ id: SYMMETRY, options: {} }] }, offer, EVALUATE);
  const spaced = decision.designSubmission(design, 'evaluate', 6, 42, undefined, undefined, false, undefined, 5, defaults.members);
  assert.deepEqual(Object.keys(spaced), ['action', 'design', 'radius_mm', 'seed', 'min_spacing_mm', 'extension_metrics']);
  assert.equal(JSON.stringify(spaced.extension_metrics), '[{"id":"example.symmetry","options":{"axis":"sagittal","weighted":false}}]');
  // Without a plugin the request is the one of before.
  assert.deepEqual(Object.keys(decision.designSubmission(design, 'evaluate', 6, 42, NOISE_MODEL_PRESETS[1].value)), ['action', 'design', 'radius_mm', 'seed', 'noise_model']);
  assert.deepEqual(pluginRequest(NO_PLUGINS, offer, { ...EVALUATE, scenario: true }), { ok: true, members: {} });
  // A plugin is refused with a scenario, robustness, a data prior or the offset test, which the request never holds.
  for (const [context, reason] of [[{ scenario: true }, 'conditions'], [{ robustness: true }, 'conditions'], [{ dataPrior: true }, 'conditions'], [{ action: 'perturb' }, 'action']])
    assert.equal(pluginRequest(BOTH_CHOICE, offer, { ...EVALUATE, ...context }).reason, reason, JSON.stringify(context));
  for (const args of [['evaluate', 'skull_x2', false, undefined], ['evaluate', undefined, true, undefined], ['evaluate', undefined, false, { schema: 'x' }], ['perturb', undefined, false, undefined]])
    assert.throws(() => decision.designSubmission(design, args[0], 6, 42, undefined, args[1], args[2], args[3], 4, request.members), new Error(PLUGIN_CONDITIONS_REFUSED));
  assert.throws(() => decision.designSubmission(design, 'evaluate', 6, 42, NOISE_MODEL_PRESETS[1].value, undefined, false, undefined, 4, request.members), /一个噪声模型/);
  // Each option on slice 2's checks: text that is no number, out of range, too many decimals; the electrode bounds.
  const noise = options => ({ noise: { id: NOISE, options }, metrics: [] });
  assert.deepEqual(pluginRequest(noise({ length_mm: '' }), offer, EVALUATE), { ok: false, reason: 'options', group: 'noise_models', id: NOISE, option: 'length_mm', code: 'type' });
  assert.equal(pluginRequest(noise({ length_mm: '0x10' }), offer, EVALUATE).code, 'type');
  assert.equal(pluginRequest(noise({ rho: '0.96' }), offer, EVALUATE).code, 'maximum');
  assert.equal(pluginRequest(noise({ length_mm: '10.25' }), offer, EVALUATE).code, 'decimals');
  assert.equal(pluginRequest({ noise: null, metrics: [{ id: COVERAGE, options: { margin_mm: '2.5' } }] }, offer, EVALUATE).code, 'not_integer');
  assert.equal(pluginRequest({ noise: null, metrics: [{ id: SYMMETRY, options: { axis: 'axial' } }] }, offer, EVALUATE).code, 'enum');
  assert.equal(pluginRequest({ noise: null, metrics: [{ id: COVERAGE, options: {} }] }, offer, { ...EVALUATE, electrodes: 8 }).reason, 'electrodes');
  // A plugin not offered: unavailable, or not yet read.
  assert.equal(pluginRequest(BOTH_CHOICE, pluginOffer(extensions([])), EVALUATE).reason, 'unavailable');
  assert.equal(pluginRequest(BOTH_CHOICE, LOADING_OFFER, EVALUATE).reason, 'loading');
  // Every reason reads in English without Chinese.
  const blocks = [pluginRequest(BOTH_CHOICE, LOADING_OFFER, EVALUATE), pluginRequest(BOTH_CHOICE, FAILED_OFFER, EVALUATE),
    pluginRequest(BOTH_CHOICE, offer, { ...EVALUATE, action: 'perturb' }), pluginRequest(BOTH_CHOICE, offer, { ...EVALUATE, robustness: true }),
    pluginRequest({ noise: null, metrics: [{ id: COVERAGE, options: {} }] }, offer, { ...EVALUATE, electrodes: 8 }),
    ...[{ length_mm: '' }, { rho: '0.96' }, { rho: '-1' }, { length_mm: '10.25' }].map(options => pluginRequest(noise(options), offer, EVALUATE)),
    pluginRequest({ noise: null, metrics: [{ id: SYMMETRY, options: { axis: 'axial' } }] }, offer, EVALUATE),
    pluginRequest({ noise: null, metrics: [{ id: SYMMETRY, options: { other: 1 } }] }, offer, EVALUATE),
    pluginRequest({ noise: null, metrics: Array.from({ length: 9 }, (_, i) => ({ id: `example.m${i}`, options: {} })) }, offer, EVALUATE),
    pluginRequest({ noise: null, metrics: [{ id: SYMMETRY, options: {} }, { id: SYMMETRY, options: {} }] }, offer, EVALUATE)];
  assert.deepEqual(blocks.map(block => block.reason), ['loading', 'unlisted', 'action', 'conditions', 'electrodes', 'options', 'options', 'options', 'options', 'options', 'options', 'limit', 'duplicate']);
  for (const block of blocks) {
    const message = pluginBlockMessage(block, offer, 'en');
    assert.ok(message, block.reason);
    assert.doesNotMatch(translateText(message, 'en'), HAN, message);
  }
  // An option is named by its declared label in the page's language, never its internal name.
  assert.equal(shown(translateText(pluginBlockMessage(blocks[6], offer, 'en'), 'en')), 'Plugin example.exponential, option Correlated fraction: must be at most 0.95');
  assert.equal(shown(translateText(pluginBlockMessage(blocks[6], offer, 'zh-CN'), 'zh-CN')), '插件 example.exponential 的选项 相关比例 无效：不能大于0.95');
  // The service's refusals of a plugin request, and a worker's failure of one, read in English too (their texts:
  // jobs/extensions.py, _SELECTION_TEXTS; adapters/extensions/running.py, REASONS).
  const service = [
    ...['本服务以 --no-plugins 启动，不使用插件', '服务与代码树中的插件接口不同，插件请求无法由同一接口检查和计算', '无法探查计算解释器中的插件',
      '计算解释器中没有安装该插件', '计算解释器中有两个同名插件，均不使用', '插件未启用，或启用后其安装已变化', '插件未通过发现检查',
      '插件不用于该请求（动作、头模或电极数超出其声明）'].map(text => `${text}（插件 metrics:example.coverage，原因 missing，解释器 evaluation）`),
    '插件选项无效（插件 noise_models:example.exponential，原因 options，rho: maximum，解释器 evaluation）',
    ...['插件已不再启用', '插件的代码、元数据或安装在选择后发生变化', '插件导入了身份以外的模块', '插件无法加载', '插件拒绝了所给选项', '插件计算出错',
      '插件返回的噪声协方差无效', '插件返回的噪声协方差不符合其声明的校准', '插件的记录描述无效'].map(text => `${text}（插件 noise_models:example.exponential，原因 load）`),
    '插件指标返回的输出无效（插件 metrics:example.coverage，原因 invalid_outputs：2 not declared）',
  ];
  for (const message of service) assert.doesNotMatch(translateText(message, 'en'), HAN, message);
  assert.equal(translateText(service.at(-1), 'en'), 'The outputs the plugin metric returned are invalid (plugin metrics:example.coverage, reason invalid_outputs: 2 not declared)');
});

void test('at most 8 metric plugins, each with its options, rendered from the declaration on slice 2\'s checks', () => {
  assert.equal(PLUGIN_METRICS_LIMIT, 8);
  const many = pluginOffer(extensions(Array.from({ length: 9 }, (_, i) => entry('metrics', `example.m${i}`, metric({ en: `Metric ${i}` })))));
  assert.equal(many.metrics.length, 9);
  const eight = { noise: null, metrics: many.metrics.slice(0, 8).map(plugin => ({ id: plugin.name, options: {} })) };
  assert.equal(pluginRequest(eight, many, EVALUATE).ok, true);
  assert.equal(pluginRequest({ noise: null, metrics: [...eight.metrics, { id: 'example.m8', options: {} }] }, many, EVALUATE).reason, 'limit');
  // At the limit the ninth cannot be ticked; the chosen ones can still be unticked.
  const html = form({ values: { ...BASE, plugins: eight }, offer: many, electrodes: 64 }, 'en');
  assert.match(html, /data-plugin-metric="example.m8"><label[^>]*><input type="checkbox" class="mt-1 shrink-0" disabled=""/);
  assert.match(html, /data-plugin-metric="example.m0"><label[^>]*><input type="checkbox" class="mt-1 shrink-0" checked=""\/>/);
  assert.ok(visibleText(html).includes('8 plugin metrics chosen, the limit; untick one to choose another.'));
  // Each kind of option: a number field with its range, step and unit; an integer; a select for an enum; a checkbox.
  const options = plugin => offer[plugin === NOISE ? 'noise' : 'metrics'].find(item => item.name === plugin).declaration.options;
  for (const locale of ['en', 'zh-CN']) {
    const noise = render(ExtensionOptions, { name: NOISE, options: options(NOISE), values: { length_mm: '12.5' }, onChange() {} }, locale);
    assert.match(noise, /<input type="number"[^>]*min="1" max="100" step="0.1" value="12.5"/);
    assert.match(noise, /<input type="number"[^>]*min="0" max="0.95" step="0.01" value="0.5"/);
    assert.ok(visibleText(noise).includes(locale === 'en' ? 'Correlation length (mm)' : '相关长度（mm）'));
    assert.ok(visibleText(noise).includes(locale === 'en' ? 'Range: 1–100 mm; at most 1 decimal place' : '取值范围：1–100 mm，最多1位小数'));
    assert.ok(visibleText(noise).includes(locale === 'en' ? 'Range: 0–0.95; at most 2 decimal places' : '取值范围：0–0.95，最多2位小数'));
    const coverage = render(ExtensionOptions, { name: COVERAGE, options: options(COVERAGE), values: {}, onChange() {} }, locale);
    assert.match(coverage, /<input type="number"[^>]*min="0" max="20" step="1" value="5"/);
    const symmetry = render(ExtensionOptions, { name: SYMMETRY, options: options(SYMMETRY), values: { axis: 'coronal', weighted: true }, onChange() {} }, locale);
    assert.match(symmetry, /<select[^>]*><option value="0">(Sagittal|矢状面)<\/option><option value="1" selected="">(Coronal|冠状面)<\/option><\/select>/);
    assert.match(symmetry, /<input type="checkbox" class="mt-1 shrink-0" checked=""/);
    if (locale === 'en') for (const html of [noise, coverage, symmetry]) assert.doesNotMatch(visibleText(html), HAN);
  }
  // A refused value says why, next to its field, and marks the field.
  const refused = render(ExtensionOptions, { name: NOISE, options: options(NOISE), values: { rho: '0.99' }, onChange() {} }, 'en');
  assert.match(refused, /aria-invalid="true"/);
  assert.ok(visibleText(refused).includes('must be at most 0.95'));
  assert.deepEqual(optionRangeHint(options(COVERAGE)[0]), { range: '0–20', rule: '须为整数' });
  assert.deepEqual(options(NOISE).map(optionStep), ['0.1', '0.01']);
});

void test('plugin labels and descriptions are plain text in the page\'s language, else English, never HTML or a translation key', () => {
  // `AR` stays (no retention wording), markup is escaped, and a Chinese catalog source is not translated.
  const odd = pluginOffer(extensions([
    entry('metrics', 'example.odd', metric({ en: '<b>AR</b> index' }, { description: { en: '噪声模型\nline two <i>x</i>' } })),
    entry('noise_models', 'example.zh', { ...structuredClone(declarations[NOISE]), label: { en: 'Exponential noise', 'zh-CN': '指数 AR 噪声' } }),
  ]));
  const values = { ...BASE, plugins: { noise: { id: 'example.zh', options: {} }, metrics: [{ id: 'example.odd', options: {} }] } };
  const zh = form({ values, offer: odd, electrodes: 64 }, 'zh-CN'), en = form({ values, offer: odd, electrodes: 64 }, 'en');
  assert.ok(zh.includes('&lt;b&gt;AR&lt;/b&gt; index'), 'no zh-CN label: English');
  assert.ok(en.includes('&lt;b&gt;AR&lt;/b&gt; index'));
  assert.ok(zh.includes('噪声模型\nline two &lt;i&gt;x&lt;/i&gt;'), 'a description as given, lines kept');
  assert.ok(en.includes('噪声模型\nline two &lt;i&gt;x&lt;/i&gt;'), 'a plugin description is not looked up in the catalogs');
  assert.ok(shown(zh).includes('指数 AR 噪声（插件 example.zh；仅定位）'));
  assert.ok(shown(en).includes('Exponential noise (plugin example.zh; localization only)'));
  assert.doesNotMatch(zh, /<b>|<i>/);
  // The form's own text is in the page's language: English without Chinese when the plugins' text is English.
  const english = form({ values: { ...BASE, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'en');
  assert.doesNotMatch(visibleText(english), HAN);
  assert.ok(english.includes('<optgroup label="Plugin noise models (localization only)">'));
  for (const text of ['Plugin metrics','Scalp coverage', 'Hemispheric symmetry', 'Plugin outputs: Covered area (cm²), Largest gap (mm)',
    'Plugin metrics chosen: 2 (at most 8).', 'Plugins are chosen: they do not go with a conductivity scenario'])
    assert.ok(visibleText(english).includes(text), text);
  const chinese = form({ values: { ...BASE, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'zh-CN');
  for (const text of ['指数相关噪声（插件 example.exponential；仅定位）', '头皮覆盖', '半球对称性', '覆盖面积 (cm²)', '插件噪声只改变定位分数']) assert.ok(visibleText(chinese).includes(text), text);
});

void test('nothing is offered when /api/extensions is empty or fails, and the form is the one of before', async t => {
  const empty = pluginOffer(extensions([]));
  assert.deepEqual([empty.status, empty.noise, empty.metrics], ['ready', [], []]);
  for (const answer of [null, { schema: 'local-data-library/1', records: [] }, { error: '禁止访问' }, 'text', []])
    assert.equal(pluginOffer(answer), FAILED_OFFER);
  for (const locale of ['zh-CN', 'en']) {
    const before = form({ values: BASE }, locale);
    for (const value of [empty, FAILED_OFFER, LOADING_OFFER])
      assert.equal(form({ values: { ...BASE, plugins: NO_PLUGINS }, offer: value, electrodes: 64 }, locale), before);
    // Other pages and actions never show them.
    assert.equal(form({ action: 'search', values: { ...BASE, plugins: NO_PLUGINS }, offer, electrodes: 64 }, locale), form({ action: 'search', values: BASE }, locale));
  }
  // The coordinate page: a failed or empty answer offers nothing and sends the request of before.
  for (const answer of [async () => { throw new TypeError('offline'); }, async () => Response.json({ error: 'x' }, { status: 500 }), async () => Response.json(extensions([]))]) {
    const { harness, writes } = await controller(t, { extensionsAnswer: answer });
    await harness.waitFor(value => value.offer.status !== 'loading');
    assert.deepEqual([harness.current.offer.noise, harness.current.offer.metrics], [[], []]);
    await harness.act(value => value.setImported(decision.validateDesign(both.request.design)));
    await harness.act(value => value.runEvaluation('evaluate'));
    assert.deepEqual(writes.at(-1), { action: 'evaluate', design: both.request.design, radius_mm: 6, seed: 42 });
    harness.dispose();
  }
});

void test('a restored draft or running job keeps its plugins and is never turned into independent noise', async t => {
  // A request's members read back as the choice that sends them again.
  const choice = pluginChoiceOfRequest(both.request);
  assert.deepEqual(pluginRequest(choice, offer, EVALUATE).members, { noise_model: both.request.noise_model, extension_metrics: both.request.extension_metrics });
  assert.equal(pluginIdentity(choice, LOADING_OFFER), pluginIdentity(choice, offer), 'the identity does not wait for the offer');
  assert.equal(pluginIdentity(BOTH_CHOICE, offer), pluginIdentity(choice, offer), 'typed text and the canonical request are one request');
  assert.equal(pluginChoiceOfRequest(cache('metrics').result.request).noise, null);
  assert.deepEqual(readPluginChoice(JSON.parse(JSON.stringify(BOTH_CHOICE))), BOTH_CHOICE);
  for (const bad of [{ noise: { id: 'Not a name', options: {} }, metrics: [] }, { noise: null, metrics: [{ id: SYMMETRY, options: {} }, { id: SYMMETRY, options: {} }] },
    { noise: null }, { noise: null, metrics: Array.from({ length: 9 }, (_, i) => ({ id: `example.m${i}`, options: {} })) }, { noise: { id: NOISE, options: { rho: {} } }, metrics: [] }])
    assert.equal(readPluginChoice(bad), null, JSON.stringify(bad));
  // A result describes its own plugins: the result line names the noise plugin from it.
  const record = resultExtensionRecord(both);
  assert.equal(shown(recordPluginNoiseLabel(record, 'en')), 'Exponential noise (plugin; Correlation length 10 mm, Correlated fraction 0.25; localization only)');
  assert.deepEqual(record.extension_metrics, both.extension_metrics);
  assert.equal(resultExtensionRecord({ ...both, schema: 'design-evaluation/2' }), null);

  // A reloaded page restores the draft's plugins; while they are not offered the evaluation waits, never as iid.
  const design = decision.validateDesign(both.request.design);
  const draft = { design, seed: 42, radius_mm: 6, action: 'evaluate', noise_model_id: 'iid', conductivity_scenario: '', robustness: false, plugins: BOTH_CHOICE };
  for (const [answer, ready] of [[async () => Response.json(extensions(READY)), true], [async () => { throw new TypeError('offline'); }, false]]) {
    const stored = new Map([['eeg-coordinate-tab-draft', JSON.stringify(draft)]]);
    const { harness, writes } = await controller(t, { search: '?resume=1', stored, extensionsAnswer: answer });
    await harness.waitFor(value => value.imported && value.offer.status !== 'loading');
    assert.deepEqual(harness.current.plugins, BOTH_CHOICE);
    assert.equal(harness.current.noiseModelId, 'iid');
    assert.equal(harness.current.pluginSubmission.ok, ready);
    const html = form({ values: { ...BASE, plugins: harness.current.plugins }, offer: harness.current.offer, electrodes: 64 }, 'en');
    assert.match(html, /<option value="plugin:example.exponential"[^>]*selected=""/);
    await harness.act(value => value.runEvaluation('evaluate'));
    if (ready) assert.equal(JSON.stringify(writes.at(-1)), JSON.stringify(both.request));
    else {
      // The list could not be read: said as such, never as a plugin that is unavailable.
      assert.deepEqual(writes, [], 'nothing is sent while the plugins cannot be listed');
      assert.equal(harness.current.pluginSubmission.reason, 'unlisted');
      assert.ok(visibleText(html).includes('example.exponential (plugin; the plugin list could not be read)'));
      assert.ok(visibleText(html).includes(translateText(PLUGINS_UNLISTED, 'en')));
      assert.doesNotMatch(visibleText(html), /not available in the computing interpreter/);
    }
    // The draft keeps them as chosen.
    assert.deepEqual(JSON.parse(stored.get('eeg-coordinate-tab-draft')).plugins, BOTH_CHOICE);
    harness.dispose();
  }
  // A draft whose plugins cannot be read says so.
  const broken = new Map([['eeg-coordinate-tab-draft', JSON.stringify({ ...draft, plugins: { noise: 'x', metrics: [] } })]]);
  const restored = await controller(t, { search: '?resume=1', stored: broken });
  await restored.harness.waitFor(value => value.imported);
  assert.match(restored.harness.current.draftNotice, /插件选择无法读取/);
  assert.deepEqual(restored.harness.current.plugins, NO_PLUGINS);
  restored.harness.dispose();

  // A plugin job left running comes back with its plugins; its result shows for the conditions it was computed under.
  for (const name of ['noise', 'metrics', 'both']) {
    const request = cache(name).result.request;
    const active = { id: randomUUID(), status: 'running', message: '', progress: .3, result: null, request };
    const { harness } = await controller(t, { active });
    await harness.waitFor(value => value.job && value.offer.status === 'ready');
    assert.deepEqual(harness.current.plugins, pluginChoiceOfRequest(request), name);
    assert.equal(harness.current.noiseModelId, 'iid');
    assert.equal(harness.current.jobIdentity, harness.current.requestIdentity, name);
    harness.dispose();
  }
});

/** The coordinate page's controller, with the service answering `GET /api/extensions` with `extensionsAnswer`. */
async function controller(t, { search = '', stored = new Map(), active = null, extensionsAnswer = async () => Response.json(extensions(READY)) } = {}) {
  const writes = [], location = { search };
  const globals = {
    window: { location, history: { replaceState(_state, _unused, href) { location.search = new URL(href, 'http://localhost').search; } } },
    sessionStorage: { getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value) },
    fetch: async url => {
      const { pathname } = new URL(url, 'http://localhost');
      if (pathname === '/api/extensions') return extensionsAnswer();
      return Response.json(pathname === '/api/local-compute/library' ? { schema: 'local-data-library/1', records: [] }
        : pathname.endsWith('/health') ? { active_job: active } : {});
    },
  };
  const imports = { ...decision, readRecordLabels: async () => ({}), withRecordLabel: record => record, CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, normalizeDataPrior,
    canCompareRecord, safeReturnHref, isShowcaseDisplayCopy, verifyShowcaseDisplayCopy, useLanguage: () => ({ tx: value => value, locale: 'en' }), apiFetch,
    followTask: async () => {}, isTaskRunning: job => ['queued', 'running'].includes(job?.status), cancelTask: async () => { throw new Error('Unexpected cancellation'); },
    submitTask: async (_kind, body) => {
      writes.push(body);
      return { job: { id: randomUUID(), key: 'e'.repeat(64), status: 'completed', message: '设计评价已完成并保存', progress: 1, result: both } };
    } };
  const harness = await createHookHarness({ filename: new URL('../features/decision/use-decision-controller.ts', import.meta.url), exportName: 'useDecisionController', imports, globals, args: ['coordinates'] });
  t.after(() => harness.dispose());
  await harness.waitFor(value => value.loaded);
  return { harness, writes };
}

// --- The review of slice 9 ------------------------------------------------------------------------------------------

/** The coordinate page's form values: a data prior managed (its picker spans the form's two columns). */
const COORDINATES = { ...BASE, plugins: NO_PLUGINS };
/** The comparison page's: no data prior. */
const COMPARISON = { noiseModelId: 'iid', scenarioId: '', robustness: false, plugins: NO_PLUGINS };
const CONTEXT = { presets: NOISE_MODEL_PRESETS.map(preset => preset.id), offer, electrodes: 64 };
const PRIOR = { schema: 'eeg-data-prior/1' };
/** The text of the element whose id is `value`, its descendants' included (code too). */
function textOf(html, value) {
  const start = new RegExp(`<([a-z]+)\\b[^>]*\\bid="${value}"[^>]*>`).exec(html);
  if (!start) return '';
  const tag = start[1], pattern = new RegExp(`<(/?)${tag}\\b[^>]*>`, 'g');
  pattern.lastIndex = start.index + start[0].length;
  for (let depth = 1, match; (match = pattern.exec(html));) {
    depth += match[1] ? -1 : 1;
    if (!depth) return shown(html.slice(start.index + start[0].length, match.index).replace(/<[^>]+>/g, '')).replaceAll('&#x27;', "'");
  }
  return '';
}

void test('the form\'s changes are pure transitions: a plugin noise, a preset that clears it, a metric ticked and unticked, an option edited', () => {
  // A plugin noise with its defaults; a preset afterwards sets the preset and clears the plugin.
  const noise = chooseNoise(COORDINATES, `plugin:${NOISE}`, CONTEXT);
  assert.deepEqual(noise, { ok: true, patch: { plugins: { noise: { id: NOISE, options: {} }, metrics: [] } } });
  const chosen = { ...COORDINATES, ...noise.patch };
  assert.deepEqual(chooseNoise(chosen, 'spatial_20', CONTEXT), { ok: true, patch: { noiseModelId: 'spatial_20', plugins: { noise: null, metrics: [] } } });
  assert.deepEqual(chooseNoise(COORDINATES, 'spatial_20', CONTEXT), { ok: true, patch: { noiseModelId: 'spatial_20' } });
  assert.deepEqual(chooseNoise(chosen, `plugin:${NOISE}`, CONTEXT), { ok: true, patch: {} }, 'the plugin chosen again keeps its options');
  // Refused, with the reason: not offered, excluded by another condition, outside its electrode bounds; no choice at all.
  assert.equal(chooseNoise(COORDINATES, 'plugin:example.gone', CONTEXT).ok, false);
  for (const patch of [{ scenarioId: 'skull_x2' }, { robustness: true }, { dataPrior: PRIOR }])
    assert.deepEqual(chooseNoise({ ...COORDINATES, ...patch }, `plugin:${NOISE}`, CONTEXT), { ok: false, reason: PLUGINS_EXCLUDED_NOTE }, JSON.stringify(patch));
  assert.deepEqual(chooseNoise(COORDINATES, `plugin:${NOISE}`, { ...CONTEXT, offer: pluginOffer(extensions([entry('noise_models', NOISE,
    { ...structuredClone(declarations[NOISE]), capabilities: { ...declarations[NOISE].capabilities, electrodes: { minimum: 32, maximum: 64 } } })])), electrodes: 16 }),
  { ok: false, reason: `插件 ${NOISE} 只用于32–64个电极的布局。` });
  assert.deepEqual(chooseNoise(COORDINATES, 'nothing', CONTEXT), { ok: false, reason: '' });
  // A metric ticked with its defaults, unticked; one not offered can only be unticked; the limit; another condition.
  const ticked = chooseMetric(COORDINATES, COVERAGE, true, CONTEXT);
  assert.deepEqual(ticked.patch.plugins.metrics, [{ id: COVERAGE, options: {} }]);
  assert.deepEqual(chooseMetric({ ...COORDINATES, ...ticked.patch }, COVERAGE, false, CONTEXT).patch.plugins.metrics, []);
  const gone = { ...COORDINATES, plugins: { noise: null, metrics: [{ id: 'example.gone', options: {} }] } };
  assert.deepEqual(chooseMetric(gone, 'example.gone', false, CONTEXT).patch.plugins.metrics, []);
  assert.equal(chooseMetric(COORDINATES, 'example.gone', true, CONTEXT).ok, false);
  const many = pluginOffer(extensions(Array.from({ length: 9 }, (_, i) => entry('metrics', `example.m${i}`, metric({ en: `Metric ${i}` })))));
  const eight = { ...COORDINATES, plugins: { noise: null, metrics: many.metrics.slice(0, 8).map(plugin => ({ id: plugin.name, options: {} })) } };
  assert.deepEqual(chooseMetric(eight, 'example.m8', true, { ...CONTEXT, offer: many }), { ok: false, reason: '每次评价最多选择8个插件指标。' });
  assert.deepEqual(chooseMetric({ ...COORDINATES, robustness: true }, COVERAGE, true, CONTEXT), { ok: false, reason: PLUGINS_EXCLUDED_NOTE });
  assert.equal(chooseMetric(COORDINATES, COVERAGE, true, { ...CONTEXT, electrodes: 8 }).ok, false);
  // An option edited as typed, of the noise plugin or a metric; a plugin not chosen has none to edit.
  const both = { ...COORDINATES, plugins: BOTH_CHOICE };
  assert.deepEqual(editPluginOption(both, 'noise_models', NOISE, 'rho', '0.3').patch.plugins.noise, { id: NOISE, options: { length_mm: '10', rho: '0.3' } });
  assert.deepEqual(editPluginOption(both, 'metrics', COVERAGE, 'margin_mm', '12').patch.plugins.metrics[1], { id: COVERAGE, options: { margin_mm: '12' } });
  assert.equal(editPluginOption(COORDINATES, 'metrics', COVERAGE, 'margin_mm', '12').ok, false);
});

void test('a data prior that finishes loading after a plugin was chosen is refused with its reason, never combined with it', () => {
  // The transition: while a plugin is chosen no scenario, robustness or data prior is added; taking one away is accepted.
  const chosen = { ...COORDINATES, plugins: BOTH_CHOICE };
  assert.deepEqual(setOtherCondition(chosen, { dataPrior: PRIOR, dataPriorSource: 'prior.json' }), { ok: false, reason: PRIOR_REFUSED_PLUGINS });
  assert.deepEqual(setOtherCondition(chosen, { scenarioId: 'skull_x2' }), { ok: false, reason: CONDITION_REFUSED_PLUGINS });
  assert.deepEqual(setOtherCondition(chosen, { robustness: true }), { ok: false, reason: CONDITION_REFUSED_PLUGINS });
  for (const patch of [{ dataPrior: null, dataPriorSource: '' }, { scenarioId: '' }, { robustness: false }]) assert.deepEqual(setOtherCondition(chosen, patch), { ok: true, patch });
  assert.deepEqual(setOtherCondition(COORDINATES, { dataPrior: PRIOR, dataPriorSource: 'x' }), { ok: true, patch: { dataPrior: PRIOR, dataPriorSource: 'x' } });
  for (const reason of [PRIOR_REFUSED_PLUGINS, CONDITION_REFUSED_PLUGINS]) assert.doesNotMatch(translateText(reason, 'en'), HAN);
});

void test('the form writes a data prior read late, and each option edit, through the transitions', () => {
  // The picker's write, when its file has been read after the plugin was chosen, is not passed on.
  const chosen = { ...COORDINATES, plugins: BOTH_CHOICE };
  const writes = [];
  const picker = withStub('features/data/data-prior-picker.tsx', { DataPriorPicker: props => { stubbed.picker = props; return null; } }, () =>
    render(stubbed.EvaluationConditions, { action: 'evaluate', values: chosen, offer, electrodes: 64, onChange: patch => writes.push(patch) }, 'en'));
  assert.equal(typeof picker, 'string');
  stubbed.picker.onChange(PRIOR, 'prior.json');
  assert.deepEqual(writes, [], 'the late prior is not written beside the plugins');
  // Without a plugin it is written as before.
  withStub('features/data/data-prior-picker.tsx', { DataPriorPicker: props => { stubbed.picker = props; return null; } }, () =>
    render(stubbed.EvaluationConditions, { action: 'evaluate', values: COORDINATES, offer, electrodes: 64, onChange: patch => writes.push(patch) }, 'en'));
  stubbed.picker.onChange(PRIOR, 'prior.json');
  assert.deepEqual(writes, [{ dataPrior: PRIOR, dataPriorSource: 'prior.json' }]);
  // An option field's edit goes through its transition too.
  const edits = [];
  withStub('components/extension-options.tsx', { ExtensionOptions: props => { (stubbed.options ??= []).push(props); return null; } }, () =>
    render(stubbed.EvaluationConditions, { action: 'evaluate', values: chosen, offer, electrodes: 64, onChange: patch => edits.push(patch) }, 'en'));
  const noiseOptions = stubbed.options.find(props => props.name === NOISE);
  noiseOptions.onChange('rho', '0.3');
  assert.deepEqual(edits.at(-1).plugins.noise, { id: NOISE, options: { length_mm: '10', rho: '0.3' } });
  assert.ok(noiseOptions.labelledBy, 'the noise plugin names its options\' group');
  stubbed.options = undefined;
});

void test('options a declaration no longer has are listed with a button that removes them, and the block names the way out', () => {
  const stale = { ...COORDINATES, plugins: { noise: { id: NOISE, options: { rho: '0.3', old_mm: 4 } }, metrics: [{ id: COVERAGE, options: { margin_mm: 2, gone: true } }] } };
  const plugin = offer.noise[0];
  assert.deepEqual(staleOptions(plugin, stale.plugins.noise), ['old_mm']);
  assert.deepEqual(dropStaleOptions(stale, 'noise_models', NOISE, offer).patch.plugins.noise, { id: NOISE, options: { rho: '0.3' } });
  assert.deepEqual(dropStaleOptions(stale, 'metrics', COVERAGE, offer).patch.plugins.metrics, [{ id: COVERAGE, options: { margin_mm: 2 } }]);
  // The request is blocked and says what to do; once they are removed it is sent.
  const request = pluginRequest(stale.plugins, offer, EVALUATE);
  assert.deepEqual([request.reason, request.code], ['options', 'unknown']);
  assert.match(shown(translateText(pluginBlockMessage(request, offer, 'en'), 'en')), /option old_mm: this option is no longer in the plugin's current declaration; remove it in the plugin's options/);
  const cleaned = { ...stale, ...dropStaleOptions(stale, 'noise_models', NOISE, offer).patch };
  assert.equal(pluginRequest({ ...cleaned.plugins, metrics: [{ id: COVERAGE, options: { margin_mm: 2 } }] }, offer, EVALUATE).ok, true);
  // The form shows them by name, with the button, for the noise plugin and each metric.
  for (const locale of ['en', 'zh-CN']) {
    const html = form({ values: stale, offer, electrodes: 64 }, locale);
    assert.match(html, /data-stale-options="old_mm"/);
    assert.match(html, /data-stale-options="gone"/);
    const button = translateText('移除这些选项', locale);
    assert.equal([...html.matchAll(new RegExp(`<button[^>]*>${button}</button>`, 'g'))].length, 2, locale);
    if (locale === 'en') assert.ok(shown(html.replace(/<[^>]+>/g, '')).replaceAll('&#x27;', "'").includes("The plugin's current declaration no longer has these options, which block the evaluation: old_mm"));
  }
  // A declaration without options still lists a stale one.
  assert.match(render(ExtensionOptions, { name: 'x.y', options: [], values: { gone: 1 }, stale: ['gone'], onChange() {}, onDropStale() {} }, 'en'), /data-stale-options="gone"/);
});

void test('the options of each plugin are a group named by the plugin, and every disabled control names its reason', () => {
  const html = form({ values: { ...COORDINATES, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'en');
  // Each group is labelled by the element that names its plugin; two plugins' fields are told apart by it.
  const groups = [...html.matchAll(/<fieldset aria-labelledby="([^"]+)"[^>]*data-extension-options="([^"]+)"/g)];
  assert.deepEqual(groups.map(match => match[2]).sort(), [COVERAGE, NOISE, SYMMETRY]);
  for (const [, label, name] of groups) assert.ok(textOf(html, label).includes(name), name);
  // A metric that cannot be ticked names why: another condition, the limit, the electrode bounds.
  const excluded = form({ values: { ...COORDINATES, scenarioId: 'skull_x2' }, offer, electrodes: 64 }, 'en');
  const reason = /data-plugin-metric="example.coverage"><label[^>]*><input type="checkbox"[^>]*aria-describedby="([^"]+)"/.exec(excluded)?.[1];
  assert.ok(reason && textOf(excluded, reason).startsWith('Plugins are used only for coordinate evaluations at nominal conductivity'), reason);
  assert.match(excluded, /<select class="lab-select mt-2" aria-label="Noise model" aria-describedby="[^"]+"/);
  const bounds = /data-plugin-metric="example.coverage"><label[^>]*><input type="checkbox"[^>]*aria-describedby="([^"]+)"/.exec(form({ values: COORDINATES, offer, electrodes: 8 }, 'en'))?.[1];
  assert.equal(textOf(form({ values: COORDINATES, offer, electrodes: 8 }, 'en'), bounds), 'only for 16–64 electrodes');
  const many = pluginOffer(extensions(Array.from({ length: 9 }, (_, i) => entry('metrics', `example.m${i}`, metric({ en: `Metric ${i}` })))));
  const full = form({ values: { ...COORDINATES, plugins: { noise: null, metrics: many.metrics.slice(0, 8).map(plugin => ({ id: plugin.name, options: {} })) } }, offer: many, electrodes: 64 }, 'en');
  const limit = /data-plugin-metric="example.m8"><label[^>]*><input type="checkbox"[^>]*aria-describedby="([^"]+)"/.exec(full)?.[1];
  assert.equal(textOf(full, limit), '8 plugin metrics chosen, the limit; untick one to choose another.');
  // While plugins are chosen, the scenario and robustness name the note that says why.
  const chosen = form({ values: { ...COORDINATES, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'en');
  const note = /<select[^>]*aria-label="Conductivity of the data-generating head"[^>]*aria-describedby="([^"]+)"/.exec(chosen)?.[1];
  assert.equal(textOf(chosen, note), translateText(PLUGINS_CHOSEN_NOTE, 'en'));
  assert.match(chosen, new RegExp(`<input type="checkbox" class="mt-1" disabled="" aria-describedby="${note}"/><span>Also evaluate`));
  // Reading the plugin list is a status, not an alert in red.
  const reading = form({ values: { ...COORDINATES, plugins: BOTH_CHOICE }, offer: LOADING_OFFER, electrodes: 64 }, 'zh-CN');
  assert.match(reading, /<output class="text-xs leading-5 text-muted-foreground">正在读取计算解释器中的插件…<\/output>/);
  assert.doesNotMatch(reading, /role="alert"[^>]*>正在读取/);
});

void test('plugin text that is long or holds direction controls stays in its place', () => {
  // An override in a label is closed inside its own run, before the host's words of the option (U+2068 … U+2069).
  const odd = pluginOffer(extensions([entry('noise_models', 'example.rlo', { ...structuredClone(declarations[NOISE]), label: { en: 'Noise ‮esion' } }),
    entry('noise_models', 'example.pdi', { ...structuredClone(declarations[NOISE]), label: { en: 'Stray⁩ close' } })]));
  assert.equal(pluginNoiseOption(odd.noise.find(plugin => plugin.name === 'example.rlo'), 64, 'en'), '⁨Noise ‮esion⁩ (plugin example.rlo; localization only)');
  assert.equal(pluginNoiseOption(odd.noise.find(plugin => plugin.name === 'example.pdi'), 64, 'en'), '⁨⁨Stray⁩ close⁩ (plugin example.pdi; localization only)');
  // A unit after the host's number, and a label before the host's parentheses, are isolated too.
  const html = render(ExtensionOptions, { name: NOISE, options: offer.noise[0].declaration.options, values: {}, onChange() {} }, 'en');
  assert.ok(html.includes('⁨Correlation length⁩ (⁨mm⁩)'));
  // Long text without spaces wraps in its cell instead of widening it.
  const long = form({ values: { ...COORDINATES, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'en');
  assert.match(long, /data-plugin-metric="example.coverage"><label class="flex items-start gap-2 text-sm"><input[^>]*\/><span class="min-w-0 \[overflow-wrap:anywhere\]">/);
  assert.match(html, /<label class="lab-label min-w-0 \[overflow-wrap:anywhere\]" data-plugin-option="length_mm">/);
});

void test('a plugin list that could not be read is said as such, with a retry, never as an unavailable plugin', async t => {
  // A probe error of the evaluation interpreter, like a failed request, is `failed`; a chosen plugin is `unlisted`.
  const probe = pluginOffer({ ...extensions(READY), environments: [{ roles: ['evaluation', 'search'], error: 'probe_failed', plugins: [] }] });
  assert.equal(probe.status, 'failed');
  assert.equal(pluginRequest(BOTH_CHOICE, probe, EVALUATE).reason, 'unlisted');
  assert.equal(pluginRequest(BOTH_CHOICE, pluginOffer(extensions([])), EVALUATE).reason, 'unavailable');
  assert.notEqual(pluginBlockMessage(pluginRequest(BOTH_CHOICE, probe, EVALUATE), probe), pluginBlockMessage(pluginRequest(BOTH_CHOICE, pluginOffer(extensions([])), EVALUATE), offer));
  // The form says it once, as a status, with the retry; the plugins chosen are kept.
  for (const locale of ['en', 'zh-CN']) {
    const html = form({ values: { ...COORDINATES, plugins: BOTH_CHOICE }, offer: probe, electrodes: 64, onReloadOffer() {} }, locale);
    assert.match(html, /<div class="[^"]*" data-plugins-unlisted="true"><output class="[^"]*">/);
    assert.ok(html.includes(`>${translateText(PLUGINS_UNLISTED, locale)}</output>`), locale);
    assert.ok(html.includes(`>${translateText('重新读取插件列表', locale)}</button>`), locale);
    assert.doesNotMatch(html, /role="alert"/, locale);
    if (locale === 'en') assert.doesNotMatch(visibleText(html), HAN);
  }
  // Nothing chosen: the form of before.
  assert.equal(form({ values: COORDINATES, offer: probe, electrodes: 64, onReloadOffer() {} }, 'en'), form({ values: BASE }, 'en'));
  // The retry reads /api/extensions again; a running job's plugins become usable once it answers.
  let calls = 0;
  const answer = async () => (++calls === 1 ? Response.json({ error: 'x' }, { status: 500 }) : Response.json(extensions(READY)));
  const design = decision.validateDesign(both.request.design);
  const stored = new Map([['eeg-coordinate-tab-draft', JSON.stringify({ design, seed: 42, radius_mm: 6, action: 'evaluate', noise_model_id: 'iid',
    conductivity_scenario: '', robustness: false, plugins: BOTH_CHOICE })]]);
  const { harness, writes } = await controller(t, { search: '?resume=1', stored, extensionsAnswer: answer });
  await harness.waitFor(value => value.imported && value.offer.status === 'failed');
  assert.equal(harness.current.pluginSubmission.reason, 'unlisted');
  await harness.act(value => value.reloadOffer());
  await harness.waitFor(value => value.offer.status === 'ready');
  assert.equal(calls, 2);
  assert.equal(harness.current.pluginSubmission.ok, true);
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.equal(JSON.stringify(writes.at(-1)), JSON.stringify(both.request));
  harness.dispose();
});

void test('the plugin parts take whole rows of the form, and the built-in controls keep their places', () => {
  // The coordinate page's form has a second column (the data prior picker spans both): the plugin parts span both.
  const html = form({ values: { ...COORDINATES, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'en');
  for (const part of ['data-plugin-noise="example.exponential"', 'data-plugin-metrics="true"', 'data-plugins-chosen="true"'])
    assert.match(html, new RegExp(`class="[^"]*\\bcol-span-2\\b[^"]*"[^>]*${part}`), part);
  // With a plugin noise chosen its select takes the row too; with a preset it keeps its cell.
  assert.match(html, /data-evaluation-conditions="evaluate"><label class="lab-label col-span-2">/);
  assert.match(form({ values: { ...COORDINATES, plugins: { noise: null, metrics: BOTH_CHOICE.metrics } }, offer, electrodes: 64 }, 'en'),
    /data-evaluation-conditions="evaluate"><label class="lab-label">/);
  const excluded = form({ values: { ...COORDINATES, scenarioId: 'skull_x2' }, offer, electrodes: 64 }, 'en');
  assert.match(excluded, /class="[^"]*\bcol-span-2\b[^"]*" data-plugins-excluded/);
  // The comparison page's form has one column: nothing spans two, so its built-in controls stay as they were.
  const comparison = form({ values: { ...COMPARISON, plugins: BOTH_CHOICE }, offer, electrodes: 64 }, 'en');
  assert.doesNotMatch(comparison, /col-span-2/);
  // The options take as many columns as fit, each at least 11rem wide or the whole width.
  assert.match(html, /grid-cols-\[repeat\(auto-fill,minmax\(min\(100%,11rem\),1fr\)\)\]/);
});

void test('plugins of one label are told apart by their names in the noise select', () => {
  const twins = pluginOffer(extensions([entry('noise_models', 'example.one', declarations[NOISE]), entry('noise_models', 'example.two', declarations[NOISE])]));
  for (const locale of ['en', 'zh-CN']) {
    const html = form({ values: COORDINATES, offer: twins, electrodes: 64 }, locale);
    const options = [...html.matchAll(/<option value="plugin:[^"]+">([^<]+)<\/option>/g)].map(match => shown(match[1]));
    assert.deepEqual(options, locale === 'en'
      ? ['Exponential noise (plugin example.one; localization only)', 'Exponential noise (plugin example.two; localization only)']
      : ['指数相关噪声（插件 example.one；仅定位）', '指数相关噪声（插件 example.two；仅定位）']);
  }
  // A changed noise power, and electrode bounds, keep the name.
  const powered = pluginOffer(extensions([entry('noise_models', 'example.power', { ...structuredClone(declarations[NOISE]), calibration: 'changes_power' })]));
  assert.equal(shown(pluginNoiseOption(powered.noise[0], 64, 'en')), 'Exponential noise (plugin example.power; localization only; changes the noise power)');
  assert.equal(shown(pluginNoiseOption(offer.metrics[0], 8, 'zh-CN')), '头皮覆盖（插件 example.coverage；只用于16–64个电极）');
});

void test('number fields: an integer is numeric, a decimal keeps a minus sign possible, and the wording is singular for one', () => {
  const [length, rho] = offer.noise[0].declaration.options, margin = offer.metrics[0].declaration.options[0];
  assert.deepEqual(optionField(margin), { type: 'number', inputMode: 'numeric' });
  assert.deepEqual(optionField(length), { type: 'number', inputMode: 'decimal' });
  assert.deepEqual(optionField(rho), { type: 'number', inputMode: 'decimal' });
  // A value that may be negative is typed into a text field with a pattern (no keypad without a minus sign).
  const negative = { ...length, minimum: -10 };
  assert.equal(optionField(negative).type, 'text');
  assert.ok(new RegExp(`^(?:${optionField(negative).pattern})$`).test('-2.5'));
  assert.ok(new RegExp(`^(?:${optionField({ ...margin, minimum: -3 }).pattern})$`).test('-3'));
  assert.equal(optionField({ ...length, minimum: undefined }).type, 'text');
  const signed = pluginOffer(extensions([entry('metrics', 'example.signed', metric({ en: 'Signed' }, {
    option_schema: { additionalProperties: false, type: 'object', properties: { offset_mm: { type: 'number', minimum: -10, maximum: 10, default: 0, 'x-label': { en: 'Offset' } } } } }))]));
  const html = render(ExtensionOptions, { name: 'example.signed', options: signed.metrics[0].declaration.options, values: { offset_mm: '-2' }, onChange() {} }, 'en');
  assert.match(html, /<input type="text" pattern="[^"]+" class="[^"]*" value="-2"/);
  assert.doesNotMatch(html, /aria-invalid="/);
  assert.match(render(ExtensionOptions, { name: COVERAGE, options: [margin], values: {}, onChange() {} }, 'en'), /<input type="number" inputMode="numeric"/);
  // "at most 1 decimal place", "at most 2 decimal places"; the metrics' heading is plural.
  assert.equal(translateText(optionRangeHint(length).rule, 'en'), 'at most 1 decimal place');
  assert.equal(translateText(optionRangeHint(rho).rule, 'en'), 'at most 2 decimal places');
  assert.ok(form({ values: COORDINATES, offer, electrodes: 64 }, 'en').includes('<legend class="px-1 text-sm font-semibold">Plugin metrics</legend>'));
});

void test('the section: the run button names why it waits, the offset test takes no plugin, and the result shows its own plugins', () => {
  const { PositionEvaluationSection } = loadUI('features/decision/position-evaluation-section.tsx');
  const design = decision.validateDesign(both.request.design);
  const props = (locale, extra = {}) => ({ tx: value => localize(value, locale), locale, mode: 'coordinates', ids: ['', ''], shown: [], thresholds: decision.jointDecisionThresholds(90),
    testTarget: 'import', setTestTarget() {}, draftNotice: '', importError: '', setImported() {}, setImportError() {}, design, radius: 6, setRadius() {}, seed: 42, setSeed() {},
    noiseModelId: 'iid', setNoiseModelId() {}, scenarioId: '', setScenarioId() {}, robustness: false, setRobustness() {}, dataPrior: null, dataPriorSource: '', setDataPrior() {},
    action: 'evaluate', showEvaluated: true, setShowEvaluated() {}, here: '/coordinates?ar=90', job: null, computeError: '', requestIdentity: 'same', jobIdentity: 'same',
    result: null, resultQualification: null, computing: false, connection: 'connected', reconnect() {}, runEvaluation() {}, cancel() {}, preview: undefined,
    savedEvaluation: false, simulationReady: false, offer, plugins: BOTH_CHOICE, setPlugins() {}, reloadOffer() {}, pluginSubmission: pluginRequest(BOTH_CHOICE, offer, EVALUATE), ...extra });
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    // Blocked: the button is disabled and described by the reason below it.
    const blocked = render(PositionEvaluationSection, props(locale, { offer: FAILED_OFFER, pluginSubmission: pluginRequest(BOTH_CHOICE, FAILED_OFFER, EVALUATE) }), locale);
    const reason = new RegExp(`<button[^>]*disabled=""[^>]*aria-describedby="([^"]+)"[^>]*>${tr('评价当前坐标')}</button>`).exec(blocked)?.[1];
    assert.ok(reason, locale);
    assert.equal(textOf(blocked, reason), visibleText(tr('无法读取计算解释器中的插件列表；请重新读取插件列表后再评价。')));
    // Ready: the button runs and names no reason.
    const ready = render(PositionEvaluationSection, props(locale), locale);
    assert.match(ready, new RegExp(`<button(?![^>]*disabled="")[^>]*>${tr('评价当前坐标')}</button>`));
    assert.doesNotMatch(ready, /data-plugin-block/);
    // The comparison page: the offset test is disabled while plugins are chosen, and says why.
    const comparison = render(PositionEvaluationSection, props(locale, { mode: 'compare', testTarget: 'a', dataPrior: undefined }), locale);
    const perturb = new RegExp(`<button[^>]*disabled=""[^>]*aria-describedby="([^"]+)"[^>]*>${tr('运行4次网格偏移')}</button>`).exec(comparison)?.[1];
    assert.equal(textOf(comparison, perturb), visibleText(tr('网格偏移不使用插件；请先取消插件噪声模型和插件指标。')));
    assert.doesNotMatch(render(PositionEvaluationSection, props(locale, { mode: 'compare', testTarget: 'a', dataPrior: undefined, plugins: NO_PLUGINS, pluginSubmission: { ok: true, members: {} } }), locale),
      new RegExp(`<button[^>]*disabled=""[^>]*>${tr('运行4次网格偏移')}</button>`));
    // A result of design-evaluation/3: its noise line names the plugin from the result, the plugin's text verbatim,
    // and the plugins' panel follows.
    const odd = structuredClone(both);
    odd.provenance.extensions[`noise_models:${NOISE}`].declaration.label = { en: 'AR 90%', 'zh-CN': '指数 AR 噪声' };
    const job = { id: 'job', key: 'c'.repeat(64), status: 'completed', message: '设计评价已完成并保存', progress: 1, result: odd };
    const result = render(PositionEvaluationSection, props(locale, { result: odd, job, resultQualification: { state: 'pass', missing: [], failed: [] } }), locale);
    const line = visibleText(/data-result-noise="true">([\s\S]*?)<\/p>/.exec(result)?.[1] ?? '');
    assert.ok(line.includes(locale === 'en' ? 'AR 90% (plugin; Correlation length 10 mm, Correlated fraction 0.25; localization only)'
      : '指数 AR 噪声（插件；相关长度 10 mm，相关比例 0.25；仅定位）'), line);
    assert.match(result, /data-extension-record/);
    assert.equal((result.match(/data-extension-metric=/g) ?? []).length, 3);
    if (locale === 'en') assert.doesNotMatch(visibleText(result).replace('Download', ''), HAN);
  }
});

/** UI modules compiled with `file` replaced by `stub` (its exports), for a test that holds a child's props. */
const stubbed = {};
function withStub(file, stub, run) {
  const target = path.resolve(root, file), conditions = path.resolve(root, 'features/conditions/evaluation-conditions.tsx');
  const saved = modules.get(target), savedConditions = modules.get(conditions);
  modules.set(target, { exports: stub }); modules.delete(conditions);
  try {
    stubbed.EvaluationConditions = loadUI('features/conditions/evaluation-conditions.tsx').EvaluationConditions;
    return run();
  } finally {
    if (saved) modules.set(target, saved); else modules.delete(target);
    if (savedConditions) modules.set(conditions, savedConditions); else modules.delete(conditions);
  }
}
