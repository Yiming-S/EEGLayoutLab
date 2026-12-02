/** Bounds of a number typed into a field (`NumberDraftInput`). */
export type NumberBounds = { min: number; max: number; integer?: boolean };

/**
 * The value of a number field's text, or null while the text is no value in its bounds: empty, partial ("0.", "-"),
 * out of range or, for an integer field, fractional. The field keeps such text as typed and keeps its last value.
 */
export function parseBoundedNumber(text: string, { min, max, integer = false }: NumberBounds): number | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value < min || value > max || (integer && !Number.isInteger(value))) return null;
  return value;
}
