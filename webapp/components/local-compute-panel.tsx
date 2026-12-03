'use client';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from "@/components/runtime-message";


/* oxlint-disable next/no-html-link-for-pages -- preserve the existing vinext-safe navigation */

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Cpu, LoaderCircle, Play, Square, CheckCircle2, AlertTriangle } from 'lucide-react';
import { refreshDataStatus } from '@/components/data-readiness-notice';
import { Button } from '@/components/ui/button';
import { ShowcaseComputeNotice } from '@/components/showcase-banner';
import { SHOWCASE } from '@/lib/showcase';
import { Switch } from '@/components/ui/switch';
import { ApiError, apiJson, followTask, submitTask, cancelTask, type TaskConnection, apiFetch } from '@/client/task-client';
import { MANUAL_COMPUTE_DEFAULT } from '@/lib/lab-workflow';
import { DEFAULT_TIME_LIMIT_SECONDS, TIME_LIMIT_EVENT, TIME_LIMIT_RANGE_SECONDS, TIME_LIMIT_STEP_SECONDS, TIME_LIMIT_STORAGE_KEY,
  currentAR, displayJob, jobDeadlineReached, jobRunning, matchingResult, parseTimeLimit, readTimeLimit, requestKey, requestSeedIndex,
  seedLabel, storeTimeLimit, submissionBody,
  type ComputeHealth, type ComputeJob, type ComputeRequest, type ComputeResult } from '@/lib/local-compute';

type Props = {
  request: ComputeRequest; arPercent: number; onResult: (result: ComputeResult | null) => void; onStatus?: (job: ComputeJob | null) => void; compact?: boolean;
  resultActions?: ReactNode;
  /** A refusal known before a run (plan 0005 slice 9: the capacity check), which disables a new computation; a saved result is still read. */
  blocked?: string | null;
};
const pct = (value: number | null | undefined) => value == null ? '指标无法计算' : `${(value * 100).toFixed(2)}%`;
/** What a new calculation does (batch 3): the search stops at a fixed amount of work; the time limit is a safety net. */
export const PANEL_LIMITS = '关闭自动计算仍会读取已有结果。新计算：每次1个任务 · 2线程；搜索在固定计算量处停止，时间上限只作保险，达到上限的结果不保存到结果库。';
export const TIME_LIMIT_LABEL = '时间上限（秒）';
export const TIME_LIMIT_HINT = '30–900秒，默认135秒；只保存在本浏览器。';
/** A result the run's time limit cut (batch 3): shown, but not saved to the result library. */
export const PANEL_DEADLINE = '已达到时间上限：显示的是截至此时的最佳布局，未保存到结果库；可提高时间上限后重新计算。';
/** A search the run's time limit cut before it built a layout (`no_layout`): nothing was saved, so nothing is reused. */
export const PANEL_DEADLINE_NO_LAYOUT = '已达到时间上限：截至此时未构造出完整布局，本次记录未保存到结果库；可提高时间上限后重新计算。';
/** A search without a layout that proved none exists on the candidate grid (0.3.0: `diagnostics.infeasibility_certified`). */
export const PANEL_PROVEN_NO_LAYOUT = '已穷举证明：当前候选网格上不存在满足该间距、半径和区域分离要求的布局。相同版本和参数会复用这条记录；可增大半径、减小间距或扩大允许位置范围后再计算。';

/**
 * This viewer's time limit (batch 3), kept in this browser (`readTimeLimit`, `storeTimeLimit`, every access in
 * try/catch) and read after mount, so the server render has the default; read again when another field of the page
 * (`TIME_LIMIT_EVENT`) or another tab (`storage`) stores one. `limit` is the last valid value, `text` what the field
 * shows, `change` takes a typed value and `settle` puts the field back to `limit`.
 */
export function useTimeLimit() {
  const [limit, setLimit] = useState(DEFAULT_TIME_LIMIT_SECONDS);
  const [text, setText] = useState(String(DEFAULT_TIME_LIMIT_SECONDS));
  useEffect(() => {
    const restore = () => {
      const stored = readTimeLimit();
      setLimit(stored);
      setText((current) => (parseTimeLimit(current) === stored ? current : String(stored)));
    };
    const timer = window.setTimeout(restore, 0);
    const sync = (event: Event) => {
      if (!(event instanceof StorageEvent) || event.key === null || event.key === TIME_LIMIT_STORAGE_KEY) restore();
    };
    window.addEventListener(TIME_LIMIT_EVENT, sync);
    window.addEventListener('storage', sync);
    return () => { window.clearTimeout(timer); window.removeEventListener(TIME_LIMIT_EVENT, sync); window.removeEventListener('storage', sync); };
  }, []);
  const change = useCallback((value: string) => {
    setText(value);
    const parsed = parseTimeLimit(value);
    if (parsed !== null) { setLimit(parsed); storeTimeLimit(parsed); }
  }, []);
  const settle = useCallback(() => setText(String(limit)), [limit]);
  const valid = parseTimeLimit(text) !== null;
  return { limit, text, valid, change, settle };
}

export type TimeLimitControl = Omit<ReturnType<typeof useTimeLimit>, 'valid'> & { valid?: boolean };

/** The time-limit field of a new calculation or sweep: 30 to 900 s in steps of 5, and what it means. */
export function TimeLimitField({ id, control, className = '' }: { id: string; control: TimeLimitControl; className?: string }) {
  const { tx } = useLanguage();
  const invalid = !(control.valid ?? parseTimeLimit(control.text) !== null);
  return <div className={className} data-time-limit-field>
    <label className="flex flex-wrap items-center gap-2 text-sm text-foreground" htmlFor={id}>
      {tx(TIME_LIMIT_LABEL)}
      <input id={id} type="number" inputMode="numeric" min={TIME_LIMIT_RANGE_SECONDS[0]} max={TIME_LIMIT_RANGE_SECONDS[1]}
        step={TIME_LIMIT_STEP_SECONDS} className="lab-input w-24 py-1 font-mono text-sm tabular-nums aria-invalid:border-danger" value={control.text}
        data-time-limit={control.limit} aria-invalid={invalid ? true : undefined}
        onChange={(event) => control.change(event.target.value)} onBlur={control.settle} />
    </label>
    <p className="mt-1 text-xs leading-5 text-ink-soft">{tx(TIME_LIMIT_HINT)}</p>
  </div>;
}
const mm = (value: number | null | undefined) => value == null ? '指标无法计算' : `${value.toFixed(2)} mm`;

export function LocalComputePanel({ request, arPercent, onResult, onStatus, compact = false, blocked = null, resultActions }: Props) {
  const { tx } = useLanguage();
  const [health, setHealth] = useState<ComputeHealth | null>(null);
  const [connection, setConnection] = useState<'checking' | 'ready' | 'unavailable'>('checking');
  const [taskConnection, setTaskConnection] = useState<TaskConnection>('connected');
  const [pollRevision, setPollRevision] = useState(0);
  const [job, setJob] = useState<ComputeJob | null>(null);
  const [storedJob, setStoredJob] = useState<ComputeJob | null>(null);
  const [automatic, setAutomatic] = useState(MANUAL_COMPUTE_DEFAULT);
  const [submitting, setSubmitting] = useState(false);
  const [errorState, setErrorState] = useState({ key: '', message: '' });
  const [retry, setRetry] = useState(0);
  const [lookup, setLookup] = useState({ key: '', state: 'checking' as 'checking' | 'hit' | 'miss' | 'error' });
  const timeLimitControl = useTimeLimit();
  const timeLimit = timeLimitControl.limit;
  const timeLimitValid = timeLimitControl.valid;
  const currentKey = requestKey(request);
  const latestKey = useRef(currentKey);
  useEffect(() => { latestKey.current = currentKey; }, [currentKey]);
  const mounted = useRef(true);
  const busy = jobRunning(job) && taskConnection !== 'blocked';
  const jobId = job?.id;
  const jobSnapshot = useRef(job);
  useEffect(() => { jobSnapshot.current = job; }, [job]);
  const error = errorState.key === currentKey ? errorState.message : '';
  const setError = useCallback((message: string) => setErrorState({ key: latestKey.current, message }), []);
  const shownJob = displayJob(job, storedJob, request);
  const result = matchingResult(shownJob, request);
  // Batch 3: the time limit cut this request's search, with a layout (shown, not saved) or without one (no_layout).
  const deadline = !!shownJob && requestKey(shownJob.request) === currentKey && jobDeadlineReached(shownJob);
  // 0.3.0: a search without a layout either ran out of budget or proved that none exists on the candidate grid.
  const proven = !deadline && shownJob?.result?.diagnostics?.infeasibility_certified === true;
  const unsupported = request.mode === 'preset' && !!health &&
    request.mask_codes?.some((code) => !health.supported_masks.includes(code));
  // The service refuses this submission too; a stored result of the same request is still read and shown.
  const refused = !!blocked && !result;

  const refreshConnection = useCallback(() => {
    return apiFetch('/api/local-compute/health', { cache: 'no-store' }).then(async (response) => {
      if (!response.ok) throw new Error('unavailable');
      const data = await response.json() as ComputeHealth;
      if (!mounted.current) return;
      setHealth(data); setConnection(data.available ? 'ready' : 'unavailable');
      setJob((previous) => data.active_job ?? previous);
      setTaskConnection('connected');
      setPollRevision(value => value + 1);
    }).catch(() => { if (mounted.current) { setHealth(null); setConnection('unavailable'); } });
  }, []);

  useEffect(() => { mounted.current = true; void refreshConnection(); return () => { mounted.current = false; }; }, [refreshConnection]);
  useEffect(() => { onResult(result); }, [result, onResult]);
  useEffect(() => { onStatus?.(shownJob && requestKey(shownJob.request) === currentKey ? shownJob : null); }, [shownJob, currentKey, onStatus]);

  // Always read existing data, even when automatic computation is disabled or another job runs.
  // This endpoint never spawns Python. A miss alone cannot schedule work.
  useEffect(() => {
    if (!health || connection !== 'ready' || unsupported) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const data = await apiJson<{ hit: boolean; job?: ComputeJob }>('/api/local-compute/lookup', {
          method: 'POST', signal: controller.signal, token: health.token,
          headers: { 'Content-Type': 'application/json' }, body: currentKey,
          errorMessage: '无法读取已有记录',
        });
        if (controller.signal.aborted) return;
        if (data.hit && data.job) setStoredJob(data.job);
        setLookup({ key: currentKey, state: data.hit ? 'hit' : 'miss' });
      } catch (reason) {
        if (!controller.signal.aborted) {
          setLookup({ key: currentKey, state: 'error' });
          setError(reason instanceof Error ? reason.message : '无法读取已有记录');
        }
      }
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [currentKey, health, connection, unsupported, setError]);

  useEffect(() => {
    const initial = jobSnapshot.current;
    if (!initial || !jobRunning(initial) || !jobId) return;
    const controller = new AbortController();
    void followTask({
      service: 'local-compute', initial, signal: controller.signal,
      onJob(value) { setJob(current => current?.id === jobId ? value : current); },
      onConnection(state, failure) {
        setTaskConnection(state);
        setError(failure?.message ?? '');
        if (state === 'blocked') setConnection('unavailable');
      },
    }).catch(() => { /* The server status remains the last confirmed status. */ });
    return () => controller.abort();
  }, [jobId, job?.status, pollRevision, setError]);

  const submit = useCallback(async () => {
    if (!health || connection !== 'ready' || submitting || busy || unsupported || refused || !timeLimitValid) return;
    // The request as the service keys it, and the viewer's time limit (batch 3) when it is not the default.
    const body = submissionBody(request, timeLimit);
    setSubmitting(true); setError('');
    try {
      const data = await submitTask<{ job?: ComputeJob }>('local-compute', body, {
        errorMessage: '计算服务忙，请稍后再试',
      });
      if (!mounted.current) return;
      if (!data.job) throw new Error('计算服务忙，请稍后再试');
      setTaskConnection('connected');
      // Track even an old in-flight submission; matchingResult prevents stale scores/coordinates.
      setJob(data.job);
    } catch (reason) {
      if (!mounted.current) return;
      if (reason instanceof ApiError && reason.status === 409 && reason.data?.active_job) {
        setTaskConnection('connected'); setJob(reason.data.active_job as ComputeJob); return;
      }
      setError(reason instanceof Error ? reason.message : '无法启动计算');
    }
    finally { if (mounted.current) setSubmitting(false); }
  }, [health, connection, submitting, busy, unsupported, refused, timeLimitValid, request, timeLimit, setError]);

  // Debounce edits. If an older job is running, finish it first, then compute only the latest configuration.
  // AR is absent from the request/cache identity and never starts Python again.
  const attempted = useRef('');
  useEffect(() => {
    if (!automatic || connection !== 'ready' || unsupported || refused || !timeLimitValid || busy || submitting || lookup.key !== currentKey || lookup.state !== 'miss') return;
    const attempt = `${currentKey}:${retry}`;
    if (attempted.current === attempt || (job && requestKey(job.request) === currentKey && ['completed', 'no_layout'].includes(job.status))) return;
    const timer = setTimeout(() => {
      if (latestKey.current !== currentKey) return;
      attempted.current = attempt;
      void submit();
    }, 1000);
    return () => clearTimeout(timer);
  }, [automatic, connection, unsupported, refused, timeLimitValid, busy, submitting, currentKey, retry, job, submit, lookup]);

  const cancel = async () => {
    if (!health || !job) return;
    setAutomatic(false);
    try {
      const id = job.id;
      const data = await cancelTask<{ job: ComputeJob }>('local-compute', id, { errorMessage: '无法停止任务' });
      if (mounted.current) setJob(current => current?.id === id ? data.job : current);
    } catch (reason) { setError(reason instanceof Error ? reason.message : '无法停止任务'); }
  };
  const pass = currentAR(result?.metrics?.conditional_global, arPercent);
  const thisJob = shownJob && requestKey(shownJob.request) === currentKey;
  const targetChannels = request.electrode_count ?? 64;
  const computeOptions = <details className="mt-3 rounded-lg border border-border/65 bg-muted/35 px-3 py-2 text-xs">
    <summary className="cursor-pointer font-medium text-ink-soft select-none">{tx('修改条件后自动计算（默认关闭）')}</summary>
    <label className="mt-2.5 flex cursor-pointer items-center gap-2 text-sm text-foreground" htmlFor="automatic-local-compute">
      <Switch id="automatic-local-compute" checked={automatic} onCheckedChange={setAutomatic} />
      {tx('无已有结果时自动启动计算')}
    </label>
    <TimeLimitField id="local-compute-time-limit" control={timeLimitControl} className="mt-2.5" />
    {compact && <p className="mt-2 text-xs leading-5 text-ink-soft">{tx(`先查相同配置的已有记录；没有结果时才搜索${targetChannels}导最佳点位并保存。复用预计算的电位传递矩阵，直接计算各项指标。`)}</p>}
    {compact && <p className="mt-1.5 text-xs leading-5 text-ink-soft">{tx(PANEL_LIMITS)}</p>}
  </details>;

  return (
    <div
      className={compact ? undefined : 'rounded-2xl border border-primary/20 bg-gradient-to-b from-card via-card to-muted/40 p-4.5 shadow-[0_2px_10px_-4px_rgba(15,46,58,0.08),inset_0_1px_0_rgba(255,255,255,0.85)]'}
      aria-label={tx('本地仿真计算')}
    >
      {!compact && <div className="flex items-center gap-2.5 font-semibold text-foreground">
        <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-brand text-brand-foreground shadow-xs">
          <Cpu className="size-3.5" />
        </span>
        <span>{tx('生成布局并评估（优先复用结果）')}</span>
      </div>}
      {!compact && <p className="mt-2 text-sm leading-6 text-ink-soft">
        {tx(`先查相同配置的已有记录；没有结果时才搜索${targetChannels}导最佳点位并保存。复用预计算的电位传递矩阵，直接计算各项指标。`)}</p>}
      {request.min_spacing_mm && <p className="mt-1.5 text-xs leading-5 text-ink-soft" data-search-spacing={request.min_spacing_mm}>{tx(`本次搜索的最小电极间距为${request.min_spacing_mm} mm。`)}</p>}
      {/* A search at another seed index says so (plan 0005 slice 12); seed 0 shows nothing, as before. */}
      {requestSeedIndex(request) !== 0 && <p className="mt-1.5 text-xs leading-5 text-ink-soft" data-search-seed={requestSeedIndex(request)}>{tx(seedLabel(requestSeedIndex(request)))}</p>}
      {tx(connection === 'checking' ? <p className="mt-3 text-sm text-ink-soft">{tx("正在连接计算服务…")}</p> : connection === 'unavailable' && SHOWCASE ? <ShowcaseComputeNotice className="mt-3" /> : connection === 'unavailable' && health?.maintenance ? (
        <div className="mt-3 space-y-2 rounded-xl border border-warning/30 bg-warning-surface/70 p-3 text-sm leading-6 text-warning">
          <p>{tx("当前服务以只读缓存模式（--cache-only）启动，已有结果仍可查看；如需提交新计算，请去掉 --cache-only 重新启动。")}</p>
          <Button size="sm" variant="outline" onClick={() => { attempted.current = ''; setConnection('checking'); void refreshConnection(); }}>{tx("重新连接")}</Button>
        </div>
      ) : connection === 'unavailable' && health && !health.available ? (
        <div className="mt-3 space-y-2.5 rounded-xl border border-warning/30 bg-warning-surface/70 p-3 text-sm leading-6 text-foreground">
          <p className="text-warning">{tx("尚未安装基础模型数据（base）；已有结果仍可查看。请在终端运行以下命令安装模型数据，完成后点击“重新检查数据”：")}</p>
          <p><code className="rounded border border-border bg-card px-2 py-1 font-mono text-xs font-medium text-foreground select-all">eeglayoutlab data install</code></p>
          <Button size="sm" variant="outline" onClick={() => { refreshDataStatus(); attempted.current = ''; setConnection('checking'); void refreshConnection(); }}>{tx("重新检查数据")}</Button>
        </div>
      ) : connection === 'unavailable' ? (
        <div className="mt-3 space-y-2 rounded-xl border border-warning/30 bg-warning-surface/70 p-3 text-sm leading-6 text-warning">
          <p>{tx("计算服务暂不可用，请稍后重试；已有结果仍可查看。")}</p>
          <Button size="sm" variant="outline" onClick={() => { attempted.current = ''; setConnection('checking'); void refreshConnection(); }}>{tx("重新连接")}</Button>
        </div>
      ) : (
        <>
          {!compact && computeOptions}
          {!compact && <p className="mt-2 text-xs leading-5 text-ink-soft">{tx(PANEL_LIMITS)}</p>}
          {tx(unsupported && <p className="mt-3 rounded-lg border border-warning/30 bg-warning-surface/70 px-3 py-2 text-sm leading-6 text-warning">{tx("该位置范围暂不可计算。请选择全头候选区、少毛发候选区或当前支持的部位组合。")}</p>)}
          <div className={compact ? 'flex flex-wrap gap-2' : 'mt-3 flex flex-wrap gap-2'}>
            <Button size={compact ? 'default' : 'sm'} variant={resultActions ? 'outline' : 'default'} className={compact ? undefined : 'flex-1'} disabled={busy || submitting || !!unsupported || refused || !timeLimitValid}
              onClick={() => { if (!timeLimitValid) return; attempted.current = `${currentKey}:${retry + 1}`; setRetry((value) => value + 1); void submit(); }}>
              {tx(submitting || busy ? <LoaderCircle className="size-4 animate-spin" /> : <Play className="size-4" />)}
              {tx(result && !deadline ? '读取已保存结果' : shownJob?.status === 'no_layout' && !deadline && requestKey(shownJob.request) === currentKey ? '读取本次搜索记录' : '开始布局计算')}
            </Button>
            {tx(busy && <Button size="sm" variant="outline" onClick={() => void cancel()}><Square className="size-4" />{tx("停止")}</Button>)}
          </div>
        </>
      ))}
      {tx(busy && job && <div className="mt-3 rounded-xl border border-primary/20 bg-primary/[0.04] p-3 text-sm leading-6" aria-live="polite">
          <p>{requestKey(job.request) === currentKey ? <RuntimeMessage message={job.message} status={job.status} queuePosition={job.queue_position} /> : tx(result ? '另一配置仍在计算；当前配置直接显示已有缓存。' : automatic ? '上一配置正在计算；当前没有匹配缓存，完成后处理最新参数。' : '上一配置正在计算；当前方案尚未提交，完成后可手动计算。')}</p>
          <progress aria-label={tx("仿真任务进度")} max={1} value={job.progress} className="mt-2 h-2 w-full accent-primary" />
        </div>)}
      <output className="mt-2.5 block text-xs leading-5" aria-live="polite">
        {tx(result?.metrics && compact ? <p className={deadline ? 'font-medium text-warning' : 'font-medium text-primary'} data-deadline-reached={deadline || undefined}>{tx(deadline ? PANEL_DEADLINE : shownJob?.cached ? '已有结果已读取，未重新计算。' : '计算完成，结果已自动保存。')}</p> : result?.metrics ? <>
          {deadline ? <p className="flex items-start gap-2 text-sm font-semibold text-warning" data-deadline-reached><AlertTriangle className="mt-0.5 size-4 shrink-0" />{tx(PANEL_DEADLINE)}</p>
            : <p className="flex items-center gap-2 text-sm font-semibold text-primary"><CheckCircle2 className="size-4" />{tx(shownJob?.cached ? '已读取已有结果 · 未重新计算' : '新计算完成 · 已保存到结果库')}</p>}
          <dl className="mt-3 divide-y divide-border/60 rounded-xl border border-border/70 bg-card/85 px-3 py-1 text-sm text-foreground">
            {tx([
              ['信号重建保留率', pct(result.metrics.field_relative)],
              ['幅度保留率（最差10%）', pct(result.metrics.sensitivity_tail)],
              ['相对定位评分', pct(result.metrics.localization_relative)],
              ['三项最低相对评分 G', pct(result.metrics.conditional_global)],
              ['定位中位误差', mm(result.metrics.median_mm)],
              ['全头64导中位误差', mm(result.metrics.reference_median_mm)],
            ].map(([label, value]) => <div key={label} className="flex justify-between gap-2 py-1.5"><dt className="text-ink-soft">{tx(label)}</dt><dd className="font-mono font-semibold tabular-nums">{tx(value)}</dd></div>))}
          </dl>
          <p className="mt-3 text-sm font-semibold">{tx("场景参考线 τ = ")}{tx(arPercent)}%：{tx(pass === null ? '指标未定义，无法对照' : pass ? '综合下界 G 高于场景参考线' : '综合下界 G 低于场景参考线（全头64导仅作100%刻度）')}</p>
          {tx(result.geometry && <p className="mt-2 text-xs leading-5 text-ink-soft">
            {tx("实际")}{tx(result.geometry.union_connected_component_count)}{tx("个分离区域 · 半径")}{tx((result.geometry.common_graph_radius_mm / 10).toFixed(2))} {tx(" cm · 总面积")}{tx(result.geometry.union_area_cm2.toFixed(2))} {tx(" cm²。设定值为半径上限，实际半径由区域分离约束共同确定。")}</p>)}
        </> : thisJob && shownJob?.status === 'no_layout' ? <div className="rounded-xl border border-warning/30 bg-warning-surface/70 p-3 text-sm text-warning" data-deadline-reached={deadline || undefined}>
          <p>{tx(shownJob.cached ? '已读取搜索记录：' : '')}{tx(`本次搜索未找到完整${targetChannels}导布局，尚无性能指标。参考线 τ 仅用于效用对照，布局构造由间距、半径和区域分离要求决定。`)}</p>
          <p className={deadline ? 'mt-2 font-semibold' : 'mt-2'}>{tx(deadline ? PANEL_DEADLINE_NO_LAYOUT : proven ? PANEL_PROVEN_NO_LAYOUT : "相同版本和参数会复用这条记录。可增大半径或扩大允许位置范围后启动新搜索；该配置的整体几何可行性仍待判定。")}</p>
        </div>
          : thisJob && shownJob && ['failed', 'timeout', 'cancelled'].includes(shownJob.status) ? <p className="text-sm text-warning"><RuntimeMessage message={shownJob.message} status={shownJob.status} /></p>
          : busy ? null
          : connection === 'ready' && !unsupported ? <p className="text-ink-soft">{tx(lookup.key !== currentKey || lookup.state === 'checking' ? '正在查找匹配的已有结果…' : lookup.state === 'error' ? '已有记录读取失败；未自动启动计算。' : refused ? '没有匹配记录；此请求超出区域容量，不会启动计算。' : automatic ? '没有匹配记录，等待参数稳定后计算…' : '没有匹配记录。点击按钮可计算并保存。')}</p> : null)}
      </output>
      {tx(error && <p role="alert" className="mt-3 rounded-lg border border-danger/30 bg-danger-surface/70 px-3 py-2 text-sm leading-6 text-danger"><AlertTriangle className="mr-1 inline size-4" /><RuntimeMessage message={error} /></p>)}
      {resultActions}
      {compact && connection === 'ready' && computeOptions}
      {tx(!compact && <><p className="mt-3 border-t border-border/70 pt-3 text-xs leading-5 text-ink-soft">
        {tx("单Ernie头模 · 标准64导名义SNR＝20 dB · 有限网格搜索。位置范围采用模型坐标近似；独立头模验证另列阶段。")}</p>
      <div className="mt-2.5 flex flex-wrap gap-2">
        <a href="/method#local-compute" className="lab-link-pill">{tx("按需计算的方法与限制")}</a>
        <a href="/library" className="lab-link-pill">{tx("打开计算记录")}</a>
      </div></>)}
    </div>
  );
}
