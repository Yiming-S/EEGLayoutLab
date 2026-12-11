/**
 * Plan 0005 slice 14 in the interface: the personal heads of a workspace as the service lists them
 * (`/api/personal-heads`), the requests the client sends (the raw scan with the session token, the octet-stream type
 * and the percent-encoded name), the head lists of studies with the ready personal heads after the packages and their
 * labels display-only (decision L1), the build's stages, steps, progress and requirements, the section on /robustness
 * in both languages, and the English of every service message of the build.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import * as heads from '../lib/personal-heads.ts';
import * as client from '../client/personal-heads.ts';
import { ApiError } from '../client/task-client.ts';
import { translateText } from '../lib/i18n/core.ts';
import { validateDesign } from '../lib/design-decision.ts';
import { mappedDistanceText, personalMappedSpacing } from '../lib/mapped-layout-spacing.ts';
import { headEvaluationBody } from '../lib/nearest-heads.ts';
import { PERSONAL_LAYOUT_COUNTS, PERSONAL_LAYOUT_DEFAULT_COUNT, personalLayoutPreset } from '../lib/personal-layout-presets.ts';
import catalog from '../lib/i18n/catalog.json' with { type: 'json' };

const root = path.resolve(import.meta.dirname, '..');
const repository = path.resolve(root, '..');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;

// Compile interface modules in memory for static rendering, as check-nearest-heads.mjs does.
const modules = new Map();
function loadUI(file) {
  let target = path.resolve(root, file);
  if (!fs.existsSync(target)) target = ['.tsx', '.ts', '.json'].map(e => target + e).find(p => fs.existsSync(p));
  if (!target) throw new Error('Fixture module not found: ' + file);
  if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
  if (modules.has(target)) return modules.get(target).exports;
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
const { LanguageProvider } = loadUI('components/language-provider.tsx');
const section = loadUI('features/robustness/personal-heads-section.tsx');
const { PersonalLayoutCheckResult } = loadUI('features/robustness/personal-layout-preset-check.tsx');
const render = (component, props, locale) =>
  renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const entities = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'" };
const text = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ' ').replaceAll('简体中文', '')
  .replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');
const python = file => fs.readFileSync(path.join(repository, file), 'utf8');
const cardOf = (html, id) => html.match(new RegExp(`<article[^>]*data-personal-head="${id}"[^>]*>[\\s\\S]*?</article>`))?.[0] ?? null;
const disabled = (html, marker) => /\sdisabled=""/.test(html.match(new RegExp(`<button[^>]*${marker}[^>]*>`))[0]);

// --- Fixtures -------------------------------------------------------------------------------------------------------

const ID = { draft: 'personal-0a1b2c3d4e5f', running: 'personal-1a1b2c3d4e5f', cancelling: 'personal-2a1b2c3d4e5f', failed: 'personal-3a1b2c3d4e5f',
  cancelled: 'personal-4a1b2c3d4e5f', ready: 'personal-5a1b2c3d4e5f', older: 'personal-6a1b2c3d4e5f', unreadable: 'personal-7a1b2c3d4e5f' };
const at = minute => `2026-11-30T10:${String(minute).padStart(2, '0')}:00.000Z`;
const T1 = { file: 't1.nii.gz', name: 'IXI002-Guys-0828-T1.nii.gz', bytes: 9876543, sha256: '71c5d110'.padEnd(64, 'a'), format: 'nifti1', gzip: true,
  shape: [256, 256, 150], voxel_mm: [0.9375, 0.9375, 1.2], datatype: 'int16' };
const T2 = { ...T1, file: 't2.nii.gz', name: 'IXI002-Guys-0828-T2.nii.gz', sha256: '4aef3c68'.padEnd(64, 'b'), shape: [256, 256, 130], voxel_mm: [0.9375, 0.9375, 1.25] };
const PACKAGE = { package_sha256: 'c'.repeat(64), table_id: 'd'.repeat(64), table_manifest_sha256: 'e'.repeat(64), gauge_node_one_based: 257502,
  eligible_vertices: 32176, vertices: 41000, table_rows: 32176, source_qa_fallback_max_mm: 1.234, reference_projection_max_mm: 2.5,
  reference_minimum_spacing_mm: 9.876, same_subject_as_ernie: false, charm_forceqform: true, simnibs: '4.6.0' };
const MEASUREMENTS = { circumference_mm: 559.0377263771774, cephalic_index: 82.16286422070289, length_mm: 188.9, breadth_mm: 155.2 };
const buildOf = (stage, step, progress, extra = {}) => ({ attempt: 1, stage, step, step_detail: null, stage_progress: 0.5, progress, started_at: at(0),
  stage_started_at: at(5), forceqform: false, check: null, stages: {}, ...extra });
const record = (status, id, extra = {}) => ({ id, label: `${status} head`, status, created_at: at(Object.values(ID).indexOf(id)), updated_at: at(30),
  finished_at: null, scans: { t1: T1, t2: null }, build: null, error: null, package: null, measurements: null, disk_bytes: null, ...extra });
const C2 = 'T1 的 qform 与 sform 相差 0.01，超过舍入误差；请在影像软件中使两者一致后重新上传';
const F1 = 'charm 在皮层表面阶段失败（退出码 1）；文件已保留，可以继续构建或查看日志';
const RAW = {
  schema: 'eeglayoutlab-personal-heads/1',
  requirements: [
    { id: 'platform', ok: true, value: 'darwin' }, { id: 'rosetta', ok: true }, { id: 'runtime', ok: true }, { id: 'ernie', ok: true },
    { id: 'paths', ok: true }, { id: 'memory', ok: true, value: 52.4 }, { id: 'disk', ok: true, value: 231.8 },
  ],
  active: ID.running,
  heads: [
    record('draft', ID.draft, { error: { stage: 'check', code: 'qform', message: C2, detail: null, log: 'logs/check.log' } }),
    record('running', ID.running, { scans: { t1: T1, t2: T2 }, build: buildOf('charm', 'surfaces', 0.35) }),
    record('cancelling', ID.cancelling, { build: buildOf('table', 'source_solves', 0.8, { step_detail: { completed: 3200, total: 4352 } }) }),
    record('failed', ID.failed, { build: buildOf('charm', 'surfaces', 0.3),
      error: { stage: 'charm', code: 'charm', message: F1, detail: 'charm failed with exit code 1', log: 'logs/package.log' } }),
    record('cancelled', ID.cancelled, { build: buildOf('table', 'nodes', 0.75) }),
    record('ready', ID.ready, { label: 'IXI002 rebuild', finished_at: at(55), scans: { t1: T1, t2: T2 }, build: buildOf('verify', null, 1), package: PACKAGE,
      measurements: MEASUREMENTS, disk_bytes: 2040109465 }),
    record('ready', ID.older, { label: '受试者甲', finished_at: at(50) }),
    { id: ID.unreadable, status: 'unreadable' },
  ],
};
const LISTING = heads.parsePersonalHeads(RAW);
const named = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Eight-channel fixture',
  xyz_mm: [[-70, 10, 20], [-72, -10, 10], [-65, -30, 5], [-55, -50, 0], [70, 10, 20], [72, -10, 10], [65, -30, 5], [55, -50, 0]],
  region_indices: [0, 0, 0, 0, 1, 1, 1, 1] };

// --- The listing ----------------------------------------------------------------------------------------------------

void test('the service listing is read in its own schema, with every status of a record and damaged rows', () => {
  assert.ok(LISTING);
  assert.equal(LISTING.active, ID.running);
  assert.deepEqual(LISTING.heads.map(head => head.status), ['draft', 'running', 'cancelling', 'failed', 'cancelled', 'ready', 'ready', 'unreadable']);
  // The platform row's value is the system's name, not a number: the row is still read.
  assert.deepEqual(LISTING.requirements[0], { id: 'platform', ok: true, value: null, message: null });
  assert.deepEqual(LISTING.requirements.find(row => row.id === 'memory'), { id: 'memory', ok: true, value: 52.4, message: null });
  const draft = LISTING.heads[0], ready = LISTING.heads[5];
  assert.deepEqual(draft.scans, { t1: T1, t2: null });
  assert.deepEqual(draft.error, { stage: 'check', code: 'qform', message: C2, detail: null, log: 'logs/check.log' });
  assert.equal(ready.package.eligible_vertices, 32176);
  assert.equal(ready.package.charm_forceqform, true);
  assert.deepEqual(ready.measurements, MEASUREMENTS);
  assert.equal(LISTING.heads[2].build.step_detail.total, 4352);
  // The view leaves out `revision` and `build.process`; a record carrying them is still read, without them.
  const withProcess = heads.parsePersonalHead({ ...RAW.heads[1], revision: 4, build: { ...RAW.heads[1].build, process: { pid: 1 } } });
  assert.equal('revision' in withProcess, false);
  assert.equal('process' in withProcess.build, false);
  // A scan without its original name shows its stored file name.
  assert.equal(heads.parsePersonalHead(record('draft', ID.draft, { scans: { t1: { ...T1, name: null }, t2: null } })).scans.t1.name, 't1.nii.gz');
  // A row with a personal id but an unknown status or no label is shown as damaged, so that it can be deleted.
  for (const row of [{ id: ID.unreadable, status: 'unreadable' }, { ...record('draft', ID.unreadable), status: 'built' }, { ...record('draft', ID.unreadable), label: '' }]) {
    const parsed = heads.parsePersonalHead(row);
    assert.equal(parsed.status, 'unreadable', JSON.stringify(row));
    assert.equal(parsed.build, null);
  }
  assert.equal(heads.parsePersonalHead(RAW.heads[0], ID.ready), null);
  // Anything else is not the listing.
  for (const broken of [
    { ...RAW, schema: 'eeglayoutlab-personal-heads/2' },
    { ...RAW, heads: [...RAW.heads, { id: 'ixi002', status: 'ready', label: 'x' }] },
    { ...RAW, heads: [{ ...RAW.heads[0], id: 'personal-0A1B2C3D4E5F' }] },
    { ...RAW, requirements: [{ id: 'memory', ok: 'yes' }] },
    { ...RAW, requirements: null },
    { ...RAW, active: 'ixi002' },
    null, [],
  ]) assert.equal(heads.parsePersonalHeads(broken), null, JSON.stringify(broken)?.slice(0, 80));
  assert.equal(heads.parsePersonalHeads({ ...RAW, active: null }).active, null);
  // The id is personal- and 12 lower-case hex digits, as in the service.
  for (const [value, personal] of [[ID.draft, true], ['personal-0a1b2c3d4e5', false], ['personal-0a1b2c3d4e5f0', false], ['ixi002', false], [null, false]])
    assert.equal(heads.isPersonalHeadId(value), personal, String(value));
  assert.equal(heads.PERSONAL_HEAD_ID.source, '^personal-[0-9a-f]{12}$');
  assert.match(python('src/eeglayoutlab/jobs/personal_heads.py'), /^PERSONAL_HEAD_ID = re\.compile\(r'personal-\[0-9a-f\]\{12\}'\)$/m);
});

void test('the head lists of studies take the packages first, then the ready personal heads oldest first, each id once', () => {
  const packages = [{ head_id: 'ernie_xh', dataset: 'SimNIBS example dataset v4.1', subject: 'ernie' }, { head_id: 'ixi002', dataset: 'IXI', subject: 'IXI002' }];
  // The listing is newest first; the older ready head was created earlier (its id sorts later in the fixture's minutes).
  const ready = heads.readyHeadEntries(LISTING.heads);
  assert.deepEqual(ready.map(entry => entry.head_id), [ID.ready, ID.older]);
  assert.deepEqual(ready[0], { head_id: ID.ready, dataset: '', subject: '', personal: true, label: 'IXI002 rebuild' });
  const reordered = [{ ...LISTING.heads[5], created_at: at(59) }, ...LISTING.heads.slice(6)];
  assert.deepEqual(heads.readyHeadEntries(reordered).map(entry => entry.head_id), [ID.older, ID.ready]);
  const merged = heads.mergeHeadLists(packages, LISTING.heads);
  assert.deepEqual(merged.map(entry => entry.head_id), ['ernie_xh', 'ixi002', ID.ready, ID.older]);
  // Drafts, builds, failures and damaged records are never offered; an id is offered once.
  assert.deepEqual(heads.mergeHeadLists([...packages, packages[1]], [...LISTING.heads, LISTING.heads[5]]).map(entry => entry.head_id),
    ['ernie_xh', 'ixi002', ID.ready, ID.older]);
  assert.deepEqual(heads.mergeHeadLists(packages, []), packages);
  assert.deepEqual(heads.mergeHeadLists([], LISTING.heads).map(entry => entry.head_id), [ID.ready, ID.older]);
  // The labels of the study detail: every readable head with a label, no damaged record.
  const labels = heads.personalHeadLabels(LISTING.heads);
  assert.equal(labels.get(ID.ready), 'IXI002 rebuild');
  assert.equal(labels.get(ID.draft), 'draft head');
  assert.equal(labels.has(ID.unreadable), false);
  // A personal head's evaluation is the slice 3 request with its id: no label, nothing of the workspace.
  const design = validateDesign(named);
  const body = headEvaluationBody(design, ID.ready, 4);
  assert.equal((body.request ?? body).head_id, ID.ready);
  assert.doesNotMatch(JSON.stringify(body), /rebuild|label|heads\//);
});

void test('a head option names a personal head by its label and tag in both languages, and a package as before', () => {
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    assert.equal(heads.headOptionText({ head_id: 'ixi002', dataset: 'IXI', subject: 'IXI002' }, tr), 'ixi002 · IXI');
    assert.equal(heads.headOptionText({ head_id: 'ixi002', dataset: '', subject: '' }, tr), 'ixi002');
    // The label is the user's own text, never translated (a Chinese label stays Chinese in English).
    assert.equal(heads.headOptionText({ head_id: ID.older, dataset: '', subject: '', personal: true, label: '受试者甲' }, tr),
      locale === 'en' ? '受试者甲 · personal head' : '受试者甲 · 个人头模');
    assert.equal(heads.headOptionText({ head_id: ID.ready, dataset: '', subject: '', personal: true, label: '头模 A' }, tr),
      locale === 'en' ? '头模 A · personal head' : '头模 A · 个人头模');
  }
});

void test('a heads study offers the ready personal heads by label and its detail shows a label beside the id the request names', () => {
  const { StudyDraftSection } = loadUI('features/robustness/study-draft-section.tsx');
  const { StudyDetailSection } = loadUI('features/robustness/study-detail-section.tsx');
  const packages = [{ head_id: 'ixi002', dataset: 'IXI', subject: 'IXI002' }];
  const merged = heads.mergeHeadLists(packages, LISTING.heads);
  const draft = extra => ({ input: { design: validateDesign(named), title: 'K study', setTitle() {}, chooseDesign() {}, readFile: async () => {}, error: '', loading: false },
    disabled: false, busy: false, protocol: 'heads', setProtocol() {}, cases: [{ seed: '42', radius: '6', head: ID.ready }], setCases() {}, batchStartSeed: '42',
    setBatchStartSeed() {}, noiseModelId: 'iid', setNoiseModelId() {}, scenarioId: '', setScenarioId() {}, notes: '', setNotes() {}, heads: merged,
    headsError: '', setHeadsError() {}, formError: '', setFormError() {}, onCreate: async () => {}, ...extra });
  const request = (head_id) => ({ action: 'evaluate', design: { xyz_mm: named.xyz_mm, region_indices: named.region_indices }, radius_mm: 6, seed: 42, head_id });
  const study = { schema: 'eeg-robustness-study/1', id: '18358bf4-143e-4431-8456-b99328462b37', title: 'Heads study', notes: '', protocol: 'heads', status: 'running',
    revision: 2, created_at: at(0), updated_at: at(1), design: { name: named.name, xyz_mm: named.xyz_mm, region_indices: named.region_indices }, annotation: {},
    cases: [ID.ready, 'ixi002', 'personal-9f9f9f9f9f9f'].map((head_id, index) => ({ index, request: request(head_id), key: String(index).repeat(64), status: 'pending',
      receipt_id: null, error: null, summary: null })),
    aggregation: { protocol: 'heads', case_count: 3, completed_cases: 0, failed_cases: 0, cancelled_cases: 0, pending_cases: 3, quantile_method: 'type7_linear',
      interpretation: 'cross_head_empirical_cases', groups: [] } };
  const detail = labels => ({ study, disabled: false, controller: { act: async () => {}, busy: false, reload() {}, connection: 'connected' },
    exporting: { busy: false, error: '', run: async () => {} }, personalLabels: labels });
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(StudyDraftSection, draft(), locale);
    const options = [...html.matchAll(/<option value="([^"]*)"[^>]*>([^<]*)<\/option>/g)].filter(match => match[1] === 'ixi002' || match[1].startsWith('personal-'))
      .map(match => [match[1], match[2].replace(/&#x27;/g, "'")]);
    assert.deepEqual(options, [['ixi002', 'ixi002 · IXI'], [ID.ready, `IXI002 rebuild · ${tr('个人头模')}`], [ID.older, `受试者甲 · ${tr('个人头模')}`]], locale);
    // A failed personal list leaves the packages and says so, with a way to read the lists again.
    const failed = text(render(StudyDraftSection, draft({ heads: packages, personalHeadsError: client.PERSONAL_HEADS_UNREADABLE, onReloadHeads() {} }), locale));
    assert.ok(failed.includes(tr('个人头模列表读取失败')), locale);
    assert.ok(failed.includes(tr('重新读取头模列表')), locale);
    if (locale === 'en') assert.doesNotMatch(failed, CHINESE);
    // The detail names a known personal head by its label beside its id; an unknown one (deleted) by its id alone.
    const shown = render(StudyDetailSection, detail(heads.personalHeadLabels(LISTING.heads)), locale);
    const cell = id => shown.match(new RegExp(`<td[^>]*data-study-case-head="${id}"[^>]*>([\\s\\S]*?)</td>`))[1];
    assert.match(cell(ID.ready), /data-study-case-head-label="true">IXI002 rebuild<\/span>/);
    assert.ok(cell(ID.ready).includes(ID.ready));
    assert.equal(cell('ixi002'), 'ixi002');
    assert.equal(cell('personal-9f9f9f9f9f9f'), 'personal-9f9f9f9f9f9f');
    if (locale === 'en') assert.doesNotMatch(text(shown).replace('IXI002 rebuild', ''), CHINESE);
    // Without the list the ids are shown as before.
    assert.equal(render(StudyDetailSection, detail(undefined), locale).match(new RegExp(`data-study-case-head="${ID.ready}"[^>]*>([^<]*)</td>`))[1], ID.ready);
  }
});

// --- Stages, steps, progress, requirements ----------------------------------------------------------------------------

void test('stages, steps, progress, elapsed time and the requirement rows read in both languages, and only a build is polled', () => {
  const en = value => translateText(value, 'en');
  assert.deepEqual(heads.BUILD_STAGES.map(stage => en(heads.stageLabel(stage))),
    ['Checking the scans', 'charm segmentation and mesh', 'Head package', 'Scalp-node table', 'Verification']);
  assert.equal(heads.stageLabel(null), null);
  assert.equal(heads.stageLabel('later'), 'later');
  const steps = { registration: 'registration', segmentation: 'segmentation', surfaces: 'cortical surfaces', mesh: 'mesh', mesh_postprocess: 'mesh post-processing',
    scalp: 'scalp', admissibility: 'placeable area', admissibility_start: 'placeable area', sources: 'cortical sources', sources_start: 'cortical sources',
    source_qa: 'source check', source_qa_start: 'source check', mapping: 'reference mapping', mapping_start: 'reference mapping' };
  for (const [step, english] of Object.entries(steps)) assert.equal(en(heads.stepLabel({ step, step_detail: null })), english, step);
  // The table's solves: one per cortical source (the service's reciprocal build), or one per table node (a node-load build).
  assert.equal(heads.stepLabel({ step: 'source_solves', step_detail: { completed: 3200, total: 4352 } }), '求解源点 3200/4352');
  assert.equal(en(heads.stepLabel({ step: 'source_solves', step_detail: { completed: 3200, total: 4352 } })), 'solving sources 3200/4352');
  assert.equal(heads.stepLabel({ step: 'nodes', step_detail: { completed: 12000, total: 32176 } }), '求解节点 12000/32176');
  assert.equal(en(heads.stepLabel({ step: 'nodes', step_detail: { completed: 12000, total: 32176 } })), 'solving nodes 12000/32176');
  for (const step of [null, 'source_solves', 'nodes', 'inputs', 'published', 'unknown']) assert.equal(heads.stepLabel({ step, step_detail: null }), null, String(step));
  assert.deepEqual(Object.values(heads.STAGE_WEIGHTS).reduce((sum, weight) => sum + weight, 0).toFixed(12), '1.000000000000');
  // Progress in whole percent, monotone with the service's fraction; a ready head is complete.
  assert.equal(heads.progressPercent(LISTING.heads[1]), 35);
  assert.equal(heads.progressPercent({ status: 'running', build: { progress: 0.999 } }), 99);
  assert.equal(heads.progressPercent({ status: 'running', build: { progress: 1.5 } }), 100);
  assert.equal(heads.progressPercent({ status: 'running', build: { progress: null } }), 0);
  assert.equal(heads.progressPercent({ status: 'draft', build: null }), null);
  assert.equal(heads.progressPercent({ status: 'ready', build: null }), 100);
  assert.equal(heads.elapsedText(at(0), Date.parse(at(0)) + 3723000), '1:02:03');
  assert.equal(heads.elapsedText(at(0), Date.parse(at(0)) - 5000), '0:00:00');
  assert.equal(heads.elapsedText(null, 0), '—');
  assert.equal(en(section.elapsedNote('0:42:10')), '0:42:10 elapsed · usually about 45 minutes in all');
  assert.equal(heads.formatBytes(2040109465), '1.90 GiB');
  assert.equal(heads.formatBytes(743 * 2 ** 20), '743.0 MiB');
  assert.equal(heads.scanSummary(T1), '256×256×150 · 0.9375×0.9375×1.2 mm · int16');
  // The rows: name and value, and the refusal of a failing one, in both languages; the first refusal blocks a build.
  const requirements = [
    { id: 'platform', ok: true, value: null, message: null }, { id: 'rosetta', ok: false, value: null, message: '构建需要 Rosetta 2 来运行 SimNIBS 自带的 x86_64 程序；请运行 softwareupdate --install-rosetta --agree-to-license 后重试' },
    { id: 'runtime', ok: true, value: null, message: null }, { id: 'ernie', ok: true, value: null, message: null }, { id: 'paths', ok: true, value: null, message: null },
    { id: 'memory', ok: false, value: 36.3, message: '可用内存 36.3 GiB，低于构建所需的 48 GiB；请关闭其他程序后重试' }, { id: 'disk', ok: true, value: 231.8, message: null },
    { id: 'service', ok: false, value: null, message: '服务以只读缓存模式运行，不能构建个人头模' },
  ];
  const rows = heads.requirementRows(requirements, en);
  assert.deepEqual(rows.map(row => row.label), ['macOS', 'Rosetta 2', 'SimNIBS 4.6.0 runtime', "Ernie's MNI transforms", 'Paths without spaces',
    'Available memory 36.3 GiB (≥ 48 GiB needed)', 'Free disk 231.8 GiB (≥ 6 GiB needed)', 'The service runs in cache-only mode and cannot build personal heads']);
  assert.deepEqual(rows.map(row => row.ok), [true, false, true, true, true, false, true, false]);
  assert.equal(rows[5].message, '36.3 GiB of memory is available, below the 48 GiB the build needs; close other programs and try again');
  assert.equal(rows[7].message, null);
  for (const row of rows) assert.doesNotMatch(`${row.label} ${row.message ?? ''}`, CHINESE, row.id);
  assert.deepEqual(heads.requirementRows(requirements, value => value).map(row => row.label).slice(5, 7), ['可用内存 36.3 GiB（需要 ≥ 48 GiB）', '磁盘剩余 231.8 GiB（需要 ≥ 6 GiB）']);
  assert.equal(heads.memoryRequirementLabel(null), '可用内存 — GiB（需要 ≥ 48 GiB）');
  assert.equal(heads.requirementRefusal(requirements), requirements[1].message);
  assert.equal(heads.requirementRefusal(requirements.map(row => ({ ...row, ok: true }))), null);
  // A draft builds with a T1, no other build and every requirement met; a failed or cancelled build resumes likewise.
  const ok = LISTING.requirements, draft = LISTING.heads[0], failed = LISTING.heads[3];
  assert.equal(heads.buildRefusal(draft, { requirements: ok, active: null }), null);
  assert.equal(heads.buildRefusal(draft, { requirements: ok, active: ID.running }), heads.ANOTHER_BUILD);
  assert.equal(heads.buildRefusal({ ...draft, scans: { t1: null, t2: T2 } }, { requirements: ok, active: null }), heads.T1_MISSING);
  assert.equal(heads.buildRefusal(draft, { requirements, active: null }), requirements[1].message);
  assert.equal(heads.buildRefusal(failed, { requirements: ok, active: null }), null);
  assert.equal(heads.resumeRefusal(failed, { requirements: ok, active: null }), null);
  assert.equal(heads.resumeRefusal(failed, { requirements: ok, active: ID.running }), heads.ANOTHER_BUILD);
  assert.equal(heads.resumeRefusal(failed, { requirements, active: null }), requirements[1].message);
  assert.equal(heads.resumeRefusal(draft, { requirements: ok, active: null }), null);
  for (const message of [heads.ANOTHER_BUILD, heads.T1_MISSING]) assert.doesNotMatch(en(message), CHINESE, message);
  // Polled every 2 s while a head is being built or cancelled, not otherwise.
  assert.equal(heads.pollInterval(LISTING.heads), 2000);
  assert.equal(heads.pollInterval([{ status: 'cancelling' }]), 2000);
  assert.equal(heads.pollInterval(LISTING.heads.filter(head => !heads.isBuilding(head.status))), null);
  assert.equal(heads.pollInterval([]), null);
  // Labels as the service takes them.
  assert.equal(heads.validLabel('  IXI002 rebuild  '), 'IXI002 rebuild');
  for (const label of ['', '   ', 'a'.repeat(81), 'tab\there']) assert.equal(heads.validLabel(label), null, JSON.stringify(label));
  assert.equal(heads.validLabel('受'.repeat(80)), '受'.repeat(80));
});

// --- The client -----------------------------------------------------------------------------------------------------

async function withFetch(answer, work) {
  const calls = [], original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, method: init.method ?? 'GET', headers: new Headers(init.headers), body: init.body });
    if (url === '/api/local-compute/health') return Response.json({ token: 'session-token' }, { headers: { 'X-EEG-API-Version': '1' } });
    const [status, value] = answer(url, init);
    return Response.json(value, { status, headers: { 'X-EEG-API-Version': '1' } });
  };
  try { return { calls, value: await work() }; } finally { globalThis.fetch = original; }
}

void test('an upload sends the raw file with the session token, the octet-stream type and the percent-encoded name', async () => {
  const draft = RAW.heads[0], file = new File([new Uint8Array([0x1f, 0x8b, 8, 0])], '受试者 T1 (scan#1).nii.gz');
  const { calls, value } = await withFetch(() => [200, { head: { ...draft, scans: { t1: T1, t2: null } } }], () => client.uploadScan(ID.draft, 't1', file));
  assert.equal(value.id, ID.draft);
  const put = calls.find(call => call.method === 'PUT');
  assert.equal(put.url, `/api/personal-heads/${ID.draft}/scans/t1`);
  assert.equal(put.headers.get('X-EEG-Compute-Token'), 'session-token');
  assert.equal(put.headers.get('Content-Type'), 'application/octet-stream');
  assert.equal(put.headers.get('X-EEG-File-Name'), encodeURIComponent('受试者 T1 (scan#1).nii.gz'));
  assert.equal(decodeURIComponent(put.headers.get('X-EEG-File-Name')), file.name);
  assert.equal(put.body, file);
  // The service's refusal is the error's message; the id is checked before any request.
  const refused = await withFetch(() => [400, { error: '体素尺寸须在0.3至2.0 mm之间（当前 4.98 mm）', code: 'invalid_request' }],
    () => client.uploadScan(ID.draft, 't2', file).then(() => null, error => error));
  assert.ok(refused.value instanceof ApiError);
  assert.equal(refused.value.message, '体素尺寸须在0.3至2.0 mm之间（当前 4.98 mm）');
  assert.equal(translateText(refused.value.message, 'en'), 'Voxel sizes must lie between 0.3 and 2.0 mm (now 4.98 mm)');
  const invalid = await withFetch(() => [200, {}], () => client.uploadScan('ixi002', 't1', file).then(() => null, error => error));
  assert.equal(invalid.calls.length, 0);
  assert.equal(invalid.value.message, client.PERSONAL_HEAD_ID_INVALID);
  const role = await withFetch(() => [200, {}], () => client.uploadScan(ID.draft, 't3', file).then(() => null, error => error));
  assert.equal(role.calls.length, 0);
});

void test('every write carries the session token and an exact body, and the answers are checked', async () => {
  const ready = RAW.heads[5];
  const { calls } = await withFetch((url, init) => {
    if (url === '/api/personal-heads' && init.method === 'POST') return [201, { head: RAW.heads[0] }];
    if (init.method === 'DELETE' && url.endsWith(ID.ready)) return [200, { deleted: ID.ready }];
    return [200, { head: url.includes(ID.ready) ? ready : RAW.heads[0] }];
  }, async () => {
    await client.createPersonalHead('IXI002 rebuild');
    await client.renamePersonalHead(ID.ready, 'Renamed');
    await client.removeT2(ID.draft);
    await client.buildPersonalHead(ID.draft);
    await client.cancelPersonalHead(ID.draft);
    await client.resumePersonalHead(ID.draft);
    assert.equal(await client.deletePersonalHead(ID.ready), ID.ready);
  });
  const writes = calls.filter(call => call.method !== 'GET');
  assert.deepEqual(writes.map(call => [call.method, call.url, call.body ?? null]), [
    ['POST', '/api/personal-heads', '{"label":"IXI002 rebuild"}'],
    ['PATCH', `/api/personal-heads/${ID.ready}`, '{"label":"Renamed"}'],
    ['DELETE', `/api/personal-heads/${ID.draft}/scans/t2`, null],
    ['POST', `/api/personal-heads/${ID.draft}/build`, '{}'],
    ['POST', `/api/personal-heads/${ID.draft}/cancel`, '{}'],
    ['POST', `/api/personal-heads/${ID.draft}/resume`, '{}'],
    ['DELETE', `/api/personal-heads/${ID.ready}`, null],
  ]);
  for (const call of writes) assert.equal(call.headers.get('X-EEG-Compute-Token'), 'session-token', call.url);
  // A head of another id, a listing of another schema or a delete of another id is refused as malformed.
  const wrong = await withFetch(() => [200, { head: RAW.heads[0] }], () => client.buildPersonalHead(ID.ready).then(() => null, error => error));
  assert.equal(wrong.value.message, client.PERSONAL_HEAD_FORMAT_INVALID);
  const list = await withFetch(() => [200, { ...RAW, schema: 'x' }], () => client.listPersonalHeads().then(() => null, error => error));
  assert.equal(list.value.message, client.PERSONAL_HEADS_UNREADABLE);
  assert.equal(list.value.status, 502);
  const listed = await withFetch(() => [200, RAW], () => client.listPersonalHeads());
  assert.equal(listed.value.heads.length, 8);
  assert.equal(listed.calls[0].url, '/api/personal-heads');
  const read = await withFetch(() => [200, { head: ready, log_tail: 'line 1\nline 2' }], () => client.readPersonalHead(ID.ready));
  assert.equal(read.value.log_tail, 'line 1\nline 2');
  const deleted = await withFetch(() => [200, { deleted: ID.draft }], () => client.deletePersonalHead(ID.ready).then(() => null, error => error));
  assert.equal(deleted.value.message, client.PERSONAL_HEAD_WRITE_FAILED);
  for (const message of [client.PERSONAL_HEAD_ID_INVALID, client.PERSONAL_HEADS_UNREADABLE, client.PERSONAL_HEAD_UNREADABLE, client.PERSONAL_HEAD_FORMAT_INVALID,
    client.PERSONAL_HEAD_WRITE_FAILED, client.SCAN_UPLOAD_FAILED]) assert.doesNotMatch(translateText(message, 'en'), CHINESE, message);
});

// --- The section ----------------------------------------------------------------------------------------------------

const viewProps = (extra = {}) => ({ listing: LISTING, listError: '', busy: false, error: '', uploading: null, logs: {}, evaluations: {},
  designKey: 'layout', spacing: 4, now: Date.parse(at(42)) + 10000, newLabel: '', ...extra });
const job = (status, nominal) => ({ id: `job-${status}`, status, message: status === 'running' ? '映射到头模 ernie_xh 并读取其预计算前向场' : '', progress: 0.5,
  result: nominal ? { nominal } : null, queue_position: status === 'queued' ? 2 : undefined });
const SCORES = { field_relative: 0.60419328695099, sensitivity_tail: 0.19084846492183222, localization_relative: 0.17247508402822684 };

void test('the section shows the requirements, every status of a head and its buttons in both languages', () => {
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render(section.PersonalHeadsView, viewProps(), locale), visible = text(html);
    for (const source of [section.PERSONAL_HEADS_HEADING, section.PERSONAL_HEADS_INTRO, section.PERSONAL_HEADS_PRIVACY, section.REQUIREMENTS_HEADING,
      section.MEMORY_NOTE, section.CHECK_AGAIN, section.LABEL_FIELD, section.CREATE, section.FILE_RULES, 'Available memory 52.4 GiB (≥ 48 GiB needed)'])
      assert.ok(visible.includes(source.startsWith('Available') ? (locale === 'en' ? source : heads.memoryRequirementLabel(52.4)) : tr(source)), `${locale}: ${source}`);
    assert.deepEqual([...html.matchAll(/data-requirement="([^"]+)" data-ok="(true|false)"/g)].map(match => [match[1], match[2]]),
      RAW.requirements.map(row => [row.id, 'true']));
    // Each head in its status.
    assert.deepEqual([...html.matchAll(/<article[^>]*data-personal-head="([^"]+)" data-status="([^"]+)"/g)].map(match => match[2]),
      ['draft', 'running', 'cancelling', 'failed', 'cancelled', 'ready', 'ready', 'unreadable']);
    const draft = cardOf(html, ID.draft), running = cardOf(html, ID.running), cancelling = cardOf(html, ID.cancelling), failed = cardOf(html, ID.failed);
    const cancelled = cardOf(html, ID.cancelled), ready = cardOf(html, ID.ready), unreadable = cardOf(html, ID.unreadable);
    // A draft: its scans (T1 stored, T2 not), the file rules, its check error, and the build refused while another head builds.
    assert.ok(text(draft).includes('IXI002-Guys-0828-T1.nii.gz'));
    assert.ok(text(draft).includes('256×256×150 · 0.9375×0.9375×1.2 mm · int16'));
    assert.ok(text(draft).includes(tr(section.NOT_UPLOADED)));
    assert.ok(text(draft).includes(tr(section.REPLACE_FILE)) && text(draft).includes(tr(section.CHOOSE_FILE)), locale);
    assert.match(draft, /accept="\.nii,\.nii\.gz"/);
    assert.ok(text(draft).includes(tr(C2)), locale);
    assert.ok(disabled(draft, 'data-personal-head-build'));
    assert.ok(text(draft).includes(tr(heads.ANOTHER_BUILD)), locale);
    // Running: stage, step, percent, elapsed and cancel; cancelling: the table's source solves and cancel waiting.
    assert.ok(text(running).includes(`${tr('charm 分割与网格')} · ${tr('皮层表面')}`), locale);
    assert.match(running, /data-personal-head-progress="35"/);
    assert.match(running, /<progress[^>]*max="100"[^>]*value="35"/);
    assert.ok(text(running).includes(tr('已用 0:42:10 · 通常共需约45分钟')), locale);
    assert.equal(disabled(running, 'data-personal-head-cancel'), false);
    assert.ok(disabled(running, 'data-personal-head-delete'));
    assert.ok(text(cancelling).includes(`${tr('头皮节点表')} · ${tr('求解源点 3200/4352')}`), locale);
    assert.ok(disabled(cancelling, 'data-personal-head-cancel'));
    // Failed: the message, the stage, the English detail and log on request, resume; cancelled: resume.
    assert.ok(text(failed).includes(tr(F1)), locale);
    assert.ok(text(failed).includes(tr('失败阶段：charm 分割与网格')), locale);
    assert.ok(text(failed).includes(tr(section.LOG_TAIL)) && text(failed).includes('charm failed with exit code 1'), locale);
    assert.ok(text(failed).includes(tr(section.FILES_KEPT)), locale);
    assert.ok(disabled(failed, 'data-personal-head-resume'), 'another head is being built');
    assert.equal(disabled(failed, 'data-personal-head-delete'), false);
    assert.ok(cancelled.includes('data-personal-head-resume'));
    assert.doesNotMatch(cancelled, /data-personal-head-failed-stage/);
    // Ready: the package summary, measurements, disk use, the forceqform note and the evaluation button.
    assert.ok(text(ready).includes(tr('可放置头皮顶点 32176 个 · 源点最大回退 1.23 mm · 参考布局最小间距 9.88 mm')), locale);
    assert.ok(text(ready).includes(`${tr('头围')} 55.9 cm · CI 82.2`), locale);
    assert.ok(text(ready).includes(tr('占用磁盘 1.90 GiB')), locale);
    assert.ok(text(ready).includes(tr(section.FORCEQFORM_NOTE)), locale);
    assert.equal(disabled(ready, 'data-personal-head-evaluate'), false);
    assert.ok(text(ready).includes(tr(section.conditionsNote(4))), locale);
    assert.doesNotMatch(cardOf(html, ID.older), /data-personal-head-forceqform/);
    // A damaged record: its message and delete only.
    assert.ok(text(unreadable).includes(tr(section.UNREADABLE_RECORD)), locale);
    assert.ok(text(unreadable).includes(tr('记录损坏')), locale);
    assert.doesNotMatch(unreadable, /data-personal-head-(build|resume|evaluate)/);
    // Status labels.
    assert.deepEqual([...html.matchAll(/data-personal-head-status="true">([^<]*)</g)].map(match => match[1]),
      ['草稿', '构建中', '正在取消', '失败', '已取消', '可用', '可用', '记录损坏'].map(tr));
    // English shows no Chinese apart from the user's own label.
    if (locale === 'en') assert.doesNotMatch(visible.replaceAll('受试者甲', ''), CHINESE);
  }
});

void test('a draft builds once its T1 and every requirement are there, and the section explains loading, errors and no heads', () => {
  const draftOnly = { ...LISTING, active: null, heads: [LISTING.heads[0]] };
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    let html = render(section.PersonalHeadsView, viewProps({ listing: draftOnly }), locale);
    assert.equal(disabled(html, 'data-personal-head-build'), false);
    assert.doesNotMatch(html, /data-personal-head-refusal/);
    // Memory below 48 GiB: refused with the service's message, the row marked.
    const low = { ...draftOnly, requirements: draftOnly.requirements.map(row => row.id === 'memory'
      ? { ...row, ok: false, value: 36.3, message: '可用内存 36.3 GiB，低于构建所需的 48 GiB；请关闭其他程序后重试' } : row) };
    html = render(section.PersonalHeadsView, viewProps({ listing: low }), locale);
    assert.ok(disabled(html, 'data-personal-head-build'));
    assert.match(html, /data-requirement="memory" data-ok="false"/);
    assert.ok(text(html.match(/<span[^>]*data-personal-head-refusal[^>]*>[\s\S]*?<\/span>/)[0]).includes(tr('可用内存 36.3 GiB，低于构建所需的 48 GiB；请关闭其他程序后重试')), locale);
    // No T1: S10.
    html = render(section.PersonalHeadsView, viewProps({ listing: { ...draftOnly, heads: [{ ...draftOnly.heads[0], scans: { t1: null, t2: null } }] } }), locale);
    assert.ok(text(html).includes(tr('请先上传 T1 影像')), locale);
    // Uploading, busy, a write's error, an empty workspace, a list that cannot be read, and the first read.
    html = render(section.PersonalHeadsView, viewProps({ listing: draftOnly, uploading: { id: ID.draft, role: 't2' }, busy: true, error: '个人头模不存在' }), locale);
    assert.ok(text(cardOf(html, ID.draft).match(/data-personal-head-scan="t2"[\s\S]*$/)[0]).includes(tr(section.UPLOADING)), locale);
    assert.ok(text(html).includes(tr(section.BUSY)) && text(html).includes(tr('个人头模不存在')), locale);
    assert.ok(disabled(html, 'data-personal-head-build') && disabled(html, 'data-personal-heads-create'));
    html = render(section.PersonalHeadsView, viewProps({ listing: { ...draftOnly, heads: [] }, newLabel: 'Subject 7' }), locale);
    assert.ok(text(html).includes(tr(section.EMPTY)), locale);
    assert.equal(disabled(html, 'data-personal-heads-create'), false);
    assert.ok(disabled(render(section.PersonalHeadsView, viewProps({ listing: { ...draftOnly, heads: [] }, newLabel: '   ' }), locale), 'data-personal-heads-create'));
    html = render(section.PersonalHeadsView, viewProps({ listing: null, listError: client.PERSONAL_HEADS_UNREADABLE }), locale);
    assert.ok(text(html).includes(tr('个人头模列表读取失败')), locale);
    html = render(section.PersonalHeadsView, viewProps({ listing: null }), locale);
    assert.ok(text(html).includes(tr(section.LOADING)), locale);
    // Before its first read the section itself shows the loading line (the page's static render).
    const first = text(render(section.PersonalHeadsSection, { design: null, spacing: 4 }, locale));
    assert.ok(first.includes(tr(section.LOADING)) && first.includes(tr(section.PERSONAL_HEADS_HEADING)), locale);
    if (locale === 'en') assert.doesNotMatch(first, CHINESE);
  }
});

void test('a log tail shows only for the build end it was read for, and a scan row never names a file it did not store', () => {
  const failed = LISTING.heads.find(row => row.id === ID.failed);
  // The same head resumed, then failed again at the table.
  const again = { ...failed, finished_at: at(59), build: buildOf('table', 'nodes', 0.9, { attempt: 2 }), error: { stage: 'table', code: 'table',
    message: '头皮节点表构建失败；文件已保留，可以继续构建或查看日志', detail: 'table worker failed', log: 'logs/table.log' } };
  assert.notEqual(heads.failureKey(failed), heads.failureKey(again));
  assert.equal(heads.failureKey(failed), heads.failureKey({ ...failed, label: 'renamed', updated_at: at(58) }));
  const tail = 'PACKAGE LOG: charm failed at surfaces';
  const logs = { [ID.failed]: { loading: false, tail, error: '', failure: heads.failureKey(failed) } };
  const only = (row) => ({ ...LISTING, active: null, heads: [row] });
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    let html = render(section.PersonalHeadsView, viewProps({ listing: only(failed), logs }), locale);
    assert.match(html, /data-personal-head-log/);
    assert.ok(text(html).includes(tail), locale);
    html = render(section.PersonalHeadsView, viewProps({ listing: only(again), logs }), locale);
    assert.doesNotMatch(html, /data-personal-head-log/);
    assert.ok(!text(html).includes(tail), locale);
    assert.ok(text(html).includes('table worker failed') && text(html).includes(tr('失败阶段：头皮节点表')), locale);
    // A draft's scan rows show the stored scans only: the picker names no chosen file (a refused one was never stored).
    html = render(section.PersonalHeadsView, viewProps({ listing: only({ ...LISTING.heads[0], scans: { t1: T1, t2: T2 } }) }), locale);
    assert.equal([...html.matchAll(/type="file"/g)].length, 2);
    assert.ok(!text(html).includes(tr('未选择文件')), locale);
    assert.ok(text(html).includes(T1.name) && text(html).includes(T2.name), locale);
  }
});

void test('a ready head evaluates the study layout beside Ernie\'s cross-head package, and says when there is no layout', () => {
  const readyOnly = { ...LISTING, active: null, heads: [LISTING.heads[5]] };
  const evaluation = (rows, extra = {}) => ({ [ID.ready]: { run: 1, designKey: 'layout', spacing: 4, reference: 'ernie_xh', rows, ...extra } });
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    let html = render(section.PersonalHeadsView, viewProps({ listing: readyOnly, evaluations: evaluation({ head: { kind: 'job', job: job('completed', SCORES) },
      ernie: { kind: 'job', job: job('running') } }) }), locale);
    const row = name => html.match(new RegExp(`<tr[^>]*data-personal-evaluation-row="${name}"[^>]*>[\\s\\S]*?</tr>`))[0];
    assert.match(row('head'), /data-status="completed"/);
    assert.ok(text(row('head')).includes('IXI002 rebuild') && text(row('head')).includes('60.4193%') && text(row('head')).includes('17.2475%'), locale);
    assert.ok(text(row('ernie')).includes(tr('Ernie（设计头模，参照）')) && text(row('ernie')).includes('ernie_xh'), locale);
    assert.match(row('ernie'), /data-status="running"/);
    assert.ok(text(html).includes(tr(section.referenceNote('ernie_xh'))), locale);
    assert.ok(disabled(html, 'data-personal-head-evaluate'), 'a running evaluation');
    assert.doesNotMatch(html, /data-personal-evaluation-stale/);
    if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
    // The layout changed after the run: the scores are marked as the last layout's.
    html = render(section.PersonalHeadsView, viewProps({ listing: readyOnly, designKey: 'other', evaluations: evaluation({ head: { kind: 'job', job: job('completed', SCORES) },
      ernie: { kind: 'job', job: job('completed', SCORES) } }) }), locale);
    assert.ok(text(html).includes(tr(section.STALE)), locale);
    assert.equal(disabled(html, 'data-personal-head-evaluate'), false);
    // Without a cross-head Ernie head the Ernie row is not scored; without measurements it says why.
    html = render(section.PersonalHeadsView, viewProps({ listing: readyOnly, evaluations: evaluation({ head: { kind: 'submitting' }, ernie: { kind: 'unscored' } },
      { reference: null }) }), locale);
    assert.ok(text(html).includes(tr(section.NO_REFERENCE)), locale);
    assert.match(html, /data-personal-evaluation-row="ernie" data-status="unscored"/);
    html = render(section.PersonalHeadsView, viewProps({ listing: readyOnly, evaluations: evaluation({ head: { kind: 'error', message: '计算未启动' },
      ernie: { kind: 'error', message: '头模测量无法读取' } }, { reference: undefined }) }), locale);
    assert.ok(text(html).includes(tr('头模测量无法读取')), locale);
    assert.doesNotMatch(html, /data-personal-evaluation-reference/);
    if (locale === 'en') assert.doesNotMatch(text(html).replace('IXI002 rebuild', ''), CHINESE);
    // No valid study layout: the button waits, with the reason.
    html = render(section.PersonalHeadsView, viewProps({ listing: readyOnly, designKey: null }), locale);
    assert.ok(disabled(html, 'data-personal-head-evaluate'));
    assert.ok(text(html).includes(tr(section.NO_DESIGN)), locale);
  }
  // The section's two requests are the nearest-heads panel's, on the personal head and on Ernie's cross-head package.
  const source = fs.readFileSync(path.join(root, 'features/robustness/personal-heads-section.tsx'), 'utf8');
  assert.match(source, /headEvaluationBody\(chosen, id, at\)/);
  assert.match(source, /referenceHead\(measured\.current\)/);
  assert.doesNotMatch(source, /\bfetch\(/);
});

void test('the personal layout presets default to 48, preserve frozen slot order, and use the existing evaluation request', () => {
  assert.deepEqual(PERSONAL_LAYOUT_COUNTS, [48, 64]);
  assert.equal(PERSONAL_LAYOUT_DEFAULT_COUNT, 48);
  for (const count of PERSONAL_LAYOUT_COUNTS) {
    const design = personalLayoutPreset(count);
    assert.deepEqual(validateDesign(design), design);
    assert.equal(design.xyz_mm.length, count);
    assert.equal(design.region_indices.filter((region) => region === 0).length, count / 2);
    assert.equal(design.region_indices.filter((region) => region === 1).length, count / 2);
    const request = headEvaluationBody(design, ID.ready, 4);
    assert.equal(request.head_id, ID.ready);
    assert.equal(request.action, 'evaluate');
    assert.equal(request.radius_mm, 6);
    assert.equal(request.seed, 42);
    assert.equal(request.min_spacing_mm, undefined);
    assert.deepEqual(request.design.xyz_mm, design.xyz_mm);
    design.xyz_mm[0][0] = 0;
    assert.notEqual(personalLayoutPreset(count).xyz_mm[0][0], 0);
  }
  const readyOnly = { ...LISTING, active: null, heads: [LISTING.heads[0], LISTING.heads[5]] };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(section.PersonalHeadsView, viewProps({ listing: readyOnly }), locale);
    assert.match(html, /id="personal-layout-presets"/);
    assert.match(html, /data-personal-preset-count="true"><option value="48" selected="">/);
    assert.match(html, /data-personal-preset-threshold="true" value="4"/);
    assert.match(html, /data-personal-preset-download/);
    assert.match(html, new RegExp(`<option value="${ID.ready}">`));
    assert.doesNotMatch(html, new RegExp(`<option value="${ID.draft}">`));
    assert.doesNotMatch(html, /data-personal-preset-check-result/);
    if (locale === 'en') assert.doesNotMatch(text(html), CHINESE);
  }
});

void test('personal spacing reports every conflict and handles scored, refused, and incomplete mappings', () => {
  const outside = Array.from({ length: 61 }, (_, i) => [(i + 1) * 20, 0, 0]);
  const points = [[0, 0, 0], [1.25, 0, 0], [3.75, 0, 0], ...outside];
  const refusal = { ...job('failed'), message: '计算未启动', mapped_geometry: { head_id: ID.ready, head_xyz_mm: points } };
  const mapping = personalMappedSpacing(refusal, ID.ready, 64);
  assert.equal(mapping.minimumMm, 1.25);
  assert.deepEqual(mapping.conflicts, [
    { first: 1, second: 2, distanceMm: 1.25 },
    { first: 1, second: 3, distanceMm: 3.75 },
    { first: 2, second: 3, distanceMm: 2.5 },
  ]);
  assert.equal(personalMappedSpacing(refusal, ID.ready, 64, 3).conflicts.length, 2);
  assert.equal(personalMappedSpacing(refusal, ID.ready, 64, null).minimumMm, 1.25);
  assert.equal(personalMappedSpacing(refusal, ID.ready, 48), null);
  assert.equal(personalMappedSpacing(refusal, ID.draft, 64), null);
  assert.equal(personalMappedSpacing({ ...refusal, mapped_geometry: { head_id: ID.ready, head_xyz_mm: [[NaN, 0, 0], ...points.slice(1)] } },
    ID.ready, 64), null);

  const native = { head_package: { head_id: ID.ready }, head_xyz_mm: [[0, 0, 0], [4 - 0.5e-7, 0, 0], ...outside, [1240, 0, 0]] };
  const scored = { ...job('completed', SCORES), result: { nominal: SCORES, native_qa: { head: native } } };
  assert.equal(personalMappedSpacing(scored, ID.ready, 64).conflicts.length, 0);
  assert.equal(personalMappedSpacing(scored, ID.ready, 64, 4.5).conflicts.length, 1);
  assert.equal(mappedDistanceText(4 - 2e-7), '3.9999998');
  const props = { headId: ID.ready, count: 64, requiredMm: 4, onUse48() {} };
  for (const locale of ['zh-CN', 'en']) {
    const html = render(PersonalLayoutCheckResult, { ...props, state: { job: refusal } }, locale);
    assert.match(html, /data-personal-preset-spacing-status="below"/);
    assert.match(html, /data-personal-preset-switch-48/);
    const pairs = [...html.matchAll(/data-personal-preset-conflict="([^"]+)"/g)].map((match) => match[1]);
    assert.deepEqual(pairs, ['1-2', '1-3', '2-3']);
    assert.ok(text(html).includes('E1 / E3 · 3.750 mm'));
    const unknown = render(PersonalLayoutCheckResult, { ...props, state: { job: job('completed', SCORES) } }, locale);
    assert.match(unknown, /data-personal-preset-spacing-status="unknown"/);
    assert.doesNotMatch(unknown, /data-personal-preset-switch-48/);
    const passed = render(PersonalLayoutCheckResult, { ...props, state: { job: scored } }, locale);
    assert.match(passed, /data-personal-preset-spacing-status="pass"/);
    assert.doesNotMatch(passed, /data-personal-preset-switch-48/);
    if (locale === 'en') for (const markup of [html, unknown, passed]) assert.doesNotMatch(text(markup), CHINESE);
  }
});

void test('the robustness page renders the section below the study and merges the ready personal heads into a heads study', () => {
  const source = fs.readFileSync(path.join(root, 'features/robustness/robustness-workspace.tsx'), 'utf8');
  assert.match(source, /<PersonalHeadsSection\s+design=\{design\}\s+spacing=\{input\.spacing\}/);
  assert.match(source, /listPersonalHeads\(abort\.signal\)/);
  assert.match(source, /const merged = mergeHeadLists\(found, personal \?\? \[\]\);/);
  assert.match(source, /setCases\(\(rows\) => fillHeads\(rows, merged\)\)/);
  assert.ok(source.indexOf('<PersonalHeadsSection') > source.indexOf('<StudyDetailSection') && source.indexOf('<PersonalHeadsSection') < source.indexOf('<HardwareSizingPanel'));
  // Labels are display only: the study input is built from the head ids alone.
  const draft = fs.readFileSync(path.join(root, 'features/robustness/robustness-draft.ts'), 'utf8');
  assert.match(draft, /return \{ seed, radius_mm, head_id: row\.head \};/);
});

// --- Service messages -----------------------------------------------------------------------------------------------

/** The service's messages of the build (spec C11a) with sample values, and their English. */
const SERVER_MESSAGES = [
  ['个人头模只能在 macOS 上构建（本机系统：linux）', 'Personal heads can only be built on macOS (this system: linux)'],
  ['构建需要 Rosetta 2 来运行 SimNIBS 自带的 x86_64 程序；请运行 softwareupdate --install-rosetta --agree-to-license 后重试', null],
  ['缺少 SimNIBS 4.6.0 运行环境（charm）；请先运行 python3 scripts/setup_local.py', null],
  ['缺少完整的 Ernie m2m 文件夹及其 MNI 变换（data/external/simnibs4_examples/m2m_ernie/toMNI）；请放入 SimNIBS 示例数据集 v4.1 的 m2m_ernie 文件夹', null],
  ['Ernie 的 m2m 文件夹不是冻结的 Ernie 头模', null],
  ['可用内存 36.3 GiB，低于构建所需的 48 GiB；请关闭其他程序后重试', '36.3 GiB of memory is available, below the 48 GiB the build needs; close other programs and try again'],
  ['无法读取本机可用内存', null],
  ['工作区所在磁盘剩余 4.2 GiB，低于构建所需的 6 GiB', "The workspace's disk has 4.2 GiB free, below the 6 GiB the build needs"],
  ['服务以只读缓存模式运行，不能构建个人头模', null],
  ['工作区或运行环境的路径含有空格，charm 无法处理；请移到不含空格的路径', null],
  ['另一个个人头模正在构建；请等待它完成或取消后再开始', null],
  ['本机另一个工作区正在构建个人头模；同一时间只能构建一个', null],
  ['个人头模不存在', null], ['个人头模记录未通过完整性检查', null], ['工作区最多保存20个个人头模；请先删除不需要的头模', null],
  ['只有草稿状态的个人头模可以开始构建', null], ['只有失败或已取消的构建可以继续', null], ['构建开始后不能更换影像；请删除该头模后重新创建', null],
  ['正在构建的个人头模不能删除；请先取消', null], ['请先上传 T1 影像', null], ['名称须为1至80个字符', null], ['不支持的个人头模操作', null],
  ['只有正在构建的个人头模可以取消', null], ['该头模正在上传影像；请等待上传完成', null],
  ['影像须以 application/octet-stream 上传', null], ['上传须带 Content-Length', null], ['影像文件不能超过 1 GiB', null],
  ['不是 NIfTI 影像（需要单个 .nii 或 .nii.gz 文件）', null], ['不支持 .hdr/.img 成对文件；请转换为单个 .nii.gz 文件', null],
  ['影像须为三维（当前维度 [4, 256, 256, 150, 2]）', 'The image must be three-dimensional (dimensions now [4, 256, 256, 150, 2])'],
  ['每个方向须有64至1024个体素（当前 [63, 256, 150]）', 'Each axis must have 64 to 1024 voxels (now [63, 256, 150])'],
  ['体素尺寸须在0.3至2.0 mm之间（当前 0.9375×0.9375×4.98 mm）', 'Voxel sizes must lie between 0.3 and 2.0 mm (now 0.9375×0.9375×4.98 mm)'],
  ['视野过小（90×240×180 mm）；需覆盖整个头部，每个方向至少100 mm', 'The field of view is too small (90×240×180 mm); it must cover the whole head, at least 100 mm along each axis'],
  ['不支持的体素数据类型 32', 'Unsupported voxel data type 32'],
  ['影像文件不完整或已损坏', null], ['影像的空间单位须为毫米', null], ['上传未完成', null], ['影像解压后超过 2 GiB', null],
  ['T1 的 qform_code 为 0，charm 不接受；请在影像软件中修正头文件后重新上传', 'The qform_code of T1 is 0, which charm refuses; fix the header in imaging software and upload it again'],
  [C2, 'The qform and sform of T1 differ by 0.01, more than rounding; make them agree in imaging software and upload it again'],
  ['无法读取影像 T2', 'The scan T2 cannot be read'],
  ['charm 在配准与分割阶段失败（退出码 1）；文件已保留，可以继续构建或查看日志',
    'charm failed during registration and segmentation (exit code 1); the files are kept: resume the build or read the log'],
  [F1, 'charm failed during cortical surfaces (exit code 1); the files are kept: resume the build or read the log'],
  ['charm 在网格阶段失败（退出码 -9）；文件已保留，可以继续构建或查看日志', 'charm failed during mesh (exit code -9); the files are kept: resume the build or read the log'],
  ['皮层源点插值质量检查未通过（有源点距灰质超过 3 mm），该扫描的分割可能有误，不能发布为头模', null],
  ['映射到该头模的标准64导参考布局未通过布局筛选，不能发布为头模', null],
  ['头皮节点表构建失败；文件已保留，可以继续构建或查看日志', null],
  ['构建完成，但头模或其头皮节点表未通过完整性核对', null],
  ['服务重启时构建被中断；文件已保留，可以继续构建', null],
  ['构建在头模包阶段失败；文件已保留，可以继续构建或查看日志', 'The build failed at the Head package stage; the files are kept: resume the build or read the log'],
  ['构建在检查影像阶段失败；文件已保留，可以继续构建或查看日志', 'The build failed at the Checking the scans stage; the files are kept: resume the build or read the log'],
  ['构建进程被系统终止（信号 9），可能是内存不足；请关闭其他程序后继续构建',
    'The build process was terminated by the system (signal 9), possibly for lack of memory; close other programs and resume the build'],
  ['该个人头模不在此工作区或尚未构建完成', 'This personal head is not in this workspace or is not built yet'],
  ['个人头模编号与头模目录不一致', 'The personal head id does not match its folder'],
];
/** The Chinese messages of a Python module: its upper-case string constants (with implicit concatenation) and raises. */
function pythonMessages(file) {
  const source = python(file), found = [];
  const literal = /'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"/g;
  for (const match of source.matchAll(/^[A-Z][A-Z0-9_]*\s*=\s*\(?((?:\s*(?:'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"))+)/gm))
    found.push([...match[1].matchAll(literal)].map(part => part[1] ?? part[2]).join(''));
  for (const line of source.split('\n')) if (/raise \w+\(\s*f?['"]/.test(line)) for (const part of line.matchAll(literal)) found.push(part[1] ?? part[2]);
  return found.filter(message => /[㐀-鿿]/.test(message)).map(message => message.replace(/\{[^{}]*\}/g, '12'));
}

void test('every service message of the personal heads has its English in the catalog', () => {
  const sources = new Set(Object.values(catalog).map(entry => entry.source));
  for (const [message, english] of SERVER_MESSAGES) {
    const translated = translateText(message, 'en');
    assert.doesNotMatch(translated, CHINESE, message);
    assert.doesNotMatch(translated, /\{\{\d/, message);
    if (english) assert.equal(translated, english, message);
  }
  // The catalog's own entries: one per source, ids from the source's digest.
  const own = Object.entries(catalog).filter(([id]) => id.startsWith('personalHeads.'));
  assert.ok(own.length >= 60, String(own.length));
  for (const [id] of own) assert.match(id, /^personalHeads\.[0-9a-f]{12}$/, id);
  assert.equal(sources.size, Object.keys(catalog).length);
  // The service's modules: every Chinese constant or raised message translates fully (values sampled as 12).
  const files = ['src/eeglayoutlab/jobs/personal_heads.py', 'src/eeglayoutlab/server/personal_heads.py', 'src/eeglayoutlab/server/routes/personal_heads.py',
    'src/eeglayoutlab/workflows/personal_head.py'];
  let count = 0;
  for (const file of files) {
    if (!fs.existsSync(path.join(repository, file))) continue;
    for (const message of pythonMessages(file)) {
      count += 1;
      assert.doesNotMatch(translateText(message, 'en'), CHINESE, `${file}: ${message}`);
    }
  }
  assert.ok(count >= 15, String(count));
});
