/**
 * The example plugins in Chrome, on a cache-only service (plan 0006, slice 12; design 0006, P16).
 *
 * `build-browser-fixtures.mjs --plugins` computed, on a writable service with the three examples of `examples/plugins`
 * installed and enabled for the computing interpreter, a conversion (the bvef example's cap read with `example.bvef`,
 * `EEG_PLUGIN_DESIGN`) and two evaluations of the converted design (`EEG_PLUGIN_NOISE_KEY`, `EEG_PLUGIN_METRIC_KEY`).
 * Here, on `eeglayoutlab serve --cache-only` with the same installation (`EEG_SERVICE_RUNTIME` or `EEG_SERVICE_TOKEN`
 * and `EEG_TEST_URL`), the coordinate page offers the noise model, the metric and the format as a reader and a
 * writer; the converted design is imported with its source (`… · example.bvef`); and the two evaluations, chosen in
 * the form and submitted with the page's own button, are answered from the cache with the stored keys and show their
 * plugin panel. Every other write is blocked, and the page may log no error. The report and screenshots go to
 * `EEG_QA_OUTPUT` (default `<root>/artifacts/browser-qa/plugins`).
 */
import assert from 'node:assert/strict';
import { access, mkdir, readFile, writeFile } from 'node:fs/promises';
import { isAbsolute, join, resolve } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { chromium } from 'playwright';
import { translateText } from '../lib/i18n/core.ts';
import { coordinateSourceFiles } from '../contracts/coordinate-source.mjs';
import { assertCacheOnly, playwrightCookies, scriptServer } from './helpers/service-session.mjs';
import { CAP_FILES, PLUGIN_FORMAT, PLUGIN_METRIC, PLUGIN_NOISE, examplesOffered, pluginSubmissions } from './helpers/plugin-fixtures.mjs';
import { PLUGIN_NOISE_PREFIX } from '../lib/plugin-conditions.ts';
import { chromeArgs } from './helpers/chrome.mjs';

const args = process.argv.slice(2);
assert.deepEqual(args, ['--cache-only'], 'Usage: check-plugins-browser.mjs --cache-only (against eeglayoutlab serve --cache-only)');
const root = resolve(process.env.EEG_REPOSITORY_ROOT || resolve(import.meta.dirname, '../..'));
const output = process.env.EEG_QA_OUTPUT || join(root, 'artifacts/browser-qa/plugins');
assert.ok(isAbsolute(output), 'EEG_QA_OUTPUT must be an absolute path.');
const executablePath = process.env.EEG_BROWSER_EXECUTABLE || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
assert.ok(isAbsolute(executablePath)); await access(executablePath);
for (const name of ['EEG_PLUGIN_DESIGN', 'EEG_PLUGIN_NOISE_KEY', 'EEG_PLUGIN_METRIC_KEY'])
  assert.ok(process.env[name], `${name} is not set: run build-browser-fixtures.mjs --plugins and source its fixtures.env.`);
const design = JSON.parse(await readFile(process.env.EEG_PLUGIN_DESIGN, 'utf8'));
const keys = { noise: process.env.EEG_PLUGIN_NOISE_KEY, metric: process.env.EEG_PLUGIN_METRIC_KEY };
await mkdir(output, { recursive: true, mode: 0o700 });

const { service, ...server } = await scriptServer({ node: false });
assert.ok(service, 'check-plugins-browser.mjs needs the Python service (EEG_SERVICE_RUNTIME).');
const base = new URL(server.base);
const secrets = [service.cookie.slice(service.cookie.indexOf('=') + 1), service.csrf];
const scrub = value => typeof value === 'string' ? secrets.reduce((text, secret) => text.replaceAll(secret, '[credential]'), value)
  : Array.isArray(value) ? value.map(scrub) : value && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([key, item]) => [key, scrub(item)])) : value;
const observations = [], artifacts = [];
const diagnostics = { pageErrors: [], consoleErrors: [], httpFailures: [], requestFailures: [], blockedWrites: [] };
let browser, context, page, failure, phase = 'initialization', armed = null, admitted = 0, submissions;
const t = source => translateText(source, 'en');
const escape = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

async function check(name, work) {
  phase = name; const started = Date.now();
  try { const details = await work(); observations.push({ name, pass: true, seconds: (Date.now() - started) / 1000, ...details }); console.log(JSON.stringify(scrub(observations.at(-1)))); }
  catch (error) { observations.push({ name, pass: false, error: scrub(error.message) }); throw error; }
}
async function api(path, options = {}) {
  const response = await context.request.fetch(base.origin + path, options);
  assert.ok(response.ok(), `${options.method || 'GET'} ${path}: ${response.status()}`);
  return response.json();
}
async function paused() {
  const health = await api('/api/local-compute/health');
  if (health.token && !secrets.includes(health.token)) secrets.push(health.token);
  assertCacheOnly(health);
  return health;
}
async function shot(filename) { await page.screenshot({ path: join(output, filename), fullPage: true }); artifacts.push(filename); }
async function details(source) {
  const summary = page.locator('summary').filter({ hasText: new RegExp('^' + escape(t(source)) + '$') });
  await summary.waitFor(); assert.equal(await summary.count(), 1);
  const section = summary.locator('..'); if (!await section.evaluate(element => element.open)) await summary.click(); return section;
}
/** Submits the armed body with the page's button; the cached job, whose key must be `key`. */
async function evaluate(body, key) {
  await paused(); armed = body;
  const waiting = page.waitForResponse(response => new URL(response.url()).pathname === '/api/design-evaluation/jobs' && response.request().method() === 'POST');
  await page.getByRole('button', { name: t('评价当前坐标'), exact: true }).click();
  const response = await waiting; assert.equal(response.status(), 202);
  const job = (await response.json()).job;
  assert.equal(job.cached, true); assert.equal(job.status, 'completed'); assert.equal(job.key, key);
  assert.deepEqual(job.request, body.request);
  return job;
}

try {
  browser = await chromium.launch({ executablePath, headless: true, args: chromeArgs() });
  context = await browser.newContext({ viewport: { width: 1512, height: 1100 }, serviceWorkers: 'block' });
  await context.addCookies([{ name: 'eeg-layout-language', value: 'en', url: base.origin }, ...playwrightCookies(service)]);
  await context.route('**/api/**', async route => {
    const request = route.request(), path = new URL(request.url()).pathname, method = request.method();
    if (['GET', 'HEAD'].includes(method) || method === 'POST' && path === '/api/community/heartbeat') return route.continue();
    if (method === 'POST' && path === '/api/design-evaluation/jobs' && armed && isDeepStrictEqual(request.postDataJSON(), armed)) {
      admitted++; armed = null; return route.continue();
    }
    diagnostics.blockedWrites.push({ phase, method, path }); await route.abort('blockedbyclient');
  });
  context.on('response', response => { if (response.status() >= 400) diagnostics.httpFailures.push({ phase, path: new URL(response.url()).pathname, status: response.status() }); });
  context.on('requestfailed', request => diagnostics.requestFailures.push({ phase, path: new URL(request.url()).pathname, message: request.failure()?.errorText }));
  context.on('page', target => {
    target.setDefaultTimeout(45000); target.setDefaultNavigationTimeout(60000);
    target.on('pageerror', error => diagnostics.pageErrors.push({ phase, message: error.message }));
    target.on('console', message => { if (message.type() === 'error') diagnostics.consoleErrors.push({ phase, message: message.text() }); });
  });
  page = await context.newPage();

  await check('A paused service lists the three examples, and holds both evaluations of the converted design', async () => {
    const health = await paused();
    const { plugins } = examplesOffered(await api('/api/extensions'));
    assert.equal(design.source_metadata?.schema, 'electrode-coordinate-source/4');
    assert.equal(design.source_metadata.extension.id, PLUGIN_FORMAT);
    assert.deepEqual(design.source_metadata.files.map(file => file.name), [...CAP_FILES]);
    submissions = pluginSubmissions(design, plugins);
    for (const [name, body] of Object.entries(submissions)) {
      const found = await api('/api/design-evaluation/lookup', { method: 'POST', headers: { Origin: base.origin, 'X-EEG-Compute-Token': health.token }, data: body.request });
      assert.equal(found.hit, true, `${name}: not in the cache`); assert.equal(found.job.key, keys[name]);
    }
    return { maintenance: true, drained: true, noise_key: keys.noise, metric_key: keys.metric };
  });
  await check('The coordinate page offers the format and imports the converted design with its source', async () => {
    await page.goto(new URL('/coordinates', base).href, { waitUntil: 'networkidle' });
    await page.locator(`[data-format-import] select option[value="${PLUGIN_FORMAT}"]`).waitFor({ state: 'attached' });
    await page.locator('label', { hasText: t('导入CSV或JSON').trim() }).locator('input[type=file]')
      .setInputFiles({ name: 'plugin-design.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(design)) });
    const section = await details('逐电极坐标检查');
    await section.locator('tbody tr').nth(design.xyz_mm.length - 1).waitFor();
    assert.equal(await section.locator('tbody tr').count(), design.xyz_mm.length);
    const source = coordinateSourceFiles(design.source_metadata);
    assert.equal(source, `${CAP_FILES.join(' + ')} · ${PLUGIN_FORMAT}`);
    assert.ok((await section.innerText()).includes(source), 'The review does not name the files and the format plugin.');
    await page.locator(`[data-format-export] select option[value="${PLUGIN_FORMAT}"]`).waitFor({ state: 'attached' });
    await shot('01-imported.png');
    return { rows: design.xyz_mm.length, source, reader_offered: true, writer_offered: true, scientific_submissions: admitted };
  });
  await check('The example noise model is chosen in the form and its cached evaluation shows its plugin panel', async () => {
    await page.getByLabel(t('噪声模型'), { exact: true }).selectOption(PLUGIN_NOISE_PREFIX + PLUGIN_NOISE);
    const job = await evaluate(submissions.noise, keys.noise);
    await page.locator(`[data-extension-record] [data-plugin-noise="${PLUGIN_NOISE}"]`).waitFor();
    await shot('02-noise.png');
    return { key: job.key, cached: true, noise_model: job.request.noise_model };
  });
  await check('The example metric is ticked under independent noise and its cached evaluation lists its two outputs', async () => {
    await page.getByLabel(t('噪声模型'), { exact: true }).selectOption('iid');
    await page.locator(`[data-plugin-metric="${PLUGIN_METRIC}"] input[type=checkbox]`).check();
    const job = await evaluate(submissions.metric, keys.metric);
    const rows = page.locator('[data-extension-record] [data-extension-metric]');
    await rows.nth(1).waitFor();
    assert.equal(await rows.count(), 2);
    await shot('03-metric.png');
    return { key: job.key, cached: true, extension_metrics: job.request.extension_metrics, rows: 2 };
  });
  await check('No other write, failed request or page error', async () => {
    await page.waitForLoadState('networkidle'); await paused();
    assert.equal(admitted, 2);
    for (const [name, issues] of Object.entries(diagnostics)) assert.deepEqual(issues, [], name);
    return { cached_submissions: admitted };
  });
} catch (error) {
  failure = scrub(error.message); process.exitCode = 1;
  if (page && !page.isClosed()) {
    await shot('failure.png').catch(() => {});
    await writeFile(join(output, 'failure-page.txt'), scrub(await page.locator('body').innerText().catch(() => '')), { mode: 0o600 });
  }
} finally {
  const report = scrub({ base: base.origin, output, finished_at: new Date().toISOString(),
    totals: { passed: observations.filter(value => value.pass).length, failed: observations.filter(value => !value.pass).length }, failure,
    admitted_cached_submissions: admitted, observations, diagnostics, artifacts,
    scope: 'Actual Chrome against eeglayoutlab serve --cache-only. The two submissions are the page\'s own bodies for records the fixture builder computed; every other write is blocked.' });
  await writeFile(join(output, 'report.json'), JSON.stringify(report, null, 2) + '\n', { mode: 0o600 });
  console.log(JSON.stringify({ output, totals: report.totals, failure }));
  await context?.close(); await browser?.close();
}
