/**
 * Sweeps (plan 0005 slice 11): one request runs the radius search over every combination of electrode count, radius,
 * region set, data prior and search seed index, at most 500 runs, one run at a time through the queue, resumed after a
 * restart. The service (`/api/radius-sweeps`, src/eeglayoutlab/server/radius_sweeps.py) expands, keys and judges the
 * runs; this module builds the input from the design page, reads what the service answers and says how the page shows
 * it.
 *
 * Seeds (plan 0005 slice 12, decision K7): a sweep runs 3 search seeds per combination by default (`seed_indices`
 * [0, 1, 2]), or 1 (seed 0 alone, the input of slice 11, which leaves the member out). With several seeds the table
 * shows one row per combination, the mean over its completed seeds with the minimum and maximum (`sweepCombinations`).
 * It ranks nothing either way: in the prototype the localization score varied between seeds about as much as between
 * neighbouring radii or electrode counts, so combinations whose ranges overlap cannot be told apart.
 *
 * Time limit (batch 3): a sweep may set the runs' time limit (`time_limit_seconds`, 30 to 900 s, left out at the default
 * 135 s), a run option that enters no run request or key. The search stops at a fixed work budget; a run the limit cuts
 * first is flagged in its summary (`deadline_reached`), its result is not saved to the result library, and the table
 * marks it and links neither a layout page nor the design page, which read the library.
 */
import { ELECTRODE_COUNTS, dataPriorLabel, noiseModelLabel, objectiveModeLabel } from '../contracts/scientific-options.mjs';
import type { RadiusSweepInput } from './api-types';
import { DEADLINE_MESSAGE, DEFAULT_TIME_LIMIT_SECONDS, capacityState, inCatalogOrder, timeLimitField, type CapacityAnswer,
  type ComputeRequest, type DataPrior } from './local-compute.ts';
import { layoutHref } from './layout-page.ts';
import { scenarioPresetFor } from './scenario-presets.ts';
import { spacingLabel } from './spacing.ts';
import { DOMAIN_NAMES, MASK_NAMES } from './ui-language.ts';

/** The body of POST /api/radius-sweeps and /preview (RadiusSweepInput of src/eeglayoutlab/schemas/radius_sweep.py). */
export type SweepInput = RadiusSweepInput;
export type SweepRegionSet = SweepInput['regions'][number];
type PresetSet = Extract<SweepRegionSet, { mode: 'preset' }>;
/** The settings every run of a sweep shares, taken from the design page's current search. */
export type SweepShared = Pick<ComputeRequest, 'noise_model' | 'allocation_mode' | 'objective_mode' | 'min_spacing_mm'>;

export const SWEEP_RUN_LIMIT = 500;
export const SWEEP_ELECTRODE_COUNTS: readonly number[] = ELECTRODE_COUNTS;
export const SWEEP_RADII_MM: readonly number[] = Array.from({ length: 14 }, (_, index) => 15 + 5 * index);
export const SWEEP_REGION_SET_LIMIT = 36;
export const SWEEP_PRIOR_LIMIT = 4;
export const SWEEP_TITLE_LIMIT = 200;
export const SWEEP_NOTES_LIMIT = 2000;
/** The service's default title (DEFAULT_TITLE of radius_sweep.py), also the section's heading. */
export const SWEEP_DEFAULT_TITLE = '布局扫描';
export const SWEEP_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
/** Polling of a running sweep: every second, two seconds after a failed read, blocked after three in a row. */
export const SWEEP_POLL_MS = 1000;
export const SWEEP_RETRY_MS = 2000;
export const SWEEP_MAX_FAILURES = 3;
export const SWEEP_PREVIEW_DELAY_MS = 400;

/** The service's TOO_MANY template (radius_sweep.py), so the page refuses as the service would. */
export const sweepTooMany = (count: number) => `组合数为${count}，超过500个上限；请减少取值`;
/** The service's NONE_RUNNABLE (radius_sweeps.py): its preview lists such a sweep (200), its creation refuses it (400). */
export const SWEEP_NONE_RUNNABLE = '所有组合都无法计算（配置无效或超出容量）；请调整取值';
export const SWEEP_EMPTY_AXIS = '每个维度至少选择一个取值。';

export const SWEEP_STATUSES = ['running', 'paused', 'cancelling', 'completed', 'cancelled'] as const;
export type SweepStatus = (typeof SWEEP_STATUSES)[number];
export const SWEEP_RUN_STATUSES = ['invalid', 'refused', 'pending', 'submitted', 'completed', 'no_layout', 'failed', 'timeout', 'cancelled'] as const;
export type SweepRunStatus = (typeof SWEEP_RUN_STATUSES)[number];

export type SweepAxes = { electrode_count: number; radius_mm: number; region_set: number; data_prior: number; seed_index: number };
/** A completed run's scores and geometry, copied from its result (a sweep record never holds results). */
export type SweepSummary = {
  layout_id: string | null;
  electrode_count: number | null;
  field_relative: number | null;
  sensitivity_tail: number | null;
  localization_relative: number | null;
  conditional_global: number | null;
  median_mm: number | null;
  p90_mm: number | null;
  union_area_cm2: number | null;
  common_graph_radius_mm: number | null;
  minimum_chord_distance_mm: number | null;
  elapsed_seconds: number | null;
  /** The run's time limit cut its search (batch 3): the result is not in the result library. Absent in older sweeps. */
  deadline_reached?: boolean;
};
export type SweepRun = {
  index: number;
  axes: SweepAxes;
  request: ComputeRequest | null;
  key: string | null;
  capacity: CapacityAnswer | null;
  status: SweepRunStatus;
  message: string | null;
  receipt_id: string | null;
  cached: boolean;
  worker_reused: boolean | null;
  summary: SweepSummary | null;
  submitted_at: string | null;
  finished_at: string | null;
  wall_seconds: number | null;
};
export type SweepCounts = { total: number } & Record<SweepRunStatus, number>;
export type SweepError = { code: string; message: string };
/** The run in the queue: its receipt's status, and the stage, progress and message its job reports (null before it starts). */
export type SweepCurrent = {
  index: number; receipt_id: string; status: 'queued' | 'running' | 'cancelling'; stage: string | null; progress: number | null; message: string | null;
};
/** The canonical input a sweep keeps (without its title and notes). */
export type SweepRecordInput = Omit<SweepInput, 'title' | 'notes'>;
export type SweepView = {
  schema: string;
  id: string;
  title: string;
  notes: string;
  status: SweepStatus;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  revision: number;
  input: SweepRecordInput;
  last_error: SweepError | null;
  runs: SweepRun[];
  counts: SweepCounts;
  current: SweepCurrent | null;
};
export type SweepListEntry =
  | { id: string; title: string; status: SweepStatus; created_at: string; updated_at: string; finished_at: string | null; counts: SweepCounts; last_error: SweepError | null }
  | { id: string; status: 'unreadable' };
export type SweepPreviewRun = {
  index: number;
  axes: SweepAxes;
  request: ComputeRequest | null;
  key: string | null;
  capacity: CapacityAnswer | null;
  status: 'invalid' | 'refused' | 'pending';
  message: string | null;
  stored: boolean;
};
export type SweepPreview = {
  input: SweepInput;
  counts: { total: number; invalid: number; refused: number; pending: number; stored: number };
  runs: SweepPreviewRun[];
};

// --- The input ------------------------------------------------------------------------------------------------------

/** How many search seeds a sweep runs per combination (plan 0005 slice 12): seed 0 alone, or seeds 0 to 2. */
export const SWEEP_SEED_CHOICES = [1, 3] as const;
export type SweepSeedChoice = (typeof SWEEP_SEED_CHOICES)[number];
export const DEFAULT_SWEEP_SEEDS: SweepSeedChoice = 3;
/** The seed indices of a seed choice: 0 to n − 1. */
export const sweepSeedIndices = (seeds: SweepSeedChoice) => Array.from({ length: seeds }, (_, index) => index);
export const SWEEP_SEED_LABELS: Record<SweepSeedChoice, string> = { 1: '1（种子0）', 3: '3（种子0–2）' };

/** The axes the visitor chooses; the shared settings come from the design page when the input is built. */
export type SweepDraft = {
  electrodeCounts: number[];
  radii: number[];
  regions: SweepRegionSet[];
  priors: (DataPrior | null)[];
  seeds: SweepSeedChoice;
  title: string;
  notes: string;
};

const sortedUnique = (values: readonly number[]) => [...new Set(values)].sort((a, b) => a - b);

/** A region set in the service's normalized form: a preset's masks in catalog order (decision K6), repeats kept. */
export function normalRegionSet(set: SweepRegionSet): SweepRegionSet {
  if (set.mode === 'preset') {
    const masks = inCatalogOrder(set.mask_codes);
    return { mode: 'preset', region_count: masks.length as PresetSet['region_count'], mask_codes: masks as PresetSet['mask_codes'] };
  }
  return { mode: set.mode, region_count: set.region_count };
}
/** The region set of one radius search request. */
export function regionSetOf(request: ComputeRequest): SweepRegionSet {
  const region_count = request.region_count as NonNullable<SweepRegionSet['region_count']>;
  return normalRegionSet(request.mode === 'preset'
    ? { mode: 'preset', region_count, mask_codes: (request.mask_codes ?? []) as PresetSet['mask_codes'] }
    : { mode: request.mode, region_count });
}
export const regionSetKey = (set: SweepRegionSet) => JSON.stringify(normalRegionSet(set));
const priorKey = (prior: DataPrior | null) => JSON.stringify(prior);

/** The settings of the page's search that every run shares, in the order the canonical request keeps them. */
export function sweepShared(request: ComputeRequest): SweepShared {
  return {
    ...(request.noise_model ? { noise_model: request.noise_model } : {}),
    ...(request.allocation_mode ? { allocation_mode: request.allocation_mode } : {}),
    ...(request.objective_mode ? { objective_mode: request.objective_mode } : {}),
    ...(request.min_spacing_mm ? { min_spacing_mm: request.min_spacing_mm } : {}),
  };
}

/**
 * A new sweep's axes, prefilled with the page's current search: its K, radius, region set and prior, and 3 search seeds.
 * The page's own seed index is not an axis: a sweep's seeds come from its draft.
 */
export function sweepDraftFrom(request: ComputeRequest): SweepDraft {
  return {
    electrodeCounts: [request.electrode_count ?? 64], radii: [request.radius_mm], regions: [regionSetOf(request)],
    priors: [request.data_prior ?? null], seeds: DEFAULT_SWEEP_SEEDS, title: '', notes: '',
  };
}

/**
 * The body of a sweep: sorted axes, region sets and priors as listed, the seed indices, the shared settings last. A
 * shared noise model allows only the area prior (a data prior carries its own noise), so the prior list is then left
 * out; the area prior alone ([null]) is the default and also left out. Seed 0 alone is the default as well and left
 * out, so a one-seed sweep sends the input of slice 11; 3 seeds send `seed_indices` [0, 1, 2] (plan 0005 slice 12).
 */
export function sweepInput(draft: SweepDraft, shared: SweepShared): SweepInput {
  const title = draft.title.trim(), notes = draft.notes.trim();
  const priors = shared.noise_model ? [null] : draft.priors;
  return {
    ...(title ? { title } : {}),
    ...(notes ? { notes } : {}),
    electrode_counts: sortedUnique(draft.electrodeCounts) as SweepInput['electrode_counts'],
    radii_mm: sortedUnique(draft.radii) as SweepInput['radii_mm'],
    regions: draft.regions.map(normalRegionSet),
    ...(priors.length === 1 && priors[0] === null ? {} : { data_priors: priors }),
    ...(draft.seeds === 1 ? {} : { seed_indices: sweepSeedIndices(draft.seeds) as SweepInput['seed_indices'] }),
    ...shared,
  };
}

/** The number of combinations: the product of the axes (the service's limit counts the same, before capacity). */
export function sweepRunCount(input: Pick<SweepInput, 'electrode_counts' | 'radii_mm' | 'regions' | 'data_priors' | 'seed_indices'>) {
  return input.electrode_counts.length * input.radii_mm.length * input.regions.length *
    (input.data_priors?.length ?? 1) * (input.seed_indices?.length ?? 1);
}

/** What the preview asks: the input without its title, notes and time limit, which do not change the runs. */
export function previewBody(input: SweepInput): SweepInput {
  const { title: _title, notes: _notes, time_limit_seconds: _limit, ...body } = input;
  return body;
}

/** A sweep's body with the runs' time limit (batch 3): the member last, and left out at the default. */
export function sweepWithTimeLimit(input: SweepInput, limit: number): SweepInput {
  const { time_limit_seconds: _limit, ...body } = input;
  return { ...body, ...timeLimitField(limit) };
}
/** The time limit a sweep's runs use, in seconds (absent: the default 135). */
export const sweepTimeLimitOf = (input: Pick<SweepRecordInput, 'time_limit_seconds'>) => input.time_limit_seconds ?? DEFAULT_TIME_LIMIT_SECONDS;
export const SWEEP_TIME_LIMIT_NOTE = '每个组合的时间上限，只作保险：搜索在固定计算量处停止；达到上限的组合结果不保存到结果库，表格中会标出。';
/** The mark of a run the time limit cut. */
export const SWEEP_DEADLINE_MARK = '已达到时间上限：结果未保存到结果库';
/**
 * Whether the run's time limit cut its search: its summary says so (a summary without the member is an older run, which
 * it did not), or, for a finished run without a summary (a cut `no_layout` run), its message is the service's
 * `DEADLINE_MESSAGE`.
 */
export const runDeadline = (run: Pick<SweepRun, 'status' | 'summary' | 'message'>) => (run.summary
  ? run.summary.deadline_reached === true
  : (run.status === 'completed' || run.status === 'no_layout') && run.message === DEADLINE_MESSAGE);

/** Why the service would refuse to create a previewed sweep: no combination it can compute (all invalid or refused). */
export const previewRefusal = (preview: Pick<SweepPreview, 'counts'>) => (preview.counts.pending === 0 ? SWEEP_NONE_RUNNABLE : null);

/** Why a sweep cannot be created yet, or null. */
export function sweepBlock(count: number, previewRefusal: string | null = null) {
  if (count === 0) return SWEEP_EMPTY_AXIS;
  if (count > SWEEP_RUN_LIMIT) return sweepTooMany(count);
  return previewRefusal;
}

export const toggleValue = (values: readonly number[], value: number) =>
  values.includes(value) ? values.filter((item) => item !== value) : sortedUnique([...values, value]);
export const addRegionSet = (sets: readonly SweepRegionSet[], set: SweepRegionSet) =>
  sets.length >= SWEEP_REGION_SET_LIMIT || sets.some((item) => regionSetKey(item) === regionSetKey(set)) ? [...sets] : [...sets, normalRegionSet(set)];
export const addPrior = (priors: readonly (DataPrior | null)[], prior: DataPrior | null) =>
  priors.length >= SWEEP_PRIOR_LIMIT || priors.some((item) => priorKey(item) === priorKey(prior)) ? [...priors] : [...priors, prior];
export const hasRegionSet = (sets: readonly SweepRegionSet[], set: SweepRegionSet) => sets.some((item) => regionSetKey(item) === regionSetKey(set));
export const hasPrior = (priors: readonly (DataPrior | null)[], prior: DataPrior | null) => priors.some((item) => priorKey(item) === priorKey(prior));

// --- Labels ---------------------------------------------------------------------------------------------------------

/** A region set's short label: a preset's mask codes in catalog order, or the free mode with its region count. */
export function regionSetLabel(set: SweepRegionSet) {
  const normal = normalRegionSet(set);
  if (normal.mode === 'preset') return normal.mask_codes.join(' + ');
  return `${normal.mode === 'whole_surface' ? DOMAIN_NAMES.whole : DOMAIN_NAMES.lowHair} · ${normal.region_count}区`;
}
/** A region set's long label: the names of its masks. */
export function regionSetTitle(set: SweepRegionSet) {
  const normal = normalRegionSet(set);
  return normal.mode === 'preset' ? normal.mask_codes.map((code) => MASK_NAMES[code] ?? code).join(' + ') : regionSetLabel(normal);
}
export const AREA_PRIOR_LABEL = '面积先验';
/** A prior's label: the area prior, a scenario preset whose prior it equals, or the data prior with its noise. */
export function priorLabel(prior: DataPrior | null | undefined) {
  if (!prior) return AREA_PRIOR_LABEL;
  return scenarioPresetFor(prior)?.label ?? dataPriorLabel(prior);
}
/** The shared settings of a sweep, one label each (the defaults named, so the page says what every run uses). */
export function sharedLabels(shared: SweepShared) {
  return [
    noiseModelLabel(shared.noise_model),
    shared.allocation_mode === 'adaptive' ? '跨区自适应配额' : '各区均分（默认）',
    objectiveModeLabel(shared.objective_mode) || '下尾极小极大（默认）',
    spacingLabel(shared.min_spacing_mm ?? 4),
  ];
}
export const sweepShareOf = (input: SweepRecordInput): SweepShared => ({
  ...(input.noise_model ? { noise_model: input.noise_model } : {}),
  ...(input.allocation_mode ? { allocation_mode: input.allocation_mode } : {}),
  ...(input.objective_mode ? { objective_mode: input.objective_mode } : {}),
  ...(input.min_spacing_mm ? { min_spacing_mm: input.min_spacing_mm } : {}),
});

export const SWEEP_STATUS_LABELS: Record<SweepStatus | 'unreadable', string> = {
  running: '扫描运行中', paused: '扫描已暂停', cancelling: '正在取消扫描', completed: '扫描已完成', cancelled: '扫描已取消',
  unreadable: '扫描记录无法读取',
};
export const SWEEP_RUN_STATUS_LABELS: Record<SweepRunStatus, string> = {
  invalid: '配置无效', refused: '超出容量', pending: '待运行', submitted: '已提交', completed: '已完成',
  no_layout: '未找到布局', failed: '失败', timeout: '超时', cancelled: '已取消',
};
export const SWEEP_CURRENT_LABELS: Record<SweepCurrent['status'], string> = { queued: '排队中', running: '运行中', cancelling: '正在取消' };
export const sweepStatusLabel = (status: string) => SWEEP_STATUS_LABELS[status as SweepStatus] ?? status;
export const runStatusLabel = (status: string) => SWEEP_RUN_STATUS_LABELS[status as SweepRunStatus] ?? status;

/** What the page shows of one run's capacity answer: a dash at 4 mm (never judged) or for an invalid run. */
export type SweepCapacityCell = { kind: 'none' | 'unavailable' | 'regions_fit' | 'uncertain' } | { kind: 'refused'; message: string };
export const CAPACITY_CELL_LABELS = {
  none: '—', unavailable: '无容量表', regions_fit: '各区单独可容纳', uncertain: '容量不确定', refused: '超出容量上界',
} as const;
export function sweepCapacityCell(capacity: CapacityAnswer | null | undefined): SweepCapacityCell {
  if (!capacity) return { kind: 'none' };
  const state = capacityState(capacity);
  if (state.phase !== 'ready') return capacity.spacing_mm === 4 ? { kind: 'none' } : { kind: 'unavailable' };
  const { verdict, message } = state.answer;
  return verdict === 'refused' ? { kind: 'refused', message: message! } : { kind: verdict! };
}

/** Where a run's result came from: the cache, a warm worker, or a fresh one; null before it ends. */
export type SweepRunSource = 'cache' | 'reused' | 'fresh';
export const RUN_SOURCE_LABELS: Record<SweepRunSource, string> = { cache: '已存结果', reused: '复用进程', fresh: '新进程' };
export function runSource(run: Pick<SweepRun, 'cached' | 'worker_reused' | 'status'>): SweepRunSource | null {
  if (!['completed', 'no_layout'].includes(run.status)) return null;
  if (run.cached) return 'cache';
  return run.worker_reused === true ? 'reused' : run.worker_reused === false ? 'fresh' : null;
}

/** The buttons of a sweep: cancel a running one, resume or cancel a paused one, delete an ended or damaged one. */
export type SweepAction = 'cancel' | 'resume' | 'delete';
export function sweepActions(status: SweepStatus | 'unreadable'): SweepAction[] {
  if (status === 'running') return ['cancel'];
  if (status === 'paused') return ['resume', 'cancel'];
  return status === 'completed' || status === 'cancelled' || status === 'unreadable' ? ['delete'] : [];
}
export const sweepRunning = (status: string | undefined) => status === 'running' || status === 'cancelling';

/** Runs that have ended, of the runs the sweep can compute (not invalid, not refused). */
export function sweepProgress(counts: SweepCounts) {
  const done = counts.completed + counts.no_layout + counts.failed + counts.timeout + counts.cancelled;
  return { done, runnable: Math.max(0, counts.total - counts.invalid - counts.refused) };
}

// --- The table ------------------------------------------------------------------------------------------------------

export const SWEEP_SORT_KEYS = ['index', 'electrode_count', 'radius_mm', 'field_relative', 'sensitivity_tail', 'localization_relative',
  'conditional_global', 'median_mm', 'union_area_cm2', 'minimum_chord_distance_mm', 'elapsed_seconds'] as const;
export type SweepSortKey = (typeof SWEEP_SORT_KEYS)[number];
export type SweepSort = { key: SweepSortKey; direction: 'ascending' | 'descending' };
export const DEFAULT_SWEEP_SORT: SweepSort = { key: 'index', direction: 'ascending' };

export function runValue(run: SweepRun, key: SweepSortKey): number | null {
  if (key === 'index') return run.index;
  if (key === 'electrode_count' || key === 'radius_mm') return run.axes[key];
  const value = run.summary?.[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}
/** Runs sorted by one numeric column; runs without a value come last either way, ties keep the index order. */
export function sortRuns(runs: readonly SweepRun[], sort: SweepSort = DEFAULT_SWEEP_SORT): SweepRun[] {
  const sign = sort.direction === 'ascending' ? 1 : -1;
  return [...runs].sort((a, b) => {
    const x = runValue(a, sort.key), y = runValue(b, sort.key);
    if (x === null || y === null) return x === y ? a.index - b.index : x === null ? 1 : -1;
    return sign * (x - y) || a.index - b.index;
  });
}
/** The next sort after a click on a column: the other direction on the same column, else ascending. */
export const nextSort = (sort: SweepSort, key: SweepSortKey): SweepSort =>
  sort.key === key ? { key, direction: sort.direction === 'ascending' ? 'descending' : 'ascending' } : { key, direction: 'ascending' };

/** The seed indices a sweep runs per combination (absent: seed 0 alone). */
export const sweepSeedsOf = (input: Pick<SweepRecordInput, 'seed_indices'>): number[] => [...(input.seed_indices ?? [0])];

/** The numeric scores of a run's summary that a combination averages over its seeds (plan 0005 slice 12). */
export const SWEEP_METRIC_KEYS = ['field_relative', 'sensitivity_tail', 'localization_relative', 'conditional_global', 'median_mm', 'p90_mm',
  'union_area_cm2', 'minimum_chord_distance_mm', 'elapsed_seconds'] as const;
export type SweepMetricKey = (typeof SWEEP_METRIC_KEYS)[number];
export type CombinationAxes = Omit<SweepAxes, 'seed_index'>;
/**
 * One combination of a sweep with several seeds: its axes without the seed index, its runs by seed index, how many of
 * them completed, and per score the mean over the completed runs that have it (summed in seed order, divided by their
 * number) with its [min, max]; both null when no completed run has the score. `index` is its first run's.
 */
export type SweepCombination = {
  index: number;
  axes: CombinationAxes;
  runs: SweepRun[];
  seeds: number[];
  completed: number;
  mean: Record<SweepMetricKey, number | null>;
  range: Record<SweepMetricKey, [number, number] | null>;
};
const combinationAxes = (axes: SweepAxes): CombinationAxes =>
  ({ electrode_count: axes.electrode_count, radius_mm: axes.radius_mm, region_set: axes.region_set, data_prior: axes.data_prior });

/** A sweep's runs grouped by their axes without the seed index, in the order of each group's first run. */
export function sweepCombinations(runs: readonly SweepRun[]): SweepCombination[] {
  const groups = new Map<string, SweepRun[]>();
  for (const run of [...runs].sort((a, b) => a.index - b.index)) {
    const key = JSON.stringify(combinationAxes(run.axes));
    groups.set(key, [...(groups.get(key) ?? []), run]);
  }
  return [...groups.values()].map((group) => {
    const members = [...group].sort((a, b) => a.axes.seed_index - b.axes.seed_index || a.index - b.index);
    const completed = members.filter((run) => run.status === 'completed');
    const mean = {} as SweepCombination['mean'], range = {} as SweepCombination['range'];
    for (const key of SWEEP_METRIC_KEYS) {
      const values = completed.map((run) => run.summary?.[key]).filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
      mean[key] = values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
      range[key] = values.length ? [Math.min(...values), Math.max(...values)] : null;
    }
    return { index: group[0].index, axes: combinationAxes(group[0].axes), runs: members, seeds: members.map((run) => run.axes.seed_index),
      completed: completed.length, mean, range };
  });
}

export function combinationValue(combination: SweepCombination, key: SweepSortKey): number | null {
  if (key === 'index') return combination.index;
  if (key === 'electrode_count' || key === 'radius_mm') return combination.axes[key];
  return combination.mean[key];
}
/** Combinations sorted by one column: the axes, else the mean; missing means come last either way, as `sortRuns`. */
export function sortCombinations(combinations: readonly SweepCombination[], sort: SweepSort = DEFAULT_SWEEP_SORT): SweepCombination[] {
  const sign = sort.direction === 'ascending' ? 1 : -1;
  return [...combinations].sort((a, b) => {
    const x = combinationValue(a, sort.key), y = combinationValue(b, sort.key);
    if (x === null || y === null) return x === y ? a.index - b.index : x === null ? 1 : -1;
    return sign * (x - y) || a.index - b.index;
  });
}
/** A combination's status: its completed seeds of all its seeds. */
export const combinationStatusLine = (combination: Pick<SweepCombination, 'completed' | 'seeds'>) => `${combination.completed}/${combination.seeds.length}个种子`;

/**
 * A run's links: its layout's page (a completed run's record, by its key) and the design page restoring its search
 * (completed or no layout), which keeps the sweep open. A run the time limit cut has neither (batch 3): both pages read
 * the result library, which does not keep its result.
 */
export function runLinks(run: Pick<SweepRun, 'status' | 'key' | 'summary' | 'message'>, ar: number, sweepId?: string) {
  const key = run.key && /^[a-f0-9]{64}$/.test(run.key) && !runDeadline(run) ? run.key : null;
  const design = key && (run.status === 'completed' || run.status === 'no_layout')
    ? `/design?saved=${key}&ar=${ar}${sweepId ? `&sweep=${sweepId}` : ''}` : null;
  return { layout: key && run.status === 'completed' && run.summary ? layoutHref({ id: key }, ar) : null, design };
}

/**
 * A combination's links (plan 0005 slice 12): each completed seed's layout page, in seed order, and the design page of
 * its seed-0 run (else of its first seed that has one), which restores the combination's search.
 */
export function combinationLinks(combination: Pick<SweepCombination, 'runs'>, ar: number, sweepId?: string) {
  const links = combination.runs.map((run) => ({ seed: run.axes.seed_index, ...runLinks(run, ar, sweepId) }));
  return {
    layouts: links.flatMap(({ seed, layout }) => (layout ? [{ seed, href: layout }] : [])),
    design: (links.find((link) => link.seed === 0 && link.design) ?? links.find((link) => link.design))?.design ?? null,
  };
}

export const sweepPercent = (value: number | null | undefined) =>
  typeof value === 'number' && Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : '—';
export const sweepNumber = (value: number | null | undefined, digits = 1) =>
  typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';

// --- What the service answers ---------------------------------------------------------------------------------------

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const count = (value: unknown) => Number.isInteger(value) && (value as number) >= 0;
function isRun(value: unknown, index: number, statuses: readonly string[]) {
  return isObject(value) && value.index === index && isObject(value.axes) && statuses.includes(String(value.status)) &&
    (value.key === null || typeof value.key === 'string') && (value.message === null || typeof value.message === 'string') &&
    (value.capacity === null || isObject(value.capacity));
}
/** A sweep view the page can show: its id, a known status, integer revision and counts, runs indexed 0…n−1. */
export function isSweepView(value: unknown, id?: string): value is SweepView {
  if (!isObject(value) || typeof value.id !== 'string' || !SWEEP_ID.test(value.id) || (id !== undefined && value.id !== id)) return false;
  if (!(SWEEP_STATUSES as readonly string[]).includes(String(value.status)) || !Number.isInteger(value.revision) || typeof value.title !== 'string') return false;
  if (!isObject(value.input) || !Array.isArray(value.input.regions) || !Array.isArray(value.runs) || !isObject(value.counts)) return false;
  if (!['total', ...SWEEP_RUN_STATUSES].every((name) => count((value.counts as Record<string, unknown>)[name]))) return false;
  return value.runs.every((run, index) => isRun(run, index, SWEEP_RUN_STATUSES) &&
    (run.summary === null || isObject(run.summary)) && typeof run.cached === 'boolean');
}
export function isSweepPreview(value: unknown): value is SweepPreview {
  return isObject(value) && isObject(value.counts) && ['total', 'invalid', 'refused', 'pending', 'stored'].every((name) => count((value.counts as Record<string, unknown>)[name])) &&
    Array.isArray(value.runs) && value.runs.every((run, index) => isRun(run, index, ['invalid', 'refused', 'pending']) && typeof run.stored === 'boolean');
}
export function isSweepList(value: unknown): value is { schema: string; sweeps: SweepListEntry[] } {
  return isObject(value) && Array.isArray(value.sweeps) && value.sweeps.every((entry) => isObject(entry) && typeof entry.id === 'string' &&
    (entry.status === 'unreadable' || ((SWEEP_STATUSES as readonly string[]).includes(String(entry.status)) && typeof entry.title === 'string' && isObject(entry.counts))));
}
/** A sweep's row in the list, from its view. */
export function sweepEntry(view: SweepView): SweepListEntry {
  return { id: view.id, title: view.title, status: view.status, created_at: view.created_at, updated_at: view.updated_at,
    finished_at: view.finished_at, counts: view.counts, last_error: view.last_error };
}
