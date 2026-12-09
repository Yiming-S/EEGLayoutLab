import type { DesignEvaluationRequest } from '../lib/api-types';
import { scientificDesign, validateDesign, type DesignJob, type DesignResult, type ElectrodeDesign } from '../lib/design-decision.ts';
import {
  capacityRefusal, isHeadId, jobDeadlineReached, requestSeedIndex, submissionBody, type ComputeJob, type ComputeRequest,
} from '../lib/local-compute.ts';
import { NEAREST_RADIUS_MM, NEAREST_SEED } from '../lib/nearest-heads.ts';
import {
  recommendMultiHead, recommendSingleHead, type MultiHeadRecommendationRow, type RecommendationThresholds,
} from '../lib/layout-recommendation.ts';
import { isSpacingMm, requestSpacingMm, spacingField, type SpacingMm } from '../lib/spacing.ts';
import { ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES } from '../contracts/scientific-options.mjs';
import { readCapacity } from './capacity.ts';
import { ApiError, followTask, isTaskRunning, sessionToken, submitTask, type TaskState } from './task-client.ts';

export type LayoutRecommendationPlan = {
  mode: 'single' | 'shared';
  request: ComputeRequest;
  designHeads: string[];
  holdoutHeads: string[];
  maxElectrodes: number;
  sharedElectrodeCounts?: number[];
  sharedMinimumSpacingMm?: SpacingMm;
  sharedSpacingsMm?: SpacingMm[];
  thresholds: RecommendationThresholds;
  budget?: 'standard' | 'extended';
};

type SearchObjective = 'field' | 'min' | 'composite';
type SearchSetting = { electrodeCount: number; spacingMm: SpacingMm };
export type RecommendationSearch = {
  headId?: string;
  seedIndex: number;
  objective: SearchObjective;
  status: 'candidate' | 'no_layout' | 'unavailable';
  candidateId?: string;
  reason?: string;
  deadlineLimited?: boolean;
} & SearchSetting;

export type RecommendationProgress = {
  phase: 'search' | 'evaluation' | 'holdout';
  completed: number;
  total: number;
  electrodeCount?: number;
  spacingMm?: SpacingMm;
  headId?: string;
};

type LayoutCandidate = {
  id: string;
  electrodeCount: number;
  spacingMm: SpacingMm;
  radiusMm: number;
  seedIndex: number;
  areaCm2?: number;
  layoutRecordId?: string;
  coordinates: ElectrodeDesign;
};

type FixedEvaluation = {
  headId: string;
  status: 'evaluated' | 'geometry_refused' | 'unavailable';
  metrics?: DesignResult['nominal'];
  recordId?: string;
  reason?: string;
  mappedMinimumSpacingMm?: number;
};

type SingleCandidate = LayoutCandidate & Omit<FixedEvaluation, 'headId'>;
type SharedCandidate = LayoutCandidate & { evaluations: FixedEvaluation[] };
export type SharedRecommendationSetting = SearchSetting & {
  status: 'ready' | 'not_found' | 'geometry_refused' | 'below_threshold' | 'incomplete';
  /** Recommended candidate for this setting, or its most informative observed layout. */
  best: MultiHeadRecommendationRow<SharedCandidate> | null;
};
type ResultBase = {
  plan: LayoutRecommendationPlan;
  searches: RecommendationSearch[];
  searchedCounts: number[];
  searchComplete: boolean;
};
export type LayoutRecommendationResult = ResultBase & (
  | { mode: 'single'; candidates: SingleCandidate[]; single: ReturnType<typeof recommendSingleHead<SingleCandidate>> }
  | { mode: 'shared'; candidates: SharedCandidate[]; shared: ReturnType<typeof recommendMultiHead<SharedCandidate>>; settings: SharedRecommendationSetting[] }
);

export const RECOMMENDATION_COUNTS_EMPTY = '当前区域、分配方式与电极上限之间没有可复评的电极数量。';
export const RECOMMENDATION_HEADS_INVALID = '请使用两个或更多不同的设计头模，并确保独立验证头模未参加设计。';
export const RECOMMENDATION_DATA_PRIOR = '多头模推荐使用面积先验。请先在设计设置中切换为面积先验。';
export const RECOMMENDATION_SPACING_INVALID = '请使用 0.01–12 mm 内最多两位小数的间距。额外间距不得低于最小电极间距。';
const NO_SEARCH_COORDINATES = '搜索没有返回可复评的布局坐标。';
const FIXED_RESULT_MISSING = '固定布局评价没有返回完整的分数。';
const MAPPED_GEOMETRY_MISSING = '固定布局评价没有返回映射后的电极间距。';
export const MAPPED_SPACING_REFUSED = '映射后的最小电极间距低于设计要求。';

export function recommendationCounts(request: ComputeRequest, maximum: number) {
  const adaptive = request.allocation_mode === 'adaptive';
  const minimum = request.region_count * (adaptive ? MIN_ADAPTIVE_REGION_ELECTRODES : 2);
  // The fixed-coordinate protocol supports adaptive quotas at 8–63 electrodes and balanced quotas at 64.
  return ELECTRODE_COUNTS.filter(count => count >= minimum && count <= maximum && (!adaptive || count < 64));
}

/** One alternate objective per count preserves a route to the other requested metrics. */
export function recommendationSearchesPerCount(plan: LayoutRecommendationPlan) {
  return (plan.budget === 'extended' ? 3 : 2) + Number(plan.mode === 'single' && usesSecondaryObjective(plan.thresholds));
}

function usesSecondaryObjective(thresholds: RecommendationThresholds) {
  return thresholds.minAmplitudePercent != null || thresholds.maxMedianMm != null || thresholds.maxP90Mm != null;
}

function searchedSettings(plan: LayoutRecommendationPlan): SearchSetting[] {
  const exactCounts = plan.mode === 'shared' ? plan.sharedElectrodeCounts : undefined;
  const counts = exactCounts ? [...new Set(exactCounts)].sort((a, b) => a - b) : recommendationCounts(plan.request, plan.maxElectrodes);
  const allowed = recommendationCounts(plan.request, 64);
  if (!counts.length || counts.some((count) => !allowed.includes(count))) throw new Error(RECOMMENDATION_COUNTS_EMPTY);
  const baseSpacing = (plan.mode === 'shared' ? plan.sharedMinimumSpacingMm : undefined) ?? requestSpacingMm(plan.request);
  const spacings = [...new Set([baseSpacing, ...(plan.mode === 'shared' ? plan.sharedSpacingsMm ?? [] : [])])].sort((a, b) => a - b);
  if (spacings.some((spacing) => !isSpacingMm(spacing) || spacing < baseSpacing)) throw new Error(RECOMMENDATION_SPACING_INVALID);
  return spacings.flatMap((spacingMm) => counts.map((electrodeCount) => ({ electrodeCount, spacingMm })));
}

function buildTrials(plan: LayoutRecommendationPlan, settings: SearchSetting[], headId?: string) {
  const initialSeed = requestSeedIndex(plan.request);
  const seeds = [initialSeed, ...[0, 1, 2, 3].filter(seed => seed !== initialSeed)].slice(0, plan.budget === 'extended' ? 3 : 2);
  const objectives: { objective: SearchObjective; seedIndex: number }[] = seeds.map(seedIndex => ({ objective: 'field', seedIndex }));
  if (plan.mode === 'single' && usesSecondaryObjective(plan.thresholds)) {
    objectives.push({ objective: plan.request.objective_mode === 'composite' ? 'composite' : 'min', seedIndex: initialSeed });
  }
  return settings.flatMap(setting => objectives.map(trial => ({ ...trial, ...setting, headId })));
}

type SearchTrial = ReturnType<typeof buildTrials>[number];
function searchRequest(base: ComputeRequest, { headId, electrodeCount, spacingMm, seedIndex, objective }: SearchTrial, jointHeads?: string[]): ComputeRequest {
  return {
    ...base,
    head_id: headId || undefined,
    design_head_ids: jointHeads,
    min_spacing_mm: spacingField(spacingMm).min_spacing_mm,
    electrode_count: electrodeCount === 64 ? undefined : electrodeCount as ComputeRequest['electrode_count'],
    seed_index: seedIndex || undefined,
    objective_mode: objective === 'min' ? undefined : objective,
  };
}

function candidateFromSearch(job: ComputeJob, trial: SearchTrial): LayoutCandidate {
  const layout = job.result?.layout;
  if (!layout || layout.xyzMm.length !== trial.electrodeCount) throw new Error(NO_SEARCH_COORDINATES);
  const coordinates = validateDesign({
    schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm',
    name: '自动推荐候选布局', xyz_mm: layout.xyzMm, region_indices: layout.regionIndices,
  });
  return {
    id: job.key || job.id,
    electrodeCount: trial.electrodeCount,
    spacingMm: trial.spacingMm,
    radiusMm: job.request.radius_mm,
    seedIndex: trial.seedIndex,
    areaCm2: job.result?.geometry?.union_area_cm2,
    layoutRecordId: jobDeadlineReached(job) ? undefined : job.key,
    coordinates,
  };
}

function fixedRequest(plan: LayoutRecommendationPlan, candidate: LayoutCandidate, headId: string): DesignEvaluationRequest {
  const { data_prior, noise_model } = plan.request;
  return {
    action: 'evaluate', design: scientificDesign(candidate.coordinates), radius_mm: NEAREST_RADIUS_MM, seed: NEAREST_SEED,
    ...(headId ? { head_id: headId } : {}),
    ...(data_prior ? { data_prior } : noise_model ? { noise_model } : {}),
    ...spacingField(candidate.spacingMm),
  };
}

function fixedEvaluation(job: DesignJob, headId: string, requiredSpacing: number): FixedEvaluation {
  if (job.status !== 'completed') {
    // These are the candidate-screen errors of head_space. Failure to screen the reference or load the head is technical.
    const refused = headId && job.status === 'failed' && job.message.startsWith(`布局映射到头模 ${headId} 后`) &&
      job.message.endsWith('该布局在此头模上不评价。');
    return { headId, status: refused ? 'geometry_refused' : 'unavailable', reason: job.message };
  }
  const metrics = job.result?.nominal;
  if (typeof metrics?.field_relative !== 'number' || !Number.isFinite(metrics.field_relative)) {
    return { headId, status: 'unavailable', reason: FIXED_RESULT_MISSING };
  }
  if (!headId) return { headId, status: 'evaluated', metrics, recordId: job.key };

  // The existing cross-head protocol admits 75% of the requested spacing. Recommendation requires the full spacing.
  const qa = job.result as DesignResult & { native_qa?: { head?: { minimum_spacing_mm?: number } } };
  const mappedMinimumSpacingMm = qa.native_qa?.head?.minimum_spacing_mm;
  if (typeof mappedMinimumSpacingMm !== 'number' || !Number.isFinite(mappedMinimumSpacingMm)) {
    return { headId, status: 'unavailable', reason: MAPPED_GEOMETRY_MISSING };
  }
  if (mappedMinimumSpacingMm < requiredSpacing - 1e-7) {
    return { headId, status: 'geometry_refused', reason: MAPPED_SPACING_REFUSED, mappedMinimumSpacingMm, recordId: job.key };
  }
  return { headId, status: 'evaluated', metrics, mappedMinimumSpacingMm, recordId: job.key };
}

function failureMessage(error: unknown, signal: AbortSignal) {
  signal.throwIfAborted();
  // Stop on a lost session or an ambiguous submission instead of piling up unseen jobs.
  if (error instanceof ApiError && (error.connectionLost || [401, 403, 426].includes(error.status))) throw error;
  return error instanceof Error ? error.message : String(error);
}

function summarizeSharedSettings(settings: SearchSetting[], searches: RecommendationSearch[], candidates: SharedCandidate[], config: {
  designHeadIds: string[];
  holdoutHeadIds: string[];
  thresholds: RecommendationThresholds;
  policy: 'joint';
}): SharedRecommendationSetting[] {
  return settings.map((setting) => {
    const matches = (item: SearchSetting) => item.electrodeCount === setting.electrodeCount && item.spacingMm === setting.spacingMm;
    const ranking = recommendMultiHead(candidates.filter(matches), config);
    const incomplete = searches.some((trial) => matches(trial) && (trial.status === 'unavailable' || trial.deadlineLimited)) || ranking.state === 'incomplete';
    const diagnostic = [...ranking.rows].sort((a, b) => b.design.evaluated - a.design.evaluated ||
      (b.design.worstField ?? -Infinity) - (a.design.worstField ?? -Infinity) || a.candidate.id.localeCompare(b.candidate.id))[0];
    const status = incomplete ? 'incomplete' : ranking.winner ? 'ready' : ranking.ranking.length ? 'below_threshold'
      : ranking.rows.length ? 'geometry_refused' : 'not_found';
    return { ...setting, status, best: ranking.winner ?? ranking.ranking[0] ?? diagnostic ?? null };
  });
}

export async function runLayoutRecommendation(input: LayoutRecommendationPlan, options: {
  signal: AbortSignal;
  onProgress: (progress: RecommendationProgress) => void;
  timeLimitSeconds?: number;
}): Promise<LayoutRecommendationResult> {
  const plan = structuredClone(input);
  const { signal, onProgress, timeLimitSeconds } = options;
  const settings = searchedSettings(plan);
  const searchedCounts = [...new Set(settings.map(({ electrodeCount }) => electrodeCount))];
  const heads = plan.mode === 'single' ? [plan.designHeads[0] || plan.request.head_id || ''] : [...new Set(plan.designHeads)].sort();
  if (plan.mode === 'shared' && (heads.length < 2 || heads.length !== plan.designHeads.length ||
      new Set(plan.holdoutHeads).size !== plan.holdoutHeads.length ||
      [...heads, ...plan.holdoutHeads].some(head => !isHeadId(head)) || plan.holdoutHeads.some(head => heads.includes(head)))) {
    throw new Error(RECOMMENDATION_HEADS_INVALID);
  }
  if (plan.mode === 'shared' && plan.request.data_prior) throw new Error(RECOMMENDATION_DATA_PRIOR);
  const jointHeads = plan.mode === 'shared' ? heads : undefined;
  const trials = buildTrials(plan, settings, plan.mode === 'single' ? heads[0] : undefined);
  onProgress({ phase: 'search', completed: 0, total: trials.length });
  const token = await sessionToken(signal);
  async function compute<T extends TaskState>(service: string, body: unknown) {
    signal.throwIfAborted();
    const { job: initial } = await submitTask<{ job: T }>(service, body, { token, signal });
    if (!isTaskRunning(initial)) return initial;
    try {
      return await followTask({ service, initial, signal, onJob() {}, onConnection() {} });
    } catch (error) {
      signal.throwIfAborted();
      // Losing an accepted task's status leaves its outcome unknown regardless of the read's HTTP status.
      throw new ApiError(error instanceof Error ? error.message : String(error), 502);
    }
  }
  const uniqueLayouts = new Map<string, LayoutCandidate>();
  const searches: RecommendationSearch[] = [];
  for (const trial of trials) {
    onProgress({ phase: 'search', completed: searches.length, total: trials.length, ...trial });
    const request = searchRequest(plan.request, trial, jointHeads);
    try {
      const job = await compute<ComputeJob>('local-compute', submissionBody(request, timeLimitSeconds));
      const deadlineLimited = jobDeadlineReached(job);
      if (job.status === 'completed') {
        const candidate = candidateFromSearch(job, trial);
        const key = JSON.stringify([trial.spacingMm, candidate.coordinates.xyz_mm, candidate.coordinates.region_indices]);
        const known = uniqueLayouts.get(key);
        if (known && !known.layoutRecordId) known.layoutRecordId = candidate.layoutRecordId;
        if (!known) uniqueLayouts.set(key, candidate);
        searches.push({ ...trial, status: 'candidate', candidateId: (known ?? candidate).id, deadlineLimited });
      } else {
        searches.push({ ...trial, status: job.status === 'no_layout' ? 'no_layout' : 'unavailable', reason: job.message, deadlineLimited });
      }
    } catch (error) {
      const reason = failureMessage(error, signal);
      // A confirmed packing upper bound is a geometry outcome, so it does not invalidate the other counts.
      const capacity = request.min_spacing_mm && error instanceof ApiError && error.status === 400
        ? await readCapacity(request, signal, token) : null;
      searches.push({ ...trial, status: capacity && capacityRefusal(capacity) === reason ? 'no_layout' : 'unavailable', reason });
    }
    onProgress({ phase: 'search', completed: searches.length, total: trials.length, ...trial });
  }

  const layoutCandidates = [...uniqueLayouts.values()];
  const base = { plan, searches, searchedCounts, searchComplete: searches.every(search => search.status !== 'unavailable' && !search.deadlineLimited) };
  async function evaluate(candidate: LayoutCandidate, headId: string) {
    try {
      const job = await compute<DesignJob>('design-evaluation', fixedRequest(plan, candidate, headId));
      return fixedEvaluation(job, headId, candidate.spacingMm);
    } catch (error) {
      return { headId, status: 'unavailable', reason: failureMessage(error, signal) } satisfies FixedEvaluation;
    }
  }
  let completed = 0;
  const total = layoutCandidates.length * heads.length;
  const update = (candidate: LayoutCandidate, headId: string) => {
    onProgress({ phase: 'evaluation', completed, total, headId, electrodeCount: candidate.electrodeCount, spacingMm: candidate.spacingMm });
  };
  if (plan.mode === 'single') {
    const candidates: SingleCandidate[] = [];
    for (const candidate of layoutCandidates) {
      const headId = heads[0];
      update(candidate, headId);
      const { headId: _evaluatedHead, ...score } = await evaluate(candidate, headId);
      candidates.push({ ...candidate, ...score });
      completed++;
      update(candidate, headId);
    }
    const single = recommendSingleHead(candidates, plan.thresholds);
    return { ...base, mode: 'single', candidates, single: base.searchComplete ? single : {
      ...single, state: 'incomplete', minimum: null, highest: null,
    } };
  }
  const candidates: SharedCandidate[] = [];
  for (const candidate of layoutCandidates) {
    const evaluations: FixedEvaluation[] = [];
    for (const headId of heads) {
      update(candidate, headId);
      evaluations.push(await evaluate(candidate, headId));
      completed++;
      update(candidate, headId);
    }
    candidates.push({ ...candidate, evaluations });
  }
  const rankingConfig = { designHeadIds: heads, holdoutHeadIds: plan.holdoutHeads, thresholds: plan.thresholds, policy: 'joint' as const };
  // Freeze both recommendations before requesting any evaluations on independent heads.
  const designRanking = recommendMultiHead(candidates, rankingConfig);
  if (!base.searchComplete) return { ...base, mode: 'shared', candidates, shared: {
    ...designRanking, state: 'incomplete', winner: null, minimum: null,
  }, settings: summarizeSharedSettings(settings, searches, candidates, rankingConfig) };
  const recommended = [...new Set([designRanking.winner?.candidate, designRanking.minimum?.candidate])]
    .filter(candidate => candidate !== undefined);
  let validated = 0;
  const holdoutTotal = recommended.length * plan.holdoutHeads.length;
  for (const candidate of recommended) {
    for (const headId of plan.holdoutHeads) {
      const progress = { phase: 'holdout' as const, total: holdoutTotal, headId, electrodeCount: candidate.electrodeCount, spacingMm: candidate.spacingMm };
      onProgress({ ...progress, completed: validated });
      candidate.evaluations.push(await evaluate(candidate, headId));
      onProgress({ ...progress, completed: ++validated });
    }
  }
  return { ...base, mode: 'shared', candidates, shared: recommendMultiHead(candidates, rankingConfig), settings: summarizeSharedSettings(settings, searches, candidates, rankingConfig) };
}
