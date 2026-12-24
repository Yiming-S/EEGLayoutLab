import type { LayoutRecommendationResult } from '../../client/layout-recommendation';

export type SingleResult = Extract<LayoutRecommendationResult, { mode: 'single' }>;
export type ScoredLayout = SingleResult['single']['rows'][number];
type CountGroup = SingleResult['single']['byElectrodeCount'][number];

function comparisonBlocker({ single, searches }: SingleResult, count: number, group?: CountGroup) {
  if (single.state === 'invalid_thresholds') return 'invalid_thresholds';
  const trials = searches.filter(entry => entry.electrodeCount === count);
  if (trials.some(entry => entry.deadlineLimited)) return 'deadline';
  if (trials.some(entry => entry.status === 'unavailable')) return 'search_failed';
  if (!group) return trials.length && trials.every(entry => entry.status === 'no_layout') ? 'no_layout' : 'search_failed';
  if (group.rows.every(row => row.state === 'geometry_refused')) return 'geometry_refused';
  if (!group.highest) return 'missing_field';
  if (group.rows.some(row => row.state === 'unavailable')) return 'missing_thresholds';
  if (single.thresholdsActive && !group.minimum) return 'none_pass';
  return null;
}

/** Keep each score attached to its assessment, even when the two winners differ. */
export function electrodeCountComparisons(result: SingleResult) {
  const { single, searchedCounts } = result;
  const grouped = new Map(single.byElectrodeCount.map(group => [group.electrodeCount, group]));
  let previous: ScoredLayout | null = null;
  return [...searchedCounts].sort((a, b) => a - b).map(count => {
    const group = grouped.get(count);
    const blocked = comparisonBlocker(result, count, group);
    // A missing cutoff metric can prevent qualification without obscuring the overall field maximum.
    const overall = !blocked || blocked === 'missing_thresholds' || blocked === 'none_pass' ? group?.highest ?? null : null;
    const primary = blocked ? null : single.thresholdsActive ? group?.minimum ?? null : overall;
    const reference = primary ? previous : null;
    const change = primary?.field != null && reference?.field != null ? (primary.field - reference.field) * 100 : null;
    if (primary) previous = primary;
    return { count, blocked, overall, primary, reference, change } as const;
  });
}
