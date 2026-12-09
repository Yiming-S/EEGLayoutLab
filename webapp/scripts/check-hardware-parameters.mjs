// Hardware parameters of the sizing panel (plan 0005 slice 10, decision K9): the mount limits, the S/M/L sizes with
// their percentile tags and the three-size tier factor are parameters whose defaults are example values with no
// published source. At the defaults every result, label and export reads as before the slice. The mount limits, the
// sizes and the tier factor are marked one by one, so a partial edit leaves the rest labelled as example values.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };
import { translateText } from '../lib/i18n/core.ts';
import {
  electrodeLocalFrame,
  exportHardwareOpenScad,
  hardwareCadFilename,
  hardwareSizingFigureSvg,
} from '../lib/hardware-cad-exports.ts';
import {
  DEFAULT_HARDWARE_PARAMETERS,
  HARDWARE_PARAMETER_FIELDS,
  HARDWARE_SIZE_ARCHETYPES,
  analyzeHardwareSizing,
  classifyPodMount,
  exportHardwareCadCsv,
  exportHardwareCadJson,
  hardwareArchetypes,
  hardwareParameterDrafts,
  hardwareParameterSource,
  parseHardwareParameterDrafts,
  podMountLabel,
  sizeOutlineScale,
  validateHardwareParameters,
  withHardwareParameter,
} from '../lib/hardware-sizing.ts';
import * as before from './helpers/hardware-sizing-before-slice10.mjs';

const root = path.resolve(import.meta.dirname, '..');
const modules = new Map();
function loadUI(file) {
  let target = path.resolve(root, file);
  if (!fs.existsSync(target)) target = ['.tsx', '.ts', '.json'].map((e) => target + e).find((p) => fs.existsSync(p));
  if (!target) throw new Error('Fixture module not found: ' + file);
  if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
  if (modules.has(target)) return modules.get(target).exports;
  const unit = new Module(target);
  modules.set(target, unit);
  unit.filename = target;
  unit.paths = Module._nodeModulePaths(path.dirname(target));
  const require = createRequire(target);
  unit.require = (specifier) => {
    if (specifier.startsWith('@/')) return loadUI(specifier.slice(2));
    if (specifier.startsWith('.')) return loadUI(path.relative(root, path.resolve(path.dirname(target), specifier)));
    return require(specifier);
  };
  unit._compile(ts.transpileModule(fs.readFileSync(target, 'utf8'), { compilerOptions: {
    jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true,
  }, fileName: target }).outputText, target);
  return unit.exports;
}
const { LanguageProvider } = loadUI('components/language-provider.tsx');
const render = (component, props, locale) => renderToStaticMarkup(
  React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)),
);
const visibleText = (html) => html
  .replace(/<(script|style|pre|code|textarea)\b[^>]*>[\s\S]*?<\/\1>/g, '')
  .replace(/<[^>]+>/g, '')
  .replaceAll('&gt;', '>').replaceAll('&lt;', '<').replaceAll('&quot;', '"').replaceAll('&#x27;', "'").replaceAll('&amp;', '&');
const HAN = /[㐀-鿿]/;

/** The next double above x (x > 0). */
function nextUp(x) {
  const view = new DataView(new ArrayBuffer(8));
  view.setFloat64(0, x);
  view.setBigUint64(0, view.getBigUint64(0) + 1n);
  return view.getFloat64(0);
}

const golden = mapping.golden.standard64;
const LAYOUTS = [
  {
    name: 'ear-8',
    xyz: [[-74.5, 42.8, 6.8], [-77.2, 10.5, -1.9], [-78.2, -18.2, -7.5], [-71.1, -46.5, -9.9],
      [79.7, 43.6, -1.0], [80.4, 9.9, -9.2], [81.2, -19.6, -15.4], [68.4, -46.3, -15.8]],
    regions: [0, 0, 0, 0, 1, 1, 1, 1],
  },
  {
    name: 'wearable-12',
    xyz: [[-49.8, 96.9, 20.8], [-25.5, 111.1, 26.3], [3.3, 116.0, 31.3], [32.6, 112.6, 23.6], [56.6, 97.5, 14.8],
      [5.4, 71.6, 86.7], [-74.5, 42.8, 6.8], [-77.2, 10.5, -1.9], [-78.2, -18.2, -7.5], [79.7, 43.6, -1.0],
      [80.4, 9.9, -9.2], [81.2, -19.6, -15.4]],
    regions: [0, 0, 0, 0, 0, 0, 1, 1, 1, 2, 2, 2],
  },
  {
    name: 'standard64',
    xyz: golden.xyz_mm,
    regions: golden.xyz_mm.map((p) => (p[0] < 0 ? 0 : 1) + (p[1] < 0 ? 2 : 0)),
    names: golden.names,
  },
];
const MODES = ['three_size_sml', 'one_size_universal'];
const withoutParameters = (report) => {
  const rest = { ...report };
  for (const key of ['parameters', 'parameterSource', 'parameterSources', 'archetypes']) delete rest[key];
  return rest;
};
const edit = (changes, base = DEFAULT_HARDWARE_PARAMETERS) =>
  Object.entries(changes).reduce((p, [id, value]) => withHardwareParameter(p, id, value), base);

void test('a mount is chosen inclusively at each default limit and moves to the next one just past it', () => {
  assert.equal(classifyPodMount(0, 0), 'rigid_pod');
  assert.equal(classifyPodMount(3.5, 2.5), 'rigid_pod');
  assert.equal(classifyPodMount(nextUp(3.5), 2.5), 'spring_plunger');
  assert.equal(classifyPodMount(3.5 + 1e-9, 2.5), 'spring_plunger');
  assert.equal(classifyPodMount(3.5, nextUp(2.5)), 'spring_plunger', 'drift alone past the rigid limit');
  assert.equal(classifyPodMount(0, nextUp(2.5)), 'spring_plunger');
  assert.equal(classifyPodMount(nextUp(3.5), 0), 'spring_plunger');
  assert.equal(classifyPodMount(9, 6.5), 'spring_plunger');
  assert.equal(classifyPodMount(nextUp(9), 6.5), 'slotted_rail');
  assert.equal(classifyPodMount(9, nextUp(6.5)), 'slotted_rail', 'drift alone past the spring limit');
  assert.equal(classifyPodMount(0, nextUp(6.5)), 'slotted_rail');
  assert.equal(classifyPodMount(nextUp(9), 0), 'slotted_rail');
  assert.equal(classifyPodMount(3.5, 2.5, DEFAULT_HARDWARE_PARAMETERS), 'rigid_pod');
  // The pre-slice rule gives the same mount on and around every boundary.
  for (const stroke of [0, 3.5, nextUp(3.5), 9, nextUp(9), 20]) {
    for (const drift of [0, 2.5, nextUp(2.5), 6.5, nextUp(6.5), 20]) {
      assert.equal(classifyPodMount(stroke, drift), before.classifyPodMount(stroke, drift), `${stroke}, ${drift}`);
    }
  }
});

void test('custom mount limits move the boundaries and the labels state them', () => {
  const limits = edit({ 'rigidPod.strokeMm': 1.25, 'rigidPod.driftMm': 1, 'springPlunger.strokeMm': 4, 'springPlunger.driftMm': 3 });
  assert.equal(classifyPodMount(1.25, 1, limits), 'rigid_pod');
  assert.equal(classifyPodMount(nextUp(1.25), 1, limits), 'spring_plunger');
  assert.equal(classifyPodMount(1.25, nextUp(1), limits), 'spring_plunger');
  assert.equal(classifyPodMount(3.5, 2.5, limits), 'spring_plunger');
  assert.equal(classifyPodMount(4, 3, limits), 'spring_plunger');
  assert.equal(classifyPodMount(nextUp(4), 3, limits), 'slotted_rail');
  assert.equal(classifyPodMount(4, nextUp(3), limits), 'slotted_rail');
  assert.equal(classifyPodMount(9, 6.5, limits), 'slotted_rail');
  assert.equal(podMountLabel('rigid_pod', limits), '刚性壳体直装（行程≤1.25 mm且漂移≤1 mm）');
  assert.equal(podMountLabel('spring_plunger', limits), '弹性顶针/硅胶悬臂（行程≤4 mm且漂移≤3 mm）');
  assert.equal(podMountLabel('slotted_rail', limits), '分档滑槽/可调悬臂（行程>4 mm或漂移>3 mm）');
  assert.equal(translateText(podMountLabel('rigid_pod', limits), 'en'), 'Rigid Shell Pod (stroke ≤1.25 mm, drift ≤1 mm)');
  assert.equal(translateText(podMountLabel('slotted_rail', limits), 'en'), 'Slotted Detent Rail (stroke >4 mm or drift >3 mm)');
  // Rigid limits equal to the spring limits leave no spring plunger.
  const equal = edit({ 'rigidPod.strokeMm': 5, 'rigidPod.driftMm': 4, 'springPlunger.strokeMm': 5, 'springPlunger.driftMm': 4 });
  assert.deepEqual(validateHardwareParameters(equal), []);
  assert.equal(classifyPodMount(5, 4, equal), 'rigid_pod');
  assert.equal(classifyPodMount(nextUp(5), 4, equal), 'slotted_rail');
});

void test('at the example defaults every report and export equals the code before the slice', () => {
  assert.deepEqual(HARDWARE_SIZE_ARCHETYPES, before.HARDWARE_SIZE_ARCHETYPES);
  assert.deepEqual(hardwareArchetypes(), before.HARDWARE_SIZE_ARCHETYPES);
  for (const layout of LAYOUTS) {
    for (const sizingMode of MODES) {
      const options = { designName: layout.name, sizingMode, electrodeNames: layout.names };
      const was = before.analyzeHardwareSizing(layout.xyz, layout.regions, options);
      const now = analyzeHardwareSizing(layout.xyz, layout.regions, options);
      const label = `${layout.name} ${sizingMode}`;
      assert.deepEqual(withoutParameters(now), was, label);
      assert.deepEqual(analyzeHardwareSizing(layout.xyz, layout.regions, { ...options, parameters: DEFAULT_HARDWARE_PARAMETERS }), now, label);
      assert.equal(now.parameterSource, 'example_values_no_published_source');
      assert.deepEqual(Object.values(now.parameterSources), Array(3).fill('example_values_no_published_source'));
      assert.deepEqual(now.parameters, DEFAULT_HARDWARE_PARAMETERS);
      assert.deepEqual(now.archetypes, before.HARDWARE_SIZE_ARCHETYPES);

      const [comment, ...rows] = exportHardwareCadCsv(now).split('\n');
      const [wasComment, ...wasRows] = before.exportHardwareCadCsv(was).split('\n');
      assert.deepEqual(rows, wasRows, label);
      assert.ok(comment.startsWith(wasComment + '; '), label);
      const { parameters, ...json } = JSON.parse(exportHardwareCadJson(now));
      assert.deepEqual(json, JSON.parse(before.exportHardwareCadJson(was)), label);
      assert.equal(parameters.source, 'example_values_no_published_source');
      assert.deepEqual(parameters.changed_values, []);
    }
  }
  // The 8- and 64-electrode layouts reach different mounts, so the comparison covers more than one class.
  const ear = analyzeHardwareSizing(LAYOUTS[0].xyz, LAYOUTS[0].regions, { sizingMode: 'one_size_universal' });
  const cap = analyzeHardwareSizing(LAYOUTS[2].xyz, LAYOUTS[2].regions, { sizingMode: 'one_size_universal' });
  assert.ok(cap.summary.mountCounts.spring_plunger > 0 && cap.summary.mountCounts.slotted_rail > 0, JSON.stringify(cap.summary.mountCounts));
  assert.equal(ear.electrodeCount, 8);
});

void test('labels read word for word as before at the defaults', () => {
  assert.deepEqual(HARDWARE_SIZE_ARCHETYPES.map((a) => a.label), [
    'S 小码（P10 · 头围 54.0 cm）',
    'M 中码（P50 · 头围 57.2 cm）',
    'L 大码（P90 · 头围 60.5 cm）',
    '长头型极值（头围 57.2 cm · CI 72.8）',
    '圆阔头型极值（头围 57.2 cm · CI 84.0）',
  ]);
  assert.deepEqual(HARDWARE_SIZE_ARCHETYPES.map((a) => a.id), ['size_S_p10', 'size_M_p50', 'size_L_p90', 'shape_M_dolicho', 'shape_M_brachy']);
  const labels = {
    rigid_pod: '刚性壳体直装（行程≤3.5 mm且漂移≤2.5 mm）',
    spring_plunger: '弹性顶针/硅胶悬臂（行程≤9 mm且漂移≤6.5 mm）',
    slotted_rail: '分档滑槽/可调悬臂（行程>9 mm或漂移>6.5 mm）',
  };
  const english = {
    rigid_pod: 'Rigid Shell Pod (stroke ≤3.5 mm, drift ≤2.5 mm)',
    spring_plunger: 'Spring Plunger / Elastomer Arm (stroke ≤9 mm, drift ≤6.5 mm)',
    slotted_rail: 'Slotted Detent Rail (stroke >9 mm or drift >6.5 mm)',
  };
  for (const [kind, text] of Object.entries(labels)) {
    assert.equal(podMountLabel(kind), text);
    assert.equal(podMountLabel(kind, DEFAULT_HARDWARE_PARAMETERS), text);
    assert.equal(before.podMountLabel(kind), text);
    assert.equal(translateText(text, 'en'), english[kind]);
  }
  assert.equal(translateText(HARDWARE_SIZE_ARCHETYPES[0].label, 'en'), 'Size S (P10 · circumference 54.0 cm)');
  assert.equal(translateText(HARDWARE_SIZE_ARCHETYPES[4].label, 'en'), 'Brachycephalic extreme (circumference 57.2 cm · CI 84.0)');
  for (const scale of ['S', 'M', 'L'].map((size) => sizeOutlineScale(DEFAULT_HARDWARE_PARAMETERS, size))) {
    assert.deepEqual(scale, { x: 1, y: 1 });
  }
});

void test('edited values change the labels, the classification and the report, and are marked as edited', () => {
  const [ear, , cap] = LAYOUTS;
  const base = analyzeHardwareSizing(cap.xyz, cap.regions, { sizingMode: 'one_size_universal' });

  // Mount limits: wide limits make every site rigid, the report uses and records them.
  const wide = edit({ 'rigidPod.strokeMm': 30, 'rigidPod.driftMm': 30, 'springPlunger.strokeMm': 30, 'springPlunger.driftMm': 30 });
  const allRigid = analyzeHardwareSizing(cap.xyz, cap.regions, { sizingMode: 'one_size_universal', parameters: wide });
  assert.deepEqual(allRigid.summary.mountCounts, { rigid_pod: 64, spring_plunger: 0, slotted_rail: 0 });
  assert.deepEqual(allRigid.electrodes.map((e) => e.radialStrokeMm), base.electrodes.map((e) => e.radialStrokeMm));
  assert.equal(allRigid.parameterSource, 'partly_example_values_no_published_source');
  assert.equal(allRigid.parameterSources.mount_limits, 'user_values');
  assert.deepEqual(allRigid.parameters, wide);
  for (const e of base.electrodes) assert.equal(e.mountType, classifyPodMount(e.radialStrokeMm, e.tangentialDriftMm));

  // Tier factor: 1 makes each S/M/L shell cover the whole S–L span, as the one-size shell; smaller factors need less stroke.
  const stroke = (factor) => analyzeHardwareSizing(cap.xyz, cap.regions, {
    sizingMode: 'three_size_sml', parameters: edit({ threeSizeTierFactor: factor }),
  });
  const full = stroke(1);
  assert.deepEqual(full.electrodes.map((e) => [e.radialStrokeMm, e.tangentialDriftMm]),
    base.electrodes.map((e) => [e.radialStrokeMm, e.tangentialDriftMm]));
  const shares = [0.1, 0.2, 0.34, 0.6, 1].map((factor) => stroke(factor).summary.maxRadialStrokeMm);
  for (let i = 1; i < shares.length; i++) assert.ok(shares[i - 1] <= shares[i], JSON.stringify(shares));
  assert.ok(shares[0] < shares[4]);

  // Sizes: a larger L moves the L shell and its label; the shape extremes follow the M circumference.
  const larger = edit({ 'sizes.L.circumferenceMm': 630, 'sizes.M.circumferenceMm': 580, 'sizes.S.percentile': 5 });
  const report = analyzeHardwareSizing(ear.xyz, ear.regions, { parameters: larger });
  const plain = analyzeHardwareSizing(ear.xyz, ear.regions);
  assert.deepEqual(report.archetypes.map((a) => a.label), [
    'S 小码（P5 · 头围 54.0 cm）',
    'M 中码（P50 · 头围 58.0 cm）',
    'L 大码（P90 · 头围 63.0 cm）',
    '长头型极值（头围 58.0 cm · CI 72.8）',
    '圆阔头型极值（头围 58.0 cm · CI 84.0）',
  ]);
  assert.equal(report.archetypes[0].id, 'size_S_p5');
  assert.deepEqual(report.archetypes.slice(3).map((a) => a.circumferenceMm), [580, 580]);
  for (let i = 0; i < 8; i++) {
    assert.ok(report.electrodes[i].sToLSpanMm > plain.electrodes[i].sToLSpanMm);
    assert.deepEqual(report.electrodes[i].coordsBySizeMm.S, plain.electrodes[i].coordsBySizeMm.S);
  }
  const outline = sizeOutlineScale(larger, 'L');
  assert.ok(outline.x > 1 && outline.y > 1);
  assert.deepEqual(sizeOutlineScale(larger, 'S'), { x: 1, y: 1 });

  // A percentile tag is a label only: the numbers do not change.
  const tagged = analyzeHardwareSizing(ear.xyz, ear.regions, { parameters: edit({ 'sizes.M.percentile': 55 }) });
  assert.deepEqual(tagged.electrodes, plain.electrodes);
  assert.deepEqual(tagged.summary, plain.summary);
  assert.equal(tagged.archetypes[1].label, 'M 中码（P55 · 头围 57.2 cm）');
  assert.equal(tagged.parameterSource, 'partly_example_values_no_published_source');

  // Typed texts: the defaults' texts are the example values again.
  const drafts = hardwareParameterDrafts();
  assert.equal(drafts['rigidPod.strokeMm'], '3.5');
  assert.equal(drafts['shapes.brachy.cephalicIndex'], '84');
  assert.deepEqual(parseHardwareParameterDrafts(drafts), DEFAULT_HARDWARE_PARAMETERS);
  assert.equal(hardwareParameterSource(parseHardwareParameterDrafts(drafts)), 'example_values_no_published_source');
  assert.equal(hardwareParameterSource(parseHardwareParameterDrafts({ ...drafts, 'springPlunger.driftMm': '6.50' })), 'example_values_no_published_source');
  assert.equal(hardwareParameterSource(parseHardwareParameterDrafts({ ...drafts, 'springPlunger.driftMm': '7' })), 'partly_example_values_no_published_source');
  assert.equal(Object.isFrozen(DEFAULT_HARDWARE_PARAMETERS.sizes.S), true);
});

void test('the validator names each problem and the analysis refuses invalid parameters', () => {
  assert.deepEqual(validateHardwareParameters(DEFAULT_HARDWARE_PARAMETERS), []);
  const messages = (changes) => validateHardwareParameters(edit(changes)).map((p) => p.message);
  const fieldsOf = (changes) => validateHardwareParameters(edit(changes)).map((p) => p.fields);

  assert.deepEqual(messages({ 'sizes.S.circumferenceMm': Number.NaN }), ['S 码头围须为有限数值']);
  assert.deepEqual(messages({ 'rigidPod.driftMm': Infinity }), ['刚性壳体直装的切向漂移上限须为有限数值']);
  assert.deepEqual(fieldsOf({ 'sizes.S.circumferenceMm': Number.NaN }), [['sizes.S.circumferenceMm']]);
  // Stated ranges, inclusive at both ends.
  for (const [id, low, high, message] of [
    ['springPlunger.strokeMm', 0, 30, '弹性顶针的法向行程上限须在0–30 mm之间'],
    ['sizes.L.circumferenceMm', 460, 680, 'L 码头围须在460–680 mm之间'],
    ['sizes.M.cephalicIndex', 65, 95, 'M 码 CI须在65–95之间'],
    ['shapes.dolicho.vertexHeightMm', 100, 170, '长头型极值颅顶高度须在100–170 mm之间'],
    ['sizes.S.percentile', 1, 99, 'S 码百分位标签须在1–99之间'],
  ]) {
    const field = HARDWARE_PARAMETER_FIELDS.find((f) => f.id === id);
    assert.deepEqual([field.min, field.max], [low, high], id);
    const others = (value) => messages({ [id]: value }).filter((m) => !m.includes('须满足') && !m.includes('不能高于') && !m.includes('CI 须'));
    assert.deepEqual(others(high + 0.1), [message], id);
    assert.deepEqual(others(low - 0.1), [message], id);
    assert.ok(!messages({ [id]: low }).includes(message) && !messages({ [id]: high }).includes(message), id);
  }
  assert.deepEqual(messages({ threeSizeTierFactor: 0 }), ['三尺码覆盖系数须大于0且不超过1']);
  assert.deepEqual(messages({ threeSizeTierFactor: 1.01 }), ['三尺码覆盖系数须大于0且不超过1']);
  assert.deepEqual(messages({ threeSizeTierFactor: 1 }), []);
  assert.deepEqual(messages({ threeSizeTierFactor: 0.001 }), []);
  // Limits and orders.
  assert.deepEqual(messages({ 'rigidPod.strokeMm': 9.5 }), ['刚性壳体直装的法向行程上限不能高于弹性顶针的法向行程上限']);
  assert.deepEqual(fieldsOf({ 'rigidPod.strokeMm': 9.5 }), [['rigidPod.strokeMm', 'springPlunger.strokeMm']]);
  assert.deepEqual(messages({ 'springPlunger.driftMm': 2 }), ['刚性壳体直装的切向漂移上限不能高于弹性顶针的切向漂移上限']);
  assert.deepEqual(messages({ 'sizes.M.circumferenceMm': 540 }), ['头围须满足 S 码 < M 码 < L 码']);
  assert.deepEqual(messages({ 'sizes.L.circumferenceMm': 560 }), ['头围须满足 S 码 < M 码 < L 码']);
  assert.deepEqual(messages({ 'sizes.L.percentile': 50 }), ['百分位标签须满足 S 码 < M 码 < L 码']);
  assert.deepEqual(messages({ 'shapes.dolicho.cephalicIndex': 77.8 }), ['长头型极值 CI 须小于 M 码 CI']);
  assert.deepEqual(messages({ 'shapes.brachy.cephalicIndex': 70 }), ['圆阔头型极值 CI 须大于 M 码 CI']);
  // A percentile tag names an archetype, so it is a whole number; a value out of range gets only the range message.
  assert.deepEqual(messages({ 'sizes.S.percentile': 10.5 }), ['S 码百分位标签须为整数']);
  assert.deepEqual(fieldsOf({ 'sizes.L.percentile': 89.9 }), [['sizes.L.percentile']]);
  assert.equal(translateText('S 码百分位标签须为整数', 'en'), 'Size S percentile tag must be a whole number');
  // An order is checked only between numbers.
  assert.deepEqual(messages({ 'sizes.M.percentile': Number.NaN, 'sizes.L.percentile': 5 }), ['M 码百分位标签须为有限数值']);
  // Typed texts: an empty or unreadable text is not a number.
  const drafts = hardwareParameterDrafts();
  assert.deepEqual(validateHardwareParameters(parseHardwareParameterDrafts({ ...drafts, threeSizeTierFactor: '' })).map((p) => p.message), ['三尺码覆盖系数须为有限数值']);
  assert.deepEqual(validateHardwareParameters(parseHardwareParameterDrafts({ ...drafts, 'sizes.S.vertexHeightMm': 'abc' })).map((p) => p.message), ['S 码颅顶高度须为有限数值']);

  const [ear] = LAYOUTS;
  assert.throws(() => analyzeHardwareSizing(ear.xyz, ear.regions, { parameters: edit({ 'sizes.L.circumferenceMm': 700 }) }), /^Error: L 码头围须在460–680 mm之间$/);
  assert.throws(() => analyzeHardwareSizing([[0, 0, 0]], [0], { parameters: edit({ threeSizeTierFactor: 0 }) }), /至少需要2个电极坐标/);

  // Every message renders in English, without Chinese or an unresolved placeholder.
  const all = [
    ...HARDWARE_PARAMETER_FIELDS.flatMap((f) => messages({ [f.id]: Number.NaN })),
    ...HARDWARE_PARAMETER_FIELDS.flatMap((f) => messages({ [f.id]: 1e6 })),
    ...messages({ 'sizes.M.percentile': 50.5 }),
    ...messages({ 'rigidPod.strokeMm': 9.5, 'rigidPod.driftMm': 7, 'sizes.S.percentile': 60, 'sizes.S.circumferenceMm': 600, 'shapes.dolicho.cephalicIndex': 90, 'shapes.brachy.cephalicIndex': 70 }),
  ];
  assert.ok(all.length > 30);
  for (const message of all) assert.doesNotMatch(translateText(message, 'en'), /[㐀-鿿，。：；（）、]|\{\{\d/, message);
  assert.equal(translateText('S 码头围须在460–680 mm之间', 'en'), 'Size S circumference must be between 460 and 680 mm');
  assert.equal(translateText('M 码 CI须在65–95之间', 'en'), 'Size M CI must be between 65 and 95');
  assert.equal(translateText('S 码头围须为有限数值', 'en'), 'Size S circumference must be a finite number');
  assert.equal(translateText('头围须满足 S 码 < M 码 < L 码', 'en'), 'Circumferences must satisfy S < M < L');
});

void test('the exports record the parameters used and their source markers under the same schema', () => {
  const [ear] = LAYOUTS;
  const report = analyzeHardwareSizing(ear.xyz, ear.regions, { designName: 'Ear-8' });
  const csv = exportHardwareCadCsv(report).split('\n');
  assert.equal(csv[0], '# schema=eeg-hardware-sizing-reference/1; design=Ear-8; sizing_mode=three_size_sml; unit=mm; '
    + 'parameter_source=example_values_no_published_source; mount_limits_source=example_values_no_published_source; '
    + 'sizes_source=example_values_no_published_source; three_size_tier_factor_source=example_values_no_published_source; '
    + 'changed_values=none; '
    + 'rigid_pod_max_radial_stroke_mm=3.5; rigid_pod_max_tangential_drift_mm=2.5; '
    + 'spring_plunger_max_radial_stroke_mm=9; spring_plunger_max_tangential_drift_mm=6.5; three_size_tier_factor=0.34; '
    + 'S_percentile_tag=10; S_circumference_mm=540; S_cephalic_index=78.5; S_vertex_height_mm=123.5; '
    + 'M_percentile_tag=50; M_circumference_mm=572; M_cephalic_index=77.8; M_vertex_height_mm=130.5; '
    + 'L_percentile_tag=90; L_circumference_mm=605; L_cephalic_index=77.2; L_vertex_height_mm=137.5; '
    + 'dolichoM_circumference_mm=572; dolichoM_cephalic_index=72.8; dolichoM_vertex_height_mm=131.5; '
    + 'brachyM_circumference_mm=572; brachyM_cephalic_index=84; brachyM_vertex_height_mm=129.5');
  assert.equal(csv[1], 'electrode,region,S_x_mm,S_y_mm,S_z_mm,M_x_mm,M_y_mm,M_z_mm,L_x_mm,L_y_mm,L_z_mm,normal_x,normal_y,normal_z,radial_stroke_mm,tangential_drift_mm,cephalic_drift_mm,mount_type');
  assert.equal(csv.length, 10);
  const json = JSON.parse(exportHardwareCadJson(report));
  assert.equal(json.schema, 'eeg-hardware-sizing-reference/1');
  assert.deepEqual(Object.keys(json), ['schema', 'design_name', 'sizing_mode', 'electrode_count', 'region_count', 'parameters', 'archetypes', 'summary', 'electrodes']);
  assert.deepEqual(json.parameters, {
    source: 'example_values_no_published_source',
    sources: {
      mount_limits: 'example_values_no_published_source',
      sizes: 'example_values_no_published_source',
      three_size_tier_factor: 'example_values_no_published_source',
    },
    changed_values: [],
    mount_limits: {
      rigid_pod: { max_radial_stroke_mm: 3.5, max_tangential_drift_mm: 2.5 },
      spring_plunger: { max_radial_stroke_mm: 9, max_tangential_drift_mm: 6.5 },
    },
    three_size_tier_factor: 0.34,
    sizes: {
      S: { percentile_tag: 10, circumference_mm: 540, cephalic_index: 78.5, vertex_height_mm: 123.5 },
      M: { percentile_tag: 50, circumference_mm: 572, cephalic_index: 77.8, vertex_height_mm: 130.5 },
      L: { percentile_tag: 90, circumference_mm: 605, cephalic_index: 77.2, vertex_height_mm: 137.5 },
      dolichoM: { circumference_mm: 572, cephalic_index: 72.8, vertex_height_mm: 131.5 },
      brachyM: { circumference_mm: 572, cephalic_index: 84, vertex_height_mm: 129.5 },
    },
  });

  const parameters = edit({ 'springPlunger.strokeMm': 12, threeSizeTierFactor: 0.5, 'sizes.L.circumferenceMm': 615, 'sizes.L.percentile': 95 });
  const edited = analyzeHardwareSizing(ear.xyz, ear.regions, { designName: 'Ear-8', sizingMode: 'one_size_universal', parameters });
  const line = exportHardwareCadCsv(edited).split('\n')[0];
  assert.match(line, /^# schema=eeg-hardware-sizing-reference\/1; design=Ear-8; sizing_mode=one_size_universal; unit=mm; parameter_source=partly_example_values_no_published_source; mount_limits_source=partly_example_values_no_published_source; sizes_source=partly_example_values_no_published_source; three_size_tier_factor_source=user_values; changed_values=spring_plunger_max_radial_stroke_mm\|L_percentile_tag\|L_circumference_mm\|three_size_tier_factor; /);
  assert.match(line, /; spring_plunger_max_radial_stroke_mm=12; /);
  assert.match(line, /; three_size_tier_factor=0\.5; /);
  assert.match(line, /; L_percentile_tag=95; L_circumference_mm=615; /);
  const editedJson = JSON.parse(exportHardwareCadJson(edited));
  assert.equal(editedJson.schema, 'eeg-hardware-sizing-reference/1');
  assert.equal(editedJson.parameters.source, 'partly_example_values_no_published_source');
  assert.deepEqual(editedJson.parameters.changed_values, ['spring_plunger_max_radial_stroke_mm', 'L_percentile_tag', 'L_circumference_mm', 'three_size_tier_factor']);
  assert.equal(editedJson.parameters.mount_limits.spring_plunger.max_radial_stroke_mm, 12);
  assert.equal(editedJson.parameters.three_size_tier_factor, 0.5);
  assert.deepEqual(editedJson.parameters.sizes.L, { percentile_tag: 95, circumference_mm: 615, cephalic_index: 77.2, vertex_height_mm: 137.5 });
  assert.equal(editedJson.archetypes[2].label, 'L 大码（P95 · 头围 61.5 cm）');
  assert.equal(editedJson.archetypes[2].circumferenceMm, 615);
  for (const e of editedJson.electrodes) {
    const spec = edited.electrodes.find((x) => x.name === e.electrode);
    assert.equal(e.recommended_mount, classifyPodMount(spec.radialStrokeMm, spec.tangentialDriftMm, parameters));
  }
});

const design = {
  name: 'Std64',
  xyz_mm: golden.xyz_mm,
  region_indices: golden.xyz_mm.map((p) => (p[0] < 0 ? 0 : 1)),
  electrode_names: golden.names,
};

void test('the panel shows the example-values label by the mount recommendations and in a collapsed parameter section, in both languages', () => {
  const { HardwareSizingPanel } = loadUI('features/robustness/hardware-sizing-panel.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(HardwareSizingPanel, { draftDesign: design }, locale);
    const section = html.match(/<details[^>]*data-hardware-parameters[^>]*>[\s\S]*?<\/details>/)?.[0];
    assert.ok(section, locale);
    assert.doesNotMatch(section.match(/^<details[^>]*>/)[0], /\bopen\b/, 'collapsed by default');
    const summary = section.match(/<summary[\s\S]*?<\/summary>/)[0];
    const badges = html.match(/<span data-hardware-parameter-source="example_values_no_published_source"[^>]*>[^<]*<\/span>/g);
    assert.equal(badges.length, 6, 'on the parameter section and its three groups, by the mount recommendations and on the per-channel table');
    assert.match(summary, /data-hardware-parameter-source="example_values_no_published_source"/);
    const mounts = html.slice(html.indexOf(locale === 'en' ? 'Recommended Sensor Mounting Architecture Breakdown' : '各电极位机械结构选型建议汇总'));
    assert.match(mounts.slice(0, 600), /data-hardware-parameter-source="example_values_no_published_source"/);
    assert.equal((section.match(/data-hardware-parameter="/g) ?? []).length, 21);
    assert.match(section, /data-hardware-parameter="rigidPod.strokeMm"[^>]*value="3.5"|value="3.5"[^>]*data-hardware-parameter="rigidPod.strokeMm"/);
    assert.doesNotMatch(section, /data-hardware-parameter-problems/);
    assert.match(section, /<button[^>]*disabled=""[^>]*>[^<]*(恢复示例值|Restore example values)<\/button>/);
    // The top view keeps its default outlines.
    assert.match(html, /rx="74.2" ry="94.5"/);
    assert.match(html, /rx="82.6" ry="107"/);
    // Module B export buttons render cleanly in both languages without adding extra alerts.
    assert.match(html, /data-hardware-export="scad"/);
    assert.match(html, /data-hardware-export="svg"/);
    assert.match(html, /data-hardware-export="png"/);
    assert.doesNotMatch(html, /data-hardware-export-error/);
    const text = visibleText(html);
    if (locale === 'en') {
      assert.match(summary, /Example values, no published source/);
      for (const phrase of [
        'Hardware parameters: mount limits, S/M/L sizes and coverage factor',
        'The default values are example values with no published source',
        'Size S (P10 · circumference 54.0 cm)',
        'Brachycephalic extreme (circumference 57.2 cm · CI 84.0)',
        'Slotted Detent Rail (stroke >9 mm or drift >6.5 mm)',
        'Rigid Shell Pod (stroke ≤3.5 mm, drift ≤2.5 mm)',
        'across adult S (P10), M (P50), and L (P90) head sizes',
        'Restore example values',
        'Export 3D jig script (.scad)',
        'Export envelope top-view SVG',
        'Export envelope top-view PNG',
      ]) assert.ok(text.includes(phrase), phrase);
      const leaked = text.match(/.{0,30}[㐀-鿿].{0,30}/g);
      assert.equal(leaked, null, `Chinese in English: ${JSON.stringify(leaked)}`);
      assert.doesNotMatch(text, /[，。：；（）、]/);
    } else {
      assert.match(summary, /示例值，无公开来源/);
      for (const phrase of [
        '硬件参数：安装阈值、S/M/L 尺码与覆盖系数',
        'S 小码（P10 · 头围 54.0 cm）',
        '圆阔头型极值（头围 57.2 cm · CI 84.0）',
        '刚性壳体直装（行程≤3.5 mm且漂移≤2.5 mm）',
        '弹性顶针/硅胶悬臂（行程≤9 mm且漂移≤6.5 mm）',
        '分档滑槽/可调悬臂（行程>9 mm或漂移>6.5 mm）',
        '投射至成人 S（P10）/ M（P50）/ L（P90）头围分档',
        '导出三维夹具脚本 (.scad)',
        '导出包络俯视图 SVG',
        '导出包络俯视图 PNG',
      ]) assert.ok(text.includes(phrase), phrase);
    }
  }
});

void test('the parameter section shows edited values, their markers and every validation message in both languages', () => {
  const { HardwareParametersEditor } = loadUI('features/robustness/hardware-parameters-editor.tsx');
  const drafts = {
    ...hardwareParameterDrafts(),
    'rigidPod.strokeMm': '10',
    'sizes.L.circumferenceMm': '700',
    'sizes.S.percentile': '',
    threeSizeTierFactor: '0',
    'shapes.brachy.cephalicIndex': '70',
  };
  const parameters = parseHardwareParameterDrafts(drafts);
  const problems = validateHardwareParameters(parameters);
  assert.deepEqual(problems.map((p) => p.message), [
    'S 码百分位标签须为有限数值',
    'L 码头围须在460–680 mm之间',
    '三尺码覆盖系数须大于0且不超过1',
    '刚性壳体直装的法向行程上限不能高于弹性顶针的法向行程上限',
    '圆阔头型极值 CI 须大于 M 码 CI',
  ]);
  const english = [
    'Size S percentile tag must be a finite number',
    'Size L circumference must be between 460 and 680 mm',
    'The three-size coverage factor must be above 0 and at most 1',
    'The rigid shell pod maximum radial stroke cannot be above the spring plunger maximum radial stroke',
    'The brachycephalic extreme CI must be above the size M CI',
  ];
  // The panel pauses its analysis and exports while the parameters are invalid.
  assert.equal(translateText('硬件参数无效，分析与导出已暂停；请按参数区的提示修改。', 'en'),
    'The hardware parameters are not valid, so the analysis and the exports are paused. Correct them as the parameter section says.');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(HardwareParametersEditor, { drafts, parameters, problems, onChange() {} }, locale);
    assert.match(html, /data-hardware-parameter-source="user_values"/);
    assert.match(html, /role="alert"/);
    for (const id of ['rigidPod.strokeMm', 'springPlunger.strokeMm', 'sizes.L.circumferenceMm', 'sizes.S.percentile', 'threeSizeTierFactor', 'shapes.brachy.cephalicIndex', 'sizes.M.cephalicIndex']) {
      const tag = html.match(new RegExp(`<input[^>]*data-hardware-parameter="${id.replace('.', '\\.')}"[^>]*>`))[0];
      assert.match(tag, /aria-invalid="true"/, id);
    }
    const valid = html.match(/<input[^>]*data-hardware-parameter="sizes\.M\.vertexHeightMm"[^>]*>/)[0];
    assert.doesNotMatch(valid, /aria-invalid="/);
    assert.doesNotMatch(html.match(/<button[^>]*>/)[0], /\sdisabled=""/);
    const text = visibleText(html);
    if (locale === 'en') {
      assert.ok(text.includes('User values'));
      for (const message of english) assert.ok(text.includes(message), message);
      assert.ok(text.includes('Size S (P— · circumference 54.0 cm)'));
      assert.ok(text.includes('Size L (P90 · circumference 70.0 cm)'));
      assert.ok(text.includes('Slotted Detent Rail (stroke >9 mm or drift >6.5 mm)'));
      const leaked = text.match(/.{0,30}[㐀-鿿].{0,30}/g);
      assert.equal(leaked, null, `Chinese in English: ${JSON.stringify(leaked)}`);
      assert.doesNotMatch(text, /[，。：；（）、]/);
      for (const field of HARDWARE_PARAMETER_FIELDS) assert.doesNotMatch(translateText(field.name, 'en'), HAN, field.name);
    } else {
      assert.ok(text.includes('用户输入值'));
      for (const problem of problems) assert.ok(text.includes(problem.message), problem.message);
      assert.ok(text.includes('L 大码（P90 · 头围 70.0 cm）'));
    }
  }
});

/** Renders the panel as if its parameter section had been opened with these typed changes (the drafts' initial state). */
function renderPanelWith(changes, locale) {
  const lib = loadUI('lib/hardware-sizing.ts');
  const { HardwareSizingPanel } = loadUI('features/robustness/hardware-sizing-panel.tsx');
  const original = lib.hardwareParameterDrafts;
  lib.hardwareParameterDrafts = (parameters) => (parameters ? original(parameters) : { ...original(), ...changes });
  try {
    return render(HardwareSizingPanel, { draftDesign: design }, locale);
  } finally {
    lib.hardwareParameterDrafts = original;
  }
}
const sourceOf = (html) => html.match(/data-hardware-parameter-source="([^"]+)"/)?.[1];
/** The source marker of each badge of the panel, by where it is shown. */
function panelBadges(html, locale) {
  const section = html.match(/<details[^>]*data-hardware-parameters[^>]*>[\s\S]*?<\/details>/)[0];
  const legends = section.match(/<legend[\s\S]*?<\/legend>/g) ?? [];
  const heading = locale === 'en' ? 'Recommended Sensor Mounting Architecture Breakdown' : '各电极位机械结构选型建议汇总';
  return {
    section: sourceOf(section.match(/<summary[\s\S]*?<\/summary>/)[0]),
    legends: legends.map(sourceOf),
    mounts: sourceOf(html.slice(html.indexOf(heading), html.indexOf(heading) + 600)),
    table: sourceOf(html.match(/<details class="group\/bom[\s\S]*?<\/summary>/)[0]),
  };
}

void test('a partial edit keeps the example marker on the values it leaves at their defaults, in the report, both exports and the badges', () => {
  const EXAMPLE = 'example_values_no_published_source';
  const PARTLY = 'partly_example_values_no_published_source';
  const USER = 'user_values';
  const [ear, , cap] = LAYOUTS;
  const sources = (changes) => analyzeHardwareSizing(ear.xyz, ear.regions, { parameters: edit(changes) });

  // Only the S percentile tag changes: the mount limits and the tier factor are still the unsourced examples.
  const report = analyzeHardwareSizing(cap.xyz, cap.regions, {
    designName: 'Std64', electrodeNames: cap.names, parameters: edit({ 'sizes.S.percentile': 11 }),
  });
  assert.equal(report.parameterSource, PARTLY);
  assert.deepEqual(report.parameterSources, { mount_limits: EXAMPLE, sizes: PARTLY, three_size_tier_factor: EXAMPLE });
  const line = exportHardwareCadCsv(report).split('\n')[0];
  assert.ok(line.includes('; unit=mm; parameter_source=partly_example_values_no_published_source; '
    + 'mount_limits_source=example_values_no_published_source; sizes_source=partly_example_values_no_published_source; '
    + 'three_size_tier_factor_source=example_values_no_published_source; changed_values=S_percentile_tag; '
    + 'rigid_pod_max_radial_stroke_mm=3.5; '), line);
  const json = JSON.parse(exportHardwareCadJson(report)).parameters;
  assert.equal(json.source, PARTLY);
  assert.deepEqual(json.sources, { mount_limits: EXAMPLE, sizes: PARTLY, three_size_tier_factor: EXAMPLE });
  assert.deepEqual(json.changed_values, ['S_percentile_tag']);

  // Each group is marked on its own: all at the defaults, some changed, or all changed.
  assert.deepEqual(sources({}).parameterSources, { mount_limits: EXAMPLE, sizes: EXAMPLE, three_size_tier_factor: EXAMPLE });
  assert.deepEqual(sources({ 'springPlunger.strokeMm': 12 }).parameterSources, { mount_limits: PARTLY, sizes: EXAMPLE, three_size_tier_factor: EXAMPLE });
  const limits = sources({ 'rigidPod.strokeMm': 1, 'rigidPod.driftMm': 1, 'springPlunger.strokeMm': 5, 'springPlunger.driftMm': 4 });
  assert.deepEqual(limits.parameterSources, { mount_limits: USER, sizes: EXAMPLE, three_size_tier_factor: EXAMPLE });
  assert.equal(limits.parameterSource, PARTLY);
  const factor = sources({ threeSizeTierFactor: 0.5 });
  assert.deepEqual(factor.parameterSources, { mount_limits: EXAMPLE, sizes: EXAMPLE, three_size_tier_factor: USER });
  assert.deepEqual(JSON.parse(exportHardwareCadJson(factor)).parameters.changed_values, ['three_size_tier_factor']);
  // A value typed back to its default is an example value again.
  assert.equal(sources({ 'springPlunger.strokeMm': 9 }).parameterSource, EXAMPLE);

  // Every value changed: user values throughout, and the changed keys are the CSV's own keys, in field order.
  const every = Object.fromEntries(HARDWARE_PARAMETER_FIELDS.map((f) => [f.id, f.id === 'threeSizeTierFactor' ? 0.5 : 0]));
  Object.assign(every, {
    'rigidPod.strokeMm': 1, 'rigidPod.driftMm': 1, 'springPlunger.strokeMm': 5, 'springPlunger.driftMm': 4,
    'sizes.S.percentile': 5, 'sizes.S.circumferenceMm': 530, 'sizes.S.cephalicIndex': 79, 'sizes.S.vertexHeightMm': 120,
    'sizes.M.percentile': 55, 'sizes.M.circumferenceMm': 575, 'sizes.M.cephalicIndex': 78, 'sizes.M.vertexHeightMm': 131,
    'sizes.L.percentile': 95, 'sizes.L.circumferenceMm': 615, 'sizes.L.cephalicIndex': 77, 'sizes.L.vertexHeightMm': 140,
    'shapes.dolicho.cephalicIndex': 72, 'shapes.dolicho.vertexHeightMm': 132, 'shapes.brachy.cephalicIndex': 85, 'shapes.brachy.vertexHeightMm': 128,
  });
  const all = sources(every);
  assert.equal(all.parameterSource, USER);
  assert.deepEqual(all.parameterSources, { mount_limits: USER, sizes: USER, three_size_tier_factor: USER });
  const allLine = exportHardwareCadCsv(all).split('\n')[0];
  const changed = JSON.parse(exportHardwareCadJson(all)).parameters.changed_values;
  assert.equal(changed.length, 21);
  assert.ok(allLine.includes(`; changed_values=${changed.join('|')}; `));
  const pairKeys = allLine.split('; ').map((pair) => pair.split('=')[0]);
  for (const key of changed) assert.ok(pairKeys.includes(key), key);
  assert.deepEqual(changed.slice(0, 5), ['rigid_pod_max_radial_stroke_mm', 'rigid_pod_max_tangential_drift_mm',
    'spring_plunger_max_radial_stroke_mm', 'spring_plunger_max_tangential_drift_mm', 'S_percentile_tag']);

  // The panel opened with only that tag changed: the mount badge keeps the example label, the rest say partly.
  for (const locale of ['zh-CN', 'en']) {
    const html = renderPanelWith({ 'sizes.S.percentile': '11' }, locale);
    assert.deepEqual(panelBadges(html, locale), {
      section: PARTLY, legends: [EXAMPLE, PARTLY, EXAMPLE], mounts: EXAMPLE, table: PARTLY,
    }, locale);
    const text = visibleText(html);
    assert.ok(text.includes(locale === 'en' ? 'Partly example values, no published source' : '部分为示例值，无公开来源'), locale);
    assert.ok(text.includes(locale === 'en' ? 'Rigid Shell Pod (stroke ≤3.5 mm, drift ≤2.5 mm)' : '刚性壳体直装（行程≤3.5 mm且漂移≤2.5 mm）'), locale);
    if (locale === 'en') assert.equal(text.match(/.{0,30}[㐀-鿿].{0,30}/g), null);
  }
  // The mount limits alone changed: the mount badge says user values, the sizes keep the example label.
  const html = renderPanelWith({ 'rigidPod.strokeMm': '1', 'rigidPod.driftMm': '1', 'springPlunger.strokeMm': '5', 'springPlunger.driftMm': '4' }, 'en');
  assert.deepEqual(panelBadges(html, 'en'), { section: PARTLY, legends: [USER, EXAMPLE, EXAMPLE], mounts: USER, table: PARTLY });
});

void test('the three-size note and the section intro state what the values do once they are edited', () => {
  const OLD_ZH = '采用 S/M/L 三尺码分档壳体后，大跨度头围差异由尺码承接，单个尺码壳体主要只需吸收长圆头型差异，显著降低弹簧顶针所需行程。';
  const OLD_EN = 'Splitting shells into S/M/L absorbs bulk head-circumference variance across sizes, leaving each shell mainly to accommodate dolicho-to-brachycephalic shape variation with much shorter plunger stroke.';
  const note = (factor) => ({
    'zh-CN': `采用 S/M/L 三尺码分档壳体、覆盖系数为 ${factor} 时，每个尺码壳体覆盖 M 码到 S 码、M 码到 L 码位移的这一比例，再加上长圆头型差异。系数越大，所需行程与漂移越接近单均码壳体，系数为1时与之相同。`,
    en: `With S/M/L three-size shells at a coverage factor of ${factor}, each shell covers that share of the M-to-S and M-to-L displacement plus the dolicho-to-brachycephalic shape variation. The larger the factor, the closer the required stroke and drift come to those of the one-size shell, and at 1 they are the same.`,
  });
  const [, , cap] = LAYOUTS;
  const strokes = (parameters) => analyzeHardwareSizing(cap.xyz, cap.regions, { parameters }).summary.maxRadialStrokeMm;
  const oneSize = analyzeHardwareSizing(cap.xyz, cap.regions, { sizingMode: 'one_size_universal' }).summary.maxRadialStrokeMm;
  // At a factor of 1 the three-size shells need the one-size stroke, so the note may not claim a large reduction.
  assert.equal(strokes(edit({ threeSizeTierFactor: 1 })), oneSize);
  for (const locale of ['zh-CN', 'en']) {
    const old = locale === 'en' ? OLD_EN : OLD_ZH;
    assert.ok(visibleText(renderPanelWith({}, locale)).includes(old), 'word for word at the defaults');
    for (const [changes, factor] of [[{ threeSizeTierFactor: '1' }, '1'], [{ threeSizeTierFactor: '0.6' }, '0.6'], [{ 'sizes.L.circumferenceMm': '680' }, '0.34']]) {
      const text = visibleText(renderPanelWith(changes, locale));
      assert.ok(!text.includes(old), `${locale} ${JSON.stringify(changes)}`);
      assert.ok(text.includes(note(factor)[locale]), `${locale} ${JSON.stringify(changes)}`);
    }
    // A changed percentile tag leaves the strokes as they were, so the note is the example one.
    assert.ok(visibleText(renderPanelWith({ 'sizes.S.percentile': '11' }, locale)).includes(old), locale);
  }

  // The section's first sentence is about the defaults, whatever the values are.
  const { HardwareParametersEditor } = loadUI('features/robustness/hardware-parameters-editor.tsx');
  const intro = {
    'zh-CN': '默认数值是示例值，没有公开来源：',
    en: 'The default values are example values with no published source: ',
  };
  for (const drafts of [hardwareParameterDrafts(), { ...hardwareParameterDrafts(), 'rigidPod.strokeMm': '1', 'sizes.L.circumferenceMm': '630' }]) {
    const parameters = parseHardwareParameterDrafts(drafts);
    for (const locale of ['zh-CN', 'en']) {
      const text = visibleText(render(HardwareParametersEditor, { drafts, parameters, problems: validateHardwareParameters(parameters), onChange() {} }, locale));
      assert.ok(text.includes(intro[locale]), locale);
      assert.ok(!text.includes('These are example values') && !text.includes('这些数值是示例值'), locale);
    }
  }
});

void test('parametric OpenSCAD jig export builds right-handed orthonormal frames, manifold CSG modules, and honest provenance comments', () => {
  assert.equal(hardwareCadFilename('three_size_sml', 'scad'), 'eeg-hardware-jig-three_size_sml.scad');
  assert.equal(hardwareCadFilename('one_size_universal', 'svg'), 'eeg-hardware-envelope-one_size_universal.svg');
  assert.equal(hardwareCadFilename('three_size_sml', 'png'), 'eeg-hardware-envelope-three_size_sml.png');

  const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const det3 = (t, b, n) =>
    t[0] * (b[1] * n[2] - b[2] * n[1]) -
    b[0] * (t[1] * n[2] - t[2] * n[1]) +
    n[0] * (t[1] * b[2] - t[2] * b[1]);

  const [ear, , cap] = LAYOUTS;
  for (const sizingMode of MODES) {
    const report = analyzeHardwareSizing(cap.xyz, cap.regions, {
      designName: 'Std64',
      sizingMode,
      electrodeNames: cap.names,
    });
    for (const e of report.electrodes) {
      const { tangent: t, binormal: b, normal: n } = electrodeLocalFrame(e, report);
      assert.ok(Math.abs(Math.hypot(...t) - 1) < 1e-10, `|t|=1 for ${e.name}`);
      assert.ok(Math.abs(Math.hypot(...b) - 1) < 1e-10, `|b|=1 for ${e.name}`);
      assert.ok(Math.abs(Math.hypot(...n) - 1) < 1e-10, `|n|=1 for ${e.name}`);
      assert.ok(Math.abs(dot3(t, n)) < 1e-10, `t⊥n for ${e.name}`);
      assert.ok(Math.abs(dot3(b, n)) < 1e-10, `b⊥n for ${e.name}`);
      assert.ok(Math.abs(dot3(t, b)) < 1e-10, `t⊥b for ${e.name}`);
      assert.ok(Math.abs(det3(t, b, n) - 1) < 1e-10, `right-handed det=+1 for ${e.name}`);
    }

    const scad = exportHardwareOpenScad(report);
    assert.match(scad, /^\/\/ EEG Layout Lab - Parametric Wearable Sensor Mounting Jig \(\.scad\)/);
    assert.match(scad, /\/\/ schema=eeg-hardware-sizing-reference\/1/);
    assert.match(scad, new RegExp(`// design=Std64; sizing_mode=${sizingMode}; electrode_count=64; region_count=4; unit=mm`));
    assert.match(scad, /\/\/ parameter_source=example_values_no_published_source; mount_limits_source=example_values_no_published_source;/);
    assert.match(scad, /\/\/ changed_values=none/);
    assert.match(scad, /NO published device or population source/);
    assert.match(scad, /shell_size = "M"; \/\/ \["S", "M", "L"\]/);
    assert.match(scad, /plunger_bore_d = 4\.2;/);
    assert.match(scad, /boss_wall_mm = 2\.0;/);
    assert.match(scad, /extra_preload_mm = 1\.5;/);
    assert.match(scad, /module rigid_pod_boss\(/);
    assert.match(scad, /module spring_plunger_boss\(/);
    assert.match(scad, /module slotted_rail_boss\(/);
    assert.match(scad, /%color\(\[0\.35, 0\.58, 0\.92, 0\.18\]\)/);
    assert.match(scad, /%color\(\[0\.96, 0\.62, 0\.04, 0\.55\]\)/);
    assert.match(scad, /wearable_sensor_jig\(\);/);
    assert.equal((scad.match(/^\s*\[\d+, "/gm) ?? []).length, 64);

    // A7: Channel label pedestal & extrusion start strictly within every boss flange radius (rigid outer_r + 0.8, spring/slotted outer_r + 1.0).
    const labelBlock = scad.match(/module boss_label_tag\([\s\S]*?\n\}/)?.[0];
    assert.ok(labelBlock, 'boss_label_tag module present');
    const minFlangeOffsetMm = 0.8; // rigid_pod flange d = outer_d + 1.6 -> r = outer_r + 0.8
    const offsets = [...labelBlock.matchAll(/outer_r\s*\+\s*([\d.]+)/g)].map((m) => Number(m[1]));
    assert.ok(offsets.length >= 2, 'boss_label_tag offsets anchored to outer_r');
    for (const off of offsets) {
      assert.ok(off <= minFlangeOffsetMm, `boss_label_tag offset outer_r + ${off} exceeds flange radius outer_r + ${minFlangeOffsetMm}`);
    }

    // Strip comments and string literals to verify balanced OpenSCAD brackets, parentheses, and braces.
    const stripped = scad
      .replace(/\/\/.*$/gm, '')
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/"(?:\\.|[^"\\])*"/g, '""');
    for (const [open, close] of [['{', '}'], ['[', ']'], ['(', ')']]) {
      const nOpen = stripped.split(open).length - 1;
      const nClose = stripped.split(close).length - 1;
      assert.equal(nOpen, nClose, `balanced ${open}${close} in ${sizingMode}`);
    }
  }

  // A9: Built-in default design names localize in OpenSCAD comments according to locale, while custom user names stay untouched.
  const builtInReport = analyzeHardwareSizing(ear.xyz, ear.regions); // default designName = '当前电极布局'
  assert.match(exportHardwareOpenScad(builtInReport, 'zh-CN'), /\/\/ design=当前电极布局; sizing_mode=three_size_sml;/);
  assert.match(exportHardwareOpenScad(builtInReport, 'en'), /\/\/ design=Current electrode layout; sizing_mode=three_size_sml;/);

  // Tricky electrode names with quotes/backslashes and user-edited parameters are escaped and recorded accurately.
  const trickyNames = ['Ear_L, "top"', 'Ear\\L_2', 'E3', 'E4', 'E5', 'E6', 'E7', 'E8'];
  const editedParams = edit({ 'springPlunger.strokeMm': 11.5, 'sizes.L.circumferenceMm': 620 });
  const trickyReport = analyzeHardwareSizing(ear.xyz, ear.regions, {
    designName: 'Ear "Custom"\nSet',
    sizingMode: 'one_size_universal',
    electrodeNames: trickyNames,
    parameters: editedParams,
  });
  const trickyScad = exportHardwareOpenScad(trickyReport, 'en');
  assert.match(trickyScad, /\/\/ design=Ear "Custom" Set; sizing_mode=one_size_universal;/);
  assert.match(trickyScad, /\/\/ parameter_source=partly_example_values_no_published_source;/);
  assert.match(trickyScad, /\/\/ changed_values=spring_plunger_max_radial_stroke_mm\|L_circumference_mm/);
  assert.ok(trickyScad.includes('"Ear_L, \\"top\\""'));
  assert.ok(trickyScad.includes('"Ear\\\\L_2"'));
});

void test('standalone envelope top-view SVG renders white publication canvas, dynamic S/M/L ellipses, dual mount markers, and zero Han in English', () => {
  const [ear, wearable, cap] = LAYOUTS;
  const baseCap = analyzeHardwareSizing(cap.xyz, cap.regions, {
    designName: '12导前额+双耳周头戴参考示例',
    sizingMode: 'one_size_universal',
    electrodeNames: cap.names,
  });
  assert.ok(
    baseCap.summary.mountCounts.spring_plunger > 0 && baseCap.summary.mountCounts.slotted_rail > 0,
    'one-size cap covers multiple mount types',
  );

  for (const locale of ['zh-CN', 'en']) {
    const svg = hardwareSizingFigureSvg(baseCap, locale);
    assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="680" height="\d+"/);
    assert.match(svg, /<rect width="680" height="\d+" fill="#ffffff"\/>/);
    assert.doesNotMatch(svg, /var\(--|currentColor|color-mix/);
    assert.equal((svg.match(/<ellipse /g) ?? []).length, 3);
    assert.match(svg, />Nz<\/text>/);
    assert.match(svg, />LPA<\/text>/);
    assert.match(svg, />RPA<\/text>/);
    assert.match(svg, />50 mm<\/text>/);
    // Slotted rail diamonds (<polygon) and spring plunger squares (<rect rx="1.6") both appear.
    assert.ok((svg.match(/<polygon points="/g) ?? []).length >= baseCap.summary.mountCounts.slotted_rail);
    assert.ok((svg.match(/<rect [^>]*rx="1\.6"/g) ?? []).length >= baseCap.summary.mountCounts.spring_plunger);

    const text = visibleText(svg);
    if (locale === 'en') {
      assert.ok(text.includes('S / M / L Sensor Dispersion & Outward Plunger Normal Map'));
      assert.ok(text.includes('12-ch Frontal + Bilateral Ear Headset Reference'));
      assert.ok(text.includes('Parameter source: Example values, no published source'));
      assert.ok(text.includes('Universal One-Size Shell'));
      // A9: Crowded standard64 labels omitted to prevent overlap are explicitly disclosed in the caption.
      assert.ok(text.includes('Crowded labels omitted to prevent overlap (7): FC5, CP5, P5, T8, CP6, P6, O2.'));
      assert.equal(text.match(/.{0,30}[㐀-鿿].{0,30}/g), null, `Han in English SVG: ${text}`);
      assert.doesNotMatch(text, /[，。：；（）、]/);
    } else {
      assert.ok(text.includes('S / M / L 传感器散布包络与顶针法向俯视图'));
      assert.ok(text.includes('12导前额+双耳周头戴参考示例'));
      assert.ok(text.includes('参数来源：示例值，无公开来源'));
      assert.ok(text.includes('单均码通用可调壳体'));
      assert.ok(text.includes('为避免重叠已省略局部拥挤标签（7）：FC5, CP5, P5, T8, CP6, P6, O2。'));
    }
  }

  // Optional showLabels: false suppresses all channel labels cleanly without adding an omitted-label note.
  const noLabelsSvg = hardwareSizingFigureSvg(baseCap, 'en', { showLabels: false });
  assert.ok(!visibleText(noLabelsSvg).includes('Crowded labels omitted'));
  assert.doesNotMatch(noLabelsSvg, /font-size="8\.8"/);

  // A6: User-provided design names are never run through UI terminology translation in either language.
  for (const userName of ['Montage AR-1', '相对定位评分 cap', 'User <A&B>']) {
    const userReport = analyzeHardwareSizing(ear.xyz, ear.regions, { designName: userName });
    for (const locale of ['zh-CN', 'en']) {
      const svgText = visibleText(hardwareSizingFigureSvg(userReport, locale));
      assert.ok(svgText.includes(`${userName} ·`), `expected verbatim ${userName} in ${locale}: ${svgText}`);
      assert.ok(!svgText.includes('最低保留要求') && !svgText.includes('定位效用保留率'));
      assert.ok(exportHardwareOpenScad(userReport, locale).includes(`// design=${userName};`));
    }
  }

  // Editing Size L circumference scales the outer L ellipse rx/ry relative to Size S in the exported SVG.
  const defaultWearable = analyzeHardwareSizing(wearable.xyz, wearable.regions);
  const largerLWearable = analyzeHardwareSizing(wearable.xyz, wearable.regions, {
    parameters: edit({ 'sizes.L.circumferenceMm': 650 }),
  });
  const ellipseRadii = (svg) =>
    [...svg.matchAll(/<ellipse [^>]*rx="([\d.]+)" ry="([\d.]+)"/g)].map((m) => [Number(m[1]), Number(m[2])]);
  const [s0, , l0] = ellipseRadii(hardwareSizingFigureSvg(defaultWearable, 'en'));
  const [s1, , l1] = ellipseRadii(hardwareSizingFigureSvg(largerLWearable, 'en'));
  assert.ok(l1[0] / s1[0] > l0[0] / s0[0], 'L/S rx ratio grows when L circumference increases');
  assert.ok(l1[1] / s1[1] > l0[1] / s0[1], 'L/S ry ratio grows when L circumference increases');

  // Invalid parameters pause the panel and hide all export buttons.
  const pausedHtml = renderPanelWith({ threeSizeTierFactor: '0' }, 'en');
  assert.doesNotMatch(pausedHtml, /data-hardware-export=/);
});
