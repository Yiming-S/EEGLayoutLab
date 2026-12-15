import type { Point } from './ernie-mni.ts';
import { plainText } from './i18n/core.ts';
import {
  ERNIE_CRANIAL_FRAME,
  dimensionsFromCircumferenceAndCi,
  morphLayoutToSubject,
  type SubjectHeadProfile,
} from './head-personalization.ts';

export type ShellSizingMode = 'three_size_sml' | 'one_size_universal';
export type PodMountType = 'rigid_pod' | 'spring_plunger' | 'slotted_rail';

export type HardwareArchetype = SubjectHeadProfile & {
  sizeGroup: 'S' | 'M' | 'L';
};

// Hardware parameters (plan 0005 slice 10, decision K9). Every default is an example value with no published source:
// the mount limits are not measured device limits, and the S/M/L sizes and their percentile tags are not measured
// population data. A manufacturer replaces them with its own; the report and the exports record the values used.

/** A mount fits a site when the site's radial stroke and its tangential drift are both at or below its limits. */
export type HardwareMountLimits = { strokeMm: number; driftMm: number };
/** One shell size. Its percentile is a nominal tag shown in labels only; it takes no part in the calculation. */
export type HardwareSizeTier = {
  percentile: number;
  circumferenceMm: number;
  cephalicIndex: number;
  vertexHeightMm: number;
};
/** A head-shape extreme. It keeps the M circumference, so only its shape is a parameter. */
export type HardwareShapeExtreme = { cephalicIndex: number; vertexHeightMm: number };
export type HardwareParameters = {
  rigidPod: HardwareMountLimits;
  springPlunger: HardwareMountLimits;
  sizes: { S: HardwareSizeTier; M: HardwareSizeTier; L: HardwareSizeTier };
  shapes: { dolicho: HardwareShapeExtreme; brachy: HardwareShapeExtreme };
  /** Three-size mode: the share of the M-to-S and M-to-L displacement each S/M/L shell covers. */
  threeSizeTierFactor: number;
};

function deepFreeze<T>(value: T): T {
  if (value && typeof value === 'object') {
    for (const inner of Object.values(value)) deepFreeze(inner);
    Object.freeze(value);
  }
  return value;
}

/** The values used before they became parameters: example values, no published source. */
export const DEFAULT_HARDWARE_PARAMETERS: HardwareParameters = deepFreeze({
  rigidPod: { strokeMm: 3.5, driftMm: 2.5 },
  springPlunger: { strokeMm: 9, driftMm: 6.5 },
  sizes: {
    S: { percentile: 10, circumferenceMm: 540, cephalicIndex: 78.5, vertexHeightMm: 123.5 },
    M: { percentile: 50, circumferenceMm: 572, cephalicIndex: 77.8, vertexHeightMm: 130.5 },
    L: { percentile: 90, circumferenceMm: 605, cephalicIndex: 77.2, vertexHeightMm: 137.5 },
  },
  shapes: {
    dolicho: { cephalicIndex: 72.8, vertexHeightMm: 131.5 },
    brachy: { cephalicIndex: 84.0, vertexHeightMm: 129.5 },
  },
  threeSizeTierFactor: 0.34,
});

/**
 * The source marker of a set of values: all at their defaults are example values with no published source, all changed
 * are the user's, and a mix is partly example values, so the values left at their defaults keep that label.
 */
export type HardwareParameterSource =
  | 'example_values_no_published_source'
  | 'partly_example_values_no_published_source'
  | 'user_values';
export const HARDWARE_PARAMETER_SOURCE_LABEL: Record<HardwareParameterSource, string> = {
  example_values_no_published_source: '示例值，无公开来源',
  partly_example_values_no_published_source: '部分为示例值，无公开来源',
  user_values: '用户输入值',
};

export type HardwareParameterId =
  | 'rigidPod.strokeMm'
  | 'rigidPod.driftMm'
  | 'springPlunger.strokeMm'
  | 'springPlunger.driftMm'
  | `sizes.${'S' | 'M' | 'L'}.${keyof HardwareSizeTier}`
  | `shapes.${'dolicho' | 'brachy'}.${keyof HardwareShapeExtreme}`
  | 'threeSizeTierFactor';

/**
 * An editable parameter: its name in messages, its key in the exports (as the CSV comment writes it) and its accepted
 * range (inclusive; the tier factor excludes 0).
 */
export type HardwareParameterField = {
  id: HardwareParameterId;
  name: string;
  key: string;
  unit: 'mm' | '';
  min: number;
  max: number;
  step: number;
};

/**
 * The accepted ranges. Mount limits 0–30 mm. Percentile tags 1–99. Circumference 460–680 mm and CI 65–95, the range
 * the shell morph accepts (`dimensionsFromCircumferenceAndCi`). Vertex height 100–170 mm, wider than the adult
 * 104–152 mm of the photo calibration. Tier factor above 0 and at most 1.
 */
const MOUNT_RANGE = { unit: 'mm', min: 0, max: 30, step: 0.1 } as const;
const SIZE_RANGES = {
  percentile: { unit: '', min: 1, max: 99, step: 1 },
  circumferenceMm: { unit: 'mm', min: 460, max: 680, step: 1 },
  cephalicIndex: { unit: '', min: 65, max: 95, step: 0.1 },
  vertexHeightMm: { unit: 'mm', min: 100, max: 170, step: 0.5 },
} as const;
const SIZE_NAMES = { S: 'S 码', M: 'M 码', L: 'L 码' } as const;
const SHAPE_NAMES = { dolicho: '长头型极值', brachy: '圆阔头型极值' } as const;
const QUANTITY_NAMES = { percentile: '百分位标签', circumferenceMm: '头围', cephalicIndex: ' CI', vertexHeightMm: '颅顶高度' } as const;
const QUANTITY_KEYS = {
  percentile: 'percentile_tag',
  circumferenceMm: 'circumference_mm',
  cephalicIndex: 'cephalic_index',
  vertexHeightMm: 'vertex_height_mm',
} as const;

export const HARDWARE_PARAMETER_FIELDS: readonly HardwareParameterField[] = [
  { id: 'rigidPod.strokeMm', name: '刚性壳体直装的法向行程上限', key: 'rigid_pod_max_radial_stroke_mm', ...MOUNT_RANGE },
  { id: 'rigidPod.driftMm', name: '刚性壳体直装的切向漂移上限', key: 'rigid_pod_max_tangential_drift_mm', ...MOUNT_RANGE },
  { id: 'springPlunger.strokeMm', name: '弹性顶针的法向行程上限', key: 'spring_plunger_max_radial_stroke_mm', ...MOUNT_RANGE },
  { id: 'springPlunger.driftMm', name: '弹性顶针的切向漂移上限', key: 'spring_plunger_max_tangential_drift_mm', ...MOUNT_RANGE },
  ...(['S', 'M', 'L'] as const).flatMap((size) =>
    (['percentile', 'circumferenceMm', 'cephalicIndex', 'vertexHeightMm'] as const).map((quantity) => ({
      id: `sizes.${size}.${quantity}` as const,
      name: SIZE_NAMES[size] + QUANTITY_NAMES[quantity],
      key: `${size}_${QUANTITY_KEYS[quantity]}`,
      ...SIZE_RANGES[quantity],
    })),
  ),
  ...(['dolicho', 'brachy'] as const).flatMap((shape) =>
    (['cephalicIndex', 'vertexHeightMm'] as const).map((quantity) => ({
      id: `shapes.${shape}.${quantity}` as const,
      name: SHAPE_NAMES[shape] + QUANTITY_NAMES[quantity],
      key: `${shape}M_${QUANTITY_KEYS[quantity]}`,
      ...SIZE_RANGES[quantity],
    })),
  ),
  { id: 'threeSizeTierFactor', name: '三尺码覆盖系数', key: 'three_size_tier_factor', unit: '', min: 0, max: 1, step: 0.01 },
];
const ALL_PARAMETER_IDS: readonly HardwareParameterId[] = HARDWARE_PARAMETER_FIELDS.map((field) => field.id);

/**
 * The groups the panel and the exports mark one by one: the mount limits (shown with the mount recommendations), the
 * sizes and shape extremes, and the three-size tier factor.
 */
export type HardwareParameterGroup = 'mount_limits' | 'sizes' | 'three_size_tier_factor';
export const HARDWARE_PARAMETER_GROUPS: Readonly<Record<HardwareParameterGroup, readonly HardwareParameterId[]>> = deepFreeze({
  mount_limits: ALL_PARAMETER_IDS.filter((id) => id.startsWith('rigidPod.') || id.startsWith('springPlunger.')),
  sizes: ALL_PARAMETER_IDS.filter((id) => id.startsWith('sizes.') || id.startsWith('shapes.')),
  three_size_tier_factor: ['threeSizeTierFactor'],
});
/** The values the strokes and drifts depend on: the sizes and shapes without their percentile tags, and the tier factor. */
export const HARDWARE_GEOMETRY_PARAMETER_IDS: readonly HardwareParameterId[] = deepFreeze(
  ALL_PARAMETER_IDS.filter((id) => id.startsWith('shapes.') || id === 'threeSizeTierFactor' || (id.startsWith('sizes.') && !id.endsWith('.percentile'))),
);

export function hardwareParameterValue(parameters: HardwareParameters, id: HardwareParameterId): number {
  let value: unknown = parameters;
  for (const key of id.split('.')) value = (value as Record<string, unknown> | undefined)?.[key];
  return value as number;
}

/** A copy of the parameters with one value replaced. */
export function withHardwareParameter(
  parameters: HardwareParameters,
  id: HardwareParameterId,
  value: number,
): HardwareParameters {
  const next = structuredClone(parameters);
  const keys = id.split('.');
  let target = next as unknown as Record<string, unknown>;
  for (const key of keys.slice(0, -1)) target = target[key] as Record<string, unknown>;
  target[keys[keys.length - 1]] = value;
  return next;
}

/** Whether a value equals its example default (a value typed back to it is an example value again). */
export function isExampleHardwareParameter(parameters: HardwareParameters, id: HardwareParameterId): boolean {
  return hardwareParameterValue(parameters, id) === hardwareParameterValue(DEFAULT_HARDWARE_PARAMETERS, id);
}

/** The source marker of the given values, all 21 when none are named. */
export function hardwareParameterSource(
  parameters: HardwareParameters,
  ids: readonly HardwareParameterId[] = ALL_PARAMETER_IDS,
): HardwareParameterSource {
  const examples = ids.filter((id) => isExampleHardwareParameter(parameters, id)).length;
  if (examples === ids.length) return 'example_values_no_published_source';
  return examples ? 'partly_example_values_no_published_source' : 'user_values';
}

/** The source marker of each group. */
export function hardwareParameterSources(parameters: HardwareParameters): Record<HardwareParameterGroup, HardwareParameterSource> {
  return {
    mount_limits: hardwareParameterSource(parameters, HARDWARE_PARAMETER_GROUPS.mount_limits),
    sizes: hardwareParameterSource(parameters, HARDWARE_PARAMETER_GROUPS.sizes),
    three_size_tier_factor: hardwareParameterSource(parameters, HARDWARE_PARAMETER_GROUPS.three_size_tier_factor),
  };
}

/** The export keys of the values that differ from the example values, in field order; every other value is an example. */
export function changedHardwareParameterKeys(parameters: HardwareParameters): string[] {
  return HARDWARE_PARAMETER_FIELDS.filter((field) => !isExampleHardwareParameter(parameters, field.id)).map((field) => field.key);
}

/** The text of each parameter as an input shows it. */
export type HardwareParameterDrafts = Record<HardwareParameterId, string>;
export function hardwareParameterDrafts(parameters: HardwareParameters = DEFAULT_HARDWARE_PARAMETERS): HardwareParameterDrafts {
  return Object.fromEntries(
    HARDWARE_PARAMETER_FIELDS.map((field) => [field.id, String(hardwareParameterValue(parameters, field.id))]),
  ) as HardwareParameterDrafts;
}
/** Typed texts as parameters; an empty or unreadable text is NaN, which the validator reports. */
export function parseHardwareParameterDrafts(drafts: Partial<HardwareParameterDrafts>): HardwareParameters {
  let parameters: HardwareParameters = structuredClone(DEFAULT_HARDWARE_PARAMETERS);
  for (const field of HARDWARE_PARAMETER_FIELDS) {
    const text = (drafts[field.id] ?? '').trim();
    parameters = withHardwareParameter(parameters, field.id, text ? Number(text) : Number.NaN);
  }
  return parameters;
}

export type HardwareParameterProblem = { fields: HardwareParameterId[]; message: string };

export const HARDWARE_TIER_FACTOR_MESSAGE = '三尺码覆盖系数须大于0且不超过1';

/** Every problem of a parameter set, in field order; an empty list means it can be used. */
export function validateHardwareParameters(parameters: HardwareParameters): HardwareParameterProblem[] {
  const problems: HardwareParameterProblem[] = [];
  const finite = new Set<HardwareParameterId>();
  for (const field of HARDWARE_PARAMETER_FIELDS) {
    const value = hardwareParameterValue(parameters, field.id);
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      problems.push({ fields: [field.id], message: `${field.name}须为有限数值` });
      continue;
    }
    finite.add(field.id);
    if (field.id === 'threeSizeTierFactor') {
      if (!(value > 0 && value <= 1)) problems.push({ fields: [field.id], message: HARDWARE_TIER_FACTOR_MESSAGE });
    } else if (!(value >= field.min && value <= field.max)) {
      problems.push({
        fields: [field.id],
        message: `${field.name}须在${field.min}–${field.max}${field.unit ? ' ' + field.unit : ''}之间`,
      });
    } else if (field.id.endsWith('.percentile') && !Number.isInteger(value)) {
      // A percentile tag names an archetype (P10, `size_S_p10`), so it is a whole number.
      problems.push({ fields: [field.id], message: `${field.name}须为整数` });
    }
  }
  const order = (message: string, ...ids: HardwareParameterId[]) => {
    if (!ids.every((id) => finite.has(id))) return;
    const values = ids.map((id) => hardwareParameterValue(parameters, id));
    if (!values.every((value, i) => i === 0 || values[i - 1] < value)) problems.push({ fields: ids, message });
  };
  const notAbove = (message: string, rigid: HardwareParameterId, spring: HardwareParameterId) => {
    if (finite.has(rigid) && finite.has(spring) && hardwareParameterValue(parameters, rigid) > hardwareParameterValue(parameters, spring)) {
      problems.push({ fields: [rigid, spring], message });
    }
  };
  notAbove('刚性壳体直装的法向行程上限不能高于弹性顶针的法向行程上限', 'rigidPod.strokeMm', 'springPlunger.strokeMm');
  notAbove('刚性壳体直装的切向漂移上限不能高于弹性顶针的切向漂移上限', 'rigidPod.driftMm', 'springPlunger.driftMm');
  order('头围须满足 S 码 < M 码 < L 码', 'sizes.S.circumferenceMm', 'sizes.M.circumferenceMm', 'sizes.L.circumferenceMm');
  order('百分位标签须满足 S 码 < M 码 < L 码', 'sizes.S.percentile', 'sizes.M.percentile', 'sizes.L.percentile');
  order('长头型极值 CI 须小于 M 码 CI', 'shapes.dolicho.cephalicIndex', 'sizes.M.cephalicIndex');
  order('圆阔头型极值 CI 须大于 M 码 CI', 'sizes.M.cephalicIndex', 'shapes.brachy.cephalicIndex');
  return problems;
}

// Label numbers: a value that is not a number yet (a field being typed) shows as a dash.
const shown = (value: number, text: (value: number) => string) => (Number.isFinite(value) ? text(value) : '—');
/** A percentile tag (10 reads P10). */
export const formatPercentileTag = (value: number) => shown(value, String);
/** A circumference in centimetres to 0.1 cm (540 mm reads 54.0). */
export const formatCircumferenceCm = (mm: number) => shown(mm, (v) => (v / 10).toFixed(1));
const formatCi = (value: number) => shown(value, (v) => v.toFixed(1));
/** A mount limit as given (3.5 reads 3.5, 9 reads 9). */
export const formatMountLimitMm = (mm: number) => shown(mm, String);

/**
 * Five cranial archetypes: S, M and L shells (by default tagged P10, P50 and P90) plus the dolichocephalic
 * (long-narrow) and brachycephalic (broad-round) shape extremes at the M circumference. Their labels state their values.
 */
export function hardwareArchetypes(parameters: HardwareParameters = DEFAULT_HARDWARE_PARAMETERS): HardwareArchetype[] {
  const { S, M, L } = parameters.sizes;
  const { dolicho, brachy } = parameters.shapes;
  const size = (group: 'S' | 'M' | 'L', name: string, tier: HardwareSizeTier): HardwareArchetype => ({
    id: `size_${group}_p${formatPercentileTag(tier.percentile)}`,
    sizeGroup: group,
    label: `${group} ${name}（P${formatPercentileTag(tier.percentile)} · 头围 ${formatCircumferenceCm(tier.circumferenceMm)} cm）`,
    circumferenceMm: tier.circumferenceMm,
    cephalicIndex: tier.cephalicIndex,
    vertexHeightMm: tier.vertexHeightMm,
  });
  const shape = (id: string, name: string, extreme: HardwareShapeExtreme): HardwareArchetype => ({
    id,
    sizeGroup: 'M',
    label: `${name}（头围 ${formatCircumferenceCm(M.circumferenceMm)} cm · CI ${formatCi(extreme.cephalicIndex)}）`,
    circumferenceMm: M.circumferenceMm,
    cephalicIndex: extreme.cephalicIndex,
    vertexHeightMm: extreme.vertexHeightMm,
  });
  return [
    size('S', '小码', S),
    size('M', '中码', M),
    size('L', '大码', L),
    shape('shape_M_dolicho', '长头型极值', dolicho),
    shape('shape_M_brachy', '圆阔头型极值', brachy),
  ];
}

/** The archetypes at the default (example) parameters. */
export const HARDWARE_SIZE_ARCHETYPES: readonly HardwareArchetype[] = deepFreeze(hardwareArchetypes());

/**
 * How much the outline of a size grows against its default outline: breadth (x) and length (y) of the edited
 * circumference and CI over the default ones; exactly 1 at the defaults.
 */
export function sizeOutlineScale(parameters: HardwareParameters, group: 'S' | 'M' | 'L'): { x: number; y: number } {
  const tier = parameters.sizes[group];
  const base = DEFAULT_HARDWARE_PARAMETERS.sizes[group];
  const now = dimensionsFromCircumferenceAndCi(tier.circumferenceMm, tier.cephalicIndex);
  const was = dimensionsFromCircumferenceAndCi(base.circumferenceMm, base.cephalicIndex);
  return { x: now.breadthMm / was.breadthMm, y: now.lengthMm / was.lengthMm };
}

export type HardwareElectrodeSpec = {
  index: number;
  name: string;
  region: number;
  /** Outward unit surface normal in anatomical mm space (for spring plunger axis orientation). */
  normal: Point;
  /** Nominal coordinates for S, M, L shells (mm). */
  coordsBySizeMm: {
    S: Point;
    M: Point;
    L: Point;
    dolichoM: Point;
    brachyM: Point;
  };
  /** Peak-to-peak radial compression stroke along outward normal required under the selected shell mode (mm). */
  radialStrokeMm: number;
  /** Peak lateral/tangential arc drift perpendicular to normal under the selected shell mode (mm). */
  tangentialDriftMm: number;
  /** Full S-to-L Euclidean span if built as a single un-sized shell (mm). */
  sToLSpanMm: number;
  /** Dolicho-to-Brachy shape drift at fixed head circumference (mm). */
  cephalicDriftMm: number;
  mountType: PodMountType;
};

export type HardwareSizingReport = {
  designName: string;
  sizingMode: ShellSizingMode;
  electrodeCount: number;
  regionCount: number;
  /** The parameters this report used, the source marker of the whole set and of each group, and the archetypes they gave. */
  parameters: HardwareParameters;
  parameterSource: HardwareParameterSource;
  parameterSources: Record<HardwareParameterGroup, HardwareParameterSource>;
  archetypes: HardwareArchetype[];
  electrodes: HardwareElectrodeSpec[];
  summary: {
    maxRadialStrokeMm: number;
    meanRadialStrokeMm: number;
    maxTangentialDriftMm: number;
    maxCephalicDriftMm: number;
    worstMinSpacingMm: number;
    requiredMinSpacingMm?: number;
    spacingSafe?: boolean;
    mountCounts: Record<PodMountType, number>;
  };
};

const sub = (a: Point, b: Point): Point => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: Point, b: Point) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: Point) => Math.sqrt(dot(a, a));

function outwardNormal(p: Point): Point {
  const { origin, ex, ey, ez, breadthMm, lengthMm, vertexHeightMm } = ERNIE_CRANIAL_FRAME;
  const rel = sub(p, origin);
  const lx = dot(rel, ex);
  const ly = dot(rel, ey);
  const lz = dot(rel, ez);
  // Ellipsoidal gradient normal grad(x^2/a^2 + y^2/b^2 + z^2/c^2)
  const gx = lx / ((breadthMm / 2) ** 2 || 1);
  const gy = ly / ((lengthMm / 2) ** 2 || 1);
  const gz = lz / (vertexHeightMm ** 2 || 1);
  const wx = ex[0] * gx + ey[0] * gy + ez[0] * gz;
  const wy = ex[1] * gx + ey[1] * gy + ez[1] * gz;
  const wz = ex[2] * gx + ey[2] * gy + ez[2] * gz;
  const len = Math.hypot(wx, wy, wz) || 1;
  return [Number((wx / len).toFixed(4)), Number((wy / len).toFixed(4)), Number((wz / len).toFixed(4))];
}

/**
 * Rigid pod when the stroke and the drift are both at or below the rigid limits, else spring plunger when both are at
 * or below the spring limits, else slotted rail. The labels in podMountLabel state the same limits.
 */
export function classifyPodMount(
  radialStrokeMm: number,
  tangentialDriftMm: number,
  limits: Pick<HardwareParameters, 'rigidPod' | 'springPlunger'> = DEFAULT_HARDWARE_PARAMETERS,
): PodMountType {
  const { rigidPod, springPlunger } = limits;
  if (radialStrokeMm <= rigidPod.strokeMm && tangentialDriftMm <= rigidPod.driftMm) return 'rigid_pod';
  if (radialStrokeMm <= springPlunger.strokeMm && tangentialDriftMm <= springPlunger.driftMm) return 'spring_plunger';
  return 'slotted_rail';
}

export function podMountLabel(
  kind: PodMountType,
  limits: Pick<HardwareParameters, 'rigidPod' | 'springPlunger'> = DEFAULT_HARDWARE_PARAMETERS,
): string {
  const rigid = limits.rigidPod;
  const spring = limits.springPlunger;
  switch (kind) {
    case 'rigid_pod':
      return `刚性壳体直装（行程≤${formatMountLimitMm(rigid.strokeMm)} mm且漂移≤${formatMountLimitMm(rigid.driftMm)} mm）`;
    case 'spring_plunger':
      return `弹性顶针/硅胶悬臂（行程≤${formatMountLimitMm(spring.strokeMm)} mm且漂移≤${formatMountLimitMm(spring.driftMm)} mm）`;
    case 'slotted_rail':
      return `分档滑槽/可调悬臂（行程>${formatMountLimitMm(spring.strokeMm)} mm或漂移>${formatMountLimitMm(spring.driftMm)} mm）`;
  }
}

/**
 * Computes S/M/L reference coordinates, normal axes, cephalic shape drift, and required
 * spring/slider mechanical tolerances for any 2–64 electrode layout, under the given hardware parameters
 * (the example defaults when none are given). Parameters that fail validateHardwareParameters are refused.
 */
export function analyzeHardwareSizing(
  templateXyzMm: readonly Point[],
  regionIndices: readonly number[],
  options: {
    designName?: string;
    sizingMode?: ShellSizingMode;
    electrodeNames?: readonly string[];
    parameters?: HardwareParameters;
    minSpacingMm?: number;
  } = {},
): HardwareSizingReport {
  if (templateXyzMm.length < 2) {
    throw new Error('硬件尺码与公差分析至少需要2个电极坐标');
  }
  const parameters = structuredClone(options.parameters ?? DEFAULT_HARDWARE_PARAMETERS);
  const problems = validateHardwareParameters(parameters);
  if (problems.length) throw new Error(problems[0].message);
  const tierFactor = parameters.threeSizeTierFactor;
  const sizingMode = options.sizingMode ?? 'three_size_sml';
  const minSpacingMm = options.minSpacingMm ?? 4.0;
  const archetypes = hardwareArchetypes(parameters);
  const morphed = archetypes.map((arch) =>
    morphLayoutToSubject(templateXyzMm, regionIndices, arch, options.electrodeNames, minSpacingMm),
  );
  const [resS, resM, resL, resDolicho, resBrachy] = morphed;

  const mountCounts: Record<PodMountType, number> = {
    rigid_pod: 0,
    spring_plunger: 0,
    slotted_rail: 0,
  };
  const electrodes: HardwareElectrodeSpec[] = [];
  let maxRadial = 0;
  let sumRadial = 0;
  let maxTangential = 0;
  let maxCephalic = 0;

  for (let i = 0; i < templateXyzMm.length; i++) {
    const n = outwardNormal(resM.rows[i].subjectMm);
    const pS = resS.rows[i].subjectMm;
    const pM = resM.rows[i].subjectMm;
    const pL = resL.rows[i].subjectMm;
    const pDol = resDolicho.rows[i].subjectMm;
    const pBra = resBrachy.rows[i].subjectMm;

    // Under `one_size_universal`, one M-centered frame must accommodate S, M, L, Dolicho, Brachy.
    // Under `three_size_sml`, each S/M/L shell covers the tier factor's share (0.34 by default, about a third) of the
    // M–S and M–L displacement, plus the full Dolicho–Brachy shape variation.
    const candidates =
      sizingMode === 'one_size_universal'
        ? [pS, pM, pL, pDol, pBra]
        : [
            pM,
            pDol,
            pBra,
            [
              pM[0] + (pS[0] - pM[0]) * tierFactor,
              pM[1] + (pS[1] - pM[1]) * tierFactor,
              pM[2] + (pS[2] - pM[2]) * tierFactor,
            ] as Point,
            [
              pM[0] + (pL[0] - pM[0]) * tierFactor,
              pM[1] + (pL[1] - pM[1]) * tierFactor,
              pM[2] + (pL[2] - pM[2]) * tierFactor,
            ] as Point,
          ];

    let minNormalProj = Infinity;
    let maxNormalProj = -Infinity;
    let peakTangential = 0;

    for (const c of candidates) {
      const diff = sub(c, pM);
      const radialProj = dot(diff, n);
      if (radialProj < minNormalProj) minNormalProj = radialProj;
      if (radialProj > maxNormalProj) maxNormalProj = radialProj;
      const tangVec: Point = [
        diff[0] - radialProj * n[0],
        diff[1] - radialProj * n[1],
        diff[2] - radialProj * n[2],
      ];
      const tang = norm(tangVec);
      if (tang > peakTangential) peakTangential = tang;
    }

    const radialStrokeMm = maxNormalProj - minNormalProj;
    const tangentialDriftMm = peakTangential;
    const sToLSpanMm = norm(sub(pL, pS));
    const cephalicDriftMm = norm(sub(pBra, pDol));
    const mountType = classifyPodMount(radialStrokeMm, tangentialDriftMm, parameters);
    mountCounts[mountType] += 1;

    sumRadial += radialStrokeMm;
    if (radialStrokeMm > maxRadial) maxRadial = radialStrokeMm;
    if (tangentialDriftMm > maxTangential) maxTangential = tangentialDriftMm;
    if (cephalicDriftMm > maxCephalic) maxCephalic = cephalicDriftMm;

    electrodes.push({
      index: i,
      name: resM.rows[i].name,
      region: resM.rows[i].region,
      normal: n,
      coordsBySizeMm: { S: pS, M: pM, L: pL, dolichoM: pDol, brachyM: pBra },
      radialStrokeMm,
      tangentialDriftMm,
      sToLSpanMm,
      cephalicDriftMm,
      mountType,
    });
  }

  const worstMinSpacingMm = Math.min(...morphed.map((m) => m.subjectMinSpacingMm));

  return {
    designName: options.designName ?? '当前电极布局',
    sizingMode,
    electrodeCount: templateXyzMm.length,
    regionCount: new Set(regionIndices).size,
    parameters,
    parameterSource: hardwareParameterSource(parameters),
    parameterSources: hardwareParameterSources(parameters),
    archetypes,
    electrodes,
    summary: {
      maxRadialStrokeMm: maxRadial,
      meanRadialStrokeMm: sumRadial / electrodes.length,
      maxTangentialDriftMm: maxTangential,
      maxCephalicDriftMm: maxCephalic,
      worstMinSpacingMm,
      ...(minSpacingMm !== 4.0
        ? {
            requiredMinSpacingMm: minSpacingMm,
            spacingSafe: worstMinSpacingMm >= minSpacingMm - 1e-6,
          }
        : {}),
      mountCounts,
    },
  };
}

/**
 * The parameters of a report as the exports record them, keyed as the CSV comment writes them: the source marker of
 * the whole set and of each group, the keys of the values changed from the examples, the mount limits, the tier factor
 * and each archetype's percentile tag (S/M/L) and size.
 */
export function hardwareParameterRecord(
  report: Pick<HardwareSizingReport, 'parameters' | 'parameterSource' | 'parameterSources'>,
) {
  const p = report.parameters;
  const tier = (t: HardwareSizeTier) => ({
    percentile_tag: t.percentile,
    circumference_mm: t.circumferenceMm,
    cephalic_index: t.cephalicIndex,
    vertex_height_mm: t.vertexHeightMm,
  });
  const shape = (s: HardwareShapeExtreme) => ({
    circumference_mm: p.sizes.M.circumferenceMm,
    cephalic_index: s.cephalicIndex,
    vertex_height_mm: s.vertexHeightMm,
  });
  return {
    source: report.parameterSource,
    sources: { ...report.parameterSources },
    changed_values: changedHardwareParameterKeys(p),
    mount_limits: {
      rigid_pod: { max_radial_stroke_mm: p.rigidPod.strokeMm, max_tangential_drift_mm: p.rigidPod.driftMm },
      spring_plunger: { max_radial_stroke_mm: p.springPlunger.strokeMm, max_tangential_drift_mm: p.springPlunger.driftMm },
    },
    three_size_tier_factor: p.threeSizeTierFactor,
    sizes: {
      S: tier(p.sizes.S),
      M: tier(p.sizes.M),
      L: tier(p.sizes.L),
      dolichoM: shape(p.shapes.dolicho),
      brachyM: shape(p.shapes.brachy),
    },
  };
}

/**
 * The CSV comment's parameter pairs, flattened from hardwareParameterRecord (`parameter_source=…; mount_limits_source=…;
 * …; changed_values=…; …`). The changed keys are joined by `|` (`none` when every value is an example).
 */
function csvParameterPairs(report: HardwareSizingReport): string {
  const record = hardwareParameterRecord(report);
  const pairs: string[] = [`parameter_source=${record.source}`];
  for (const [group, source] of Object.entries(record.sources)) pairs.push(`${group}_source=${source}`);
  pairs.push(`changed_values=${record.changed_values.length ? record.changed_values.join('|') : 'none'}`);
  for (const [mount, limits] of Object.entries(record.mount_limits)) {
    for (const [key, value] of Object.entries(limits)) pairs.push(`${mount}_${key}=${value}`);
  }
  pairs.push(`three_size_tier_factor=${record.three_size_tier_factor}`);
  for (const [size, values] of Object.entries(record.sizes)) {
    for (const [key, value] of Object.entries(values)) pairs.push(`${size}_${key}=${value}`);
  }
  return pairs.join('; ');
}

function csvCell(value: string | number): string {
  const cell = String(value);
  return /[",\r\n]/.test(cell) || cell.trim() !== cell ? '"' + cell.replaceAll('"', '""') + '"' : cell;
}

export function exportHardwareCadCsv(report: HardwareSizingReport): string {
  // The design's name (a record's title) without the page's isolates around a plugin's text (`plainText`), here and in the JSON.
  const comment = `# schema=eeg-hardware-sizing-reference/1; design=${plainText(report.designName).replace(/[\r\n;]/g, ' ')}; sizing_mode=${report.sizingMode}; unit=mm; ${csvParameterPairs(report)}`;
  const header =
    'electrode,region,S_x_mm,S_y_mm,S_z_mm,M_x_mm,M_y_mm,M_z_mm,L_x_mm,L_y_mm,L_z_mm,normal_x,normal_y,normal_z,radial_stroke_mm,tangential_drift_mm,cephalic_drift_mm,mount_type';
  const rows = report.electrodes.map((e) => {
    const { S, M, L } = e.coordsBySizeMm;
    return [
      e.name,
      e.region,
      S[0].toFixed(2),
      S[1].toFixed(2),
      S[2].toFixed(2),
      M[0].toFixed(2),
      M[1].toFixed(2),
      M[2].toFixed(2),
      L[0].toFixed(2),
      L[1].toFixed(2),
      L[2].toFixed(2),
      e.normal[0].toFixed(4),
      e.normal[1].toFixed(4),
      e.normal[2].toFixed(4),
      e.radialStrokeMm.toFixed(2),
      e.tangentialDriftMm.toFixed(2),
      e.cephalicDriftMm.toFixed(2),
      e.mountType,
    ]
      .map(csvCell)
      .join(',');
  });
  return [comment, header, ...rows].join('\n');
}

export function exportHardwareCadJson(report: HardwareSizingReport): string {
  return JSON.stringify(
    {
      schema: 'eeg-hardware-sizing-reference/1',
      design_name: plainText(report.designName),
      sizing_mode: report.sizingMode,
      electrode_count: report.electrodeCount,
      region_count: report.regionCount,
      parameters: hardwareParameterRecord(report),
      archetypes: report.archetypes,
      summary: {
        max_radial_stroke_mm: Number(report.summary.maxRadialStrokeMm.toFixed(3)),
        mean_radial_stroke_mm: Number(report.summary.meanRadialStrokeMm.toFixed(3)),
        max_tangential_drift_mm: Number(report.summary.maxTangentialDriftMm.toFixed(3)),
        max_cephalic_drift_mm: Number(report.summary.maxCephalicDriftMm.toFixed(3)),
        worst_min_spacing_mm: Number(report.summary.worstMinSpacingMm.toFixed(3)),
        ...(report.summary.requiredMinSpacingMm !== undefined
          ? {
              required_min_spacing_mm: Number(report.summary.requiredMinSpacingMm.toFixed(3)),
              spacing_safe: report.summary.spacingSafe,
            }
          : {}),
        mount_counts: report.summary.mountCounts,
      },
      electrodes: report.electrodes.map((e) => ({
        electrode: e.name,
        region: e.region,
        normal_unit: e.normal,
        coordinates_mm: e.coordsBySizeMm,
        radial_stroke_mm: Number(e.radialStrokeMm.toFixed(3)),
        tangential_drift_mm: Number(e.tangentialDriftMm.toFixed(3)),
        s_to_l_span_mm: Number(e.sToLSpanMm.toFixed(3)),
        cephalic_drift_mm: Number(e.cephalicDriftMm.toFixed(3)),
        recommended_mount: e.mountType,
      })),
    },
    null,
    2,
  );
}
