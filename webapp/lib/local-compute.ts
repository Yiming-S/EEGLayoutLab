import type { DomainMode, RecordedLayout } from '../../contracts/layout';
import { normalizeDesignHeadIds, normalizeSpacing } from '../contracts/scientific-options.mjs';
import type { DataPriorRequest, HeadSearchProvenance } from './api-types';
import type { NondefaultSpacingMm } from './spacing';

export type ComputeRequest = {
  region_count: number;
  radius_mm: number;
  mode: DomainMode;
  mask_codes?: string[];
  /** Optional search noise model; absent means independent equal noise. */
  noise_model?: SearchNoiseModel;
  /** Optional data-derived source prior and noise (eeg-data-prior/1 request value); replaces noise_model. */
  data_prior?: DataPrior;
  /** Optional multi-region electrode quota mode; absent means balanced K/R default. */
  allocation_mode?: 'adaptive';
  /** Optional search objective mode; absent means min(field, sensitivity) default. */
  objective_mode?: 'composite' | 'field';
  /** Optional total electrode count; absent means 64 default. */
  electrode_count?: 8 | 12 | 16 | 24 | 32 | 48;
  /** Minimum chord distance between electrode centres in hundredths of a millimetre; absent means 4 mm. */
  min_spacing_mm?: NondefaultSpacingMm;
  /** Optional index of the search seed and localization noise stream, 1 to 9 (plan 0005 slice 12); absent means 0. */
  seed_index?: number;
  /**
   * Optional head the search scores on (plan 0005 slice 15): a package of the scientific root or a ready personal head
   * of the workspace; absent means the Ernie template head unless design_head_ids is set. Never with a data prior.
   */
  head_id?: string;
  /** At least two design heads that jointly constrain and score a common layout; exclusive with head_id and data_prior. */
  design_head_ids?: string[];
};
/** Region gains in DATA_PRIOR_REGIONS order and the fitted noise correlation (eeg-data-prior/1 request value). */
export type DataPrior = DataPriorRequest;
export type SearchNoiseModel = { kind: 'spatial'; rho: 0.5; length_mm: 10 | 20 | 40 };
export type ComputedLayout = RecordedLayout;
export type ComputeResult = {
  status: 'completed' | 'no_layout';
  request: ComputeRequest;
  layout?: ComputedLayout | null;
  metrics?: {
    field_relative: number | null;
    field_absolute: number | null;
    reference_field_absolute: number | null;
    sensitivity_tail: number | null;
    localization_relative: number | null;
    conditional_global: number | null;
    median_mm: number | null;
    p90_mm: number | null;
    reference_median_mm: number | null;
  } | null;
  geometry?: {
    common_graph_radius_mm: number;
    union_area_cm2: number;
    minimum_chord_distance_mm: number;
    union_connected_component_count: number;
  } | null;
  /** The worker's provenance; a search on another head adds `head_search` (plan 0005 slice 15). */
  provenance?: { head_search?: HeadSearchProvenance } & Record<string, unknown>;
  /** The worker's diagnostics; since batch 3 `search_stop` says where the search stopped. */
  diagnostics?: { search_stop?: SearchStop } & Record<string, unknown>;
};
/**
 * Where a radius search stopped (batch 3, `diagnostics.search_stop`): the work it did, the fixed work budget, whether it
 * reached that budget or the run's time limit first, and that time limit in seconds (a run option, not part of the key).
 */
export type SearchStop = {
  work_units: number;
  work_budget_units: number;
  budget_reached: boolean;
  deadline_reached: boolean;
  time_limit_seconds: number;
};
export type ComputeJob = {
  id: string;
  /** Server FIFO position while queued; 1 means next to start. */
  queue_position?: number;
  key: string;
  request: ComputeRequest;
  status: 'queued' | 'running' | 'cancelling' | 'completed' | 'no_layout' | 'failed' | 'cancelled' | 'timeout';
  stage: string;
  progress: number;
  message: string;
  result: ComputeResult | null;
  cached?: boolean;
  source?: 'local_cache' | 'local_compute';
};
export type ComputeHealth = {
  available: boolean;
  token: string;
  supported_masks: string[];
  active_job: ComputeJob | null;
  maintenance?: boolean;
};

/**
 * The run's time limit (batch 3): a wall-clock safety net of 30 to 900 whole seconds, 135 by default, beside the search's
 * fixed work budget. It is a run option, never part of the request or its key: a submission carries it as
 * `time_limit_seconds`, the last member, only when it is not the default, and a lookup never carries it. A result the
 * limit cut (`deadline_reached`) depends on the machine: the job shows it, but it is not saved to the result library.
 * Each viewer's choice is kept in this browser (`TIME_LIMIT_STORAGE_KEY`), never on the service.
 */
export const DEFAULT_TIME_LIMIT_SECONDS = 135;
export const TIME_LIMIT_RANGE_SECONDS = [30, 900] as const;
export const TIME_LIMIT_STEP_SECONDS = 5;
export const TIME_LIMIT_STORAGE_KEY = 'eeglayoutlab.timeLimitSeconds';
/** The window event `storeTimeLimit` sends, so every field of the page shows the stored limit (`storage` covers other tabs). */
export const TIME_LIMIT_EVENT = 'eeglayoutlab:time-limit';
/** Whether a value is a time limit the service takes: an integer from 30 to 900. */
export const isTimeLimit = (value: unknown): value is number =>
  Number.isInteger(value) && (value as number) >= TIME_LIMIT_RANGE_SECONDS[0] && (value as number) <= TIME_LIMIT_RANGE_SECONDS[1];
/** The member a submission carries for a time limit: none at the default (or for a value the service refuses). */
export const timeLimitField = (limit: number): { time_limit_seconds?: number } =>
  (isTimeLimit(limit) && limit !== DEFAULT_TIME_LIMIT_SECONDS ? { time_limit_seconds: limit } : {});
/** A time limit typed in a field: its whole number of seconds when it is 30 to 900, else null. */
export function parseTimeLimit(text: string): number | null {
  const value = text.trim() === '' ? NaN : Number(text);
  return isTimeLimit(value) ? value : null;
}
/** This viewer's time limit, as stored in this browser; the default when none is stored or storage is unavailable. */
export function readTimeLimit(): number {
  try {
    const stored = localStorage.getItem(TIME_LIMIT_STORAGE_KEY);
    const value = stored === null ? NaN : Number(stored);
    return isTimeLimit(value) ? value : DEFAULT_TIME_LIMIT_SECONDS;
  } catch { return DEFAULT_TIME_LIMIT_SECONDS; }
}
/** Keeps this viewer's time limit in this browser (the default is removed) and tells the page; storage that fails is ignored. */
export function storeTimeLimit(limit: number) {
  try {
    if (!isTimeLimit(limit) || limit === DEFAULT_TIME_LIMIT_SECONDS) localStorage.removeItem(TIME_LIMIT_STORAGE_KEY);
    else localStorage.setItem(TIME_LIMIT_STORAGE_KEY, String(limit));
  } catch { /* storage is optional */ }
  try { window.dispatchEvent(new Event(TIME_LIMIT_EVENT)); } catch { /* no window (server render, tests) */ }
}
/**
 * The body of a submission (`POST /api/local-compute/jobs`): the request as the service keys it (`requestKey`), and a
 * time limit other than the default as its last member. A lookup sends `requestKey` alone.
 */
export function submissionBody(request: ComputeRequest, limit: number = DEFAULT_TIME_LIMIT_SECONDS) {
  const field = timeLimitField(limit);
  return field.time_limit_seconds === undefined ? requestKey(request)
    : JSON.stringify({ ...(JSON.parse(requestKey(request)) as Record<string, unknown>), ...field });
}
/** Whether the run's time limit cut a result's search (it is not saved to the result library). */
export const deadlineReached = (result: Pick<ComputeResult, 'diagnostics'> | null | undefined) =>
  result?.diagnostics?.search_stop?.deadline_reached === true;
/** The message of a radius job, receipt or sweep run whose time limit cut its search (`jobs.kinds.DEADLINE_MESSAGE`). */
export const DEADLINE_MESSAGE = '已达到时间上限：结果为截至此时的最佳布局，未写入结果库；可提高时间上限后重新提交';
/**
 * Whether the run's time limit cut a finished job's search, with a layout or without one (`no_layout`): by its result's
 * `search_stop`, or by its message where a view carries no result. Nothing of it is in the result library, so nothing
 * links to it as a saved record.
 */
export const jobDeadlineReached = (job: Pick<ComputeJob, 'status' | 'message'> & { result?: ComputeResult | null } | null | undefined) =>
  !!job && (job.status === 'completed' || job.status === 'no_layout') && (deadlineReached(job.result) || job.message === DEADLINE_MESSAGE);

/** The service's mask catalog order (MASK_CODES of the radius-search format). */
export const MASK_ORDER = ['PL', 'PR', 'AL', 'AR', 'FL', 'FM', 'FR', 'OL', 'OR'] as const;
/**
 * Masks in catalog order, repeats kept (plan 0005, decision K6): the service keys and computes PR+PL as PL+PR, and
 * the region indices of its result follow that order. Unknown codes keep their place after the known ones.
 */
export function inCatalogOrder(masks: readonly string[]): string[] {
  const rank = (code: string) => { const index = (MASK_ORDER as readonly string[]).indexOf(code); return index < 0 ? MASK_ORDER.length : index; };
  return masks.map((code, index) => ({ code, index })).sort((a, b) => rank(a.code) - rank(b.code) || a.index - b.index).map(({ code }) => code);
}

/**
 * The search seed index (plan 0005 slice 12, decision K7): 0 to 9, the index of the radius search's seed and of its
 * localization noise stream. 0 is the default and is left out of a request, so a request of before keeps its bytes and
 * its key; 1 to 9 are kept as the request's last member.
 */
export const SEED_INDICES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9] as const;
export const DEFAULT_SEED_INDEX = 0;
const nondefaultSeed = (value: unknown): value is number => Number.isInteger(value) && (value as number) >= 1 && (value as number) <= 9;
/** The member a request carries for a seed index: none at 0 (or anything but 1 to 9), else `seed_index`. */
export const seedField = (seed: number): { seed_index?: number } => (nondefaultSeed(seed) ? { seed_index: seed } : {});
/** The seed index of a request or record request: its `seed_index` when it is 1 to 9, else 0. */
export const requestSeedIndex = (request: { seed_index?: unknown } | null | undefined): number =>
  nondefaultSeed(request?.seed_index) ? request.seed_index : DEFAULT_SEED_INDEX;
/** The design page's `seed` address parameter: an integer 0 to 9; anything else is ignored (the default 0). */
export function parseSeedParam(value: string | null): number {
  return value !== null && /^\d$/.test(value) ? Number(value) : DEFAULT_SEED_INDEX;
}
/** A seed index's short label, as titles and the design page show it (none at 0). */
export const seedLabel = (seed: number) => `搜索种子${seed}`;

/**
 * The head of a search (plan 0005 slice 15): '' is the Ernie template head, the default, left out of a request so that
 * every request of before keeps its bytes and key; any other value is a head id, the request's last member. The
 * service's pattern (`[a-z0-9]+(?:[_-][a-z0-9]+)*`, at most 40 characters) covers the packages of the scientific root
 * (`ixi002`, `ernie_xh`) and the personal heads (`personal-` and 12 hex digits).
 */
export const HEAD_ID = /^[a-z0-9]+(?:[_-][a-z0-9]+)*$/;
export const HEAD_ID_LIMIT = 40;
export const isHeadId = (value: unknown): value is string => typeof value === 'string' && value.length <= HEAD_ID_LIMIT && HEAD_ID.test(value);
/** The member a request carries for a head: none for Ernie (''), else `head_id`. */
export const headField = (head: string): { head_id?: string } => (head ? { head_id: head } : {});
/** The sorted design head set carried in a shared layout request. */
export function designHeadField(heads: readonly string[]): { design_head_ids: string[] } {
  return { design_head_ids: normalizeDesignHeadIds(heads)! };
}
/** The design page's `head` address parameter: absent or empty is Ernie (''), a head id is kept, anything else is null (invalid). */
export function parseHeadParam(value: string | null): string | null {
  if (value === null || value === '') return '';
  return isHeadId(value) ? value : null;
}
/** The head of a request or record request: its `head_id` when it is a head id, else '' (Ernie). */
export const requestHead = (request: { head_id?: unknown } | null | undefined): string => (isHeadId(request?.head_id) ? request.head_id : '');
/**
 * Data priors apply to the Ernie template head only (plan 0005, decision K12): a search on another head with a data
 * prior is refused by the service with this text, and the design page runs nothing for it.
 */
export const HEAD_DATA_PRIOR = '数据先验只用于Ernie模板头；在其他头模上搜索只用面积先验';

/** The request as the service keys it, masks in catalog order: the body of lookups and submissions, and the
 * comparison of a request with a job's, a result's or a record's. The canonical member order is preserved for
 * existing requests. The identity of a shared search depends on its design head set, independent of selection order. */
export function requestKey(request: ComputeRequest) {
  const spacing = normalizeSpacing(request.min_spacing_mm);
  const designHeads = normalizeDesignHeadIds(request.design_head_ids);
  return JSON.stringify({ region_count: request.region_count, radius_mm: request.radius_mm,
    mode: request.mode, ...(request.mode === 'preset' ? { mask_codes: request.mask_codes && inCatalogOrder(request.mask_codes) } : {}),
    ...(request.noise_model ? { noise_model: request.noise_model } : {}),
    ...(request.data_prior ? { data_prior: request.data_prior } : {}),
    ...(request.allocation_mode ? { allocation_mode: request.allocation_mode } : {}),
    ...(request.objective_mode ? { objective_mode: request.objective_mode } : {}),
    ...(request.electrode_count ? { electrode_count: request.electrode_count } : {}),
    ...(spacing === undefined ? {} : { min_spacing_mm: spacing }),
    ...seedField(request.seed_index ?? DEFAULT_SEED_INDEX),
    ...(request.head_id ? { head_id: request.head_id } : {}),
    ...(designHeads === undefined ? {} : { design_head_ids: designHeads }) });
}

/**
 * The answer of `POST /api/local-compute/capacity` (plan 0005 slice 9) for a search request: per region, the electrodes
 * it needs (`required`, null under adaptive allocation), the most a greedy construction placed (`lower`) and a packing
 * upper bound (`upper`, null when at least 64 fit). At 4 mm, or without a capacity table for the installed bank,
 * `available` is false and nothing else is said. Only `refused` is certain: `regions_fit` says each region alone has
 * room for its share, which does not promise that the search builds the layout (the regions keep the spacing between
 * them and their common radius shrinks when they come close).
 */
export type CapacityRegion = { site: string; required: number | null; lower: number; upper: number | null };
export type CapacityAnswer = {
  spacing_mm: number;
  radius_mm: number;
  available: boolean;
  verdict: 'regions_fit' | 'uncertain' | 'refused' | null;
  message: string | null;
  regions: CapacityRegion[];
  total: { required: number | null; lower: number; upper: number | null } | null;
};
/** What the design page shows before a run: nothing at 4 mm, else the check's progress and answer. */
export type CapacityState =
  | { phase: 'idle' }
  | { phase: 'checking' }
  | { phase: 'unavailable' }
  | { phase: 'error'; message: string }
  | { phase: 'ready'; answer: CapacityAnswer };

/** A capacity answer the page can show: the shape §11 of the slice 9 design fixes; anything else is unavailable. */
export function capacityState(answer: unknown): CapacityState {
  const value = answer as Partial<CapacityAnswer> | null;
  const count = (n: unknown) => Number.isInteger(n) && (n as number) >= 0;
  const bound = (n: unknown) => n === null || count(n);
  if (!value || value.available !== true || !Array.isArray(value.regions) || !value.regions.length ||
      !['regions_fit', 'uncertain', 'refused'].includes(String(value.verdict)) ||
      value.regions.some((region) => !region || typeof region.site !== 'string' || !bound(region.required) || !count(region.lower) || !bound(region.upper)) ||
      (value.total != null && (!bound(value.total.required) || !count(value.total.lower) || !bound(value.total.upper))) ||
      (value.verdict === 'refused' && (typeof value.message !== 'string' || !value.message)))
    return { phase: 'unavailable' };
  return { phase: 'ready', answer: value as CapacityAnswer };
}

/** The refusal a capacity answer gives before a run (the service refuses the same submission), or null. */
export const capacityRefusal = (state: CapacityState) =>
  state.phase === 'ready' && state.answer.verdict === 'refused' ? state.answer.message : null;

export function matchingResult(job: ComputeJob | null, request: ComputeRequest) {
  return job?.status === 'completed' && job.result?.status === 'completed' &&
    requestKey(job.request) === requestKey(request) && requestKey(job.result.request) === requestKey(request)
    ? job.result : null;
}

export function displayJob(active: ComputeJob | null, stored: ComputeJob | null, request: ComputeRequest) {
  const key = requestKey(request);
  if (active && requestKey(active.request) === key && ['completed', 'no_layout'].includes(active.status)) return active;
  return stored && requestKey(stored.request) === key ? stored : active;
}

export const jobRunning = (job: ComputeJob | null) => !!job && ['queued', 'running', 'cancelling'].includes(job.status);

export function currentAR(globalRetention: number | null | undefined, arPercent: number) {
  if (globalRetention == null || !Number.isFinite(globalRetention)) return null;
  return globalRetention >= arPercent / 100;
}
