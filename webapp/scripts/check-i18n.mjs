import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { resolveLocale, translateText, retentionTerminology, localize, formatDate } from '../lib/i18n/core.ts';
import { localizedRecordTitle, localizedEditorParentTitle, recordSearchText } from '../lib/i18n/records.ts';
import { comparisonConclusion, comparisonNotes, decisionMarkdown, designCSV, qualification, jointDecisionThresholds, restoreDesignEvaluation, tryComparisonDesign } from '../lib/design-decision.ts';
import { requestKey } from '../lib/local-compute.ts';
import { sourceKey } from '../lib/source-reception.ts';
import catalog from '../lib/i18n/catalog.json' with { type: 'json' };
import simulationCatalog from '../lib/i18n/simulation-catalog.json' with { type: 'json' };
import researchWorkflowCatalog from '../lib/i18n/research-workflow-catalog.json' with { type: 'json' };
import layoutRecommendationCatalog from '../lib/i18n/layout-recommendation-catalog.json' with { type: 'json' };
import { recommendMultiHead, recommendSingleHead } from '../lib/layout-recommendation.ts';
import { baseMissing, damagedNotice, headInstallTargets, repairCommand, sharedHeadShortfall } from '../lib/data-readiness.ts';
import { METHOD_ENTRIES, METHOD_GROUPS, docsHref, methodEntryDoc, movedSection } from '../lib/method-index.ts';
import { COPYRIGHT_NOTICE, copyrightHref, isCopyrightHash } from '../lib/copyright.ts';
import { documentationHref, METHOD_CONTENTS } from '../lib/documentation.ts';
import { USAGE_EXPLANATIONS, guideManualHrefs } from '../lib/usage-guide.ts';
import { preserveResultsContext, resultsViewHref, resultQualification, savedLayoutActions } from '../lib/results-library.ts';
import { PARETO_OBJECTIVES } from '../lib/pareto.ts';

const root = path.resolve(import.meta.dirname, '..');
// Compile UI fixtures in memory for server-render unit tests; this is not a
// browser or a DOM text-replacement system. No app/data files are generated.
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
const render = (component, props, locale) => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const visibleText = html => html.replace(/<(script|style|pre|code)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, '').replaceAll('简体中文', '');

void test('usage and methods are separate bilingual pages with preserved content and working section links', () => {
  const Guide = loadUI('app/guide/page.tsx').default;
  const Method = loadUI('app/method/page.tsx').default;
  for (const locale of ['zh-CN', 'en']) {
    const guide = render(Guide, {}, locale), method = render(Method, {}, locale);
    if (locale === 'en') assert.doesNotMatch(visibleText(guide), /[\u3400-\u9fff]/);
    assert.match(guide, /aria-current="page"[^>]*>User Guide|使用指南|User Guide/);
    assert.equal(USAGE_EXPLANATIONS.length, 7);
    for (const [, body] of USAGE_EXPLANATIONS) assert.ok(guide.includes(renderToStaticMarkup(React.createElement(React.Fragment, null, translateText(body, locale)))), body);
    // Coordinate import evaluates designs of 8 to 64 points (plan 0005, slice 4); the guide says so in both languages.
    assert.ok(visibleText(guide).includes(locale === 'en' ? 'Coordinate Import evaluates external 8–64-point designs' : '坐标导入既可评估外部8–64点坐标'), locale);
    assert.ok(!visibleText(guide).includes(locale === 'en' ? 'external 64-point designs' : '外部64点坐标'), locale);
    for (const id of ['purpose', 'compare', 'design', 'electrodes', 'reception', 'reading', 'records']) {
      assert.equal((guide.match(new RegExp('id="usage-' + id + '"', 'g')) ?? []).length, 1);
      assert.ok(guide.includes('href="#usage-' + id + '"'));
    }
    assert.equal((guide.match(/id="usage-manuals"/g) ?? []).length, 1);
    const expectedGithub = guideManualHrefs(locale, 'github', false);
    assert.equal((guide.match(new RegExp('href="' + expectedGithub.userManual.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '"', 'g')) ?? []).length, 2);
    assert.equal((guide.match(new RegExp('href="' + expectedGithub.installation.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '"', 'g')) ?? []).length, 2);
    assert.ok(guide.includes('href="' + expectedGithub.sourceInstallation + '"'));
    assert.ok(guide.includes('href="' + expectedGithub.commandLine + '"'));
    if (locale === 'zh-CN') assert.doesNotMatch(guide, /href="[^"]*\/docs\/command-line\.md/);
    assert.match(guide, locale === 'en' ? /Complete Illustrated User Manual/ : /完整图文使用手册/);
    assert.match(guide, locale === 'en' ? /Installation Manual/ : /完整安装手册/);
    const expectedLocal = guideManualHrefs(locale, 'local', false);
    assert.equal(expectedLocal.userManual, locale === 'zh-CN' ? '/docs/zh-CN/user-manual.zh-CN/' : '/docs/user-manual/');
    assert.equal(expectedLocal.installation, locale === 'zh-CN' ? '/docs/zh-CN/installation.zh-CN/' : '/docs/installation/');
    assert.equal(expectedLocal.commandLine, locale === 'zh-CN' ? '/docs/zh-CN/user-manual.zh-CN/#11-命令行全功能速查与自动化脚本示例' : '/docs/command-line/');
    assert.deepEqual(guideManualHrefs(locale, 'github', true), { ...expectedLocal, external: false });
    assert.ok(!guide.includes('id="retention-guide"'));
    assert.ok(!method.includes('id="usage-purpose"'));
    for (const entry of METHOD_ENTRIES) {
      const count = methodEntryDoc(entry, locale) ? 1 : 0;
      for (const id of entry.ids) assert.equal((method.match(new RegExp('id="' + id + '"', 'g')) ?? []).length, count, id);
    }
    for (const [id] of METHOD_CONTENTS) {
      const group = METHOD_GROUPS.find(group => group.id === id);
      const count = !group || group.entries.some(entry => methodEntryDoc(entry, locale)) ? 1 : 0;
      assert.equal((method.match(new RegExp('id="' + id + '"', 'g')) ?? []).length, count, id);
    }
    for (const match of guide.matchAll(/href="\/method#([^"&]+)"/g)) assert.ok(method.includes('id="' + match[1] + '"'), match[1]);
  }
});

void test('documentation navigation retains the original working query across both pages and rejects external returns', () => {
  const search = '?ar=32&record=abc&sourceMode=multi_source&region=frontal&seed=2026';
  const guide = new URL(documentationHref('/reception', search, 'guide', 'usage-reception'), 'http://localhost');
  const method = new URL(documentationHref(guide.pathname, guide.search, 'method', 'simulation-sources'), guide);
  const back = new URL(documentationHref(method.pathname, method.search, 'guide'), method);
  for (const url of [guide, method, back]) {
    assert.equal(url.searchParams.get('ar'), '32');
    assert.equal(url.searchParams.get('returnTo'), '/reception' + search);
  }
  assert.equal(method.hash, '#simulation-sources');
  assert.equal(new URL(copyrightHref('/guide', guide.search, 'about-copyright'), guide).searchParams.get('returnTo'), '/reception' + search);
  for (const bad of ['https://example.com', '//example.com', '/unsupported']) {
    const url = new URL(documentationHref('/guide', '?ar=32&returnTo=' + encodeURIComponent(bad), 'method'), guide);
    assert.equal(url.searchParams.get('returnTo'), '/?ar=32');
  }
});

void test('locale resolution honors explicit choice and browser language quality', () => {
  assert.equal(resolveLocale('en', 'zh-CN'), 'en');
  assert.equal(resolveLocale('zh-CN', 'en-US'), 'zh-CN');
  assert.equal(resolveLocale(null, 'zh-TW, en;q=0.8'), 'zh-CN');
  assert.equal(resolveLocale(null, 'en;q=0.9, zh;q=0.5'), 'en');
  assert.equal(resolveLocale(null, 'zh;q=0, en;q=0.3'), 'en');
  assert.equal(resolveLocale('invalid', 'de-DE'), 'en');
});

void test('catalog has unique sources, both languages, and matching typed placeholder indices', () => {
  const sources = new Set();
  for (const [id, entry] of Object.entries(catalog)) {
    assert.ok(entry.source && entry.en, id);
    assert.ok(!sources.has(entry.source), id); sources.add(entry.source);
    assert.doesNotMatch(entry.en, /[\u3400-\u9fff]/, id);
    const tokens = s => [...s.matchAll(/\{\{(\d+)\}\}/g)].map(m=>m[1]).sort((a,b)=>Number(a)-Number(b));
    assert.deepEqual(tokens(entry.source), tokens(entry.en), id);
  }
});

void test('recommendation renders recorded counts, held-out scores, and saved layout actions in both languages', () => {
  const { LayoutRecommendationResults, LayoutRecommendationSection } = loadUI('features/design/layout-recommendation-section.tsx');
  const { MAPPED_SPACING_REFUSED } = loadUI('client/layout-recommendation.ts');
  const knownSources = new Set();
  for (const file of fs.readdirSync(path.join(root, 'lib/i18n')).filter(name => name.endsWith('-catalog.json') || name === 'catalog.json')) {
    if (file === 'layout-recommendation-catalog.json') continue;
    for (const entry of Object.values(loadUI(`lib/i18n/${file}`))) knownSources.add(entry.source);
  }
  for (const entry of Object.values(layoutRecommendationCatalog)) {
    assert.ok(!knownSources.has(entry.source), entry.source);
    knownSources.add(entry.source);
    assert.doesNotMatch(entry.en, /[\u3400-\u9fff]/);
    const tokens = text => [...text.matchAll(/\{\{(\d+)\}\}/g)].map(match => Number(match[1])).sort((a, b) => a - b);
    assert.deepEqual(tokens(entry.source), tokens(entry.en));
  }

  const request = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 16 };
  const thresholds = { minFieldPercent: 60, maxMedianMm: 32 };
  const selection = { mode: 'single', request, designHeads: [], holdoutHeads: [], maxElectrodes: 16, thresholds };
  const model = head_id => ({ head_id, dataset: 'IXI', subject: head_id });
  const heads = { heads: ['head1', 'head2', 'head3'].map(model), error: '' };
  const candidate = (id, electrodeCount, field_relative) => ({
    id: id.repeat(64), electrodeCount, radiusMm: 35, spacingMm: 4, seedIndex: 0, recordId: id.repeat(64),
    metrics: { field_relative, sensitivity_tail: .65, median_mm: 25, p90_mm: 45 }, status: 'evaluated',
  });
  const candidates = [candidate('a', 8, .62), candidate('b', 16, .68)];
  const single = {
    mode: 'single', plan: selection, searchedCounts: [8, 12, 16], searchComplete: true, candidates,
    searches: [{ headId: '', electrodeCount: 12, spacingMm: 4, seedIndex: 0, objective: 'field', status: 'no_layout' }],
    single: recommendSingleHead(candidates, thresholds),
  };
  const sharedCandidates = [
    { ...candidate('a', 32, .62), layoutRecordId: 'a'.repeat(64), evaluations: [
      { headId: 'head1', status: 'evaluated', metrics: candidates[0].metrics, mappedMinimumSpacingMm: 4.15 },
      { headId: 'head2', status: 'geometry_refused', reason: MAPPED_SPACING_REFUSED, mappedMinimumSpacingMm: 3.59 },
    ] },
    { ...candidate('c', 48, .68), spacingMm: 3.8, layoutRecordId: 'c'.repeat(64), evaluations: [
      { headId: 'head1', status: 'evaluated', metrics: candidates[0].metrics, mappedMinimumSpacingMm: 4.01 },
      { headId: 'head2', status: 'evaluated', metrics: candidates[1].metrics, mappedMinimumSpacingMm: 4.17 },
      { headId: 'head3', status: 'evaluated', recordId: 'e'.repeat(64), metrics: candidates[1].metrics, mappedMinimumSpacingMm: 3.91 },
    ] },
    { ...candidate('d', 64, .68), spacingMm: 4.5, layoutRecordId: 'd'.repeat(64), evaluations: [
      { headId: 'head1', status: 'evaluated', metrics: candidates[1].metrics, mappedMinimumSpacingMm: 4.51 },
      { headId: 'head2', status: 'evaluated', metrics: candidates[1].metrics, mappedMinimumSpacingMm: 4.68 },
      { headId: 'head3', status: 'evaluated', recordId: 'f'.repeat(64), metrics: candidates[0].metrics, mappedMinimumSpacingMm: 4.66 },
    ] },
  ];
  const sharedOptions = { designHeadIds: ['head1', 'head2'], holdoutHeadIds: ['head3'], thresholds, policy: 'joint' };
  const sharedRanking = recommendMultiHead(sharedCandidates, sharedOptions);
  const shared = {
    mode: 'shared', plan: { ...selection, mode: 'shared', maxElectrodes: 64, designHeads: ['head1', 'head2'], holdoutHeads: ['head3'] },
    searchedCounts: [32, 48, 64], searchComplete: true, candidates: sharedCandidates,
    searches: [{ spacingMm: 4, electrodeCount: 64, seedIndex: 0, objective: 'field', status: 'no_layout' }],
    shared: sharedRanking,
    settings: [
      { spacingMm: 3.8, electrodeCount: 48, status: 'ready', best: sharedRanking.rows[1] },
      { spacingMm: 4, electrodeCount: 32, status: 'geometry_refused', best: sharedRanking.rows[0] },
      { spacingMm: 4, electrodeCount: 64, status: 'not_found', best: null },
      { spacingMm: 4.5, electrodeCount: 64, status: 'ready', best: sharedRanking.rows[2] },
      { spacingMm: 7, electrodeCount: 48, status: 'incomplete', best: { ...sharedRanking.rows[1], design: {
        ...sharedRanking.rows[1].design, heads: sharedRanking.rows[1].design.heads.map((head) => head.headId === 'head2' ? { ...head, state: 'unavailable' } : head),
      } } },
    ],
  };

  for (const locale of ['en', 'zh-CN']) {
    const form = render(LayoutRecommendationSection, { request, heads, ar: 73 }, locale);
    const singleHtml = render(LayoutRecommendationResults, { result: single, heads, ar: 73 }, locale);
    const sharedHtml = render(LayoutRecommendationResults, { result: shared, heads, ar: 73 }, locale);
    assert.match(form, /<section id="layout-recommendation"/);
    assert.match(form, /<option value="extended">/);
    assert.match(form, locale === 'en' ? /Maximum median localization error/ : /定位误差中位数上限/);
    assert.match(singleHtml, /\+6\.00/);
    assert.match(visibleText(countCell(countRow(singleHtml, 16), 'change')), /8.*\+6\.00/);
    assert.match(singleHtml, new RegExp(`/layout\\?id=${'b'.repeat(64)}&amp;ar=73`));
    assert.match(singleHtml, locale === 'en' ? /No layout found in this search/ : /本次搜索未得到布局/);
    assert.match(sharedHtml, locale === 'en' ? /Highest field retention meeting the requirements/ : /达标方案中模型场重建保留率最高/);
    assert.match(sharedHtml, locale === 'en' ? /Fewest electrodes meeting the requirements/ : /达标方案中电极最少/);
    assert.match(sharedHtml, locale === 'en' ? /differ by 16 electrodes and 6\.00 percentage points/ : /相差 16 个电极，最低模型场重建保留率相差 6\.00 个百分点/);
    assert.match(sharedHtml, locale === 'en' ? /Results on held-out heads/ : /留出头模的验证结果/);
    assert.match(sharedHtml, locale === 'en' ? /Geometry requirements failed/ : /几何条件未通过/);
    assert.match(sharedHtml, locale === 'en' ? /below the design minimum/ : /映射后的最小电极间距低于设计要求/);
    assert.match(sharedHtml, new RegExp(`/layout\\?id=${'e'.repeat(64)}&amp;ar=73`));
    assert.match(sharedHtml, new RegExp(`/layout\\?id=${'f'.repeat(64)}&amp;ar=73`));
    assert.match(sharedHtml, locale === 'en' ? /1 of 2 heads met the requirements/ : /1 \/ 2 个头模达到要求/);
    assert.match(sharedHtml, /data-shared-setting="3.8:48"/);
    assert.match(sharedHtml, /data-shared-setting="4:64"/);
    assert.match(sharedHtml, locale === 'en' ? /Actual minimum spacing/ : /实际最小间距/);
    const actualCell = (setting) => sharedHtml.split(`data-shared-setting="${setting}"`)[1].split('</tr>')[0].split('data-actual-spacing="true">')[1].split('</td>')[0];
    assert.match(visibleText(actualCell('3.8:48')), /4\.01 mmhead1/);
    assert.doesNotMatch(actualCell('3.8:48'), /3\.91|head3/);
    assert.match(visibleText(actualCell('4:32')), /3\.59 mmhead2/);
    assert.equal(actualCell('4:64'), '—');
    assert.equal(actualCell('7:48'), '—');
    assert.match(sharedHtml, locale === 'en' ? /No layout found within the search budget/ : /搜索预算内未找到布局/);

    const same = { ...shared, shared: recommendMultiHead(sharedCandidates.slice(0, 2), sharedOptions), settings: [] };
    const sameHtml = render(LayoutRecommendationResults, { result: same, heads, ar: 73 }, locale);
    assert.match(sameHtml, locale === 'en' ? /Highest field retention and fewest electrodes/ : /达标方案中保留率最高且电极最少/);
    const detailHeading = locale === 'en' ? /<h4[^>]*>Results on held-out heads<\/h4>/g : /<h4[^>]*>留出头模的验证结果<\/h4>/g;
    assert.equal([...sameHtml.matchAll(detailHeading)].length, 1);

    const noThresholds = { ...shared, shared: recommendMultiHead(sharedCandidates, { ...sharedOptions, thresholds: {} }) };
    const noThresholdsHtml = render(LayoutRecommendationResults, { result: noThresholds, heads, ar: 73 }, locale);
    assert.match(noThresholdsHtml, locale === 'en' ? /Set performance requirements/ : /填写性能要求后/);
    assert.doesNotMatch(noThresholdsHtml, locale === 'en' ? /Fewest electrodes meeting the requirements/ : /达标方案中电极最少/);
    if (locale === 'en') assert.doesNotMatch(visibleText(form + singleHtml + sharedHtml + sameHtml + noThresholdsHtml), /[\u3400-\u9fff]/);
  }
});

const countRow = (html, count) => {
  const row = html.split(`data-single-count="${count}"`)[1];
  assert.ok(row, `Missing result for ${count} electrodes`);
  return row.split('</tr>')[0];
};
const countCell = (row, name) => row.split(`data-result="${name}"`)[1].split('</td>')[0];

void test('each count links its passing and overall scores to their own assessments in both languages', () => {
  const { LayoutRecommendationResults } = loadUI('features/design/layout-recommendation-section.tsx');
  const candidate = (id, electrodeCount, field_relative, median_mm) => ({
    id, electrodeCount, radiusMm: 35, seedIndex: 0, layoutRecordId: 'f'.repeat(64),
    metrics: { field_relative, median_mm, sensitivity_tail: .4, p90_mm: 30 }, status: 'evaluated',
  });
  const r = candidate('R', 32, .72, 15);
  const a = { ...candidate('A', 48, .8, 25), recordId: 'a'.repeat(64) };
  const b = { ...candidate('B', 48, .75, 15), recordId: 'b'.repeat(64), seedIndex: 1 };
  for (const locale of ['zh-CN', 'en']) {
    const en = locale === 'en';
    const show = (thresholds, candidates = [r, a, b], searches = []) => {
      const result = {
        mode: 'single', plan: { request: {}, designHeads: [], thresholds }, searches,
        searchedCounts: [...new Set(candidates.map(c => c.electrodeCount))], searchComplete: !searches.length,
        candidates, single: recommendSingleHead(candidates, thresholds),
      };
      const html = render(LayoutRecommendationResults, { result, heads: { heads: [] }, ar: 73 }, locale);
      if (en) assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
      return html;
    };
    const limit = { maxMedianMm: 20 };
    const html = show(limit);
    assert.match(visibleText(html.split('data-run-thresholds')[1].split('</p>')[0]), /≤ 20 mm/);
    const row = countRow(html, 48);
    const passing = countCell(row, 'primary'), overall = countCell(row, 'overall');
    assert.match(passing, /75\.00%/);
    assert.match(passing, en ? /Requirements met/ : /达到性能要求/);
    assert.match(passing, new RegExp(`id=${b.recordId}&amp;ar=73`));
    assert.doesNotMatch(passing, /80\.00%|id=aaaa|id=ffff/);
    assert.match(overall, /80\.00%/);
    assert.match(overall, en ? /Below requirements/ : /未达到性能要求/);
    assert.match(overall, /25(?:\.00)? mm.*≤ 20 mm/);
    assert.match(overall, new RegExp(`id=${a.recordId}&amp;ar=73`));
    assert.doesNotMatch(overall, /75\.00%|id=bbbb|id=ffff/);
    assert.match(visibleText(countCell(row, 'change')), /32.*\+3\.00/);
    assert.match(countCell(countRow(html, 32), 'primary'), en ? /Search record/ : /搜索记录/);
    assert.doesNotMatch(countRow(show(limit, [{ ...r, layoutRecordId: undefined }]), 32), /href=/);

    const open = countRow(show({}), 48);
    assert.match(open, /80\.00%/);
    assert.match(open, /\+8\.00/);
    assert.match(open, en ? /no performance thresholds/i : /未设性能门槛/);
    assert.doesNotMatch(open, /data-result="overall"|Requirements met|达到性能要求/);
    const late = show(limit, [r, a, b, candidate('C', 64, .77, 15)],
      [{ electrodeCount: 48, deadlineLimited: true, status: 'candidate', objective: 'field', seedIndex: 0, spacingMm: 4 }]);
    assert.doesNotMatch(countRow(late, 48), /80\.00|75\.00|\+8\.00|\+3\.00/);
    assert.match(countRow(late, 48), en ? /time limit/i : /时间上限/);
    assert.match(visibleText(countCell(countRow(late, 64), 'change')), /32.*\+5\.00/);
    assert.doesNotMatch(late.split('<table')[0], /<h4/);
    const limits = { minFieldPercent: 81, minAmplitudePercent: 50, maxMedianMm: 20, maxP90Mm: 29 };
    const failed = countRow(show(limits), 48);
    assert.match(countCell(failed, 'primary'), en ? /No qualifying layout/ : /无达标布局/);
    const required = en ? 'Required' : '要求';
    for (const reason of [`80% · ${required} ≥ 81%`, `40% · ${required} ≥ 50%`, `25 mm · ${required} ≤ 20 mm`, `30 mm · ${required} ≤ 29 mm`]) {
      assert.ok(visibleText(countCell(failed, 'overall')).includes(reason), reason);
    }
    assert.doesNotMatch(countCell(failed, 'change'), /\+8\.00/);
    const close = countRow(show(limit, [r, candidate('X', 48, .8, 20.001), b]), 48);
    assert.match(visibleText(countCell(close, 'overall')), /20\.001 mm.*≤ 20 mm/);
    const partial = countRow(show(limit, [r, candidate('X', 48, .8, null), b]), 48);
    assert.match(countCell(partial, 'primary'), en ? /Qualification incomplete/ : /达标评价不完整/);
    assert.match(countCell(partial, 'overall'), /80\.00%/);
    const missing = countRow(show(limit, [r, candidate('X', 48, null, 12), b]), 48);
    assert.doesNotMatch(missing, /75\.00%|\+3\.00/);
    assert.match(missing, en ? /Field retention unavailable/ : /场重建保留率缺失/);
    const refused = countRow(show({}, [r, { ...a, status: 'geometry_refused' }]), 48);
    assert.match(refused, en ? /Geometry requirements failed/ : /几何条件未通过/);
    assert.doesNotMatch(refused, /80\.00%/);
    const invalid = show({ maxP90Mm: -1 });
    assert.match(invalid, /role="alert"/);
    assert.doesNotMatch(invalid, /<table|<h4/);
    for (const [field, pattern] of [[.70, /-2\.00/], [.72, /\b0\.00/], [.7201, /\+0\.01/], [.7199, /-0\.01/],
      [.72001, en ? /Gain below 0\.01/ : /提高不足 0\.01/], [.71999, en ? /Loss below 0\.01/ : /下降不足 0\.01/]]) {
      const change = countCell(countRow(show(limit, [r, candidate('F', 48, field, 15)]), 48), 'change');
      assert.match(change, pattern);
      assert.doesNotMatch(change, /[+-]0\.00/);
    }
  }
});

void test('pages wait for the base model data, call damaged packages damaged, and tell installed heads from chosen ones', () => {
  const { LayoutRecommendationSection, SharedHeadsNotice } = loadUI('features/design/layout-recommendation-section.tsx');
  const { DamagedDataBanner } = loadUI('features/workspace/data-notice.tsx');
  const request = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 16 };
  const model = head_id => ({ head_id, dataset: 'IXI', subject: head_id });
  const heads = { heads: ['ernie_xh', 'ixi002'].map(model), error: '' };
  const status = { installed_form: false, cache_only: false, base_ready: false,
    downloadable_packages: ['base', 'scalp-node-table', 'head-ernie_xh', 'head-ernie_hd'] };
  const damaged = { ...status, base_ready: true, damaged_packages: ['base', 'head-ixi002'] };

  assert.equal(baseMissing(null), false);
  assert.equal(baseMissing(status), true);
  assert.equal(baseMissing({ ...status, cache_only: true }), false);
  assert.equal(baseMissing({ ...status, base_ready: true }), false);
  assert.equal(sharedHeadShortfall([], 0), 'none');
  assert.equal(sharedHeadShortfall(['ernie_xh'], 1), 'one');
  assert.equal(sharedHeadShortfall(['ernie_xh', 'ixi002'], 1), 'select');
  assert.equal(sharedHeadShortfall(['ernie_xh', 'ixi002'], 2), null);
  assert.deepEqual(headInstallTargets(['ernie_xh'], status.downloadable_packages), ['head-ernie_hd']);
  assert.deepEqual(headInstallTargets([], status.downloadable_packages), ['head-ernie_xh', 'head-ernie_hd']);
  assert.deepEqual(headInstallTargets([], ['base', 'head-ernie_xh']), ['--examples']);
  assert.deepEqual(repairCommand(status, 'base'),
    { command: '.venv/bin/eeglayoutlab data remove base && .venv/bin/eeglayoutlab data install base', needsMirror: false });
  assert.deepEqual(repairCommand({ ...status, installed_form: true }, 'head-ixi002'), {
    command: 'eeglayoutlab data remove head-ixi002 && eeglayoutlab data install head-ixi002 --from "/path/to/model-mirror"',
    needsMirror: true,
  });
  assert.equal(damagedNotice(status), null);
  assert.equal(damagedNotice({ ...damaged, cache_only: true }), null);
  assert.equal(damagedNotice(damaged).base, true);
  assert.equal(damagedNotice({ ...damaged, damaged_packages: ['head-ixi002'] }).base, false);

  const submit = /<button(?=[^>]*type="submit")(?=[^>]*disabled="")[^>]*>/;
  const name = id => id;
  for (const locale of ['en', 'zh-CN']) {
    const blocked = render(LayoutRecommendationSection, { request, heads, ar: 73, dataStatus: status }, locale);
    assert.match(blocked, locale === 'en' ? /The base model data \(base\) is not installed, so a recommendation cannot start yet/
      : /尚未安装基础模型数据（base），暂时不能开始推荐/);
    assert.match(blocked, submit);
    const ready = render(LayoutRecommendationSection, { request, heads, ar: 73, dataStatus: { ...status, base_ready: true } }, locale);
    assert.doesNotMatch(ready, /暂时不能开始推荐|cannot start yet/);

    const none = render(SharedHeadsNotice, { heads: { heads: [], error: '' }, status, name }, locale);
    assert.match(none, locale === 'en' ? /A shared layout needs at least two installed heads, and none is installed/
      : /共用布局至少需要两个已安装的头模，目前没有安装任何头模/);
    assert.match(none, /data install head-ernie_xh/);
    assert.match(none, /data install head-ernie_hd/);
    const one = render(SharedHeadsNotice, { heads: { heads: [model('ixi002')], error: '' }, status, name }, locale);
    assert.match(one, locale === 'en' ? /only one is installed: ixi002\./ : /目前只安装了 1 个：ixi002。/);
    assert.match(one, /data install head-ernie_xh/);
    assert.doesNotMatch(one, /data install head-ixi002/);
    assert.equal(render(SharedHeadsNotice, { heads, status, name }, locale), '');
    assert.equal(render(SharedHeadsNotice, { heads: { heads: [], error: '', loading: true }, status, name }, locale), '');
    assert.equal(render(SharedHeadsNotice, { heads: { heads: [], error: 'unreadable' }, status, name }, locale), '');

    const banner = render(DamagedDataBanner, { status: damaged }, locale);
    assert.match(banner, locale === 'en' ? /Installed but damaged data packages: base, head-ixi002/ : /数据包已安装但已损坏：base、head-ixi002/);
    assert.match(banner, /data-damaged-packages="base head-ixi002"/);
    assert.match(banner, />\.venv\/bin\/eeglayoutlab data remove base &amp;&amp; \.venv\/bin\/eeglayoutlab data install base</);
    assert.match(banner, /data remove head-ixi002 &amp;&amp; \.venv\/bin\/eeglayoutlab data install head-ixi002 --from &quot;\/path\/to\/model-mirror&quot;</);
    assert.match(banner, locale === 'en' ? /Get the data mirror for this version from the maintainer/ : /请向维护者获取与当前版本匹配的数据镜像/);
    assert.equal(render(DamagedDataBanner, { status }, locale), '');
    if (locale === 'en') assert.doesNotMatch(visibleText(blocked + none + one + banner), /[㐀-鿿]/);
  }

  // The pages that list saved records say why they cannot list them without base (the library answers its 500 then,
  // as Node did): the listing checks every record against the base model data.
  const { resolveDataNotice } = loadUI('components/data-readiness-notice.tsx');
  const records = resolveDataNotice(status, 'records');
  assert.equal(records.title, '尚未安装基础模型数据（base）');
  assert.equal(records.command, '.venv/bin/eeglayoutlab data install base');
  assert.equal(translateText(records.body, 'en'), 'Saved calculation records are checked against the base model data before they are listed. '
    + 'Install the base model data (base, about 0.41 GB); the service does not need a restart.');
  assert.equal(resolveDataNotice({ ...status, base_ready: true, scalp_node_table_ready: false }, 'records'), null);
  for (const page of ['features/library/library-workspace.tsx', 'features/overview/overview-workspace.tsx', 'features/projects/projects-workspace.tsx'])
    assert.match(fs.readFileSync(path.join(root, page), 'utf8'), /<DataNotice scope="records"/, page);

  // The refusals of the service and the command line (jobs/missing_data.py) read in English through the catalog.
  assert.equal(translateText('尚未安装基础模型数据（数据包 base）；未进行计算', 'en'),
    'Base model data (the data package base) is not installed; nothing was computed');
  assert.equal(translateText('共用布局至少需要两个已安装的设计头模，目前只安装了 1 个（ernie_xh）；未进行计算。安装命令：eeglayoutlab data install '
    + 'head-ernie_hd && eeglayoutlab data install head-ixi002 --from <URL|DIR>（head-ixi002 尚未发布，须用 --from 指定数据镜像）', 'en'),
  'A shared layout needs at least two installed design heads, and only one is installed (ernie_xh); nothing was computed. '
    + 'Install with: eeglayoutlab data install head-ernie_hd && eeglayoutlab data install head-ixi002 --from <URL|DIR> '
    + '(head-ixi002 not published yet: name a data mirror with --from)');
  assert.equal(translateText('共用布局所选的头模尚未安装：head-ixi002、head-ixi013；未进行计算。安装命令：eeglayoutlab data install head-ixi002 '
    + 'head-ixi013 --from <URL|DIR>（head-ixi002、head-ixi013 尚未发布，须用 --from 指定数据镜像）', 'en'),
  'The heads chosen for the shared layout are not installed: head-ixi002, head-ixi013; nothing was computed. Install with: '
    + 'eeglayoutlab data install head-ixi002 head-ixi013 --from <URL|DIR> (head-ixi002, head-ixi013 not published yet: '
    + 'name a data mirror with --from)');
  assert.equal(translateText('共用布局至少需要两个已安装的设计头模，目前没有安装任何头模；未进行计算。安装命令：eeglayoutlab data install head-ernie_xh', 'en'),
    'A shared layout needs at least two installed design heads, and none is installed; nothing was computed. Install with: '
    + 'eeglayoutlab data install head-ernie_xh');
  assert.equal(translateText('共用布局所选的头模既未安装，也不在本版本的数据包索引中：nosuch；未进行计算', 'en'),
    "The heads chosen for the shared layout are neither installed nor in this version's package index: nosuch; nothing was computed");
});

void test('translation preserves numbers, absent metrics, raw objects, and schema values', () => {
  const data = Object.freeze({ name: '用户布局', mode: 'preset', mask_codes: ['AL', 'AR'], values: [null, undefined, -0.2, 1.1] });
  assert.strictEqual(localize(data, 'en'), data);
  assert.equal(translateText('-20.00%', 'en'), '-20.00%');
  assert.equal(translateText('110.00%', 'en'), '110.00%');
  assert.equal(translateText('尚未计算', 'en'), 'Not yet calculated');
  assert.notEqual(translateText('指标无法计算', 'en'), '0');
  assert.equal(retentionTerminology('AR'), 'AR');
  assert.equal(translateText('AR', 'en'), 'AR');
  assert.equal(translateText('FM + AL + AR', 'en'), 'FM + AL + AR');
  assert.equal(retentionTerminology('2区 · AL + AR · 半径≤35 mm'), '2区 · AL + AR · 半径≤35 mm');
  assert.equal(retentionTerminology('AL + AR · AR阈值90%'), 'AL + AR · 最低保留要求90%');
  // Listed items keep 、 in Chinese and take commas in English.
  assert.equal(translateText('低于参考线：场重建保留率、定位效用保留率', 'en').trim(), 'below reference line: Model-based field reconstruction retention, Localization utility retention');
  assert.equal(translateText('低于参考线：场重建保留率、定位效用保留率', 'zh-CN'), '低于参考线：模型场重建保留率、定位效用保留率');
  // A short label template (头模：{{0}}) is below the template weight; its full-width colon still becomes ': '.
  assert.equal(translateText('头模：ixi002', 'en'), 'Head model: ixi002');
  assert.equal(translateText('头模：ixi002', 'zh-CN'), '头模：ixi002');
});

void test('template messages interpolate values and legacy titles without unresolved Han text', () => {
  for (const value of ['已选2/4个区域的部位。请补全每个区域后开始计算。', '3区 · 双耳后＋前额 · 半径≤35 mm · 点距4 mm · 场与敏感度优化', '计算结果校验失败：区域几何无效']) {
    assert.doesNotMatch(translateText(value, 'en'), /[\u3400-\u9fff]|\{\{\d/);
  }
});

const record = {
  id: 'a'.repeat(64), dataset_id: 'cache', label: '原始中文标题', region_count: 2, mode: 'preset', status: 'completed', compatible: true,
  request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL','AR'] }, radius_cap_mm: 35, spacing_mm: 4,
  metrics: { field_relative: -0.125, sensitivity_tail: .2, localization_relative: .3, median_mm: 20, p90_mm: 45, reference_field_absolute: .99, reference_median_mm: 10 },
  geometry: { union_area_cm2: 44 }, provenance: { original_label: '原始中文', sha256: 'b'.repeat(64) },
};

void test('results views retain each other’s controls, selected record, sorting, and threshold', () => {
  const search = '?ar=32&domain=low_hair_free&area=60&r=4&metric=sensitivity_tail&filter=cache&regions=2&kind=editor&electrodes=56&location=AR&q=%E8%80%B3&page=3&sort=oldest&record=' + record.id;
  const overview = new URL(resultsViewHref('overview', search, record), 'http://localhost');
  const adjusted = new URL(preserveResultsContext('/?ar=46&domain=whole_scalp_free&area=180&r=6&metric=field_relative', overview.search), overview);
  const listing = new URL(resultsViewHref('records', adjusted.search), adjusted);
  assert.equal(listing.pathname, '/library');
  for (const [key, expected] of Object.entries({ ar: '46', domain: 'whole_scalp_free', area: '180', r: '6', metric: 'field_relative', filter: 'cache', regions: '2', kind: 'editor', electrodes: '56', location: 'AR', q: '耳', page: '3', sort: 'oldest', record: record.id })) assert.equal(listing.searchParams.get(key), expected, key);
  const cleared = new URL(preserveResultsContext('/library?ar=46&sort=newest', listing.search), listing);
  for (const key of ['filter', 'record', 'q', 'page', 'regions', 'kind', 'electrodes', 'location']) assert.equal(cleared.searchParams.has(key), false, key);
  assert.equal(cleared.searchParams.get('area'), '180');
  assert.equal(new URL(resultsViewHref('records', '?ar=32', record), listing).searchParams.get('record'), record.id);
});

void test('shared saved-layout details separate evaluation from qualification and gate downstream actions', () => {
  const { SavedLayoutContent } = loadUI('components/saved-layout-details.tsx');
  const { SiteHeader } = loadUI('components/site-header.tsx');
  const { ResultsNavigation } = loadUI('components/results-navigation.tsx');
  const fixture = { ...record, layout: {
    xyzMm: Array.from({ length: 64 }, () => [0, 0, 0]), referenceXyzMm: Array.from({ length: 64 }, () => [0, 0, 0]),
    regionIndices: Array.from({ length: 64 }, (_, i) => i < 32 ? 0 : 1), regionPatchVertexIndices: [[0], [1]],
  }, geometry: { ...record.geometry, common_graph_radius_mm: 35 } };
  const noLayout = { ...fixture, status: 'no_layout', layout: null, metrics: null };
  assert.equal(resultQualification(noLayout, 32), '无法判断');
  assert.equal(resultQualification(fixture, 32), '低于参考线 τ');
  const before = JSON.stringify(fixture);
  for (const locale of ['zh-CN', 'en']) {
    const html = render(SavedLayoutContent, { record: fixture, ar: 32, returnHref: '/library?ar=32' }, locale);
    const empty = render(SavedLayoutContent, { record: noLayout, ar: 32, returnHref: '/library?ar=32' }, locale);
    const menu = render(SiteHeader, { current: 'library', arPercent: 32, returnHref: '/library?ar=32' }, locale);
    const views = render(ResultsNavigation, { view: 'records', here: '/library?ar=32', selected: fixture }, locale);
    if (locale === 'en') for (const content of [html, empty, menu, views]) assert.doesNotMatch(visibleText(content), /[\u3400-\u9fff]/);
    assert.match(html, /32 \+ 32/); assert.match(html, /-12.50%/);
    assert.match(html, /\/electrodes\?parent=/); assert.match(html, /\/reception\?record=/);
    assert.doesNotMatch(empty, /href="\/reception\?/); assert.doesNotMatch(empty, /href="\/electrodes\?/);
    assert.match(empty, /href="\/design\?saved=/);
    assert.equal((menu.match(/aria-current="page"/g) ?? []).length, 2); // primary group and its visible tool tab
    assert.ok(menu.includes(locale === 'en' ? 'Layout List' : '布局列表'));
    assert.ok(views.includes(locale === 'en' ? 'Experiment Overview' : '实验总览'));
    assert.ok(views.includes(locale === 'en' ? 'All Records' : '全部记录'));
    for (const dataset_id of ['historical_area', 'offline_radius']) {
      const historical = render(SavedLayoutContent, { record: { ...fixture, dataset_id, label: 'Historical layout fixture' }, ar: 32, returnHref: '/library?ar=32' }, locale);
      assert.doesNotMatch(historical, /href="\/reception\?/);
      assert.ok(historical.includes(locale === 'en' ? 'historical protocol' : '历史协议'));
      if (locale === 'en') assert.doesNotMatch(visibleText(historical), /[\u3400-\u9fff]/);
    }
    // A radius search of 0.x (phase 4, slice 12): read, exported and cited; its request restores in the design page.
    const legacy = render(SavedLayoutContent, { record: { ...fixture, dataset_id: 'legacy_radius', compatible: false }, ar: 32, returnHref: '/library?ar=32' }, locale);
    for (const link of [/href="\/reception\?/, /href="\/electrodes\?/]) assert.doesNotMatch(legacy, link);
    assert.match(legacy, /href="\/design\?saved=/); assert.match(legacy, /href="\/decision\?/);
    assert.ok(legacy.includes(locale === 'en' ? 'saved by version 0.3 or earlier' : '0.3 及更早版本保存的记录'));
    assert.ok(legacy.includes(locale === 'en' ? 'Radius searches of 0.3 and earlier · Read only' : '0.3 及更早版本的半径搜索 · 仅供查阅'));
    if (locale === 'en') assert.doesNotMatch(visibleText(legacy), /[\u3400-\u9fff]/);
  }
  for (const dataset_id of ['legacy_radius', 'legacy_design_evaluation']) {
    const actions = savedLayoutActions({ ...fixture, dataset_id, compatible: false }, 32, '/');
    assert.deepEqual([actions.edit, actions.reception], [null, null], dataset_id);
    assert.ok(actions.compare, dataset_id);  // compared as saved; the comparison page tests nothing of it
    assert.equal(tryComparisonDesign({ ...fixture, dataset_id, compatible: false }), null, dataset_id);
    assert.equal(!!actions.design, dataset_id === 'legacy_radius', dataset_id);
  }
  // A record of 0.x is titled as the kind it is, in both languages.
  for (const [legacy, current] of [['legacy_radius', 'cache'], ['legacy_design_evaluation', 'design_evaluation']])
    for (const locale of ['zh-CN', 'en'])
      assert.equal(localizedRecordTitle({ ...fixture, dataset_id: legacy, compatible: false }, locale),
        localizedRecordTitle({ ...fixture, dataset_id: current, compatible: false }, locale), legacy);
  // A layout page of 0.x starts no study from its record (its tests and simulation are gated by dataset above).
  assert.match(fs.readFileSync(path.join(root, 'features/layout/layout-workspace.tsx'), 'utf8'),
    /\{design && !isLegacyRecord\(shown\) && <CoordinateStudyLink/);
  assert.equal(JSON.stringify(fixture), before);
  assert.equal(savedLayoutActions({ ...fixture, dataset_id: 'offline_radius' }, 32, '/').reception, null);
  assert.equal(savedLayoutActions({ ...fixture, dataset_id: 'historical_area' }, 32, '/').edit, null);
  assert.equal(savedLayoutActions({ ...fixture, layout: { ...fixture.layout, regionPatchVertexIndices: undefined } }, 32, '/').edit, null);
  // The findings page shows a record's details in place; the layout list opens the layout's page, which shows them.
  for (const [file, details] of [['features/overview/overview-workspace.tsx', /<SavedLayoutDetails/], ['features/layout/layout-workspace.tsx', /<SavedLayoutContent[^>]*returnHref=\{here\}/]]) {
    const source = fs.readFileSync(path.join(root, file), 'utf8');
    assert.match(source, details, file);
    assert.doesNotMatch(source, /<Head\b|<PerformanceSummary\b|createObjectURL/, file);
  }
  const library = fs.readFileSync(path.join(root, 'features/library/library-workspace.tsx'), 'utf8');
  assert.doesNotMatch(library, /<SavedLayoutDetails|<SavedLayoutContent/);
  assert.match(library, /layoutHref\(\{ id: row\.id \}, ar\)/);
});
void test('historical names are localized while custom names and search results remain stable', () => {
  assert.doesNotMatch(localizedRecordTitle(record, 'en'), /[\u3400-\u9fff]/);
  assert.match(recordSearchText(record), /ear/);
  assert.match(recordSearchText(record), /耳周/);
  const custom = { ...record, dataset_id: 'design_evaluation', label: '标准64导布局' };
  assert.match(localizedRecordTitle(custom, 'en'), /标准64导布局/);
  assert.equal(record.label, '原始中文标题');
});

void test('saved editor scores use a complete translated metric label with an unchanged number', () => {
  const source = fs.readFileSync(path.join(root, 'features/electrodes/electrodes-workspace.tsx'), 'utf8');
  assert.ok(source.includes("{date(r.finished_at, true)} · {tx('信号重建保留率')}{' '}"));
  assert.ok(!source.includes("tx('场重建保留率')"));
  const score = (.7039 * 100).toFixed(2) + '%';
  assert.equal(`${translateText('信号重建保留率', 'zh-CN')} ${score}`, '模型场重建保留率 70.39%');
  assert.equal(`${translateText('信号重建保留率', 'en')} ${score}`, 'Model-based field reconstruction retention 70.39%');
  assert.equal(translateText('模型场重建保留率', 'zh-CN'), '模型场重建保留率');
});

void test('edited records use structured parent locations while unavailable custom names remain untouched', () => {
  const edited = { parent_id: record.id, parent_label: '2区 · AL + AR · 半径≤35 mm' };
  const before = JSON.stringify(edited);
  const zh = localizedEditorParentTitle(edited, [record], 'zh-CN');
  const en = localizedEditorParentTitle(edited, [record], 'en');
  assert.match(zh, /左耳周扩展区 \+ 右耳周扩展区/);
  assert.doesNotMatch(zh, /最低保留要求/);
  assert.doesNotMatch(en, /[\u3400-\u9fff]/);
  assert.equal(localizedEditorParentTitle({ ...edited, parent_label: '我的 AR 研究方案' }, [], 'zh-CN'), '我的 AR 研究方案');
  assert.equal(localizedEditorParentTitle({ ...edited, parent_label: '我的 AR 研究方案' }, [], 'en'), '我的 AR 研究方案');
  assert.equal(JSON.stringify(edited), before);
});

void test('decision controls disclose all active requirements in both languages', () => {
  const { DecisionRequirements } = loadUI('features/decision/decision-requirements.tsx');
  for (const locale of ['en', 'zh-CN']) {
    const joint = render(DecisionRequirements, { thresholds: jointDecisionThresholds(90), onChange() {} }, locale);
    const custom = render(DecisionRequirements, { thresholds: { mode: 'custom', field: 90, sensitivity: null, localization: null, p90_mm: null }, onChange() {} }, locale);
    const mixed = render(DecisionRequirements, { thresholds: { mode: 'custom', field: 68, sensitivity: 30, localization: null, p90_mm: 20 }, onChange() {} }, locale);
    assert.match(joint, /90%/);
    assert.match(custom, locale === 'en' ? /Compares only model-based field reconstruction/ : /仅对照模型场重建/);
    assert.match(mixed, /68%/); assert.match(mixed, /30%/); assert.match(mixed, /20 mm/);
    if (locale === 'en') for (const html of [joint, custom, mixed]) assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
  }
});

void test('locale is absent from request/cache identity and threshold assessment', () => {
  const request = Object.freeze(record.request), before = requestKey(request);
  const source = Object.freeze({ record_id: record.id, waveform: 'burst', artifact_scale: 1, seed: 2026, brain_region: 'frontal' });
  const sourceBefore = sourceKey(source);
  const threshold = { field: 32, sensitivity: null, localization: null, p90_mm: null };
  const assessment = qualification(record, threshold);
  for (const locale of ['zh-CN','en','zh-CN']) {
    localizedRecordTitle(record, locale);
    assert.equal(requestKey(request), before); assert.equal(sourceKey(source), sourceBefore);
    assert.deepEqual(qualification(record, threshold), assessment);
  }
});

void test('localized reports preserve negative values and byte-identical raw JSON blocks', () => {
  const supplement = { label: '原始输入', values: [null, -1, 1.2] };
  const threshold = { field: 32, sensitivity: null, localization: null, p90_mm: null };
  const en = decisionMarkdown([record], threshold, supplement, 'en');
  const zh = decisionMarkdown([record], threshold, supplement, 'zh-CN');
  const blocks = s => [...s.matchAll(/```json\n([\s\S]*?)\n```/g)].map(m=>m[1]);
  assert.deepEqual(blocks(en), blocks(zh));
  assert.match(en, /-12.50%/); assert.match(zh, /-12.50%/);
  assert.doesNotMatch(en.replace(/```json[\s\S]*?```/g, ''), /[\u3400-\u9fff]/);
  const design = { name: '原始布局', xyz_mm: [[1.1,2,3]], region_indices: [0] };
  assert.equal(designCSV(design), '# coordinate_system=ernie_native_mm; unit=mm; region=zero_based\nelectrode,region,x_mm,y_mm,z_mm\nE1,0,1.1,2,3');
});

void test('header renders both language choices and all navigation in the selected language', () => {
  const { SiteHeader } = loadUI('components/site-header.tsx');
  const en = render(SiteHeader, { current: 'design', arPercent: 32 }, 'en');
  assert.match(en, /English/); assert.match(en, /简体中文/); assert.match(en, /Region Design/);
  assert.doesNotMatch(visibleText(en), /[\u3400-\u9fff]/);
  assert.match(render(SiteHeader, { current: 'design' }, 'zh-CN'), /区域设计/);
});

void test('the method index server-renders in English and links every chapter of the documentation', () => {
  const Method = loadUI('app/method/page.tsx').default;
  const html = render(Method, {}, 'en');
  const leaked = visibleText(html).match(/.{0,60}[\u3400-\u9fff].{0,100}/g);
  assert.deepEqual(leaked, null);
  // Before the local service answers, chapters open on GitHub with the same anchors.
  for (const entry of METHOD_ENTRIES) assert.ok(html.includes('href="' + docsHref(entry.doc, 'github') + '"'), entry.doc);
  for (const group of METHOD_GROUPS) assert.ok(html.includes('href="' + docsHref(group.page + '/', 'github') + '"'), group.page);
});

void test('the Chinese method index only links sections of the Chinese user manual', () => {
  const Method = loadUI('app/method/page.tsx').default;
  const html = render(Method, {}, 'zh-CN');
  const links = Array.from(html.matchAll(/href="https:\/\/github\.com\/Yiming-S\/EEGLayoutLab\/blob\/main\/docs\/([^"]+)"/g), match => match[1]);
  assert.ok(links.length > 0);
  assert.ok(links.every(link => link.startsWith('user-manual.zh-CN.md#')), links);
  for (const entry of METHOD_ENTRIES) {
    const doc = methodEntryDoc(entry, 'zh-CN');
    if (doc) assert.ok(html.includes('href="' + docsHref(doc, 'github') + '"'), doc);
  }
  assert.equal(methodEntryDoc(movedSection('#single-head-optimization'), 'zh-CN'), null);
});

void test('copyright footer and concise notice render the author, acknowledgments and third-party attribution', () => {
  const { SiteFooter } = loadUI('components/site-footer.tsx');
  const { CopyrightNotice } = loadUI('components/copyright-notice.tsx');
  const Method = loadUI('app/method/page.tsx').default;
  for (const locale of ['zh-CN', 'en']) {
    const footer = render(SiteFooter, {}, locale);
    const method = render(Method, {}, locale);
    const notice = render(CopyrightNotice, {}, locale);
    assert.match(footer, /© 2026 Yiming Shen(?! &amp;)/);
    assert.doesNotMatch(footer, /Yi Wang/);
    assert.match(footer, /#about-copyright/);
    assert.match(footer, /#third-party-licenses/);
    assert.match(footer, locale === 'en' ? /About &amp; Copyright/ : /关于与版权/);
    assert.match(footer, locale === 'en' ? /Third-Party Licenses/ : /第三方许可/);
    if (locale === 'en') assert.doesNotMatch(visibleText(footer), /[\u3400-\u9fff]/);
    assert.equal((method.match(/id="about-copyright"/g) ?? []).length, 1);
    assert.equal((method.match(/id="third-party-licenses"/g) ?? []).length, 1);
    assert.match(notice, /© 2026 Yiming Shen(?! &amp;)/);
    assert.equal((notice.match(/Yiming Shen, PhD/g) ?? []).length, 1);
    assert.equal((notice.match(/Yi Wang, PhD/g) ?? []).length, 1);
    assert.match(notice, locale === 'en' ? />Author<\/h3><p[^>]*>Yiming Shen, PhD<\/p>/ : />作者<\/h3><p[^>]*>Yiming Shen, PhD<\/p>/);
    assert.match(notice, locale === 'en'
      ? />Acknowledgments<\/h3><p[^>]*>David Degras-Valabregue, PhD<\/p><p[^>]*>Yi Wang, PhD<\/p><p[^>]*>Xi\(Chase\) Jiang, PhD<\/p>/
      : />致谢<\/h3><p[^>]*>David Degras-Valabregue, PhD<\/p><p[^>]*>Yi Wang, PhD<\/p><p[^>]*>Xi\(Chase\) Jiang, PhD<\/p>/);
    assert.match(notice, locale === 'en'
      ? /EEG Layout Lab is a tool for designing EEG electrode layouts, simulating EEG signals, and comparing layout performance\./
      : /EEG Layout Lab 用于设计脑电电极布局、模拟脑电信号和比较布局性能。/);
    assert.match(notice, locale === 'en'
      ? /The original project code and documentation are licensed under GNU GPL version 3 only \(GPL-3\.0-only\)\. You may modify and redistribute them under that license\. The software is provided without warranty\./
      : /本项目的原创代码与文档采用 GNU 通用公共许可证第3版（仅此版本，GPL-3\.0-only）。可按该许可修改和再分发，软件不提供担保。/);
    assert.match(notice, locale === 'en'
      ? /href="\/LICENSE\.txt">Full license text<\/a>/
      : /href="\/LICENSE\.txt">许可证全文<\/a>/);
    assert.match(notice, locale === 'en'
      ? /The Ernie head model and 3D display assets come from the SimNIBS example dataset v4\.1\./
      : /本项目的 Ernie 头部模型和三维显示资产源自 SimNIBS 示例数据集 v4\.1。/);
    assert.doesNotMatch(notice, /Original Content|原创内容|does not replace|不代替|underlying ownership|原有权利归属|Licensing and References|许可与引用/);
    if (locale === 'en') assert.doesNotMatch(visibleText(notice), /[\u3400-\u9fff]/);
    assert.match(method, /© SimNIBS developers 2024/);
    assert.match(method, /CC BY-NC 4\.0/);
    assert.match(method, /https:\/\/github\.com\/simnibs\/example-dataset\/releases\/tag\/v4\.1/);
    assert.match(method, /https:\/\/creativecommons\.org\/licenses\/by-nc\/4\.0\//);
    assert.match(method, /\/models\/ernie\/README\.md/);
    assert.match(method, /\/models\/ernie\/manifest\.json/);
    assert.match(notice, /href="#anatomical-display"/);
  }
  assert.equal(COPYRIGHT_NOTICE, '© 2026 Yiming Shen');
  assert.deepEqual(fs.readFileSync(path.join(root, 'public/LICENSE.txt')), fs.readFileSync(path.join(root, '..', 'LICENSE')));
  const layout = fs.readFileSync(path.join(root, 'app/layout.tsx'), 'utf8');
  assert.match(layout, /<LanguageProvider[^>]*>[\s\S]*\{children\}[\s\S]*<SiteFooter\s*\/>[\s\S]*<\/LanguageProvider>/);
  for (const file of ['README.md', 'manifest.json']) assert.ok(fs.existsSync(path.join(root, 'public/models/ernie', file)));
});

void test('copyright links preserve design queries and method return context', () => {
  const search = '?ar=32&draft=1&r=4&radius=35&mode=low_hair';
  const link = new URL(copyrightHref('/design', search, 'about-copyright'), 'http://localhost');
  assert.equal(link.pathname, '/method');
  assert.equal(link.searchParams.get('ar'), '32');
  assert.equal(link.searchParams.get('returnTo'), '/design' + search);
  assert.equal(link.hash, '#about-copyright');
  const currentMethod = 'http://localhost/method?ar=32&returnTo=%2Fdesign%3Far%3D32';
  const withinMethod = new URL(copyrightHref('/method', '?ar=32', 'third-party-licenses'), currentMethod);
  assert.equal(withinMethod.search, new URL(currentMethod).search);
  assert.equal(withinMethod.hash, '#third-party-licenses');
  assert.ok(isCopyrightHash('#about-copyright'));
  assert.ok(isCopyrightHash('#third-party-licenses'));
  assert.equal(isCopyrightHash('#anatomical-display'), false);
});

void test('performance cards preserve numeric scores and their meaning in both languages', () => {
  const { PerformanceSummary } = loadUI('components/performance-summary.tsx');
  const props = { metrics: record.metrics, ar: 32, basis: '每区半径上限约束搜索；新结果自动保存为计算记录', returnHref: '/design?ar=32' };
  for (const locale of ['zh-CN','en']) {
    const html = render(PerformanceSummary, props, locale);
    assert.match(html, /-12.50%/); assert.match(html, /20.00%/); assert.match(html, /30.00%/);
    assert.match(html, /R_field = E_X \/ E_64/);
    assert.match(html, /LMMSE/);
    assert.match(html, locale === 'en' ? /This metric describes simulated field reconstruction/ : /该指标衡量仿真场重建表现/);
    assert.match(html, locale === 'en' ? /retain the nominal estimator/ : /沿用名义估计器/);
    if (locale === 'en') assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
  }
});

void test('geometry ranking explains R_field under the saved model assumptions in both languages', () => {
  const { GeometryComparisonPanel } = loadUI('features/decision/geometry-comparison-panel.tsx');
  for (const locale of ['zh-CN', 'en']) {
    const html = render(GeometryComparisonPanel, { anchor: undefined, choices: [], ar: 90, onCompare() {} }, locale);
    assert.match(html, /R_field/);
    assert.match(html, /standard64/);
    assert.match(html, locale === 'en' ? /saved head, source-prior and noise models/ : /保存的头模、源先验和噪声模型/);
    if (locale === 'en') assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
  }
});

void test('old method anchors point to the documentation chapter that replaced them, and the chapters exist', () => {
  const old = ['simulation-model', 'simulation-overview', 'simulation-forward', 'simulation-fem-details', 'simulation-sources', 'simulation-source-regions',
    'simulation-prior-details', 'simulation-waveform-details', 'simulation-comparison', 'simulation-artifacts', 'simulation-parameters', 'retention-guide',
    'retention-comparison', 'retention-field', 'retention-sensitivity', 'retention-localization', 'retention-ar', 'retention-geometry', 'retention-scope',
    'retention-reading', 'model-terms', 'electrode-editor', 'design-decision', 'source-field-interaction', 'local-compute', 'single-head-optimization',
    'first-batch', 'planned-validation', 'anatomical-display', 'method-references'];
  for (const id of old) assert.ok(movedSection('#' + id), id);
  assert.equal(movedSection('#about-copyright'), undefined);
  assert.equal(docsHref('method-details/#signal-model', 'local'), '/docs/method-details/#signal-model');
  assert.equal(docsHref('validation/', 'local'), '/docs/validation/');
  assert.equal(docsHref('method-details/#signal-model', 'github'), 'https://github.com/Yiming-S/EEGLayoutLab/blob/main/docs/method-details.md#signal-model');
  // GitHub-style heading slugs, which the documentation site's slugify produces too.
  const slug = heading => heading.trim().toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, '').replace(/\s/g, '-');
  for (const entry of METHOD_ENTRIES) {
    for (const locale of ['en', 'zh-CN']) {
      const doc = methodEntryDoc(entry, locale);
      if (!doc) continue;
      const [page, anchor] = doc.split('/#');
      const markdown = fs.readFileSync(path.join(root, '..', 'docs', page.replace(/\/$/, '') + '.md'), 'utf8');
      if (anchor) assert.ok(markdown.split('\n').some(line => /^#{1,4} /.test(line) && slug(line.replace(/^#+ /, '')) === anchor), doc);
    }
  }
});

void test('signal-generation translations have complete unique sources and no shadowed main-catalog entries', () => {
  const sources = new Set(Object.values(catalog).map((entry) => entry.source));
  for (const [key, entry] of Object.entries(simulationCatalog)) {
    assert.ok(entry.source && entry.en, key);
    assert.ok(!sources.has(entry.source), key); sources.add(entry.source);
    assert.equal(translateText(entry.source, 'en'), entry.en, key);
    assert.equal(translateText(entry.source, 'zh-CN'), entry.source, key);
    assert.doesNotMatch(entry.en, /[\u3400-\u9fff]/, key);
  }
});

void test('unknown diagnostic is summarized with raw detail access, not mislabeled as a result', () => {
  const { RuntimeMessage } = loadUI('components/runtime-message.tsx');
  const html = render(RuntimeMessage, { message: '测试用未知诊断', status: 'running' }, 'en');
  assert.match(html, /Computation in progress/); assert.match(html, /Raw Details/);
  assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
});

void test('every route entry point renders English system text', () => {
  for (const route of ['', 'findings', 'library', 'layout', 'design', 'electrodes', 'coordinates', 'decision', 'robustness', 'reception', 'channels', 'projects', 'deliveries', 'guide', 'method', 'results', 'pilot-results']) {
    const Page = loadUI('app/' + (route ? route + '/' : '') + 'page.tsx').default;
    const html = render(Page, {}, 'en');
    assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/, route || '/');
  }
});

void test('project snapshot layout and edited metrics render bilingual values directly from saved data', () => {
  const { ProjectSnapshotViewer } = loadUI('features/projects/project-snapshot-viewer.tsx');
  const metrics = { field_relative: -.123456789, sensitivity_tail: .4, localization_relative: .5,
    conditional_global: -.123456789, median_mm: 12, reference_median_mm: 10, p90_mm: 30 };
  const result = { schema: 'electrode-editor/1', electrode_count: 63, edited_metrics: metrics, evaluated_xyz_mm: [[1.25, -2.5, 3.75]] };
  const editorEntry = { id: 'editor', kind: 'editor', record_id: 'e'.repeat(64) };
  const layoutEntry = { id: 'layout', kind: 'layout', record_id: 'a'.repeat(64) };
  const record = { id: layoutEntry.record_id, metrics, layout: { xyzMm: result.evaluated_xyz_mm, regionIndices: [0] } };
  const snapshots = [
    { entry: editorEntry, snapshot: { schema: 'research-project-snapshot/1', kind: 'editor', record_id: editorEntry.record_id, payload: { cache: { result } } } },
    { entry: layoutEntry, snapshot: { schema: 'research-project-snapshot/1', kind: 'layout', record_id: layoutEntry.record_id, payload: { record } } },
  ];
  const original = JSON.stringify(snapshots);
  for (const fixture of snapshots) {
    const english = render(ProjectSnapshotViewer, fixture, 'en');
    const chinese = render(ProjectSnapshotViewer, fixture, 'zh-CN');
    assert.doesNotMatch(visibleText(english), /[\u3400-\u9fff]/);
    assert.match(english, /-12\.35%/); assert.match(chinese, /-12\.35%/);
    assert.match(english, /1\.250000/); assert.match(english, /-2\.500000/);
  }
  assert.equal(JSON.stringify(snapshots), original);
});

void test('project delivery controls are bilingual and never render access credentials', () => {
  const { ProjectDeliveryPanel } = loadUI('features/projects/project-delivery-panel.tsx');
  const project = { id: '00000000-0000-4000-8000-000000000001', revision: 3, entries: [{ id: 'entry' }] };
  for (const locale of ['en', 'zh-CN']) {
    // The workspace owns its projects: the panel takes the project alone and names no credential.
    const html = render(ProjectDeliveryPanel, { project }, locale);
    assert.doesNotMatch(visibleText(html), /凭据|credential|access key|访问密钥/i);
    assert.match(html, /type="button"/);
    if (locale === 'en') { assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/); assert.match(html, /Download project delivery package/); }
    else assert.match(html, /下载项目交付包/);
  }
});

void test('coordinate import is separate from comparison and the five areas remain bilingual', () => {
  const Coordinates = loadUI('app/coordinates/page.tsx').default;
  const Decision = loadUI('app/decision/page.tsx').default;
  const { SiteHeader } = loadUI('components/site-header.tsx');
  for (const locale of ['en', 'zh-CN']) {
    const coordinates = render(Coordinates, {}, locale), decision = render(Decision, {}, locale);
    assert.match(coordinates, /type="file"/); assert.doesNotMatch(decision, /type="file"/);
    assert.doesNotMatch(coordinates, /运行4次网格偏移|Run 4 Grid Displacements/);
    assert.match(decision, /href="\/coordinates\?/);
    const header = render(SiteHeader, { current: 'electrodes', arPercent: 32, returnHref: '/electrodes?ar=32', selection: { id: null, phase: 'edited', channels: 56, regions: 2 } }, locale);
    assert.match(header, /56/); assert.match(header, /aria-current="page"/);
    if (locale === 'en') assert.doesNotMatch(visibleText(header), /[\u3400-\u9fff]/);
    const main = header.match(/<nav aria-label="(?:Main navigation|主导航)"[^>]*>([\s\S]*?)<\/nav>/)?.[1];
    assert.equal((main?.match(/<a /g) ?? []).length, 5);
  }
});

void test('all nine placement choices and 3D controls render without Chinese system text in English', () => {
  const { DesignPlacementOptions } = loadUI('components/placement-options.tsx');
  const html = render(DesignPlacementOptions, { count: 4, choices: [], selected: '', slots: [], onSelect() {}, onSlot() {}, onCount() {} }, 'en');
  assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
  const { ClusterHeadViewer } = loadUI('components/cluster-head-viewer.tsx');
  const head = render(ClusterHeadViewer, { regionCount: 4, allocation: [16,16,16,16], domainMode: 'low_hair', radiusCm: 3.5 }, 'en');
  assert.doesNotMatch(visibleText(head), /[\u3400-\u9fff]/);
  assert.match(head, /Standard 64-electrode layout/);
});

void test('legacy failure codes are display messages and scientific formula uses tau', () => {
  assert.equal(translateText('no_complete_layout_constructed', 'zh-CN'), '本次预算内未构造出完整布局');
  assert.match(translateText('no_complete_layout_constructed', 'en'), /search budget/);
  assert.match(translateText('Pass(X; AR) = 1[R', 'zh-CN'), /τ/);
});

void test('date formatting follows selected locale without changing stored timestamp', () => {
  const iso='2026-09-09T14:30:15.075Z';
  assert.notEqual(formatDate(iso,'en'), formatDate(iso,'zh-CN'));
  assert.equal(iso,'2026-09-09T14:30:15.075Z');
});

void test('research workflow catalog has unique sources, English text and matching placeholders', () => {
  const sources = new Set(), tokens = s => [...s.matchAll(/\{\{(\d+)\}\}/g)].map(m => Number(m[1])).sort((a, b) => a - b);
  for (const [id, entry] of Object.entries(researchWorkflowCatalog)) {
    assert.ok(entry.source && entry.en, id);
    assert.ok(!sources.has(entry.source), id); sources.add(entry.source);
    assert.doesNotMatch(entry.en, /[㐀-鿿]/, id);
    assert.deepEqual(tokens(entry.source), tokens(entry.en), id);
  }
});

void test('worker diagnostics and progress messages from evaluation sources render in English', () => {
  const messages = [];
  for (const file of ['src/eeglayoutlab/workflows/design_evaluation.py', 'src/eeglayoutlab/forward/layout_fields.py', 'src/eeglayoutlab/core/evaluation/lmmse.py', 'src/eeglayoutlab/workflows/design_robustness.py', 'src/eeglayoutlab/forward/head_package.py',
    'src/eeglayoutlab/forward/scalp_node_table.py', 'src/eeglayoutlab/core/metrics/noise_models.py']) {
    for (const line of fs.readFileSync(path.join(root, '..', file), 'utf8').split('\n')) {
      if (!/raise \w+\(|progress\(|message=/.test(line)) continue;
      // Scan literals in order so f-string fields quoted with the other quote stay inside their literal.
      for (let i = 0; i < line.length; i++) {
        if (line[i] === '#') break;
        if (line[i] !== '"' && line[i] !== "'") continue;
        const end = line.indexOf(line[i], i + 1);
        if (end < 0) break;
        const literal = line.slice(i + 1, end);
        if (/[㐀-鿿]/.test(literal)) messages.push(line[i - 1] === 'f' ? literal.replace(/\{[^{}]*\}/g, '12') : literal);
        i = end;
      }
    }
  }
  assert.ok(messages.length > 20);
  for (const message of messages) assert.doesNotMatch(translateText(message, 'en'), /[㐀-鿿]|\{\{\d/, message);
  assert.equal(translateText('布局映射到头模 ixi012 后最小电极间距为 2.50 mm，低于3 mm；该布局在此头模上不评价。', 'en'),
    'After mapping to head model ixi012, the minimum electrode spacing is 2.50 mm, below 3 mm; the layout is not evaluated on this head model.');
  assert.equal(translateText('布局映射到头模 ixi012 后，有电极距该头模头皮 51.3 mm，超过10 mm；该布局在此头模上不评价。', 'en'),
    "After mapping to head model ixi012, an electrode lies 51.3 mm from that head model's scalp, more than 10 mm; the layout is not evaluated on this head model.");
  // The scenario vertex diagnostic is assembled from a separately chosen subject phrase.
  for (const who of ['标准64参照第3点', '第3个电极', '第3个电极（候选库编号 1234）'])
    assert.doesNotMatch(translateText(who + '所在面片的顶点 812 不在电导率情景所用的预计算头皮节点表中；需按当前顶点规则重新预计算头皮节点表。', 'en'), /[\u3400-\u9fff]|\{\{\d/, who);
});

void test('the catalog translates the K refusals the design schema still gives and keeps none it retired', () => {
  // Plan 0005: a K-electrode refusal that holds "for now" (…目前只用于64点布局) is a constant of the design schema, and
  // the slice that lifts it deletes the constant and its catalog entry together (slice 5: grid displacement; slice 6:
  // session robustness, whose K refusal is now that of standard/1 for a K design).
  const schema = fs.readFileSync(path.join(root, '..', 'src/eeglayoutlab/schemas/design_evaluation.py'), 'utf8');
  const constants = [...schema.matchAll(/^K_\w+ = '([^']+)'$/gm)].map(match => match[1]), forNow = text => text.includes('目前只用于64点布局');
  assert.ok(!constants.includes('稳健性评价目前只用于64点布局') && constants.includes('少于64点的布局使用稳健性协议standard/2') && constants.length >= 3,
    constants.join(', '));
  const byText = (a, b) => a.localeCompare(b);
  assert.deepEqual(Object.entries(catalog).filter(([id, entry]) => id.startsWith('server.') && forNow(entry.source)).map(([, entry]) => entry.source).sort(byText),
    constants.filter(forNow).sort(byText));
  for (const text of constants) assert.doesNotMatch(translateText(text, 'en'), /[㐀-鿿]/, text);
});

void test('noise-model record titles translate the base title and the noise suffix separately', () => {
  const noise_model = { kind: 'spatial', rho: 0.5, length_mm: 20 };
  for (const base of [record, ...['whole_surface', 'low_hair'].map(mode => ({ ...record, mode, request: { region_count: 2, radius_mm: 35, mode } }))]) {
    const noisy = { ...base, request: { ...base.request, noise_model } };
    assert.doesNotMatch(localizedRecordTitle(noisy, 'en'), /[㐀-鿿]/);
    assert.equal(localizedRecordTitle(noisy, 'en'), localizedRecordTitle(base, 'en') + ' · Spatially correlated noise ρ=0.5, L=20 mm');
    assert.equal(localizedRecordTitle(noisy, 'zh-CN'), localizedRecordTitle(base, 'zh-CN') + ' · 空间相关噪声 ρ=0.5，L=20 mm');
  }
});

void test('non-default coordinate evaluations offer no saved-record, project or simulation hand-off', () => {
  const key = 'c'.repeat(64), xyz = Array.from({ length: 64 }, (_, i) => [i * 5, 0, 0]);
  const design = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Fixture', xyz_mm: xyz, region_indices: xyz.map((_, i) => Number(i >= 32)) };
  const metrics = { field_relative: .9, field_absolute: .8, reference_field_absolute: .9, sensitivity_tail: .9, median_mm: 10, p90_mm: 20, localization_relative: .9, reference_median_mm: 9, reference_p90_mm: 18 };
  const result = { forward_mode: 'scalp_node_table', evaluated_xyz_mm: xyz, nominal: metrics, projection_max_mm: 0, trials: [] };
  const prior = { region_gain: [1.066, 2.606, 0.0985, 1.309, 0.6004, 1.161, 0.0985], rho: 0, length_mm: null };
  const state = (locale, noiseModelId, scenarioId, dataPrior = null) => ({ tx: value => localize(value, locale), locale, dataPrior, dataPriorSource: '', setDataPrior() {}, ids: ['', ''], setIds() {}, error: '', thresholds: jointDecisionThresholds(90), setThresholds() {},
    setImported() {}, importError: '', draftNotice: '', setImportError() {}, job: { id: 'job', key, status: 'completed', message: '设计评价已完成并保存', progress: 1, result }, computeError: '',
    testTarget: 'import', setTestTarget() {}, radius: 6, setRadius() {}, seed: 42, setSeed() {}, noiseModelId, setNoiseModelId() {}, scenarioId, setScenarioId() {}, action: 'evaluate',
    showEvaluated: true, setShowEvaluated() {}, here: '/coordinates?ar=90&resume=1', shown: [], loaded: true, choices: [], notes: [], design, requestIdentity: 'same', jobIdentity: 'same',
    result, resultQualification: { state: 'pass', missing: [], failed: [] }, computing: false, runEvaluation() {}, cancel() {}, preview: undefined });
  const workspace = path.join(root, 'features/decision/decision-workspace.tsx'), controller = path.join(root, 'features/decision/use-decision-controller.ts');
  const previous = [workspace, controller].map(file => [file, modules.get(file)]);
  let current;
  modules.delete(workspace); modules.set(controller, { exports: { useDecisionController: () => current } });
  try {
    const Page = loadUI('features/decision/decision-workspace.tsx').default;
    for (const locale of ['zh-CN', 'en']) {
      current = state(locale, 'iid', '');
      const saved = render(Page, { mode: 'coordinates' }, locale);
      assert.ok(saved.includes('/layout?id=' + key)); assert.ok(saved.includes('/reception?record=' + key)); assert.ok(saved.includes('/projects?record=' + key));
      for (const [noise, scenario, dataPrior] of [['spatial_20', ''], ['iid', 'skull_x2'], ['iid', '', prior]]) {
        current = state(locale, noise, scenario, dataPrior);
        const html = render(Page, { mode: 'coordinates' }, locale);
        assert.ok(html.includes('/layout?id=' + key) && html.includes('/projects?record=' + key), noise + scenario);
        assert.ok(!html.includes('/reception?record=' + key), noise + scenario);
        assert.match(html, locale === 'en' ? /Signal simulation accepts only layouts under the default protocol/ : /信号仿真只接受默认协议下的布局/);
        if (locale === 'en') assert.doesNotMatch(visibleText(html), /[㐀-鿿]/);
      }
    }
  } finally {
    for (const [file, unit] of previous) if (unit) modules.set(file, unit); else modules.delete(file);
  }
  const record = { id: key, layout: { xyzMm: xyz } };
  // Saved evaluations come back with their conditions; cross-head ones stay out of this page.
  for (const [extra, noise, scenario] of [[{ noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } }, 'spatial_20', ''], [{ conductivity_scenario: 'skull_x2' }, 'iid', 'skull_x2']]) {
    const request = { action: 'evaluate', design, radius_mm: 6, seed: 42, ...extra };
    const bundle = { schema: 'eeg-reproducibility-bundle/1', record_id: key, reproduction: { request }, original_record: { result: { ...result, request } } };
    const restored = restoreDesignEvaluation(bundle, record);
    assert.equal(restored.noise_model_id, noise); assert.equal(restored.conductivity_scenario, scenario);
  }
  const headRequest = { action: 'evaluate', design, radius_mm: 6, seed: 42, head_id: 'ixi002' };
  assert.throws(() => restoreDesignEvaluation({ schema: 'eeg-reproducibility-bundle/1', record_id: key, reproduction: { request: headRequest }, original_record: { result: { ...result, request: headRequest } } }, record), /跨头模评价/);
});

void test('correlated-noise layouts explain the missing simulation hand-off and head results name their origin', () => {
  const { SavedLayoutContent } = loadUI('components/saved-layout-details.tsx');
  const { ProjectWorkflowEditor } = loadUI('features/projects/project-workflow-editor.tsx');
  const { evaluationPresentation } = loadUI('features/decision/evaluation-presentation.ts');
  const layout = { xyzMm: Array.from({ length: 64 }, () => [0, 0, 0]), referenceXyzMm: Array.from({ length: 64 }, () => [0, 0, 0]),
    regionIndices: Array.from({ length: 64 }, (_, i) => i < 32 ? 0 : 1), regionPatchVertexIndices: [[0], [1]] };
  const noisy = { ...record, layout, request: { ...record.request, noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } } };
  const entry = (simulation) => ({ id: 'layout', kind: 'layout', title: 'Layout', record_id: 'a'.repeat(64), summary: { protocol: 'cache', electrode_count: 64, ...simulation } });
  const project = (summary) => ({ id: 'p', entries: [entry(summary)], workflow: { reference_entry_id: null, candidate_entry_id: 'layout', comparison_href: null } });
  for (const locale of ['zh-CN', 'en']) {
    const sentence = locale === 'en' ? /Signal simulation uses independent noise/ : /空间相关噪声下搜索的布局不进入信号仿真/;
    const html = render(SavedLayoutContent, { record: noisy, ar: 32, returnHref: '/library?ar=32' }, locale);
    assert.doesNotMatch(html, /href="\/reception\?/); assert.doesNotMatch(html, /href="\/electrodes\?/); assert.match(html, sentence);
    assert.doesNotMatch(render(SavedLayoutContent, { record: { ...noisy, request: record.request }, ar: 32, returnHref: '/library?ar=32' }, locale), sentence);
    const blocked = render(ProjectWorkflowEditor, { project: project({ simulation: false }), owner: false, busy: false, save() {} }, locale);
    assert.doesNotMatch(blocked, /href="\/reception\?/);
    assert.match(blocked, locale === 'en' ? /not available for signal simulation/ : /该布局不进入信号仿真/);
    // Plan 0005 slice 8: candidates of 8 to 64 electrodes go to signal simulation; fewer stay out.
    const counted = (count, summary) => render(ProjectWorkflowEditor, { project: { ...project({ simulation: false }), entries: [{ ...entry({ simulation: false }), summary: { protocol: 'cache', electrode_count: count, ...summary } }] }, owner: false, busy: false, save() {} }, locale);
    const short = counted(6, { simulation: false });
    assert.match(short, locale === 'en' ? /candidate layout of 8 to 64 electrodes/ : /选择已评价的8–64电极候选布局/); assert.doesNotMatch(short, /该布局不进入信号仿真|href="\/reception\?/);
    // An entry of 8 to 63 electrodes attached before slice 8 has simulation: false whatever its protocol: no refusal,
    // a note and the link (the reception page decides).
    const sparseStale = counted(32, { simulation: false });
    assert.match(sparseStale, locale === 'en' ? /possibly because it was saved before signal simulation accepted 8 to 63 electrodes/ : /可能因为它保存于信号仿真接受8–63电极布局之前/);
    assert.match(sparseStale, /href="\/reception\?record=a{64}"/);
    assert.doesNotMatch(sparseStale, /64-electrode|64电极|independent noise|独立噪声/);
    assert.match(blocked, locale === 'en' ? /evaluated 64-electrode layouts/ : /已评价64电极布局。/);
    for (const count of [8, 32, 63]) assert.match(counted(count, { simulation: true }), /href="\/reception\?record=a{64}"/);
    if (locale === 'en') for (const content of [short, sparseStale]) assert.doesNotMatch(visibleText(content), /[㐀-鿿]/);
    for (const source of ['选择已评价的8–64电极候选布局。', '项目记录将此布局标为不进入信号仿真，可能因为它保存于信号仿真接受8–63电极布局之前；信号仿真页按当前规则检查。']) assert.doesNotMatch(translateText(source, 'en'), /[㐀-鿿，。：；、（）]/);
    for (const summary of [{}, { simulation: true }]) assert.match(render(ProjectWorkflowEditor, { project: project(summary), owner: false, busy: false, save() {} }, locale), /href="\/reception\?record=a{64}"/);
    if (locale === 'en') for (const content of [html, blocked]) assert.doesNotMatch(visibleText(content), /[㐀-鿿]/);
  }
  const origin = evaluationPresentation(null, { forward_mode: 'head_scalp_node_table' }).origin;
  assert.equal(origin, '其他头模的预计算头皮节点表'); assert.doesNotMatch(translateText(origin, 'en'), /[㐀-鿿]/);
});

void test('the library names the workspace scope of its signal records in both languages', () => {
  const library = fs.readFileSync(path.join(root, 'features/library/library-workspace.tsx'), 'utf8');
  assert.doesNotMatch(library, /RecordVisibilityControl|visibility|本浏览器|当前浏览器|共享库/);
  const notes = library.match(/'[^']*此工作区[^']*'|'其他工作区[^']*'/g) ?? [];
  assert.ok(notes.length >= 2, 'workspace-scoped notes');
  for (const note of notes) assert.doesNotMatch(translateText(note.slice(1, -1), 'en'), /[㐀-鿿]/, note);
  assert.equal(fs.existsSync(path.join(root, 'components/record-visibility-control.tsx')), false);
});

void test('missing data notices show the package and its available install route in both languages', () => {
  const { DataReadinessBanner, modelDataInstallHintForError } = loadUI('components/data-readiness-notice.tsx');
  const { RuntimeMessage } = loadUI('components/runtime-message.tsx');
  const baseStatus = {
    schema: 'eeglayoutlab-data-status/1',
    installed_form: true,
    cache_only: false,
    base_ready: false,
    base_present: 0,
    base_total: 21,
    scalp_node_table_ready: false,
    direct_fem_available: false,
    coordinate_evaluation_ready: false,
    heads: [],
    scenarios: [],
    downloadable_packages: [],
  };
  const tableMissingNoFem = { ...baseStatus, base_ready: true, base_present: 21 };
  const tableMissingWithFem = { ...tableMissingNoFem, installed_form: false, direct_fem_available: true, coordinate_evaluation_ready: true };
  const publicSource = { ...baseStatus, downloadable_packages: ['base', 'scalp-node-table'] };
  const allReady = { ...tableMissingNoFem, scalp_node_table_ready: true, coordinate_evaluation_ready: true };

  assert.equal(render(DataReadinessBanner, { status: allReady, scope: 'home' }, 'zh-CN'), '');
  assert.equal(render(DataReadinessBanner, { status: { ...baseStatus, cache_only: true }, scope: 'home' }, 'zh-CN'), '');

  for (const locale of ['zh-CN', 'en']) {
    const missingBaseHome = render(DataReadinessBanner, { status: baseStatus, scope: 'home', onRefresh() {} }, locale);
    assert.match(missingBaseHome, /eeglayoutlab data install base --from &quot;\/path\/to\/model-mirror&quot;/);
    assert.doesNotMatch(missingBaseHome, /eeglayoutlab quickstart/);

    const missingBaseCheckout = render(DataReadinessBanner, { status: { ...baseStatus, installed_form: false }, scope: 'design', onRefresh() {} }, locale);
    assert.match(missingBaseCheckout, /\.venv\/bin\/eeglayoutlab data install base --from &quot;\/path\/to\/model-mirror&quot;/);
    assert.match(missingBaseCheckout, locale === 'en' ? /from the repository root/ : /在仓库根目录/);

    const missingTableCoords = render(DataReadinessBanner, { status: tableMissingNoFem, scope: 'coordinates', onRefresh() {} }, locale);
    assert.match(missingTableCoords, /eeglayoutlab data install scalp-node-table --from/);

    const missingTableHome = render(DataReadinessBanner, { status: tableMissingNoFem, scope: 'home', onRefresh() {} }, locale);
    assert.match(missingTableHome, /eeglayoutlab data install scalp-node-table --from/);

    const optionalTableCoords = render(DataReadinessBanner, { status: tableMissingWithFem, scope: 'coordinates', onRefresh() {} }, locale);
    assert.match(optionalTableCoords, /\.venv\/bin\/eeglayoutlab data install scalp-node-table --from &quot;\/path\/to\/model-mirror&quot;/);

    const publicBase = render(DataReadinessBanner, { status: publicSource, scope: 'home' }, locale);
    assert.match(publicBase, /eeglayoutlab data install base<\/code>/);
    assert.doesNotMatch(publicBase, /model-mirror/);

    const publicTable = render(DataReadinessBanner, {
      status: { ...tableMissingWithFem, downloadable_packages: publicSource.downloadable_packages }, scope: 'coordinates',
    }, locale);
    assert.match(publicTable, /\.venv\/bin\/eeglayoutlab data install scalp-node-table<\/code>/);
    assert.doesNotMatch(publicTable, /model-mirror/);

    const runtimeTableErr = render(RuntimeMessage, { message: '电导率情景评价需要名义头皮节点表，用于核对同一电极采样。', status: 'failed' }, locale);
    assert.match(runtimeTableErr, /eeglayoutlab data install scalp-node-table --from &quot;\/path\/to\/model-mirror&quot;<\/code>/);

    const runtimeHeadErr = render(RuntimeMessage, { message: '头模 ixi012 的头皮节点表尚未预计算。', status: 'failed' }, locale);
    assert.match(runtimeHeadErr, /eeglayoutlab data install head-ixi012 --from &quot;\/path\/to\/model-mirror&quot;<\/code>/);

    const runtimeScenarioErr = render(RuntimeMessage, { message: '该电导率情景的头皮节点表尚未预计算', status: 'failed' }, locale);
    assert.match(runtimeScenarioErr, /eeglayoutlab data install scalp-node-table-skull_x0\.5 --from &quot;\/path\/to\/model-mirror&quot;<\/code>/);
    assert.match(runtimeScenarioErr, /eeglayoutlab data install scalp-node-table-skull_x2 --from &quot;\/path\/to\/model-mirror&quot;<\/code>/);
    assert.match(runtimeScenarioErr, locale === 'en' ? /only the command for the conductivity scenario/ : /只运行与你所选电导率情景对应的命令/);

    const { ReceptionDirectFemNoticeBanner } = loadUI('components/data-readiness-notice.tsx');
    const v2Notice = render(ReceptionDirectFemNoticeBanner, { status: allReady, mode: 'cross_region', hasCachedResult: false, onSwitchToMultiSource() {} }, locale);
    assert.match(v2Notice, locale === 'en' ? /SimNIBS cortical-normal solver/ : /SimNIBS 皮层法向求解器/);
    assert.equal(render(ReceptionDirectFemNoticeBanner, { status: allReady, mode: 'multi_source', hasCachedResult: false }, locale), '');
    assert.equal(render(ReceptionDirectFemNoticeBanner, { status: allReady, mode: 'cross_region', hasCachedResult: true }, locale), '');

    if (locale === 'en') {
      for (const html of [missingBaseHome, missingBaseCheckout, missingTableCoords, missingTableHome, optionalTableCoords, publicBase, publicTable, runtimeTableErr, runtimeHeadErr, runtimeScenarioErr, v2Notice]) {
        assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
      }
    }
  }
  assert.equal(modelDataInstallHintForError("ModuleNotFoundError: No module named 'simnibs'")?.target, 'scalp-node-table');
  assert.equal(modelDataInstallHintForError('电导率情景 skull_x0.5 的头皮节点表尚未预计算。')?.target, 'scalp-node-table-skull_x0.5');
});

void test('2D scalp mask selector, channel subset map, snapshot layout figure, smooth topography, and paired comparison render bilingually', () => {
  const { ScalpMaskMap } = loadUI('components/scalp-mask-map.tsx');
  const { DesignPlacementOptions } = loadUI('components/placement-options.tsx');
  const { ChannelSubsetMap } = loadUI('features/data/channel-subset-map.tsx');
  const { ProjectSnapshotViewer } = loadUI('features/projects/project-snapshot-viewer.tsx');
  const { TargetChannelTopography } = loadUI('features/reception/target-channel-topography.tsx');
  const { ComparisonRecordsPanel } = loadUI('features/decision/comparison-records-panel.tsx');
  const { ComparisonConclusion } = loadUI('features/decision/comparison-conclusion.tsx');
  const { buildDemoChannelSubsetInput } = loadUI('lib/channel-subset-demo.ts');
  const { channelSubsets } = loadUI('lib/channel-subset.ts');

  const demoInput = buildDemoChannelSubsetInput();
  const subsetReport = channelSubsets({ training: demoInput.training, test: demoInput.test });

  const eightPts = Array.from({ length: 8 }, (_, k) => [10 + k * 5, 20 + k * 3, 40 - k * 2]);
  const snapshotMetrics = {
    field_relative: 0.91,
    sensitivity_tail: 0.88,
    localization_relative: 0.93,
    conditional_global: 0.91,
    median_mm: 8.2,
    reference_median_mm: 7.5,
    p90_mm: 16.4,
  };
  const layoutEntry = { id: 'layout-8', title: '8-ch dual patch', kind: 'layout', record_id: 'b'.repeat(64) };
  const layoutSnapshot = {
    schema: 'research-project-snapshot/1',
    kind: 'layout',
    record_id: layoutEntry.record_id,
    payload: {
      record: {
        id: layoutEntry.record_id,
        label: '8-ch dual patch',
        region_count: 2,
        dataset_id: 'cache',
        mode: 'preset',
        metrics: snapshotMetrics,
        layout: {
          xyzMm: eightPts,
          regionIndices: [0, 0, 0, 0, 1, 1, 1, 1],
          referenceXyzMm: Array.from({ length: 64 }, (_, c) => [c, 0, 50]),
        },
      },
    },
  };

  const zeroWave = Array.from({ length: 64 }, () => [1, -1, 0.5, -0.5]);
  const fakeReception = {
    schema_version: 'source-reception/1',
    request: { record_id: 'c'.repeat(64) },
    source: { xyz_mm: [[0, 0, 40]] },
    layout: {
      xyzMm: Array.from({ length: 64 }, (_, c) => [c, 0, 50]),
      referenceXyzMm: Array.from({ length: 64 }, (_, c) => [c, 0, 50]),
      regionIndices: Array(64).fill(0),
    },
    waveforms: {
      time_s: [0, 0.01, 0.02, 0.03],
      source_nam: [[1, 0, -1, 0]],
      baseline: { brain_uv: zeroWave, ecg_uv: zeroWave, eog_uv: zeroWave, noise_uv: zeroWave, reconstructed_brain_uv: zeroWave, reconstructed_ecg_uv: zeroWave, reconstructed_eog_uv: zeroWave, reconstructed_noise_uv: zeroWave },
      candidate: { brain_uv: zeroWave, ecg_uv: zeroWave, eog_uv: zeroWave, noise_uv: zeroWave, reconstructed_brain_uv: zeroWave, reconstructed_ecg_uv: zeroWave, reconstructed_eog_uv: zeroWave, reconstructed_noise_uv: zeroWave },
    },
    conditions: [],
    strength_curve: [],
  };

  const recA = {
    id: 'a'.repeat(64),
    dataset_id: 'cache',
    label: 'Plan A',
    mode: 'preset',
    region_count: 2,
    metrics: snapshotMetrics,
    geometry: { union_area_cm2: 72.4, minimum_chord_distance_mm: 11.2, union_connected_component_count: 2, common_graph_radius_mm: 35 },
    layout: { xyzMm: eightPts, regionIndices: [0, 0, 0, 0, 1, 1, 1, 1], referenceXyzMm: Array.from({ length: 64 }, (_, c) => [c, 0, 50]) },
    provenance: { bank_sha256: 'bank', code_sha256: 'code' },
  };
  const recB = {
    ...recA,
    id: 'd'.repeat(64),
    label: 'Plan B',
    metrics: { ...snapshotMetrics, field_relative: 0.95, median_mm: 6.9 },
  };

  for (const locale of ['zh-CN', 'en']) {
    const maskHtml = render(ScalpMaskMap, { count: 2, slots: ['PL', 'PR'], onSlot() {} }, locale);
    const placementHtml = render(DesignPlacementOptions, {
      count: 2,
      choices: [{ id: 'PL,PR', label: 'PL + PR', mode: 'preset', maskCodes: ['PL', 'PR'] }],
      selected: 'PL,PR',
      slots: ['PL', 'PR'],
      electrodeCount: 24,
      allocationMode: 'adaptive',
      onSelect() {},
      onSlot() {},
      onCount() {},
    }, locale);
    const subsetMapHtml = render(ChannelSubsetMap, { report: subsetReport }, locale);
    const snapshotHtml = render(ProjectSnapshotViewer, { entry: layoutEntry, snapshot: layoutSnapshot }, locale);
    const topoHtml = render(TargetChannelTopography, { result: fakeReception, condition: 'clean', targetChannel: 0, onSelectChannel() {} }, locale);
    const comparisonThresholds = jointDecisionThresholds(90);
    const clearConclusion = comparisonConclusion(recA, recB, comparisonThresholds);
    const comparisonProps = {
      shown: [recA, recB],
      ids: [recA.id, recB.id],
      thresholds: comparisonThresholds,
      notes: comparisonNotes([recA, recB]),
      result: null,
      recordA: recA,
      recordB: recB,
      conclusion: clearConclusion,
    };
    const compareHtml = render(ComparisonRecordsPanel, comparisonProps, locale);
    const otherProtocol = { ...recB, dataset_id: 'design_evaluation' };
    const issueConclusion = comparisonConclusion(recA, otherProtocol, comparisonThresholds);
    const issueHtml = render(ComparisonConclusion, { conclusion: issueConclusion }, locale);
    const crossProtocolHtml = render(ComparisonRecordsPanel, {
      ...comparisonProps, shown: [recA, otherProtocol], recordB: otherProtocol,
      notes: comparisonNotes([recA, otherProtocol]), conclusion: issueConclusion,
    }, locale);

    assert.match(snapshotHtml, /data:image\/svg\+xml/);
    assert.match(subsetMapHtml, /data-channel-subset-map/);
    assert.match(topoHtml, locale === 'en' ? /Smooth field/ : /等势热力/);
    assert.match(compareHtml, /Δ \+4\.00 pp/);
    assert.match(issueHtml, locale === 'en' ? /Evaluation protocols differ/ : /实验协议不同/);
    assert.doesNotMatch(issueHtml, /4\.00/);
    // A gap below the score's resolution is stated as unresolved, in both languages (lib/score-resolution.ts).
    const clearHtml = render(ComparisonConclusion, { conclusion: clearConclusion }, locale);
    assert.match(clearHtml, /data-score-gap="higher"/);
    assert.match(clearHtml, locale === 'en' ? /4\.00 percentage points higher/ : /高4\.00个百分点/);
    assert.doesNotMatch(clearHtml, /data-localization-gap/);
    const closeB = { ...recB, metrics: { ...snapshotMetrics, field_relative: 0.914, localization_relative: 0.918 } };
    const closeConclusion = comparisonConclusion(recA, closeB, comparisonThresholds);
    const closeHtml = render(ComparisonConclusion, { conclusion: closeConclusion }, locale);
    assert.match(closeHtml, /data-score-gap="unresolved"/);
    assert.match(closeHtml, locale === 'en' ? /differ by 0\.40 percentage points in model-based field reconstruction retention, less than 1 point/
      : /模型场重建保留率相差0\.40个百分点，不足1个百分点/);
    assert.match(closeHtml, /data-localization-gap="unresolved"/);
    assert.match(closeHtml, locale === 'en' ? /differ by 1\.20 percentage points in relative localization, less than 3 points/
      : /定位效用保留率相差1\.20个百分点，不足3个百分点/);  // the interface's Chinese name of the relative localization score
    assert.doesNotMatch(closeHtml, locale === 'en' ? /higher than design A/ : /比方案A高/);
    const closeReport = decisionMarkdown([recA, closeB], comparisonThresholds, undefined, locale);
    for (const message of [closeConclusion.summary, closeConclusion.field.text, closeConclusion.localization.text]) {
      assert.ok(closeReport.split('\n').includes(translateText(message, locale)));
    }
    const incompatibleReport = decisionMarkdown([recA, otherProtocol], comparisonThresholds, undefined, locale);
    assert.ok(incompatibleReport.includes(translateText(issueConclusion.guidance, locale)));
    assert.equal(issueConclusion.field, null);
    assert.equal(issueConclusion.localization, null);
    assert.match(crossProtocolHtml, /91\.00%/);
    assert.match(crossProtocolHtml, /95\.00%/);
    assert.doesNotMatch(crossProtocolHtml, /data-paired-metrics-visual|\+4\.00/);

    if (locale === 'en') {
      for (const html of [maskHtml, placementHtml, subsetMapHtml, snapshotHtml, topoHtml, compareHtml, crossProtocolHtml, issueHtml]) {
        assert.doesNotMatch(visibleText(html), /[\u3400-\u9fff]/);
      }
      assert.match(placementHtml, /24 total electrodes with adaptive cross-region quotas/);
    } else {
      assert.match(placementHtml, /当前共24个电极，跨区自适应配额/);
    }
  }
});

void test('Pareto objective labels and the coordinate result line carry no trailing colon in English', () => {
  // Plan 0005, slice 16: 重建保留率 read "Reconstruction retention: " in English, so the Pareto axis and picker showed a
  // colon and the coordinate result line read "Reconstruction retention:  62.86 % · Amplitude retention 25.78 %".
  for (const objective of PARETO_OBJECTIVES) {
    const english = translateText(objective.label, 'en');
    assert.doesNotMatch(english, /[\u3400-\u9fff]/, objective.id);
    assert.doesNotMatch(english, /:\s*$/, objective.id);
  }
  assert.equal(translateText('重建保留率', 'en'), 'Reconstruction retention');
  assert.equal(translateText('重建保留率 ', 'en'), 'Reconstruction retention ');
});

void test('fMRI prior, head personalization, photo and hardware sizing messages render in English', () => {
  // What these files throw or show as an error (12 for each interpolated value), and the photo crown guards: a phrase
  // replacement alone left them mixed ("皮RankSource", "electrodesLayout", "照片文件Failed to load").
  const messages = [];
  for (const file of ['lib/fmri-prior.ts', 'lib/head-personalization.ts', 'lib/hardware-sizing.ts', 'features/data/data-prior-picker.tsx',
    'features/personalize/head-photo-personalizer.tsx']) {
    const text = fs.readFileSync(path.join(root, file), 'utf8');
    for (const [, quote, literal] of text.matchAll(/(?:new Error\(|setError\(|setPhotoError\(|e\.message : |_ERROR = |NIFTI_\w+ = |_CROWN_BELOW_\w+ = )(['`])((?:(?!\1).)*)\1/g))
      if (/[\u3400-\u9fff]/.test(literal)) messages.push(quote === '`' ? literal.replace(/\$\{[^}]*\}/g, '12') : literal);
  }
  assert.ok(messages.length >= 32, String(messages.length));
  for (const message of messages) assert.doesNotMatch(translateText(message, 'en'), /[\u3400-\u9fff]|\{\{\d/, message);
  // The training history's step tooltip ("步数 12" read " steps数 12").
  assert.equal(translateText('步数', 'en'), 'Step');
});

void test('ranking links keep the comparison page\'s reference line and the project copy slider names it τ', () => {
  // The geometry and simulation rankings link each layout's page at the page's τ, not at the default 90 %.
  const { RankList } = loadUI('features/decision/geometry-comparison-panel.tsx');
  const record = { id: 'a'.repeat(64), dataset_id: 'cache', status: 'completed', label: '2区 · PL + PR · 半径≤35 mm · 8导' };
  const html = render(RankList, { title: 'R', rows: [{ record, fieldScore: 0.9, geometryDistanceMm: 12 }], by: 'field', ar: 35 }, 'en');
  assert.match(html, new RegExp(`href="/layout\\?id=${'a'.repeat(64)}&amp;ar=35"`));
  // A project copy's slider is the scenario reference line τ, as everywhere else.
  assert.doesNotMatch(fs.readFileSync(path.join(root, 'features/projects/project-snapshot-viewer.tsx'), 'utf8'), /显示保留要求/);
  assert.equal(translateText('项目副本的场景参考线 τ', 'en'), 'Scenario reference line τ for this project copy');
});

void test('electrode editor controller messages are canonical Chinese with complete English translations', () => {
  const controller = fs.readFileSync(path.join(root, 'features/electrodes/use-electrodes-controller.ts'), 'utf8');
  assert.doesNotMatch(controller, /setError\(String\(/);
  assert.doesNotMatch(controller, /Editor records are unavailable|Local layout library is unavailable|Local electrode editor is unavailable|Choose a source layout first|Parent layout changed|Saved draft is invalid/);
  const literals = [];
  for (const [, quote, literal] of controller.matchAll(/(?:new Error\(|setError\(|setNotice\(|errorMessage\([^,]+,\s*|errorMessage:\s*)(['`])((?:(?!\1).)*)\1/g)) {
    if (!literal || literal === 'names') continue;
    const sample = quote === '`' ? literal.replace(/\$\{[^}]*\}/g, '8') : literal;
    assert.match(sample, /[\u3400-\u9fff]/, `expected canonical Chinese message: ${sample}`);
    literals.push(sample);
  }
  assert.ok(literals.length >= 16, String(literals.length));
  for (const msg of literals) {
    assert.doesNotMatch(translateText(msg, 'en'), /[\u3400-\u9fff]|\{\{\d/, msg);
  }
});

void test('Pareto duplicate-objective error, Ernie equator guard, optional clear label and multi-electrode scalp messages translate without Han leaks', () => {
  const cases = [
    ['请选择不重复的比较目标', /Select distinct comparison objectives/],
    ['Ernie标准64坐标缺少赤道电极', /missing equatorial electrodes/],
    ['清除', /^Clear$/],
    ['Fp1, Fp2, F3 等64个', /Fp1, Fp2, F3 and others \(64 in total\)/],
    ['Fp1、Fp2、F3 等64个', /Fp1, Fp2, F3 and others \(64 in total\)/],
    ['10-05电极名称中没有：A1, A2, A3, A4, A5 等6个。', /Not among the 10-05 electrode names: A1, A2, A3, A4, A5 and others, 6 in total\./],
    ['电极Fp1, Fp2, F3 等64个距Ernie头皮的MNI映射面25.3 mm，超过15 mm。请检查坐标系和单位。', /Electrodes Fp1, Fp2, F3 and others \(64 in total\) are up to 25\.3 mm from Ernie's scalp in MNI space, more than 15 mm\./],
    ['电极Fp1, Fp2, F3 等64个距可换算的Ernie头皮12.4 mm，超过8 mm（下颌、耳部和颈部不在MNI换算范围内）。', /Electrodes Fp1, Fp2, F3 and others \(64 in total\) are up to 12\.4 mm from the convertible part of Ernie's scalp, more than 8 mm\./],
    ['配准后电极Fp1, Fp2, F3 等64个距Ernie头皮22.1 mm，超过18 mm。请检查坐标系、单位和基准点。球面模板（非实测坐标）请改用电极名称列表导入。', /After registration, electrodes Fp1, Fp2, F3 and others \(64 in total\) are up to 22\.1 mm from Ernie's scalp, more than 18 mm\./],
    ['电极Fp1距Ernie头皮的MNI映射面25.3 mm，超过15 mm。请检查坐标系和单位。', /Electrode Fp1 is 25\.3 mm from Ernie's scalp in MNI space/],
  ];
  for (const [sourceText, pattern] of cases) {
    const en = translateText(sourceText, 'en');
    assert.doesNotMatch(en, /[\u3400-\u9fff]|\{\{\d/, `${sourceText} -> ${en}`);
    assert.match(en, pattern, `${sourceText} -> ${en}`);
  }

  // B7: viewer_helper_* entries live in workspace-catalog.json (not exports-catalog.json) and landmarks HUD includes Iz.
  const exportsCat = loadUI('lib/i18n/exports-catalog.json');
  const workspaceCat = loadUI('lib/i18n/workspace-catalog.json');
  for (const key of ['viewer_helper_anatomical_guides', 'viewer_helper_spacing_guides', 'viewer_helper_min_spacing', 'viewer_helper_landmarks_note']) {
    assert.equal(key in exportsCat, false, `${key} should not be in exports-catalog.json`);
    assert.equal(key in workspaceCat, true, `${key} should be in workspace-catalog.json`);
  }
  assert.equal(
    translateText('基准：鼻根 Nz · 双耳 LPA/RPA · 枕外隆凸 Iz · 赤道环', 'en'),
    'Landmarks: Nz · LPA/RPA · Iz · equator ring',
  );
  assert.match(
    fs.readFileSync(path.join(root, 'components/cluster-head-viewer.tsx'), 'utf8'),
    /基准：鼻根 Nz · 双耳 LPA\/RPA · 枕外隆凸 Iz · 赤道环/,
  );
});
