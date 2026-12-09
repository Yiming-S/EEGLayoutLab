import type { DesignJob } from './design-decision';
import { DEFAULT_SPACING_MM } from './spacing.ts';

const SPACING_TOLERANCE_MM = 1e-7;
type Point = [number, number, number];
export type SpacingConflict = { first: number; second: number; distanceMm: number };
export type MappedSpacing = { minimumMm: number; conflicts: SpacingConflict[] };

const point = (value: unknown): value is Point =>
  Array.isArray(value) && value.length === 3 && value.every((part) => typeof part === 'number' && Number.isFinite(part));

/** Read mapped coordinates in their original slot order. Geometry alone remains usable when scoring is refused. */
export function personalMappedSpacing(
  job: DesignJob, headId: string, count: number, requiredMm: number | null = DEFAULT_SPACING_MM,
): MappedSpacing | null {
  if (job.request?.head_id && job.request.head_id !== headId) return null;
  const geometry = job.mapped_geometry;
  const native = job.result?.native_qa?.head;
  const valid = (value: unknown): value is Point[] => Array.isArray(value) && value.length === count && count >= 2 && value.every(point);
  const extra = geometry?.head_id === headId ? geometry.head_xyz_mm : null;
  const official = native?.head_package?.head_id === headId ? native.head_xyz_mm : null;
  const mapped = valid(extra) ? extra : valid(official) ? official : null;
  if (!mapped) return null;
  let minimumMm = Infinity;
  const conflicts: SpacingConflict[] = [];
  for (let first = 0; first < mapped.length; first++) {
    const [x, y, z] = mapped[first];
    for (let second = first + 1; second < mapped.length; second++) {
      const [xx, yy, zz] = mapped[second];
      const distanceMm = Math.hypot(x - xx, y - yy, z - zz);
      if (!Number.isFinite(distanceMm)) return null;
      minimumMm = Math.min(minimumMm, distanceMm);
      if (requiredMm !== null && distanceMm < requiredMm - SPACING_TOLERANCE_MM) {
        conflicts.push({ first: first + 1, second: second + 1, distanceMm });
      }
    }
  }
  return { minimumMm, conflicts };
}

export function mappedDistanceText(distanceMm: number, requiredMm: number | null = DEFAULT_SPACING_MM) {
  // Close to the cutoff, retain enough digits to show why the status passed or failed.
  return distanceMm.toFixed(requiredMm !== null && Math.abs(distanceMm - requiredMm) < 0.0005 ? 7 : 3);
}
