import { noiseModelId } from '../contracts/scientific-options.mjs';
import type { CapacityAnswer, DataPrior } from './local-compute.ts';
import { scenarioPresetFor } from './scenario-presets.ts';
import {
  DEFAULT_SWEEP_SORT,
  SWEEP_DEFAULT_TITLE,
  SWEEP_METRIC_KEYS,
  SWEEP_RUN_STATUSES,
  normalRegionSet,
  runDeadline,
  runSource,
  sortCombinations,
  sortRuns,
  sweepCapacityCell,
  sweepCombinations,
  sweepSeedsOf,
  sweepShareOf,
  sweepTimeLimitOf,
  type SweepCounts,
  type SweepRecordInput,
  type SweepRegionSet,
  type SweepRun,
  type SweepSort,
  type SweepView,
} from './sweeps.ts';

/** `/2` since 1.0 (phase 4, slice 14): the export names the runs' records by key. Nothing reads it back. */
export const SWEEP_EXPORT_SCHEMA = 'eeg-radius-sweep-export/2';

export type SweepExportMeta = Partial<
  Pick<SweepView, 'title' | 'notes' | 'status' | 'created_at' | 'updated_at' | 'finished_at' | 'counts'>
>;

export const SWEEP_RUNS_CSV_COLUMNS = [
  'run_index',
  'electrode_count',
  'radius_mm',
  'region_mode',
  'region_set',
  'data_prior',
  'seed_index',
  'capacity_verdict',
  'status',
  'deadline_reached',
  'source',
  'record_key',
  ...SWEEP_METRIC_KEYS,
] as const;

export const SWEEP_COMBINATIONS_CSV_COLUMNS = [
  'combination_index',
  'electrode_count',
  'radius_mm',
  'region_mode',
  'region_set',
  'data_prior',
  'capacity_verdict',
  'seeds_completed',
  'seeds_total',
  'seed_indices',
  'record_keys',
  ...SWEEP_METRIC_KEYS.flatMap((metric) => [`${metric}_mean`, `${metric}_min`, `${metric}_max`] as const),
] as const;

function sanitizeCommentValue(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return 'none';
  const cleaned = String(value).replace(/[\r\n;]+/g, ' ').trim();
  return cleaned || 'none';
}

function csvCell(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '';
  const cell = String(value);
  return /[",\r\n]/.test(cell) || cell.trim() !== cell ? `"${cell.replaceAll('"', '""')}"` : cell;
}

/** Machine-readable region-set code independent of display locale. */
export function sweepRegionCode(set: SweepRegionSet | undefined): { mode: string; code: string } {
  if (!set) return { mode: '', code: '' };
  const normal = normalRegionSet(set);
  if (normal.mode === 'preset') {
    return { mode: 'preset', code: normal.mask_codes.join(' + ') };
  }
  return { mode: normal.mode, code: `${normal.mode}:${normal.region_count}` };
}

/** Lossless machine-readable data-prior identifier independent of display locale. */
export function sweepPriorCode(prior: DataPrior | null | undefined): string {
  if (!prior) return 'area_prior';
  const preset = scenarioPresetFor(prior);
  if (preset) return preset.id;
  return `data_prior(rho=${prior.rho},L=${prior.length_mm ?? 0},gain=${prior.region_gain.join('|')})`;
}

/** Machine-readable capacity verdict code (`''` when unjudged at 4 mm or absent). */
export function sweepCapacityVerdictCode(capacity: CapacityAnswer | null | undefined): string {
  const cell = sweepCapacityCell(capacity);
  return cell.kind === 'none' ? '' : cell.kind;
}

/**
 * Saved library record key for a run: non-null only for finished runs (`completed` or `no_layout`)
 * that were not cut by the wall-clock time limit (`deadline_reached`). Planned, running, failed,
 * cancelled, or capacity-refused runs carry pre-computed request hashes that are not in the library.
 */
export function sweepSavedRecordKey(run: Pick<SweepRun, 'status' | 'key' | 'summary' | 'message'>): string | null {
  return (run.status === 'completed' || run.status === 'no_layout') &&
    run.key &&
    /^[a-f0-9]{64}$/.test(run.key) &&
    !runDeadline(run)
    ? run.key
    : null;
}

function countsFromRuns(runs: readonly SweepRun[]): SweepCounts {
  const counts = { total: runs.length } as SweepCounts;
  for (const status of SWEEP_RUN_STATUSES) {
    counts[status] = runs.filter((run) => run.status === status).length;
  }
  return counts;
}

function sweepCommentHeader(
  view: 'runs' | 'combinations',
  input: SweepRecordInput,
  sweepId?: string,
  sort: SweepSort = DEFAULT_SWEEP_SORT,
): string {
  const shared = sweepShareOf(input);
  const seeds = sweepSeedsOf(input);
  const pairs = [
    `schema=${SWEEP_EXPORT_SCHEMA}`,
    `view=${view}`,
    ...(sweepId ? [`sweep_id=${sanitizeCommentValue(sweepId)}`] : []),
    `seeds=${seeds.join('|')}`,
    `noise=${sanitizeCommentValue(noiseModelId(shared.noise_model))}`,
    `allocation=${sanitizeCommentValue(shared.allocation_mode ?? 'balanced')}`,
    `objective=${sanitizeCommentValue(shared.objective_mode ?? 'default')}`,
    `min_spacing_mm=${shared.min_spacing_mm ?? 4}`,
    `time_limit_seconds=${sweepTimeLimitOf(input)}`,
    `sort=${sort.key}:${sort.direction}`,
  ];
  return `# ${pairs.join('; ')}`;
}

export function sweepExportFilename(sweepId: string, kind: 'runs-csv' | 'combinations-csv' | 'json'): string {
  const shortId = (sweepId || 'sweep').replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 8) || 'sweep';
  if (kind === 'runs-csv') return `sweep-${shortId}-runs.csv`;
  if (kind === 'combinations-csv') return `sweep-${shortId}-combinations.csv`;
  return `sweep-${shortId}.json`;
}

/** Exports per-run sweep rows as full-precision CSV in the active table sort order. */
export function exportSweepRunsCsv(
  runs: readonly SweepRun[],
  input: SweepRecordInput,
  options: { sweepId?: string; sort?: SweepSort } = {},
): string {
  const sort = options.sort ?? DEFAULT_SWEEP_SORT;
  const priors = input.data_priors ?? [null];
  const ordered = sortRuns(runs, sort);
  const rows = ordered.map((run) => {
    const region = sweepRegionCode(input.regions[run.axes.region_set]);
    const prior = sweepPriorCode(priors[run.axes.data_prior] ?? null);
    const deadline = runDeadline(run);
    const source = runSource(run) ?? '';
    const recordKey = sweepSavedRecordKey(run) ?? '';
    const cells: (string | number | boolean | null)[] = [
      run.index + 1,
      run.axes.electrode_count,
      run.axes.radius_mm,
      region.mode,
      region.code,
      prior,
      run.axes.seed_index,
      sweepCapacityVerdictCode(run.capacity),
      run.status,
      deadline,
      source,
      recordKey,
      ...SWEEP_METRIC_KEYS.map((key) => run.summary?.[key] ?? null),
    ];
    return cells.map(csvCell).join(',');
  });
  return [
    sweepCommentHeader('runs', input, options.sweepId, sort),
    SWEEP_RUNS_CSV_COLUMNS.join(','),
    ...rows,
  ].join('\n') + '\n';
}

/** Exports multi-seed aggregated combination rows (mean, min, max per metric) as full-precision CSV. */
export function exportSweepCombinationsCsv(
  runs: readonly SweepRun[],
  input: SweepRecordInput,
  options: { sweepId?: string; sort?: SweepSort } = {},
): string {
  const sort = options.sort ?? DEFAULT_SWEEP_SORT;
  const priors = input.data_priors ?? [null];
  const ordered = sortCombinations(sweepCombinations(runs), sort);
  const rows = ordered.map((combo) => {
    const region = sweepRegionCode(input.regions[combo.axes.region_set]);
    const prior = sweepPriorCode(priors[combo.axes.data_prior] ?? null);
    const recordKeys = combo.runs
      .filter((run) => run.status === 'completed')
      .map((run) => sweepSavedRecordKey(run))
      .filter((key): key is string => key !== null)
      .join('|');
    const metricCells = SWEEP_METRIC_KEYS.flatMap((key) => {
      const mean = combo.mean[key];
      const range = combo.range[key];
      return [mean, range ? range[0] : null, range ? range[1] : null];
    });
    const cells: (string | number | boolean | null)[] = [
      combo.index + 1,
      combo.axes.electrode_count,
      combo.axes.radius_mm,
      region.mode,
      region.code,
      prior,
      sweepCapacityVerdictCode(combo.runs[0]?.capacity),
      combo.completed,
      combo.seeds.length,
      combo.seeds.join('|'),
      recordKeys,
      ...metricCells,
    ];
    return cells.map(csvCell).join(',');
  });
  return [
    sweepCommentHeader('combinations', input, options.sweepId, sort),
    SWEEP_COMBINATIONS_CSV_COLUMNS.join(','),
    ...rows,
  ].join('\n') + '\n';
}

/** Exports complete sweep metadata, per-run details, and multi-seed combinations as structured JSON. */
export function exportSweepJson(
  runs: readonly SweepRun[],
  input: SweepRecordInput,
  options: { sweepId?: string; meta?: SweepExportMeta } = {},
): string {
  const meta = options.meta ?? {};
  const priors = input.data_priors ?? [null];
  const seedIndices = sweepSeedsOf(input);
  const orderedRuns = [...runs].sort((a, b) => a.index - b.index);
  const serializedRuns = orderedRuns.map((run) => {
    const region = sweepRegionCode(input.regions[run.axes.region_set]);
    return {
      index: run.index,
      axes: run.axes,
      region_mode: region.mode || null,
      region_set: region.code || null,
      data_prior: sweepPriorCode(priors[run.axes.data_prior] ?? null),
      capacity_verdict: sweepCapacityVerdictCode(run.capacity) || null,
      status: run.status,
      deadline_reached: runDeadline(run),
      source: runSource(run),
      record_key: sweepSavedRecordKey(run),
      message: run.message,
      summary: run.summary,
      submitted_at: run.submitted_at,
      finished_at: run.finished_at,
      wall_seconds: run.wall_seconds,
    };
  });

  const combinations =
    seedIndices.length > 1
      ? sweepCombinations(orderedRuns).map((combo) => {
          const region = sweepRegionCode(input.regions[combo.axes.region_set]);
          const recordKeys = combo.runs
            .filter((run) => run.status === 'completed')
            .map((run) => sweepSavedRecordKey(run))
            .filter((key): key is string => key !== null);
          return {
            index: combo.index,
            axes: combo.axes,
            region_mode: region.mode || null,
            region_set: region.code || null,
            data_prior: sweepPriorCode(priors[combo.axes.data_prior] ?? null),
            capacity_verdict: sweepCapacityVerdictCode(combo.runs[0]?.capacity) || null,
            seeds: combo.seeds,
            completed: combo.completed,
            record_keys: recordKeys,
            mean: combo.mean,
            range: combo.range,
          };
        })
      : undefined;

  return (
    JSON.stringify(
      {
        schema: SWEEP_EXPORT_SCHEMA,
        id: options.sweepId ?? null,
        title: meta.title ?? SWEEP_DEFAULT_TITLE,
        notes: meta.notes ?? '',
        status: meta.status ?? null,
        created_at: meta.created_at ?? null,
        updated_at: meta.updated_at ?? null,
        finished_at: meta.finished_at ?? null,
        input,
        shared_settings: sweepShareOf(input),
        time_limit_seconds: sweepTimeLimitOf(input),
        seed_indices: seedIndices,
        counts: meta.counts ?? countsFromRuns(orderedRuns),
        runs: serializedRuns,
        ...(combinations ? { combinations } : {}),
      },
      null,
      2,
    ) + '\n'
  );
}
