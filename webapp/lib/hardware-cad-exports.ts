import type { Point } from './ernie-mni.ts';
import {
  HARDWARE_PARAMETER_SOURCE_LABEL,
  formatCircumferenceCm,
  formatPercentileTag,
  hardwareParameterRecord,
  type HardwareElectrodeSpec,
  type HardwareSizingReport,
  type PodMountType,
  type ShellSizingMode,
} from './hardware-sizing.ts';
import {
  ERNIE_CRANIAL_FRAME,
  dimensionsFromCircumferenceAndCi,
} from './head-personalization.ts';
import { plainText, translateText, type Locale } from './i18n/core.ts';
import { advance, escape, wrap } from './layout-figure.ts';

export const HARDWARE_SIZING_SCHEMA = 'eeg-hardware-sizing-reference/1';

export type ElectrodeOrthonormalFrame = {
  /** Unit vector along peak tangential drift perpendicular to outward normal (+X in local mount frame). */
  tangent: Point;
  /** Right-handed unit binormal n × t (+Y in local mount frame, so det([t, b, n]) = +1). */
  binormal: Point;
  /** Exact unit outward surface normal (+Z in local mount frame). */
  normal: Point;
};

const sub = (a: Point, b: Point): Point => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: Point, b: Point): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: Point): number => Math.hypot(a[0], a[1], a[2]);
const cross = (a: Point, b: Point): Point => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const normalize = (v: Point, fallback: Point): Point => {
  const len = norm(v);
  return len > 1e-9 ? [v[0] / len, v[1] / len, v[2] / len] : fallback;
};

export function hardwareCadFilename(
  sizingMode: ShellSizingMode,
  kind: 'scad' | 'svg' | 'png',
): string {
  if (kind === 'scad') return `eeg-hardware-jig-${sizingMode}.scad`;
  return `eeg-hardware-envelope-${sizingMode}.${kind}`;
}

/**
 * Computes a deterministic right-handed orthonormal basis [tangent, binormal, normal] for an electrode site:
 * - `normal` (+Z) is the exact unit outward cranial normal at M.
 * - `tangent` (+X) aligns with the peak tangential drift direction across the active sizing mode's archetypes
 *   (falling back to the projected anterior/lateral cranial axis when drift is near zero).
 * - `binormal` (+Y) = `normal × tangent`, guaranteeing det([tangent, binormal, normal]) = +1 (zero reflection).
 */
export function electrodeLocalFrame(
  electrode: HardwareElectrodeSpec,
  report: Pick<HardwareSizingReport, 'sizingMode' | 'parameters'>,
): ElectrodeOrthonormalFrame {
  const nUnit = normalize(electrode.normal, ERNIE_CRANIAL_FRAME.ez);
  const { S: pS, M: pM, L: pL, dolichoM: pDol, brachyM: pBra } = electrode.coordsBySizeMm;
  const tierFactor = report.parameters.threeSizeTierFactor;

  const candidates: Point[] =
    report.sizingMode === 'one_size_universal'
      ? [pS, pM, pL, pDol, pBra]
      : [
          pM,
          pDol,
          pBra,
          [
            pM[0] + (pS[0] - pM[0]) * tierFactor,
            pM[1] + (pS[1] - pM[1]) * tierFactor,
            pM[2] + (pS[2] - pM[2]) * tierFactor,
          ],
          [
            pM[0] + (pL[0] - pM[0]) * tierFactor,
            pM[1] + (pL[1] - pM[1]) * tierFactor,
            pM[2] + (pL[2] - pM[2]) * tierFactor,
          ],
        ];

  let bestTangVec: Point = [0, 0, 0];
  let bestTangLen = 0;
  for (const c of candidates) {
    const diff = sub(c, pM);
    const radialProj = dot(diff, nUnit);
    const tangVec: Point = [
      diff[0] - radialProj * nUnit[0],
      diff[1] - radialProj * nUnit[1],
      diff[2] - radialProj * nUnit[2],
    ];
    const len = norm(tangVec);
    if (len > bestTangLen) {
      bestTangLen = len;
      bestTangVec = tangVec;
    }
  }

  let tUnit: Point;
  if (bestTangLen > 1e-6) {
    tUnit = [
      bestTangVec[0] / bestTangLen,
      bestTangVec[1] / bestTangLen,
      bestTangVec[2] / bestTangLen,
    ];
  } else {
    const refAxis =
      Math.abs(dot(ERNIE_CRANIAL_FRAME.ey, nUnit)) < 0.9
        ? ERNIE_CRANIAL_FRAME.ey
        : ERNIE_CRANIAL_FRAME.ex;
    const proj = dot(refAxis, nUnit);
    const ortho: Point = [
      refAxis[0] - proj * nUnit[0],
      refAxis[1] - proj * nUnit[1],
      refAxis[2] - proj * nUnit[2],
    ];
    tUnit = normalize(ortho, [1, 0, 0]);
  }

  // Re-orthogonalize tangent and construct right-handed binormal = normal × tangent (det = +1).
  const tCleanRaw: Point = [
    tUnit[0] - dot(tUnit, nUnit) * nUnit[0],
    tUnit[1] - dot(tUnit, nUnit) * nUnit[1],
    tUnit[2] - dot(tUnit, nUnit) * nUnit[2],
  ];
  const tangent = normalize(tCleanRaw, tUnit);
  const binormal = normalize(cross(nUnit, tangent), [0, 1, 0]);

  return { tangent, binormal, normal: nUnit };
}

function scadCommentText(text: string): string {
  return String(text).replace(/[\r\n]+/g, ' ').trim();
}

function scadString(text: string): string {
  const safe = String(text)
    .replace(/\\/g, '\\\\')
    .replace(/"/g, '\\"')
    .replace(/[\r\n\t]+/g, ' ');
  return `"${safe}"`;
}

const fmtCoord = (p: Point, digits = 3): string =>
  `[${p[0].toFixed(digits)}, ${p[1].toFixed(digits)}, ${p[2].toFixed(digits)}]`;

export const BUILT_IN_HARDWARE_DESIGN_NAMES = new Set([
  '当前电极布局',
  '12导前额+双耳周头戴参考示例',
  '研究草稿布局',
]);

/** The design's name in the files: a record's title without the page's isolates around a plugin's text (`plainText`). */
function localizeHardwareDesignName(designName: string, locale: Locale): string {
  return BUILT_IN_HARDWARE_DESIGN_NAMES.has(designName)
    ? translateText(designName, locale)
    : plainText(designName);
}

/**
 * Generates a self-contained, OpenSCAD Customizer-compatible parametric 3D sensor mounting jig script (.scad).
 * - Preserves full parameter provenance (`parameter_source`, group sources, `changed_values`, all 21 parameters).
 * - Uses exact right-handed orthonormal `multmatrix` transforms (zero Euler gimbal lock).
 * - Renders manifold CSG geometry for `rigid_pod`, `spring_plunger`, and `slotted_rail` mounts.
 * - Marks the translucent 3-axis cranial reference ellipsoid and S-to-L travel spans with `%` so F5 shows them
 *   as fit verification context while F6 CGAL/Manifold STL export outputs only the physical jig bosses.
 */
export function exportHardwareOpenScad(
  report: HardwareSizingReport,
  locale: Locale = 'zh-CN',
): string {
  const record = hardwareParameterRecord(report);
  const changedText = record.changed_values.length ? record.changed_values.join('|') : 'none';
  const defaultShell = 'M';

  const tierRadii = (['S', 'M', 'L'] as const).map((size) => {
    const tier = report.parameters.sizes[size];
    const { breadthMm, lengthMm } = dimensionsFromCircumferenceAndCi(
      tier.circumferenceMm,
      tier.cephalicIndex,
    );
    return {
      size,
      rx: Number((breadthMm / 2).toFixed(3)),
      ry: Number((lengthMm / 2).toFixed(3)),
      rz: Number(tier.vertexHeightMm.toFixed(3)),
    };
  });

  const provenanceNotice =
    record.source === 'user_values'
      ? '// Parameter provenance: all 21 mount-threshold, S/M/L size, and tier-factor parameters are user-supplied values.'
      : '// IMPORTANT: Some or all hardware parameters below use built-in example values with NO published device or population source. Replace with measured hardware tolerances before production tooling.';

  const paramPairs: string[] = [];
  for (const [mount, limits] of Object.entries(record.mount_limits)) {
    for (const [k, v] of Object.entries(limits)) paramPairs.push(`${mount}_${k}=${v}`);
  }
  paramPairs.push(`three_size_tier_factor=${record.three_size_tier_factor}`);
  for (const [size, values] of Object.entries(record.sizes)) {
    for (const [k, v] of Object.entries(values)) paramPairs.push(`${size}_${k}=${v}`);
  }

  const { origin, ex, ey, ez } = ERNIE_CRANIAL_FRAME;
  const localizedDesign = localizeHardwareDesignName(report.designName, locale);

  const electrodeRows = report.electrodes.map((e) => {
    const frame = electrodeLocalFrame(e, report);
    return (
      `  [${e.index}, ${scadString(e.name)}, ${e.region}, ${scadString(e.mountType)}, ` +
      `${fmtCoord(e.coordsBySizeMm.S, 3)}, ${fmtCoord(e.coordsBySizeMm.M, 3)}, ${fmtCoord(e.coordsBySizeMm.L, 3)}, ` +
      `${fmtCoord(frame.tangent, 6)}, ${fmtCoord(frame.binormal, 6)}, ${fmtCoord(frame.normal, 6)}, ` +
      `${e.radialStrokeMm.toFixed(3)}, ${e.tangentialDriftMm.toFixed(3)}]`
    );
  });

  return (
    [
      '// EEG Layout Lab - Parametric Wearable Sensor Mounting Jig (.scad)',
      `// schema=${HARDWARE_SIZING_SCHEMA}`,
      `// design=${scadCommentText(localizedDesign)}; sizing_mode=${report.sizingMode}; electrode_count=${report.electrodeCount}; region_count=${report.regionCount}; unit=mm`,
      `// parameter_source=${record.source}; mount_limits_source=${record.sources.mount_limits}; sizes_source=${record.sources.sizes}; three_size_tier_factor_source=${record.sources.three_size_tier_factor}`,
      `// changed_values=${changedText}`,
      provenanceNotice,
      `// parameters: ${paramPairs.join('; ')}`,
      `// summary: max_radial_stroke_mm=${report.summary.maxRadialStrokeMm.toFixed(3)}; max_tangential_drift_mm=${report.summary.maxTangentialDriftMm.toFixed(3)}; worst_min_spacing_mm=${report.summary.worstMinSpacingMm.toFixed(3)}; rigid_pod=${report.summary.mountCounts.rigid_pod}; spring_plunger=${report.summary.mountCounts.spring_plunger}; slotted_rail=${report.summary.mountCounts.slotted_rail}`,
      '',
      '/* [Jig Configuration] */',
      `// Active shell size coordinates ("S", "M", or "L")`,
      `shell_size = "${defaultShell}"; // ["S", "M", "L"]`,
      '// Sensor plunger / lead guide bore diameter (mm)',
      'plunger_bore_d = 4.2; // [2.0:0.1:12.0]',
      '// Minimum structural wall thickness around bores and slots (mm)',
      'boss_wall_mm = 2.0; // [1.0:0.1:6.0]',
      '// Extra spring preload clearance added to required radial stroke (mm)',
      'extra_preload_mm = 1.5; // [0.0:0.1:8.0]',
      '// Raised 3D channel label extrusion thickness (mm)',
      'label_height_mm = 0.8; // [0.4:0.1:2.0]',
      '// Circular facet resolution',
      '$fn = 36; // [16:4:96]',
      '',
      '/* [Reference Overlays (F5 preview only; excluded from F6 STL)] */',
      'show_reference_head = true;',
      'show_travel_spans = true;',
      'show_labels = true;',
      '',
      '/* [Embedded Cranial Frame & Electrode Geometry] */',
      `CRANIAL_ORIGIN = ${fmtCoord(origin, 4)};`,
      `CRANIAL_EX = ${fmtCoord(ex, 6)};`,
      `CRANIAL_EY = ${fmtCoord(ey, 6)};`,
      `CRANIAL_EZ = ${fmtCoord(ez, 6)};`,
      `SHELL_RADII_S = [${tierRadii[0].rx}, ${tierRadii[0].ry}, ${tierRadii[0].rz}];`,
      `SHELL_RADII_M = [${tierRadii[1].rx}, ${tierRadii[1].ry}, ${tierRadii[1].rz}];`,
      `SHELL_RADII_L = [${tierRadii[2].rx}, ${tierRadii[2].ry}, ${tierRadii[2].rz}];`,
      '',
      '// Each row: [index, name, region, mount_type, pS, pM, pL, tangent_x, binormal_y, normal_z, radial_stroke_mm, tangential_drift_mm]',
      'ELECTRODES = [',
      electrodeRows.join(',\n'),
      '];',
      '',
      'function select_shell_point(e, size) =',
      '  size == "S" ? e[4] : (size == "L" ? e[6] : e[5]);',
      '',
      'function select_shell_radii(size) =',
      '  size == "S" ? SHELL_RADII_S : (size == "L" ? SHELL_RADII_L : SHELL_RADII_M);',
      '',
      'function frame_matrix(t, b, n, p) = [',
      '  [t[0], b[0], n[0], p[0]],',
      '  [t[1], b[1], n[1], p[1]],',
      '  [t[2], b[2], n[2], p[2]],',
      '  [0,    0,    0,    1   ]',
      '];',
      '',
      'module boss_label_tag(label_text, outer_r, z_pos) {',
      '  if (show_labels && len(label_text) > 0) {',
      '    tag_w = max(4.4, len(label_text) * 2.2 + 1.2);',
      '    translate([0, 0, z_pos]) {',
      '      hull() {',
      '        cylinder(h = 1.0, r = outer_r + 0.4);',
      '        translate([-tag_w / 2, outer_r + 0.4, 0])',
      '          cube([tag_w, 3.6, 1.0]);',
      '      }',
      '      translate([0, outer_r + 0.6, 0.95])',
      '        linear_extrude(height = label_height_mm + 0.05)',
      '          text(label_text, size = 2.6, halign = "center", valign = "bottom", font = "Liberation Sans:style=Bold");',
      '    }',
      '  }',
      '}',
      '',
      'module rigid_pod_boss(stroke_mm, label_text) {',
      '  outer_d = plunger_bore_d + 2 * boss_wall_mm;',
      '  height_mm = max(6.0, stroke_mm + extra_preload_mm + 3.0);',
      '  difference() {',
      '    union() {',
      '      cylinder(h = height_mm, d = outer_d);',
      '      cylinder(h = 1.6, d = outer_d + 1.6);',
      '      boss_label_tag(label_text, outer_d / 2, 0);',
      '    }',
      '    translate([0, 0, -0.05])',
      '      cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
      '  }',
      '}',
      '',
      'module spring_plunger_boss(stroke_mm, label_text) {',
      '  outer_d = plunger_bore_d + 2 * boss_wall_mm + 1.2;',
      '  spring_pocket_d = plunger_bore_d + 1.2;',
      '  height_mm = max(10.0, stroke_mm + extra_preload_mm + 5.0);',
      '  guide_floor_mm = 2.6;',
      '  difference() {',
      '    union() {',
      '      cylinder(h = height_mm, d = outer_d);',
      '      cylinder(h = 2.0, d = outer_d + 2.0);',
      '      translate([0, 0, height_mm - 1.8])',
      '        cylinder(h = 1.8, d = outer_d + 1.0);',
      '      boss_label_tag(label_text, outer_d / 2, 0);',
      '    }',
      '    translate([0, 0, -0.05])',
      '      cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
      '    translate([0, 0, guide_floor_mm])',
      '      cylinder(h = height_mm - guide_floor_mm + 0.05, d = spring_pocket_d);',
      '  }',
      '}',
      '',
      'module slotted_rail_boss(stroke_mm, drift_mm, label_text) {',
      '  slot_half = max(2.0, drift_mm);',
      '  outer_d = plunger_bore_d + 2 * boss_wall_mm + 1.2;',
      '  height_mm = max(10.0, stroke_mm + extra_preload_mm + 5.0);',
      '  difference() {',
      '    union() {',
      '      hull() {',
      '        translate([-slot_half, 0, 0]) cylinder(h = height_mm, d = outer_d);',
      '        translate([ slot_half, 0, 0]) cylinder(h = height_mm, d = outer_d);',
      '      }',
      '      hull() {',
      '        translate([-slot_half, 0, 0]) cylinder(h = 2.0, d = outer_d + 2.0);',
      '        translate([ slot_half, 0, 0]) cylinder(h = 2.0, d = outer_d + 2.0);',
      '      }',
      '      boss_label_tag(label_text, outer_d / 2, 0);',
      '    }',
      '    hull() {',
      '      translate([-slot_half, 0, -0.05]) cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
      '      translate([ slot_half, 0, -0.05]) cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
      '    }',
      '  }',
      '}',
      '',
      'module reference_cranial_ellipsoid(size) {',
      '  radii = select_shell_radii(size);',
      '  %color([0.35, 0.58, 0.92, 0.18])',
      '    multmatrix(frame_matrix(CRANIAL_EX, CRANIAL_EY, CRANIAL_EZ, CRANIAL_ORIGIN))',
      '      scale([radii[0] / 50, radii[1] / 50, radii[2] / 50])',
      '        sphere(r = 50);',
      '}',
      '',
      'module reference_travel_span(p_s, p_l) {',
      '  %color([0.96, 0.62, 0.04, 0.55])',
      '    hull() {',
      '      translate(p_s) sphere(d = 1.6);',
      '      translate(p_l) sphere(d = 1.6);',
      '    }',
      '}',
      '',
      'module wearable_sensor_jig() {',
      '  if (show_reference_head) {',
      '    reference_cranial_ellipsoid(shell_size);',
      '  }',
      '  for (e = ELECTRODES) {',
      '    mount_kind = e[3];',
      '    pos = select_shell_point(e, shell_size);',
      '    if (show_travel_spans) {',
      '      reference_travel_span(e[4], e[6]);',
      '    }',
      '    multmatrix(frame_matrix(e[7], e[8], e[9], pos)) {',
      '      if (mount_kind == "rigid_pod") {',
      '        color([0.09, 0.50, 0.24]) rigid_pod_boss(e[10], e[1]);',
      '      } else if (mount_kind == "spring_plunger") {',
      '        color([0.15, 0.39, 0.92]) spring_plunger_boss(e[10], e[1]);',
      '      } else {',
      '        color([0.85, 0.47, 0.02]) slotted_rail_boss(e[10], e[11], e[1]);',
      '      }',
      '    }',
      '  }',
      '}',
      '',
      'wearable_sensor_jig();',
    ].join('\n') + '\n'
  );
}

const FIGURE_INK = {
  primary: '#0b0b0b',
  secondary: '#52514e',
  muted: '#6f6e69',
  axis: '#cbd5e1',
  surface: '#ffffff',
  contourS: '#64748b',
  contourM: '#2563eb',
  contourL: '#0d9488',
  span: '#f59e0b',
  normal: '#2563eb',
  rigid: '#15803d',
  spring: '#2563eb',
  slotted: '#d97706',
} as const;

const fixed = (value: number) => Number(value.toFixed(2));

function mountMarkerSvg(kind: PodMountType, x: number, y: number, size = 10): string {
  const s = size / 2;
  if (kind === 'rigid_pod') {
    return `<circle cx="${fixed(x)}" cy="${fixed(y)}" r="${fixed(s)}" fill="${FIGURE_INK.rigid}" stroke="${FIGURE_INK.surface}" stroke-width="1.4"/>`;
  }
  if (kind === 'spring_plunger') {
    const half = s * 0.92;
    return `<rect x="${fixed(x - half)}" y="${fixed(y - half)}" width="${fixed(half * 2)}" height="${fixed(half * 2)}" rx="1.6" fill="${FIGURE_INK.spring}" stroke="${FIGURE_INK.surface}" stroke-width="1.4"/>`;
  }
  const d = s * 1.28;
  return `<polygon points="${fixed(x)},${fixed(y - d)} ${fixed(x + d)},${fixed(y)} ${fixed(x)},${fixed(y + d)} ${fixed(x - d)},${fixed(y)}" fill="${FIGURE_INK.slotted}" stroke="${FIGURE_INK.surface}" stroke-width="1.4"/>`;
}

type Box2D = { x0: number; y0: number; x1: number; y1: number };

function boxesOverlap(a: Box2D, b: Box2D): boolean {
  return a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;
}

/**
 * Builds a standalone publication-grade S/M/L top-view dispersion and outward plunger normal SVG figure
 * (pure hex palette, `#ffffff` background, zero CSS variables, compatible with `svgToPng(svg, 3)`).
 */
export function hardwareSizingFigureSvg(
  report: HardwareSizingReport,
  locale: Locale,
  options: { showLabels?: boolean } = {},
): string {
  const tr = (text: string) => translateText(text, locale);
  const showLabels = options.showLabels ?? true;
  const WIDTH = 680;

  const heading = tr('S / M / L 传感器散布包络与顶针法向俯视图');
  const modeLabel = tr(
    report.sizingMode === 'three_size_sml' ? 'S / M / L 三尺码分档壳体' : '单均码通用可调壳体',
  );
  const countText =
    locale === 'en'
      ? `${report.electrodeCount} ch · ${report.regionCount} ${report.regionCount === 1 ? 'region' : 'regions'}`
      : `${report.electrodeCount} 通道 · ${report.regionCount} 区`;
  const sourceLabel = `${tr('参数来源：')}${tr(HARDWARE_PARAMETER_SOURCE_LABEL[report.parameterSource])}`;
  const toleranceText = [
    `${tr('最大法向弹簧行程')} ${report.summary.maxRadialStrokeMm.toFixed(2)} mm`,
    `${tr('最大切向弧面漂移')} ${report.summary.maxTangentialDriftMm.toFixed(2)} mm`,
    `${tr('全尺码最小电极间距')} ${report.summary.worstMinSpacingMm.toFixed(2)} mm`,
  ].join(' · ');

  const designLabel = localizeHardwareDesignName(report.designName, locale);
  const subtitleLines = [
    ...wrap(`${designLabel} · ${modeLabel} · ${countText}`, 12, WIDTH - 64),
    ...wrap(`${sourceLabel} · ${toleranceText}`, 11.5, WIDTH - 64),
  ];

  // Compute exact millimeter semi-axes for S, M, L contours from active report parameters.
  const contours = (['S', 'M', 'L'] as const).map((size) => {
    const tier = report.parameters.sizes[size];
    const { breadthMm, lengthMm } = dimensionsFromCircumferenceAndCi(
      tier.circumferenceMm,
      tier.cephalicIndex,
    );
    return {
      size,
      rxMm: breadthMm / 2,
      ryMm: lengthMm / 2,
      stroke:
        size === 'S'
          ? FIGURE_INK.contourS
          : size === 'M'
            ? FIGURE_INK.contourM
            : FIGURE_INK.contourL,
      width: size === 'M' ? 1.8 : 1.3,
      opacity: size === 'M' ? 0.78 : 0.55,
      dash: size === 'S' ? '4 3' : size === 'L' ? '6 3' : undefined,
    };
  });

  const { origin, ex, ey } = ERNIE_CRANIAL_FRAME;
  const projectMm = (p: Point): [number, number] => {
    const rel = sub(p, origin);
    return [dot(rel, ex), dot(rel, ey)];
  };
  const projectVecMm = (v: Point): [number, number] => [dot(v, ex), dot(v, ey)];

  const NORMAL_ARROW_MM = 11;
  let maxAbsXmm = Math.max(...contours.map((c) => c.rxMm * 1.12));
  let maxAbsYmm = Math.max(...contours.map((c) => c.ryMm * 1.14));

  const projectedElectrodes = report.electrodes.map((e) => {
    const s2 = projectMm(e.coordsBySizeMm.S);
    const m2 = projectMm(e.coordsBySizeMm.M);
    const l2 = projectMm(e.coordsBySizeMm.L);
    const n2 = projectVecMm(e.normal);
    const tip2: [number, number] = [
      m2[0] + n2[0] * NORMAL_ARROW_MM,
      m2[1] + n2[1] * NORMAL_ARROW_MM,
    ];
    for (const [x, y] of [s2, m2, l2, tip2]) {
      maxAbsXmm = Math.max(maxAbsXmm, Math.abs(x) + 8);
      maxAbsYmm = Math.max(maxAbsYmm, Math.abs(y) + 8);
    }
    return { spec: e, s2, m2, l2, tip2 };
  });

  const PLOT_RADIUS_PX = 216;
  const mmToPx = Math.min(2.05, PLOT_RADIUS_PX / Math.max(115, maxAbsXmm, maxAbsYmm));
  const cx = WIDTH / 2;
  const headerBottom = 46 + subtitleLines.length * 16;
  const cy = headerBottom + 240;
  const toSvg = (xyMm: [number, number]): [number, number] => [
    cx + xyMm[0] * mmToPx,
    cy - xyMm[1] * mmToPx,
  ];

  const mContour = contours[1];
  const lContour = contours[2];
  const mRxPx = mContour.rxMm * mmToPx;
  const mRyPx = mContour.ryMm * mmToPx;
  const lRxPx = lContour.rxMm * mmToPx;
  const lRyPx = lContour.ryMm * mmToPx;

  // Anatomical reference cues (crosshairs, Nz nose apex on outer L/M frame, LPA & RPA ears, 50 mm scale bar).
  const noseBaseY = cy - lRyPx * 0.995;
  const noseTipY = cy - lRyPx * 1.095;
  const noseHalfW = mRxPx * 0.11;
  const scaleBarPx = 50 * mmToPx;
  const scaleX1 = WIDTH - 42;
  const scaleX0 = scaleX1 - scaleBarPx;
  const scaleY = cy + PLOT_RADIUS_PX + 8;

  const anatomyNodes: string[] = [
    `<line x1="${fixed(cx - lRxPx - 14)}" y1="${fixed(cy)}" x2="${fixed(cx + lRxPx + 14)}" y2="${fixed(cy)}" stroke="${FIGURE_INK.axis}" stroke-width="1" stroke-dasharray="3 3"/>`,
    `<line x1="${fixed(cx)}" y1="${fixed(cy - lRyPx - 14)}" x2="${fixed(cx)}" y2="${fixed(cy + lRyPx + 14)}" stroke="${FIGURE_INK.axis}" stroke-width="1" stroke-dasharray="3 3"/>`,
    `<path d="M ${fixed(cx - noseHalfW)} ${fixed(noseBaseY)} L ${fixed(cx)} ${fixed(noseTipY)} L ${fixed(cx + noseHalfW)} ${fixed(noseBaseY)}" fill="none" stroke="${FIGURE_INK.secondary}" stroke-width="1.5" stroke-linejoin="round"/>`,
    `<text x="${fixed(cx)}" y="${fixed(noseTipY - 6)}" text-anchor="middle" font-size="10.5" font-weight="600" fill="${FIGURE_INK.secondary}">Nz</text>`,
    ...([-1, 1] as const).map((side) => {
      const earX = cx + side * lRxPx;
      const earLabelX = cx + side * (lRxPx + 22);
      const tag = side < 0 ? 'LPA' : 'RPA';
      return (
        `<path d="M ${fixed(earX)} ${fixed(cy - mRyPx * 0.13)} q ${fixed(side * 9)} 3 ${fixed(side * 9)} ${fixed(mRyPx * 0.13)} t ${fixed(-side * 9)} ${fixed(mRyPx * 0.13)}" fill="none" stroke="${FIGURE_INK.secondary}" stroke-width="1.4"/>` +
        `<text x="${fixed(earLabelX)}" y="${fixed(cy + 3.5)}" text-anchor="middle" font-size="10" font-weight="600" fill="${FIGURE_INK.secondary}">${tag}</text>`
      );
    }),
    ...contours.map(
      (c) =>
        `<ellipse cx="${fixed(cx)}" cy="${fixed(cy)}" rx="${fixed(c.rxMm * mmToPx)}" ry="${fixed(c.ryMm * mmToPx)}" fill="none" stroke="${c.stroke}" stroke-opacity="${c.opacity}" stroke-width="${c.width}"${c.dash ? ` stroke-dasharray="${c.dash}"` : ''}/>`,
    ),
    `<g><line x1="${fixed(scaleX0)}" y1="${fixed(scaleY)}" x2="${fixed(scaleX1)}" y2="${fixed(scaleY)}" stroke="${FIGURE_INK.secondary}" stroke-width="1.5"/><line x1="${fixed(scaleX0)}" y1="${fixed(scaleY - 3.5)}" x2="${fixed(scaleX0)}" y2="${fixed(scaleY + 3.5)}" stroke="${FIGURE_INK.secondary}" stroke-width="1.3"/><line x1="${fixed(scaleX1)}" y1="${fixed(scaleY - 3.5)}" x2="${fixed(scaleX1)}" y2="${fixed(scaleY + 3.5)}" stroke="${FIGURE_INK.secondary}" stroke-width="1.3"/><text x="${fixed((scaleX0 + scaleX1) / 2)}" y="${fixed(scaleY - 5)}" text-anchor="middle" font-size="9.5" fill="${FIGURE_INK.secondary}">50 mm</text></g>`,
  ];

  // Reserve marker bounding boxes first so channel labels never collide with any electrode marker.
  const occupiedBoxes: Box2D[] = projectedElectrodes.map(({ m2 }) => {
    const [mx, my] = toSvg(m2);
    return { x0: mx - 6.5, y0: my - 6.5, x1: mx + 6.5, y1: my + 6.5 };
  });
  const omittedLabels: string[] = [];

  const electrodeNodes = projectedElectrodes.map(({ spec, s2, m2, l2, tip2 }) => {
    const [sx, sy] = toSvg(s2);
    const [mx, my] = toSvg(m2);
    const [lx, ly] = toSvg(l2);
    const [nx, ny] = toSvg(tip2);

    const nameText = String(spec.name);
    let labelSvg = '';
    if (showLabels && nameText.length > 0) {
      const labelWidth = Math.max(14, advance(nameText) * 8.8);
      const labelHeight = 9.5;
      const candidateOffsets: Array<{ dx: number; dy: number; anchor: 'middle' | 'start' | 'end' }> = [
        { dx: 0, dy: 14, anchor: 'middle' },
        { dx: 0, dy: -9, anchor: 'middle' },
        { dx: 9, dy: 3, anchor: 'start' },
        { dx: -9, dy: 3, anchor: 'end' },
      ];

      for (const cand of candidateOffsets) {
        const tx = mx + cand.dx;
        const ty = my + cand.dy;
        const box: Box2D =
          cand.anchor === 'middle'
            ? { x0: tx - labelWidth / 2, y0: ty - labelHeight, x1: tx + labelWidth / 2, y1: ty + 1.5 }
            : cand.anchor === 'start'
              ? { x0: tx, y0: ty - labelHeight, x1: tx + labelWidth, y1: ty + 1.5 }
              : { x0: tx - labelWidth, y0: ty - labelHeight, x1: tx, y1: ty + 1.5 };
        if (!occupiedBoxes.some((other) => boxesOverlap(box, other))) {
          occupiedBoxes.push(box);
          labelSvg = `<text x="${fixed(tx)}" y="${fixed(ty)}" text-anchor="${cand.anchor}" font-size="8.8" fill="${FIGURE_INK.secondary}">${escape(nameText)}</text>`;
          break;
        }
      }
      if (!labelSvg) {
        omittedLabels.push(nameText);
      }
    }

    const mountShort =
      spec.mountType === 'rigid_pod'
        ? tr('刚性壳体直装')
        : spec.mountType === 'spring_plunger'
          ? tr('弹性顶针/硅胶悬臂')
          : tr('分档滑槽/可调悬臂');
    const tooltip = `${nameText}: M(${spec.coordsBySizeMm.M.map((v) => v.toFixed(1)).join(', ')}) mm · ${tr('行程')} ${spec.radialStrokeMm.toFixed(2)} mm · ${tr('漂移')} ${spec.tangentialDriftMm.toFixed(2)} mm · ${mountShort}`;

    return (
      `<g><title>${escape(tooltip)}</title>` +
      `<line x1="${fixed(sx)}" y1="${fixed(sy)}" x2="${fixed(lx)}" y2="${fixed(ly)}" stroke="${FIGURE_INK.span}" stroke-width="2.2" stroke-linecap="round"/>` +
      `<circle cx="${fixed(sx)}" cy="${fixed(sy)}" r="1.7" fill="${FIGURE_INK.contourS}"/>` +
      `<circle cx="${fixed(lx)}" cy="${fixed(ly)}" r="1.7" fill="${FIGURE_INK.contourL}"/>` +
      `<line x1="${fixed(mx)}" y1="${fixed(my)}" x2="${fixed(nx)}" y2="${fixed(ny)}" stroke="${FIGURE_INK.normal}" stroke-opacity="0.55" stroke-width="1.3" stroke-linecap="round"/>` +
      mountMarkerSvg(spec.mountType, mx, my, 10) +
      labelSvg +
      `</g>`
    );
  });

  // Two-row structured legend: Row 1 = contours & vectors, Row 2 = mount architecture markers + counts.
  type LegendEntry = { label: string; draw: (x: number, y: number) => string };
  const contourLegend: LegendEntry[] = [
    {
      label: tr('S 小码轮廓'),
      draw: (x, y) =>
        `<line x1="${x}" y1="${y - 3.5}" x2="${x + 16}" y2="${y - 3.5}" stroke="${FIGURE_INK.contourS}" stroke-width="1.5" stroke-dasharray="4 3"/>`,
    },
    {
      label: tr('M 中码基准轮廓与外法向轴'),
      draw: (x, y) =>
        `<line x1="${x}" y1="${y - 3.5}" x2="${x + 16}" y2="${y - 3.5}" stroke="${FIGURE_INK.contourM}" stroke-width="1.8"/>`,
    },
    {
      label: tr('L 大码轮廓'),
      draw: (x, y) =>
        `<line x1="${x}" y1="${y - 3.5}" x2="${x + 16}" y2="${y - 3.5}" stroke="${FIGURE_INK.contourL}" stroke-width="1.5" stroke-dasharray="6 3"/>`,
    },
    {
      label: tr('S–L 尺码跨度连线'),
      draw: (x, y) =>
        `<line x1="${x}" y1="${y - 3.5}" x2="${x + 16}" y2="${y - 3.5}" stroke="${FIGURE_INK.span}" stroke-width="2.4" stroke-linecap="round"/>`,
    },
  ];

  const mountLegend: LegendEntry[] = [
    {
      label: `${tr('刚性壳体直装')} (${report.summary.mountCounts.rigid_pod})`,
      draw: (x, y) => mountMarkerSvg('rigid_pod', x + 7, y - 3.5, 9.5),
    },
    {
      label: `${tr('弹性顶针/硅胶悬臂')} (${report.summary.mountCounts.spring_plunger})`,
      draw: (x, y) => mountMarkerSvg('spring_plunger', x + 7, y - 3.5, 9.5),
    },
    {
      label: `${tr('分档滑槽/可调悬臂')} (${report.summary.mountCounts.slotted_rail})`,
      draw: (x, y) => mountMarkerSvg('slotted_rail', x + 7, y - 3.5, 9.5),
    },
  ];

  const legendNodes: string[] = [];
  let ly = cy + PLOT_RADIUS_PX + 34;
  for (const row of [contourLegend, mountLegend]) {
    let lx = 32;
    for (const item of row) {
      const itemW = 22 + advance(item.label) * 10.8 + 14;
      if (lx > 32 && lx + itemW > WIDTH - 24) {
        lx = 32;
        ly += 19;
      }
      legendNodes.push(
        `<g>${item.draw(lx, ly)}<text x="${lx + 21}" y="${ly}" font-size="10.8" fill="${FIGURE_INK.primary}">${escape(item.label)}</text></g>`,
      );
      lx += itemW;
    }
    ly += 20;
  }

  const { S: tS, M: tM, L: tL } = report.parameters.sizes;
  const sizeSpecLine =
    `S (P${formatPercentileTag(tS.percentile)}, ${formatCircumferenceCm(tS.circumferenceMm)} cm, CI ${tS.cephalicIndex.toFixed(1)}) · ` +
    `M (P${formatPercentileTag(tM.percentile)}, ${formatCircumferenceCm(tM.circumferenceMm)} cm, CI ${tM.cephalicIndex.toFixed(1)}) · ` +
    `L (P${formatPercentileTag(tL.percentile)}, ${formatCircumferenceCm(tL.circumferenceMm)} cm, CI ${tL.cephalicIndex.toFixed(1)})`;

  const captionLines = [
    ...wrap(tr('俯视解剖平面（鼻尖 Nz 朝上，左耳 LPA 居左，右耳 RPA 居右；单位 mm）。'), 10, WIDTH - 64),
    ...wrap(tr('标记形状与颜色区分推荐安装结构；线段连接各通道 S 至 L 尺码坐标并绘出 M 中码外法向顶针轴。'), 10, WIDTH - 64),
    ...(omittedLabels.length > 0
      ? wrap(
          tr(`为避免重叠已省略局部拥挤标签（${omittedLabels.length}）：${omittedLabels.join(', ')}。`),
          10,
          WIDTH - 64,
        )
      : []),
    ...wrap(sizeSpecLine, 10, WIDTH - 64),
  ];

  const captionY = ly + 6;
  const height = captionY + captionLines.length * 14 + 16;

  return (
    [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${height}" viewBox="0 0 ${WIDTH} ${height}" font-family="Helvetica, Arial, 'PingFang SC', 'Noto Sans CJK SC', sans-serif">`,
      `<title>${escape(heading)}</title>`,
      `<rect width="${WIDTH}" height="${height}" fill="${FIGURE_INK.surface}"/>`,
      `<text x="32" y="34" font-size="16" font-weight="600" fill="${FIGURE_INK.primary}">${escape(heading)}</text>`,
      ...subtitleLines.map(
        (line, idx) =>
          `<text x="32" y="${54 + idx * 16}" font-size="${idx === 0 ? '12' : '11.2'}" fill="${FIGURE_INK.secondary}">${escape(line)}</text>`,
      ),
      ...anatomyNodes,
      ...electrodeNodes,
      ...legendNodes,
      ...captionLines.map(
        (line, idx) =>
          `<text x="32" y="${captionY + idx * 14}" font-size="10" fill="${FIGURE_INK.muted}">${escape(line)}</text>`,
      ),
      '</svg>',
    ].join('\n') + '\n'
  );
}
