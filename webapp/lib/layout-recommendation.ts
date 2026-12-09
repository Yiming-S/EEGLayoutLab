/** Recommend a concrete saved layout from comparable evaluations. This module never starts a calculation. */
export type RecommendationMetric = 'field_relative' | 'sensitivity_tail' | 'median_mm' | 'p90_mm';
export type RecommendationMetrics = Partial<Record<RecommendationMetric, number | null>>;

export type RecommendationThresholds = {
  minFieldPercent?: number | null;
  minAmplitudePercent?: number | null;
  maxMedianMm?: number | null;
  maxP90Mm?: number | null;
};

export type RecommendationEvaluationStatus = 'evaluated' | 'geometry_refused' | 'unavailable';

type CandidateIdentity = {
  id: string;
  electrodeCount: number;
  /** The search radius limit and actual area, when the record supplies them. */
  radiusMm?: number | null;
  areaCm2?: number | null;
  seedIndex?: number;
};

type Observation = {
  metrics?: RecommendationMetrics | null;
  status?: RecommendationEvaluationStatus;
  reason?: string | null;
};

export type RecommendationCandidate = CandidateIdentity & Observation;
export type RecommendationHeadEvaluation = Observation & { headId: string; status: RecommendationEvaluationStatus };
export type MultiHeadRecommendationCandidate = CandidateIdentity & { evaluations: readonly RecommendationHeadEvaluation[] };

export type RecommendationState = 'ready' | 'no_thresholds' | 'none_pass' | 'incomplete' | 'no_candidates' | 'no_design_heads' | 'invalid_thresholds';
export type RecommendationAssessment = {
  state: 'qualified' | 'below_threshold' | 'evaluated' | 'geometry_refused' | 'unavailable';
  field: number | null;
  failed: RecommendationMetric[];
  missing: RecommendationMetric[];
  reason: string | null;
};

export type SingleHeadRecommendationRow<T extends RecommendationCandidate = RecommendationCandidate> = RecommendationAssessment & { candidate: T };
export type ElectrodeCountRecommendation<T extends RecommendationCandidate = RecommendationCandidate> = {
  electrodeCount: number;
  rows: SingleHeadRecommendationRow<T>[];
  highest: SingleHeadRecommendationRow<T> | null;
  minimum: SingleHeadRecommendationRow<T> | null;
};
export type SingleHeadRecommendation<T extends RecommendationCandidate = RecommendationCandidate> = {
  state: RecommendationState;
  thresholdsActive: boolean;
  rows: SingleHeadRecommendationRow<T>[];
  minimum: SingleHeadRecommendationRow<T> | null;
  highest: SingleHeadRecommendationRow<T> | null;
  byElectrodeCount: ElectrodeCountRecommendation<T>[];
  pareto: SingleHeadRecommendationRow<T>[];
};

type Rule = { metric: RecommendationMetric; limit: number; direction: 'min' | 'max' };
const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const hasMissingField = (row: RecommendationAssessment) => row.field === null && row.state !== 'geometry_refused';

function thresholdRules(thresholds: RecommendationThresholds) {
  const rules: Rule[] = [];
  let invalid = false;
  const add = (metric: RecommendationMetric, value: number | null | undefined, direction: Rule['direction']) => {
    if (value == null) return;
    if (!finite(value) || (direction === 'max' && value < 0)) {
      invalid = true;
      return;
    }
    rules.push({ metric, limit: direction === 'min' ? value / 100 : value, direction });
  };
  add('field_relative', thresholds.minFieldPercent, 'min');
  add('sensitivity_tail', thresholds.minAmplitudePercent, 'min');
  add('median_mm', thresholds.maxMedianMm, 'max');
  add('p90_mm', thresholds.maxP90Mm, 'max');
  return { rules: invalid ? [] : rules, invalid };
}

function readMetric(metrics: RecommendationMetrics | null | undefined, metric: RecommendationMetric) {
  const value = metrics?.[metric];
  if (!finite(value) || ((metric === 'median_mm' || metric === 'p90_mm') && value < 0)) return null;
  return value;
}

function assess(observation: Observation | undefined, rules: readonly Rule[]): RecommendationAssessment {
  const reason = observation?.reason ?? null;
  if (!observation || observation.status === 'geometry_refused' || observation.status === 'unavailable') {
    return { state: observation?.status ?? 'unavailable', field: null, failed: [], missing: [], reason };
  }
  const field = readMetric(observation.metrics, 'field_relative');
  const missing: RecommendationMetric[] = field === null ? ['field_relative'] : [];
  const failed: RecommendationMetric[] = [];
  for (const { metric, limit, direction } of rules) {
    const value = readMetric(observation.metrics, metric);
    if (value === null) {
      if (metric !== 'field_relative') missing.push(metric);
    } else if (direction === 'min' ? value < limit : value > limit) failed.push(metric);
  }
  const state = missing.length ? 'unavailable' : failed.length ? 'below_threshold' : rules.length ? 'qualified' : 'evaluated';
  return { state, field, failed, missing, reason };
}

/** On a scoring tie prefer fewer electrodes, less area, a tighter radius, then a stable record identifier. */
function compareCandidate(a: CandidateIdentity, b: CandidateIdentity) {
  const compareSize = (x: number | null | undefined, y: number | null | undefined) => {
    if (finite(x)) return finite(y) ? x - y : -1;
    return finite(y) ? 1 : 0;
  };
  return a.electrodeCount - b.electrodeCount || compareSize(a.areaCm2, b.areaCm2) || compareSize(a.radiusMm, b.radiusMm) ||
    (a.seedIndex ?? 0) - (b.seedIndex ?? 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}

function higherScore(a: number | null, b: number | null) {
  if (a !== null) return b !== null ? b - a : -1;
  return b !== null ? 1 : 0;
}

/** Choose among individual saved layouts, including different search seeds as separate candidates. */
export function recommendSingleHead<T extends RecommendationCandidate>(
  candidates: readonly T[], thresholds: RecommendationThresholds = {},
): SingleHeadRecommendation<T> {
  const { rules, invalid } = thresholdRules(thresholds);
  const thresholdsActive = rules.length > 0;
  const rows = candidates.map(candidate => ({ candidate, ...assess(candidate, rules) }));
  const byField = (a: SingleHeadRecommendationRow<T>, b: SingleHeadRecommendationRow<T>) =>
    higherScore(a.field, b.field) || compareCandidate(a.candidate, b.candidate);
  rows.sort((a, b) => a.candidate.electrodeCount - b.candidate.electrodeCount || byField(a, b));

  const groups = new Map<number, SingleHeadRecommendationRow<T>[]>();
  for (const row of rows) {
    const count = row.candidate.electrodeCount;
    const group = groups.get(count);
    if (group) group.push(row);
    else groups.set(count, [row]);
  }
  const byElectrodeCount = [...groups].map(([electrodeCount, group]) => ({
    electrodeCount,
    rows: group,
    highest: group.some(hasMissingField) ? null : group.find(row => row.field !== null) ?? null,
    minimum: group.some(row => row.state === 'unavailable') ? null : group.find(row => row.state === 'qualified') ?? null,
  }));
  const missingField = rows.some(hasMissingField);
  let best = -Infinity;
  const pareto: SingleHeadRecommendationRow<T>[] = [];
  for (const { highest } of missingField ? [] : byElectrodeCount) {
    if (highest?.field != null && highest.field > best) {
      best = highest.field;
      pareto.push(highest);
    }
  }

  const missingThresholdInput = rows.some(row => row.state === 'unavailable');
  const highest = pareto.at(-1) ?? null;
  const minimum = missingThresholdInput ? null : byElectrodeCount.find(group => group.minimum)?.minimum ?? null;
  const state = invalid ? 'invalid_thresholds' : !rows.length ? 'no_candidates'
    : missingThresholdInput ? 'incomplete' : !thresholdsActive ? 'no_thresholds' : minimum ? 'ready' : 'none_pass';
  return { state, thresholdsActive, rows, minimum, highest, byElectrodeCount, pareto };
}

export type RecommendationHeadRow = RecommendationAssessment & { headId: string; metrics: RecommendationMetrics | null };
export type RecommendationHeadGroup = {
  total: number;
  qualified: number;
  belowThreshold: number;
  geometryRefused: number;
  unavailable: number;
  evaluated: number;
  /** Range summaries cover measured field values. A geometry refusal or missing result has no score. */
  worstField: number | null;
  medianField: number | null;
  heads: RecommendationHeadRow[];
};
export type MultiHeadRecommendationRow<T extends MultiHeadRecommendationCandidate = MultiHeadRecommendationCandidate> = {
  candidate: T;
  design: RecommendationHeadGroup;
  holdout: RecommendationHeadGroup;
};
export type MultiHeadRecommendation<T extends MultiHeadRecommendationCandidate = MultiHeadRecommendationCandidate> = {
  state: RecommendationState;
  thresholdsActive: boolean;
  rows: MultiHeadRecommendationRow<T>[];
  ranking: MultiHeadRecommendationRow<T>[];
  winner: MultiHeadRecommendationRow<T> | null;
  /** Fewest electrodes that meet all configured requirements on every design head. */
  minimum: MultiHeadRecommendationRow<T> | null;
};

function summarizeHeads(
  ids: readonly string[], observations: Map<string, RecommendationHeadEvaluation | undefined>, rules: readonly Rule[],
): RecommendationHeadGroup {
  const heads = ids.map(headId => {
    const observation = observations.get(headId);
    return { headId, metrics: observation?.metrics ?? null, ...assess(observation, rules) };
  });
  const measured = heads.filter(head => head.state !== 'geometry_refused' && head.state !== 'unavailable');
  const fields = measured.flatMap(head => head.field === null ? [] : [head.field]).sort((a, b) => a - b);
  const middle = Math.floor(fields.length / 2);
  const medianField = fields.length ? (fields[Math.floor((fields.length - 1) / 2)] + fields[middle]) / 2 : null;
  return {
    total: heads.length,
    qualified: measured.filter(head => head.state !== 'below_threshold').length,
    belowThreshold: measured.filter(head => head.state === 'below_threshold').length,
    geometryRefused: heads.filter(head => head.state === 'geometry_refused').length,
    unavailable: heads.filter(head => head.state === 'unavailable').length,
    evaluated: measured.length,
    worstField: fields[0] ?? null,
    medianField,
    heads,
  };
}

/** Rank design-head results. Joint designs require complete geometry and performance coverage. Holdout is report-only. */
export function recommendMultiHead<T extends MultiHeadRecommendationCandidate>(
  candidates: readonly T[], { designHeadIds, holdoutHeadIds = [], thresholds = {}, policy = 'coverage' }: {
    designHeadIds: readonly string[];
    holdoutHeadIds?: readonly string[];
    thresholds?: RecommendationThresholds;
    policy?: 'coverage' | 'joint';
  },
): MultiHeadRecommendation<T> {
  const { rules, invalid } = thresholdRules(thresholds);
  const thresholdsActive = rules.length > 0;
  const designIds = [...new Set(designHeadIds)];
  const holdoutIds = [...new Set(holdoutHeadIds)].filter(id => !designIds.includes(id));
  const rows = candidates.map(candidate => {
    const observations = new Map<string, RecommendationHeadEvaluation | undefined>();
    for (const evaluation of candidate.evaluations) {
      // A repeated head has no unique observation and must be resolved before ranking.
      observations.set(evaluation.headId, observations.has(evaluation.headId) ? undefined : evaluation);
    }
    return { candidate, design: summarizeHeads(designIds, observations, rules), holdout: summarizeHeads(holdoutIds, observations, rules) };
  });

  let state: RecommendationState = 'ready';
  if (invalid) state = 'invalid_thresholds';
  else if (!rows.length) state = 'no_candidates';
  else if (!designIds.length) state = 'no_design_heads';
  else if (rows.some(({ design }) => design.unavailable)) state = 'incomplete';
  if (state !== 'ready') return { state, thresholdsActive, rows, ranking: [], winner: null, minimum: null };

  const joint = policy === 'joint';
  const ranking = rows.filter(({ design }) => joint ? design.evaluated === design.total : design.evaluated > 0).sort((a, b) =>
    (joint ? 0 : b.design.qualified - a.design.qualified) || higherScore(a.design.worstField, b.design.worstField) ||
    higherScore(a.design.medianField, b.design.medianField) || compareCandidate(a.candidate, b.candidate),
  );
  const qualifies = ({ design }: MultiHeadRecommendationRow<T>) => joint ? design.qualified === design.total : design.qualified > 0;
  const winner = ranking.find(qualifies) ?? null;
  let minimum = joint && thresholdsActive ? winner : null;
  if (minimum) {
    // Iteration in score order keeps the better-ranked layout on a tie in electrode count.
    for (const row of ranking) {
      if (row.candidate.electrodeCount < minimum.candidate.electrodeCount && qualifies(row)) minimum = row;
    }
  }
  return { state: winner ? 'ready' : 'none_pass', thresholdsActive, rows, ranking, winner, minimum };
}
