'use client';
/**
 * Scores on the nearest heads (plan 0005 slice 13, decisions K10 and N2–N9): the layout itself, never its geometric
 * fit, is evaluated on the head models closest to the subject's circumference and cephalic index, and, for reference,
 * on Ernie under the same cross-head protocol (`referenceHead`, ernie_xh). `NearestHeadsView` renders from its props
 * alone; `NearestHeadsPanel` reads the measurements, submits the jobs on request and follows them.
 */
import { useEffect, useRef, useState } from 'react';
import { readHeadMeasurements } from '@/client/head-measurements';
import { ApiError, followTask, isTaskRunning, sessionToken, submitTask } from '@/client/task-client';
import { ModelDataInstallHint } from '@/components/data-readiness-notice';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { Button } from '@/components/ui/button';
import { metricLabels, reading } from '@/features/robustness/robustness-summary-visuals';
import type { DesignJob, ElectrodeDesign } from '@/lib/design-decision';
import {
  DEFAULT_MEASUREMENT_SCALES,
  ERNIE_ROW,
  FAR_DISTANCE,
  NEAREST_COUNT,
  NEAREST_METRICS,
  headDistance,
  headEvaluationBody,
  isCandidate,
  isFar,
  nearestHeads,
  referenceHead,
  runTargets,
  scoreRange,
  type HeadMeasurementListing,
  type HeadMeasurements,
  type NearestHead,
  type PersonMeasurements,
} from '@/lib/nearest-heads';
import type { SpacingMm } from '@/lib/spacing';
import { cn } from '@/lib/utils';

/** What the personalizer hands over: the layout to evaluate, its spacing, or why it cannot be evaluated. */
export type NearestHeadsSource = { design: ElectrodeDesign | null; spacing: SpacingMm | null; problem: string | null };
export type NearestListingState =
  | { phase: 'loading' }
  | { phase: 'error' }
  | { phase: 'ready'; listing: HeadMeasurementListing };
export type NearestRowState = { kind: 'submitting' } | { kind: 'job'; job: DesignJob } | { kind: 'error'; message: string };
export { ERNIE_ROW };
/** The last run: the subject, layout and heads it was submitted for, the head the Ernie row was scored on, and each row's job. */
export type NearestRun = {
  id: number;
  personKey: string;
  designKey: string;
  person: PersonMeasurements;
  spacing: SpacingMm;
  heads: NearestHead[];
  ernie: HeadMeasurements | null;
  /** The head the Ernie row was scored on (ernie_xh), or null when it was not scored. */
  reference: string | null;
  states: Record<string, NearestRowState>;
};

export const NEAREST_HEADS_UNREADABLE = '头模测量无法读取';
export const NEAREST_PHOTO_PENDING = '请先完成照片标志点解算。';
export const NEAREST_INVALID_DESIGN = '该布局不能提交为坐标评价（例如跨区自适应配额的64点布局），因此不能在其他头模上评分。';
export const NEAREST_INVALID_SPACING = '坐标导入的电极间距设置无效，请先在上方修正。';
const LOADING = '正在读取头模测量…';
const NO_HEADS = '没有可用的头模测量。请安装跨头模示例数据包。';
const STALE = '受试者头型或布局已改变：表中评分对应上次评价时的头模和布局。';
const PHOTO_CI = '照片模式的头长宽指数由耳屏间宽与鼻根–枕外隆凸长求得；在这些头模上，这一定义与赤道定义相差−4.6至+2.9。';
const DEFINITION =
  '头模的头围是其标准64导赤道上20个电极（Fpz–T8–Oz–T7一圈）连成的折线长度，比沿头皮的光滑曲线短约3 mm；头长宽指数 = 100 × T7–T8距离 ÷ Fpz–Oz距离。卷尺头围和卡尺头长宽指数与此定义相近但不相同。';
const WAIT = '每个头模约需2–4秒；已算过的组合立即读取。';
const intro = (count: number, scales: { circumference_mm: number; cephalic_index: number }) =>
  `按头围与头长宽指数找出与受试者最接近的${count}个头模（距离 = √((ΔC/${scales.circumference_mm} mm)² + (ΔCI/${scales.cephalic_index})²)），并在这些头模上评价该布局本身（不是拟合后的坐标）。`;
const conditions = (spacing: SpacingMm | null) =>
  `评价条件：独立噪声、默认电导率、种子42、扰动半径6 mm、最小间距${spacing ?? '—'} mm。`;
const farNote = (distance: number) =>
  `标“较远”的头模与受试者的距离超过${distance}（约为头模间典型差异的两倍），其评分对该受试者的参考价值较低。`;
const sameSubjectNote = (heads: readonly string[]) => `${heads.join('、')}与Ernie是同一被试，不作为相近头模。`;
const referenceNote = (headId: string) =>
  `Ernie行在${headId}上评分，即按跨头协议打包的Ernie：其源采样与其他头模行相同，评分可直接比较；坐标评价页的Ernie评分用生产源采样，与此不同，定位一项尤甚。`;
const NO_REFERENCE =
  '没有可用的跨头协议Ernie头模（与Ernie同一被试，如ernie_xh），Ernie行不评分：坐标评价页的Ernie评分用生产源采样，不能与其他头模行直接比较。';
const rangeLabel = (count: number) => `范围（${count}个头模）`;

const centimetres = (mm: number | null | undefined) => (typeof mm === 'number' ? `${(mm / 10).toFixed(1)} cm` : '—');
const index = (ci: number | null | undefined) => (typeof ci === 'number' ? ci.toFixed(1) : '—');
const rowStatus = (state: NearestRowState | undefined) =>
  !state ? 'pending' : state.kind === 'job' ? state.job.status : state.kind;
const completedScores = (state: NearestRowState | undefined) =>
  state?.kind === 'job' && state.job.status === 'completed' ? state.job.result?.nominal ?? null : null;

export type NearestHeadsViewProps = {
  listing: NearestListingState;
  /** The subject now: null while a photo solve is pending. */
  person: PersonMeasurements | null;
  photoMode: boolean;
  /** The spacing the panel evaluates at, null when the source's is invalid. */
  spacing: SpacingMm | null;
  /** Why the source layout cannot be evaluated, or null. */
  problem: string | null;
  run: NearestRun | null;
  /** The subject or the layout changed after the run. */
  stale: boolean;
  running: boolean;
  canRun: boolean;
  onRun?: () => void;
};

/** The panel as markup: before a run the nearest heads of the subject now, after one the heads of that run. */
export function NearestHeadsView({ listing, person, photoMode, spacing, problem, run, stale, running, canRun, onRun }: NearestHeadsViewProps) {
  const { tx } = useLanguage();
  const ready = listing.phase === 'ready' ? listing.listing : null;
  const scales = ready?.scales ?? DEFAULT_MEASUREMENT_SCALES;
  const subject = run ? run.person : person;
  const heads = run ? run.heads : ready && person ? nearestHeads(person, ready) : [];
  const ernie = run ? run.ernie : ready?.ernie ?? null;
  // The head the Ernie row is (or was) scored on; null leaves the row unscored.
  const reference = run ? run.reference : ready ? referenceHead(ready)?.head_id ?? null : null;
  const ernieDistance = subject && ernie ? headDistance(subject, ernie, scales) : null;
  const candidates = ready ? ready.heads.filter(isCandidate).length : 0;
  const sameSubject = ready ? ready.heads.filter((head) => head.same_subject_as_ernie === true).map((head) => head.head_id) : [];
  const anyFar = heads.some(({ distance }) => isFar(distance));
  const completed = heads.map(({ head }) => completedScores(run?.states[head.head_id])).filter((scores) => scores !== null);
  const reasons = [
    ...(photoMode && !person ? [NEAREST_PHOTO_PENDING] : []),
    ...(problem ? [problem] : []),
  ];

  const metricCells = (state: NearestRowState | undefined) => {
    const scores = completedScores(state);
    if (scores) return NEAREST_METRICS.map((metric) => (
      <td key={metric} className="px-3 py-2 font-mono tabular-nums">{tx(reading(scores[metric], metric))}</td>
    ));
    if (!state) return NEAREST_METRICS.map((metric) => <td key={metric} className="px-3 py-2 text-muted-foreground">—</td>);
    return (
      <td colSpan={NEAREST_METRICS.length} className="px-3 py-2 text-xs">
        {state.kind === 'submitting' ? tx('计算中…')
          : state.kind === 'error' ? <RuntimeMessage message={state.message} status="failed" />
            : <RuntimeMessage message={state.job.message} status={state.job.status} queuePosition={state.job.queue_position} />}
      </td>
    );
  };
  const headRow = (key: string, label: React.ReactNode, detail: string, m: Pick<HeadMeasurements, 'circumference_mm' | 'cephalic_index'> | null,
    distance: number | null, far: boolean, state: NearestRowState | undefined, mono = true, status = rowStatus(state)) => (
    <tr key={key} className="border-b border-border/65 last:border-0" data-nearest-head-row={key}
      data-distance={distance === null ? '' : String(distance)} data-far={String(far)} data-status={status}>
      <th scope="row" className="px-3 py-2 text-left font-normal">
        <span className={cn('text-[0.8125rem]', mono && 'font-mono')}>{label}</span>
        {detail && <span className="block text-[11px] text-muted-foreground">{detail}</span>}
      </th>
      <td className="px-3 py-2 font-mono tabular-nums">{centimetres(m?.circumference_mm)}</td>
      <td className="px-3 py-2 font-mono tabular-nums">{index(m?.cephalic_index)}</td>
      <td className="px-3 py-2 font-mono tabular-nums">
        {distance === null ? '—' : distance.toFixed(2)}
        {far && <span className="ml-1.5 rounded border border-warning/40 px-1 py-px text-[10px] font-medium text-warning">{tx('较远')}</span>}
      </td>
      {metricCells(state)}
    </tr>
  );

  return (
    <section className="space-y-3 border-t border-border pt-4" aria-labelledby="nearest-heads-heading" data-nearest-heads-panel>
      <div className="space-y-1">
        <h3 id="nearest-heads-heading" className="text-sm font-semibold">{tx('相近头模评分')}</h3>
        <p className="text-xs leading-5 text-muted-foreground">{tx(intro(NEAREST_COUNT, scales))}</p>
        <p className="text-xs leading-5 text-muted-foreground">{tx(DEFINITION)}</p>
        {photoMode && <p className="text-xs leading-5 text-muted-foreground" data-nearest-heads-photo-note>{tx(PHOTO_CI)}</p>}
      </div>
      {listing.phase === 'loading' ? (
        <output className="block text-sm text-muted-foreground">{tx(LOADING)}</output>
      ) : listing.phase === 'error' ? (
        <p role="alert" className="text-sm text-destructive">{tx(NEAREST_HEADS_UNREADABLE)}</p>
      ) : candidates === 0 ? (
        <p role="alert" className="text-sm text-warning">
          {tx(NO_HEADS)}
          <ModelDataInstallHint target="--examples" />
        </p>
      ) : (
        <div className="lab-table-frame">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead>
              <tr className="border-b border-border/75 bg-muted/55 text-xs font-semibold tracking-wide text-ink-soft">
                <th className="px-3 py-2">{tx('头模')}</th>
                <th className="px-3 py-2">{tx('头围')}</th>
                <th className="px-3 py-2">CI</th>
                <th className="px-3 py-2">{tx('距离')}</th>
                {NEAREST_METRICS.map((metric) => <th key={metric} className="px-3 py-2">{tx(metricLabels[metric])}</th>)}
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-border/65 bg-primary/[0.03]" data-nearest-head-row="subject">
                <th scope="row" className="px-3 py-2 text-left font-medium">{tx('受试者')}</th>
                <td className="px-3 py-2 font-mono tabular-nums">{centimetres(subject?.circumferenceMm)}</td>
                <td className="px-3 py-2 font-mono tabular-nums">{index(subject?.cephalicIndex)}</td>
                <td className="px-3 py-2 text-muted-foreground">—</td>
                {metricCells(undefined)}
              </tr>
              {heads.map(({ head, distance }) =>
                headRow(head.head_id, head.head_id, head.subject, head.measurements, distance, isFar(distance), run?.states[head.head_id]))}
              {completed.length >= 2 && (
                <tr className="border-b border-border/65 bg-muted/35" data-nearest-heads-range>
                  <th scope="row" className="px-3 py-2 text-left font-medium" colSpan={4}>{tx(rangeLabel(completed.length))}</th>
                  {NEAREST_METRICS.map((metric) => {
                    const range = scoreRange(completed.map((scores) => scores![metric]));
                    return (
                      <td key={metric} className="px-3 py-2 font-mono text-xs tabular-nums">
                        {range ? `${tx(reading(range.min, metric))} – ${tx(reading(range.max, metric))}` : tx(reading(null, metric))}
                      </td>
                    );
                  })}
                </tr>
              )}
              {headRow(ERNIE_ROW, tx('Ernie（设计头模，参照）'), reference ?? '', ernie, ernieDistance, false,
                reference ? run?.states[ERNIE_ROW] : undefined, false, reference ? undefined : 'unscored')}
            </tbody>
          </table>
        </div>
      )}
      {sameSubject.length > 0 && <p className="text-xs leading-5 text-muted-foreground">{tx(sameSubjectNote(sameSubject))}</p>}
      {ready && candidates > 0 && (
        <p className="text-xs leading-5 text-muted-foreground" data-nearest-heads-reference={reference ?? ''}>
          {tx(reference ? referenceNote(reference) : NO_REFERENCE)}
        </p>
      )}
      {anyFar && <p className="text-xs leading-5 text-warning" data-nearest-heads-far-note>{tx(farNote(FAR_DISTANCE))}</p>}
      {stale && (
        <output className="block rounded-lg border border-warning/30 bg-warning-surface px-3 py-2 text-xs text-warning" data-nearest-heads-stale>
          {tx(STALE)}
        </output>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" disabled={!canRun} onClick={onRun} data-nearest-heads-run>
          {tx(running ? '计算中…' : '在相近头模上评价')}
        </Button>
        <span className="text-xs leading-5 text-muted-foreground">
          {tx(conditions(spacing ?? run?.spacing ?? null))} {tx(WAIT)}
        </span>
      </div>
      {reasons.map((reason) => (
        <p key={reason} className="text-xs leading-5 text-warning">{tx(reason)}</p>
      ))}
    </section>
  );
}

/** The panel: reads the measurements once, and evaluates the layout on the nearest heads and Ernie on request. */
export function NearestHeadsPanel({ source, person, photoMode }: {
  source: NearestHeadsSource;
  person: PersonMeasurements | null;
  photoMode: boolean;
}) {
  const [listing, setListing] = useState<NearestListingState>({ phase: 'loading' });
  const [run, setRun] = useState<NearestRun | null>(null);
  const [busy, setBusy] = useState(false);
  const jobs = useRef<AbortController | null>(null);
  const runs = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    readHeadMeasurements(controller.signal)
      .then((value) => setListing({ phase: 'ready', listing: value }))
      .catch(() => { if (!controller.signal.aborted) setListing({ phase: 'error' }); });
    return () => controller.abort();
  }, []);
  // Leaving the page stops following; the service finishes the jobs and keeps their results.
  useEffect(() => () => jobs.current?.abort(), []);

  const ready = listing.phase === 'ready' ? listing.listing : null;
  const { design, spacing, problem } = source;
  const designKey = design && spacing !== null ? JSON.stringify(headEvaluationBody(design, null, spacing)) : null;
  const personKey = person ? JSON.stringify(person) : null;
  const stale = !!run && (run.personKey !== personKey || run.designKey !== designKey);
  const running = busy || (!!run && Object.values(run.states).some((state) =>
    state.kind === 'submitting' || (state.kind === 'job' && isTaskRunning(state.job))));
  const nearest = ready && person ? nearestHeads(person, ready) : [];
  const canRun = !!ready && nearest.length > 0 && !!person && !!design && spacing !== null && !problem && !running;

  async function evaluate() {
    if (!canRun || !ready || !person || !design || spacing === null || !designKey || !personKey) return;
    jobs.current?.abort();
    const controller = new AbortController();
    jobs.current = controller;
    const id = ++runs.current;
    // Every target names a head: the Ernie row is scored on Ernie's cross-head package, never without `head_id`.
    const reference = referenceHead(ready);
    const targets = runTargets(nearest, reference);
    const setState = (row: string, state: NearestRowState) =>
      setRun((current) => current?.id === id ? { ...current, states: { ...current.states, [row]: state } } : current);
    setRun({ id, personKey, designKey, person, spacing, heads: nearest, ernie: ready.ernie, reference: reference?.head_id ?? null,
      states: Object.fromEntries(targets.map(({ row }) => [row, { kind: 'submitting' }])) });
    setBusy(true);
    try {
      const token = await sessionToken(controller.signal);
      // One after another, so the service's queue runs the nearest head first and the Ernie row last.
      for (const { row, headId } of targets) {
        if (controller.signal.aborted) return;
        try {
          const data = await submitTask<{ job: DesignJob }>('design-evaluation', headEvaluationBody(design, headId, spacing),
            { token, signal: controller.signal, errorMessage: '计算未启动' });
          if (controller.signal.aborted) return;
          setState(row, { kind: 'job', job: data.job });
          if (isTaskRunning(data.job)) void followTask<DesignJob>({
            service: 'design-evaluation', initial: data.job, signal: controller.signal,
            onJob: (job) => setState(row, { kind: 'job', job }),
            onConnection: (state, failure) => { if (state === 'blocked') setState(row, { kind: 'error', message: failure?.message ?? '任务连接中断' }); },
          }).catch(() => { /* A lost connection is shown on its row; an abort leaves the page. */ });
        } catch (error) {
          if (controller.signal.aborted) return;
          setState(row, { kind: 'error', message: error instanceof Error && error.message ? error.message : '计算未启动' });
        }
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      const message = error instanceof ApiError || error instanceof Error ? error.message || '计算未启动' : '计算未启动';
      for (const { row } of targets) setState(row, { kind: 'error', message });
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <NearestHeadsView listing={listing} person={person} photoMode={photoMode} spacing={spacing} problem={problem}
      run={run} stale={stale} running={running} canRun={canRun} onRun={() => void evaluate()} />
  );
}
