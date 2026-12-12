import { DESIGN_ELECTRODES, validateDesign, type ElectrodeDesign } from '../../lib/design-decision.ts';

/**
 * A design of 8 to 63 points (plan 0005, decision K4). The page evaluates it, runs its position offsets (slice 5) and
 * its session robustness under protocol standard/2, hands it to a study (slice 6) and to signal simulation (slice 8).
 */
export const isPartialDesign = (design: Pick<ElectrodeDesign, 'xyz_mm'> | null | undefined): boolean =>
  !!design && design.xyz_mm.length < DESIGN_ELECTRODES;

/** The names a design is shown, exported and evaluated with: its own, else E1 … En. */
export const designNames = (design: Pick<ElectrodeDesign, 'xyz_mm' | 'electrode_names'>): string[] =>
  design.electrode_names ?? design.xyz_mm.map((_, index) => `E${index + 1}`);

function brokenName(name: string) {
  if (!name.trim() || name.length > 128) return true;
  for (let index = 0; index < name.length; index++) {
    const code = name.charCodeAt(index);
    if (code < 32 || code === 127) return true;
  }
  return false;
}

/**
 * Edited names checked by the design's own rules, which are the service's (`validateDesign`, mirrored by
 * `core/geometry/electrode_design.validate_design` and the design-submission envelope): one name per point, distinct, not blank, at
 * most 128 UTF-16 units, no control characters. `message` is the validator's refusal, '' for valid names; `invalid`
 * holds the indices of the names that break a rule, a repeated name at each of its places.
 */
export function electrodeNameCheck(design: ElectrodeDesign, names: readonly string[]): { message: string; invalid: Set<number> } {
  let message = '';
  try { validateDesign({ ...design, electrode_names: [...names] }); } catch (caught) { message = caught instanceof Error ? caught.message : String(caught); }
  const seen = new Map<string, number>(), invalid = new Set<number>();
  names.forEach((name, index) => {
    if (brokenName(name)) invalid.add(index);
    const first = seen.get(name);
    if (first === undefined) seen.set(name, index);
    else invalid.add(first).add(index);
  });
  return { message, invalid };
}
