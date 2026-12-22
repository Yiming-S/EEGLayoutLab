'use client';
/**
 * Personal heads from MRI on /robustness (plan 0005 slice 14, decision U1): the build requirements of this Mac, the
 * workspace's personal heads with their scans, builds and packages, and an evaluation of the study draft's layout on a
 * ready head beside Ernie's cross-head package. `PersonalHeadsView` renders from its props alone;
 * `PersonalHeadsSection` reads the list, polls it while a build runs, and performs the writes.
 *
 * The label is the user's own text: shown as given, never translated, and never sent with an evaluation (L1).
 */
import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, X } from 'lucide-react';
import { readHeadMeasurements, HEAD_MEASUREMENTS_UNREADABLE } from '@/client/head-measurements';
import {
  PERSONAL_HEADS_UNREADABLE, PERSONAL_HEAD_UNREADABLE, PERSONAL_HEAD_WRITE_FAILED, buildPersonalHead, cancelPersonalHead, createPersonalHead, deletePersonalHead, listPersonalHeads,
  readPersonalHead, removeT2, renamePersonalHead, resumePersonalHead, uploadScan,
} from '@/client/personal-heads';
import { followTask, isTaskRunning, sessionToken, submitTask } from '@/client/task-client';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { Button } from '@/components/ui/button';
import { useConfirmDialog } from '@/components/ui/confirm-dialog';
import { FilePicker } from '@/components/ui/file-picker';
import { metricLabels, reading } from '@/features/robustness/robustness-summary-visuals';
import type { DesignJob, ElectrodeDesign } from '@/lib/design-decision';
import { NEAREST_METRICS, headEvaluationBody, referenceHead, type HeadMeasurementListing } from '@/lib/nearest-heads';
import {
  PERSONAL_HEAD_LABEL_LIMIT, PERSONAL_HEAD_POLL_MS, SCAN_ROLES, buildRefusal, elapsedText, failureKey, formatBytes, isBuilding, pollInterval,
  progressPercent, readyHeadEntries, requirementRows, resumeRefusal, scanSummary, stageLabel, statusLabel, stepLabel, validLabel,
  type PersonalHeadsListing, type PersonalHeadView, type ScanRole,
} from '@/lib/personal-heads';
import type { SpacingMm } from '@/lib/spacing';
import { cn } from '@/lib/utils';
import { PersonalLayoutPresetCheck } from './personal-layout-preset-check';

export const PERSONAL_HEADS_HEADING = '个人头模（MRI）';
export const PERSONAL_HEADS_INTRO =
  '用本机上的 T1 加权 MRI（T2 可选）构建受试者自己的头模，再用于单次评价和跨头模研究。构建在本机运行，通常约需45分钟，需要至少48 GiB可用内存和6 GiB磁盘剩余空间（建成的头模约占2 GiB）。';
export const PERSONAL_HEADS_PRIVACY =
  '影像和头模只保存在本工作区的 heads 文件夹中，不会离开本机；结果库中的评价记录只含得分和头模编号，不含名称或影像。';
export const REQUIREMENTS_HEADING = '构建条件';
export const MEMORY_NOTE = '可用内存按“活动监视器”的口径计算：总内存减去 App 内存、联动内存和被压缩内存。';
export const CHECK_AGAIN = '重新检查';
export const LABEL_FIELD = '名称（仅保存在本工作区）';
export const CREATE = '新建个人头模';
export const SCAN_ROW_LABELS: Record<ScanRole, string> = { t1: 'T1 加权影像（必需）', t2: 'T2 加权影像（可选）' };
export const CHOOSE_FILE = '选择 NIfTI 文件';
export const REPLACE_FILE = '更换';
export const REMOVE_T2 = '移除 T2';
export const FILE_RULES = '单个 .nii 或 .nii.gz 文件，不超过 1 GiB；体素0.3–2.0 mm，覆盖整个头部。';
export const BUILD = '开始构建';
export const CANCEL_BUILD = '取消构建';
export const RESUME_BUILD = '继续构建';
export const DELETE_TITLE = '删除个人头模';
export const DELETE_MESSAGE =
  '删除该个人头模及其全部文件（影像副本、charm 输出、头模包和头皮节点表）？此操作无法撤销；您的原始影像文件不受影响，结果库中的评价记录会保留。';
export const elapsedNote = (elapsed: string) => `已用 ${elapsed} · 通常共需约45分钟`;
export const failedStageNote = (stage: string) => `失败阶段：${stage}`;
export const LOG_TAIL = '日志末尾（英文）';
export const FILES_KEPT = '文件已保留，可以继续构建。';
export const readySummary = (vertices: number | null, fallback: number | null, spacing: number | null) =>
  `可放置头皮顶点 ${vertices ?? '—'} 个 · 源点最大回退 ${fallback === null ? '—' : fallback.toFixed(2)} mm · 参考布局最小间距 ${spacing === null ? '—' : spacing.toFixed(2)} mm`;
export const diskUse = (size: string) => `占用磁盘 ${size}`;
export const FORCEQFORM_NOTE = '影像的 qform 与 sform 仅有舍入差异，构建时使用了 --forceqform。';
export const EVALUATE = '在此头模上评价当前布局';
export const NO_DESIGN = '请先在上方准备研究布局。';
export const EMPTY = '还没有个人头模。';
export const UPLOADING = '正在上传…';
export const LOADING = '正在读取个人头模…';
export const NOT_UPLOADED = '尚未上传';
export const BUSY = '正在提交个人头模操作…';
export const PROGRESS_LABEL = '构建进度';
export const UNREADABLE_RECORD = '个人头模记录未通过完整性检查';
export const STALE = '研究布局已改变：表中评分对应上次评价时的布局。';
export const ERNIE_ROW_LABEL = 'Ernie（设计头模，参照）';
export const referenceNote = (headId: string) =>
  `Ernie一行在${headId}上评分（按跨头协议打包的Ernie），与个人头模的源采样相同，评分可直接比较。`;
export const NO_REFERENCE = '没有跨头协议的Ernie头模（如ernie_xh），Ernie一行不评分。';
/** The conditions of the evaluation: the nearest-heads panel's (slice 13), at the study draft's spacing. */
export const conditionsNote = (spacing: SpacingMm) => `评价条件：独立噪声、默认电导率、种子42、扰动半径6 mm、最小间距${spacing} mm。`;

export type EvaluationRowState =
  | { kind: 'submitting' }
  | { kind: 'job'; job: DesignJob }
  | { kind: 'error'; message: string }
  | { kind: 'unscored' };
/** The last evaluation of the layout on a head: the layout's key, its spacing, Ernie's reference head and each row. */
export type HeadEvaluation = {
  run: number;
  designKey: string;
  spacing: SpacingMm;
  /** The head the Ernie row is scored on (ernie_xh), null when there is none, undefined while it is looked up. */
  reference: string | null | undefined;
  rows: { head: EvaluationRowState; ernie: EvaluationRowState };
};
/** A log tail read on request, for the build end `failure` (`failureKey`) it was read for. */
export type LogState = { loading: boolean; tail: string | null; error: string; failure: string };

export type PersonalHeadsViewProps = {
  listing: PersonalHeadsListing | null;
  listError: string;
  /** A write is in flight: every write button waits. */
  busy: boolean;
  error: string;
  uploading: { id: string; role: ScanRole } | null;
  logs: Record<string, LogState>;
  evaluations: Record<string, HeadEvaluation>;
  /** The study draft's layout as an evaluation key, null without a valid layout. */
  designKey: string | null;
  spacing: SpacingMm;
  now: number;
  newLabel: string;
  onNewLabel?: (value: string) => void;
  onCreate?: () => void;
  onRecheck?: () => void;
  onRename?: (id: string, label: string) => void;
  onUpload?: (id: string, role: ScanRole, file: File) => void;
  onRemoveT2?: (id: string) => void;
  onBuild?: (id: string) => void;
  onCancel?: (id: string) => void;
  onResume?: (id: string) => void;
  onDelete?: (id: string) => void;
  onReadLog?: (id: string, failure: string) => void;
  onEvaluate?: (id: string) => void;
};

const evaluationRunning = (evaluation: HeadEvaluation | undefined) => !!evaluation && Object.values(evaluation.rows).some((state) =>
  state.kind === 'submitting' || (state.kind === 'job' && isTaskRunning(state.job)));
const statusTone = (status: PersonalHeadView['status']) =>
  status === 'ready' ? 'bg-primary/12 text-primary ring-primary/22'
    : status === 'failed' || status === 'unreadable' ? 'bg-destructive/10 text-destructive ring-destructive/20'
      : 'bg-muted text-ink-soft ring-border';

/** The section as markup: requirements, the creation form and every head of the workspace. */
export function PersonalHeadsView(props: PersonalHeadsViewProps) {
  const { tx } = useLanguage();
  const { listing, listError, busy, error, newLabel, onNewLabel, onCreate, onRecheck } = props;
  const rows = listing ? requirementRows(listing.requirements, tx) : [];
  const label = validLabel(newLabel);
  return (
    <section className="lab-panel space-y-4" aria-labelledby="personal-heads-heading" data-personal-heads>
      <div className="max-w-4xl space-y-1.5">
        <h2 id="personal-heads-heading" className="text-lg font-semibold">{tx(PERSONAL_HEADS_HEADING)}</h2>
        <p className="text-sm leading-6 text-muted-foreground">{tx(PERSONAL_HEADS_INTRO)}</p>
        <p className="text-xs leading-5 text-muted-foreground" data-personal-heads-privacy>{tx(PERSONAL_HEADS_PRIVACY)}</p>
      </div>
      <div className="rounded-xl border border-border/75 bg-muted/25 p-3.5" data-personal-heads-requirements>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">{tx(REQUIREMENTS_HEADING)}</h3>
          <Button type="button" size="sm" variant="outline" onClick={onRecheck} data-personal-heads-recheck>{tx(CHECK_AGAIN)}</Button>
        </div>
        {listing ? (
          <ul className="mt-2.5 grid grid-cols-1 gap-1.5 text-sm wrap-anywhere sm:grid-cols-2">
            {rows.map((row) => (
              <li key={row.id} className="flex items-start gap-2" data-requirement={row.id} data-ok={String(row.ok)}>
                {row.ok ? <Check aria-hidden className="mt-0.5 size-4 shrink-0 text-primary" /> : <X aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />}
                <span className="min-w-0">
                  <span className={cn(!row.ok && 'font-medium')}>{row.label}</span>
                  {row.message && <span className="block text-xs leading-5 text-warning">{row.message}</span>}
                </span>
              </li>
            ))}
          </ul>
        ) : !listError && <output className="mt-2 block text-sm text-muted-foreground">{tx(LOADING)}</output>}
        <p className="mt-2 text-xs leading-5 text-muted-foreground">{tx(MEMORY_NOTE)}</p>
      </div>
      {listError && <p role="alert" className="text-sm text-danger" data-personal-heads-list-error><RuntimeMessage message={listError} /></p>}
      <PersonalLayoutPresetCheck heads={listing?.heads ?? []} />
      <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); if (label) onCreate?.(); }}>
        <label className="lab-label min-w-64 flex-1 sm:max-w-sm">
          {tx(LABEL_FIELD)}
          <input className="lab-input" maxLength={PERSONAL_HEAD_LABEL_LIMIT} value={newLabel} onChange={(event) => onNewLabel?.(event.target.value)} />
        </label>
        <Button type="submit" size="sm" disabled={busy || !label || !listing} data-personal-heads-create>{tx(CREATE)}</Button>
      </form>
      {error && <p role="alert" className="text-sm text-danger" data-personal-heads-error><RuntimeMessage message={error} /></p>}
      {busy && <output aria-live="polite" className="block text-sm text-primary">{tx(BUSY)}</output>}
      {listing && (listing.heads.length === 0
        ? <p className="text-sm text-muted-foreground" data-personal-heads-empty>{tx(EMPTY)}</p>
        : <div className="space-y-3">{listing.heads.map((head) => <PersonalHeadCard key={head.id} head={head} {...props} listing={listing} />)}</div>)}
    </section>
  );
}

function PersonalHeadCard({ head, listing, busy, uploading, logs, evaluations, designKey, spacing, now, onRename, onUpload, onRemoveT2, onBuild,
  onCancel, onResume, onDelete, onReadLog, onEvaluate }: PersonalHeadsViewProps & { head: PersonalHeadView; listing: PersonalHeadsListing }) {
  const { tx, date } = useLanguage();
  const [renaming, setRenaming] = useState<string | null>(null);
  const building = isBuilding(head.status);
  const renamed = renaming === null ? null : validLabel(renaming);
  return (
    <article className="rounded-xl border border-border/75 p-3.5" data-personal-head={head.id} data-status={head.status}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          {renaming === null ? (
            <h3 className="font-semibold break-words" data-personal-head-label>{head.label || head.id}</h3>
          ) : (
            <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              if (renamed) { onRename?.(head.id, renamed); setRenaming(null); }
            }}>
              <label className="lab-label">
                {tx(LABEL_FIELD)}
                <input className="lab-input" maxLength={PERSONAL_HEAD_LABEL_LIMIT} value={renaming} onChange={(event) => setRenaming(event.target.value)} />
              </label>
              <Button type="submit" size="sm" disabled={busy || !renamed}>{tx('保存名称')}</Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setRenaming(null)}>{tx('取消')}</Button>
            </form>
          )}
          <p className="mt-0.5 font-mono text-xs text-muted-foreground">
            {head.id}{head.created_at && <> · {date(head.created_at, true)}</>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <output className={cn('rounded-full px-3 py-1 text-xs font-semibold ring-1 ring-inset', statusTone(head.status))} data-personal-head-status>
            {tx(statusLabel(head.status))}
          </output>
          {head.status !== 'unreadable' && renaming === null && (
            <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => setRenaming(head.label)}>{tx('重命名')}</Button>
          )}
          <Button type="button" size="sm" variant="destructive" disabled={busy || building} onClick={() => onDelete?.(head.id)} data-personal-head-delete>
            {tx('删除')}
          </Button>
        </div>
      </div>
      {head.status === 'unreadable' && <p className="mt-2 text-sm text-warning">{tx(UNREADABLE_RECORD)}</p>}
      {head.status === 'draft' && (
        <DraftBody head={head} listing={listing} busy={busy} uploading={uploading} onUpload={onUpload} onRemoveT2={onRemoveT2} onBuild={onBuild} />
      )}
      {building && <RunningBody head={head} busy={busy} now={now} onCancel={onCancel} />}
      {(head.status === 'failed' || head.status === 'cancelled') && (
        <FailedBody head={head} listing={listing} busy={busy} log={logs[head.id]} onResume={onResume} onReadLog={onReadLog} />
      )}
      {head.status === 'ready' && (
        <ReadyBody head={head} busy={busy} evaluation={evaluations[head.id]} designKey={designKey} spacing={spacing} onEvaluate={onEvaluate} />
      )}
    </article>
  );
}

function ScanRows({ head, editable, busy, uploading, onUpload, onRemoveT2 }: {
  head: PersonalHeadView; editable: boolean; busy: boolean; uploading: PersonalHeadsViewProps['uploading'];
  onUpload?: PersonalHeadsViewProps['onUpload']; onRemoveT2?: PersonalHeadsViewProps['onRemoveT2'];
}) {
  const { tx } = useLanguage();
  return (
    <dl className="grid gap-3 md:grid-cols-2">
      {SCAN_ROLES.map((role) => {
        const scan = head.scans[role], loading = uploading?.id === head.id && uploading.role === role;
        return (
          <div key={role} className="lab-subpanel py-2.5" data-personal-head-scan={role}>
            <dt className="text-xs font-medium text-muted-foreground">{tx(SCAN_ROW_LABELS[role])}</dt>
            <dd className="mt-1 text-sm">
              {scan ? (
                <>
                  <span className="block break-all font-medium" data-scan-name>{scan.name}</span>
                  <span className="block font-mono text-xs text-muted-foreground tabular-nums" data-scan-header>{scanSummary(scan)}</span>
                  <span className="block font-mono text-[11px] text-muted-foreground" title={scan.sha256}>sha256 {scan.sha256.slice(0, 12)}…</span>
                </>
              ) : <span className="text-muted-foreground">{tx(NOT_UPLOADED)}</span>}
              {editable && (
                <span className="mt-1.5 flex flex-wrap items-center gap-2">
                  <label className="min-w-0">
                    <span className="sr-only">{tx(SCAN_ROW_LABELS[role])}</span>
                    {/* No picked name: the row shows the stored scan, and a refused file was never stored. */}
                    <FilePicker accept=".nii,.nii.gz" disabled={busy} buttonLabel={scan ? REPLACE_FILE : CHOOSE_FILE} className="mt-0" showName={false}
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        event.target.value = '';
                        if (file) onUpload?.(head.id, role, file);
                      }} />
                  </label>
                  {role === 't2' && scan && (
                    <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => onRemoveT2?.(head.id)}>{tx(REMOVE_T2)}</Button>
                  )}
                  {loading && <output aria-live="polite" className="text-xs text-primary">{tx(UPLOADING)}</output>}
                </span>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function DraftBody({ head, listing, busy, uploading, onUpload, onRemoveT2, onBuild }: {
  head: PersonalHeadView; listing: PersonalHeadsListing; busy: boolean; uploading: PersonalHeadsViewProps['uploading'];
  onUpload?: PersonalHeadsViewProps['onUpload']; onRemoveT2?: PersonalHeadsViewProps['onRemoveT2']; onBuild?: PersonalHeadsViewProps['onBuild'];
}) {
  const { tx } = useLanguage();
  const refusal = buildRefusal(head, listing);
  return (
    <div className="mt-3 space-y-3">
      <ScanRows head={head} editable busy={busy} uploading={uploading} onUpload={onUpload} onRemoveT2={onRemoveT2} />
      <p className="text-xs leading-5 text-muted-foreground">{tx(FILE_RULES)}</p>
      {head.error && (
        <p role="alert" className="text-sm text-danger" data-personal-head-error>
          <RuntimeMessage message={head.error.message} />
          {head.error.detail && <span className="mt-1 block font-mono text-xs text-muted-foreground" lang="en">{head.error.detail}</span>}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" disabled={busy || refusal !== null} onClick={() => onBuild?.(head.id)} data-personal-head-build>{tx(BUILD)}</Button>
        {refusal && <span className="text-xs leading-5 text-warning" data-personal-head-refusal><RuntimeMessage message={refusal} /></span>}
      </div>
    </div>
  );
}

function RunningBody({ head, busy, now, onCancel }: { head: PersonalHeadView; busy: boolean; now: number; onCancel?: (id: string) => void }) {
  const { tx } = useLanguage();
  const percent = progressPercent(head) ?? 0, stage = stageLabel(head.build?.stage), step = stepLabel(head.build);
  return (
    <div className="mt-3 space-y-2.5" data-personal-head-progress={percent}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span>
          {stage ? tx(stage) : tx(statusLabel(head.status))}
          {step && <span className="text-muted-foreground"> · {tx(step)}</span>}
        </span>
        <span className="font-mono tabular-nums">{percent}%</span>
      </div>
      <progress aria-label={tx(PROGRESS_LABEL)} max={100} value={percent} className="h-2 w-full accent-primary" />
      <p className="text-xs text-muted-foreground" data-personal-head-elapsed>{tx(elapsedNote(elapsedText(head.build?.started_at, now)))}</p>
      <ScanRows head={head} editable={false} busy={busy} uploading={null} />
      <Button type="button" size="sm" variant="outline" disabled={busy || head.status === 'cancelling'} onClick={() => onCancel?.(head.id)}
        data-personal-head-cancel>
        {tx(CANCEL_BUILD)}
      </Button>
    </div>
  );
}

function FailedBody({ head, listing, busy, log: stored, onResume, onReadLog }: {
  head: PersonalHeadView; listing: PersonalHeadsListing; busy: boolean; log: LogState | undefined;
  onResume?: (id: string) => void; onReadLog?: (id: string, failure: string) => void;
}) {
  const { tx } = useLanguage();
  const refusal = resumeRefusal(head, listing), stage = stageLabel(head.error?.stage ?? head.build?.stage);
  // Only the tail read for this end of the build: after a resume fails again, the earlier tail is read again.
  const failure = failureKey(head), log = stored?.failure === failure ? stored : undefined;
  return (
    <div className="mt-3 space-y-2.5">
      {head.error && <p role="alert" className="text-sm text-danger" data-personal-head-error><RuntimeMessage message={head.error.message} /></p>}
      {head.status === 'failed' && stage && <p className="text-sm" data-personal-head-failed-stage>{tx(failedStageNote(stage))}</p>}
      {(head.error?.detail || head.error?.log) && (
        <details className="group/log rounded-lg border border-border/75 bg-muted/25 p-2.5" onToggle={(event) => {
          if (event.currentTarget.open && !log?.loading && log?.tail == null) onReadLog?.(head.id, failure);
        }}>
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-primary select-none [&::-webkit-details-marker]:hidden">
            <span>{tx(LOG_TAIL)}</span>
            <ChevronDown aria-hidden className="size-3.5 transition-transform group-open/log:rotate-180" />
          </summary>
          {head.error?.detail && <pre className="mt-2 font-mono text-xs leading-5 whitespace-pre-wrap break-words" lang="en">{head.error.detail}</pre>}
          {log?.loading && <output className="mt-2 block text-xs text-muted-foreground">…</output>}
          {log?.error && <p className="mt-2 text-xs text-danger"><RuntimeMessage message={log.error} /></p>}
          {log?.tail && <pre className="mt-2 max-h-64 overflow-auto font-mono text-[11px] leading-4 whitespace-pre-wrap break-words" lang="en" data-personal-head-log>{log.tail}</pre>}
        </details>
      )}
      <p className="text-xs text-muted-foreground">{tx(FILES_KEPT)}</p>
      <ScanRows head={head} editable={false} busy={busy} uploading={null} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" disabled={busy || refusal !== null} onClick={() => onResume?.(head.id)} data-personal-head-resume>{tx(RESUME_BUILD)}</Button>
        {refusal && <span className="text-xs leading-5 text-warning" data-personal-head-refusal><RuntimeMessage message={refusal} /></span>}
      </div>
    </div>
  );
}

function ReadyBody({ head, busy, evaluation, designKey, spacing, onEvaluate }: {
  head: PersonalHeadView; busy: boolean; evaluation: HeadEvaluation | undefined; designKey: string | null; spacing: SpacingMm;
  onEvaluate?: (id: string) => void;
}) {
  const { tx } = useLanguage();
  const pkg = head.package, m = head.measurements;
  const running = evaluationRunning(evaluation);
  const stale = !!evaluation && evaluation.designKey !== designKey;
  const reference = evaluation?.reference;
  const cells = (state: EvaluationRowState | undefined) => {
    const scores = state?.kind === 'job' && state.job.status === 'completed' ? state.job.result?.nominal ?? null : null;
    if (scores) return NEAREST_METRICS.map((metric) => <td key={metric} className="px-3 py-2 font-mono tabular-nums">{tx(reading(scores[metric], metric))}</td>);
    if (!state || state.kind === 'unscored') return NEAREST_METRICS.map((metric) => <td key={metric} className="px-3 py-2 text-muted-foreground">—</td>);
    return (
      <td colSpan={NEAREST_METRICS.length} className="px-3 py-2 text-xs">
        {state.kind === 'submitting' ? tx('计算中…')
          : state.kind === 'error' ? <RuntimeMessage message={state.message} status="failed" />
            : <RuntimeMessage message={state.job.message} status={state.job.status} queuePosition={state.job.queue_position} />}
      </td>
    );
  };
  const rowStatus = (state: EvaluationRowState | undefined) => (!state ? 'pending' : state.kind === 'job' ? state.job.status : state.kind);
  return (
    <div className="mt-3 space-y-3">
      <dl className="space-y-1 text-sm">
        {pkg && <div data-personal-head-summary>{tx(readySummary(pkg.eligible_vertices, pkg.source_qa_fallback_max_mm, pkg.reference_minimum_spacing_mm))}</div>}
        {m && (
          <div className="font-mono text-xs tabular-nums" data-personal-head-measurements>
            {tx('头围')} {(m.circumference_mm / 10).toFixed(1)} cm · CI {m.cephalic_index.toFixed(1)}
          </div>
        )}
        <div className="text-xs text-muted-foreground" data-personal-head-disk>{tx(diskUse(formatBytes(head.disk_bytes)))}</div>
        {pkg?.charm_forceqform && <div className="text-xs text-muted-foreground" data-personal-head-forceqform>{tx(FORCEQFORM_NOTE)}</div>}
      </dl>
      <ScanRows head={head} editable={false} busy={busy} uploading={null} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" disabled={!designKey || running} onClick={() => onEvaluate?.(head.id)} data-personal-head-evaluate>
          {tx(running ? '计算中…' : EVALUATE)}
        </Button>
        {designKey ? <span className="text-xs leading-5 text-muted-foreground">{tx(conditionsNote(evaluation?.spacing ?? spacing))}</span>
          : <span className="text-xs leading-5 text-warning" data-personal-head-no-design>{tx(NO_DESIGN)}</span>}
      </div>
      {evaluation && (
        <div className="lab-table-frame">
          <table className="w-full min-w-[620px] text-left text-sm">
            <thead>
              <tr className="border-b border-border/75 bg-muted/55 text-xs font-semibold tracking-wide text-ink-soft">
                <th className="px-3 py-2">{tx('头模')}</th>
                {NEAREST_METRICS.map((metric) => <th key={metric} className="px-3 py-2">{tx(metricLabels[metric])}</th>)}
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-border/65" data-personal-evaluation-row="head" data-status={rowStatus(evaluation.rows.head)}>
                <th scope="row" className="px-3 py-2 text-left font-medium">
                  {head.label}<span className="block font-mono text-[11px] font-normal text-muted-foreground">{head.id}</span>
                </th>
                {cells(evaluation.rows.head)}
              </tr>
              <tr className="border-b border-border/65 last:border-0" data-personal-evaluation-row="ernie" data-status={rowStatus(evaluation.rows.ernie)}>
                <th scope="row" className="px-3 py-2 text-left font-normal">
                  {tx(ERNIE_ROW_LABEL)}{reference && <span className="block font-mono text-[11px] text-muted-foreground">{reference}</span>}
                </th>
                {cells(evaluation.rows.ernie)}
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {evaluation && reference !== undefined && (
        <p className="text-xs leading-5 text-muted-foreground" data-personal-evaluation-reference={reference ?? ''}>
          {tx(reference ? referenceNote(reference) : NO_REFERENCE)}
        </p>
      )}
      {stale && (
        <output className="block rounded-lg border border-warning/30 bg-warning-surface px-3 py-2 text-xs text-warning" data-personal-evaluation-stale>
          {tx(STALE)}
        </output>
      )}
    </div>
  );
}

const messageOf = (caught: unknown, fallback: string) => (caught instanceof Error && caught.message ? caught.message : fallback);
/** The ready personal heads as one text, which changes when one becomes ready, is renamed or is deleted. */
const readySignature = (listing: PersonalHeadsListing | null) =>
  listing ? readyHeadEntries(listing.heads).map((entry) => `${entry.head_id}\u0000${entry.label}`).join('\u0001') : null;

/**
 * The section: lists the heads (every 2 s while a build runs), performs one write at a time, and evaluates the study
 * draft's layout on a ready head and on Ernie's cross-head package. `onListing` receives every list read;
 * `onReadyHeadsChange` is called when the ready heads change after the first read, so that the study's head list is
 * read again.
 */
export function PersonalHeadsSection({ design, spacing, onListing, onReadyHeadsChange }: {
  design: ElectrodeDesign | null;
  spacing: SpacingMm;
  onListing?: (heads: PersonalHeadView[]) => void;
  onReadyHeadsChange?: () => void;
}) {
  const [listing, setListing] = useState<PersonalHeadsListing | null>(null), [listError, setListError] = useState('');
  const [round, setRound] = useState(0), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [uploading, setUploading] = useState<{ id: string; role: ScanRole } | null>(null);
  const [newLabel, setNewLabel] = useState(''), [logs, setLogs] = useState<Record<string, LogState>>({});
  const [evaluations, setEvaluations] = useState<Record<string, HeadEvaluation>>({});
  const [now, setNow] = useState(() => Date.now());
  const mounted = useRef(true), writing = useRef<AbortController | null>(null), runs = useRef(0);
  const evaluationJobs = useRef<Record<string, AbortController>>({}), measured = useRef<HeadMeasurementListing | null>(null);
  const listed = useRef<{ onListing?: (heads: PersonalHeadView[]) => void; onReadyHeadsChange?: () => void }>({});
  useEffect(() => { listed.current = { onListing, onReadyHeadsChange }; });
  const lastReady = useRef<string | null>(null);

  useEffect(() => {
    mounted.current = true;
    const jobs = evaluationJobs.current;
    return () => {
      mounted.current = false;
      writing.current?.abort();
      // Leaving the page stops following; the service finishes the jobs and keeps their results.
      for (const controller of Object.values(jobs)) controller.abort();
    };
  }, []);
  // The list: at once, again after each write or "check again", and every 2 s while a build runs.
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined, failures = 0;
    const read = async () => {
      try {
        const value = await listPersonalHeads(controller.signal);
        if (controller.signal.aborted) return;
        failures = 0;
        setListing(value);
        setListError('');
        const delay = pollInterval(value.heads);
        if (delay !== null) timer = setTimeout(() => void read(), delay);
      } catch (caught) {
        if (controller.signal.aborted) return;
        failures += 1;
        setListError(messageOf(caught, PERSONAL_HEADS_UNREADABLE));
        if (failures < 3) timer = setTimeout(() => void read(), PERSONAL_HEAD_POLL_MS);
      }
    };
    void read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [round]);
  useEffect(() => { if (listing) listed.current.onListing?.(listing.heads); }, [listing]);
  const signature = readySignature(listing);
  useEffect(() => {
    if (signature === null) return;
    if (lastReady.current !== null && lastReady.current !== signature) listed.current.onReadyHeadsChange?.();
    lastReady.current = signature;
  }, [signature]);
  const anyBuilding = !!listing?.heads.some((head) => isBuilding(head.status));
  useEffect(() => {
    if (!anyBuilding) return;
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0), timer = setInterval(tick, 1000);
    return () => { clearTimeout(first); clearInterval(timer); };
  }, [anyBuilding]);

  const accept = (head: PersonalHeadView) => setListing((current) => current && ({
    ...current, heads: current.heads.some((row) => row.id === head.id) ? current.heads.map((row) => (row.id === head.id ? head : row)) : [head, ...current.heads],
  }));
  async function perform(work: (signal: AbortSignal) => Promise<PersonalHeadView | string>, upload?: { id: string; role: ScanRole }) {
    if (writing.current) return false;
    const controller = new AbortController();
    writing.current = controller;
    setBusy(true); setError(''); setUploading(upload ?? null);
    try {
      const value = await work(controller.signal);
      if (!mounted.current || controller.signal.aborted) return false;
      if (typeof value === 'string') setListing((current) => current && { ...current, heads: current.heads.filter((row) => row.id !== value) });
      else accept(value);
      return true;
    } catch (caught) {
      if (!mounted.current || controller.signal.aborted) return false;
      setError(messageOf(caught, PERSONAL_HEAD_WRITE_FAILED));
      return false;
    } finally {
      if (writing.current === controller) {
        writing.current = null;
        if (mounted.current) { setBusy(false); setUploading(null); setRound((value) => value + 1); }
      }
    }
  }
  const { confirm, dialog } = useConfirmDialog();
  const remove = async (id: string) => {
    if (await confirm({ title: DELETE_TITLE, message: DELETE_MESSAGE, confirmLabel: DELETE_TITLE, destructive: true })) {
      await perform((signal) => deletePersonalHead(id, signal));
      setLogs(({ [id]: _removed, ...rest }) => rest);
    }
  };
  const readLog = (id: string, failure: string) => {
    setLogs((current) => ({ ...current, [id]: { loading: true, tail: null, error: '', failure } }));
    readPersonalHead(id).then(({ head, log_tail }) => {
      // The tail belongs to the build end of the head read with it.
      if (mounted.current) setLogs((current) => ({ ...current, [id]: { loading: false, tail: log_tail ?? '', error: '', failure: failureKey(head) } }));
    }).catch((caught) => {
      if (mounted.current) setLogs((current) => ({ ...current, [id]: { loading: false, tail: null, error: messageOf(caught, PERSONAL_HEAD_UNREADABLE), failure } }));
    });
  };

  let designKey: string | null = null;
  try { designKey = design ? JSON.stringify(headEvaluationBody(design, null, spacing)) : null; } catch { designKey = null; }
  async function evaluate(headId: string) {
    if (!design || designKey === null) return;
    evaluationJobs.current[headId]?.abort();
    const controller = new AbortController();
    evaluationJobs.current[headId] = controller;
    const run = ++runs.current, key = designKey, chosen = design, at = spacing;
    const update = (change: (evaluation: HeadEvaluation) => HeadEvaluation) =>
      setEvaluations((current) => (current[headId]?.run === run ? { ...current, [headId]: change(current[headId]) } : current));
    const setRow = (row: 'head' | 'ernie', state: EvaluationRowState) => update((evaluation) => ({ ...evaluation, rows: { ...evaluation.rows, [row]: state } }));
    setEvaluations((current) => ({ ...current, [headId]: { run, designKey: key, spacing: at, reference: undefined, rows: { head: { kind: 'submitting' }, ernie: { kind: 'submitting' } } } }));
    // Ernie is scored on its cross-head package (ernie_xh), as the nearest-heads panel scores it, so the rows compare.
    let reference: string | null = null, referenceError = '';
    try {
      measured.current ??= await readHeadMeasurements(controller.signal);
      reference = referenceHead(measured.current)?.head_id ?? null;
    } catch (caught) {
      if (controller.signal.aborted) return;
      referenceError = messageOf(caught, HEAD_MEASUREMENTS_UNREADABLE);
    }
    update((evaluation) => ({ ...evaluation, reference: referenceError ? undefined : reference }));
    const targets: { row: 'head' | 'ernie'; id: string }[] = [{ row: 'head', id: headId }, ...(reference ? [{ row: 'ernie' as const, id: reference }] : [])];
    if (!reference) setRow('ernie', referenceError ? { kind: 'error', message: referenceError } : { kind: 'unscored' });
    try {
      const token = await sessionToken(controller.signal);
      for (const { row, id } of targets) {
        if (controller.signal.aborted) return;
        try {
          const data = await submitTask<{ job: DesignJob }>('design-evaluation', headEvaluationBody(chosen, id, at),
            { token, signal: controller.signal, errorMessage: '计算未启动' });
          if (controller.signal.aborted) return;
          setRow(row, { kind: 'job', job: data.job });
          if (isTaskRunning(data.job)) void followTask<DesignJob>({
            service: 'design-evaluation', initial: data.job, signal: controller.signal,
            onJob: (job) => setRow(row, { kind: 'job', job }),
            onConnection: (state, failure) => { if (state === 'blocked') setRow(row, { kind: 'error', message: failure?.message ?? '任务连接中断' }); },
          }).catch(() => { /* A lost connection is shown on its row; an abort leaves the page. */ });
        } catch (caught) {
          if (controller.signal.aborted) return;
          setRow(row, { kind: 'error', message: messageOf(caught, '计算未启动') });
        }
      }
    } catch (caught) {
      if (controller.signal.aborted) return;
      for (const { row } of targets) setRow(row, { kind: 'error', message: messageOf(caught, '计算未启动') });
    }
  }

  return (
    <>
      <PersonalHeadsView
        listing={listing} listError={listError} busy={busy} error={error} uploading={uploading} logs={logs} evaluations={evaluations}
        designKey={designKey} spacing={spacing} now={now} newLabel={newLabel} onNewLabel={setNewLabel}
        onCreate={() => {
          const label = validLabel(newLabel);
          if (label) void perform((signal) => createPersonalHead(label, signal)).then((done) => { if (done && mounted.current) setNewLabel(''); });
        }}
        onRecheck={() => setRound((value) => value + 1)}
        onRename={(id, label) => void perform((signal) => renamePersonalHead(id, label, signal))}
        onUpload={(id, role, file) => void perform((signal) => uploadScan(id, role, file, signal), { id, role })}
        onRemoveT2={(id) => void perform((signal) => removeT2(id, signal))}
        onBuild={(id) => void perform((signal) => buildPersonalHead(id, signal))}
        onCancel={(id) => void perform((signal) => cancelPersonalHead(id, signal))}
        onResume={(id) => void perform((signal) => resumePersonalHead(id, signal))}
        onDelete={(id) => void remove(id)}
        onReadLog={readLog}
        onEvaluate={(id) => void evaluate(id)}
      />
      {dialog}
    </>
  );
}
