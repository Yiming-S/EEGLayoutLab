/**
 * The plugins the condition form of a coordinate evaluation offers, and the request members of the ones chosen (plan
 * 0006, slice 9; design 0006, section 4, "Interface").
 *
 * - **What is offered** (`pluginOffer`): the ready noise-model and metric plugins of `GET /api/extensions`
 *   (`eeglayoutlab-extensions/1`) in the environment with the role `evaluation`, the interpreter that runs design
 *   evaluations (`jobs.extensions.interpreters`, `native_python`). Only where they may be used: each declaration is
 *   checked again by slice 2's checks (`checkDeclaration`), and a plugin whose capabilities leave out `evaluate` or
 *   Ernie is not offered; its electrode bounds decide, per design, whether it can be chosen. Disabled and refused
 *   entries, a name listed twice, an interface version other than this web app's, an environment that could not be
 *   listed and a response that is no such document (no service, the showcase, an error) offer nothing, so the form is
 *   the one of before. The last two are `failed`: the plugins could not be listed, which a chosen plugin says (with a
 *   retry), never that it is unavailable.
 * - **How the form changes** (`chooseNoise`, `chooseMetric`, `editPluginOption`, `dropStaleOptions`,
 *   `setOtherCondition`): each change of the form, as the members it writes or the reason it refuses them, so the
 *   form never holds a plugin together with a conductivity scenario, robustness or a data prior, even when a data
 *   prior's file finishes loading after a plugin was chosen.
 * - **What is chosen** (`PluginChoice`): a noise plugin or none, and up to `PLUGIN_METRICS_LIMIT` metric plugins, each
 *   with the options the form holds (a number field's text as typed; an option not given takes its default).
 * - **What is sent** (`pluginRequest`): `noise_model: {kind: "plugin", id, options}` and `extension_metrics` sorted
 *   by id, with options canonical as slice 2's checks give them (`canonicalOptions`); a refusal with its reason when
 *   the choice cannot be sent: not an evaluation, a conductivity scenario, robustness or a data prior set besides
 *   (the service refuses them with a plugin even when null or empty, so the request leaves them out entirely), more
 *   than 8 metrics or one twice, a plugin that is not offered (or not yet read), a design outside its electrode bounds,
 *   or an option its declaration refuses.
 * - **Restoration**: a choice is kept in the coordinate draft and read back (`readPluginChoice`), and a running job's
 *   request gives its choice back (`pluginChoiceOfRequest`); a plugin no longer offered shows as unavailable and blocks
 *   the evaluation, never as independent noise (design 0006, H2).
 * - **A result** of `design-evaluation/3` describes its own plugins (`resultExtensionRecord`), in the shape the library
 *   gives a saved record, so slice 6's readers label it without the plugin.
 *
 * Plugin text (labels, descriptions, units, enum labels) is data: shown as plain text in the page's language when the
 * plugin gave one, else in English (`declaredText`), never as a translation key or HTML; inside a sentence of the
 * host's it is isolated (`isolateText`), so it is neither translated nor able to reorder the host's words.
 */
import { isPluginNoiseModel } from '../contracts/scientific-options.mjs';
import type { ConditionValues } from './evaluation-conditions.ts';
import {
  METRIC_GROUP, NOISE_GROUP, declaredText, extensionKey, type DeclaredOption, type DeclaredOutput, type DeclaredText, type ExtensionRecord,
  type ExtensionSummary, type PluginCalibration, type PluginNoiseModel, type PluginSelection,
} from './extension-records.ts';
import { isolateText, translateText, type Locale } from './i18n/core.ts';
import {
  PLUGIN_API_VERSION, canonicalOptions, checkDeclaration, checkOptionValue, type CanonicalOptionsResult, type OptionReason,
  type OptionSpec, type OptionValueResult, type PluginDeclaration,
} from './plugin-options.ts';

export const EXTENSIONS_SCHEMA = 'eeglayoutlab-extensions/1';
/** The role of the interpreter that runs design evaluations (`jobs.extensions.ROLES`). */
export const EVALUATION_ROLE = 'evaluation';
/** At most this many metric plugins in one evaluation (`schemas/options.py`, `PLUGIN_METRICS_LIMIT`). */
export const PLUGIN_METRICS_LIMIT = 8;
/** The noise select's value of a plugin: `plugin:<name>`; a preset's is its id. */
export const PLUGIN_NOISE_PREFIX = 'plugin:';
/** The service's text when a plugin goes with another condition (the request schema's; `designSubmission` too). */
export const PLUGIN_CONDITIONS_REFUSED =
  '插件只用于Ernie头模上的坐标评价，不与网格偏移、电导率情景、其他头模、稳健性评价或数据先验同时使用';

export type PluginGroup = typeof NOISE_GROUP | typeof METRIC_GROUP;
/** A plugin the form offers: its checked declaration, and what the form shows of it. */
export type OfferedPlugin = Readonly<{
  group: PluginGroup;
  name: string;
  distribution: string;
  version: string | null;
  declaration: PluginDeclaration;
  label: DeclaredText;
  description: DeclaredText;
  /** A noise model's. */
  calibration?: PluginCalibration;
  /** A metric's, by name. */
  outputs?: Readonly<Record<string, DeclaredOutput>>;
  /** The electrode counts it may be used with (its capabilities, within 8 to 64). */
  electrodes: Readonly<{ minimum: number; maximum: number }>;
}>;
/** `loading` until `GET /api/extensions` answers; `failed` when the plugins could not be listed: the request failed,
 * its answer is no such document, or the evaluation interpreter could not be probed. */
export type OfferStatus = 'loading' | 'ready' | 'failed';
export type PluginOffer = Readonly<{ status: OfferStatus; noise: readonly OfferedPlugin[]; metrics: readonly OfferedPlugin[] }>;

const offerOf = (status: OfferStatus, noise: OfferedPlugin[] = [], metrics: OfferedPlugin[] = []): PluginOffer =>
  Object.freeze({ status, noise: Object.freeze(noise), metrics: Object.freeze(metrics) });
export const LOADING_OFFER = offerOf('loading');
export const FAILED_OFFER = offerOf('failed');

/** What a form field holds: a value, or a number field's text as typed. */
export type OptionInput = boolean | number | string;
export type PluginPick = Readonly<{ id: string; options: Readonly<Record<string, OptionInput>> }>;
export type PluginChoice = Readonly<{ noise: PluginPick | null; metrics: readonly PluginPick[] }>;
export const NO_PLUGINS: PluginChoice = Object.freeze({ noise: null, metrics: Object.freeze([]) });

/** The request members of a choice: none, a noise model, metrics, or both. */
export type PluginMembers = { noise_model?: PluginNoiseModel; extension_metrics?: PluginSelection[] };
/** Why a choice cannot be sent (`pluginRequest`): `unlisted` when the plugins could not be listed, `unavailable` when
 * they were and the plugin is not among them. */
export type PluginBlock = 'loading' | 'unlisted' | 'unavailable' | 'action' | 'conditions' | 'limit' | 'duplicate' | 'electrodes' | 'options';
export type PluginRequest =
  | { ok: true; members: PluginMembers }
  | { ok: false; reason: PluginBlock; group?: PluginGroup; id?: string; option?: string; code?: OptionReason };
/** What else the request holds: its action, the design's electrode count (null before a design), and whether a
 * conductivity scenario, robustness or a data prior is set. */
export type PluginContext = Readonly<{ action: string; electrodes: number | null; scenario: boolean; robustness: boolean; dataPrior: boolean }>;

type JsonObject = Record<string, unknown>;
const isObject = (value: unknown): value is JsonObject => typeof value === 'object' && value !== null && !Array.isArray(value);
const NAME = /^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$/;
const OPTION_NAME = /^[a-z][a-z0-9_]*$/;
/** A decimal number as a person types it; `''`, `0x10`, `Infinity` and partial text (`1e`, `-`) are none. */
const DECIMAL = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/;
const byId = <T extends { id: string }>(items: readonly T[]) => [...items].sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));

export const choosesPlugins = (choice: PluginChoice | null | undefined): boolean =>
  !!choice && (choice.noise !== null || choice.metrics.length > 0);

/**
 * The plugins `GET /api/extensions` offers to a coordinate evaluation (the module's "What is offered"), noise models
 * and metrics each by name; `FAILED_OFFER` for an answer that is no `eeglayoutlab-extensions/1` document.
 */
export function pluginOffer(document: unknown): PluginOffer {
  if (!isObject(document) || document.schema !== EXTENSIONS_SCHEMA || !Array.isArray(document.environments)) return FAILED_OFFER;
  // Under `serve --no-plugins`, or with another interface than this web app's checks, nothing is offered.
  if (document.plugins !== true || document.api_version !== PLUGIN_API_VERSION) return offerOf('ready');
  const environment = document.environments.find(item => isObject(item) && Array.isArray(item.roles) && item.roles.includes(EVALUATION_ROLE));
  if (!isObject(environment)) return offerOf('ready');
  // An interpreter that could not be listed (timeout, probe_failed, changed_during_probe) lists nothing yet.
  if (environment.error || !Array.isArray(environment.plugins)) return FAILED_OFFER;
  const entries = environment.plugins.filter(isObject);
  const listed = new Map<string, number>();
  for (const item of entries) listed.set(`${String(item.group)}:${String(item.name)}`, (listed.get(`${String(item.group)}:${String(item.name)}`) ?? 0) + 1);
  const found: Record<PluginGroup, OfferedPlugin[]> = { [NOISE_GROUP]: [], [METRIC_GROUP]: [] };
  for (const item of entries) {
    const group = item.group;
    if ((group !== NOISE_GROUP && group !== METRIC_GROUP) || item.builtin !== false || item.status !== 'ready') continue;
    // Two entries of one name are both refused by the service; neither is offered.
    if (listed.get(`${group}:${String(item.name)}`) !== 1) continue;
    const checked = checkDeclaration(group, item.name, item.declaration);
    if (!checked.ok) continue;
    const declaration = checked.declaration, document = declaration.document;
    const capabilities = document.capabilities as { actions?: readonly string[]; heads?: readonly string[]; electrodes?: { minimum: number; maximum: number } };
    if (!capabilities.actions?.includes('evaluate') || !capabilities.heads?.includes('ernie') || !capabilities.electrodes) continue;
    found[group].push(Object.freeze({
      group, name: declaration.name,
      distribution: typeof item.distribution === 'string' ? item.distribution : '',
      version: typeof item.version === 'string' ? item.version : null,
      declaration, label: document.label as DeclaredText, description: document.description as DeclaredText,
      ...(group === NOISE_GROUP ? { calibration: document.calibration as PluginCalibration } : { outputs: document.outputs as Record<string, DeclaredOutput> }),
      electrodes: Object.freeze({ minimum: capabilities.electrodes.minimum, maximum: capabilities.electrodes.maximum }),
    }));
  }
  const byName = (items: OfferedPlugin[]) => items.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  return offerOf('ready', byName(found[NOISE_GROUP]), byName(found[METRIC_GROUP]));
}

/** The offered plugin `id` of `group`, if any. */
export function offeredPlugin(offer: PluginOffer, group: PluginGroup, id: string): OfferedPlugin | undefined {
  return (group === NOISE_GROUP ? offer.noise : offer.metrics).find(plugin => plugin.name === id);
}

/** Whether a design of `electrodes` electrodes may use the plugin; any may before a design is loaded (null). */
export function fitsElectrodes(plugin: OfferedPlugin, electrodes: number | null | undefined): boolean {
  return electrodes === null || electrodes === undefined || (electrodes >= plugin.electrodes.minimum && electrodes <= plugin.electrodes.maximum);
}

/** An option's value from what the form holds: its default when nothing is given, a number field's text as the
 * number it writes, other text as it is (which the check then refuses). */
export function optionValue(spec: OptionSpec, input: OptionInput | undefined): unknown {
  if (input === undefined) return spec.default;
  if ((spec.type === 'number' || spec.type === 'integer') && typeof input === 'string') {
    const text = input.trim();
    return DECIMAL.test(text) ? Number(text) : input;
  }
  return input;
}

/** What the form holds of one option, checked by slice 2's check. */
export function optionCheck(spec: OptionSpec, input: OptionInput | undefined): OptionValueResult {
  return checkOptionValue(spec, optionValue(spec, input));
}

/** A number field's step: 1 for an integer, 10^-d for `x-decimals` d, else any. */
export function optionStep(spec: OptionSpec): string {
  if (spec.type === 'integer') return '1';
  return spec.decimals === undefined ? 'any' : String(Number(`1e-${spec.decimals}`));
}

/** The text a number field accepts as typed (`DECIMAL`, or digits for an integer), for a text field's `pattern`. */
const NUMBER_PATTERN = { integer: '[+\\-]?[0-9]+', number: '[+\\-]?(?:[0-9]+\\.?[0-9]*|\\.[0-9]+)(?:[eE][+\\-]?[0-9]+)?' };

/**
 * The input a number option is typed into. A value that may be negative (no minimum, or one below 0) goes in a text
 * field with a pattern: the keypads of `inputMode` numeric and decimal (iOS) have no minus sign. Otherwise a number
 * field: `numeric` for an integer, `decimal` for a number, as the project's other number fields.
 */
export function optionField(spec: OptionSpec): { type: 'number' | 'text'; inputMode?: 'numeric' | 'decimal'; pattern?: string } {
  const integer = spec.type === 'integer';
  if (spec.minimum === undefined || spec.minimum < 0) return { type: 'text', pattern: integer ? NUMBER_PATTERN.integer : NUMBER_PATTERN.number };
  return { type: 'number', inputMode: integer ? 'numeric' : 'decimal' };
}

/** The canonical options of a pick under the plugin's declaration, or the refusal of the first option refused. */
export function canonicalPick(plugin: OfferedPlugin, pick: PluginPick): CanonicalOptionsResult {
  const given: JsonObject = {};
  for (const [name, input] of Object.entries(pick.options)) {
    const spec = plugin.declaration.options.find(item => item.name === name);
    given[name] = spec ? optionValue(spec, input) : input;
  }
  return canonicalOptions(plugin.declaration, given);
}

/** The request members of `choice`, or why it cannot be sent (the module's "What is sent"). */
export function pluginRequest(choice: PluginChoice, offer: PluginOffer, context: PluginContext): PluginRequest {
  if (!choosesPlugins(choice)) return { ok: true, members: {} };
  if (context.action !== 'evaluate') return { ok: false, reason: 'action' };
  if (context.scenario || context.robustness || context.dataPrior) return { ok: false, reason: 'conditions' };
  if (choice.metrics.length > PLUGIN_METRICS_LIMIT) return { ok: false, reason: 'limit' };
  const ids = choice.metrics.map(pick => pick.id);
  const twice = ids.find((id, index) => ids.indexOf(id) !== index);
  if (twice !== undefined) return { ok: false, reason: 'duplicate', group: METRIC_GROUP, id: twice };
  const members: PluginMembers = {};
  const chosen: [PluginGroup, PluginPick][] = [
    ...(choice.noise ? [[NOISE_GROUP, choice.noise] as [PluginGroup, PluginPick]] : []),
    ...byId(choice.metrics).map(pick => [METRIC_GROUP, pick] as [PluginGroup, PluginPick]),
  ];
  const metrics: PluginSelection[] = [];
  for (const [group, pick] of chosen) {
    const plugin = offeredPlugin(offer, group, pick.id);
    if (!plugin) return { ok: false, reason: offer.status === 'loading' ? 'loading' : offer.status === 'failed' ? 'unlisted' : 'unavailable', group, id: pick.id };
    if (!fitsElectrodes(plugin, context.electrodes)) return { ok: false, reason: 'electrodes', group, id: pick.id };
    const canonical = canonicalPick(plugin, pick);
    if (!canonical.ok) return { ok: false, reason: 'options', group, id: pick.id, option: canonical.at, code: canonical.code };
    if (group === NOISE_GROUP) members.noise_model = { kind: 'plugin', id: pick.id, options: { ...canonical.options } };
    else metrics.push({ id: pick.id, options: { ...canonical.options } });
  }
  if (metrics.length) members.extension_metrics = metrics;
  return { ok: true, members };
}

/** A number option's range (numbers only; its unit is the plugin's text, shown apart) and its integer or decimals
 * rule (a sentence of the catalogs); each empty when the option has none. */
export function optionRangeHint(spec: OptionSpec): { range: string; rule: string } {
  const range = spec.minimum !== undefined && spec.maximum !== undefined ? `${spec.minimum}–${spec.maximum}`
    : spec.minimum !== undefined ? `≥ ${spec.minimum}` : spec.maximum !== undefined ? `≤ ${spec.maximum}` : '';
  const rule = spec.type === 'integer' ? '须为整数' : spec.decimals !== undefined ? `最多${spec.decimals}位小数` : '';
  return { range, rule };
}

/** Why an option's value is refused (slice 2's reasons), as a sentence of the catalogs. */
export function optionProblem(spec: OptionSpec | undefined, code: OptionReason): string {
  switch (code) {
    case 'minimum': return `不能小于${spec?.minimum}`;
    case 'maximum': return `不能大于${spec?.maximum}`;
    case 'decimals': return `最多${spec?.decimals}位小数`;
    case 'not_integer': return '须为整数';
    case 'unsafe_integer': return '超出可精确表示的整数范围';
    case 'enum': return '须为列出的值之一';
    case 'unknown': return '此选项已不在插件当前的声明中；请在插件选项中移除它';
    default: return '请输入数字';
  }
}

/** Why the plugin list cannot be used: it is being read, or it could not be read (`failed`). */
export const PLUGINS_READING = '正在读取计算解释器中的插件…';
export const PLUGINS_UNLISTED = '无法读取计算解释器中的插件列表（服务未答复，或计算解释器无法探查）；所选插件仍然保留，重新读取成功后才能评价。';
/** Why no plugin may be added while another condition is set, and the reverse (the service refuses both together). */
export const PLUGINS_EXCLUDED_NOTE = '插件只用于名义电导率下、不带稳健性评价和数据先验的坐标评价；要选择插件，请先取消电导率情景、稳健性评价和数据先验。';
export const PLUGINS_CHOSEN_NOTE = '已选择插件：插件不与电导率情景、稳健性评价或数据先验同时使用；要设置这些条件，请先取消插件噪声模型和插件指标。';
/** Why a data prior that finished loading after a plugin was chosen is not set. */
export const PRIOR_REFUSED_PLUGINS = '数据先验未载入：读取文件期间已选择了插件，插件不与数据先验同时使用。要使用数据先验，请先取消插件噪声模型和插件指标，再重新选择文件。';
/** Why a conductivity scenario or robustness is not set while a plugin is chosen. */
export const CONDITION_REFUSED_PLUGINS = '未设置该条件：已选择插件，插件不与电导率情景、稳健性评价或数据先验同时使用；请先取消插件噪声模型和插件指标。';

/** A plugin's label in `locale`, else its name: its own text, isolated for a sentence of the host's. */
function namedPlugin(plugin: OfferedPlugin | undefined, id: string, locale: Locale): string {
  return isolateText((plugin && declaredText(plugin.label, locale)) || id);
}

/**
 * Why the chosen plugins keep the evaluation from running, as a sentence of the catalogs (shown at the run button);
 * empty when they do not. A plugin is named by its name, which is ASCII and no translation key, and an option by its
 * declared label in `locale` (else its name), isolated (`isolateText`) so that no translation touches it.
 */
export function pluginBlockMessage(request: PluginRequest, offer: PluginOffer, locale: Locale = 'zh-CN'): string {
  if (request.ok) return '';
  const group = request.group ?? METRIC_GROUP, plugin = request.id ? offeredPlugin(offer, group, request.id) : undefined;
  switch (request.reason) {
    case 'loading': return '正在读取计算解释器中的插件，读取完成后才能评价。';
    case 'unlisted': return '无法读取计算解释器中的插件列表；请重新读取插件列表后再评价。';
    case 'unavailable': return `所选插件 ${request.id} 在计算解释器中不可用；取消该插件后才能评价。`;
    case 'action': return '网格偏移不使用插件；请先取消插件噪声模型和插件指标。';
    case 'conditions': return '插件不与电导率情景、稳健性评价或数据先验同时使用；请取消其中一方后再评价。';
    case 'limit': return `每次评价最多选择${PLUGIN_METRICS_LIMIT}个插件指标。`;
    case 'duplicate': return `插件指标 ${request.id} 被选择了两次。`;
    case 'electrodes': return plugin
      ? `插件 ${request.id} 只用于${plugin.electrodes.minimum}–${plugin.electrodes.maximum}个电极的布局。`
      : `所选插件 ${request.id} 在计算解释器中不可用；取消该插件后才能评价。`;
    case 'options': {
      const spec = plugin?.declaration.options.find(item => item.name === request.option);
      const option = isolateText((spec && declaredText(spec.label, locale)) || request.option || '');
      return `插件 ${request.id} 的选项 ${option} 无效：${optionProblem(spec, request.code ?? 'type')}`;
    }
  }
}

/**
 * The noise select's text of an offered plugin: its label (the plugin's text, isolated), then, in the host's words,
 * its name (so two plugins of one label are told apart), and that it changes the localization scores only, also the
 * noise power under `changes_power`, or for which electrode counts it is when the design is outside them.
 */
export function pluginNoiseOption(plugin: OfferedPlugin, electrodes: number | null | undefined, locale: Locale): string {
  const label = namedPlugin(plugin, plugin.name, locale);
  return translateText(!fitsElectrodes(plugin, electrodes)
    ? `${label}（插件 ${plugin.name}；只用于${plugin.electrodes.minimum}–${plugin.electrodes.maximum}个电极）`
    : plugin.calibration === 'changes_power' ? `${label}（插件 ${plugin.name}；仅定位，改变噪声功率）` : `${label}（插件 ${plugin.name}；仅定位）`, locale);
}

/** The noise select's text of a chosen plugin that is not offered: its name, and why it is not. */
export function missingNoiseOption(id: string, offer: PluginOffer, locale: Locale): string {
  return translateText(`${id}${offer.status === 'loading' ? '（插件；正在读取插件列表）' : offer.status === 'failed' ? '（插件；无法读取插件列表）' : '（插件；当前不可用）'}`, locale);
}

/** The options of `pick` that its plugin's declaration no longer has (a plugin upgraded since the draft), by name. */
export function staleOptions(plugin: OfferedPlugin, pick: PluginPick): string[] {
  return Object.keys(pick.options).filter(name => !plugin.declaration.options.some(spec => spec.name === name)).sort();
}

// --- How the form changes -------------------------------------------------------------------------------------------

/** A change of the condition form: the members it writes, or why it writes none (a sentence of the catalogs; empty for
 * a value that is no choice, which says nothing). */
export type FormChange = { ok: true; patch: Partial<ConditionValues> } | { ok: false; reason: string };
/** What a change reads besides the form's values: the presets the select offers, the plugins offered and the design's
 * electrode count (null before a design). */
export type FormContext = Readonly<{ presets: readonly string[]; offer: PluginOffer; electrodes: number | null }>;

const accepted = (patch: Partial<ConditionValues>): FormChange => ({ ok: true, patch });
const refused = (reason: string): FormChange => ({ ok: false, reason });
const chosenOf = (values: ConditionValues): PluginChoice => values.plugins ?? NO_PLUGINS;
/** A conductivity scenario, robustness or a data prior is set: no plugin may be added. */
const otherConditionSet = (values: ConditionValues) => !!values.scenarioId || !!values.robustness || !!values.dataPrior;

/**
 * The noise select's change to `value`: a preset's id sets it and clears a noise plugin; `plugin:<name>` chooses that
 * plugin with its defaults, unless it is not offered, another condition excludes it, or the design is outside its
 * electrode bounds.
 */
export function chooseNoise(values: ConditionValues, value: string, { presets, offer, electrodes }: FormContext): FormChange {
  const plugins = chosenOf(values);
  if (presets.includes(value)) return accepted({ noiseModelId: value, ...(plugins.noise ? { plugins: { ...plugins, noise: null } } : {}) });
  if (!value.startsWith(PLUGIN_NOISE_PREFIX)) return refused('');
  const id = value.slice(PLUGIN_NOISE_PREFIX.length);
  if (plugins.noise?.id === id) return accepted({});
  const plugin = offeredPlugin(offer, NOISE_GROUP, id);
  if (!plugin) return refused('所选噪声插件在计算解释器中不可用（未安装、未启用或未通过检查）；请选择其他噪声模型。');
  if (otherConditionSet(values)) return refused(PLUGINS_EXCLUDED_NOTE);
  if (!fitsElectrodes(plugin, electrodes)) return refused(`插件 ${id} 只用于${plugin.electrodes.minimum}–${plugin.electrodes.maximum}个电极的布局。`);
  return accepted({ plugins: { ...plugins, noise: { id, options: {} } } });
}

/**
 * A metric plugin's checkbox set to `checked`: unticking always takes it away (an unavailable one too); ticking adds it
 * with its defaults, unless it is not offered, another condition excludes it, `PLUGIN_METRICS_LIMIT` are chosen, or the
 * design is outside its electrode bounds.
 */
export function chooseMetric(values: ConditionValues, id: string, checked: boolean, { offer, electrodes }: FormContext): FormChange {
  const plugins = chosenOf(values), chosen = plugins.metrics.some(pick => pick.id === id);
  if (!checked) return accepted(chosen ? { plugins: { ...plugins, metrics: plugins.metrics.filter(pick => pick.id !== id) } } : {});
  if (chosen) return accepted({});
  const plugin = offeredPlugin(offer, METRIC_GROUP, id);
  if (!plugin) return refused('此插件指标在计算解释器中不可用；取消勾选后才能评价。');
  if (otherConditionSet(values)) return refused(PLUGINS_EXCLUDED_NOTE);
  if (plugins.metrics.length >= PLUGIN_METRICS_LIMIT) return refused(`每次评价最多选择${PLUGIN_METRICS_LIMIT}个插件指标。`);
  if (!fitsElectrodes(plugin, electrodes)) return refused(`插件 ${id} 只用于${plugin.electrodes.minimum}–${plugin.electrodes.maximum}个电极的布局。`);
  return accepted({ plugins: { ...plugins, metrics: [...plugins.metrics, { id, options: {} }] } });
}

/** One option of a chosen plugin set to what its field holds (a number field's text as typed); nothing for a plugin
 * that is not chosen. */
export function editPluginOption(values: ConditionValues, group: PluginGroup, id: string, option: string, input: OptionInput): FormChange {
  const plugins = chosenOf(values);
  const edit = (pick: PluginPick): PluginPick => ({ id: pick.id, options: { ...pick.options, [option]: input } });
  if (group === NOISE_GROUP) return plugins.noise?.id === id ? accepted({ plugins: { ...plugins, noise: edit(plugins.noise) } }) : refused('');
  if (!plugins.metrics.some(pick => pick.id === id)) return refused('');
  return accepted({ plugins: { ...plugins, metrics: plugins.metrics.map(pick => (pick.id === id ? edit(pick) : pick)) } });
}

/** A chosen plugin without the options its declaration no longer has (`staleOptions`), the others as they are. */
export function dropStaleOptions(values: ConditionValues, group: PluginGroup, id: string, offer: PluginOffer): FormChange {
  const plugins = chosenOf(values), plugin = offeredPlugin(offer, group, id);
  if (!plugin) return refused('');
  const keep = (pick: PluginPick): PluginPick => {
    const stale = staleOptions(plugin, pick);
    return { id: pick.id, options: Object.fromEntries(Object.entries(pick.options).filter(([name]) => !stale.includes(name))) };
  };
  if (group === NOISE_GROUP) return plugins.noise?.id === id ? accepted({ plugins: { ...plugins, noise: keep(plugins.noise) } }) : refused('');
  if (!plugins.metrics.some(pick => pick.id === id)) return refused('');
  return accepted({ plugins: { ...plugins, metrics: plugins.metrics.map(pick => (pick.id === id ? keep(pick) : pick)) } });
}

/**
 * A conductivity scenario, robustness or a data prior (with its source) set to `patch`. While a plugin is chosen, one
 * is never added (a data prior whose file finished loading after a plugin was chosen included); taking one away is
 * always accepted.
 */
export function setOtherCondition(values: ConditionValues, patch: Pick<Partial<ConditionValues>, 'scenarioId' | 'robustness' | 'dataPrior' | 'dataPriorSource'>): FormChange {
  if (choosesPlugins(values.plugins)) {
    if ('dataPrior' in patch && patch.dataPrior) return refused(PRIOR_REFUSED_PLUGINS);
    if (patch.scenarioId || patch.robustness) return refused(CONDITION_REFUSED_PLUGINS);
  }
  return accepted(patch);
}

/** An object's members by name in code-unit order (a canonical request's order of options). */
function sortedOptions(options: Readonly<Record<string, OptionInput>>): Record<string, OptionInput> {
  return Object.fromEntries(Object.keys(options).sort().map(name => [name, options[name]]));
}

/**
 * What a choice asks for, as text that is equal for equal requests: the request members, each plugin's options
 * canonical when it is offered and they check, else as the form holds them, by name. A job's choice read from its
 * canonical request (`pluginChoiceOfRequest`) gives the text of the form that chose it, offered or not. Empty without
 * a plugin.
 */
export function pluginIdentity(choice: PluginChoice, offer: PluginOffer): string {
  if (!choosesPlugins(choice)) return '';
  const options = (group: PluginGroup, pick: PluginPick) => {
    const plugin = offeredPlugin(offer, group, pick.id);
    const canonical = plugin && canonicalPick(plugin, pick);
    return canonical?.ok ? canonical.options : sortedOptions(pick.options);
  };
  return JSON.stringify({
    ...(choice.noise ? { noise_model: { kind: 'plugin', id: choice.noise.id, options: options(NOISE_GROUP, choice.noise) } } : {}),
    ...(choice.metrics.length ? { extension_metrics: byId(choice.metrics).map(pick => ({ id: pick.id, options: options(METRIC_GROUP, pick) })) } : {}),
  });
}

/** A pick as it was stored or sent: a plugin name and an object of at most 16 plain values; null otherwise. */
function readPick(value: unknown): PluginPick | null {
  if (!isObject(value) || typeof value.id !== 'string' || value.id.length > 64 || !NAME.test(value.id) || !isObject(value.options)) return null;
  const entries = Object.entries(value.options);
  if (entries.length > 16) return null;
  for (const [name, option] of entries) {
    if (!OPTION_NAME.test(name) || name.length > 64) return null;
    if (!(typeof option === 'boolean' || (typeof option === 'number' && Number.isFinite(option)) || (typeof option === 'string' && option.length <= 64))) return null;
  }
  return Object.freeze({ id: value.id, options: Object.freeze(Object.fromEntries(entries) as Record<string, OptionInput>) });
}

/** A choice kept in a coordinate draft (`{noise, metrics}`), or null when it cannot be read. */
export function readPluginChoice(value: unknown): PluginChoice | null {
  if (!isObject(value) || !Array.isArray(value.metrics) || value.metrics.length > PLUGIN_METRICS_LIMIT) return null;
  const noise = value.noise === null ? null : readPick(value.noise);
  if (value.noise !== null && !noise) return null;
  const metrics = value.metrics.map(readPick);
  if (metrics.some(pick => pick === null) || new Set(metrics.map(pick => pick!.id)).size !== metrics.length) return null;
  return Object.freeze({ noise, metrics: Object.freeze(metrics as PluginPick[]) });
}

/** The choice of a request that selects plugins (a running job's), or null when its members cannot be read as one. */
export function pluginChoiceOfRequest(request: unknown): PluginChoice | null {
  if (!isObject(request)) return null;
  const noise = isPluginNoiseModel(request.noise_model) ? readPick(request.noise_model) : null;
  if (isPluginNoiseModel(request.noise_model) && !noise) return null;
  const listed = request.extension_metrics;
  if (listed !== undefined && listed !== null && !Array.isArray(listed)) return null;
  return readPluginChoice({ noise, metrics: listed ?? [] });
}

/**
 * The plugins a `design-evaluation/3` result describes, as the library's record of it has them
 * (`jobs/reception_records.py`; contracts/api-formats.md, "Library record"): the noise plugin as its
 * `evaluation_condition`, each plugin's label, `identity_sha256`, options (their declared labels, units and enum labels
 * with the request's values) and calibration or outputs, and the metric values. Null for any other result.
 */
export function resultExtensionRecord(result: unknown): ExtensionRecord | null {
  if (!isObject(result) || result.schema !== 'design-evaluation/3' || !isObject(result.request) || !isObject(result.provenance)) return null;
  const request = result.request, stored = result.provenance.extensions;
  if (!isObject(stored)) return null;
  const given: Record<string, unknown> = {};
  if (isPluginNoiseModel(request.noise_model)) given[extensionKey(NOISE_GROUP, (request.noise_model as PluginNoiseModel).id)] = (request.noise_model as PluginNoiseModel).options;
  if (Array.isArray(request.extension_metrics))
    for (const item of request.extension_metrics) if (isObject(item) && typeof item.id === 'string') given[extensionKey(METRIC_GROUP, item.id)] = item.options;
  const extensions: Record<string, ExtensionSummary> = {};
  for (const [key, item] of Object.entries(stored)) {
    if (!isObject(item) || !isObject(item.declaration) || typeof item.identity_sha256 !== 'string') continue;
    const declaration = item.declaration, values = isObject(given[key]) ? given[key] as JsonObject : {};
    const properties = isObject(declaration.option_schema) && isObject(declaration.option_schema.properties) ? declaration.option_schema.properties : {};
    const options: Record<string, DeclaredOption> = {};
    for (const [name, spec] of Object.entries(properties)) {
      if (!isObject(spec) || !Object.hasOwn(values, name)) continue;
      options[name] = { label: spec['x-label'] as DeclaredText, ...(typeof spec['x-unit'] === 'string' ? { unit: spec['x-unit'] } : {}),
        ...(isObject(spec['x-enum-labels']) ? { enum_labels: spec['x-enum-labels'] as Record<string, DeclaredText> } : {}), value: values[name] as OptionInput };
    }
    extensions[key] = { label: declaration.label as DeclaredText, identity_sha256: item.identity_sha256, options,
      ...(key.startsWith(`${NOISE_GROUP}:`) ? { calibration: declaration.calibration as PluginCalibration } : { outputs: declaration.outputs as Record<string, DeclaredOutput> }) };
  }
  return {
    ...(isPluginNoiseModel(request.noise_model) ? { evaluation_condition: { noise_model: request.noise_model } } : {}),
    extensions,
    ...(isObject(result.extension_metrics) ? { extension_metrics: result.extension_metrics as ExtensionRecord['extension_metrics'] } : {}),
  };
}
