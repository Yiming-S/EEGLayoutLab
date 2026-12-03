import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { savedLocalLayouts } from '../lib/layout-page.ts';
import { firstLayoutExampleHref, FIRST_LAYOUT_EXAMPLE_SLUG } from '../lib/first-layout-example.ts';
import { firstLayoutExampleRecord as example } from '../features/layout/first-layout-example-record.ts';
import { localizedRecordTitle } from '../lib/i18n/records.ts';
import { translateText } from '../lib/i18n/core.ts';
import { recordTitle } from '../lib/ui-language.ts';
import { TERMS } from '../lib/term-hints.ts';
import { movedSection } from '../lib/method-index.ts';

const hex = c => c.repeat(64);
const row = (id, key, day, extra = {}) => ({ id: hex(id), layout_key: key, dataset_id: 'design_evaluation', status: 'completed', region_count: 2,
  mode: 'imported_coordinates', label: 'cap', finished_at: `2026-11-${String(day).padStart(2, '0')}T10:00:00Z`, ...extra });

void test('local saved layouts list each layout once, newest first, with its nominal evaluation first', () => {
  const records = [
    row('a', 'k1', 1),
    row('b', 'k1', 9, { evaluation_condition: { head: 'm2m_sub01' } }),
    row('c', 'k2', 5),
    row('d', 'k3', 3, { status: 'failed' }),
    row('e', undefined, 8),
    row('f', 'k4', 10, { dataset_id: 'strict_area' }),
    row('0', 'k5', 10, { dataset_id: 'historical_area' }),
    row('1', 'k6', 10, { dataset_id: 'offline_radius' }),
    row('2', 'k7', 1, { dataset_id: 'cache', finished_at: undefined }),
  ];
  const groups = savedLocalLayouts(records);
  // A completed record without a layout key is its own entry.
  assert.deepEqual(groups.map(group => group[0].layout_key ?? group[0].id), ['k1', hex('e'), 'k2', 'k7']);
  // The head-model run is the most recent, so its layout leads; the nominal record still names it.
  assert.deepEqual(groups[0].map(record => record.id), [hex('a'), hex('b')]);
});

void test('the bundled example preserves the published eight-channel search and all eight coordinates', () => {
  const request = JSON.parse(readFileSync('../examples/04-eight-channel/search.json', 'utf8'));
  const expected = JSON.parse(readFileSync('../examples/expected.json', 'utf8'));
  assert.deepEqual(example.request, request);
  assert.equal(example.layout.xyzMm.length, 8);
  assert.ok(example.layout.xyzMm.every(point => point.length === 3 && point.every(Number.isFinite)));
  assert.deepEqual(example.layout.regionIndices, [0, 0, 0, 0, 1, 1, 1, 1]);
  const measured = { ...example.metrics, union_area_cm2: example.geometry.union_area_cm2 };
  for (const [metric, score] of Object.entries(expected.scores['04-eight-channel'].search)) {
    assert.ok(Math.abs(measured[metric] - score) <= expected.tolerance, metric);
  }
  const target = new URL(firstLayoutExampleHref(75), 'http://localhost');
  assert.equal(target.pathname, '/layout');
  assert.equal(target.searchParams.get('example'), FIRST_LAYOUT_EXAMPLE_SLUG);
  assert.equal(target.searchParams.get('ar'), '75');
});

void test('a coordinate evaluation whose label already names its regions or evaluation states each once', () => {
  const named = row('a', 'k1', 1, { label: '2区 · AL + AR · 半径≤35 mm' });
  assert.equal(localizedRecordTitle(named, 'zh-CN'), '2区 · AL + AR · 半径≤35 mm · 已评价坐标');
  assert.equal(localizedRecordTitle(named, 'en'), '2区 · AL + AR · 半径≤35 mm · evaluated coordinates');
  assert.equal(recordTitle(named), '2区 · AL + AR · 半径≤35 mm · 已评价坐标');
  // A different count, or a label that only starts with the digit, keeps the prefix.
  for (const label of ['3区 · FL', '20区', 'cap']) assert.match(localizedRecordTitle({ ...named, label }, 'zh-CN'), /^2个区域 · /, label);
  assert.match(localizedRecordTitle({ ...named, label: 'cap' }, 'en'), /^2 regions · cap · evaluated coordinates$/);
  // A label copied from an earlier title carries both; neither repeats.
  const copied = { ...named, label: '2个区域 · standard64 via MNI · 已评价坐标' };
  for (const locale of ['zh-CN', 'en']) assert.equal(localizedRecordTitle(copied, locale), copied.label, locale);
  assert.equal(recordTitle(copied), copied.label);
});

void test('each term hint has both languages and opens an existing method chapter', () => {
  for (const [term, { question, text, hash }] of Object.entries(TERMS)) {
    assert.ok(movedSection(hash), term);
    for (const source of [question, text]) assert.doesNotMatch(translateText(source, 'en'), /[㐀-鿿]/, source);
  }
});

void test('the home page starts newcomers with the scenario simulation platform, three goals and how to read the profile', () => {
  const home = readFileSync('features/workspace/home-workspace.tsx', 'utf8');
  for (const href of ["'/findings?ar='", "'/coordinates?ar='", "'/design?ar='", "'/robustness?ar='"]) assert.ok(home.includes(href), href);
  const texts = [...home.matchAll(/tx\('([^']+)'\)/g)].map(match => match[1]);
  for (const text of ['面向实验场景与头戴硬件的脑电布局仿真平台', '怎么读仿真效能画像', '我已了解，收起', '新手入门', '我的布局']) assert.ok(texts.includes(text), text);
  for (const text of texts) assert.doesNotMatch(translateText(text, 'en'), /[㐀-鿿]/, text);
  assert.ok(home.includes('<FirstLayoutExampleLink ar={ar} />'));
  assert.ok(readFileSync('features/overview/overview-workspace.tsx', 'utf8').includes('<FirstLayoutExampleLink ar={ar} />'));
  // The browser remembers a closed panel; reading storage never breaks the page.
  assert.match(home, /try \{ dismissed = localStorage\.getItem\(START_DISMISSED_KEY\)/);
});

void test('the header shows the current-layout bar only when a layout is selected or being drafted', () => {
  const header = readFileSync('components/site-header.tsx', 'utf8');
  assert.match(header, /\{\(selection\.id \|\| selection\.phase !== 'saved'\) && <div\s+aria-label=\{tx\('当前布局'\)\}/);
});
