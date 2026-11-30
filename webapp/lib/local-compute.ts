import type { DomainMode, RecordedLayout } from '../../contracts/layout';
import type { DataPriorRequest } from './api-types';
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
  objective_mode?: 'composite';
  /** Optional total electrode count; absent means 64 default. */
  electrode_count?: 8 | 12 | 16 | 24 | 32 | 48;
  /** Optional minimum chord distance between electrode centres (plan 0005 slice 9); absent means 4 mm default. */
  min_spacing_mm?: NondefaultSpacingMm;
  /** Optional index of the search seed and localization noise stream, 1 to 9 (plan 0005 slice 12); absent means 0. */
  seed_index?: number;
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

/** The request as the service keys it, masks in catalog order: the body of lookups and submissions, and the
 * comparison of a request with a job's, a result's or a record's. A seed index of 1 to 9 is the last member, so
 * searches that differ only in their seed are different requests. */
export function requestKey(request: ComputeRequest) {
  return JSON.stringify({ region_count: request.region_count, radius_mm: request.radius_mm,
    mode: request.mode, ...(request.mode === 'preset' ? { mask_codes: request.mask_codes && inCatalogOrder(request.mask_codes) } : {}),
    ...(request.noise_model ? { noise_model: request.noise_model } : {}),
    ...(request.data_prior ? { data_prior: request.data_prior } : {}),
    ...(request.allocation_mode ? { allocation_mode: request.allocation_mode } : {}),
    ...(request.objective_mode ? { objective_mode: request.objective_mode } : {}),
    ...(request.electrode_count ? { electrode_count: request.electrode_count } : {}),
    ...(request.min_spacing_mm ? { min_spacing_mm: request.min_spacing_mm } : {}),
    ...seedField(request.seed_index ?? DEFAULT_SEED_INDEX) });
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
