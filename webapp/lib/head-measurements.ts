import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };

/**
 * Head measurements of plan 0005 slice 13 (definition `standard64-equator/1`): the interface's mirror of
 * `src/eeglayoutlab/jobs/head_measurements.py`, with the same arithmetic. The circumference is the length of the closed
 * 3D polygon through the 20 equator electrodes of standard64 (the 10–10 equator, where a tape circumference is taken),
 * with no projection; the length is Fpz–Oz, the breadth T7–T8 and the cephalic index 100 × breadth ÷ length.
 */
export const STANDARD64_EQUATOR = [
  'Fpz', 'Fp2', 'AF8', 'F8', 'FT8', 'T8', 'TP8', 'P8', 'PO8', 'O2',
  'Oz', 'O1', 'PO7', 'P7', 'TP7', 'T7', 'FT7', 'F7', 'AF7', 'Fp1',
] as const;

export type EquatorMeasurements = {
  circumferenceMm: number;
  cephalicIndex: number;
  lengthMm: number;
  breadthMm: number;
};

type Xyz = readonly [number, number, number];
const distance = (a: Xyz, b: Xyz) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/**
 * The equator measurements of a standard64 cap given by its electrode names and coordinates (mm), or null when an
 * equator electrode is missing or not finite, or the length or breadth is zero.
 */
export function equatorMeasurements(
  names: readonly string[],
  xyz: readonly (readonly number[])[],
): EquatorMeasurements | null {
  const ring: Xyz[] = [];
  for (const name of STANDARD64_EQUATOR) {
    const point = xyz[names.indexOf(name)];
    if (!point || point.length !== 3 || !point.every(Number.isFinite)) return null;
    ring.push([point[0], point[1], point[2]]);
  }
  // A sequential sum, as the service's plain Python floats add it.
  let circumferenceMm = 0;
  for (let i = 0; i < ring.length; i++) circumferenceMm += distance(ring[i], ring[(i + 1) % ring.length]);
  const at = (name: (typeof STANDARD64_EQUATOR)[number]) => ring[STANDARD64_EQUATOR.indexOf(name)];
  const lengthMm = distance(at('Fpz'), at('Oz'));
  const breadthMm = distance(at('T7'), at('T8'));
  if (!(lengthMm > 0 && breadthMm > 0)) return null;
  return { circumferenceMm, cephalicIndex: (100 * breadthMm) / lengthMm, lengthMm, breadthMm };
}

/** Ernie's own equator, measured on the golden standard64 (C 600.69 mm, CI 74.72). */
export const ERNIE_HEAD_MEASUREMENTS: EquatorMeasurements = (() => {
  const { names, xyz_mm } = mapping.golden.standard64;
  const measured = equatorMeasurements(names, xyz_mm);
  if (!measured) throw new Error('Ernie标准64坐标缺少赤道电极');
  return measured;
})();
