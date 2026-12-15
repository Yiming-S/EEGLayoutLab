/**
 * Records of requests that select a plugin (plan 0006, slice 6; contracts/api-formats.md, "Plugin records"), read with
 * no plugin installed. A saved coordinate evaluation of `design-evaluation/3` names its noise plugin in its
 * `evaluation_condition`, as a built-in model is named, and its library record ends with `extensions` (each plugin's
 * declared label, `identity_sha256`, its options' labels and units, and a noise model's calibration or a metric's
 * outputs, from the stored declarations) and `extension_metrics` (the metric plugins' values). Everything here is read
 * from those members: no plugin, discovery or service is asked, so the showcase renders such a record as the local app
 * does.
 *
 * Nothing selects a plugin yet: `normalizeNoiseModel` and the request schemas still refuse one (slices 7 and 8).
 */
import { isPluginNoiseModel, noiseModelId, noiseModelLabel } from '../contracts/scientific-options.mjs';
import { isolateText, translateText, type Locale } from './i18n/core.ts';

export const NOISE_GROUP = 'noise_models';
export const METRIC_GROUP = 'metrics';
export type PluginCalibration = 'marginal' | 'contrast_power' | 'changes_power';
export type MetricDirection = 'max' | 'min' | 'none';
/** A declared text: `en` always, `zh-CN` when the plugin gives one. */
export type DeclaredText = { en: string; 'zh-CN'?: string };
export type DeclaredOutput = { label: DeclaredText; unit: string; direction: MetricDirection };
/** A declared option: its `x-label`, `x-unit` and `x-enum-labels`, and the value the record's request gave it. */
export type DeclaredOption = {
  label: DeclaredText;
  unit?: string;
  enum_labels?: Record<string, DeclaredText>;
  value: boolean | number | string;
};
/** A plugin of a record, as the library summarizes its stored declaration; `options` in the declaration's order. */
export type ExtensionSummary = {
  label: DeclaredText;
  identity_sha256: string;
  options?: Record<string, DeclaredOption>;
  calibration?: PluginCalibration;
  outputs?: Record<string, DeclaredOutput>;
};
export type PluginNoiseModel = { kind: 'plugin'; id: string; options: Record<string, boolean | number | string> };
export type PluginSelection = { id: string; options: Record<string, boolean | number | string> };
/** `{<metric id>: {<output>: value}}`; a value the plugin could not give is null. */
export type ExtensionMetrics = Record<string, Record<string, number | null>>;

/** The members of a saved record these readers use. */
export type ExtensionRecord = {
  evaluation_condition?: { noise_model?: unknown };
  extensions?: Record<string, ExtensionSummary>;
  extension_metrics?: ExtensionMetrics;
};

export const extensionKey = (group: string, name: string) => `${group}:${name}`;

/** A declared text in `locale`: its own, else the English the declaration requires. Plugin text is data, never a
 * translation key. */
export function declaredText(text: DeclaredText | undefined, locale: Locale): string {
  return text?.[locale] ?? text?.en ?? '';
}

/** The record's noise plugin and its summary, or undefined for a built-in model. */
export function pluginNoise(record: ExtensionRecord): { model: PluginNoiseModel; summary?: ExtensionSummary } | undefined {
  const model = record.evaluation_condition?.noise_model;
  if (!isPluginNoiseModel(model)) return undefined;
  const plugin = model as PluginNoiseModel;
  return { model: plugin, summary: record.extensions?.[extensionKey(NOISE_GROUP, plugin.id)] };
}

/** The `identity_sha256` of the record's noise plugin; null for a built-in model or a summary without one. */
export function pluginNoiseIdentity(record: ExtensionRecord): string | null {
  const identity = pluginNoise(record)?.summary?.identity_sha256;
  return typeof identity === 'string' ? identity : null;
}

/** An option's value as a form shows it: an enum's declared label, yes or no, a number with its declared unit. The
 * plugin's text (an enum label or value, a unit) is isolated (`isolateText`); yes and no are the host's. */
function optionValueText(option: DeclaredOption | undefined, value: unknown, locale: Locale): string {
  // Not catalog entries: a one-character source would be replaced inside every untranslated text.
  if (typeof value === 'boolean') return locale === 'en' ? (value ? 'yes' : 'no') : (value ? '是' : '否');
  if (typeof value === 'string') return isolateText(declaredText(option?.enum_labels?.[value], locale) || value);
  return option?.unit ? `${String(value)} ${isolateText(option.unit)}` : String(value);
}

/**
 * A plugin noise model's label in `locale`, from its declaration as the record keeps it: the declared label, then each
 * option in the declared order by its declared label, with its value and unit, then its scope, localization only, and
 * a declared change of noise power (so `10 mm` and `30 mm` are two labels). Without a declared label (no summary), the
 * label of `noiseModelLabel`, by the id and the canonical options. Plugin text is data: the page's language when the
 * plugin gave it, else English, each piece isolated (`isolateText`), so only the host's words (the `（插件；…仅定位）`
 * frame, yes and no) are translated, here and wherever the label is translated again (titles, condition rows,
 * comparison notes), and the plugin's text stays as it wrote it.
 */
export function pluginNoiseLabel(model: PluginNoiseModel, summary: ExtensionSummary | undefined, locale: Locale): string {
  const name = declaredText(summary?.label, locale);
  if (!name) return translateText(noiseModelLabel(model, summary?.calibration), locale);
  const given: Record<string, unknown> = model.options && typeof model.options === 'object' ? model.options : {};
  const declared = summary?.options ?? {};
  const names = [...Object.keys(declared).filter(option => Object.hasOwn(given, option)),
    ...Object.keys(given).filter(option => !Object.hasOwn(declared, option))];
  const options = names.map(option =>
    `${isolateText(declaredText(declared[option]?.label, locale) || option)} ${optionValueText(declared[option], given[option], locale)}`,
  ).join(locale === 'en' ? ', ' : '，');
  const scope = summary?.calibration === 'changes_power' ? '仅定位，改变噪声功率' : '仅定位';
  return translateText(`${isolateText(name)}（插件；${options ? `${options}；` : ''}${scope}）`, locale);
}

/** The label of the record's noise plugin in `locale`; undefined for a built-in model. */
export function recordPluginNoiseLabel(record: ExtensionRecord, locale: Locale): string | undefined {
  const noise = pluginNoise(record);
  return noise && pluginNoiseLabel(noise.model, noise.summary, locale);
}

/**
 * Whether two records' noise models are one model (plan 0006, P13), compared as models and never by label: a plugin's
 * by its id and canonical options (`noiseModelId`) and the `identity_sha256` of its code. Null when neither is a
 * plugin's, for the built-in comparison to decide.
 */
export function samePluginNoise(a: ExtensionRecord, b: ExtensionRecord): boolean | null {
  const noiseA = a.evaluation_condition?.noise_model, noiseB = b.evaluation_condition?.noise_model;
  const pluginA = isPluginNoiseModel(noiseA), pluginB = isPluginNoiseModel(noiseB);
  if (!pluginA && !pluginB) return null;
  return pluginA && pluginB && noiseModelId(noiseA) === noiseModelId(noiseB) && pluginNoiseIdentity(a) === pluginNoiseIdentity(b);
}

/** How many metric plugins the record ran (its `extensions` members of the group `metrics`). */
export function pluginMetricCount(record: ExtensionRecord): number {
  return Object.keys(record.extensions ?? {}).filter(key => key.startsWith(`${METRIC_GROUP}:`)).length;
}

/** The condition label of a record's metric plugins, `+ 2 个插件指标`; empty without one. */
export function pluginMetricsLabel(record: ExtensionRecord): string {
  const count = pluginMetricCount(record);
  return count === 0 ? '' : count === 1 ? '+ 1 个插件指标' : `+ ${count} 个插件指标`;
}

/**
 * What tells apart two records of one condition that ran other plugins: each plugin's key, `identity_sha256` and
 * option values, as the library keeps them. Null for a record without plugins, so every other record keeps its
 * condition.
 */
export function pluginConditionKey(record: ExtensionRecord): unknown {
  if (!hasExtensions(record)) return null;
  return Object.entries(record.extensions ?? {}).map(([key, summary]) => [key, summary?.identity_sha256 ?? null,
    Object.entries(summary?.options ?? {}).map(([name, option]) => [name, option?.value ?? null])]);
}

export type ExtensionMetricRow = {
  /** `<metric id>/<output>`: the same row in every record. */
  key: string;
  metric: string;
  output: string;
  /** `<metric label> · <output label>`, in the page's language. */
  label: string;
  unit: string;
  direction: MetricDirection;
  value: number | null;
};

/** One row per output of each metric plugin of the record, metrics in id order and outputs in name order, as stored. */
export function extensionMetricRows(record: ExtensionRecord, locale: Locale): ExtensionMetricRow[] {
  const rows: ExtensionMetricRow[] = [];
  for (const [metric, values] of Object.entries(record.extension_metrics ?? {})) {
    const summary = record.extensions?.[extensionKey(METRIC_GROUP, metric)];
    for (const [output, value] of Object.entries(values ?? {})) {
      const declared = summary?.outputs?.[output];
      rows.push({
        key: `${metric}/${output}`, metric, output,
        label: `${declaredText(summary?.label, locale) || metric} · ${declaredText(declared?.label, locale) || output}`,
        unit: declared?.unit ?? '', direction: declared?.direction ?? 'none',
        value: typeof value === 'number' && Number.isFinite(value) ? value : null,
      });
    }
  }
  return rows;
}

/** The rows of several records, each once, in the order first met: a comparison shows them side by side. */
export function extensionMetricUnion(records: ExtensionRecord[], locale: Locale): Omit<ExtensionMetricRow, 'value'>[] {
  const rows = new Map<string, Omit<ExtensionMetricRow, 'value'>>();
  for (const record of records)
    for (const { value: _value, ...row } of extensionMetricRows(record, locale)) if (!rows.has(row.key)) rows.set(row.key, row);
  return [...rows.values()];
}

/** A record's value of a row, or undefined when the record has no such output. */
export function extensionMetricValue(record: ExtensionRecord, key: string): number | null | undefined {
  const [metric, output] = [key.slice(0, key.lastIndexOf('/')), key.slice(key.lastIndexOf('/') + 1)];
  const values = record.extension_metrics?.[metric];
  if (!values || !Object.hasOwn(values, output)) return undefined;
  const value = values[output];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** A value with its declared unit; six significant digits at most, as the record keeps more. */
export function formatMetricValue(value: number | null | undefined, unit: string): string {
  if (value === null || value === undefined) return '—';
  const text = String(Number(value.toPrecision(6)));
  return unit ? `${text} ${unit}` : text;
}

/** A declared direction, as a sentence of the catalogs. */
export function directionLabel(direction: MetricDirection): string {
  return direction === 'max' ? '越大越好' : direction === 'min' ? '越小越好' : '不设方向';
}

/** A plugin code's part of a comparison group's label: the first 12 hexadecimal digits of its `identity_sha256`. */
export function pluginCodeLabel(identity: string): string {
  return `插件代码 ${identity.slice(0, 12)}`;
}

/** The record has a plugin's outputs or model (a `/3` record). */
export function hasExtensions(record: ExtensionRecord): boolean {
  return !!record.extensions && Object.keys(record.extensions).length > 0;
}

/** Python's `selects_plugin` (jobs/design_result.py): the request selects a plugin metric or noise model. */
export function selectsPlugin(request: unknown): boolean {
  if (!request || typeof request !== 'object' || Array.isArray(request)) return false;
  const value = request as { extension_metrics?: unknown; noise_model?: unknown };
  return value.extension_metrics !== undefined || isPluginNoiseModel(value.noise_model);
}

/** Why the coordinate page does not take a plugin's evaluation back as its own conditions. */
export const PLUGIN_RESTORE_UNAVAILABLE = '这项评价使用了插件，本页不能恢复它的评价条件；完成后请在结果库中查看。';
/** The localization-only disclosure of every plugin noise model. */
export const PLUGIN_NOISE_SCOPE = '插件噪声只改变定位分数；场重建与幅度保留率按独立噪声计算。';
/** The disclosure of the calibration `changes_power`. */
export const PLUGIN_NOISE_CHANGES_POWER = '此插件噪声改变了噪声功率：其定位分数与其他噪声模型的分数不在同一噪声功率下。';
