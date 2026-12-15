import { shownDataset, type SavedSummary } from './local-library.ts';
import { scenarioPresetFor } from './scenario-presets.ts';
import { recordSpacingLabel } from './spacing.ts';
import { pluginMetricsLabel, recordPluginNoiseLabel } from './extension-records.ts';
import type { Locale } from './i18n/core.ts';
import { requestHead, requestSeedIndex, seedLabel } from './local-compute.ts';
import { allocationModeLabel, conductivityScenarioLabel, dataPriorLabel, electrodeCountLabel, noiseModelLabel, objectiveModeLabel } from '../contracts/scientific-options.mjs';

// Display vocabulary only: preserve calculation keys, record IDs and raw data.
export const metricPercent = (value: number | null | undefined, missing = '尚未计算') =>
  value === undefined ? missing : value === null || !Number.isFinite(value) ? '指标无法计算' : `${(value * 100).toFixed(2)}%`;
export const metricDistance = (value: number | null | undefined) =>
  value === undefined ? '尚未计算' : value === null || !Number.isFinite(value) ? '指标无法计算' : `${value.toFixed(2)} mm`;
export const PAGES = [
  { id: 'home', path: '/', label: '工作区' },
  { id: 'findings', path: '/findings', label: '总面积研究' },
  { id: 'library', path: '/library', label: '布局列表' },
  { id: 'layout', path: '/layout', label: '布局详情' },
  { id: 'design', path: '/design', label: '区域设计' },
  { id: 'coordinates', path: '/coordinates', label: '坐标导入' },
  { id: 'electrodes', path: '/electrodes', label: '电极编辑' },
  { id: 'decision', path: '/decision', label: '方案对比' },
  { id: 'robustness', path: '/robustness', label: '稳健性研究' },
  { id: 'reception', path: '/reception', label: '信号仿真' },
  { id: 'channels', path: '/channels', label: '通道子集' },
  { id: 'projects', path: '/projects', label: '研究项目' },
  { id: 'results', path: '/results', label: '历史批次' },
  { id: 'guide', path: '/guide', label: '使用指南' },
  { id: 'method', path: '/method', label: '建模与原理' },
] as const;
export type PageId = (typeof PAGES)[number]['id'];
export const MASK_NAMES: Record<string, string> = {
  PL: '左耳后邻近区', PR: '右耳后邻近区', AL: '左耳周扩展区', AR: '右耳周扩展区',
  FL: '左前额', FM: '中部前额', FR: '右前额', OL: '左眶周上外侧', OR: '右眶周上外侧',
};
export const DOMAIN_NAMES = { whole: '全头候选区', lowHair: '少毛发候选区（模型近似）' };
export function protocolName(id: string) {
  if (id === 'legacy_radius') return '0.3 及更早版本的半径搜索 · 仅供查阅';
  if (id === 'legacy_design_evaluation') return '0.3 及更早版本的坐标评价 · 仅供查阅';
  if (id === 'design_evaluation') return '已评价坐标布局';
  if (id === 'historical_area') return '历史面积实验（原坐标范围）';
  return id === 'strict_area' ? '总面积上限约束实验' : id === 'cache' ? '每区半径约束计算' : '历史半径实验（区域可相交）';
}
/**
 * A coordinate evaluation's label is often an earlier title: it starts with its region
 * count ("2区 · …") or ends with "已评价坐标". The title then states neither twice.
 */
export function labelNamesRegions(label: string, count: number) {
  return new RegExp(`^\\s*${count}\\s*(区|个区域|regions?\\b)`, 'i').test(label);
}
export function labelNamesEvaluation(label: string) {
  return /(已评价坐标|evaluated coordinates)\s*$/i.test(label);
}
/** Title without the noise-model suffix, so each part matches its own translation. */
export function recordBaseTitle(record: SavedSummary) {
  if (shownDataset(record.dataset_id) === 'design_evaluation') return [...(labelNamesRegions(record.label, record.region_count) ? [] : [`${record.region_count}个区域`]),
    record.label, ...(labelNamesEvaluation(record.label) ? [] : ['已评价坐标'])].join(' · ');
  if (record.dataset_id === 'offline_radius') return record.label;
  const masks = record.request?.mask_codes;
  const location = masks?.length ? masks.map((m) => MASK_NAMES[m] ?? m).join(' + ')
    : record.mode.includes('whole') ? DOMAIN_NAMES.whole : DOMAIN_NAMES.lowHair;
  const size = ['strict_area', 'historical_area'].includes(record.dataset_id)
    ? `总面积 ≤ ${record.area_cap_cm2} cm²`
    : `每区半径 ≤ ${record.radius_cap_mm ?? record.request?.radius_mm} mm`;
  return `${record.region_count}个区域 · ${location} · ${size}`;
}
export function recordNoiseLabel(record: SavedSummary) {
  if (['design_evaluation', 'offline_radius'].includes(shownDataset(record.dataset_id))) return '';
  // A data prior replaces the noise model and names its own noise; a scenario preset is named by its scenario, so
  // presets of equal noise (SSVEP and motor imagery) stay apart.
  if (record.request?.data_prior) return scenarioPresetFor(record.request.data_prior, record.record_label?.preset_id)?.label
    ?? dataPriorLabel(record.request.data_prior);
  return record.request?.noise_model ? noiseModelLabel(record.request.noise_model) : '';
}
export function recordAllocationLabel(record: SavedSummary) {
  return record.request?.allocation_mode ? allocationModeLabel(record.request.allocation_mode) : '';
}
export function recordObjectiveLabel(record: SavedSummary) {
  return record.request?.objective_mode ? objectiveModeLabel(record.request.objective_mode) : '';
}
export function recordElectrodeLabel(record: SavedSummary) {
  return record.request?.electrode_count ? electrodeCountLabel(record.request.electrode_count) : '';
}
/**
 * The non-default evaluation conditions of a saved coordinate evaluation, one label each; a radius search on another
 * head (plan 0005 slice 15) is labelled with its head as evaluations are (`头模：ixi002`). The library shows a personal
 * head by its id: its label is the workspace's and never enters a record (decision L1).
 */
export function recordConditionLabels(record: SavedSummary, locale: Locale = 'zh-CN'): string[] {
  const dataset = shownDataset(record.dataset_id);  // a record of 0.x is labelled as its kind (phase 4, slice 12)
  if (dataset === 'cache') {
    const head = requestHead(record.request);
    return head ? [`头模：${head}`] : [];
  }
  if (dataset !== 'design_evaluation') return [];
  const condition = record.evaluation_condition, metrics = pluginMetricsLabel(record);
  return [
    // A plugin's model (plan 0006, slice 6) is labelled from its record's declaration, in `locale`: its label and
    // options, localization only, and a declared change of power.
    ...(condition?.noise_model ? [recordPluginNoiseLabel(record, locale) ?? noiseModelLabel(condition.noise_model)] : []),
    ...(condition?.conductivity_scenario ? [conductivityScenarioLabel(condition.conductivity_scenario)] : []),
    ...(condition?.head_id ? [`头模：${condition.head_id}`] : []),
    ...(condition?.data_prior ? [dataPriorLabel(condition.data_prior)] : []),
    // Its metric plugins (slice 6): a record of the default conditions is told from the evaluation without them.
    ...(metrics ? [metrics] : []),
  ];
}
export function recordTitle(record: SavedSummary) {
  const noise = recordNoiseLabel(record);
  const allocation = recordAllocationLabel(record);
  const objective = recordObjectiveLabel(record);
  const electrodes = recordElectrodeLabel(record);
  const [searched, evaluated] = recordSpacingParts(record);
  return [...recordNameParts(record), recordBaseTitle(record), ...(noise ? [noise] : []), ...(allocation ? [allocation] : []), ...(objective ? [objective] : []), ...(electrodes ? [electrodes] : []),
    ...searched, ...recordSeedParts(record), ...recordConditionLabels(record), ...evaluated].join(' · ');
}
/**
 * A radius search's seed index in its title when it is not 0 (plan 0005 slice 12): `搜索种子2`, after its spacing. A
 * search at seed 0 (every search of before) and every other record have none.
 */
export function recordSeedLabel(record: Pick<SavedSummary, 'request'>) {
  const seed = requestSeedIndex(record.request);
  return seed ? seedLabel(seed) : '';
}
export const recordSeedParts = (record: Pick<SavedSummary, 'request'>) => { const label = recordSeedLabel(record); return label ? [label] : []; };
/**
 * A record's minimum spacing in its title when it is not 4 mm (plan 0005 slice 9): a radius search's after its
 * electrode count, a coordinate evaluation's at the end. A 4 mm record's title is unchanged.
 */
export function recordSpacingParts(record: SavedSummary): [string[], string[]] {
  const label = recordSpacingLabel(record);
  if (!label) return [[], []];
  return shownDataset(record.dataset_id) === 'design_evaluation' ? [[], [label]] : [[label], []];
}
/** The user-given name of a record, first in its title; it is data and never translated. */
export function recordNameParts(record: SavedSummary): string[] {
  const name = record.record_label?.name?.trim();
  return name ? [name] : [];
}
export function safeReturnHref(value: string | null | undefined, fallback: string) {
  if (!value?.startsWith('/') || value.startsWith('//')) return fallback;
  try {
    const url = new URL(value, 'http://localhost');
    const allowed = ['/', '/findings', '/layout', '/design', '/electrodes', '/decision', '/coordinates', '/library', '/reception', '/channels', '/robustness', '/results', '/pilot-results', '/projects'];
    if (url.origin !== 'http://localhost' || !allowed.includes(url.pathname)) return fallback;
    // A project sharing credential is consumed by its page, never forwarded as
    // navigation context or encoded into a documentation return query.
    if (new URLSearchParams(url.hash.slice(1)).has('access')) url.hash = '';
    return url.pathname + url.search + url.hash;
  } catch { return fallback; }
}
export const LIBRARY_FILTERS = ['all', 'current', 'strict_area', 'cache', 'offline_radius', 'historical_area', 'design_evaluation', 'legacy'] as const;
export function parseLibraryView(q: URLSearchParams) {
  const f = q.get('filter'), r = Number(q.get('regions')), p = Number(q.get('page'));
  return {
    filter: LIBRARY_FILTERS.includes(f as typeof LIBRARY_FILTERS[number]) ? f! : q.get('history') === '1' ? 'offline_radius' : 'all',
    region: [1, 2, 3, 4, 6].includes(r) ? r : 0,
    search: q.get('q') ?? '',
    page: Number.isInteger(p) && p > 0 ? p - 1 : 0,
  };
}
export function libraryViewLink(ar: number, id: string, view: { filter: string; region: number; search: string; page: number }) {
  const q = new URLSearchParams({ ar: String(ar) });
  if (id) q.set('record', id);
  if (view.filter !== 'all') q.set('filter', view.filter);
  if (view.filter === 'offline_radius') q.set('history', '1');
  if (view.region) q.set('regions', String(view.region));
  if (view.search) q.set('q', view.search);
  if (view.page) q.set('page', String(view.page + 1));
  return '/library?' + q.toString();
}
