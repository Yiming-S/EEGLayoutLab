import { BUNDLE_SCHEMAS, isLegacyRecord, shownDataset, type SavedRecord } from './local-library.ts';
import { plainText, translateText, type Locale } from './i18n/core.ts';
import { FIELD_RESOLUTION, LOCALIZATION_RESOLUTION, scoreGap } from './score-resolution.ts';
import { localizedRecordTitle } from './i18n/records.ts';
import { parseAR } from './lab-workflow.ts';
import { validateCoordinateSource } from '../contracts/coordinate-source.mjs';
import { CONDUCTIVITY_SCENARIOS, ELECTRODE_COUNTS, NOISE_MODEL_PRESETS, conductivityScenarioLabel, noiseModelLabel, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import type { CoordinateSourceMetadata } from '../contracts/coordinate-source';
import { robustnessProtocol, type RobustnessBlock } from './design-robustness.ts';
export { robustnessProtocol };
import { inCatalogOrder, type DataPrior } from './local-compute.ts';
import { ERNIE_MNI_MAPPING } from './ernie-mni.ts';
import type { ConductivityScenarioId, DesignEvaluationBody, DesignEvaluationRequest, PerturbationRadius } from './api-types';
import { DEFAULT_SPACING_MM, isNondefaultSpacingMm, spacingField, type SpacingMm } from './spacing.ts';
import { FIELD_RETENTION_DEFINITION, FIELD_RETENTION_READING, FIELD_RETENTION_ESTIMATOR_NOTE } from './field-retention-copy.ts';
import { savedEvaluationSettings } from './pareto.ts';
import { PLUGIN_RESTORE_UNAVAILABLE, pluginNoiseIdentity, recordPluginNoiseLabel, samePluginNoise, selectsPlugin } from './extension-records.ts';
import { protocolName } from './ui-language.ts';
// The spacing rules the comparison and coordinate pages use (plan 0005 slice 9), with the rest of this module.
// The coordinate page's controller takes these from here, with the rest of its decision helpers (plan 0006, slice 6).
export { PLUGIN_RESTORE_UNAVAILABLE, selectsPlugin } from './extension-records.ts';
// The plugins the coordinate page's form offers and sends (plan 0006, slice 9), for its controller likewise.
import { PLUGIN_CONDITIONS_REFUSED, type PluginMembers } from './plugin-conditions.ts';
export {
  FAILED_OFFER, LOADING_OFFER, NO_PLUGINS, choosesPlugins, pluginChoiceOfRequest, pluginIdentity, pluginOffer, pluginRequest, readPluginChoice,
} from './plugin-conditions.ts';
// The coordinate-format plugins the coordinate page's import and exports offer (plan 0006, slice 10), likewise.
export { FAILED_FORMATS, LOADING_FORMATS, formatOffer } from './coordinate-plugins.ts';
export { DEFAULT_SPACING_FIELDS, fieldsForSpacing, layoutSpacingMm, meetsSpacing, requestSpacingMm, spacingFromFields, spacingLabel, spacingRefusal } from './spacing.ts';

export type NoiseModel = { kind: 'spatial'; rho: 0.5; length_mm: 10 | 20 | 40 } | { kind: 'brain_background'; fraction: 0.5 };

export type ElectrodeDesign = {
  schema: 'eeg-electrode-design/1';
  coordinate_system: 'ernie_native_mm';
  unit: 'mm';
  name: string;
  xyz_mm: [number, number, number][];
  region_indices: number[];
  electrode_names?: string[];
  source_metadata?: CoordinateSourceMetadata;
};
export type RecordCoordinates = {
  name: string;
  xyz_mm: [number, number, number][];
  region_indices: number[];
  electrode_names?: string[];
};
export type DecisionThresholds = {
  mode?: 'joint' | 'custom';
  field: number;
  sensitivity: number | null;
  localization: number | null;
  p90_mm: number | null;
};
export type DesignTrial = {
  index: number;
  actual_max_mm: number;
  actual_mean_mm: number;
  target_error_max_mm: number;
  unchanged_fraction: number;
  field_relative: number | null;
  fixed_estimator_field_relative: number | null;
  status: string;
  message?: string;
  /** One row per electrode of the design, 8 to 64 (plan 0005 slice 5): the bank points after this shift. */
  xyz_mm?: [number, number, number][];
  requested_xyz_mm?: [number, number, number][];
  candidate_bank_indices?: number[];
  region_indices?: number[];
  minimum_chord_distance_mm?: number;
};
export type DesignResult = {
  forward_mode: string;
  evaluated_xyz_mm: [number, number, number][];
  native_qa?: { head?: { head_package?: { head_id?: string }; head_xyz_mm?: number[][]; minimum_spacing_mm?: number } };
  nominal: {
    field_relative: number;
    field_absolute: number;
    reference_field_absolute: number;
    sensitivity_tail: number | null;
    median_mm: number;
    p90_mm: number;
    localization_relative: number | null;
    reference_median_mm: number;
    reference_p90_mm: number;
  };
  projection_max_mm: number;
  trials: DesignTrial[];
  /** Present only for requests with a robustness protocol: 'standard/1' for 64 points, 'standard/2' for 8 to 63. */
  robustness?: RobustnessBlock;
};
export type DesignJob = {
  id: string;
  /** Server FIFO position while queued; 1 means next to start. */
  queue_position?: number;
  status: string;
  message: string;
  progress: number;
  result: DesignResult | null;
  /** Mapped positions in the submitted electrode order, including geometry-only results when scoring is refused. */
  mapped_geometry?: { head_id: string; head_xyz_mm: number[][] };
  key?: string;
  cached?: boolean;
  /** Normalized request echoed by the queue; present on receipts and active jobs. */
  request?: { action?: string; design?: unknown; radius_mm?: number; seed?: number; noise_model?: unknown; conductivity_scenario?: string; head_id?: string; robustness?: string; data_prior?: unknown; min_spacing_mm?: unknown };
  annotation_id?: string;
  electrode_annotation?: SavedRecord['electrode_annotation'];
};
/**
 * Whether the coordinate page may take a running job back as its own evaluation: an evaluation or position-offset
 * test of Ernie. A job on another head (`head_id`, the nearest-heads panel of plan 0005 slice 13) is not the page's,
 * and restoring it would show it as an Ernie coordinate evaluation.
 */
export function restorableCoordinateRequest<R extends NonNullable<DesignJob['request']>>(request: R): request is R & { action: 'evaluate' | 'perturb' } {
  return (request.action === 'evaluate' || request.action === 'perturb') && (request.head_id === undefined || request.head_id === null);
}
const finite = (n: unknown): n is number =>
  typeof n === 'number' && Number.isFinite(n);
function hasNameControl(value: string) {
  for (let index = 0; index < value.length; index++) if (value.charCodeAt(index) < 32 || value.charCodeAt(index) === 127) return true;
  return false;
}
export function jointDecisionThresholds(field = 90): DecisionThresholds {
  field = parseAR(String(field));
  return { mode: 'joint', field, sensitivity: field, localization: field, p90_mm: null };
}
export function decisionThresholdMode(thresholds: DecisionThresholds) {
  return thresholds.mode ?? 'custom';
}
export function parseDecisionThresholds(
  q: URLSearchParams,
): DecisionThresholds {
  const value = (key: string, maximum: number) => {
    const text = q.get(key),
      n = text === null || text === '' ? NaN : Number(text);
    return Number.isFinite(n) && n >= 0 && n <= maximum ? n : null;
  };
  const parsedField = value('ar', 100);
  const field = parsedField !== null && parsedField >= 1 && Number.isInteger(parsedField) ? parsedField : 90;
  // Old links with independent limits remain custom. A plain overview/record
  // link carries the same three-metric requirement used on its source page.
  const custom = q.get('thresholdMode') === 'custom' ||
    (q.get('thresholdMode') !== 'joint' && ['sensitivity', 'localization', 'p90'].some((key) => q.has(key)));
  if (!custom) return jointDecisionThresholds(field);
  return {
    mode: 'custom',
    field,
    sensitivity: value('sensitivity', 100),
    localization: value('localization', 100),
    p90_mm: value('p90', 500),
  };
}
export function decisionHref(ids: string[], t: DecisionThresholds) {
  if (decisionThresholdMode(t) === 'joint') t = jointDecisionThresholds(t.field);
  const q = new URLSearchParams({ ar: String(t.field), thresholdMode: decisionThresholdMode(t) });
  ids.forEach((id, i) => {
    if (id) q.set(i ? 'b' : 'a', id);
  });
  for (const [key, value] of [
    ['sensitivity', t.sensitivity],
    ['localization', t.localization],
    ['p90', t.p90_mm],
  ] as const)
    if (value !== null) q.set(key, String(value));
  return '/decision?' + q;
}
/** Display the complete active requirement beside every decision result. */
export function decisionCriteriaSummary(thresholds: DecisionThresholds) {
  if (decisionThresholdMode(thresholds) === 'joint')
    return `三项统一参考线 τ = ${thresholds.field}%（场重建、幅度和定位效用对照标尺；全头64导记作100%刻度）。`;
  if (thresholds.sensitivity == null && thresholds.localization == null && thresholds.p90_mm == null)
    return `仅对照场重建保留率参考线 τ = ${thresholds.field}%。`;
  const rules = [`信号重建保留率 ≥ ${thresholds.field}%`];
  if (thresholds.sensitivity != null) rules.push(`幅度保留率（最差10%） ≥ ${thresholds.sensitivity}%`);
  if (thresholds.localization != null) rules.push(`相对定位评分 ≥ ${thresholds.localization}%`);
  if (thresholds.p90_mm != null) rules.push(`定位误差P90 ≤ ${thresholds.p90_mm} mm`);
  return `自定义参考条件：${rules.join('；')}。`;
}
export const pct = (n: unknown) =>
  finite(n) ? `${(100 * n).toFixed(2)}%` : '未提供';
export const mm = (n: unknown) => (finite(n) ? `${n.toFixed(2)} mm` : '未提供');
export const areaCm2 = (n: unknown) => (finite(n) ? `${n.toFixed(2)} cm²` : '未提供');

/** Plan 0005, decision K4: a design has 8 to 64 points. */
export const MIN_DESIGN_ELECTRODES = 8;
export const DESIGN_ELECTRODES = 64;
/** The count `points` would be validated against: their own count for 8 to 63 points, otherwise 64. */
const designCount = (points: unknown) =>
  Array.isArray(points) && points.length >= MIN_DESIGN_ELECTRODES && points.length < DESIGN_ELECTRODES ? points.length : DESIGN_ELECTRODES;

/**
 * An `eeg-electrode-design/1` of 8 to 64 distinct points, one region label and, when given, one name per point
 * (mirrored by `core/geometry/electrode_design.validate_design`). A 64-point design keeps every check and message, its balanced
 * regions included; a design of 8 to 63 points numbers 1, 2, 3, 4 or 6 regions from zero with at least 2 electrodes
 * in each, in any allocation (plan 0005, decision K4).
 */
export function validateDesign(input: unknown): ElectrodeDesign {
  const d = input as ElectrodeDesign;
  if (
    !d ||
    d.schema !== 'eeg-electrode-design/1' ||
    d.coordinate_system !== 'ernie_native_mm' ||
    d.unit !== 'mm'
  )
    throw new Error(
      '坐标须为本App的Ernie原生毫米坐标；请使用导出模板。其他头模或坐标系需先完成配准。',
    );
  const count = designCount(d.xyz_mm);
  if (
    !Array.isArray(d.xyz_mm) ||
    d.xyz_mm.length !== count ||
    d.xyz_mm.some(
      (p) => !Array.isArray(p) || p.length !== 3 || !p.every(finite),
    )
  )
    throw new Error(Array.isArray(d.xyz_mm) && d.xyz_mm.length !== count ? '需要8–64行有限数值坐标，每行包含x、y、z。' : `需要${count}行有限数值坐标，每行包含x、y、z。`);
  if (new Set(d.xyz_mm.map((p) => p.join(','))).size !== count)
    throw new Error(`${count}个电极坐标必须互不重复。`);
  if (d.xyz_mm.some((p) => p.some((v) => Math.abs(v) > 500)))
    throw new Error('坐标超出Ernie毫米坐标输入范围，请检查单位和配准。');
  if (!Array.isArray(d.region_indices)) throw new Error('需要区域标签数组。');
  if (count < DESIGN_ELECTRODES && d.region_indices.length !== count) throw new Error(`需要${count}个区域标签，每个电极一个。`);
  const r = new Set(d.region_indices).size;
  if (
    ![1, 2, 3, 4, 6].includes(r) ||
    d.region_indices.length !== count ||
    d.region_indices.some((v) => !Number.isInteger(v) || v < 0 || v >= r)
  )
    throw new Error('区域标签须从0连续编号，区域数量为1、2、3、4或6。');
  const counts = Array.from(
    { length: r },
    (_, i) => d.region_indices.filter((n) => n === i).length,
  ).sort((a, b) => b - a);
  if (count === DESIGN_ELECTRODES) {
    if (counts.some((n, i) => n !== Math.floor(64 / r) + Number(i < 64 % r)))
      throw new Error('每区电极数须均衡分配，总数64。');
  } else if (counts[counts.length - 1] < 2) throw new Error('每个区域至少需要2个电极。');
  if (d.electrode_names !== undefined && (!Array.isArray(d.electrode_names) ||
      d.electrode_names.length !== count || new Set(d.electrode_names).size !== count ||
      d.electrode_names.some(n => typeof n !== 'string' || !n.trim() || n.length > 128 || hasNameControl(n))))
    throw new Error(`需要${count}个不重复的电极名称，每个名称最多128个字符且不含控制字符。`);
  return {
    schema: d.schema,
    coordinate_system: d.coordinate_system,
    unit: d.unit,
    name: typeof d.name === 'string' ? d.name.slice(0, 100) : '导入布局',
    xyz_mm: d.xyz_mm,
    region_indices: d.region_indices,
    ...(d.electrode_names === undefined ? {} : { electrode_names: [...d.electrode_names] }),
    ...(d.source_metadata === undefined ? {} : { source_metadata: validateCoordinateSource(d.source_metadata) as CoordinateSourceMetadata }),
  };
}

/** Ernie's standard 64-electrode reference coordinates in native millimetres. */
export const STANDARD64_REFERENCE_XYZ_MM = ERNIE_MNI_MAPPING.golden.standard64.xyz_mm as [number, number, number][];

/**
 * The SimNIBS 10-05 cap on Ernie's skin, as the name-list import reads it (`parseElectrodeLabels`). T3, T4, T5 and T6
 * are left out: they are aliases of T7, T8, P7 and P8 at the same positions, and the import reads them as those names.
 */
const CAP_LABELS = ERNIE_MNI_MAPPING.labels.positions_mm
  .filter(([label]) => !Object.hasOwn(ERNIE_MNI_MAPPING.labels.aliases, String(label).toUpperCase()))
  .map(([label, x, y, z]) => ({ label: String(label), xyz: [Number(x), Number(y), Number(z)] as const }));

/**
 * The nearest unused 10-05 cap label of each point, without repeats (mirrored by `core/geometry/electrode_design.nearest_cap_labels`).
 * Greedy by distance: the closest (point, label) pair of all is named first, then the closest pair among the points and
 * labels left, and so on. Ties go to the earlier point, then to the label earlier in the cap. Deterministic, and a
 * point placed exactly on a cap position gets that position's label.
 */
export function nearestCapLabels(points: readonly (readonly number[])[]): string[] {
  if (points.length > CAP_LABELS.length || points.some(p => p.length !== 3 || !p.every(finite)))
    throw new Error(`需要最多${CAP_LABELS.length}个有限三维坐标。`);
  const pairs: [number, number, number][] = [];
  points.forEach((p, i) => CAP_LABELS.forEach(({ xyz }, j) => {
    const dx = p[0] - xyz[0], dy = p[1] - xyz[1], dz = p[2] - xyz[2];
    pairs.push([dx * dx + dy * dy + dz * dz, i, j]);
  }));
  pairs.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
  const names: (string | undefined)[] = points.map(() => undefined), used = new Uint8Array(CAP_LABELS.length);
  let left = points.length;
  for (const [, i, j] of pairs) {
    if (!left) break;
    if (names[i] !== undefined || used[j]) continue;
    names[i] = CAP_LABELS[j].label; used[j] = 1; left--;
  }
  return names as string[];
}

/**
 * Names for a design that has none, editable afterwards: E1 … E64 for 64 points, as every 64-point export and stored
 * annotation has them, and the nearest unused 10-05 cap labels for 8 to 63 points (plan 0005 slice 4).
 */
export function defaultElectrodeNames(points: readonly (readonly number[])[]): string[] {
  return points.length === DESIGN_ELECTRODES ? points.map((_, index) => `E${index + 1}`) : nearestCapLabels(points);
}

/** Names are presentation metadata; this is the unchanged scientific input. */
export function scientificDesign(design: ElectrodeDesign) {
  const { electrode_names: _names, source_metadata: _source, ...request } = validateDesign(design);
  return request;
}

/** The perturbation radii of the design-evaluation contract (lib/api-types.ts). */
export const PERTURBATION_RADII = [3, 6, 10] as const satisfies readonly PerturbationRadius[];
// Does not compile if the contract gains a radius that is missing above.
const RADII_COVER_CONTRACT: Exclude<PerturbationRadius, (typeof PERTURBATION_RADII)[number]> extends never ? true : never = true;
void RADII_COVER_CONTRACT;
export const isPerturbationRadius = (value: unknown): value is PerturbationRadius => PERTURBATION_RADII.some(radius => radius === value);
// CONDUCTIVITY_SCENARIOS lists the same ids as the Python schema, from which ConductivityScenarioId is generated
// (tests/test_schema_parity.py, test_option_lists_match_node).
export const isConductivityScenario = (value: unknown): value is ConductivityScenarioId =>
  CONDUCTIVITY_SCENARIOS.some(scenario => scenario.id !== '' && scenario.id === value);

/**
 * The body of a coordinate evaluation or offset test. `plugins` are the members of the plugins chosen (plan 0006, slice
 * 9; `pluginRequest` of lib/plugin-conditions.ts gives them canonical): a noise plugin in place of the built-in model,
 * and `extension_metrics` last, as the canonical request has them. A request with a plugin is an evaluation on Ernie
 * that holds no conductivity scenario, robustness or data prior at all (the service refuses them even null or empty),
 * so those, and a built-in model besides a noise plugin, throw rather than being dropped.
 */
export function designSubmission(design: ElectrodeDesign, action: DesignEvaluationRequest['action'], radius_mm: PerturbationRadius, seed: number,
  noise_model?: NoiseModel, conductivity_scenario?: ConductivityScenarioId, robustness?: boolean, data_prior?: DataPrior,
  spacing: SpacingMm = DEFAULT_SPACING_MM, plugins: PluginMembers = {}): DesignEvaluationBody {
  const metrics = plugins.extension_metrics ?? [];
  if ((plugins.noise_model || metrics.length) && (action !== 'evaluate' || conductivity_scenario || robustness || data_prior))
    throw new Error(PLUGIN_CONDITIONS_REFUSED);
  if (plugins.noise_model && noise_model) throw new Error('一次评价只能使用一个噪声模型');
  const noise = plugins.noise_model ?? (noise_model && !data_prior ? noise_model : undefined);
  // Independent noise is the default and is omitted, preserving existing request keys; a data prior carries its own noise.
  const request: DesignEvaluationRequest = { action, design: scientificDesign(design), radius_mm, seed, ...(noise ? { noise_model: noise } : {}),
    ...(conductivity_scenario && action === 'evaluate' ? { conductivity_scenario } : {}),
    // Robustness is defined on the nominal Ernie head only: standard/1 for 64 points, standard/2 for 8 to 63 (plan 0005,
    // decision K5).
    ...(robustness && action === 'evaluate' && !conductivity_scenario ? { robustness: robustnessProtocol(design.xyz_mm.length) } : {}),
    ...(data_prior ? { data_prior } : {}),
    // The minimum spacing the evaluation checks (plan 0005 slice 9): last, and only when not 4 mm.
    ...spacingField(spacing),
    // The metric plugins, sorted by id with canonical options: the last member, absent when none is chosen.
    ...(metrics.length ? { extension_metrics: metrics } : {}) };
  return design.electrode_names || design.source_metadata ? { schema: 'design-submission/1' as const, request,
    electrode_names: design.electrode_names ?? defaultElectrodeNames(design.xyz_mm),
    ...(design.source_metadata ? { source_metadata: design.source_metadata } : {}) } : request;
}

/** Restore saved original inputs; evaluated coordinates remain a separate result. */
export function restoreDesignEvaluation(bundle: unknown, record: SavedRecord) {
  const value = bundle as { schema?: string; record_id?: string; reproduction?: { request?: { action?: string; design?: unknown; radius_mm?: number; seed?: number; noise_model?: unknown; conductivity_scenario?: unknown; head_id?: unknown; robustness?: unknown; data_prior?: unknown; min_spacing_mm?: unknown } }; original_record?: { result?: DesignResult & { request?: unknown } } };
  const request = value?.reproduction?.request, result = value?.original_record?.result;
  if (!(BUNDLE_SCHEMAS as readonly unknown[]).includes(value?.schema) || value.record_id !== record.id || request?.action !== 'evaluate' ||
      !isPerturbationRadius(request.radius_mm) || !Number.isInteger(request.seed) || request.seed! < 0 || request.seed! > 9999 ||
      !result || JSON.stringify(result.request) !== JSON.stringify(request) || JSON.stringify(result.evaluated_xyz_mm) !== JSON.stringify(record.layout?.xyzMm))
    throw new Error('保存的坐标评价与原始输入不匹配');
  if (request.head_id !== undefined) throw new Error('跨头模评价只能在结果库或稳健性研究中查看');
  // A plugin's evaluation (plan 0006, slice 6) is read from the library; the page restores no plugin, never as `iid`.
  if (selectsPlugin(request)) throw new Error(PLUGIN_RESTORE_UNAVAILABLE);
  // The page restores the evaluation conditions with the inputs, so the result is never shown as independent noise.
  const noise_model_id = request.noise_model === undefined ? 'iid'
    : NOISE_MODEL_PRESETS.find(preset => JSON.stringify(preset.value ?? null) === JSON.stringify(request.noise_model))?.id;
  const conductivity_scenario = request.conductivity_scenario === undefined ? '' as const
    : isConductivityScenario(request.conductivity_scenario) ? request.conductivity_scenario : undefined;
  // A saved robustness block is the protocol of its design's point count: standard/1 for 64, standard/2 for 8 to 63.
  const points = (request.design as { xyz_mm?: unknown } | null | undefined)?.xyz_mm;
  const protocol = robustnessProtocol(Array.isArray(points) ? points.length : DESIGN_ELECTRODES);
  if (noise_model_id === undefined || conductivity_scenario === undefined || (request.robustness !== undefined && request.robustness !== protocol) ||
      (request.min_spacing_mm !== undefined && !isNondefaultSpacingMm(request.min_spacing_mm)))
    throw new Error('保存的评价条件不在当前可选范围内');
  // Absent at 4 mm (plan 0005 slice 9).
  const spacing: SpacingMm = isNondefaultSpacingMm(request.min_spacing_mm) ? request.min_spacing_mm : DEFAULT_SPACING_MM;
  let data_prior: DataPrior | undefined;
  try { data_prior = normalizeDataPrior(request.data_prior) as DataPrior | undefined; } catch { throw new Error('保存的评价条件不在当前可选范围内'); }
  const design = validateDesign({ ...validateDesign(request.design), ...(record.electrode_annotation ? { electrode_names: record.electrode_annotation.electrode_names,
    ...(record.electrode_annotation.source_metadata ? { source_metadata: record.electrode_annotation.source_metadata } : {}) } : {}) });
  return { design, action: 'evaluate' as const, radius_mm: request.radius_mm as PerturbationRadius, seed: request.seed!, noise_model_id, conductivity_scenario,
    robustness: request.robustness === protocol, data_prior, spacing, result };
}

export function recordElectrodeCount(record: Pick<SavedRecord, 'layout' | 'request'>): number {
  return record.layout?.xyzMm?.length ?? record.request?.electrode_count ?? 64;
}

export function exportDesign(record: SavedRecord): ElectrodeDesign {
  if (!record.layout) throw new Error('该记录没有完整布局');
  return validateDesign({
    schema: 'eeg-electrode-design/1',
    coordinate_system: 'ernie_native_mm',
    unit: 'mm',
    name: record.label,
    xyz_mm: record.layout.xyzMm,
    region_indices: record.layout.regionIndices,
    ...(record.electrode_annotation ? { electrode_names: record.electrode_annotation.electrode_names } : {}),
    ...(record.electrode_annotation?.source_metadata ? { source_metadata: record.electrode_annotation.source_metadata } : {}),
  });
}

export function tryExportDesign(record: SavedRecord | null | undefined): ElectrodeDesign | null {
  if (!record?.layout) return null;
  try { return exportDesign(record); } catch { return null; }
}

/**
 * A saved layout the comparison page re-evaluates and offset-tests as it is: one whose coordinates are a valid design
 * (`validateDesign`), i.e. 8 to 63 points under decision K4 in any allocation, or a balanced 64 (plan 0005 slice 5).
 * An adaptive 64-point layout is no design and stays out. The page's controller, its pair cards and, through the
 * listing, the layout page (`offersConditionTests`) use this one rule.
 */
export function tryComparisonDesign(record: SavedRecord | null | undefined): ElectrodeDesign | null {
  // A record of 0.x is compared as saved: no condition test or offset test starts from it (phase 4, slice 12).
  return isLegacyRecord(record) ? null : tryExportDesign(record);
}

/** Extract coordinates for any valid 2–64 electrode layout (balanced or adaptive) for 2D plotting and CSV export. */
export function exportRecordCoordinates(record: SavedRecord | null | undefined): RecordCoordinates | null {
  const layout = record?.layout;
  if (!layout || !Array.isArray(layout.xyzMm) || layout.xyzMm.length < 2 || layout.xyzMm.length > 64) return null;
  if (layout.xyzMm.some((p) => !Array.isArray(p) || p.length !== 3 || !p.every(finite) || p.some((v) => Math.abs(v) > 500))) return null;
  const total = layout.xyzMm.length;
  if (new Set(layout.xyzMm.map((p) => p.join(','))).size !== total) return null;
  if (!Array.isArray(layout.regionIndices) || layout.regionIndices.length !== total) return null;
  const r = new Set(layout.regionIndices).size;
  if (![1, 2, 3, 4, 6].includes(r) || layout.regionIndices.some((v) => !Number.isInteger(v) || v < 0 || v >= r)) return null;
  const names = record.electrode_annotation?.electrode_names;
  return {
    name: typeof record.label === 'string' ? record.label.slice(0, 100) : '导出布局',
    xyz_mm: layout.xyzMm,
    region_indices: layout.regionIndices,
    ...(names && names.length === total ? { electrode_names: [...names] } : {}),
  };
}

/** Validate a completed saved layout (8–64 channels, balanced or adaptive quota) for CSV and 2D figure export. */
export function exportValidRecordCoordinates(record: SavedRecord | null | undefined): RecordCoordinates | null {
  if (!record || record.status !== 'completed' || !record.layout) return null;
  const coords = exportRecordCoordinates(record);
  if (!coords) return null;
  const total = coords.xyz_mm.length;
  if (!(ELECTRODE_COUNTS as readonly number[]).includes(total)) return null;
  const r = new Set(coords.region_indices).size;
  if (r !== record.region_count) return null;
  const counts = Array.from({ length: r }, (_, i) => coords.region_indices.filter((n) => n === i).length);
  if (record.request?.allocation_mode === 'adaptive') {
    if (r < 2 || counts.some((n) => n < 4)) return null;
  } else {
    if (total < 2 * r) return null;
    const sorted = [...counts].sort((a, b) => b - a);
    if (sorted.some((n, i) => n !== Math.floor(total / r) + Number(i < total % r))) return null;
  }
  if (
    coords.electrode_names !== undefined &&
    (new Set(coords.electrode_names).size !== total ||
      coords.electrode_names.some((n) => typeof n !== 'string' || !n.trim() || n.length > 128 || hasNameControl(n)))
  ) {
    return null;
  }
  return coords;
}

export function designCSV(design: Pick<ElectrodeDesign, 'xyz_mm' | 'region_indices' | 'electrode_names'>) {
  return [
    '# coordinate_system=ernie_native_mm; unit=mm; region=zero_based',
    'electrode,region,x_mm,y_mm,z_mm',
    ...design.xyz_mm.map((p, i) =>
      [design.electrode_names?.[i] ?? `E${i + 1}`, design.region_indices[i], ...p].map(value => {
        const cell = String(value);
        return /[",\r\n]/.test(cell) || cell.trim() !== cell ? '"' + cell.replaceAll('"', '""') + '"' : cell;
      }).join(','),
    ),
  ].join('\n');
}
/**
 * The rows of one offset trial, one per electrode of `design` (8 to 64): its name, region, the bank point it moved to,
 * the distance from the submitted coordinates and the bank index. `null` when the trial has no coordinates for every
 * electrode of the design (plan 0005 slice 5: nothing assumes 64 rows).
 */
export function offsetTrialRows(design: Pick<ElectrodeDesign, 'xyz_mm' | 'region_indices' | 'electrode_names'>, trial: DesignTrial) {
  const count = design.xyz_mm.length, moved = trial.xyz_mm;
  if (!Array.isArray(moved) || moved.length !== count || moved.some(p => !Array.isArray(p) || p.length !== 3 || !p.every(finite))) return null;
  const regions = Array.isArray(trial.region_indices) && trial.region_indices.length === count ? trial.region_indices : design.region_indices;
  const banks = Array.isArray(trial.candidate_bank_indices) && trial.candidate_bank_indices.length === count ? trial.candidate_bank_indices : null;
  return moved.map((xyz, index) => ({
    index, name: design.electrode_names?.[index] ?? `E${index + 1}`, region: regions[index], xyz_mm: xyz,
    displacement_mm: Math.hypot(...xyz.map((value, axis) => value - design.xyz_mm[index][axis])),
    candidate_bank_index: banks ? banks[index] : null,
  }));
}

/** One offset trial's coordinates as an importable design CSV (`designCSV`) with the design's names; `null` as above. */
export function offsetTrialCSV(design: Pick<ElectrodeDesign, 'xyz_mm' | 'region_indices' | 'electrode_names'>, trial: DesignTrial) {
  const rows = offsetTrialRows(design, trial);
  return rows && designCSV({ xyz_mm: rows.map(row => row.xyz_mm), region_indices: rows.map(row => row.region),
    ...(design.electrode_names ? { electrode_names: design.electrode_names } : {}) });
}

/**
 * The file "export this evaluation and the shifted coordinates" writes: the result as the service returned it and, when
 * the design has names (every design of 8 to 63 points, plan 0005 slices 4 and 5), the names of its rows. A design
 * without names, such as an unnamed 64-point import, writes the result alone, as before.
 */
export function positionEvaluationJSON(result: DesignResult, design: Pick<ElectrodeDesign, 'xyz_mm' | 'electrode_names'> | null) {
  const names = design?.electrode_names;
  return JSON.stringify(names && names.length === design.xyz_mm.length ? { ...result, electrode_names: names } : result, null, 2);
}

export function parseDesign(text: string, name = '导入布局') {
  if (text.trimStart().startsWith('{')) return validateDesign(JSON.parse(text));
  const rows = text.replace(/\r\n/g, '\n').replace(/\n+$/, '').split('\n');
  if (
    rows.shift()?.trim() !==
      '# coordinate_system=ernie_native_mm; unit=mm; region=zero_based' ||
    rows.shift()?.trim() !== 'electrode,region,x_mm,y_mm,z_mm'
  )
    throw new Error('CSV须包含模板的坐标系声明和表头。');
  const cells = rows.map(row => {
    const cells: string[] = []; let value = '', quoted = false, closed = false;
    for (let i = 0; i < row.length; i++) {
      const c = row[i];
      if (quoted) { if (c === '"' && row[i + 1] === '"') { value += '"'; i++; } else if (c === '"') { quoted = false; closed = true; } else value += c; }
      else if (c === ',') { cells.push(value); value = ''; closed = false; }
      else if (c === '"' && !value && !closed) quoted = true;
      else { if (closed || c === '"') throw new Error('CSV引号格式无效。'); value += c; }
    }
    if (quoted) throw new Error('CSV引号格式无效。');
    cells.push(value); return cells;
  });
  // 64 rows keep the template's check and message; 8 to 63 rows are a K-point design (plan 0005, decision K4).
  const count = designCount(cells);
  if (
    cells.length !== count ||
    cells.some((p) => p.length !== 5 || p.some((x) => !x.trim())) ||
    new Set(cells.map((p) => p[0])).size !== count
  )
    throw new Error(cells.length === count ? `CSV需要${count}行不重复的电极名称和完整数值。` : 'CSV需要8–64行不重复的电极名称和完整数值。');
  return validateDesign({
    schema: 'eeg-electrode-design/1',
    coordinate_system: 'ernie_native_mm',
    unit: 'mm',
    name,
    xyz_mm: cells.map((p) => p.slice(2).map(Number)),
    region_indices: cells.map((p) => Number(p[1])),
    electrode_names: cells.map(p => p[0]),
  });
}
export function minimumDistance(design: ElectrodeDesign) {
  let distance = Infinity;
  design.xyz_mm.forEach((a, i) =>
    design.xyz_mm.slice(i + 1).forEach((b) => {
      distance = Math.min(distance, Math.hypot(...a.map((v, j) => v - b[j])));
    }),
  );
  return distance;
}

export function qualification(
  record: { metrics?: Pick<NonNullable<SavedRecord['metrics']>, 'field_relative' | 'sensitivity_tail' | 'localization_relative' | 'p90_mm'> | null },
  thresholds: DecisionThresholds,
) {
  const limits = decisionThresholdMode(thresholds) === 'joint'
    ? jointDecisionThresholds(thresholds.field)
    : thresholds;
  const rules: [string, unknown, number, boolean][] = [
    [
      '信号重建保留率',
      record.metrics?.field_relative,
      limits.field / 100,
      true,
    ],
    ...(limits.sensitivity == null
      ? []
      : [
          [
            '幅度保留率（最差10%）',
            record.metrics?.sensitivity_tail,
            limits.sensitivity / 100,
            true,
          ] as [string, unknown, number, boolean],
        ]),
    ...(limits.localization == null
      ? []
      : [
          [
            '相对定位评分',
            record.metrics?.localization_relative,
            limits.localization / 100,
            true,
          ] as [string, unknown, number, boolean],
        ]),
    ...(limits.p90_mm == null
      ? []
      : [
          ['定位误差P90', record.metrics?.p90_mm, limits.p90_mm, false] as [
            string,
            unknown,
            number,
            boolean,
          ],
        ]),
  ];
  const missing = rules.filter(([, v]) => !finite(v)).map(([label]) => label);
  const failed = rules
    .filter(([, v, t, higher]) => finite(v) && (higher ? v < t : v > t))
    .map(([label]) => label);
  return {
    state: missing.length ? 'missing' : failed.length ? 'fail' : 'pass',
    missing,
    failed,
  };
}

function comparisonModelIdentity(record: SavedRecord) {
  const { bank_sha256, code_sha256, sha256 } = record.provenance;
  // A record of 0.x names its model as the kind it is (phase 4, slice 12).
  if (['cache', 'design_evaluation'].includes(shownDataset(record.dataset_id)))
    return bank_sha256 && code_sha256 ? JSON.stringify([bank_sha256, code_sha256]) : null;
  return sha256;
}

/**
 * Conditions that rule out direct score differences. Design constraints are reported separately. A note names a
 * plugin's noise model by its declared label, in `locale`.
 */
export function scoreComparisonIssues(a: SavedRecord, b: SavedRecord, locale: Locale = 'zh-CN') {
  const notes: string[] = [];
  const pa = a.provenance, pb = b.provenance;
  if (a.dataset_id !== b.dataset_id) {
    notes.push(`实验协议不同。方案A采用${protocolName(a.dataset_id)}，方案B采用${protocolName(b.dataset_id)}。`);
  } else {
    const identityA = comparisonModelIdentity(a), identityB = comparisonModelIdentity(b);
    if (!identityA || !identityB || identityA !== identityB)
      notes.push('模型或计算版本身份未匹配，需要同协议复评。');
  }
  if ((pa.surface_admissibility_sha256 ?? null) !== (pb.surface_admissibility_sha256 ?? null))
    notes.push('允许表面筛选版本不同：旧坐标范围与新版外部曝光范围分开解读。');
  if ((pa.forward_mode ?? null) !== (pb.forward_mode ?? null) && a.dataset_id === b.dataset_id)
    notes.push('前向模型的计算方式不同。');
  const settingsA = savedEvaluationSettings(a), settingsB = savedEvaluationSettings(b);
  // A fitted data prior includes its own noise structure. Compare all its parameters, including regional gains.
  const prior = (settings: typeof settingsA) => settings.prior
    ? JSON.stringify([settings.prior.region_gain, settings.prior.rho, settings.prior.length_mm]) : null;
  if (prior(settingsA) !== prior(settingsB)) notes.push('数据先验不同。');
  // A plugin's model (plan 0006, slice 6) is compared as a model, by its id, canonical options and code, never by its
  // label; built-in models keep their rule.
  const plugin = samePluginNoise(a, b);
  const noiseLabel = (record: SavedRecord, noise: unknown) => recordPluginNoiseLabel(record, locale) ?? noiseModelLabel(noise);
  let noiseA = noiseLabel(a, settingsA.noise), noiseB = noiseLabel(b, settingsB.noise);
  // Two plugins that declare one label are told apart by their ids and options.
  if (plugin === false && noiseA === noiseB) [noiseA, noiseB] = [noiseModelLabel(settingsA.noise), noiseModelLabel(settingsB.noise)];
  // One plugin's model under other code is another model (plan 0006, P13).
  if (plugin === false && noiseA === noiseB && pluginNoiseIdentity(a) !== pluginNoiseIdentity(b)) notes.push('两条记录的插件噪声模型代码不同。');
  else if (plugin === false || (plugin === null && noiseA !== noiseB)) notes.push(`噪声模型不同。方案A采用${noiseA}，方案B采用${noiseB}。`);
  if (settingsA.scenario !== settingsB.scenario)
    notes.push(`电导率情景不同。方案A为${conductivityScenarioLabel(settingsA.scenario)}，方案B为${conductivityScenarioLabel(settingsB.scenario)}。`);
  if (settingsA.head !== settingsB.head)
    notes.push(`头模不同。方案A为${settingsA.head ?? 'Ernie'}，方案B为${settingsB.head ?? 'Ernie'}。`);
  return notes;
}

export const SCORE_COMPARISON_UNAVAILABLE = '分别查看两条记录的分数';

/** The reading of the saved scores used by both the page and its reports. */
export function comparisonConclusion(a: SavedRecord | undefined, b: SavedRecord | undefined, thresholds: DecisionThresholds, locale: Locale = 'zh-CN') {
  const scoreIssues = a && b ? scoreComparisonIssues(a, b, locale) : [];
  const verdict = (record: SavedRecord, name: string) => {
    const q = qualification(record, thresholds);
    return {
      name,
      state: q.state,
      text: q.state === 'pass' ? `${name}均高于启用参考线`
        : q.state === 'missing' ? `${name}数据不完整：${q.missing.join('、')}`
        : `${name}低于参考线：${q.failed.join('、')}`,
    };
  };
  const rows = scoreIssues.length ? [] : [...(a ? [verdict(a, '方案A')] : []), ...(b ? [verdict(b, '方案B')] : [])];
  const passed = rows.filter(row => row.state === 'pass');
  const summary = scoreIssues.length ? SCORE_COMPARISON_UNAVAILABLE
    : rows.length < 2 ? (a ? '选择方案B后显示对比结论。' : '选择方案A后显示对比结论。')
    : passed.length === 2 ? '两个方案均高于全部启用参考线。'
    : passed.length === 1 ? `${passed[0].name}高于全部启用参考线。`
    : rows.some(row => row.state === 'missing') ? '现有数据不足以确认任何方案达到全部启用要求。'
    : '两个方案均有分项低于当前参考线（全头64导仅作100%刻度，请按目标场景权衡）。';
  const field = scoreIssues.length ? null : scoreGap(a?.metrics?.field_relative, b?.metrics?.field_relative, FIELD_RESOLUTION);
  const localization = scoreIssues.length ? null : scoreGap(a?.metrics?.localization_relative, b?.metrics?.localization_relative, LOCALIZATION_RESOLUTION);
  const size = (gap: { points: number }) => Math.abs(gap.points).toFixed(2);
  return {
    summary,
    rows,
    scoreIssues,
    guidance: scoreIssues.length ? '用同一套评价设置复评两个布局后，即可查看评分差值。' : null,
    field: field && {
      ...field,
      text: field.state === 'same' ? '两个方案的信号重建保留率相同。'
        : field.state === 'unresolved' ? `两个方案的模型场重建保留率相差${size(field)}个百分点，不足1个百分点；这样小的差距不足以区分两个方案。`
        : field.state === 'higher' ? `方案B的信号重建保留率比方案A高${size(field)}个百分点。`
        : `方案B的信号重建保留率比方案A低${size(field)}个百分点。`,
    },
    localization: localization?.state === 'unresolved' ? {
      ...localization,
      text: `两个方案的相对定位评分相差${size(localization)}个百分点，不足3个百分点；同一布局换一组定位噪声也会有这样大的变化，不能据此区分两个方案。`,
    } : null,
  };
}

export function comparisonNotes(records: SavedRecord[], locale: Locale = 'zh-CN') {
  if (records.length < 2) return ['选择第二个方案后可查看配对差异。'];
  const [a, b] = records;
  const notes = scoreComparisonIssues(a, b, locale);
  const pa = a.provenance, pb = b.provenance;
  if (recordElectrodeCount(a) !== recordElectrodeCount(b))
    notes.push('电极总数不同：比较的是通道规模与空间分布的共同影响（均相对标准全头64导评分）。');
  if ((a.request?.allocation_mode ?? 'balanced') !== (b.request?.allocation_mode ?? 'balanced'))
    notes.push('区域通道配额方式不同（均分与跨区自适应）：各区通道数随有效孔径变化。');
  if (
    a.mode !== b.mode ||
    // PR+PL and PL+PR allow the same positions (plan 0005, decision K6).
    JSON.stringify(a.request?.mask_codes && inCatalogOrder(a.request.mask_codes)) !==
      JSON.stringify(b.request?.mask_codes && inCatalogOrder(b.request.mask_codes))
  )
    notes.push('允许位置范围不同：比较的是区域分布与空间约束的共同影响。');
  if (
    pa.objective !== pb.objective ||
    pa.optimization_objective !== pb.optimization_objective
  )
    notes.push('原布局优化目标不同，不能直接归因于几何位置。');
  if (
    a.area_cap_cm2 !== b.area_cap_cm2 ||
    a.radius_cap_mm !== b.radius_cap_mm ||
    a.spacing_mm !== b.spacing_mm
  )
    notes.push(
      '面积、半径或点距约束不同：这是设计取舍比较，不能单独归因为区域数量。',
    );
  if (
    a.area_cap_cm2 &&
    records.some((r) => {
      const area = r.geometry?.union_area_cm2;
      return !finite(area) || area < 0.99 * r.area_cap_cm2!;
    })
  )
    notes.push('至少一个方案未使用99%的面积上限；同时比较实际面积。');
  if (a.dataset_id === 'cache')
    notes.push(
      '半径约束计算按各自面积使用情况解释；区域数变化会同时改变总面积。',
    );
  return notes;
}

export function decisionMarkdown(
  slots: readonly (SavedRecord | undefined)[],
  thresholds: DecisionThresholds,
  supplement?: unknown,
  locale: Locale = 'zh-CN',
) {
  // Localize the reading report, never the original JSON/provenance. Protect
  // user-entered names from the legacy display-message adapter.
  const originalNames: string[] = [];
  const reportName = (record: SavedRecord) => {
    const token = `\uE000${originalNames.length}\uE001`;
    originalNames.push(localizedRecordTitle(record, locale).replace(/[|\r\n]/g, ' '));
    return token;
  };
  const records = slots.filter((record): record is SavedRecord => record !== undefined);
  const conclusion = comparisonConclusion(slots[0], slots[1], thresholds, locale);
  const conclusionText = [
    conclusion.summary,
    ...conclusion.rows.map(row => row.text),
    ...conclusion.scoreIssues,
    conclusion.guidance,
    conclusion.field?.text,
    conclusion.localization?.text,
  ];
  const allFixed64 = records.every((r) => recordElectrodeCount(r) === 64);
  const hasOtherHeads = records.some(record => savedEvaluationSettings(record).head !== null);
  const lines = [
    '# EEG布局设计对比报告',
    '',
    `生成时间：${new Date().toISOString()}`,
    '',
    `## ${translateText('对比结论', locale)}`,
    '',
    ...conclusionText.flatMap(line => line ? [line, ''] : []),
    '## 比较条件',
    '',
    hasOtherHeads ? '各条记录均以对应头模上的标准全头64导布局为参照。'
      : allFixed64 ? '固定64个测量电极；参照为Ernie头模上的BioSemi64标签匹配全头布局。'
        : '各方案测量电极数见下表（8–64导）；参照均为Ernie头模上的BioSemi64标签匹配全头布局。',
    decisionCriteriaSummary(thresholds),
    '',
    ...comparisonNotes(records, locale).filter(note => !conclusion.scoreIssues.includes(note)).map(n => `- ${translateText(n, locale)}`),
    '',
    '## 原记录指标',
    '',
    allFixed64
      ? '|方案|区域数|区域面积|最小中心距|模型场重建保留率|幅度保留率（最差10%）|相对定位评分|定位中位数|定位P90|参考线对照|'
      : '|方案|电极数|区域数|区域面积|最小中心距|模型场重建保留率|幅度保留率（最差10%）|相对定位评分|定位中位数|定位P90|参考线对照|',
    allFixed64
      ? '|---|---:|---:|---:|---:|---:|---:|---:|---:|---|'
      : '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|',
  ];
  for (const r of records) {
    const q = qualification(r, thresholds);
    const verdict = q.state === 'pass' ? '均高于启用参考线' : q.state === 'missing' ? '数据不完整' : '低于参考线：' + q.failed.join('、');
    const count = allFixed64 ? '' : `${recordElectrodeCount(r)}|`;
    lines.push(`|${reportName(r)}|${count}${r.region_count}|${areaCm2(r.geometry?.union_area_cm2)}|${mm(r.geometry?.minimum_chord_distance_mm)}|${pct(r.metrics?.field_relative)}|${pct(r.metrics?.sensitivity_tail)}|${pct(r.metrics?.localization_relative)}|${mm(r.metrics?.median_mm)}|${mm(r.metrics?.p90_mm)}|${verdict}|`);
  }
  lines.push(
    '',
    FIELD_RETENTION_DEFINITION,
    '',
    FIELD_RETENTION_READING,
    '',
    FIELD_RETENTION_ESTIMATOR_NOTE,
    '',
    '## 证据阶段',
    '',
    '- 本表读取原实验记录；总面积实验使用原4096字典／256生成源评分。',
    '- 后续512独立源复评单独存档，本表不混用其分数。',
    '- 单头模模型条件性结果；独立头模、实体模型及人体同步验证另列阶段。',
    '- 参考线 τ 是场景对照标尺（全头64导记作100%物理归一化刻度）；三项相对指标分别对应重建、幅度和定位效用。',
    '',
    '## 候选布局与标准64导的绝对值',
    '',
  );
  records.forEach((r) =>
    lines.push(
      `- ${reportName(r)}：候选布局重建解释能量 ${pct(r.metrics?.field_absolute)}；标准64导重建解释能量 ${pct(r.metrics?.reference_field_absolute)}；标准64导定位中位数 ${mm(r.metrics?.reference_median_mm)}。`,
    ),
  );
  if (supplement)
    lines.push(
      '',
      '## 坐标评价结果（与原表分开）',
      '',
      '```json',
      JSON.stringify(supplement, null, 2),
      '```',
    );
  lines.push(
    '',
    '## 记录身份',
    '',
    '```json',
    JSON.stringify(
      records.map((r) => ({
        id: r.id,
        dataset: r.dataset_id,
        provenance: r.provenance,
      })),
      null,
      2,
    ),
    '```',
  );
  let raw = false;
  // A line is translated around a plugin's text, isolated (`isolateText`) in names and notes, and then written without
  // the isolates (`plainText`); the JSON blocks are the records' data, as they are.
  return lines.map((line) => {
    if (line.startsWith('```')) { raw = !raw; return line; }
    return raw ? line : plainText(translateText(line, locale).replace(/\uE000(\d+)\uE001/g, (_, index) => originalNames[Number(index)]));
  }).join('\n');
}
