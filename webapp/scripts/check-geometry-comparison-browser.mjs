/** Decision-page regression against a built UI; every API response is synthetic and no service writes are allowed.
 * EEG_TEST_URL=http://127.0.0.1:<preview-port> node scripts/check-geometry-comparison-browser.mjs
 * Works with the normal export and read-only showcase. No scientific runtime or private records are needed.
 */
import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { join, relative, resolve } from 'node:path';
import { chromium } from 'playwright';
import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };
import { translateText } from '../lib/i18n/core.ts';
import { chromeArgs } from './helpers/chrome.mjs';

const root = resolve(import.meta.dirname, '../..');
assert.ok(process.env.EEG_TEST_URL, 'Set EEG_TEST_URL to a built loopback preview.');
const base = new URL(process.env.EEG_TEST_URL);
assert.ok(base.protocol === 'http:' && base.hostname === '127.0.0.1' && base.port);
assert.ok(base.pathname === '/' && !base.search && !base.hash && !base.username && !base.password);
assert.equal(process.argv.length, 2);
const output = resolve(process.env.EEG_QA_OUTPUT || join(root, 'artifacts/geometry-comparison/browser'));
assert.ok(relative(root, output).startsWith('artifacts/'));
await mkdir(output, { recursive: true });

const targets = mapping.golden.standard64.xyz_mm;
const points = targets.filter((_, index) => index % 4 === 0);
const candidate = (digit, name, shift, field, extra = {}) => ({
  id: digit.repeat(64), dataset_id: 'design_evaluation', label: name, status: 'completed',
  region_count: 2, mode: 'imported_coordinates', compatible: true, request: null,
  electrode_count: 16, spacing_mm: 4,
  metrics: { field_relative: field, field_absolute: field * .8, reference_field_absolute: .8,
    sensitivity_tail: .876543, localization_relative: .765432, conditional_global: null,
    median_mm: 11.123456, p90_mm: 24.234567, reference_median_mm: 9.345678 },
  geometry: null,
  layout: { id: `fixture-layout-${digit}`, xyzMm: points.map(([x, y, z]) => [x + shift, y, z]),
    regionIndices: points.map((_, index) => Number(index >= 8)), referenceXyzMm: targets },
  provenance: { fixture: 'geometry-browser-only', original_number: field, bank_sha256: 'synthetic-bank', code_sha256: 'synthetic-code' },
  ...extra,
});
// Intentionally different winners: the field winner is spatially farthest from the standard64 targets.
const fieldWinner = candidate('a', 'Synthetic field winner', 80, .934567);
const middle = candidate('b', 'Synthetic middle candidate', 35, .812345);
const geometryWinner = candidate('c', 'Synthetic geometry winner', 0, .756123);
const foreign = candidate('d', 'Synthetic other condition', 1, .999999, {
  evaluation_condition: { noise_model: { kind: 'spatial', rho: .5, length_mm: 20 } },
});
const records = [middle, geometryWinner, foreign, fieldWinner];
const byId = new Map(records.map(record => [record.id, record]));
const summaries = records.map(({ layout: _layout, provenance: _provenance, ...summary }) => summary);
const fixtures = {
  '/api/local-compute/library': { schema: 'local-data-library/1', warnings: [], records: summaries,
    datasets: [{ id: 'design_evaluation', label: 'Synthetic evaluations', note: 'Browser fixture only', count: records.length }] },
  '/api/record-labels': { schema: 'eeglayoutlab-record-labels/1', labels: {} },
  '/api/community/status': { available: true, recovery_blocked: false, queued_tasks: 0, running_tasks: 0, jobs: [] },
  '/api/data-status': { schema: 'eeglayoutlab-data-status/1', installed_form: false, cache_only: true,
    base_ready: true, base_present: 1, base_total: 1, scalp_node_table_ready: true,
    direct_fem_available: false, coordinate_evaluation_ready: true, heads: [], scenarios: [] },
};
for (const record of records) fixtures[`/api/local-compute/library/${record.id}`] = { record };
const original = JSON.stringify(fixtures);
const digest = text => createHash('sha256').update(text).digest('hex');
// Independent coverage calculation; do not import the ranking implementation being tested.
const distance = record => targets.reduce((sum, target) => sum + Math.sqrt(Math.min(...record.layout.xyzMm.map(point =>
  target.reduce((squared, value, axis) => squared + (value - point[axis]) ** 2, 0)))), 0) / targets.length;
const shared = [fieldWinner, middle, geometryWinner];
const fieldOrder = shared.map(record => record.id);
const geometryOrder = [...shared].sort((a, b) => distance(a) - distance(b)).map(record => record.id);
assert.equal(geometryOrder[0], geometryWinner.id);
const observations = [], diagnostics = { pageErrors: [], consoleErrors: [], unexpectedApi: [], writes: [] };
let browser;

try {
  const browserExecutable = process.env.EEG_BROWSER_EXECUTABLE;
  browser = await chromium.launch({ headless: true,
    ...(browserExecutable ? { executablePath: browserExecutable } : { channel: 'chrome' }),
    args: chromeArgs() });
  for (const locale of ['en', 'zh-CN']) for (const viewport of [{ width: 1440, height: 1100 }, { width: 390, height: 844 }]) {
    const name = `${locale}-${viewport.width}`, t = source => translateText(source, locale);
    const context = await browser.newContext({ viewport, acceptDownloads: true, serviceWorkers: 'block' });
    await context.addCookies([{ name: 'eeg-layout-language', value: locale, url: base.origin }]);
    const reads = [];
    // The showcase rewrites /api GETs to /showcase-api/<path>.json; mock both transports.
    await context.route(/\/(?:api|showcase-api)\//, async route => {
      const request = route.request(), url = new URL(request.url());
      if (url.origin !== base.origin) { diagnostics.unexpectedApi.push(`${name}: other origin ${url.origin}`); await route.abort(); return; }
      if (!['GET', 'HEAD'].includes(request.method())) {
        diagnostics.writes.push(`${name}: ${request.method()} ${url.pathname}`);
        await route.fulfill({ status: 403, json: { error: 'Browser regression forbids writes' } }); return;
      }
      let key = url.pathname;
      if (key === '/showcase-api/index.json') {
        await route.fulfill({ json: { schema: 'eeglayoutlab-showcase-data/1', paths: Object.keys(fixtures) } }); return;
      }
      if (key.startsWith('/showcase-api/') && key.endsWith('.json')) key = '/api/' + key.slice('/showcase-api/'.length, -5);
      if (!(key in fixtures) || url.search) {
        diagnostics.unexpectedApi.push(`${name}: ${key}${url.search}`);
        await route.fulfill({ status: 404, json: { error: 'Unmocked browser fixture read' } }); return;
      }
      reads.push(key);
      await route.fulfill({ json: fixtures[key] });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror', error => diagnostics.pageErrors.push(`${name}: ${error.message}`));
    page.on('console', event => { if (event.type() === 'error') diagnostics.consoleErrors.push(`${name}: ${event.text()}`); });
    try {
      await page.goto(`${base.origin}/decision?a=${middle.id}&b=${geometryWinner.id}&ar=46`, { waitUntil: 'networkidle' });
      const selection = page.getByRole('region', { name: t('选择对比方案'), exact: true });
      const a = selection.getByLabel(t('方案A'), { exact: true }), b = selection.getByLabel(t('方案B'), { exact: true });
      await a.waitFor();
      await page.waitForFunction(({ a, b }) => [...document.querySelectorAll('select')].some(select => select.value === a)
        && [...document.querySelectorAll('select')].some(select => select.value === b), { a: middle.id, b: geometryWinner.id });
      assert.equal(await a.inputValue(), middle.id); assert.equal(await b.inputValue(), geometryWinner.id);
      assert.equal(await selection.locator('select').count(), 2, 'both original record selectors stay available');
      const panel = page.locator('[data-geometry-comparison]');
      await panel.getByRole('heading', { name: t('仿真与几何排名'), exact: true }).waitFor();
      await panel.getByRole('button', { name: t('显示候选排名'), exact: true }).click();
      await panel.getByRole('status').filter({ hasText: t('共3个共用候选') }).waitFor();
      const fieldList = panel.locator('[data-geometry-ranking="field"] li');
      const geometryList = panel.locator('[data-geometry-ranking="geometry"] li');
      const fieldIds = await fieldList.evaluateAll(items => items.map(item => item.dataset.layoutId));
      const geometryIds = await geometryList.evaluateAll(items => items.map(item => item.dataset.layoutId));
      assert.deepEqual(fieldIds, fieldOrder); assert.deepEqual(geometryIds, geometryOrder);
      assert.deepEqual([...fieldIds].sort((a, b) => a.localeCompare(b)), [...geometryIds].sort((a, b) => a.localeCompare(b)),
        'both methods rank the identical candidate pool');
      assert.ok(!fieldIds.includes(foreign.id), 'another evaluation condition is outside the pool');
      for (const by of ['field', 'geometry']) for (const record of shared) {
        const text = await panel.locator(`[data-geometry-ranking="${by}"] li[data-layout-id="${record.id}"]`).innerText();
        assert.ok(text.includes(`R_field ${(100 * record.metrics.field_relative).toFixed(2)}%`));
        assert.ok(text.includes(`${distance(record).toFixed(2)} mm`));
      }
      assert.ok(!reads.includes(`/api/local-compute/library/${foreign.id}`), 'incomparable candidate details are never fetched');
      await panel.getByRole('button', { name: t('并排查看两种方法的第一名'), exact: true }).click();
      await page.waitForFunction(({ a, b }) => [...document.querySelectorAll('select')].some(select => select.value === a)
        && [...document.querySelectorAll('select')].some(select => select.value === b), { a: fieldWinner.id, b: geometryWinner.id });
      assert.equal(await a.inputValue(), fieldWinner.id); assert.equal(await b.inputValue(), geometryWinner.id);
      const metricRow = page.getByRole('row').filter({ has: page.getByRole('rowheader', { name: t('信号重建保留率'), exact: true }) });
      await metricRow.getByRole('cell').first().filter({ hasText: '93.46%' }).waitFor();
      assert.deepEqual((await metricRow.getByRole('cell').allTextContents()).slice(0, 2), ['93.46%', '75.61%']);
      const downloading = page.waitForEvent('download');
      await page.getByRole('button', { name: t('导出完整JSON'), exact: true }).click();
      const download = await downloading, file = join(output, `${name}-comparison.json`);
      await download.saveAs(file);
      const exported = JSON.parse(await readFile(file, 'utf8'));
      assert.deepEqual(exported.records.map(record => record.id), [fieldWinner.id, geometryWinner.id]);
      for (const record of exported.records) {
        assert.deepEqual(record.metrics, byId.get(record.id).metrics, 'export retains every scientific metric, at full precision');
        assert.deepEqual(record.layout, byId.get(record.id).layout, 'export retains coordinates, order and regions');
        assert.deepEqual(record.provenance, byId.get(record.id).provenance);
      }
      assert.equal(exported.new_evaluation, null, 'ranking does not create an evaluation');
      await panel.screenshot({ path: join(output, `${name}-rankings.png`) });
      assert.ok(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1), 'ranking panel does not overflow horizontally');
      const pageOverflow = await page.evaluate(() => ({ pixels: Math.max(0, document.documentElement.scrollWidth - innerWidth),
        elements: [...document.querySelectorAll('body *')].filter(element => {
          const box = element.getBoundingClientRect(); return box.width && box.right > innerWidth + 1;
        }).slice(0, 8).map(element => ({ tag: element.tagName, class: element.className,
          width: Math.round(element.getBoundingClientRect().width), right: Math.round(element.getBoundingClientRect().right) })) }));
      assert.equal(new URL(page.url()).searchParams.get('ar'), '46');
      const rankedSelection = [await a.inputValue(), await b.inputValue()];
      const rankingReads = [...new Set(reads.filter(path => path.startsWith('/api/local-compute/library/')))];
      await b.selectOption(foreign.id);
      const conclusion = page.getByRole('region', { name: t('对比结论'), exact: true });
      await conclusion.getByRole('heading', { name: t('分别查看两条记录的分数'), exact: true }).waitFor();
      assert.match(await conclusion.innerText(), locale === 'en' ? /Noise models differ/ : /噪声模型不同/);
      assert.equal(await page.locator('[data-paired-metrics-visual]').count(), 0);
      assert.deepEqual(await metricRow.getByRole('cell').allTextContents(), ['93.46%', '100.00%']);
      observations.push({ name, passed: true, candidate_pool: fieldIds, field_order: fieldIds, geometry_order: geometryIds,
        selected: rankedSelection, original_scientific_values_preserved: true, incompatible_score_deltas_hidden: true,
        page_horizontal_overflow: pageOverflow,
        detail_reads: rankingReads });
    } catch (error) {
      await page.screenshot({ path: join(output, `${name}-failure.png`), fullPage: true }).catch(() => {});
      await writeFile(join(output, `${name}-failure.txt`), await page.locator('body').innerText().catch(() => ''));
      throw error;
    } finally { await context.close(); }
  }
  assert.deepEqual(diagnostics, { pageErrors: [], consoleErrors: [], unexpectedApi: [], writes: [] });
  assert.equal(JSON.stringify(fixtures), original, 'fixture scientific data remain unchanged');
  const report = { passed: true, target: base.origin, fixture_sha256: digest(original), observations, diagnostics };
  await writeFile(join(output, 'report.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ passed: true, cases: observations.length, output, no_service_writes: true }));
} catch (error) {
  await writeFile(join(output, 'report.json'), JSON.stringify({ passed: false, observations, diagnostics, error: error.message }, null, 2));
  throw error;
} finally { await browser?.close(); }
