/**
 * Plan 0005 slice 12 on the library's Pareto panel: each record counts the electrodes the library lists for it (a
 * 64-point search has no count of its own), standard64 itself is set apart as the reference and never ranked, the
 * seeds of one search are merged into one point before ranking, the reference row and lines exist only for the
 * objectives standard64 fixes (field, sensitivity, localization, electrode count), and the dropout hint follows the
 * fixed 4-electrode objective; in both languages.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { PARETO_OBJECTIVES, aggregateSeeds, paretoAnalysis, seedGroup, seedIndexOf, summaryObjectives } from '../lib/pareto.ts';
import { listedElectrodeCount } from '../lib/local-library.ts';
import { translateText } from '../lib/i18n/core.ts';
import { robustnessSummary } from '../contracts/scientific-options.mjs';
import { robustnessBlockK } from './helpers/robustness-fixture.mjs';

const root = path.resolve(import.meta.dirname, '..');
// English text has no Han characters and no Chinese punctuation.
const CHINESE = /[㐀-鿿　-〿＀-￯]/;

// Compile interface modules in memory for static rendering, as check-sweeps.mjs does.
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
const panel = loadUI('features/library/pareto-panel.tsx');
const { ParetoPanel, paretoPoints, referenceValue, format, niceAxis } = panel;
const entities = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#x27;': "'" };
const text = html => html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ' ').replaceAll('简体中文', '')
  .replace(/&(?:amp|lt|gt|quot|#x27);/g, entity => entities[entity]).replace(/\s+/g, ' ');

// --- Fixtures -------------------------------------------------------------------------------------------------------

const AL_AR = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'] };
const metrics = (field, localization, extra = {}) => ({ field_relative: field, sensitivity_tail: 0.2 + field / 10, localization_relative: localization,
  conditional_global: 0.19, median_mm: 20, p90_mm: 40 - 10 * localization, ...extra });
const entry = (id, summary) => ({ id, kind: summary.dataset_id === 'cache' ? 'layout' : 'coordinates', electrode_count: null, region_count: 2,
  locations: ['AL', 'AR'], summary: { id, label: id, region_count: 2, mode: 'preset', status: 'completed', compatible: true, spacing_mm: 10,
    geometry: { union_area_cm2: 50 }, ...summary } });
const search = (id, request, field, localization) => entry(id, { dataset_id: 'cache', request, metrics: metrics(field, localization) });
// standard64 evaluated as coordinates: 64 points, relative scores of 1 by definition.
const standard64 = entry('std64', { dataset_id: 'design_evaluation', mode: 'imported_coordinates', request: null,
  metrics: { field_relative: 1, sensitivity_tail: 1, localization_relative: 1, conditional_global: 0.2, median_mm: 18, p90_mm: 33 } });
// A 64-point search: its request names no electrode count and its summary has none.
const search64 = search('s64', AL_AR, 0.9, 0.8);
// K8 AL+AR 35 mm at seeds 2, 0 and 1 (listed out of seed order), K8 at 30 mm, and a K16 coordinate evaluation that also
// ran the session-robustness protocol (standard/2), the only record with the robustness objectives.
const K8 = { ...AL_AR, electrode_count: 8 };
const k8seed2 = search('k8s2', { ...K8, seed_index: 2 }, 0.6286, 0.2012);
const k8seed0 = search('k8s0', K8, 0.6286, 0.2068);
const k8seed1 = search('k8s1', { ...K8, seed_index: 1 }, 0.6286, 0.1924);
const k8at30 = search('k8r30', { ...K8, radius_mm: 30 }, 0.6107, 0.1497);
const k16 = entry('k16', { dataset_id: 'design_evaluation', mode: 'imported_coordinates', request: null, electrode_count: 16, metrics: metrics(0.66, 0.25),
  robustness: robustnessSummary(robustnessBlockK(16)) });
const ENTRIES = [k8seed2, search64, standard64, k8seed0, k16, k8seed1, k8at30];
const TITLES = { k8s0: 'K8 search 35 mm', k8s1: 'K8 search 35 mm', k8s2: 'K8 search 35 mm', k8r30: 'K8 search 30 mm', s64: 'K64 search', k16: 'K16 coordinates', std64: 'standard 64' };
const title = item => TITLES[item.id];
const render = (props, locale) => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
  React.createElement(ParetoPanel, { entries: ENTRIES, title, onChoose() {}, ...props })));
const ids = point => point.items.map(item => item.id);

void test('the panel counts each record\'s listed electrodes, keeps standard64 apart as the reference and merges the seeds of one search before ranking', () => {
  const objectives = ['field', 'localization', 'electrode_count'];
  // The listed count: a 64-point search has none in its summary, so without the spread it would be missing.
  assert.equal(summaryObjectives(search64.summary).electrode_count, null);
  assert.deepEqual([search64, k8seed1, k16, standard64].map(item => listedElectrodeCount(item.summary)), [64, 8, 16, 64]);
  const { references, points, analysis } = paretoPoints(ENTRIES, objectives);
  // standard64 itself is the reference, not a point; the 64-point search with lower scores is a point of 64 electrodes.
  assert.deepEqual(references.map(item => item.id), ['std64']);
  assert.deepEqual(points.map(ids), [['k8s0', 'k8s1', 'k8s2'], ['s64'], ['k16'], ['k8r30']]);
  assert.deepEqual(points.map(point => point.values.electrode_count), [8, 64, 16, 8]);
  // The three seeds of K8 at 35 mm are one point: their mean, with the minimum and maximum, listed by seed.
  const [merged] = points;
  assert.deepEqual(merged.seeds, [0, 1, 2]);
  assert.equal(merged.values.localization, (0.2068 + 0.1924 + 0.2012) / 3);
  assert.deepEqual(merged.ranges.localization, [0.1924, 0.2068]);
  assert.deepEqual(merged.ranges.field, [0.6286, 0.6286]);
  assert.equal(merged.values.electrode_count, 8);
  // The aggregation is exactly what the library functions give, and the ranking is paretoAnalysis over the points.
  const valued = ENTRIES.filter(item => item !== standard64).map(item => ({ item, values: summaryObjectives({ ...item.summary, electrode_count: listedElectrodeCount(item.summary) }),
    group: seedGroup(item.summary), seed: seedIndexOf(item.summary) }));
  assert.deepEqual(points, aggregateSeeds(valued));
  assert.deepEqual(analysis, paretoAnalysis(points.map(point => ({ item: point, values: point.values })), objectives));
  assert.deepEqual(analysis.rows.map(row => [ids(row.item)[0], row.rank]), [['s64', 1], ['k16', 1], ['k8s0', 1], ['k8r30', 2]]);
  // The reference is never excluded or ranked; records missing an objective are.
  assert.deepEqual(analysis.excluded, []);
  assert.deepEqual(paretoPoints(ENTRIES, ['area', 'field']).analysis.rows.length, 4);
  const withRobustness = paretoPoints(ENTRIES, ['field', 'dropout_eighth']).analysis;
  assert.deepEqual([withRobustness.rows.map(row => ids(row.item)), withRobustness.excluded.map(ids)], [[['k16']], [['k8s0', 'k8s1', 'k8s2'], ['s64'], ['k8r30']]]);
  assert.equal(withRobustness.rows[0].values[1], 0.98);
  assert.equal(paretoPoints(ENTRIES, []).analysis, null);
  // A count axis stays on whole numbers, and a mean of equal counts prints as an integer.
  assert.deepEqual(niceAxis([8, 16, 64], 1).ticks, [0, 20, 40, 60, 80]);
  assert.ok(niceAxis([8, 8.5], 1).ticks.every(Number.isInteger));
  assert.deepEqual([format(64, 'count'), format(8, 'count'), format(10.5, 'count')], ['64', '8', '10.5']);
});

void test('the reference row and lines exist only for field, sensitivity, localization and the electrode count, and hide with the toggle', () => {
  assert.deepEqual(Object.fromEntries(PARETO_OBJECTIVES.map(o => [o.id, referenceValue(o.id)])), { field: 1, sensitivity: 1, localization: 1, p90: null,
    area: null, electrode_count: 64, dropout: null, dropout_eighth: null, impedance: null, replacement: null });
  const lines = html => [...html.matchAll(/data-pareto-reference-line="(x|y)"/g)].map(match => match[1]);
  const row = html => html.match(/<tr[^>]*data-pareto-reference-row[^>]*>([\s\S]*?)<\/tr>/)?.[1];
  // The default: field against localization, both fixed by standard64, so two lines and the diamond where they meet.
  const plain = render({}, 'zh-CN');
  assert.deepEqual(lines(plain), ['x', 'y']); assert.match(plain, /data-pareto-reference-point/);
  assert.deepEqual([...row(plain).matchAll(/<td[^>]*>([^<]*)<\/td>/g)].map(match => match[1]), ['—', panel.REFERENCE_ROW, '100.00%', '100.00%', '100.00%', '']);
  assert.doesNotMatch(row(plain), /data-pareto-row|>1</);
  assert.match(plain, /data-pareto-reference-toggle="true" checked=""/);
  // Objectives standard64 does not fix get '—' in the row and no line.
  const mixed = render({ initialObjectives: ['field', 'p90', 'electrode_count'], initialAxes: ['electrode_count', 'p90'] }, 'zh-CN');
  assert.deepEqual([...row(mixed).matchAll(/<td[^>]*>([^<]*)<\/td>/g)].map(match => match[1]), ['—', panel.REFERENCE_ROW, '100.00%', '—', '64', '']);
  assert.deepEqual(lines(mixed), ['x']); assert.doesNotMatch(mixed, /data-pareto-reference-point/);
  // The count axis covers the reference at 64 with whole-number ticks.
  assert.ok(text(mixed).includes(' 64 ') && text(mixed).includes(' 80 '));
  // p90 and area: no line and no row, yet the reference note stays.
  const none = render({ initialObjectives: ['p90', 'area'], initialAxes: ['p90', 'area'] }, 'zh-CN');
  assert.deepEqual(lines(none), []); assert.equal(row(none), undefined);
  assert.match(none, /data-pareto-reference-note="1"/);
  for (const id of ['sensitivity', 'localization', 'electrode_count']) assert.deepEqual(lines(render({ initialAxes: [id, 'area'] }, 'en')), ['x'], id);
  for (const id of ['p90', 'area', 'dropout', 'dropout_eighth', 'impedance', 'replacement']) assert.deepEqual(lines(render({ initialAxes: ['field', id] }, 'en')), ['x'], id);
  // The toggle off: no line, no diamond and no row; the note still says the reference is not ranked.
  const hidden = render({ initialShowReference: false }, 'zh-CN');
  assert.deepEqual(lines(hidden), []); assert.doesNotMatch(hidden, /data-pareto-reference-point|data-pareto-reference-row/);
  assert.match(hidden, /data-pareto-reference-note="1"/); assert.match(hidden, /data-pareto-reference-toggle="true"\/>/);
  // Without a standard64 record there is no note, yet the reference values are still drawn.
  const without = render({ entries: ENTRIES.filter(item => item !== standard64) }, 'zh-CN');
  assert.doesNotMatch(without, /data-pareto-reference-note/); assert.deepEqual(lines(without), ['x', 'y']);
});

void test('merged seeds show their count, ranges, whiskers and a link per seed, the dropout hint follows the fixed four, in both languages', () => {
  for (const locale of ['zh-CN', 'en']) {
    const tr = value => translateText(value, locale);
    const html = render({}, locale), visible = text(html);
    // Four points from six records; three on the front under field, sensitivity and localization.
    const { analysis } = paretoPoints(ENTRIES, ['field', 'sensitivity', 'localization']);
    const front = analysis.rows.filter(item => item.rank === 1).length;
    assert.match(html, /data-pareto-count="4"/);
    assert.ok(visible.includes(tr(panel.countLine(4, 6, front, true)).trim()), locale);
    assert.ok(visible.includes(tr(panel.referenceNote(1))) && visible.includes(tr(panel.seedNote(1))), locale);
    assert.match(html, /data-pareto-reference-note="1"/); assert.match(html, /data-pareto-seed-note="1"/);
    // The merged row: first member's id, its seeds, one link per seed, the minimum–maximum under each score.
    const merged = html.match(/<tr[^>]*data-pareto-row="k8s0"[\s\S]*?<\/tr>/)[0];
    assert.match(merged, /data-pareto-seeds="0,1,2"/);
    assert.deepEqual([...merged.matchAll(/data-pareto-seed-link="(\d)"/g)].map(match => Number(match[1])), [0, 1, 2]);
    assert.ok(text(merged).includes(tr(panel.seedCount(3))), locale);
    for (const seed of [0, 1, 2]) assert.ok(text(merged).includes(tr(`搜索种子${seed}`)), `${locale} ${seed}`);
    assert.deepEqual([...merged.matchAll(/data-pareto-range="(\w+)"/g)].map(match => match[1]), ['field', 'sensitivity', 'localization']);
    assert.ok(text(merged).includes(`${format(0.1924, 'ratio')}–${format(0.2068, 'ratio')}`), locale);
    // Single records have none of that.
    const single = html.match(/<tr[^>]*data-pareto-row="k16"[\s\S]*?<\/tr>/)[0];
    assert.doesNotMatch(single, /data-pareto-seeds|data-pareto-seed-link|data-pareto-range/);
    // On the plot the merged point has a whisker on the localization axis (field is equal across the seeds).
    const point = html.match(/<g[^>]*data-pareto-point="k8s0"[\s\S]*?<\/g>/)[0];
    assert.deepEqual([...point.matchAll(/data-pareto-whisker="(x|y)"/g)].map(match => match[1]), ['y']);
    assert.ok(text(point).includes(tr(panel.seedCount(3))), locale);
    assert.equal([...html.matchAll(/data-pareto-point="/g)].length, 4);
    // The objective chips follow the library order, the new ones after area and after the fixed dropout.
    assert.deepEqual([...html.matchAll(/data-pareto-objective="(\w+)"/g)].map(match => match[1]), PARETO_OBJECTIVES.map(o => o.id));
    // The dropout hint only with the fixed 4-electrode dropout, as an objective or an axis.
    assert.doesNotMatch(html, /data-pareto-dropout-hint/);
    for (const props of [{ initialObjectives: ['field', 'dropout'] }, { initialAxes: ['field', 'dropout'] }]) {
      const hinted = render(props, locale);
      assert.match(hinted, /data-pareto-dropout-hint/); assert.ok(text(hinted).includes(tr(panel.DROPOUT_HINT)), locale);
    }
    assert.doesNotMatch(render({ initialObjectives: ['field', 'dropout_eighth'], initialAxes: ['field', 'dropout_eighth'] }, locale), /data-pareto-dropout-hint/);
    // Without merged seeds the count line keeps its record wording.
    const plain = render({ entries: [k8seed0, k16, k8at30, standard64] }, locale);
    assert.doesNotMatch(plain, /data-pareto-seed-note|data-pareto-seeds/);
    const plainFront = paretoPoints([k8seed0, k16, k8at30], ['field', 'sensitivity', 'localization']).analysis.rows.filter(item => item.rank === 1).length;
    assert.ok(text(plain).includes(tr(panel.countLine(3, 3, plainFront, false)).trim()), locale);
    if (locale === 'en') {
      for (const value of [visible, text(render({ initialObjectives: ['field', 'dropout', 'electrode_count', 'p90'], initialAxes: ['electrode_count', 'dropout'] }, 'en')), text(plain)])
        assert.doesNotMatch(value, CHINESE);
      assert.ok(visible.includes('Show the standard 64 reference') && visible.includes('Standard 64 reference (not ranked)'));
      assert.ok(visible.includes(' 3 search seeds '));
    } else {
      assert.ok(visible.includes(panel.REFERENCE_TOGGLE) && visible.includes(panel.REFERENCE_ROW));
    }
  }
});

void test('Pareto CSV, JSON and standalone publication SVG exports cover all rows, merged seed ranges and bilingual controls', () => {
  const paretoExports = loadUI('lib/pareto-exports.ts');
  const { advance } = loadUI('lib/layout-figure.ts');
  const { comparisonGroup } = loadUI('lib/pareto.ts');
  const groupKey = comparisonGroup(k8seed0.summary);

  assert.equal(paretoExports.PARETO_REPORT_SCHEMA, 'eeg-pareto-report/1');
  assert.equal(paretoExports.paretoExportFilename('csv'), 'pareto-ranking.csv');
  assert.equal(paretoExports.paretoExportFilename('json'), 'pareto-ranking.json');
  assert.equal(paretoExports.paretoExportFilename('svg', ['electrode_count', 'field']), 'pareto-electrode_count-vs-field.svg');
  assert.equal(paretoExports.paretoExportFilename('png', ['electrode_count', 'field']), 'pareto-electrode_count-vs-field.png');

  // With merged seeds: CSV includes _min and _max columns, prefixes objective_electrode_count so no header duplicates fixed electrode_count, excludes standard64 from ranked rows, and preserves full float precision.
  const csv = paretoExports.exportParetoCsv({
    groupKey,
    entries: ENTRIES,
    objectives: ['field', 'localization', 'electrode_count'],
    title,
  });
  const csvLines = csv.trimEnd().split('\n');
  assert.match(csvLines[0], /^# schema=eeg-pareto-report\/1; .*standard64_reference=field:1\|localization:1\|electrode_count:64; reference_records=1$/);
  assert.equal(
    csvLines[1],
    'rank,dominated_by,record_id,title,dataset_id,electrode_count,seeds_merged,seed_indices,record_ids,field,field_min,field_max,localization,localization_min,localization_max,objective_electrode_count,objective_electrode_count_min,objective_electrode_count_max',
  );
  const headerCols = csvLines[1].split(',');
  assert.equal(new Set(headerCols).size, headerCols.length);
  assert.equal(csvLines.length, 2 + 4);
  const mergedRow = csvLines.find((line) => line.includes('k8s0|k8s1|k8s2'));
  assert.ok(mergedRow);
  const mergedCols = mergedRow.split(',');
  assert.equal(mergedCols[0], '1'); // rank is pure integer
  assert.equal(mergedCols[6], '3'); // seeds_merged
  assert.equal(mergedCols[7], '0|1|2');
  assert.equal(mergedCols[12], String((0.2068 + 0.1924 + 0.2012) / 3)); // full-precision localization mean
  assert.equal(mergedCols[13], '0.1924');
  assert.equal(mergedCols[14], '0.2068');

  // Without merged seeds and with >20 records: initial table shows 20 rows with expand toggle, while CSV and JSON export all 25 rows without duplicate electrode_count header.
  const manyEntries = Array.from({ length: 25 }, (_, i) =>
    search(`r${i}`, { ...AL_AR, radius_mm: 20 + i }, 0.5 + i * 0.01, 0.8 - i * 0.01),
  );
  const manyTitle = (item) => `Layout ${item.id}`;
  const manyCsv = paretoExports.exportParetoCsv({
    groupKey,
    entries: manyEntries,
    objectives: ['field', 'localization', 'electrode_count'],
    title: manyTitle,
  });
  const manyCsvLines = manyCsv.trimEnd().split('\n');
  assert.equal(
    manyCsvLines[1],
    'rank,dominated_by,record_id,title,dataset_id,electrode_count,seeds_merged,seed_indices,record_ids,field,localization,objective_electrode_count',
  );
  const manyHeaderCols = manyCsvLines[1].split(',');
  assert.equal(new Set(manyHeaderCols).size, manyHeaderCols.length);
  assert.equal(manyCsvLines.length, 2 + 25);

  const reportJson = JSON.parse(
    paretoExports.exportParetoJson({
      groupKey,
      entries: [...ENTRIES],
      objectives: ['field', 'dropout_eighth'],
      axes: ['field', 'localization'],
      showReference: true,
      title,
      locale: 'en',
    }),
  );
  assert.equal(reportJson.schema, 'eeg-pareto-report/1');
  assert.deepEqual(reportJson.objectives, ['field', 'dropout_eighth']);
  assert.equal(reportJson.reference.record_count, 1);
  assert.deepEqual(reportJson.reference.record_ids, ['std64']);
  assert.equal(reportJson.rows.length, 1);
  assert.equal(reportJson.rows[0].id, 'k16');
  assert.equal(reportJson.excluded.length, 3);
  assert.deepEqual(reportJson.excluded[0].seeds, [0, 1, 2]);
  assert.deepEqual(reportJson.excluded[0].missing, ['dropout_eighth']);

  // Empty objectives: paretoFigureSvg refuses, and ParetoPanel disables all four export buttons (including SVG & PNG).
  assert.throws(
    () =>
      paretoExports.paretoFigureSvg({
        groupKey,
        entries: ENTRIES,
        objectives: [],
        axes: ['field', 'localization'],
        showReference: true,
        title,
        locale: 'zh-CN',
      }),
    /请至少选择一个目标/,
  );
  const emptyObjHtml = render({ initialObjectives: [] }, 'zh-CN');
  for (const kind of ['csv', 'json', 'svg', 'png']) {
    const btn = emptyObjHtml.match(new RegExp(`<button[^>]*data-pareto-export="${kind}"[^>]*>`))?.[0];
    assert.ok(btn && btn.includes('disabled=""'), `expected ${kind} disabled when no objectives selected`);
  }

  // Standalone publication SVG has explicit white background, zero CSS variables / color-mix / currentColor, zero Chinese in 'en',
  // matches ParetoPanel's ranked-only count & excluded note (A4), and wraps long Y-axis titles inside the 290 px plot height (A9).
  for (const locale of ['zh-CN', 'en']) {
    const svg = paretoExports.paretoFigureSvg({
      groupKey,
      entries: ENTRIES,
      objectives: ['field', 'localization', 'electrode_count'],
      axes: ['electrode_count', 'localization'],
      showReference: true,
      title,
      locale,
    });
    assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="680" height="\d+"/);
    assert.match(svg, /<rect width="680" height="\d+" fill="#ffffff"\/>/);
    assert.doesNotMatch(svg, /var\(--|currentColor|color-mix\(/);
    assert.match(svg, /stroke-dasharray="6 4"/); // standard64 reference lines
    if (locale === 'en') {
      assert.doesNotMatch(svg, CHINESE);
      assert.ok(svg.includes('Multi-objective comparison (Pareto front)'));
    }
    const svgNoRef = paretoExports.paretoFigureSvg({
      groupKey,
      entries: ENTRIES,
      objectives: ['field', 'localization', 'electrode_count'],
      axes: ['electrode_count', 'localization'],
      showReference: false,
      title,
      locale,
    });
    assert.doesNotMatch(svgNoRef, /stroke-dasharray="6 4"/);

    // A4: When objectives exclude records lacking dropout_eighth (only k16 participates, 5 records excluded),
    // the figure counts 1 record compared (not 4 points / 6 records), states the 5 excluded records, and plots only k16.
    const filteredSvg = paretoExports.paretoFigureSvg({
      groupKey,
      entries: ENTRIES,
      objectives: ['field', 'dropout_eighth'],
      axes: ['field', 'localization'],
      showReference: false,
      title,
      locale,
    });
    const filteredText = text(filteredSvg);
    assert.equal([...filteredSvg.matchAll(/<g><title>/g)].length, 1);
    assert.ok(filteredSvg.includes('K16 coordinates'));
    assert.ok(!filteredSvg.includes('K8 search 35 mm') && !filteredSvg.includes('K64 search'));
    if (locale === 'en') {
      assert.doesNotMatch(filteredSvg, CHINESE);
      assert.ok(filteredText.includes(translateText(panel.countLine(1, 1, 1, false), 'en').trim()));
      assert.ok(filteredText.includes('5 more'));
    } else {
      assert.ok(filteredText.includes(panel.countLine(1, 1, 1, false)));
      assert.ok(filteredText.includes('另有5条缺少所选目标'));
    }

    // A9: Long Y-axis titles (p90 and dropout_eighth in English) wrap so every rotated line stays strictly within 290 px.
    for (const yObj of ['p90', 'dropout_eighth']) {
      const longYSvg = paretoExports.paretoFigureSvg({
        groupKey,
        entries: [k16],
        objectives: ['field', yObj],
        axes: ['field', yObj],
        showReference: false,
        title,
        locale,
      });
      const yLines = [...longYSvg.matchAll(/<text transform="translate\([^)]+\) rotate\(-90\)"[^>]*>([^<]+)<\/text>/g)].map(
        (m) => m[1],
      );
      assert.ok(yLines.length >= (locale === 'en' ? 2 : 1), `${locale} ${yObj}`);
      for (const line of yLines) {
        assert.ok(advance(line) * 11.5 <= 290, `Y-axis line exceeds 290 px (${advance(line) * 11.5}): ${line}`);
      }
      if (locale === 'en') assert.doesNotMatch(longYSvg, CHINESE);
    }

    // Panel UI renders all four export buttons and the >20 rows expand toggle cleanly in both languages.
    const manyHtml = render({ entries: manyEntries, title: manyTitle }, locale);
    assert.equal([...manyHtml.matchAll(/data-pareto-row="/g)].length, 20);
    assert.match(manyHtml, /data-pareto-toggle-rows/);
    for (const kind of ['csv', 'json', 'svg', 'png']) {
      assert.match(manyHtml, new RegExp(`data-pareto-export="${kind}"`));
    }
    if (locale === 'en') {
      assert.doesNotMatch(text(manyHtml), CHINESE);
      assert.ok(text(manyHtml).includes('Show all (25)'));
      assert.ok(text(manyHtml).includes('Export ranking CSV') && text(manyHtml).includes('Export scatter PNG'));
    } else {
      assert.ok(text(manyHtml).includes('展开全部（25条）'));
    }
  }
});
