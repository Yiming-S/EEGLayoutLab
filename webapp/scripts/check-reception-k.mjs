// Signal simulation of a layout of 8 to 64 electrodes (plan 0005 slice 8), interface side: the candidate's K received
// channels at its own coordinates with the names its layout page shows, the reconstructions and standard64 on 64
// positions, the texts in both languages, and the outgoing actions (export, project snapshot, delivery, hand-offs).
// No service, native solver or result file is used.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ERNIE_MNI_MAPPING } from '../lib/ernie-mni.ts';
import { layoutPageCoordinates } from '../lib/layout-exports.ts';
import { canSimulateRecord } from '../lib/local-library.ts';
import { candidateChannelCount, candidateShortLabel, namedChannelLabel, receptionChannelNames, receptionResultJSON } from '../lib/reception-channels.ts';
import { receptionNamesParameter, sourceExperimentLink } from '../lib/source-reception.ts';
import { localize, translateText } from '../lib/i18n/core.ts';
import { openResearchDelivery } from '../features/projects/research-delivery-reader.ts';

const root = path.resolve(import.meta.dirname, '..');
// Compile interface modules in memory for static rendering, as check-i18n.mjs does.
const modules = new Map();
function loadUI(file) {
  let target = path.resolve(root, file);
  if (!fs.existsSync(target)) target = ['.tsx', '.ts', '.json'].map(e => target + e).find(p => fs.existsSync(p));
  if (!target) throw new Error('Fixture module not found: ' + file);
  if (modules.has(target)) return modules.get(target).exports;
  if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
  const unit = new Module(target); modules.set(target, unit);
  unit.filename = target; unit.paths = Module._nodeModulePaths(path.dirname(target));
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
// The 3D heads load WebGL in the browser; here each records what it is given.
modules.set(path.join(root, 'features/reception/deferred-head-viewer.tsx'), { exports: {
  DeferredHeadViewer: (props) => React.createElement('div', {
    'data-head': props.recordedLayout.id, 'data-points': props.recordedLayout.xyzMm.length,
    'data-names': JSON.stringify(props.electrodeNames ?? null), 'data-values': props.electrodeValues.length,
  }),
} });
const { LanguageProvider } = loadUI('components/language-provider.tsx');
const render = (component, props, locale) => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const visible = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ' ').replaceAll('简体中文', '')
  .replaceAll('&amp;', '&').replaceAll('&#x27;', "'").replaceAll('&quot;', '"');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;
const noChinese = (text, label = '') => {
  const found = CHINESE.exec(text);
  assert.equal(found, null, found ? `${label} …${text.slice(Math.max(0, found.index - 80), found.index + 20)}…` : '');
};
const heads = html => [...html.matchAll(/<div data-head="([^"]*)" data-points="(\d+)" data-names="([^"]*)" data-values="(\d+)"/g)]
  .map(([, id, points, names, values]) => ({ id, points: Number(points), names: JSON.parse(names.replaceAll('&quot;', '"')), values: Number(values) }));
// The options of the receiver comparison's electrode choice: 0 the standard64 side, 1 the candidate's.
const options = (html, index) => [...[...html.matchAll(/(?:查看电极|Inspect electrode )<select[^>]*>([\s\S]*?)<\/select>/g)][index][1]
  .matchAll(/<option[^>]*>([\s\S]*?)<\/option>/g)].map(m => m[1]);

// An 8-point layout on Ernie's 10-05 cap positions (so its default names are those labels) in two regions.
const LABELS = ['TP7', 'P7', 'P5', 'PO7', 'TP8', 'P8', 'P6', 'PO8'];
const SAVED = ['BTE-L1', 'BTE-L2', 'BTE-L3', 'BTE-L4', 'BTE-R1', 'BTE-R2', 'BTE-R3', 'BTE-R4'];
const cap = new Map(ERNIE_MNI_MAPPING.labels.positions_mm.map(([label, ...point]) => [label, point.map(Number)]));
const kXyz = LABELS.map(label => cap.get(label)), kRegions = [0, 0, 0, 0, 1, 1, 1, 1];
const referenceXyzMm = ERNIE_MNI_MAPPING.golden.standard64.xyz_mm;
const recordId = 'a'.repeat(64), annotationId = 'e'.repeat(64);
const request = { record_id: recordId, mode: 'single_source', source_index: 3, waveform: 'burst', artifact_scale: 1, seed: 2026 };
const rows = (count, scale) => Array.from({ length: count }, (_, c) => Array.from({ length: 400 }, (_, t) => scale * (c + 1) * Math.sin(t / 9)));
const metrics = (nmse) => ({ nmse, explained_energy: 1 - nmse, brain_artifact_ratio_db: 6, brain_noise_ratio_db: 12 });
const score = (condition, artifact_scale) => ({ condition, artifact_scale, baseline: metrics(0.1), candidate: metrics(0.3), field_retention: 0.7 / 0.9 });
/** A completed source-reception/2 result as the service returns it: the candidate receives on its own K channels. */
function receptionResult(points = 8) {
  const xyzMm = points === 64 ? referenceXyzMm.map(([x, y, z]) => [x + 1, y, z]) : kXyz;
  const regionIndices = points === 64 ? Array.from({ length: 64 }, (_, i) => Number(i >= 32)) : kRegions;
  const side = received => ({ brain_uv: rows(received, 1), ecg_uv: rows(received, 0.5), eog_uv: rows(received, 0.25), noise_uv: rows(received, 0.1),
    reconstructed_brain_uv: rows(64, 0.9), reconstructed_ecg_uv: rows(64, 0.4), reconstructed_eog_uv: rows(64, 0.2), reconstructed_noise_uv: rows(64, 0.05) });
  return {
    status: 'completed', schema_version: 'source-reception/2', request: { ...request },
    source: { mode: 'single_source', region: 'single_source', selection_method: 'frozen generation source', xyz_mm: [[10, 20, 30]],
      normals_mri: [[0, 0, 1]], bank_source_indices: [4099], generation_source_indices: [3], patch_count: 1, source_regions: ['parietal'] },
    layout: { xyzMm, referenceXyzMm, regionIndices },
    conditions: ['clean', 'ecg', 'eog', 'mixed'].map(c => score(c, c === 'clean' ? 0 : 1)),
    strength_curve: [score('clean', 0), ...['ecg', 'eog', 'mixed'].flatMap(c => [0, 0.5, 1, 2, 4].map(s => score(c, s)))],
    waveforms: { time_s: Array.from({ length: 400 }, (_, i) => i / 20), source_nam: [Array.from({ length: 400 }, (_, t) => Math.sin(t / 9))],
      ecg_latent: Array(400).fill(0), eog_latent: Array(400).fill(0), baseline: side(64), candidate: side(points) },
    metrics: { pure_brain_amplitude_ratio: 0.8 },
    protocol: { physical_electrode_count: points, independent_reference_dimensions: points - 1 },
    provenance: {},
  };
}
const kRecord = { id: recordId, dataset_id: 'cache', status: 'completed', label: '2区 · PL + PR · 半径≤35 mm · 8导', mode: 'preset', region_count: 2,
  request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], electrode_count: 8 },
  layout: { id: 'k8', xyzMm: kXyz, regionIndices: kRegions, referenceXyzMm, regionPatchVertexIndices: [[1], [2]] } };

void test('a K result\'s candidate channels take the names its layout page shows, or the saved names it was read with', () => {
  const k = receptionResult(8), full = receptionResult(64);
  assert.equal(candidateChannelCount(k), 8); assert.equal(candidateChannelCount(full), 64);
  assert.equal(canSimulateRecord(kRecord), true);
  assert.deepEqual(receptionChannelNames(k), layoutPageCoordinates(kRecord).electrode_names);
  assert.deepEqual(receptionChannelNames(k), LABELS);
  assert.deepEqual(receptionChannelNames(k, SAVED), SAVED);
  // Names that are not one distinct, non-blank name per point are not used.
  for (const wrong of [SAVED.slice(1), [...SAVED.slice(1), SAVED[1]], [...SAVED.slice(1), ' '], null, undefined])
    assert.deepEqual(receptionChannelNames(k, wrong), LABELS);
  // A 64-point result keeps its channel numbers.
  assert.equal(receptionChannelNames(full), null);
  assert.equal(receptionChannelNames(full, Array.from({ length: 64 }, (_, i) => 'N' + i)), null);
  assert.equal(namedChannelLabel('BTE-L1', 0, 'zh-CN'), 'BTE-L1 · 区域1');
  assert.equal(namedChannelLabel('BTE-L1', 1, 'en'), 'BTE-L1 · Region 2');
  assert.equal(candidateShortLabel(64), '自定义64'); assert.equal(candidateShortLabel(8), '自定义8导');
  assert.equal(translateText(candidateShortLabel(64), 'en'), 'Custom 64'); assert.equal(translateText(candidateShortLabel(8), 'en'), 'Custom 8');
});

void test('the hand-off to signal simulation names the saved electrode names for 8 to 63 points and keeps the 64-point address', () => {
  assert.equal(receptionNamesParameter(8, annotationId), '&annotation_id=' + annotationId);
  assert.equal(receptionNamesParameter(63, annotationId), '&annotation_id=' + annotationId);
  for (const [count, annotation] of [[64, annotationId], [8, undefined], [8, null], [8, 'E'.repeat(64)], [8, 'e'.repeat(63)]])
    assert.equal(receptionNamesParameter(count, annotation), '', String(count));
  assert.equal(sourceExperimentLink(recordId, 90, '/library?ar=90'), `/reception?record=${recordId}&ar=90&returnTo=%2Flibrary%3Far%3D90`);
  assert.equal(sourceExperimentLink(recordId, 90, '/library?ar=90', receptionNamesParameter(8, annotationId)),
    `/reception?record=${recordId}&ar=90&annotation_id=${annotationId}&returnTo=%2Flibrary%3Far%3D90`);
  // The layout page, the project workflow and the comparison page hand a K layout over with its names.
  const layoutPage = fs.readFileSync(path.join(root, 'features/layout/layout-workspace.tsx'), 'utf8');
  assert.match(layoutPage, /canSimulateRecord\(record\) && <a [^>]*href=\{sourceExperimentLink\(shown\.id, ar, here, receptionNamesParameter\(record\.layout!\.xyzMm\.length, annotation\)\)\}/);
  const { ProjectWorkflowEditor } = loadUI('features/projects/project-workflow-editor.tsx');
  const project = (count, annotation, simulation = true) => ({ id: 'p', workflow: { reference_entry_id: null, candidate_entry_id: 'layout', comparison_href: null },
    entries: [{ id: 'layout', kind: 'layout', title: 'Layout', record_id: recordId, ...(annotation ? { annotation_id: annotation } : {}),
      summary: { protocol: 'design_evaluation', electrode_count: count, simulation } }] });
  for (const locale of ['zh-CN', 'en']) {
    const props = (count, annotation, simulation) => ({ project: project(count, annotation, simulation), owner: false, busy: false, save() {} });
    assert.match(render(ProjectWorkflowEditor, props(8, annotationId), locale), new RegExp(`href="/reception\\?record=${recordId}&amp;annotation_id=${annotationId}"`));
    assert.match(render(ProjectWorkflowEditor, props(8), locale), new RegExp(`href="/reception\\?record=${recordId}"`));
    assert.match(render(ProjectWorkflowEditor, props(64, annotationId), locale), new RegExp(`href="/reception\\?record=${recordId}"`));
    // An entry of 8 to 63 electrodes attached before slice 8 was stored with simulation: false whatever its protocol (a
    // named 8-point import of the slice 4 live check): no refusal, a note and the link; a 64-point false still refuses.
    const stale = render(ProjectWorkflowEditor, props(8, annotationId, false), locale), en = locale === 'en';
    assert.match(stale, new RegExp(`href="/reception\\?record=${recordId}&amp;annotation_id=${annotationId}"`));
    assert.ok(visible(stale).includes(translateText('项目记录将此布局标为不进入信号仿真，可能因为它保存于信号仿真接受8–63电极布局之前；信号仿真页按当前规则检查。', locale)), locale);
    assert.doesNotMatch(visible(stale), /独立噪声|independent noise/);
    const refused = render(ProjectWorkflowEditor, props(64, undefined, false), locale);
    assert.doesNotMatch(refused, /href="\/reception\?/);
    assert.ok(visible(refused).includes(translateText('该布局不进入信号仿真：信号仿真只接受独立噪声下得到的已评价64电极布局。', locale)), locale);
    // Step 3 only: step 1's "Saved layout copies：" label is older and out of this check.
    if (en) for (const html of [stale, refused]) noChinese(visible(html.match(/<li[^>]*><strong>3 · [\s\S]*?<\/li>/)[0]), 'workflow');
  }
});

void test('the receiver comparison draws a K result\'s candidate channels at its own coordinates with their names, in both languages', () => {
  const { ExperimentResult } = loadUI('features/reception/experiment-result.tsx');
  const k = receptionResult(8);
  for (const locale of ['zh-CN', 'en']) for (const [names, shown] of [[SAVED, SAVED], [null, LABELS]]) {
    const html = render(ExperimentResult, { result: k, label: 'K8', ar: 90, setAR() {}, cached: true, channelNames: names }, locale);
    const text = visible(html), en = locale === 'en';
    assert.ok(text.includes(en ? 'Custom 8 · Received signal' : '自定义8 · 接收'), locale);
    assert.ok(text.includes(en ? 'Standard whole-head 64 · Received signal' : '标准全头64 · 接收'), locale);
    // The standard64 side lists its 64 BioSemi channels; the candidate side its 8, by name and region.
    assert.equal(options(html, 0).length, 64);
    assert.deepEqual(options(html, 1), shown.map((name, i) => namedChannelLabel(name, kRegions[i], locale)));
    // The heads: standard64 on its 64 positions, the candidate on its own 8 coordinates with their names.
    const [baselineHead, candidateHead] = heads(html);
    assert.deepEqual(baselineHead, { id: recordId + '-baseline', points: 64, names: null, values: 64 });
    assert.deepEqual(candidateHead, { id: recordId, points: 8, names: shown, values: 8 });
    assert.ok(text.includes(`${en ? 'Receiving electrode' : '接收电极'} ${shown[0]}${en ? ': ' : '：'}`), locale);
    assert.ok(text.includes(`${kXyz[0].map(v => v.toFixed(1)).join(', ')}`), 'the candidate coordinate of its first channel');
    // Texts that name the candidate's channel count.
    assert.ok(text.includes(en ? 'Ratio of candidate-8 to standard-64 explained energy' : '这是自定义8与标准64的重建解释率之比'), locale);
    assert.ok(text.includes(en ? 'Primary ink: clean brain truth · Blue: standard-64 reconstruction · Teal: custom-8 reconstruction' : '主色：干净脑真值 · 蓝色：标准64重建 · 绿色：自定义8重建'), locale);
    assert.ok(text.includes(en ? 'Teal: custom-8 explained energy' : '绿色：自定义8解释率'), locale);
    assert.ok(text.includes(en ? '72 electrode values' : '72个电极值'), locale);
    assert.ok(text.includes(en ? "the custom layout's 8-channel average reference" : '接收电位分别采用标准64通道与自定义8通道平均参考'), locale);
    assert.ok(html.includes(`<th>${en ? 'Custom 8' : '自定义8导'}</th>`), locale);
    assert.doesNotMatch(text, /自定义64|custom-64|Custom 64|各自64通道/);
    if (en) noChinese(text, locale);
  }
});

void test('a 64-point result keeps its receiver comparison and texts word for word', () => {
  const { ExperimentResult } = loadUI('features/reception/experiment-result.tsx');
  const full = receptionResult(64);
  for (const locale of ['zh-CN', 'en']) {
    const html = render(ExperimentResult, { result: full, label: 'F64', ar: 90, setAR() {}, cached: true, channelNames: SAVED }, locale);
    const text = visible(html), en = locale === 'en';
    for (const zh of ['自定义64 · 接收', '这是自定义64与标准64的重建解释率之比（标准64记作100%刻度）。绝对重建质量见左侧重建解释率与均方误差；参考线 τ 仅作本场景相对对照标尺。',
      '主色：干净脑真值 · 蓝色：标准64重建 · 绿色：自定义64重建', '蓝色：标准64解释率 · 绿色：自定义64解释率 · 橙色虚线：相对标准64保留率（对照AR阈值线）。',
      '两侧共用固定色标，范围由当前分量的全部预览时间和128个电极值确定。拖动时间或播放同步更新电位；点击电极联动通道，点击黄色源标记联动源波形。',
      '接收电位采用各自64通道平均参考；颜色表示实际电极电位，点间不做场插值。'])
      assert.ok(text.includes(translateText(zh, locale)), zh);
    assert.deepEqual(options(html, 1).slice(0, 2), [translateText('电极1 · 区域1', locale), translateText('电极2 · 区域1', locale)]);
    assert.equal(options(html, 1).length, 64);
    assert.deepEqual(heads(html).map(head => [head.points, head.names]), [[64, null], [64, null]]);
    assert.ok(html.includes(`<th>${translateText('自定义64', locale)}</th>`));
    assert.ok(text.includes(`${translateText('接收电极 1', locale)}${en ? ': ' : '：'}`));
    if (en) noChinese(text, locale);
  }
});

void test('the reconstruction views of a K result stay on the 64 standard positions', () => {
  const { fieldFrames } = loadUI('lib/source-field.ts');
  const { TargetChannelTopography } = loadUI('features/reception/target-channel-topography.tsx');
  const k = receptionResult(8);
  for (const layer of ['brain', 'artifact', 'mixed']) {
    const frames = fieldFrames(k, 'mixed', layer);
    assert.equal(frames.target, false);
    assert.deepEqual(frames.sides.map(side => side.length), [64, 8], layer);
    assert.ok(frames.sides.every(side => side.every(row => row.length === 400)));
  }
  for (const layer of ['reconstruction', 'residual']) {
    const frames = fieldFrames(k, 'mixed', layer);
    assert.equal(frames.target, true);
    assert.deepEqual(frames.sides.map(side => side.length), [64, 64], layer);
  }
  assert.deepEqual(fieldFrames(receptionResult(64), 'mixed', 'brain').sides.map(side => side.length), [64, 64]);
  for (const locale of ['zh-CN', 'en']) {
    const html = render(TargetChannelTopography, { result: k, condition: 'clean', targetChannel: 0, onSelectChannel() {} }, locale), text = visible(html);
    assert.ok(text.includes(locale === 'en' ? 'Custom 8 R²' : '自定义8解释率'), locale);
    assert.doesNotMatch(text, /自定义64|Custom 64/);
    if (locale === 'en') noChinese(text, 'topography');
    const full = visible(render(TargetChannelTopography, { result: receptionResult(64), condition: 'clean', targetChannel: 0, onSelectChannel() {} }, locale));
    assert.ok(full.includes(translateText('自定义64解释率', locale)), locale);
  }
});

void test('the reception page lists layouts of 8 to 64 electrodes and names the selected count in both languages', () => {
  const page = path.join(root, 'features/reception/reception-workspace.tsx'), controller = path.join(root, 'features/reception/use-reception-controller.ts');
  const records = [
    { ...kRecord, id: 'b'.repeat(64) },
    { id: 'c'.repeat(64), dataset_id: 'design_evaluation', status: 'completed', label: 'Ear 12', mode: 'design', region_count: 2, electrode_count: 12 },
    { id: 'd'.repeat(64), dataset_id: 'cache', status: 'completed', label: '2区 · AL + AR · 半径≤35 mm', mode: 'preset', region_count: 2, compatible: true,
      request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'] } },
  ];
  const state = (locale, extra) => ({ tx: value => localize(value, locale), locale, library: { records }, id: '', setId() {}, ready: true, region: 'frontal', setRegion() {},
    waveform: 'burst', setWaveform() {}, scale: 1, setScale() {}, seed: 2026, setSeed() {}, ar: 90, setAR() {}, mode: 'multi_source', setMode() {},
    crossRegions: ['frontal'], setCrossRegions() {}, validSources: true, singleIndex: 0, setSingleIndex() {}, catalog: null, catalogError: '', token: 't',
    fatal: '', setRetry() {}, active: null, submitting: false, lookup: { key: '', message: '' }, error: { key: '', message: '' }, records, selected: undefined,
    key: '', job: null, result: null, returnHref: '/design?ar=90', here: '/reception?ar=90', electrodeCount: null, channelNames: null, namesNotice: '',
    busy: false, submit() {}, cancel() {}, ...extra });
  const renderPage = (locale, extra) => {
    modules.delete(page); modules.set(controller, { exports: { useReceptionController: () => state(locale, extra), running: () => false } });
    try { return render(loadUI('features/reception/reception-workspace.tsx').default, {}, locale); }
    finally { modules.delete(page); modules.delete(controller); }
  };
  const { localizedRecordTitle } = loadUI('lib/i18n/records.ts');
  for (const locale of ['zh-CN', 'en']) {
    const en = locale === 'en';
    const empty = renderPage(locale, {}), text = visible(empty);
    assert.ok(text.includes(en ? 'Choose a computed layout (8–64 electrodes)' : '选择已计算布局（8–64电极）'), locale);
    assert.ok(text.includes(translateText('生成8–64个电极的布局。选择和浏览不会自动开始新仿真。', locale)), locale);
    assert.ok(text.includes(en ? 'the selected 8–64-electrode layout' : '所选8–64电极布局'), locale);
    // The picker offers every listed layout, K ones included.
    for (const record of records) assert.ok(empty.includes(`<option value="${record.id}">`), record.id);
    assert.ok(text.includes(localizedRecordTitle(records[0], locale)), 'the K search layout');
    const k = visible(renderPage(locale, { id: records[0].id, selected: records[0], electrodeCount: 8, result: receptionResult(8), namesNotice: '所选电极名称无法读取，已使用默认10-05名称。' }));
    assert.ok(k.includes(en ? 'the selected 8-electrode layout' : '所选8电极布局'), locale);
    assert.ok(k.includes(translateText('所选电极名称无法读取，已使用默认10-05名称。', locale)), locale);
    // A 64-point page keeps its sentence word for word.
    const full = visible(renderPage(locale, { id: records[2].id, selected: records[2], electrodeCount: 64 }));
    assert.ok(full.includes(translateText('选择已计算布局，再设置脑源位置、波形和干扰。对比标准全头64导与所选64电极布局的接收和重建；本页不重新优化电极位置。', locale)), locale);
    assert.ok(!full.includes(translateText('所选电极名称无法读取，已使用默认10-05名称。', locale)));
    // A historical search's warning names its own point count, word for word at 64 (slice 8 review).
    const historical = (record, count) => visible(renderPage(locale, { id: record.id, selected: { ...record, compatible: false }, electrodeCount: count }));
    const old64 = historical(records[2], 64), old8 = historical(records[0], 8);
    assert.ok(old64.includes(translateText('历史布局：沿用该记录的原始64点坐标进行源场景对照。其计算版本与当前布局搜索不同，本页不重新检验当前表面准入或区域分离条件；结果归属于原坐标协议。', locale)), locale);
    assert.ok(old8.includes(en ? "Historical layout: source scenarios are compared using the record's original 8 coordinates." : '历史布局：沿用该记录的原始8点坐标进行源场景对照。'), locale);
    assert.doesNotMatch(old8, /原始64点坐标|original 64 coordinates/);
    assert.doesNotMatch(visible(renderPage(locale, { id: records[0].id, selected: { ...records[0], compatible: true }, electrodeCount: 8 })), /历史布局：|Historical layout:/);
    if (en) for (const html of [text, k, full, old64, old8]) assert.doesNotMatch(html.replace(/2区 · [^<]*?mm/g, ''), /[㐀-鿿]/);
  }
});

void test('a K scene\'s JSON export carries its channel names, and a 64-point export keeps its bytes', () => {
  const k = receptionResult(8), full = receptionResult(64);
  const exported = JSON.parse(receptionResultJSON(k, SAVED));
  assert.deepEqual(exported.electrode_names, SAVED);
  const { electrode_names: _names, ...rest } = exported;
  assert.deepEqual(rest, JSON.parse(JSON.stringify(k)));
  assert.equal(receptionResultJSON(k, null), JSON.stringify(k));
  assert.equal(receptionResultJSON(full, null), JSON.stringify(full));
  assert.equal(receptionResultJSON(full, Array.from({ length: 64 }, (_, i) => 'N' + i)), JSON.stringify(full));
});

void test('a project\'s K signal entry opens in its snapshot viewer with the candidate\'s channels and default names', () => {
  const { ProjectSnapshotViewer } = loadUI('features/projects/project-snapshot-viewer.tsx');
  const sourceId = 'f'.repeat(64), entry = { id: 's', kind: 'source', title: 'K8 signal', record_id: sourceId, summary: { mode: 'single_source', source_index: 3, seed: 2026 } };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(ProjectSnapshotViewer, { entry, snapshot: { schema: 'research-project-snapshot/1', kind: 'source', record_id: sourceId, payload: receptionResult(8) } }, locale);
    assert.ok(visible(html).includes(locale === 'en' ? 'Custom 8 · Received signal' : '自定义8 · 接收'));
    assert.deepEqual(options(html, 1), LABELS.map((name, i) => namedChannelLabel(name, kRegions[i], locale)));
    assert.deepEqual(heads(html)[1].names, LABELS);
  }
});

// A delivery of one signal entry, built from the reader fixture of tests/service/fixtures/delivery.
const sha = value => createHash('sha256').update(value).digest('hex');
function sourceDelivery(payload) {
  const bundle = JSON.parse(fs.readFileSync(path.resolve(root, '../tests/service/fixtures/delivery/reader.json'), 'utf8'));
  const sourceId = 'f'.repeat(64), record = bundle.records[0];
  Object.assign(record, { kind: 'source', record_id: sourceId, title: 'K signal', summary: { mode: 'single_source', source_index: 3, seed: 2026 } });
  delete record.annotation_id;
  const file = bundle.files.find(f => f.path === record.path);
  file.content = JSON.stringify({ schema: 'research-project-snapshot/1', kind: 'source', record_id: sourceId, payload });
  for (const f of bundle.files) { f.size_bytes = Buffer.byteLength(f.content); f.sha256 = sha(f.content); }
  record.snapshot_sha256 = file.sha256;
  const { manifest_sha256: _checksum, files, ...metadata } = bundle;
  bundle.manifest_sha256 = sha(JSON.stringify({ ...metadata, files: files.map(({ content: _content, ...rest }) => rest) }));
  return JSON.stringify(bundle);
}

void test('a delivery opens a K signal entry received on its own channels and refuses a malformed one', async () => {
  for (const points of [8, 63, 64]) {
    const payload = points === 63 ? (() => {
      const r = receptionResult(64);
      r.layout = { ...r.layout, xyzMm: r.layout.xyzMm.slice(0, 63), regionIndices: r.layout.regionIndices.slice(0, 63) };
      for (const key of ['brain_uv', 'ecg_uv', 'eog_uv', 'noise_uv']) r.waveforms.candidate[key] = r.waveforms.candidate[key].slice(0, 63);
      r.protocol = { physical_electrode_count: 63, independent_reference_dimensions: 62 };
      return r;
    })() : receptionResult(points);
    const opened = await openResearchDelivery(sourceDelivery(payload));
    assert.deepEqual(opened.entries[0].snapshot.payload, JSON.parse(JSON.stringify(payload)), String(points));
    // The same result as 1.0 writes it (`source-reception-v2/2`, phase 4, slice 14).
    const named = { ...payload, schema_version: 'source-reception-v2/2' };
    assert.deepEqual((await openResearchDelivery(sourceDelivery(named))).entries[0].snapshot.payload, JSON.parse(JSON.stringify(named)), `${points} at 1.0`);
  }
  const malformed = [
    ['protocol count', r => { r.protocol.physical_electrode_count = 64; }],
    ['reference dimensions', r => { r.protocol.independent_reference_dimensions = 8; }],
    ['no protocol', r => { delete r.protocol; }],
    ['received rows', r => { r.waveforms.candidate.brain_uv = rows(64, 1); }],
    ['received samples', r => { r.waveforms.candidate.noise_uv[0] = r.waveforms.candidate.noise_uv[0].slice(1); }],
    ['nonfinite received value', r => { r.waveforms.candidate.ecg_uv[2][5] = null; }],
    ['reconstruction rows', r => { r.waveforms.candidate.reconstructed_brain_uv = rows(8, 1); }],
    ['standard64 rows', r => { r.waveforms.baseline.brain_uv = rows(8, 1); }],
    ['region count', r => { r.layout.regionIndices = r.layout.regionIndices.slice(1); }],
    ['version 1', r => { r.schema_version = 'source-reception/1'; }],
    ['version 1 at 1.0', r => { r.schema_version = 'source-reception-v1/2'; }],
    ['a version never written', r => { r.schema_version = 'source-reception-v2/3'; }],
    ['7 points', r => {
      r.layout = { ...r.layout, xyzMm: r.layout.xyzMm.slice(0, 7), regionIndices: r.layout.regionIndices.slice(0, 7) };
      for (const key of ['brain_uv', 'ecg_uv', 'eog_uv', 'noise_uv']) r.waveforms.candidate[key] = r.waveforms.candidate[key].slice(0, 7);
      r.protocol = { physical_electrode_count: 7, independent_reference_dimensions: 6 };
    }],
  ];
  for (const [name, mutate] of malformed) {
    const payload = receptionResult(8); mutate(payload);
    await assert.rejects(openResearchDelivery(sourceDelivery(payload)), /交付信号结果格式无效/, name);
  }
});

void test('packSourceResult packs waveforms into a single Float64Array slab while preserving UI rendering, fieldFrames and the exact JSON export', () => {
  const {
    COMPONENT_KEYS,
    PackedWaveformRow,
    combinedTrace,
    isPackedSourceResult,
    packSourceResult,
  } = loadUI('lib/source-reception.ts');
  const { fieldFrames } = loadUI('lib/source-field.ts');
  const { peakSourceTime } = loadUI('features/reception/result-view-model.ts');
  const { ExperimentResult } = loadUI('features/reception/experiment-result.tsx');

  for (const points of [8, 64]) {
    const raw = receptionResult(points);
    assert.equal(isPackedSourceResult(raw), false);
    const packed = packSourceResult(raw);
    assert.equal(isPackedSourceResult(packed), true);
    assert.equal(packSourceResult(packed), packed);
    assert.equal(Array.isArray(packed.waveforms.time_s), true);

    const slab = packed.waveforms.baseline.brain_uv[0].buffer;
    const expectedFloats =
      (raw.waveforms.source_nam.length + 2 + 8 * 64 + 4 * points + 4 * 64) * 400;
    assert.equal(slab.byteLength, expectedFloats * 8);
    if (points === 64) assert.equal(slab.byteLength, 3_286_400);

    for (const row of packed.waveforms.source_nam) {
      assert.ok(row instanceof Float64Array && row instanceof PackedWaveformRow);
      assert.equal(row.buffer, slab);
    }
    assert.equal(packed.waveforms.ecg_latent.buffer, slab);
    assert.equal(packed.waveforms.eog_latent.buffer, slab);
    for (const side of ['baseline', 'candidate']) {
      for (const key of COMPONENT_KEYS) {
        for (const row of packed.waveforms[side][key]) {
          assert.ok(row instanceof Float64Array && row instanceof PackedWaveformRow);
          assert.equal(row.buffer, slab);
        }
      }
    }

    assert.equal(peakSourceTime(packed.waveforms), peakSourceTime(raw.waveforms));
    const tracePacked = combinedTrace(packed.waveforms.candidate, 0, 'mixed', false);
    const traceRaw = combinedTrace(raw.waveforms.candidate, 0, 'mixed', false);
    assert.equal(tracePacked.length, 400);
    for (let t = 0; t < 400; t++) {
      assert.equal(tracePacked[t].mixed, traceRaw[t].mixed);
    }

    for (const layer of ['brain', 'artifact', 'mixed', 'reconstruction', 'residual']) {
      const fp = fieldFrames(packed, 'mixed', layer);
      const fr = fieldFrames(raw, 'mixed', layer);
      assert.equal(fp.target, fr.target);
      assert.equal(fp.limit, fr.limit);
      const frameSlab = fp.sides[0][0].buffer;
      assert.equal(fp.sides[1].at(-1).buffer, frameSlab);
      for (let s = 0; s < 2; s++) {
        for (let ch = 0; ch < fp.sides[s].length; ch++) {
          for (let t = 0; t < 400; t += 37) {
            assert.equal(fp.sides[s][ch][t], fr.sides[s][ch][t]);
          }
        }
      }
    }

    // JSON export via receptionResultJSON / PackedWaveformRow.toJSON produces genuine JSON arrays, never {"0":...}.
    const exported = JSON.parse(receptionResultJSON(packed, points < 64 ? SAVED : null));
    assert.equal(Array.isArray(exported.waveforms.baseline.brain_uv[0]), true);
    assert.equal(exported.waveforms.candidate.brain_uv.length, points);
    if (points < 64) assert.deepEqual(exported.electrode_names, SAVED);
    // Packing keeps every float64 and every key in place: the export is the result's own JSON text, byte for byte.
    assert.equal(JSON.stringify(packed), JSON.stringify(raw));
    assert.equal(receptionResultJSON(packed, points < 64 ? SAVED : null), receptionResultJSON(raw, points < 64 ? SAVED : null));

    // Full SSR markup matches between packed and raw SourceResult.
    const htmlPacked = render(ExperimentResult, { result: packed, label: 'P', ar: 90, setAR() {}, cached: true, channelNames: SAVED }, 'zh-CN');
    const htmlRaw = render(ExperimentResult, { result: raw, label: 'P', ar: 90, setAR() {}, cached: true, channelNames: SAVED }, 'zh-CN');
    assert.equal(visible(htmlPacked), visible(htmlRaw));
  }
});

void test('ProjectSnapshotViewer accepts snapshotJson and packs source waveforms without losing a float64 of the export', () => {
  const { ProjectSnapshotViewer } = loadUI('features/projects/project-snapshot-viewer.tsx');
  const experiment = loadUI('features/reception/experiment-result.tsx');
  const { isPackedSourceResult } = loadUI('lib/source-reception.ts');
  const sourceId = 'f'.repeat(64), entry = { id: 's', kind: 'source', title: 'K8 signal', record_id: sourceId, summary: { mode: 'single_source', source_index: 3, seed: 2026 } };
  const payload = receptionResult(8), snapshot = { schema: 'research-project-snapshot/1', kind: 'source', record_id: sourceId, payload };
  const snapshotJson = JSON.stringify(snapshot);
  // The saved text shows the same view as the parsed snapshot, in both languages.
  for (const locale of ['zh-CN', 'en'])
    assert.equal(visible(render(ProjectSnapshotViewer, { entry, snapshotJson }, locale)), visible(render(ProjectSnapshotViewer, { entry, snapshot }, locale)));
  // The result view gets the packed waveforms, which keep every float64, so its export is the saved payload.
  const original = experiment.ExperimentResult, seen = [];
  experiment.ExperimentResult = props => { seen.push(props); return null; };
  try { render(ProjectSnapshotViewer, { entry, snapshotJson }, 'en'); }
  finally { experiment.ExperimentResult = original; }
  assert.equal(seen.length, 1);
  const [props] = seen, exact = payload.waveforms.candidate.brain_uv[0][1];
  assert.equal(props.archived, true);
  assert.equal(isPackedSourceResult(props.result), true);
  assert.notEqual(Math.fround(exact), exact);
  assert.equal(props.result.waveforms.candidate.brain_uv[0][1], exact);
  assert.equal(receptionResultJSON(props.result, SAVED), JSON.stringify({ ...payload, electrode_names: SAVED }));
});
