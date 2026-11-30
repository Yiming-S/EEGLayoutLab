/**
 * Electrode diameter and minimum spacing (plan 0005 slice 9, decision K8). The minimum chord distance between electrode
 * centres is 4 mm by default, or 6, 8, 10 or 12 mm. A request carries `min_spacing_mm` only when it is not 4 mm, so a
 * request at the default keeps its bytes and its key.
 */
import type { SavedSummary } from './local-library';

export const SPACINGS_MM = [4, 6, 8, 10, 12] as const;
export type SpacingMm = (typeof SPACINGS_MM)[number];
export type NondefaultSpacingMm = Exclude<SpacingMm, 4>;
export const DEFAULT_SPACING_MM = 4;
export const MAX_SPACING_MM = 12;
/** The diameter and edge-gap inputs: 0 to 12 mm in steps of 0.5 mm. */
export const SPACING_FIELD_STEP_MM = 0.5;

export const isSpacingMm = (value: unknown): value is SpacingMm => SPACINGS_MM.some((spacing) => spacing === value);
export const isNondefaultSpacingMm = (value: unknown): value is NondefaultSpacingMm => isSpacingMm(value) && value !== DEFAULT_SPACING_MM;

/** The member a request carries for a spacing: none at the default 4 mm, else `min_spacing_mm`. */
export const spacingField = (spacing: SpacingMm): { min_spacing_mm?: NondefaultSpacingMm } =>
  spacing === DEFAULT_SPACING_MM ? {} : { min_spacing_mm: spacing };

/** The spacing of a request (absent means 4 mm). */
export function requestSpacingMm(request: { min_spacing_mm?: unknown } | null | undefined): SpacingMm {
  const value = request?.min_spacing_mm;
  return isNondefaultSpacingMm(value) ? value : DEFAULT_SPACING_MM;
}

/**
 * The minimum spacing a saved layout was searched or evaluated under, as the service writes it: a radius search's
 * request (`min_spacing_mm`, absent at 4 mm), a coordinate evaluation's `spacing_mm`; every other record 4 mm (an area
 * layout, and historical rows, whose stored spacing belongs to their own protocol).
 */
export function layoutSpacingMm(record: Partial<Pick<SavedSummary, 'dataset_id' | 'request' | 'spacing_mm'>> | null | undefined): SpacingMm {
  if (record?.dataset_id === 'cache') return requestSpacingMm(record.request);
  if (record?.dataset_id === 'design_evaluation') return isSpacingMm(record.spacing_mm) ? record.spacing_mm : DEFAULT_SPACING_MM;
  return DEFAULT_SPACING_MM;
}

/** A spacing's short label, as record titles and pages show it; the default 4 mm has none. */
export const spacingLabel = (spacing: number) => `最小间距${spacing} mm`;
export const recordSpacingLabel = (record: Partial<Pick<SavedSummary, 'dataset_id' | 'request' | 'spacing_mm'>>) => {
  const spacing = layoutSpacingMm(record);
  return spacing === DEFAULT_SPACING_MM ? '' : spacingLabel(spacing);
};

/** The user's electrode diameter and edge gap, as typed (an empty field is 0 mm; both empty is the default). */
export type SpacingFields = { diameter: string; gap: string };
export const DEFAULT_SPACING_FIELDS: SpacingFields = { diameter: '', gap: '' };
export type SpacingChoice =
  | { ok: true; spacing: SpacingMm; sum: number | null }
  | { ok: false; message: string };

export const SPACING_FIELD_MESSAGE = '电极直径与边缘间隙须为0–12 mm之间的数值，步长0.5 mm。';
export const spacingSumMessage = (sum: number) => `直径与间隙之和为${sum} mm，超过12 mm；最小电极间距最多支持12 mm。`;

function fieldValue(text: string): number | null | undefined {
  const value = text.trim();
  if (!value) return null;
  if (!/^(\d+\.?\d*|\.\d+)$/.test(value)) return undefined;
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 && number <= MAX_SPACING_MM && Number.isInteger(number / SPACING_FIELD_STEP_MM) ? number : undefined;
}

/**
 * The spacing for an electrode diameter plus an edge gap: the smallest available spacing (4, 6, 8, 10 or 12 mm) not
 * below their sum. Both fields empty is the default 4 mm; a sum above 12 mm is refused, as is a field outside 0–12 mm
 * or off the 0.5 mm step.
 */
export function spacingFromFields(fields: SpacingFields): SpacingChoice {
  const diameter = fieldValue(fields.diameter), gap = fieldValue(fields.gap);
  if (diameter === undefined || gap === undefined) return { ok: false, message: SPACING_FIELD_MESSAGE };
  if (diameter === null && gap === null) return { ok: true, spacing: DEFAULT_SPACING_MM, sum: null };
  const sum = (diameter ?? 0) + (gap ?? 0);
  if (sum > MAX_SPACING_MM) return { ok: false, message: spacingSumMessage(sum) };
  return { ok: true, spacing: SPACINGS_MM.find((spacing) => spacing >= sum)!, sum };
}

/**
 * The presets for the spacings 8, 10 and 12 mm: example dry-electrode values, a diameter of 6, 8 or 10 mm plus a 2 mm
 * edge gap. Each is labelled by the spacing it gives, not by an electrode size; its diameter and gap are its second line.
 */
export const SPACING_PRESETS = [
  { id: 'default', label: '默认 4 mm', fields: DEFAULT_SPACING_FIELDS, spacing: 4 },
  { id: 'dry-8', label: '间距 8 mm', fields: { diameter: '6', gap: '2' }, spacing: 8 },
  { id: 'dry-10', label: '间距 10 mm', fields: { diameter: '8', gap: '2' }, spacing: 10 },
  { id: 'dry-12', label: '间距 12 mm', fields: { diameter: '10', gap: '2' }, spacing: 12 },
] as const satisfies readonly { id: string; label: string; fields: SpacingFields; spacing: SpacingMm }[];
export const SPACING_PRESET_NOTE = '示例值，请按实际电极修改。';
export const presetFieldsLabel = (fields: SpacingFields) => `直径${fields.diameter} + 间隙${fields.gap} mm`;

/**
 * The fields a page restores for a spacing (from its address or a saved request): the preset's for 8, 10 and 12 mm, a
 * diameter of s − 2 mm with a 2 mm gap for 6 mm, and empty fields for the default.
 */
export function fieldsForSpacing(spacing: SpacingMm): SpacingFields {
  if (spacing === DEFAULT_SPACING_MM) return DEFAULT_SPACING_FIELDS;
  const preset = SPACING_PRESETS.find((item) => item.spacing === spacing);
  return preset ? { ...preset.fields } : { diameter: String(spacing - 2), gap: '2' };
}

/** The `spacing` address parameter: present only when not 4 mm; anything else than 6, 8, 10 or 12 is invalid. */
export function parseSpacingParam(value: string | null): SpacingMm | null {
  if (value === null) return DEFAULT_SPACING_MM;
  const spacing = Number(value);
  return /^\d+$/.test(value) && isNondefaultSpacingMm(spacing) ? spacing : null;
}

/**
 * Whether a design's points are all at least `spacing` apart, the evaluation's own check at a spacing other than 4 mm
 * (`jsjson.hypot < s − 1e-7` refuses). At 4 mm the service's design check alone decides, so this says nothing new.
 */
export function meetsSpacing(points: readonly (readonly number[])[], spacing: SpacingMm) {
  if (spacing === DEFAULT_SPACING_MM) return true;
  for (let i = 0; i < points.length; i++)
    for (let j = i + 1; j < points.length; j++)
      if (Math.hypot(...points[i].map((value, axis) => value - points[j][axis])) < spacing - 1e-7) return false;
  return true;
}
export const spacingRefusal = (spacing: number) => `最小直线点距需达到${spacing} mm；请修改坐标后计算。`;
