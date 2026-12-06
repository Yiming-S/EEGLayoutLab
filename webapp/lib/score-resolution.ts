/**
 * How small a gap between two records' scores the comparison conclusion still reads as a difference.
 * A gap is read only for records with matching evaluation settings (scoreComparisonIssues in design-decision.ts).
 * The values and their evidence are in docs/model-and-metrics.md, "Reading a score difference".
 *
 * Field retention is exact for fixed coordinates and settings. A gap below one percentage point is smaller than
 * the change a different noise assumption makes to one layout's own score, so it does not separate two layouts.
 * Relative localization is a Monte Carlo estimate. One layout's score varies by about three percentage points with
 * the localization-noise seed and with the order of its electrodes.
 *
 * These are display rules. They change no saved score, ranking or request key.
 */
export const FIELD_RESOLUTION = 0.01;
export const LOCALIZATION_RESOLUTION = 0.03;

/** Gaps below this many percentage points print as 0.00 and are reported as equal scores. */
const EQUAL_POINTS = 0.005;

export type ScoreGap = {
  /** `same`: prints as equal. `unresolved`: below the resolution. `higher` / `lower`: B relative to A. */
  state: 'same' | 'unresolved' | 'higher' | 'lower';
  /** B minus A in percentage points, signed. */
  points: number;
};

/** The gap between two relative scores (ratios), or null unless both are finite numbers. */
export function scoreGap(a: unknown, b: unknown, resolution: number): ScoreGap | null {
  if (typeof a !== 'number' || typeof b !== 'number' || !Number.isFinite(a) || !Number.isFinite(b)) return null;
  const points = (b - a) * 100;
  if (Math.abs(points) < EQUAL_POINTS) return { state: 'same', points };
  if (Math.abs(points) < resolution * 100) return { state: 'unresolved', points };
  return { state: points > 0 ? 'higher' : 'lower', points };
}
