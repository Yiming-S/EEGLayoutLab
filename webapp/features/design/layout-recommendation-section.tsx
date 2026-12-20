'use client';

/* oxlint-disable next/no-html-link-for-pages -- preserve established vinext navigation */
import { useId, useRef, useState, type ReactNode } from 'react';
import { ModelDataInstallHint, useDataStatus } from '@/components/data-readiness-notice';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { ShowcaseComputeNotice } from '@/components/showcase-banner';
import { Button } from '@/components/ui/button';
import {
  recommendationCounts, recommendationSearchesPerCount, RECOMMENDATION_SPACING_INVALID,
  type LayoutRecommendationPlan, type LayoutRecommendationResult, type SharedRecommendationSetting,
} from '@/client/layout-recommendation';
import {
  baseMissing, headInstallTargets, RECOMMENDATION_BASE_MISSING, SHARED_HEADS_SUFFIX, SHARED_NO_HEADS, SHARED_TOO_FEW_INSTALLED,
  sharedHeadShortfall, sharedOneHead, type DataReadiness,
} from '@/lib/data-readiness';
import { ERNIE_HEAD_OPTION } from '@/lib/head-search';
import { layoutHref } from '@/lib/layout-page';
import type { RecommendationAssessment, RecommendationHeadGroup, RecommendationMetric, RecommendationMetrics, RecommendationThresholds } from '@/lib/layout-recommendation';
import type { ComputeRequest } from '@/lib/local-compute';
import { headOptionText } from '@/lib/personal-heads';
import { SHOWCASE } from '@/lib/showcase';
import { isSpacingMm, MAX_SPACING_MM, MIN_SPACING_MM, requestSpacingMm, SPACING_FIELD_STEP_MM } from '@/lib/spacing';
import { metricDistance, metricPercent } from '@/lib/ui-language';
import { ELECTRODE_COUNTS, objectiveModeLabel } from '../../contracts/scientific-options.mjs';
import type { DesignHeadLists } from './head-select';
import { electrodeCountComparisons, type ScoredLayout, type SingleResult } from './recommendation-comparison';
import { useLayoutRecommendation } from './use-layout-recommendation';

const CRITERIA = [
  ['minFieldPercent', '场重建保留率下限（%）'],
  ['minAmplitudePercent', '幅度保留率下限（最弱10%，%）'],
  ['maxMedianMm', '定位误差中位数上限（mm）'],
  ['maxP90Mm', '定位误差第90百分位上限（mm）'],
] as const;
const PERFORMANCE = {
  field_relative: { label: '场重建保留率', key: 'minFieldPercent', unit: '%', sign: '≥' },
  sensitivity_tail: { label: '幅度保留率（最弱10%）', key: 'minAmplitudePercent', unit: '%', sign: '≥' },
  median_mm: { label: '定位误差中位数', key: 'maxMedianMm', unit: ' mm', sign: '≤' },
  p90_mm: { label: '定位误差第90百分位', key: 'maxP90Mm', unit: ' mm', sign: '≤' },
} as const satisfies Record<RecommendationMetric, { label: string; key: keyof RecommendationThresholds; unit: string; sign: string }>;
const METRICS = Object.values(PERFORMANCE).map(item => item.label);
const ASSESSMENTS = {
  qualified: '达到性能要求', below_threshold: '未达到性能要求', evaluated: '已评价布局',
  geometry_refused: '几何条件未通过', unavailable: '评价缺失',
} satisfies Record<RecommendationAssessment['state'], string>;
const PHASES = { search: '正在搜索候选布局', evaluation: '正在评价候选布局', holdout: '正在用留出头模验证' };
const SEARCH_STATES = { candidate: '已生成候选布局', no_layout: '本次搜索未得到布局', unavailable: '搜索结果缺失' };
const SETTINGS_STATES = {
  ready: '共用布局达标', not_found: '搜索预算内未找到布局', geometry_refused: '部分头模几何条件未通过',
  below_threshold: '未达到全部头模的性能要求', incomplete: '搜索或评价未完成',
} satisfies Record<SharedRecommendationSetting['status'], string>;
const COMPARISON_COUNTS = [32, 48, 64];
type HeadRole = 'none' | 'design' | 'holdout';
type Criteria = Partial<Record<typeof CRITERIA[number][0], string | null>>;
type SharedResult = Extract<LayoutRecommendationResult, { mode: 'shared' }>;
type SharedCandidate = SharedResult['candidates'][number];
/** `dataStatus` stands for the page's data status (`useDataStatus`) when it is given (the unit tests). */
type PanelProps = { request: ComputeRequest | null; heads: DesignHeadLists; ar: number; dataStatus?: DataReadiness | null };
type HeadName = (id: string) => string;

function useHeadName(heads: DesignHeadLists): HeadName {
  const { tx } = useLanguage();
  return (id) => {
    if (!id) return tx(ERNIE_HEAD_OPTION);
    const entry = heads.heads.find(({ head_id }) => head_id === id);
    return entry ? headOptionText(entry, tx) : id;
  };
}

const scorePercent = (value: number | null | undefined) => value == null || !Number.isFinite(value) ? '—' : metricPercent(value);
const scoreDistance = (value: number | null | undefined) => value == null || !Number.isFinite(value) ? '—' : metricDistance(value);
const scores = (metrics: RecommendationMetrics | null | undefined) => [
  scorePercent(metrics?.field_relative), scorePercent(metrics?.sensitivity_tail), scoreDistance(metrics?.median_mm), scoreDistance(metrics?.p90_mm),
];

function LayoutRecordLink({ id, ar, head = false }: { id?: string; ar: number; head?: boolean }) {
  const { tx } = useLanguage();
  return id ? <a className="lab-link-pill" href={layoutHref({ id }, ar)}>{tx(head ? '查看本头模的评价记录' : '查看候选布局详情')}</a> : null;
}

function CandidateCard({ title, count, radiusMm, spacingMm, recordId, ar, metrics, children }: {
  title: string; count: number; radiusMm: number; recordId?: string; ar: number;
  spacingMm?: number;
  metrics?: RecommendationMetrics | null;
  children?: ReactNode;
}) {
  const { tx } = useLanguage();
  return <div className="space-y-2 rounded-lg border border-border px-3 py-3">
    <h4 className="text-sm font-semibold">{tx(title)}</h4>
    <p className="font-mono text-sm tabular-nums">{tx(`${count} 个电极`)} · ≤{radiusMm} mm</p>
    {spacingMm != null && <p className="text-sm text-muted-foreground">{tx('最小电极间距')} · {spacingMm} mm</p>}
    {metrics && <dl className="grid gap-1 text-sm">{scores(metrics).map((value, index) => <div key={METRICS[index]} className="flex flex-wrap justify-between gap-x-2">
      <dt className="text-muted-foreground">{tx(METRICS[index])}</dt><dd className="font-mono tabular-nums">{value}</dd>
    </div>)}</dl>}
    <LayoutRecordLink id={recordId} ar={ar} />
    {children}
  </div>;
}

function HeadScores({ group, candidate, ar, name, thresholdsActive, title }: {
  group: RecommendationHeadGroup; candidate: SharedCandidate; ar: number; name: HeadName; thresholdsActive: boolean; title: string;
}) {
  const { tx } = useLanguage();
  const scored = group.heads.filter((head) => head.state !== 'geometry_refused' && head.state !== 'unavailable');
  const values = (key: 'sensitivity_tail' | 'median_mm' | 'p90_mm') => scored.flatMap((head) => {
    const score = head.metrics?.[key];
    return typeof score === 'number' && Number.isFinite(score) ? [score] : [];
  });
  const amplitudes = values('sensitivity_tail'), medians = values('median_mm'), errors = values('p90_mm');
  return <section aria-label={tx(title)} className="space-y-2">
    <h4 className="text-sm font-semibold">{tx(title)}</h4>
    <p className="text-sm">{tx(thresholdsActive ? `${group.qualified} / ${group.total} 个头模达到要求` : `${group.evaluated} / ${group.total} 个头模完成评价`)}</p>
    <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
      {[
        ['最低场重建保留率', scorePercent(group.worstField)],
        ['最低幅度保留率', scorePercent(amplitudes.length ? Math.min(...amplitudes) : null)],
        ['最高定位误差中位数', scoreDistance(medians.length ? Math.max(...medians) : null)],
        ['最高定位误差第90百分位', scoreDistance(errors.length ? Math.max(...errors) : null)],
      ].map(([label, value]) => <div key={label} className="rounded-lg border border-border p-2.5">
        <dt className="text-xs text-muted-foreground">{tx(label)}</dt><dd className="mt-1 font-mono text-sm tabular-nums">{value}</dd>
      </div>)}
    </dl>
    {group.evaluated < group.total && <p className="text-xs text-muted-foreground">{tx('最低和最高值来自已完成评价的头模。')}</p>}
    <div className="overflow-x-auto">
      <table className="w-full min-w-[43rem] text-left text-sm" aria-label={tx(title)}>
        <thead><tr className="border-b border-border align-bottom text-xs text-muted-foreground">
          {['头模', '状态', '映射后最小间距', ...METRICS].map((label) => <th scope="col" key={label} className="px-2 py-2 font-medium">{tx(label)}</th>)}
        </tr></thead>
        <tbody>{group.heads.map((head) => {
          const evaluation = candidate.evaluations.find(({ headId }) => headId === head.headId);
          return <tr key={head.headId} className="border-b border-border align-top last:border-b-0">
            <th scope="row" className="px-2 py-2 font-medium">{name(head.headId)}</th>
            <td className="min-w-28 space-y-1 px-2 py-2"><p>{tx(ASSESSMENTS[head.state])}</p>
              {head.reason && <p className="text-xs text-muted-foreground"><RuntimeMessage message={head.reason} /></p>}
              {evaluation?.recordId && <LayoutRecordLink id={evaluation.recordId} ar={ar} head />}
            </td>
            <td className="whitespace-nowrap px-2 py-2 font-mono tabular-nums">{scoreDistance(evaluation?.mappedMinimumSpacingMm)}</td>
            {scores(head.metrics).map((value, index) => <td key={METRICS[index]} className="whitespace-nowrap px-2 py-2 font-mono tabular-nums">{value}</td>)}
          </tr>;
        })}</tbody>
      </table>
    </div>
  </section>;
}

const BLOCKED_COUNTS = {
  invalid_thresholds: '请输入有效的百分比和非负的定位误差。',
  deadline: '搜索未完成，已达到时间上限', search_failed: '搜索结果缺失', no_layout: SEARCH_STATES.no_layout,
  geometry_refused: ASSESSMENTS.geometry_refused, missing_field: '场重建保留率缺失',
  missing_thresholds: '达标评价不完整', none_pass: '无达标布局',
};

function FailedLimit({ metric, metrics, thresholds }: { metric: RecommendationMetric; metrics: RecommendationMetrics; thresholds: RecommendationThresholds }) {
  const { tx } = useLanguage();
  const { label, key, unit, sign } = PERFORMANCE[metric];
  const limit = thresholds[key];
  const value = metrics[metric];
  if (value == null || limit == null) return null;
  const actual = unit === '%' ? value * 100 : value;
  // Don't round a failed value onto the boundary and make the failure look inconsistent.
  const rounded = Number(actual.toFixed(2));
  const display = (sign === '≥' ? rounded < limit : rounded > limit) ? rounded : actual;
  return <p className="text-muted-foreground">{tx(label)} <span className="inline-block tabular-nums">
    {display}{unit} · {tx('要求')} {sign} {limit}{unit}
  </span></p>;
}

type SingleScoreProps = { row: ScoredLayout; thresholds: RecommendationThresholds; ar: number };

function SingleAssessment({ row, thresholds, ar }: SingleScoreProps) {
  const { tx } = useLanguage();
  const { candidate, state, failed, missing, reason } = row;
  const id = candidate.recordId || candidate.layoutRecordId;
  return <div className="space-y-1 text-xs" data-candidate={candidate.id}>
    <p>{tx(state === 'evaluated' ? '已评价，未设性能门槛' : ASSESSMENTS[state])}</p>
    {failed.map(metric => <FailedLimit key={metric} metric={metric} metrics={candidate.metrics ?? {}} thresholds={thresholds} />)}
    {missing.map(metric => <p key={metric}>{tx(PERFORMANCE[metric].label)} · {tx('评价缺失')}</p>)}
    {reason && <RuntimeMessage message={reason} />}
    {state === 'geometry_refused' && candidate.mappedMinimumSpacingMm != null &&
      <p>{tx('实际最小间距')} · {scoreDistance(candidate.mappedMinimumSpacingMm)}</p>}
    <p className="flex flex-wrap items-center gap-x-2">
      <span className="font-mono text-muted-foreground" title={candidate.id}>#{candidate.id.slice(0, 8)}</span>
      {id && <a className="text-primary underline underline-offset-2" href={layoutHref({ id }, ar)}>
        {tx(candidate.recordId ? '复评记录' : '搜索记录')}<span className="sr-only"> #{candidate.id.slice(0, 8)}</span>
      </a>}
    </p>
  </div>;
}

function SingleCard({ title, ...props }: SingleScoreProps & { title: string }) {
  const { candidate } = props.row;
  return <CandidateCard title={title} count={candidate.electrodeCount} radiusMm={candidate.radiusMm}
    ar={props.ar} metrics={candidate.status === 'geometry_refused' || candidate.status === 'unavailable' ? null : candidate.metrics}>
    <SingleAssessment {...props} />
  </CandidateCard>;
}

function CountScore(props: SingleScoreProps) {
  return <>
    <p className="font-mono font-semibold tabular-nums">{scorePercent(props.row.field)}</p>
    <SingleAssessment {...props} />
  </>;
}

function CountChange({ change, reference }: { change: number | null; reference: ScoredLayout | null }) {
  const { tx } = useLanguage();
  if (change === null || !reference) return <>—</>;
  // Subtracting two ratios can represent a 0.01 point step as 0.009999999999998899.
  const tiny = change !== 0 && Math.abs(change) < 0.01 - 100 * Number.EPSILON;
  return <>
    <p className="text-xs text-muted-foreground">{tx(`与 ${reference.candidate.electrodeCount} 个电极相比`)}</p>
    <span className="font-mono tabular-nums">{tiny ? tx(change > 0 ? '提高不足 0.01' : '下降不足 0.01')
      : `${change > 0 ? '+' : ''}${change.toFixed(2)}`}</span>
  </>;
}

function ElectrodeCountResults({ result, ar }: { result: SingleResult; ar: number }) {
  const { tx } = useLanguage();
  const { thresholds } = result.plan;
  const limited = result.single.thresholdsActive;
  const primaryTitle = limited ? '达标布局的最高场重建保留率' : '本档最高场重建保留率';
  const changeTitle = '保留率变化（百分点）';
  const overallTitle = '全部候选的最高场重建保留率';
  const rows = electrodeCountComparisons(result);
  const mobileLabel = (label: string) => <span aria-hidden="true" className="block text-xs text-muted-foreground sm:hidden">{tx(label)}</span>;
  return <div>
    {(!result.searchComplete || result.single.state === 'incomplete') &&
      <p className="mb-2 text-sm text-warning">{tx('仅比较已完成档位。')}</p>}
    <table className="w-full text-left text-sm max-sm:block">
      <caption className="mb-1 text-left text-sm font-semibold max-sm:block">{tx('各档电极数量的试算结果')}</caption>
      <thead className="max-sm:sr-only"><tr className="border-b border-border text-xs text-muted-foreground">
        {['电极数量', primaryTitle, changeTitle, ...(limited ? [overallTitle] : [])].map(label =>
          <th key={label} scope="col" className="px-2 py-2 font-medium">{tx(label)}</th>)}
      </tr></thead>
      <tbody className="max-sm:block">{rows.map(({ count, blocked, primary, overall, reference, change }) =>
        <tr key={count} data-single-count={count} className="border-b border-border align-top last:border-b-0 max-sm:block max-sm:py-2">
          <th scope="row" className="px-2 py-2 font-mono font-medium tabular-nums max-sm:block">
            <span className="max-sm:hidden">{count}</span><span className="sm:hidden">{tx(`${count} 个电极`)}</span>
          </th>
          <td className="space-y-1 px-2 py-2 max-sm:block" data-result="primary">
            {mobileLabel(primaryTitle)}
            {primary ? <CountScore row={primary} thresholds={thresholds} ar={ar} /> : blocked && tx(BLOCKED_COUNTS[blocked])}
          </td>
          <td className="px-2 py-2 max-sm:block" data-result="change">
            {mobileLabel(changeTitle)}<CountChange change={change} reference={reference} />
          </td>
          {limited && <td className="space-y-1 px-2 py-2 max-sm:block" data-result="overall">
            {mobileLabel(overallTitle)}
            {overall ? <CountScore row={overall} thresholds={thresholds} ar={ar} /> : '—'}
          </td>}
        </tr>)}</tbody>
    </table>
  </div>;
}

function orderedSharedRows(shared: SharedResult['shared']) {
  const ranked = new Set(shared.ranking.map(({ candidate }) => candidate.id));
  return [...shared.ranking, ...shared.rows.filter(({ candidate }) => !ranked.has(candidate.id))];
}

function SharedRecommendations({ shared, ar, name }: { shared: SharedResult['shared']; ar: number; name: HeadName }) {
  const { tx } = useLanguage();
  const { winner, minimum, thresholdsActive } = shared;
  if (!winner) return null;

  const same = minimum?.candidate.id === winner.candidate.id;
  const highestTitle = same ? '达标方案中保留率最高且电极最少'
    : thresholdsActive ? '达标方案中场重建保留率最高' : '场重建保留率最高';
  const rows = [{ title: highestTitle, row: winner }];
  const comparison = minimum && !same;
  if (comparison) rows.push({ title: '达标方案中电极最少', row: minimum });
  const difference = comparison && winner.design.worstField != null && minimum.design.worstField != null
    ? Math.abs(winner.design.worstField - minimum.design.worstField) * 100 : null;
  const displayedDifference = difference === null ? null : difference > 0 && difference < 0.01 ? '<0.01' : difference.toFixed(2);

  return <>
    {displayedDifference != null && comparison && <p className="text-sm text-muted-foreground">
      {tx(`两种推荐相差 ${winner.candidate.electrodeCount - minimum.candidate.electrodeCount} 个电极，最低场重建保留率相差 ${displayedDifference} 个百分点。`)}
    </p>}
    {rows.map(({ title, row: { candidate, design, holdout } }) => <CandidateCard key={candidate.id} title={title}
      count={candidate.electrodeCount} radiusMm={candidate.radiusMm} spacingMm={candidate.spacingMm}
      recordId={candidate.layoutRecordId ?? candidate.evaluations.find(({ status, recordId }) => status === 'evaluated' && recordId)?.recordId} ar={ar}>
      {comparison && <p className="text-sm">{tx('最低场重建保留率')} · <span className="font-mono tabular-nums">{scorePercent(design.worstField)}</span></p>}
      <details className="space-y-3" open={!comparison}>
        <summary className="cursor-pointer text-sm font-medium">{tx('查看逐头模评分')}</summary>
        <HeadScores title="参与布局选择的头模结果" group={design} candidate={candidate} ar={ar} name={name} thresholdsActive={thresholdsActive} />
        {holdout.total > 0 && <HeadScores title="留出头模的验证结果" group={holdout} candidate={candidate} ar={ar} name={name} thresholdsActive={thresholdsActive} />}
      </details>
    </CandidateCard>)}
  </>;
}

function limitingMappedSpacing(row: SharedRecommendationSetting['best']) {
  if (!row) return null;
  let limiting: { headId: string; spacing: number } | null = null;
  for (const { headId, state } of row.design.heads) {
    const spacing = row.candidate.evaluations.find((evaluation) => evaluation.headId === headId)?.mappedMinimumSpacingMm;
    if (state === 'unavailable' || spacing === undefined || !Number.isFinite(spacing)) return null;
    if (!limiting || spacing < limiting.spacing) limiting = { headId, spacing };
  }
  return limiting;
}

function SharedSettingsTable({ settings, thresholdsActive, ar, name }: {
  settings: SharedRecommendationSetting[]; thresholdsActive: boolean; ar: number; name: HeadName;
}) {
  const { tx } = useLanguage();
  return <div className="overflow-x-auto">
    <table className="w-full min-w-[35rem] text-left text-sm">
      <caption className="mb-1 text-left text-sm font-semibold">{tx('各档电极数与间距的比较')}</caption>
      <thead><tr className="border-b border-border text-xs text-muted-foreground">
        {['电极数量', '最小电极间距', '实际最小间距', '状态', '通过几何筛查', ...(thresholdsActive ? ['达到性能要求'] : []), '最低场重建保留率', '布局详情'].map((label) => <th key={label} scope="col" className="px-2 py-2 font-medium">{tx(label)}</th>)}
      </tr></thead>
      <tbody>{settings.map(({ electrodeCount, spacingMm, status, best }) => {
        const design = best?.design;
        const passedGeometry = design?.heads.filter(({ headId }) => best?.candidate.evaluations.some((score) => score.headId === headId && score.status === 'evaluated')).length;
        const limiting = limitingMappedSpacing(best);
        return <tr key={`${electrodeCount}:${spacingMm}`} className="border-b border-border align-top last:border-b-0" data-shared-setting={`${spacingMm}:${electrodeCount}`}>
          <th scope="row" className="px-2 py-2 font-mono font-medium tabular-nums">{electrodeCount}</th>
          <td className="whitespace-nowrap px-2 py-2 font-mono tabular-nums">{spacingMm} mm</td>
          <td className="px-2 py-2" data-actual-spacing>{limiting ? <>
            <span className="whitespace-nowrap font-mono tabular-nums" title={`${limiting.spacing} mm`}>{scoreDistance(limiting.spacing)}</span>
            <span className="block text-xs text-muted-foreground">{name(limiting.headId)}</span>
          </> : '—'}</td>
          <td className="px-2 py-2">{tx(SETTINGS_STATES[status])}</td>
          <td className="whitespace-nowrap px-2 py-2 font-mono tabular-nums">{design ? `${passedGeometry} / ${design.total}` : '—'}</td>
          {thresholdsActive && <td className="whitespace-nowrap px-2 py-2 font-mono tabular-nums">{design ? `${design.qualified} / ${design.total}` : '—'}</td>}
          <td className="px-2 py-2 font-mono tabular-nums">{scorePercent(design && design.evaluated === design.total ? design.worstField : null)}</td>
          <td className="px-2 py-2"><LayoutRecordLink id={best?.candidate.layoutRecordId} ar={ar} /></td>
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

export function LayoutRecommendationResults({ result, heads, ar }: {
  result: LayoutRecommendationResult; heads: DesignHeadLists; ar: number;
}) {
  const { tx } = useLanguage();
  const name = useHeadName(heads);
  const ranking = result.mode === 'single' ? result.single : result.shared;
  if (ranking.state === 'invalid_thresholds') return <p role="alert">{tx('请输入有效的百分比和非负的定位误差。')}</p>;
  const guidance = !result.searchComplete ? '' : ranking.state === 'incomplete' ? '候选布局缺少必要的评价，无法完成推荐。'
    : ranking.state === 'none_pass' ? result.mode === 'single' ? '试算的布局中，没有方案达到全部性能要求。' : '没有布局在所有设计头模上达到要求。'
    : ranking.state === 'no_thresholds' || (result.mode === 'shared' && ranking.state === 'ready' && !ranking.thresholdsActive)
      ? '填写性能要求后，可以比较达标方案里的最少电极数。'
    : ranking.state === 'no_candidates' ? '本次没有得到可推荐的布局。' : '';
  return <div className="mt-4 space-y-3 border-t border-border pt-4" data-recommendation-result={result.mode}>
    <p className="text-sm text-muted-foreground">{tx('结果使用启动时的布局设置。')} {tx(`本次试算电极数：${result.searchedCounts.join('、')}。`)}</p>
    {!result.searchComplete && <p className="text-sm text-warning">{tx('部分搜索未完成或达到时间上限。目前只显示已有结果。')}</p>}
    {guidance && <output className="block text-sm">{tx(guidance)}</output>}
    {result.mode === 'single' ? <>
      <p className="text-sm text-muted-foreground">{tx('头模')} · {name(result.plan.designHeads[0] || result.plan.request.head_id || '')}</p>
      {result.single.thresholdsActive && <p className="flex flex-wrap gap-x-3 text-sm" data-run-thresholds>
        <span className="font-medium">{tx('本次性能要求')}</span>
        {Object.values(PERFORMANCE).map(({ label, key, unit, sign }) => {
          const limit = result.plan.thresholds[key];
          return limit == null ? null : <span key={key}>{tx(label)} {sign} {limit}{unit}</span>;
        })}
      </p>}
      <p className="text-xs text-muted-foreground">{tx('保留率是当前头模和设置下的仿真结果。差值比较两套完整布局。')}</p>
      {result.searchComplete && result.single.state !== 'incomplete' && <div className="grid gap-3 sm:grid-cols-2">
        {([
          ['达标方案中电极最少', result.single.minimum], ['全部候选的最高场重建保留率', result.single.highest],
        ] as const).map(([title, row]) => row && <SingleCard key={title} title={title} row={row} thresholds={result.plan.thresholds} ar={ar} />)}
      </div>}
      <ElectrodeCountResults result={result} ar={ar} />
      {result.single.rows.length > 0 && <details>
        <summary className="cursor-pointer text-sm font-medium">{tx('所有试算结果')}</summary>
        <div className="mt-2 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{result.single.rows.map(row => <SingleCard key={row.candidate.id}
          title={`搜索种子 ${row.candidate.seedIndex}`} row={row} thresholds={result.plan.thresholds} ar={ar} />)}</div>
      </details>}
    </> : <>
      <p className="text-sm text-muted-foreground">{tx('共用布局须在每个设计头模上达标。保留率按得分最低的设计头模比较。')}</p>
      <SharedRecommendations shared={result.shared} ar={ar} name={name} />
      <SharedSettingsTable settings={result.settings} thresholdsActive={result.shared.thresholdsActive} ar={ar} name={name} />
      {result.shared.rows.length > 0 && <details>
        <summary className="cursor-pointer text-sm font-medium">{tx('所有试算结果')}</summary>
        <div className="mt-2 grid gap-2">{orderedSharedRows(result.shared).map(({ candidate, design }) => <details key={candidate.id} className="rounded-lg border border-border p-2.5">
          <summary className="cursor-pointer text-sm font-medium">{tx(`${candidate.electrodeCount} 个电极`)} · {candidate.spacingMm} mm · {tx(`搜索种子 ${candidate.seedIndex}`)} · {tx(result.shared.thresholdsActive ? `${design.qualified} / ${design.total} 个头模达到要求` : `${design.evaluated} / ${design.total} 个头模完成评价`)} · #{candidate.id.slice(0, 8)}</summary>
          <div className="mt-2 space-y-2"><LayoutRecordLink id={candidate.layoutRecordId} ar={ar} />
            <HeadScores title="参与布局选择的头模结果" group={design} candidate={candidate} ar={ar} name={name} thresholdsActive={result.shared.thresholdsActive} />
          </div>
        </details>)}</div>
      </details>}
    </>}
    {result.searches.length > 0 && <details>
      <summary className="cursor-pointer text-sm font-medium">{tx('查看搜索记录')}</summary>
      <ul className="mt-2 space-y-1.5 text-sm text-muted-foreground">{result.searches.map((entry) => <li key={`${entry.headId}:${entry.electrodeCount}:${entry.spacingMm}:${entry.seedIndex}:${entry.objective}`}>
        {entry.headId === undefined ? tx('多个头模共同搜索') : name(entry.headId)} · {tx(`${entry.electrodeCount} 个电极`)} · {entry.spacingMm} mm · {tx(`搜索种子 ${entry.seedIndex}`)} · {tx(objectiveModeLabel(entry.objective) || '下尾极小极大（默认）')} · {tx(SEARCH_STATES[entry.status])}
        {entry.candidateId && <> · #{entry.candidateId.slice(0, 8)}</>}
        {entry.deadlineLimited && <> · {tx('达到时间上限')}</>}{entry.reason && <> · <RuntimeMessage message={entry.reason} status={entry.status === 'no_layout' ? 'no_layout' : 'failed'} /></>}
      </li>)}</ul>
    </details>}
  </div>;
}

/**
 * Why a shared layout cannot be searched with the heads this installation has: fewer than two installed, named, with
 * the commands that install head packages (`ModelDataInstallHint`); `null` while the list is read or could not be
 * read, and once two heads are installed (choosing two of them is the form's own message).
 */
export function SharedHeadsNotice({ heads, status, name }: {
  heads: DesignHeadLists; status: DataReadiness | null; name: HeadName;
}) {
  const { tx } = useLanguage();
  if (heads.loading || heads.error) return null;
  const installed = heads.heads.map(({ head_id }) => head_id);
  const shortfall = sharedHeadShortfall(installed, 0);
  if (shortfall !== 'none' && shortfall !== 'one') return null;
  return <div className="text-sm text-muted-foreground" data-shared-heads-installed={installed.length}>
    <p>{tx(shortfall === 'none' ? SHARED_NO_HEADS : sharedOneHead(name(installed[0])))}</p>
    <ModelDataInstallHint target={headInstallTargets(installed, status?.downloadable_packages ?? [])} suffix={SHARED_HEADS_SUFFIX} />
  </div>;
}

function RecommendationForm({ request, heads, ar, dataStatus }: PanelProps) {
  const { tx } = useLanguage();
  const name = useHeadName(heads);
  const live = useDataStatus().status;
  const status = dataStatus !== undefined ? dataStatus : live;
  const rolePrefix = useId();
  const spacingId = useRef(0);
  const [mode, setMode] = useState<LayoutRecommendationPlan['mode']>('single');
  const [budget, setBudget] = useState<NonNullable<LayoutRecommendationPlan['budget']>>('standard');
  const [maximum, setMaximum] = useState<number | null>(null);
  const [primaryCount, setPrimaryCount] = useState<number | null>(null);
  const [extraCounts, setExtraCounts] = useState<number[]>([]);
  const [baseSpacingInput, setBaseSpacingInput] = useState<string | null>(null);
  const [extraSpacings, setExtraSpacings] = useState<{ id: number; value: string }[]>([]);
  const [criteria, setCriteria] = useState<Criteria>({});
  const [roles, setRoles] = useState<Record<string, HeadRole>>({});
  const { run, stop, isRunning, progress, result, error } = useLayoutRecommendation();
  const [stopped, setStopped] = useState(false);
  const headIds = heads.heads.map(({ head_id }) => head_id);
  const shared = mode === 'shared';
  const designHeads = shared ? headIds.filter((id) => roles[id] === 'design') : [];
  const holdoutHeads = shared ? headIds.filter((id) => roles[id] === 'holdout') : [];
  const inheritedCount = request?.electrode_count ?? (request?.allocation_mode === 'adaptive' ? 48 : 64);
  const maxElectrodes = maximum ?? inheritedCount;
  const selectedCount = primaryCount ?? inheritedCount;
  const supportedCounts = request ? recommendationCounts(request, 64) : ELECTRODE_COUNTS;
  const sharedElectrodeCounts = [...new Set([selectedCount, ...extraCounts])].sort((a, b) => a - b);
  const unsupportedCount = sharedElectrodeCounts.some((count) => !supportedCounts.includes(count));
  const counts = shared ? sharedElectrodeCounts : request ? recommendationCounts(request, maxElectrodes) : [];
  const baseSpacingText = baseSpacingInput ?? String(requestSpacingMm(request));
  const baseSpacing = Number(baseSpacingText);
  const sharedSpacingsMm = [...new Set(extraSpacings.filter(({ value }) => value !== '').map(({ value }) => Number(value)))].sort((a, b) => a - b);
  const invalidSpacing = !isSpacingMm(baseSpacing) || sharedSpacingsMm.some((value) => !isSpacingMm(value) || value < baseSpacing);
  const comparedSpacings = [...new Set([baseSpacing, ...sharedSpacingsMm])];
  const thresholds: LayoutRecommendationPlan['thresholds'] = {};
  const invalid = new Set<keyof Criteria>();
  for (const [key] of CRITERIA) {
    const value = criteria[key];
    if (value === undefined || value === '') continue;
    const n = Number(value);
    if (value === null || !Number.isFinite(n) || ((key === 'maxMedianMm' || key === 'maxP90Mm') && n < 0)) invalid.add(key);
    else thresholds[key] = n;
  }
  const plan: LayoutRecommendationPlan | null = request ? {
    mode, request, maxElectrodes, thresholds, designHeads, holdoutHeads, budget,
    ...(shared ? { sharedElectrodeCounts, sharedMinimumSpacingMm: baseSpacing, sharedSpacingsMm } : {}),
  } : null;
  const installedShortfall = shared && !heads.loading && !heads.error && headIds.length < 2;
  // The base model data is read by every search: without it nothing can start, and the notice above says how to install it.
  const blocked = baseMissing(status) ? RECOMMENDATION_BASE_MISSING
    : !plan ? '先在上方选定佩戴区域并检查高级设置。'
    : shared && unsupportedCount ? '所选电极数量与当前区域数或配额规则不兼容。'
    : !counts.length ? '没有符合当前布置和上限的电极数。'
    : shared && invalidSpacing ? RECOMMENDATION_SPACING_INVALID
    : invalid.size ? '请输入有效的百分比和非负的定位误差。'
    : shared && request?.data_prior ? '共用布局使用各头模的默认源模型。请先取消上方的数据先验。'
    : installedShortfall ? SHARED_TOO_FEW_INSTALLED
    : shared && designHeads.length < 2 ? '请至少选择两个头模参与布局选择。' : '';
  const plannedSearches = plan && !blocked && counts.length * (shared ? comparedSpacings.length : 1) * recommendationSearchesPerCount(plan);
  const budgetControl = <label className="lab-label">{tx('搜索次数')}
    <select className="lab-select mt-1.5" value={budget} onChange={(event) => setBudget(event.target.value === 'extended' ? 'extended' : 'standard')}>
      <option value="standard">{tx('标准（两个搜索种子）')}</option>
      <option value="extended">{tx('扩展（三个搜索种子）')}</option>
    </select>
  </label>;
  const compareCounts = COMPARISON_COUNTS.filter((count) => supportedCounts.includes(count));

  return <>
    <form className="mt-3 space-y-3" onSubmit={(event) => {
      event.preventDefault();
      if (!plan || blocked || isRunning) return;
      setStopped(false);
      void run(plan);
    }}>
      <fieldset disabled={isRunning} className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(6rem,1fr)_minmax(0,1.25fr)]">
        <label className="lab-label">{tx('推荐目标')}
          <select className="lab-select mt-1.5" value={mode} onChange={(event) => setMode(event.target.value === 'shared' ? 'shared' : 'single')}>
            <option value="single">{tx('为一个头模选择电极数量')}</option>
            <option value="shared">{tx('让多个头模共同搜索布局')}</option>
          </select>
        </label>
        <label className="lab-label">{tx(shared ? '电极数量' : '电极数上限')}
          <select className="lab-select mt-1.5 font-mono tabular-nums" value={shared ? selectedCount : maxElectrodes}
            onChange={(event) => {
              const count = Number(event.target.value);
              if (shared) {
                setPrimaryCount(count);
                setExtraCounts(extraCounts.filter((value) => value !== count));
              } else setMaximum(count);
            }}>
            {ELECTRODE_COUNTS.map((count) => <option key={count} value={count} disabled={shared ? !supportedCounts.includes(count) : count === 64 && request?.allocation_mode === 'adaptive'}>{count}</option>)}
          </select>
        </label>
        {shared ? <label className="lab-label">{tx('最小电极间距（mm）')}
          <input type="number" className="lab-select mt-1.5 font-mono tabular-nums" inputMode="decimal" min={MIN_SPACING_MM} max={MAX_SPACING_MM}
            step={SPACING_FIELD_STEP_MM} required aria-invalid={!isSpacingMm(baseSpacing) || undefined} value={baseSpacingText}
            onChange={(event) => setBaseSpacingInput(event.target.value)} />
        </label> : budgetControl}
      </fieldset>
      <p className="text-sm text-muted-foreground">{tx(shared ? '所有参与设计的头模共同约束同一套点位。留出头模用于复评推荐的布局。' : '用上方的布置条件，在当前头模上比较预算内的电极数量。')}</p>
      {!shared && <p className="text-sm"><span className="text-muted-foreground">{tx('当前头模')}</span> · {name(request?.head_id ?? '')}</p>}
      {shared && <fieldset disabled={isRunning} className="space-y-2 rounded-lg border border-border px-3 pb-3">
        <legend className="px-1 text-sm font-medium">{tx('选择头模及用途')}</legend>
        {headIds.length === 0 && heads.loading && <p className="text-sm text-muted-foreground">{tx('正在读取可用头模…')}</p>}
        <SharedHeadsNotice heads={heads} status={status} name={name} />
        {heads.error && <p className="text-sm text-warning">{tx(heads.error)}</p>}
        {headIds.map((id, index) => <div key={id} className="grid items-center gap-1.5 py-0.5 sm:grid-cols-2">
          <label htmlFor={`${rolePrefix}-${index}`} className="break-all text-sm">{name(id)}</label>
          <select id={`${rolePrefix}-${index}`} className="lab-select" value={roles[id] ?? 'none'}
            onChange={(event) => setRoles({ ...roles, [id]: event.target.value as HeadRole })}>
            <option value="none">{tx('不使用')}</option>
            <option value="design">{tx('参与共用布局搜索')}</option>
            <option value="holdout">{tx('留作验证')}</option>
          </select>
        </div>)}
      </fieldset>}
      {shared && <details className="rounded-lg border border-border px-3 py-2.5">
        <summary className="cursor-pointer text-sm font-medium">{tx('比较更多电极数量或间距')}</summary>
        <fieldset disabled={isRunning} className="mt-3 space-y-3">
          <fieldset>
            <legend className="mb-1.5 text-sm font-medium">{tx('其他电极数量（可选）')}</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-2">
              {ELECTRODE_COUNTS.filter((count) => count !== selectedCount).map((count) => <label className="flex items-center gap-1.5 text-sm" key={count}>
                <input className="accent-primary" type="checkbox" disabled={!supportedCounts.includes(count) && !extraCounts.includes(count)} checked={extraCounts.includes(count)}
                  onChange={(event) => setExtraCounts(event.target.checked ? [...extraCounts, count] : extraCounts.filter((value) => value !== count))} />{count}
              </label>)}
            </div>
            {compareCounts.length > 1 && <Button className="mt-2" type="button" size="sm" variant="outline" onClick={() => {
              setPrimaryCount(compareCounts[0]);
              setExtraCounts(compareCounts.slice(1));
            }}>{tx(`比较 ${compareCounts.join('、')} 个电极`)}</Button>}
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">{tx('其他间距（可选）')}</legend>
            <p className="text-xs text-muted-foreground">{tx('对每个间距比较相同的电极数量。新增间距至少等于上方设置的最小间距。')}</p>
            {extraSpacings.map(({ id, value }, index) => <div key={id} className="flex flex-wrap items-end gap-2">
              <label className="lab-label flex-1 min-w-28">{tx(`比较间距 ${index + 1}（mm）`)}
                <input type="number" className="lab-select mt-1.5 font-mono tabular-nums" inputMode="decimal" min={isSpacingMm(baseSpacing) ? baseSpacing : MIN_SPACING_MM}
                  max={MAX_SPACING_MM} step={SPACING_FIELD_STEP_MM} value={value}
                  onChange={(event) => setExtraSpacings(extraSpacings.map((entry) => entry.id === id ? { ...entry, value: event.target.value } : entry))} />
              </label>
              <Button type="button" size="sm" variant="outline" onClick={() => setExtraSpacings(extraSpacings.filter((entry) => entry.id !== id))}>{tx('移除此间距')}</Button>
            </div>)}
            <Button type="button" size="sm" variant="outline" onClick={() => setExtraSpacings([...extraSpacings, { id: spacingId.current++, value: '' }])}>{tx('添加比较间距')}</Button>
          </fieldset>
          {budgetControl}
        </fieldset>
      </details>}
      <fieldset disabled={isRunning} className="space-y-2 rounded-lg border border-border px-3 pb-3">
        <legend className="px-1 text-sm font-medium">{tx('性能要求（可选）')}</legend>
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">{CRITERIA.map(([key, label]) => <label key={key} className="lab-label min-w-0">
          {tx(label)}
          <input type="number" step="any" min={key === 'maxMedianMm' || key === 'maxP90Mm' ? 0 : undefined} inputMode="decimal" className="lab-select mt-1.5 font-mono tabular-nums" value={criteria[key] ?? ''}
            aria-invalid={invalid.has(key)} onInput={({ currentTarget }) =>
              setCriteria({ ...criteria, [key]: currentTarget.validity.badInput ? null : currentTarget.value })} />
          {invalid.has(key) && <span className="text-xs text-danger">{tx('请检查此项输入。')}</span>}
        </label>)}</div>
        <p className="text-xs text-muted-foreground">{tx('留空的指标不参与筛选。')}</p>
      </fieldset>
      {request?.allocation_mode === 'adaptive' && <p className="text-xs text-muted-foreground">{tx('自适应配额最多可试算 48 个电极。切换到均分配额可试算 64 个。')}</p>}
      {counts.length > 0 && <p className="text-sm text-muted-foreground">{tx(`将尝试以下电极数：${counts.join('、')}。`)}{' '}
        {shared && !invalidSpacing && <>{tx(`将比较以下间距：${comparedSpacings.join('、')} mm。`)}{' '}</>}
        {!!plannedSearches && tx(`将进行 ${plannedSearches} 次布局搜索，以及后续的候选布局评价。`)}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={Boolean(blocked) || isRunning}>{tx(shared ? '开始搜索共用布局' : '开始自动推荐')}</Button>
        {isRunning && <Button type="button" variant="outline" onClick={() => { stop(); setStopped(true); }}>{tx('停止推荐')}</Button>}
        {blocked && <p className="text-sm text-muted-foreground">{tx(blocked)}</p>}
      </div>
    </form>
    {isRunning && <output className="mt-3 block space-y-2 text-sm">
      {progress ? <>
        <span className="block">{tx(PHASES[progress.phase])} · {progress.completed} / {progress.total}
          {progress.electrodeCount != null && <> · {tx(`${progress.electrodeCount} 个电极`)}</>}
          {progress.spacingMm != null && <> · {progress.spacingMm} mm</>}
          {progress.headId !== undefined && <> · {name(progress.headId)}</>}
        </span>
        <progress aria-label={tx(PHASES[progress.phase])} className="block h-2 w-full accent-primary" value={progress.completed} max={Math.max(1, progress.total)} />
      </> : <span className="block">{tx('正在准备自动推荐…')}</span>}
      <span className="block text-xs text-muted-foreground">{tx('停止后此页面不再提交任务，已提交的任务可继续完成并在下次使用。')}</span>
    </output>}
    {stopped && <output className="mt-2 block text-sm text-muted-foreground">{tx('停止后此页面不再提交任务，已提交的任务可继续完成并在下次使用。')}</output>}
    {error && <div role="alert" className="mt-3 text-sm text-danger"><RuntimeMessage message={error} /></div>}
    {result && <LayoutRecommendationResults result={result} heads={heads} ar={ar} />}
  </>;
}

export function LayoutRecommendationSection(props: PanelProps) {
  const { tx } = useLanguage();
  return <section id="layout-recommendation" aria-labelledby="layout-recommendation-title" className="lab-panel mt-5 scroll-mt-24">
    <h2 id="layout-recommendation-title" className="font-semibold">{tx('自动推荐布局')}</h2>
    {SHOWCASE ? <ShowcaseComputeNotice className="mt-3" /> : <RecommendationForm {...props} />}
  </section>;
}
