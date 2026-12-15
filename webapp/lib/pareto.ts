/**
 * Multi-objective comparison of saved layouts: Pareto ranks by non-dominated sorting.
 *
 * A layout dominates another when it is at least as good on every chosen objective and better on one.
 * Rank 1 is the Pareto front; rank k is the front after removing ranks below k. Only layouts evaluated
 * under the same protocol and condition are compared, since their scores are the same quantity.
 *
 * Plan 0005 slice 12: the electrode count is an objective (minimized), so one comparison spans K; `dropout_eighth`
 * is the field retention after random dropout of ceil(K/8) electrodes, which every K has, while `dropout` keeps its
 * fixed 4 electrodes. Searches that differ only in their seed index are merged into one point (`aggregateSeeds`), and
 * standard64 itself is the reference of every relative score (`PARETO_REFERENCE`), drawn but never ranked.
 * src/eeglayoutlab/core/pareto.py mirrors this module exactly; its ranking and its comparison rules are in
 * src/eeglayoutlab/core/decision/.
 */
import type { SavedSummary } from './local-library';
import { extensionKey, NOISE_GROUP } from './extension-records.ts';

export type ObjectiveId = 'field' | 'sensitivity' | 'localization' | 'p90' | 'area' | 'electrode_count' | 'dropout' | 'dropout_eighth'
  | 'impedance' | 'replacement';
export type ParetoObjective = { id: ObjectiveId; label: string; direction: 'max' | 'min'; unit: 'ratio' | 'mm' | 'cm2' | 'count' };
export const PARETO_OBJECTIVES: ParetoObjective[] = [
  { id: 'field', label: '重建保留率', direction: 'max', unit: 'ratio' },
  { id: 'sensitivity', label: '幅度保留率', direction: 'max', unit: 'ratio' },
  { id: 'localization', label: '相对定位评分', direction: 'max', unit: 'ratio' },
  { id: 'p90', label: '定位误差P90', direction: 'min', unit: 'mm' },
  { id: 'area', label: '电极贴片总面积', direction: 'min', unit: 'cm2' },
  { id: 'electrode_count', label: '电极数', direction: 'min', unit: 'count' },
  { id: 'dropout', label: '随机脱落4个电极后的重建保留率', direction: 'max', unit: 'ratio' },
  { id: 'dropout_eighth', label: '随机脱落1/8电极（向上取整）后的重建保留率', direction: 'max', unit: 'ratio' },
  { id: 'impedance', label: '电极噪声不均（对数标准差1.0）后的重建保留率', direction: 'max', unit: 'ratio' },
  { id: 'replacement', label: '重新佩戴10 mm后的重建保留率（沿用原重建器）', direction: 'max', unit: 'ratio' },
];
export const DEFAULT_OBJECTIVES: ObjectiveId[] = ['field', 'sensitivity', 'localization'];
export type ObjectiveValues = Partial<Record<ObjectiveId, number | null>>;

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const level = (levels: number[] | undefined, values: (number | null)[] | undefined, wanted: number) => {
  const index = levels?.indexOf(wanted) ?? -1;
  return index >= 0 ? values?.[index] ?? null : null;
};

/**
 * Objective values of a library record; null where the record did not compute them. `electrode_count` is the caller's
 * (a library row's `listedElectrodeCount`, say), null when not given. `dropout_eighth` reads the first random-dropout
 * level of a `standard/2` block (ceil(K/8) removed) and the 8-electrode level of a `standard/1` block (64 electrodes,
 * also blocks without a protocol); `dropout` keeps the fixed 4-electrode level, so it has a value only at K = 13-16,
 * 25-32 and 64.
 */
export function summaryObjectives(record: Pick<SavedSummary, 'metrics' | 'geometry' | 'robustness'> & { electrode_count?: number | null }): ObjectiveValues {
  const m = record.metrics, robust = record.robustness;
  return {
    field: m?.field_relative ?? null, sensitivity: m?.sensitivity_tail ?? null, localization: m?.localization_relative ?? null,
    p90: m?.p90_mm ?? null, area: record.geometry?.union_area_cm2 ?? null,
    dropout: level(robust?.dropout.removed, robust?.dropout.candidate, 4),
    impedance: level(robust?.impedance.log_sd, robust?.impedance.candidate, 1),
    replacement: level(robust?.replacement?.rms_mm, robust?.replacement?.fixed.candidate, 10),
    electrode_count: finite(record.electrode_count) ? record.electrode_count : null,
    dropout_eighth: robust?.protocol === 'standard/2' ? robust.dropout?.candidate?.[0] ?? null : level(robust?.dropout.removed, robust?.dropout.candidate, 8),
  };
}

/** standard64's own values: every relative score is relative to standard64 in the same condition. */
export const PARETO_REFERENCE: Readonly<Partial<Record<ObjectiveId, number>>> = { field: 1, sensitivity: 1, localization: 1, electrode_count: 64 };

/** Values that are standard64's own: 64 electrodes with field and sensitivity retention 1 (within 1e-9). */
export function isStandard64Reference(values: ObjectiveValues) {
  const { field, sensitivity, electrode_count: count } = values;
  return finite(count) && finite(field) && finite(sensitivity) && count === 64 && Math.abs(field - 1) <= 1e-9 && Math.abs(sensitivity - 1) <= 1e-9;
}

/** The search settings of a radius record without its seed index (its request's `JSON.stringify`), else null. */
export function seedGroup(record: Pick<SavedSummary, 'dataset_id' | 'request'>): string | null {
  const request: unknown = record.request;
  if (record.dataset_id !== 'cache' || !request || typeof request !== 'object' || Array.isArray(request)) return null;
  return JSON.stringify(Object.fromEntries(Object.entries(request).filter(([key]) => key !== 'seed_index')));
}

/** A record's search seed index: its request's `seed_index` when an integer 1-9, else 0. */
export function seedIndexOf(record: Pick<SavedSummary, 'request'>): number {
  const request: unknown = record.request;
  const seed = request && typeof request === 'object' ? (request as { seed_index?: unknown }).seed_index : undefined;
  return typeof seed === 'number' && Number.isInteger(seed) && seed >= 1 && seed <= 9 ? seed : 0;
}

export type SeedAggregate<T> = { items: T[]; seeds: number[]; values: ObjectiveValues; ranges: Partial<Record<ObjectiveId, [number, number]>> };
/**
 * Entries of one group (`seedGroup`) merged into one point per group, in order of first appearance; a null group, or a
 * seed its group's point already holds, stays a point of its own. Members are listed by seed; each objective is the
 * mean of the members (summed in seed order) with its [min, max], or null without a range when a member lacks it.
 */
export function aggregateSeeds<T>(entries: { item: T; values: ObjectiveValues; group: string | null; seed: number }[]): SeedAggregate<T>[] {
  const buckets: (typeof entries)[] = [], byGroup = new Map<string, (typeof entries)>();
  for (const entry of entries) {
    const bucket = entry.group === null ? undefined : byGroup.get(entry.group);
    if (bucket && !bucket.some(member => member.seed === entry.seed)) { bucket.push(entry); continue; }
    const created = [entry];
    buckets.push(created);
    if (entry.group !== null && !bucket) byGroup.set(entry.group, created);
  }
  return buckets.map(bucket => {
    const members = [...bucket].sort((a, b) => a.seed - b.seed);
    const values: ObjectiveValues = {}, ranges: SeedAggregate<T>['ranges'] = {};
    for (const { id } of PARETO_OBJECTIVES) {
      const numbers = members.map(member => member.values[id]);
      if (!numbers.every(finite)) { values[id] = null; continue; }
      const listed = numbers as number[];
      values[id] = listed.reduce((sum, value) => sum + value) / listed.length;
      ranges[id] = [Math.min(...listed), Math.max(...listed)];
    }
    return { items: members.map(member => member.item), seeds: members.map(member => member.seed), values, ranges };
  });
}

/** Evaluation settings stored in radius-search requests or in the coordinate evaluation's condition. */
export function savedEvaluationSettings(record: Pick<SavedSummary, 'request' | 'evaluation_condition'>) {
  const c = record.evaluation_condition;
  const prior = record.request?.data_prior ?? c?.data_prior;
  const designHeads = record.request?.design_head_ids;
  return { noise: record.request?.noise_model ?? c?.noise_model ?? null, scenario: c?.conductivity_scenario ?? null,
    head: designHeads?.length ? designHeads.join(' + ') : c?.head_id ?? record.request?.head_id ?? null,
    ...(prior ? { prior } : {}) };
}

/**
 * Records whose scores are the same quantity: current-protocol datasets with identical noise model,
 * conductivity scenario, head and data prior. Historical experiments are interpreted under their own protocols.
 * A radius search on another head (plan 0005 slice 15) names its head in its request, so it joins the evaluations on
 * that head and never Ernie's. A plugin's noise model (plan 0006, P13) also groups by the `identity_sha256` of its code
 * (`noise_identity_sha256`, after `noise`), so records under different plugin code never share a group; every other
 * group keeps its text. Python's `comparison_group` (core/decision/eligibility.py) gives the same text.
 */
export function comparisonGroup(record: Pick<SavedSummary, 'dataset_id' | 'status' | 'compatible' | 'request' | 'evaluation_condition' | 'extensions'>) {
  const current = record.dataset_id === 'design_evaluation' || record.dataset_id === 'strict_area' || (record.dataset_id === 'cache' && record.compatible);
  if (!current || record.status !== 'completed') return null;
  const { noise, ...rest } = savedEvaluationSettings(record);
  return JSON.stringify(pluginKind(noise) ? { noise, noise_identity_sha256: pluginIdentitySha256(record, noise), ...rest } : { noise, ...rest });
}

/** A noise model of the kind `plugin`, whatever its other members: Python's test (`comparison_group`). */
const pluginKind = (noise: unknown): noise is { kind: 'plugin'; id?: unknown } =>
  !!noise && typeof noise === 'object' && !Array.isArray(noise) && (noise as { kind?: unknown }).kind === 'plugin';

/**
 * The `identity_sha256` a record keeps for its noise plugin, or null: for an `id` that is not a string, an entry that is
 * not an object, or an identity that is not a string. Python's `plugin_identity_sha256` (core/decision/eligibility.py).
 */
function pluginIdentitySha256(record: Pick<SavedSummary, 'extensions'>, noise: { id?: unknown }): string | null {
  const extensions: unknown = record.extensions;
  if (typeof noise.id !== 'string' || !extensions || typeof extensions !== 'object' || Array.isArray(extensions)) return null;
  const entry: unknown = (extensions as Record<string, unknown>)[extensionKey(NOISE_GROUP, noise.id)];
  const value = entry && typeof entry === 'object' && !Array.isArray(entry) ? (entry as { identity_sha256?: unknown }).identity_sha256 : null;
  return typeof value === 'string' ? value : null;
}

/** a dominates b: no worse on every objective, strictly better on one (ties within 1e-12 are equal). */
export function dominates(a: number[], b: number[], directions: ParetoObjective['direction'][]) {
  let better = false;
  for (let k = 0; k < a.length; k++) {
    const gain = directions[k] === 'max' ? a[k] - b[k] : b[k] - a[k];
    if (gain < -1e-12) return false;
    if (gain > 1e-12) better = true;
  }
  return better;
}

/** Non-dominated sorting: 1-based rank per point and how many points dominate it. */
export function paretoRanks(points: number[][], directions: ParetoObjective['direction'][]) {
  const n = points.length, dominatedBy: number[] = Array.from({ length: n }, () => 0), dominating: number[][] = points.map(() => []);
  for (let i = 0; i < n; i++)
    for (let j = 0; j < n; j++)
      if (i !== j && dominates(points[i], points[j], directions)) { dominating[i].push(j); dominatedBy[j]++; }
  const rank: number[] = Array.from({ length: n }, () => 0), remaining = [...dominatedBy];
  let front = remaining.flatMap((count, i) => (count === 0 ? [i] : [])), current = 1;
  while (front.length) {
    const next: number[] = [];
    for (const i of front) {
      rank[i] = current;
      for (const j of dominating[i]) if (--remaining[j] === 0) next.push(j);
    }
    front = next; current++;
  }
  return { rank, dominatedBy };
}

export type ParetoRow<T> = { item: T; values: number[]; rank: number; dominated_by: number };
/** Ranked items (front first, then by the first objective) and the items missing a chosen objective. */
export function paretoAnalysis<T>(items: { item: T; values: ObjectiveValues }[], objectives: ObjectiveId[]) {
  if (!objectives.length || new Set(objectives).size !== objectives.length || objectives.some(id => !PARETO_OBJECTIVES.some(o => o.id === id)))
    throw new Error('请选择不重复的比较目标');
  const chosen = objectives.map(id => PARETO_OBJECTIVES.find(o => o.id === id)!);
  const complete = items.filter(entry => objectives.every(id => finite(entry.values[id])));
  const excluded = items.filter(entry => !complete.includes(entry)).map(entry => entry.item);
  const points = complete.map(entry => objectives.map(id => entry.values[id] as number));
  const { rank, dominatedBy } = paretoRanks(points, chosen.map(o => o.direction));
  const first = chosen[0].direction === 'max' ? -1 : 1;
  const rows: ParetoRow<T>[] = complete.map((entry, i) => ({ item: entry.item, values: points[i], rank: rank[i], dominated_by: dominatedBy[i] }))
    .sort((a, b) => a.rank - b.rank || first * (a.values[0] - b.values[0]));
  return { objectives: chosen, rows, excluded };
}
